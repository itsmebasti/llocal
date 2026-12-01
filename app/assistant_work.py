from pathlib import Path
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
import uuid

from .config import kill_tree, run_hidden, ANSI_ESCAPES, APP_DATA, AGENTS, HERE, HUGGING_FACE, MCP, MODELS_DIR, OLLAMA_LIBRARY, PORT, SKILLS, SWAP, SWAP_EXE, configured_models, load_config, assistant_files
from . import notify
from .history import remember_config
from .state import active_jobs
from .console import add_console_line
from .queue import is_cancelled, run_job
from .models import config_problem, gpu_now, model_context, read_gguf_metadata, write_config
from .mcp import load_mcp, mcp_for_claude, mcp_for_opencode, stop_mcp_servers


def hf_search(query):
    url = f"{HUGGING_FACE}/api/models?{urllib.parse.urlencode({'search': query, 'filter': 'gguf', 'sort': 'downloads', 'limit': 8})}"
    with urllib.request.urlopen(url, timeout=30) as response:
        return [{'repo': entry['id'], 'downloads': entry.get('downloads')} for entry in json.load(response)]


def hf_files(repo):
    try:
        with urllib.request.urlopen(f'{HUGGING_FACE}/api/models/{repo}?blobs=true', timeout=30) as response:
            info = json.load(response)
    except urllib.error.HTTPError as error:
        if error.code not in (401, 404):
            raise
        raise ValueError(f'Hugging Face has no repo {repo}, or it is private; model_files takes the id exactly as Hugging Face shows it.') from None
    facts = info.get('gguf') or {}
    files = [{'file': sibling['rfilename'], 'gb': round(sibling.get('size', 0) / 2**30, 1)}
             for sibling in info.get('siblings', []) if sibling['rfilename'].endswith('.gguf')]
    return {'repo': repo, 'architecture': facts.get('architecture'), 'contextLength': facts.get('context_length'), 'parameters': facts.get('total'),
            'files': [file for file in files if '-of-' not in file['file']], 'splitFilesLeftOut': sum('-of-' in file['file'] for file in files)}


def hf_file_metadata(repo, file):
    """The metadata at the start of a GGUF file on Hugging Face, read from its first megabytes without downloading the whole file."""
    for megabytes in (16, 96):
        request = urllib.request.Request(f'{HUGGING_FACE}/{repo}/resolve/main/{urllib.parse.quote(file)}', headers={'Range': f'bytes=0-{megabytes * 2**20 - 1}'})
        with urllib.request.urlopen(request, timeout=120) as response, tempfile.NamedTemporaryFile(suffix='.gguf', delete=False) as start:
            start.write(response.read())
        try:
            return read_gguf_metadata(start.name, time.time_ns())
        except struct.error:
            continue
        finally:
            os.unlink(start.name)
    raise ValueError(f'{file} keeps more than 96 MB of metadata before its weights; it cannot be checked before downloading.')


def ollama_layers(name):
    model, _, tag = name.partition(':')
    request = urllib.request.Request(f"{OLLAMA_LIBRARY}/{model}/manifests/{tag or 'latest'}",
                                     headers={'Accept': 'application/vnd.docker.distribution.manifest.v2+json'})
    with urllib.request.urlopen(request, timeout=30) as response:
        layers = json.load(response)['layers']
    kinds = {'application/vnd.ollama.image.model': 'model', 'application/vnd.ollama.image.projector': 'projector'}
    return {kinds[layer['mediaType']]: layer for layer in layers if layer['mediaType'] in kinds}


def ollama_file_name(name, kind='model'):
    model, _, tag = name.partition(':')
    return f"{model}-{tag or 'latest'}{'-mmproj' if kind == 'projector' else ''}.gguf"


def ollama_files(name):
    return {'ollama': name, 'files': [{'file': ollama_file_name(name, kind), 'gb': round(layer['size'] / 2**30, 1)} for kind, layer in ollama_layers(name).items()]}


def download_target(download):
    return MODELS_DIR / (ollama_file_name(download['ollama']) if 'ollama' in download else Path(download['file']).name)


def download_source(download):
    return f"ollama.com/library/{download['ollama']}" if 'ollama' in download else f"huggingface.co/{download['repo']}"


def download_files(download):
    """Every file of a download and where it goes: a Hugging Face model's file and its `extra` files from the same repo (a vision model's mmproj,
    a draft model), or an Ollama model's layers."""
    if 'ollama' not in download:
        return [(f"{HUGGING_FACE}/{download['repo']}/resolve/main/{urllib.parse.quote(file)}", MODELS_DIR / Path(file).name)
                for file in [download['file'], *download.get('extra', [])]]
    model = download['ollama'].partition(':')[0]
    return [(f"{OLLAMA_LIBRARY}/{model}/blobs/{layer['digest']}", MODELS_DIR / ollama_file_name(download['ollama'], kind))
            for kind, layer in ollama_layers(download['ollama']).items()]


def pending_downloads(config=None):
    config = config or load_config()
    return [(model_id, entry['metadata']['download']) for model_id, entry in config['models'].items()
            if entry.get('metadata', {}).get('download') and not all(file.exists() for file in download_targets(entry['metadata']['download']))]


def download_targets(download):
    return [MODELS_DIR / Path(file).name for file in [download['file'], *download.get('extra', [])]] if 'ollama' not in download else [download_target(download)]


def start_downloads():
    for model_id, download in pending_downloads():
        if any(job['kind'] == 'download' and job['model'] == model_id for job in list(active_jobs.values())):
            continue
        job_id = str(uuid.uuid4())
        active_jobs[job_id] = {'jobId': job_id, 'text': Path(download['file']).name, 'model': model_id, 'kind': 'download', 'stage': 'starting'}
        threading.Thread(target=download_model, args=(job_id, download), daemon=True).start()


def download_model(job_id, download):
    target = download_target(download)
    try:
        MODELS_DIR.mkdir(parents=True, exist_ok=True)
        for url, file in download_files(download):
            if not file.exists():
                fetch_with_retries(url, file, job_id)
    except Exception as error:
        add_console_line(f"[llocal] download of {target.name} {'stopped' if is_cancelled(job_id) else f'failed: {error}'}")
        if not is_cancelled(job_id):
            notify.show_toast('Download failed', f'{target.name}: {error}')
    finally:
        active_jobs.pop(job_id)


def open_download(url, part):
    """The answer to a download, going on after its part file when there is one; a part the server finds complete or too long starts over."""
    have = part.stat().st_size if part.exists() else 0
    try:
        response = urllib.request.urlopen(urllib.request.Request(url, headers={'Range': f'bytes={have}-'} if have else {}), timeout=60)
    except urllib.error.HTTPError as error:
        if error.code != 416 or not have:
            raise
        part.unlink()
        have = 0
        response = urllib.request.urlopen(url, timeout=60)
    return response, have


def fetch_with_retries(url, file, job_id):
    """A download that breaks off (network, server) goes on from where it stopped, a few times, before it counts as failed."""
    for attempt in range(DOWNLOAD_ATTEMPTS):
        try:
            fetch(url, file, job_id)
            return
        except OSError as error:
            if is_cancelled(job_id) or attempt == DOWNLOAD_ATTEMPTS - 1 or getattr(error, 'code', 500) < 500:
                raise
            add_console_line(f'[llocal] {file.name}: {error}; trying again in {RETRY_SECONDS} s')
            time.sleep(RETRY_SECONDS)


def fetch(url, file, job_id):
    """One file into a .part file next to it, renamed when complete; a broken download goes on from its part file, a stopped one drops it."""
    part = file.with_name(file.name + '.part')
    add_console_line(f'[llocal] downloading {file.name} from {url}')
    try:
        response, have = open_download(url, part)
        with response:
            done = have if response.status == 206 else 0
            missing = int(response.headers.get('Content-Length') or 0)
            total = done + missing
            free = shutil.disk_usage(part.parent).free
            if missing + SPARE_DISK_BYTES > free:
                raise ValueError(f'not enough disk space for {file.name}: it needs {missing / 2**30:.1f} GB and {free / 2**30:.1f} GB are free on {part.anchor}')
            with part.open('ab' if done else 'wb') as out:
                shown = 0
                for chunk in iter(lambda: response.read(1 << 20), b''):
                    if is_cancelled(job_id):
                        raise RuntimeError('stopped')
                    out.write(chunk)
                    done += len(chunk)
                    if time.time() - shown > 1:
                        active_jobs[job_id]['stage'] = f'{file.name}: {done / 2**30:.1f} of {total / 2**30:.1f} GB'
                        shown = time.time()
            if missing and done != total:
                raise ConnectionError(f'the download broke off after {done / 2**30:.1f} of {total / 2**30:.1f} GB')
        part.replace(file)
    except BaseException:
        if is_cancelled(job_id):
            part.unlink(missing_ok=True)
        raise
    add_console_line(f'[llocal] downloaded {file.name}')


def list_skills():
    skills = []
    for path in sorted(SKILLS.glob('*/SKILL.md')):
        front = re.match(r'---\n(.*?)\n---', path.read_text(encoding='utf-8'), re.S)
        fields = dict(line.split(':', 1) for line in front[1].splitlines() if ':' in line) if front else {}
        skills.append({'id': path.parent.name, 'name': fields.get('name', path.parent.name).strip(), 'description': fields.get('description', '').strip()})
    return skills


def assistant_overview():
    return {'models': [{'id': model_id, **entry} for model_id, entry in load_config()['models'].items()], 'skills': list_skills(),
            'servers': [{'id': server_id, 'name': server['name'], 'chat': server.get('chat', False), 'agents': server.get('agents', False)}
                        for server_id, server in load_mcp().items()]}


def load_agents():
    return json.loads(AGENTS.read_text(encoding='utf-8'))['agents']


def opencode_model(model_id):
    """OpenCode compacts its chat in time only when it knows how much the model can read; without a known context it gets no limit."""
    context = model_context(model_id)
    return {'name': model_id, **({'limit': {'context': context, 'output': min(8192, context // 4)}} if context else {})}


def filled(value, model_id, config_file, models_url=SWAP):
    text = json.dumps(value)
    for name, replacement in (('llama_swap', models_url), ('model', model_id), ('config_file', str(config_file).replace('\\', '/'))):
        text = text.replace('{' + name + '}', replacement)
    return json.loads(text)


def agent_command(agent_id, model_id, session_id):
    """The agent reaches the models through llocal (`/agent/<session>`), which puts the session's current model into each request; OpenCode lists every model for its own /models."""
    agent = load_agents()[agent_id]
    config_file = APP_DATA / 'agents' / f"{agent_id}-{session_id}.json"
    config_file.parent.mkdir(parents=True, exist_ok=True)
    models_url = agent_url(session_id)
    if 'config' in agent:
        config = filled(agent['config'], model_id, config_file, models_url)
        if agent.get('mcp') == 'opencode':
            config['mcp'] = mcp_for_opencode('agents', session_id)
            models = config.get('provider', {}).get('llocal', {}).get('models')
            if models is not None:
                models.update({switchable: opencode_model(switchable) for switchable in switchable_models()})
            # Note: OpenCode's side requests (titles, summaries) go to its small model; under another id the relay would take them for a switch.
            config['small_model'] = f'llocal/{model_id}'
        config_file.write_text(json.dumps(config, indent=2), encoding='utf-8')
    command = filled(agent['command'], model_id, config_file, models_url)
    if agent.get('mcp') == 'claude':
        mcp_file = APP_DATA / 'agents' / f"{agent_id}-{session_id}-mcp.json"
        mcp_file.write_text(json.dumps(mcp_for_claude('agents', session_id), indent=2), encoding='utf-8')
        command += f' --mcp-config "{mcp_file}"'
    return command, {name: str(value) for name, value in filled(agent.get('env', {}), model_id, config_file, models_url).items()}


def agent_url(session_id):
    return f'http://127.0.0.1:{PORT}/agent/{session_id}'


def switchable_models():
    return [model['id'] for model in configured_models() if model['kind'] in ('text', 'coding')]


def remove_agent(request):
    write_agents({agent_id: agent for agent_id, agent in load_agents().items() if agent_id != request['id']})
    remember_config(f"Removed the agent {request['id']}")


def write_agents(agents):
    AGENTS.write_text(json.dumps({'agents': agents}, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')


SPARE_DISK_BYTES = 2 * 2**30
DOWNLOAD_ATTEMPTS = 4
RETRY_SECONDS = 15
ASSISTANT_TASK = (
    'You keep the lists of models, coding agents and tool servers (MCP) of llocal, a local app. The files are in this folder. Read ASSISTANT.md '
    'first, then the skill that fits the request (skills/<name>/SKILL.md), and follow them exactly. Only edit models.yaml, agents.yaml and mcp.yaml. To read the facts of a GGUF file, run {inspect} followed '
    'by the full path of the file in double quotes. To find a model to download, run {hf_search} followed by search words in double quotes, '
    'then {hf_files} followed by the repo id in double quotes, or {ollama_files} followed by an Ollama library name like "qwen3:8b" in double quotes; '
    'llocal downloads the file after the user approves. To see which dependencies have a newer version, run {updates}. '
    'To measure an installed model on this machine (speed, load time, context, thinking, tool calls, German) before you write its note, badges '
    'or a default, run {bench} followed by the model id with a command timeout of 15 minutes; it waits for the graphics card and takes a few minutes. '
    '{machine} When you are done, run {validate} and fix every problem until it reports that the config is valid. {ending}\n\nThe request: {request}'
)
SESSION_ENDING = ('Then tell the user in one or two short sentences what you changed and ask whether to apply it. Only when the user agrees, run {apply}: '
                  'it puts the files into place, restarts the tool servers and starts the downloads. The user may ask for more changes first; '
                  'talk with them in their language.')
SESSION_PROMPT = 'Read REQUEST.md in this folder and do what it asks.'


def work_folder():
    return APP_DATA / 'assistant-work'


def live_stamp():
    """A fingerprint of the live config files, kept in the work copy, so a change made to them since the copy is noticed."""
    return hashlib.sha1(b''.join(assistant_files()[name].read_bytes() for name in ('models.yaml', 'agents.yaml', 'mcp.yaml'))).hexdigest()


def work_is_current():
    stamp = work_folder() / '.live-stamp'
    return stamp.exists() and stamp.read_text(encoding='utf-8') == live_stamp()


def prepare_assistant_work():
    """A fresh copy of the config files, ASSISTANT.md and the skills for the assistant to work on, in an empty folder of its own."""
    work = work_folder()
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    for name, source in assistant_files().items():
        (work / name).write_text(source.read_text(encoding='utf-8'), encoding='utf-8')
    shutil.copytree(SKILLS, work / 'skills')
    (work / '.live-stamp').write_text(live_stamp(), encoding='utf-8')
    # Note: OpenCode counts every path outside the git worktree as external, and outside a repository the worktree is "/".
    run_hidden(['git', 'init', '-q', str(work)])
    return work


def assistant_opencode_config(model_id, more_allowed, models_url=SWAP, session_id=None):
    """OpenCode's config for the assistant: edits allowed (it works on copies), only llocal's own commands and llama-swap's check as shell commands."""
    config_file = APP_DATA / 'tools' / 'assistant-opencode.json'
    config_file.parent.mkdir(parents=True, exist_ok=True)
    allowed = {**{f'{command}*': 'allow' for command in [*assistant_commands().values(), validate_command(), *more_allowed]}, 'dir*': 'allow', 'ls*': 'allow', 'where *': 'allow'}
    config_file.write_text(json.dumps({
        '$schema': 'https://opencode.ai/config.json',
        'provider': {'llocal': {'npm': '@ai-sdk/openai-compatible', 'name': 'llocal', 'options': {'baseURL': f'{models_url}/v1'},
                                'models': {model_id: opencode_model(model_id)}}},
        'permission': {'edit': 'allow', 'webfetch': 'deny', 'external_directory': 'deny', 'bash': {'*': 'deny', **allowed}},
        'mcp': mcp_for_opencode('agents', session_id),
    }, indent=2), encoding='utf-8')
    return config_file


def assistant_session_command(model_id, request, session_id):
    """The terminal command for an assistant session: OpenCode on the work copy, with the task in REQUEST.md; no request means a resumed session."""
    if not shutil.which('opencode'):
        raise ValueError('OpenCode is not installed, and the assistant works through it. Install it (`npm install -g opencode-ai`, which needs Node) and ask again.')
    work = prepare_assistant_work() if request is not None else work_folder()
    if request is not None:
        task = ASSISTANT_TASK.format(**assistant_commands(), validate=validate_command(), request=request, machine=machine_facts(), ending=SESSION_ENDING.format(apply=apply_command()))
        (work / 'REQUEST.md').write_text(task, encoding='utf-8')
    config_file = assistant_opencode_config(model_id, [apply_command()], agent_url(session_id), session_id)
    return f'opencode --model llocal/{model_id} --prompt "{SESSION_PROMPT}"', {'OPENCODE_CONFIG': str(config_file)}


def assistant_commands():
    """The llocal command line the assistant may run: llocal.py, not a module file, which cannot be run on its own."""
    return {name: f"{llocal_command()} {name.replace('_', '-')}" for name in ('inspect', 'hf_search', 'hf_files', 'ollama_files', 'updates', 'bench')}


def apply_command():
    return f'{llocal_command()} assistant-apply'


def validate_command():
    return f'{SWAP_EXE.as_posix()} -validate -config models.yaml'


def llocal_command():
    return f"py -3.12 {(HERE / 'llocal.py').as_posix()}"


def machine_facts():
    card = gpu_now()
    if card is None:
        return 'This PC has no NVIDIA graphics card answering, so models run on the processor or through Vulkan: prefer small files.'
    return f"The graphics card has {card['total'] / 1024:.0f} GB of memory; a model file must fit it with room for the context."


def closing_words(output):
    """An agent run's last words, without the tool lines OpenCode prints ($ commands, → file steps, errors)."""
    paragraphs = [paragraph.strip() for paragraph in output.strip().split('\n\n')]
    said = [paragraph for paragraph in paragraphs if paragraph and not paragraph.startswith(('$ ', '→', '|', 'Error:', '[', '#'))]
    return (said[-1] if said else 'It said nothing; its steps are in its terminal.')[-1200:]


def opencode_program():
    # Note: run the real exe, not npm's opencode.cmd: through cmd, characters like < > & in the request would be read as commands.
    launcher = Path(shutil.which('opencode'))
    program = launcher.parent / 'node_modules' / 'opencode-ai' / 'bin' / 'opencode.exe'
    return str(program if program.exists() else launcher)


def assistant_changes(work):
    changes = []
    for name, key, what in (('models.yaml', 'models', 'model'), ('agents.yaml', 'agents', 'agent'), ('mcp.yaml', 'servers', 'server')):
        before = json.loads(assistant_files()[name].read_text(encoding='utf-8'))[key]
        try:
            after = json.loads((work / name).read_text(encoding='utf-8'))[key]
        except (ValueError, KeyError) as error:
            return {'changes': changes, 'valid': False, 'problem': f'{name} is no longer valid JSON: {error}'}
        changes += [f'added {what} "{item}"' for item in after if item not in before]
        changes += [f'removed {what} "{item}"' for item in before if item not in after]
        changes += [f'changed {what} "{item}"' for item in after if item in before and after[item] != before[item]]
    models = json.loads((work / 'models.yaml').read_text(encoding='utf-8'))['models']
    misplaced = [model_id for model_id, entry in models.items() if 'download' in entry]
    if misplaced:
        # Note: llama-swap accepts the unknown key, so only this check stops a download llocal would never start.
        return {'changes': changes, 'valid': False, 'problem': f'"download" of "{misplaced[0]}" belongs inside "metadata", or llocal never downloads the file.'}
    downloads = pending_downloads(json.loads((work / 'models.yaml').read_text(encoding='utf-8')))
    changes += [f'download {download_target(download).name} ({download.get("gb", "?")} GB) from {download_source(download)} for "{model_id}"'
                for model_id, download in downloads]
    needed = sum(float(download.get('gb') or 0) for _, download in downloads)
    free = shutil.disk_usage(Path(os.environ['LOCALAPPDATA'])).free / 2**30
    if needed > free - 5:
        return {'changes': changes, 'valid': False, 'problem': f'The downloads need {needed:.1f} GB, but only {free:.0f} GB are free on this disk.'}
    problem = config_problem(work / 'models.yaml')
    return {'changes': changes, 'valid': not problem, 'problem': problem}


def apply_assistant_work():
    work = work_folder()
    if not work_is_current():
        raise ValueError('The models, coding agents or tool servers changed since this was prepared, so applying it would undo that; '
                         'ask again to prepare it on what is there now.')
    result = assistant_changes(work)
    if not result['valid']:
        raise ValueError(result['problem'])
    write_config(json.loads((work / 'models.yaml').read_text(encoding='utf-8')))
    AGENTS.write_text((work / 'agents.yaml').read_text(encoding='utf-8'), encoding='utf-8')
    MCP.write_text((work / 'mcp.yaml').read_text(encoding='utf-8'), encoding='utf-8')
    (work / '.live-stamp').write_text(live_stamp(), encoding='utf-8')
    remember_config(f"Assistant: {'; '.join(result['changes'])[:300] or 'no change'}")
    stop_mcp_servers()
    start_downloads()
    return result


def discard_assistant_work():
    shutil.rmtree(work_folder(), ignore_errors=True)
