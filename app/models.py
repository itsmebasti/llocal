from pathlib import Path
import ctypes
import functools
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import threading
import time
import urllib.parse
import urllib.request
import uuid

from .config import api_key, swap_headers, user_environment, APP_DATA, BENCH, CONFIG, FILE_TYPE_BITS, FIT_PARAMS, MEMORY, OVERRIDES, SPEEDS, SWAP, SWAP_CONFIG, SWAP_EXE, SWAP_PORT, configured_models, image_model, is_answering_on_port, kill_tree, listening_pids, load_config, model_by_id, read_json, read_overrides, run_hidden, swap_call, write_json
from .history import remember_config
from .state import external, model_activity, active_jobs, memory, private_sessions, queue_state, speeds, swap, swap_inputs
from .console import add_console_line, collect_output
from .queue import run_job, stop_job


SPILL_SHARE = 0.4


def running_states():
    if not is_answering_on_port(SWAP_PORT):
        return {}
    return {entry['model']: entry['state'] for entry in json.loads(swap_call('/running'))['running']}


def status_of(model, states, loading):
    if states.get(model['id']) == 'ready':
        return 'ready'
    if states.get(model['id']) == 'starting' or model['id'] in loading:
        return 'loading'
    return 'stopped'


def model_statuses():
    write_swap_config()
    states = running_states()
    jobs = list(active_jobs.values())
    downloads = {job['model']: job for job in jobs if job['kind'] == 'download'}
    loading = {job['model'] for job in jobs if job['kind'] == 'load' and job['jobId'] == queue_state['running']}
    busy_outside = external_model()
    config, overrides = load_config()['models'], read_overrides()
    persistent = persistent_models()
    stamps = {model_id: command_stamp(entry, overrides.get(model_id)) for model_id, entry in config.items()}
    bench_writes = {row['model']: row['write1k'] for row in read_json(BENCH, []) if row.get('write1k') and row.get('command') == stamps.get(row['model'])}
    return [{**{key: model[key] for key in ('id', 'kind', 'name', 'note')}, 'badges': badges_in_use(model), 'speed': speeds.get(model['id']),
             'port': urllib.parse.urlsplit(config[model['id']]['proxy']).port,
             'context': model_context(model['id']) if is_llama_cpp(load_config()['models'][model['id']]) else None,
             'slowerThanBench': slower_than_bench(speeds.get(model['id']), bench_writes.get(model['id'])),
             'memory': memory_with_files(model), 'status': 'downloading' if model['id'] in downloads else status_of(model, states, loading),
             'download': downloads.get(model['id']), 'external': model['id'] == busy_outside, 'persistent': model['id'] in persistent} for model in configured_models()]


def command_stamp(entry, values):
    """A short fingerprint of a model's start command as llama-swap runs it, with the changes made in Settings, so a bench is compared with its own setup."""
    command = with_settings(entry['cmd'], values) if values and is_llama_cpp(entry) else entry['cmd']
    return hashlib.sha1(command.encode()).hexdigest()[:12]


def slower_than_bench(speed, bench_write):
    """A model writing at well under its bench speed has most likely spilled out of the graphics card into the computer's memory."""
    write = (speed or {}).get('write')
    return {'write': write, 'bench': bench_write} if write and bench_write and write < SPILL_SHARE * bench_write else None


def badges_in_use(model):
    """A llama.cpp model's context badge says the context it runs with now (its -c or a changed setting), not what its entry once said."""
    badges = [badge for badge in model.get('badges', []) if not re.fullmatch(r'\d+k context', badge)]
    context = model_context(model['id']) if is_llama_cpp(load_config()['models'][model['id']]) else None
    return badges + [f'{context // 1024}k context'] if context else model.get('badges', [])


def memory_with_files(model):
    """The card's bars: what the model held on the graphics card and in RAM (measured, or planned before its first run), and its files' size."""
    held = memory.get(model['id'])
    if held is None:
        return None
    return {**held, 'files': model_files_size(load_config()['models'][model['id']])}


def model_files(entry):
    """The files the model's program reads while it runs: named in metadata.files, else the llama.cpp options (with every shard of a split file)."""
    if 'files' in entry['metadata']:
        return [Path(resolved(path)) for path in entry['metadata']['files']]
    tokens = entry['cmd'].split()
    files = []
    for flag in ('-m', '--model-draft', '--mmproj'):
        path = option(tokens, flag)
        if path:
            first = Path(resolved(path))
            files += sorted(first.parent.glob(re.sub(r'-\d{5}-of-(\d{5})', r'-*-of-\1', first.name))) if re.search(r'-\d{5}-of-\d{5}', first.name) else [first]
    return files


@functools.lru_cache(maxsize=None)
def folder_size(path):
    return sum(file.stat().st_size for file in Path(path).rglob('*') if file.is_file())


def model_files_size(entry):
    total = 0
    for path in model_files(entry):
        if path.is_dir():
            total += folder_size(str(path))
        elif path.exists():
            total += path.stat().st_size
    return total // 2**20


def plan_memory():
    """A planned graphics card footprint for every llama.cpp model that has not run yet, from llama-fit-params; measuring replaces it."""
    if gpu_now() is None:
        return
    for model_id, entry in load_config()['models'].items():
        if model_id in memory or not is_llama_cpp(entry) or not Path(resolved(option(entry['cmd'].split(), '-m'))).exists():
            continue
        try:
            planned = estimate_settings(model_id, {})
        except (ValueError, subprocess.SubprocessError) as error:
            add_console_line(f'[llocal] no planned memory for {model_id}: {error}')
            continue
        memory[model_id] = {'gpu': planned['total'] - planned['free'], 'ram': 0, 'planned': True, 'gpuTotal': planned['total'], 'ramTotal': ram_total()}
    if not private_sessions:
        write_json(MEMORY, memory)


def start_swap():
    write_swap_config()
    if is_answering_on_port(SWAP_PORT):
        for pid in listening_pids([SWAP_PORT]):
            kill_tree(pid)
    swap['process'] = subprocess.Popen(
        [str(SWAP_EXE), '-config', str(SWAP_CONFIG), '-listen', f'127.0.0.1:{SWAP_PORT}', '-watch-config'],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        env={**user_environment(), **os.environ, 'LLOCAL_API_KEY': api_key(), 'LLAMA_API_KEY': api_key(), 'PYTHONUNBUFFERED': '1', 'PYTHONIOENCODING': 'utf-8'},
        creationflags=subprocess.CREATE_NO_WINDOW)
    deadline = time.time() + 15
    while not is_answering_on_port(SWAP_PORT) and time.time() < deadline:
        time.sleep(0.2)
    for log in ('proxy', 'upstream'):
        threading.Thread(target=follow_logs, args=(swap['process'], log), daemon=True).start()


def stop_swap():
    process = swap.pop('process', None)
    if process and process.poll() is None:
        # Note: llama-swap ends the model servers it started when it is killed, so their GPU memory is freed too.
        kill_tree(process.pid)
        process.wait()


def follow_logs(process, log):
    while process.poll() is None:
        try:
            with urllib.request.urlopen(urllib.request.Request(f'{SWAP}/logs/stream/{log}?no-history', headers=swap_headers()), timeout=None) as response:
                collect_output(response, on_upstream_line if log == 'upstream' else None)
        except (urllib.error.URLError, OSError):
            time.sleep(1)


def start_model(model_id):
    try:
        add_console_line(f"[llocal] starting {model_by_id(model_id)['name']}")
        load_model(model_id)
    except Exception as error:
        add_console_line(f'[llocal] could not start {model_id}: {error}')


def persistent_models():
    return {member for group in load_config().get('groups', {}).values() if group.get('persistent') for member in group['members']}


def start_on_click(model_id):
    """A model of a persistent group runs beside the graphics card model, so it starts at once; any other loads only when nothing works (ADR-0088)."""
    if model_id in persistent_models():
        threading.Thread(target=start_model, args=(model_id,), daemon=True).start()
    else:
        load_if_idle(model_id)


def load_if_idle(model_id):
    jobs = [job for job in list(active_jobs.values()) if job['kind'] != 'download']
    loads_only = all(job['kind'] == 'load' for job in jobs)
    if not loads_only or any(job['model'] == model_id for job in jobs) or external_model():
        return
    if running_states().get(model_id) in ('ready', 'starting'):
        return
    for job in jobs:
        stop_job(job['jobId'])
        stop_model(job['model'])
    queue_load(model_id)


def queue_load(model_id):
    if any(job['kind'] == 'load' and job['model'] == model_id for job in list(active_jobs.values())):
        return
    job = {'jobId': str(uuid.uuid4()), 'text': '', 'model': model_id, 'kind': 'load'}
    threading.Thread(target=load_in_turn, args=(job,), daemon=True).start()


def load_in_turn(job):
    job['end'] = lambda: stop_model(job['model'])
    try:
        run_job(job, lambda: start_model(job['model']))
    except RuntimeError:
        add_console_line(f"[llocal] loading {job['model']} was stopped")


def stop_model(model_id):
    swap_call(f'/api/models/unload/{model_id}', {})


ACTIVITY_START = re.compile(r'processing task|new prompt|\[strata\] (reading the prompt|thinking|answering|writing|tool)')
ACTIVITY_END = re.compile(r'slot release|\btotal time =|\[strata\] done:')


def on_upstream_line(line):
    note_activity(line)
    note_speed(line)


def note_activity(line, now=None):
    """A model server answering while no llocal job uses that model is a request from outside llocal (a terminal, another program)."""
    now = now or time.time()
    if ACTIVITY_END.search(line):
        external.update(model=None, since=None)
        for model_id in running_states():
            model_activity[model_id] = now
        return
    if not ACTIVITY_START.search(line):
        return
    external['seen'] = now
    if external['model']:
        return
    running = list(running_states())
    own = [job for job in list(active_jobs.values()) if running and job.get('model') == running[0]]
    if not running:
        return
    model_activity[running[0]] = now
    if own:
        refine_stage(own[0], line)
        return
    external.update(model=running[0], since=now)


def refine_stage(job, line):
    """Strata says what it does while it works; llama.cpp stays silent until the first token, so those jobs keep the server's own stage."""
    reading = re.search(r'\[strata\] reading the prompt: ([\d,]+) tokens', line)
    if reading:
        job['stage'] = f'reading {reading[1]} tokens of the session'
    elif '[strata] thinking' in line:
        job['stage'] = 'thinking'
    elif '[strata] writing a tool call' in line:
        job['stage'] = 'writing a tool call'
    elif '[strata] answering' in line:
        job['stage'] = 'answering'


def external_model(now=None):
    """The model busy from outside llocal, or None; a server that went quiet for two minutes is not busy any more."""
    if external['model'] and (now or time.time()) - external['seen'] > 120:
        external.update(model=None, since=None)
    return external['model']


def note_speed(line):
    reading = re.search(r'prompt eval time =.*?/\s*(\d+) tokens.*?([\d.]+) tokens per second', line)
    writing = re.search(r'\beval time =.*?([\d.]+) tokens per second', line) if not reading else None
    strata_done = line.startswith('[strata] done:')
    running = list(running_states()) if reading or writing or strata_done else []
    if not running:
        return
    if strata_done:
        proxy = load_config()['models'][running[0]]['proxy']
        timings = json.loads(urllib.request.urlopen(f'{proxy}/v1/status', timeout=5).read())['last_timings'] or {}
    else:
        timings = {'prompt_n': int(reading[1]), 'prompt_per_second': float(reading[2])} if reading else {'predicted_per_second': float(writing[1])}
    record_speed(running[0], timings)


def inspect_gguf(request):
    return gguf_facts(gguf_metadata(request['path']))


def gguf_facts(metadata):
    """Name, badges, multi-token prediction and trained context from a GGUF file's metadata, and the cache memory one token of context takes."""
    architecture = metadata['general.architecture']
    fact = lambda key: metadata.get(f'{architecture}.{key}')
    experts, used = fact('expert_count'), fact('expert_used_count')
    active = re.fullmatch(r'([\d.]+)B-A([\d.]+)B', metadata.get('general.size_label', ''))
    badges = ['MoE', f'{active[2]}B of {active[1]}B active' if active else f'{used} of {experts} experts active'] if experts else ['Dense']
    has_mtp = bool(fact('nextn_predict_layers'))
    badges += ['MTP'] if has_mtp else []
    badges += [f'{FILE_TYPE_BITS[metadata["general.file_type"]]}-bit'] if metadata.get('general.file_type') in FILE_TYPE_BITS else []
    name, size = metadata.get('general.name', ''), metadata.get('general.size_label', '')
    name = name if size in name else f'{name} {size}'.strip()
    return {'name': name, 'badges': badges, 'mtp': has_mtp, 'trainedContext': fact('context_length'), 'contextBytesPerToken': context_bytes_per_token(fact)}


def context_bytes_per_token(fact):
    """Keys and values of every attention layer at q8_0 (about 1.06 bytes each); per-layer head counts are summed, sliding windows counted
    in full, and in hybrid models only every n-th layer (full_attention_interval) keeps a cache."""
    heads = fact('attention.head_count_kv') or fact('attention.head_count')
    layers = (fact('block_count') or 0) // (fact('full_attention_interval') or 1)
    width = (fact('embedding_length') or 0) // max(fact('attention.head_count') or 1, 1)
    per_layer_heads = sum(heads) if isinstance(heads, list) else (heads or 0) * layers
    return round(per_layer_heads * ((fact('attention.key_length') or width) + (fact('attention.value_length') or width)) * 1.0625)


def gguf_metadata(path):
    return read_gguf_metadata(str(path), Path(path).stat().st_mtime_ns)


@functools.lru_cache(maxsize=16)
def read_gguf_metadata(path, _stamp):
    scalars = {0: 'B', 1: 'b', 2: 'H', 3: 'h', 4: 'I', 5: 'i', 6: 'f', 7: '?', 10: 'Q', 11: 'q', 12: 'd'}

    def read_string(file):
        return file.read(struct.unpack('<Q', file.read(8))[0]).decode('utf-8', 'replace')

    def read_value(file, kind):
        if kind in scalars:
            size = struct.calcsize('<' + scalars[kind])
            return struct.unpack('<' + scalars[kind], file.read(size))[0]
        if kind == 8:
            return read_string(file)
        item_kind, count = struct.unpack('<IQ', file.read(12))
        if item_kind in scalars:
            file.seek(struct.calcsize('<' + scalars[item_kind]) * count, 1)
        else:
            for _ in range(count):
                read_value(file, item_kind)
        return None

    with open(path, 'rb') as file:
        magic, _, _, pairs = struct.unpack('<4sIQQ', file.read(24))
        if magic != b'GGUF':
            raise ValueError(f'not a GGUF file: {path}')
        metadata = {}
        for _ in range(pairs):
            key = read_string(file)
            metadata[key] = read_value(file, struct.unpack('<I', file.read(4))[0])
    return metadata


def remove_model(request):
    if request['id'] == (image_model() or {}).get('id'):
        raise ValueError('Pictures and video are built for this entry; it cannot be removed here.')
    config = load_config()
    write_config({**config, 'models': {model_id: entry for model_id, entry in config['models'].items() if model_id != request['id']}})
    remember_config(f"Removed the model {request['id']}")


def write_config(config):
    text = json.dumps(config, indent=2, ensure_ascii=False) + '\n'
    APP_DATA.mkdir(parents=True, exist_ok=True)
    candidate = APP_DATA / 'models.check.yaml'
    candidate.write_text(text, encoding='utf-8')
    problem = config_problem(candidate)
    candidate.unlink()
    if problem:
        raise ValueError(problem)
    CONFIG.write_text(text, encoding='utf-8')
    write_swap_config()


def config_problem(path):
    check = run_hidden([str(SWAP_EXE), '-validate', '-config', str(path)])
    return '' if check.returncode == 0 else (check.stdout + check.stderr).strip()[:800]


def write_swap_config():
    stamp = (CONFIG.stat().st_mtime_ns, OVERRIDES.stat().st_mtime_ns if OVERRIDES.exists() else 0)
    if stamp == swap_inputs['stamp']:
        return False
    swap_inputs['stamp'] = stamp
    config = load_config()
    keys = ['${env.LLOCAL_API_KEY}', *config.get('apiKeys', [])]
    config = {**config, 'apiKeys': keys, 'security': {'cors': {'allowedOrigins': [SWAP]}}}
    for model_id, values in read_overrides().items():
        if model_id in config['models'] and is_llama_cpp(config['models'][model_id]):
            config['models'][model_id] = {**config['models'][model_id], 'cmd': with_settings(config['models'][model_id]['cmd'], values)}
    if len(keys) > 1:
        # Note: llama-swap hands the caller's key on unchanged, so every llama.cpp server must accept every key llama-swap does.
        for model_id, entry in config['models'].items():
            if is_llama_cpp(entry):
                config['models'][model_id] = {**entry, 'env': [*entry.get('env', []), f"LLAMA_API_KEY={','.join(keys)}"]}
    text = json.dumps(config, indent=2, ensure_ascii=False) + '\n'
    changed = not SWAP_CONFIG.exists() or SWAP_CONFIG.read_text(encoding='utf-8') != text
    if changed:
        APP_DATA.mkdir(parents=True, exist_ok=True)
        SWAP_CONFIG.write_text(text, encoding='utf-8')
    return changed


def is_llama_cpp(entry):
    return entry['cmd'].startswith('${llama-server}')


def option(tokens, flag):
    return tokens[tokens.index(flag) + 1] if flag in tokens else None


def without_options(tokens, flags):
    kept = []
    skip = False
    for token in tokens:
        if skip:
            skip = False
        elif token in flags:
            skip = True
        else:
            kept.append(token)
    return kept


def settings_of(cmd):
    tokens = cmd.split()
    return {'context': int(option(tokens, '-c') or 0) or None, 'mtp': '--spec-type' in tokens,
            'thinking': int(option(tokens, '--reasoning-budget') or -1), 'kv': option(tokens, '-ctk') or 'f16'}


def model_context(model_id):
    """How much the model can read: a llama.cpp model's -c (as changed in Settings), for other servers the `…k context` badge."""
    entry = load_config()['models'][model_id]
    if is_llama_cpp(entry):
        return int(read_overrides().get(model_id, {}).get('context') or settings_of(entry['cmd'])['context'] or 0) or None
    badge = next((badge for badge in entry.get('metadata', {}).get('badges', []) if re.fullmatch(r'\d+k context', badge)), None)
    return int(badge.split('k')[0]) * 1024 if badge else None


def with_settings(cmd, values):
    tokens = cmd.split()
    if 'context' in values:
        tokens = without_options(tokens, {'-c'}) + ['-c', str(int(values['context']))]
    if 'thinking' in values:
        tokens = without_options(tokens, {'--reasoning-budget'}) + ['--reasoning-budget', str(int(values['thinking']))]
    if 'kv' in values:
        tokens = without_options(tokens, {'-ctk', '-ctv'}) + ([] if values['kv'] == 'f16' else ['-ctk', values['kv'], '-ctv', values['kv']])
    if values.get('mtp') is False:
        tokens = without_options(tokens, {'--spec-type', '--spec-draft-n-max', '--model-draft'})
    if values.get('mtp') is True and '--spec-type' not in tokens:
        tokens += ['--spec-type', 'draft-mtp', '--spec-draft-n-max', '2']
    return ' '.join(tokens)


def resolved(text):
    return re.sub(r'\$\{env\.(\w+)\}', lambda match: os.environ[match.group(1)], text)


def model_settings(model_id):
    entry = load_config()['models'][model_id]
    if not is_llama_cpp(entry):
        return {'available': False, 'gpu': gpu_now()}
    defaults = settings_of(entry['cmd'])
    overrides = read_overrides().get(model_id, {})
    facts = inspect_gguf({'path': resolved(option(entry['cmd'].split(), '-m'))})
    return {'available': True, 'defaults': defaults, 'overrides': overrides, 'current': {**defaults, **overrides},
            'trainedContext': facts['trainedContext'], 'mtpPossible': defaults['mtp'] or facts['mtp'], 'gpu': gpu_now()}


def estimate_settings(model_id, values):
    if gpu_now() is None:
        return {'error': 'No NVIDIA graphics card found, so there is no memory estimate; the settings still apply.'}
    entry = load_config()['models'][model_id]
    settings = {**settings_of(entry['cmd']), **read_overrides().get(model_id, {}), **values}
    tokens = with_settings(entry['cmd'], settings).split()
    arguments = ['-m', resolved(option(tokens, '-m')), '-c', str(settings['context'] or 0), '-fa', 'on', '-v']
    arguments += [] if settings['kv'] == 'f16' else ['-ctk', settings['kv'], '-ctv', settings['kv']]
    result = run_hidden([str(FIT_PARAMS), *arguments])
    numbers = re.search(r'CUDA0[^|]*\|\s*(\d+)\s*=\s*(-?\d+)\s*\+\s*\(\s*(\d+)\s*=\s*(\d+)\s*\+\s*(\d+)\s*\+\s*(\d+)\s*\)', result.stdout + result.stderr)
    if not numbers:
        raise ValueError('llama-fit-params gave no estimate: ' + (result.stdout + result.stderr).strip()[-300:])
    total, _, _, model, context, compute = (int(value) for value in numbers.groups())
    draft = option(tokens, '--model-draft') if settings['mtp'] else None
    draft_size = round(Path(resolved(draft)).stat().st_size / 2**20) if draft else 0
    used = model + context + compute + draft_size
    return {'total': total, 'model': model, 'context': context, 'compute': compute, 'draft': draft_size, 'free': total - used}


def gpu_now():
    if not shutil.which('nvidia-smi'):
        return None
    result = run_hidden(['nvidia-smi', '--query-gpu=memory.used,memory.total', '--format=csv,noheader,nounits'])
    if result.returncode:
        return None
    used, total = (int(value) for value in result.stdout.split(','))
    return {'used': used, 'total': total}


GPU_LOST = ('The graphics card is not reachable: Windows lost it after a driver error, or a GPU mode such as Eco turned it off. '
            'Switch the GPU mode back, or restart the PC.')


def failure_text(error):
    """What a failed job says: the lost graphics card when that is why, since the model servers then answer only with a bare HTTP error."""
    return GPU_LOST if shutil.which('nvidia-smi') and gpu_now() is None else str(error)


def watch_memory():
    totals = {'gpuTotal': (gpu_now() or {}).get('total'), 'ramTotal': ram_total()}
    plan_memory()
    while True:
        time.sleep(10)
        ready = [model_id for model_id, state in running_states().items() if state == 'ready']
        if not ready:
            continue
        model_id = ready[0]
        used = process_memory_on_port(urllib.parse.urlparse(load_config()['models'][model_id]['proxy']).port)
        if used:
            note_memory(model_id, used, totals)


def note_memory(model_id, used, totals):
    """The most a model has held, grown by a measurement; a planned footprint gives way to the first measurement."""
    peak = {} if memory.get(model_id, {}).get('planned') else memory.get(model_id, {})
    grown = {'gpu': max(peak.get('gpu', 0), used['gpu']), 'ram': max(peak.get('ram', 0), used['ram'])}
    if grown == {key: peak.get(key) for key in grown}:
        return
    memory[model_id] = {**grown, **totals}
    if not private_sessions:
        write_json(MEMORY, memory)


def process_memory_on_port(port):
    # Note: the private working set leaves out the model file Windows keeps cached after llama.cpp read it onto the graphics card.
    script = ('$p = (Get-NetTCPConnection -LocalPort PORT -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1).OwningProcess; '
              'if(-not $p) { exit }; '
              '$all = Get-CimInstance Win32_Process; '
              '$tree = [System.Collections.Generic.List[int]]::new(); $tree.Add($p); '
              'for($i = 0; $i -lt $tree.Count; $i++) { foreach($child in ($all | Where-Object { $_.ParentProcessId -eq $tree[$i] })) { $tree.Add($child.ProcessId) } }; '
              '$gpu = (Get-CimInstance Win32_PerfFormattedData_GPUPerformanceCounters_GPUProcessMemory '
              '| Where-Object { $tree -contains [int]$_.Name.Split("_")[1] } | Measure-Object DedicatedUsage -Sum).Sum; '
              '$ram = (Get-CimInstance Win32_PerfFormattedData_PerfProc_Process | Where-Object { $tree -contains $_.IDProcess } '
              '| Measure-Object WorkingSetPrivate -Sum).Sum; '
              '"$([int64]$gpu) $([int64]$ram)"').replace('PORT', str(port))
    numbers = run_hidden(['powershell', '-NoProfile', '-Command', script]).stdout.split()
    return {'gpu': int(numbers[0]) // 2**20, 'ram': int(numbers[1]) // 2**20} if len(numbers) == 2 else None


def ram_total():
    class MemoryStatus(ctypes.Structure):
        _fields_ = [('length', ctypes.c_ulong), ('load', ctypes.c_ulong), ('total', ctypes.c_ulonglong), ('available', ctypes.c_ulonglong),
                    ('totalPage', ctypes.c_ulonglong), ('availablePage', ctypes.c_ulonglong), ('totalVirtual', ctypes.c_ulonglong),
                    ('availableVirtual', ctypes.c_ulonglong), ('availableExtended', ctypes.c_ulonglong)]
    status = MemoryStatus(length=ctypes.sizeof(MemoryStatus))
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
    return status.total // 2**20


def apply_settings(model_id, values, message=None):
    memory.pop(model_id, None)
    defaults = settings_of(load_config()['models'][model_id]['cmd'])
    overrides = read_overrides()
    changed = {key: value for key, value in values.items() if defaults.get(key) != value}
    if changed:
        overrides[model_id] = changed
    else:
        overrides.pop(model_id, None)
    was_running = model_id in running_states()
    APP_DATA.mkdir(parents=True, exist_ok=True)
    OVERRIDES.write_text(json.dumps(overrides, indent=1), encoding='utf-8')
    remember_config(message or f"{model_id}: {', '.join(f'{key} {value}' for key, value in changed.items()) or 'settings back to its default'}")
    if write_swap_config() and was_running:
        threading.Thread(target=start_after_reload, args=(model_id,), daemon=True).start()


def save_settings_as_default(model_id):
    config = load_config()
    values = read_overrides().get(model_id, {})
    config['models'][model_id] = {**config['models'][model_id], 'cmd': with_settings(config['models'][model_id]['cmd'], values)}
    write_config(config)
    apply_settings(model_id, {}, f'{model_id}: its settings saved as its default')


def start_after_reload(model_id):
    # Note: llama-swap polls its config every 2 s and stops models when it reloads, so starting earlier gets undone.
    time.sleep(3)
    queue_load(model_id)


def record_speed(model_id, timings):
    speed = dict(speeds.get(model_id, {}))
    if timings.get('predicted_per_second'):
        speed['write'] = round(timings['predicted_per_second'])
    # Note: a prompt of a few dozen tokens gives a meaningless read rate, so only longer ones count.
    if timings.get('prompt_per_second') and timings.get('prompt_n', 0) >= 100:
        speed['read'] = round(timings['prompt_per_second'])
    speeds[model_id] = speed
    if not private_sessions:
        write_json(SPEEDS, speeds)


def load_model(model_id):
    model = model_by_id(model_id)
    health = model['checkEndpoint'] if model['checkEndpoint'] != 'none' else '/'
    swap_call(f'/upstream/{model_id}{health}', timeout=900)
