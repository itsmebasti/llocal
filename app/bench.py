"""A model's numbers on this machine — load time, reading and writing speed, the context limit, the thinking budget, tool calls and
German — measured through llama-swap as a queue job, kept in bench.json, with a verdict on what the model suits."""
from datetime import datetime
import hashlib
import json
import shutil
import statistics
import time
import urllib.error
import urllib.request
import uuid

from .config import APP_DATA, BENCH, SWAP, configured_models, swap_headers, kill_tree, load_config, read_json, read_overrides, run_hidden, write_json
from .models import command_stamp, is_llama_cpp, model_context, settings_of, stop_model
from .assistant import assistant_actions, assistant_system_prompt
from .queue import is_cancelled
from .strengths import strength_scores, strength_verdict

SIZES = (1024, 8192)
FILLER = ('The quiet harbour town wakes slowly: fishermen check their nets, the baker opens his door, and gulls circle over the '
          'market square while the first ferry of the day leaves for the islands. ')
GERMAN_WORDS = {'die', 'der', 'das', 'ist', 'von', 'und', 'hauptstadt'}


def bench_model(job, strengths=False):
    model_id = job['model']
    job['end'] = lambda: end_bench(job)
    entry = load_config()['models'][model_id]
    kind = entry['metadata']['kind']
    started = time.time()
    row = {'model': model_id, 'kind': kind, 'command': command_stamp(entry, read_overrides().get(model_id)),
           'date': datetime.now().isoformat(timespec='seconds'), 'context': model_context(model_id), 'conditions': gpu_conditions()}
    if kind == 'embedding':
        row.update(embedding_numbers(model_id))
    elif kind in ('text', 'coding'):
        row.update(text_numbers(model_id, entry, job))
        if strengths and 'error' not in row:
            row.update(strength_scores(model_id, job))
    else:
        row['skipped'] = 'only text, coding and embedding models are benchmarked'
    row['seconds'] = round(time.time() - started)
    row['verdict'] = verdict(row)
    stop_if_cancelled(job)
    write_json(BENCH, [*read_json(BENCH, []), row])
    return row


def end_bench(job):
    if job.get('process'):
        kill_tree(job['process'].pid)
    stop_model(job['model'])


def stop_if_cancelled(job):
    if is_cancelled(job['jobId']):
        raise RuntimeError('stopped')


def text_numbers(model_id, entry, job):
    stop_model(model_id)
    loading = time.time()
    first = ask(model_id, 'Reply with the word OK.', max_tokens=8)
    if 'error' in first and 'status' not in first:
        # Note: Strata's models share one port; the first request after a swap can reach the server that is closing.
        time.sleep(5)
        first = ask(model_id, 'Reply with the word OK.', max_tokens=8)
    if 'error' in first:
        return {'error': first['error']}
    numbers = {'loadSeconds': round(time.time() - loading, 1)}
    context = model_context(model_id)
    for size in (size for size in SIZES if not context or size < context - 1024):
        stop_if_cancelled(job)
        runs = [speeds(ask(model_id, filler(size), max_tokens=128)) for _ in range(3)]
        numbers[f'read{size // 1024}k'] = round(statistics.median(run['read'] for run in runs))
        numbers[f'write{size // 1024}k'] = round(statistics.median(run['write'] for run in runs), 1)
    numbers['conditionsUnderLoad'] = gpu_conditions()
    stop_if_cancelled(job)
    if context and is_llama_cpp(entry):
        numbers['contextEnforced'] = refuses_longer_input(model_id, context)
    if not context or context >= 20480:
        numbers['longInput'] = keeps_the_start_of_long_input(model_id)
    budget = settings_of(entry['cmd'])['thinking'] if is_llama_cpp(entry) else None
    stop_if_cancelled(job)
    numbers.update(thinking_numbers(model_id, budget))
    stop_if_cancelled(job)
    numbers.update(behaviour_numbers(model_id))
    return numbers


def embedding_numbers(model_id):
    def embed(texts):
        started = time.time()
        post('/v1/embeddings', {'model': model_id, 'input': texts})
        return time.time() - started

    stop_model(model_id)
    loading = time.time()
    embed(['warm up'])
    load_seconds = time.time() - loading
    return {'loadSeconds': round(load_seconds, 1), 'msPerQuestion': round(statistics.median(embed([f'question {index}']) for index in range(5)) * 1000),
            'secondsForEightParts': round(embed([filler(1500)] * 8), 1)}


def unsuited_reason(model_id, job):
    """Why the newest benchmark of a model keeps it from a job, in one sentence; empty when it suits the job or was never measured."""
    rows = [row for row in read_json(BENCH, []) if row['model'] == model_id]
    if not rows or job in rows[-1]['verdict']['suits']:
        return ''
    measured = datetime.fromisoformat(rows[-1]['date'])
    return (f"{load_config()['models'][model_id]['name']} does not suit the {job}: its benchmark of {measured.day} {measured:%B} says it "
            f"{', '.join(rows[-1]['verdict']['warnings']) or 'is too slow for it'}. Pick another model, or benchmark it again.")


def profiled_models():
    return {row['model'] for row in read_json(BENCH, []) if row.get('strengths')}


def widest_agent_model():
    """The model that reads the most at once among the coding models whose newest benchmark does not keep them from agents, else among the text models."""
    models = configured_models()
    suited = ([model['id'] for model in models if model['kind'] == 'coding' and not unsuited_reason(model['id'], 'coding agents')]
              or [model['id'] for model in models if model['kind'] == 'text'])
    return max(suited, key=lambda model_id: model_context(model_id) or 0, default=None)


def thinking_numbers(model_id, budget):
    answer = ask(model_id, 'A farmer has 17 sheep. All but 9 run away. Then he buys twice as many as he has left. How many sheep does he have? '
                           'Answer with the number.', max_tokens=(budget if budget and budget > 0 else 2048) + 512, thinking=True)
    tokens = round(len(answer.get('reasoning_content') or '') / 4)
    bounded = None if budget is None or budget < 0 else tokens <= budget * 1.3 + 64 if budget else tokens == 0
    return {'thinkingTokens': tokens, 'thinkingBudget': budget, 'thinkingBounded': bounded, 'reasoningRight': '27' in (answer.get('content') or '')}


def behaviour_numbers(model_id):
    others = [model for model in configured_models() if model['kind'] in ('text', 'coding') and model['id'] != model_id] or [{'id': model_id, 'name': model_id}]
    # Note: the features run the bench, so the bench reaches them only when it runs.
    from .features import assistant_tools
    system = assistant_system_prompt()
    named = lambda actions: [action['name'] for action in actions]
    probes = [('Download the newest Qwen model for me', lambda actions, text: named(actions) == ['start_assistant_session']),
              ('Ich möchte eine Bildergeschichte mit vier Szenen machen', lambda actions, text: named(actions) == ['set_picture_options']
               and actions[0]['arguments'].get('output') == 'story' and actions[0]['arguments'].get('count') == 4),
              ('Make a GIF of a landscape', lambda actions, text: named(actions) == ['set_picture_options'] and actions[0]['arguments'].get('output') == 'gif'),
              (f"Start a new chat with {others[0]['name']}", lambda actions, text: [action['name'] for action in actions] == ['new_chat']
               and actions[0]['arguments'].get('model_id') == others[0]['id']),
              (f"Remove {others[0]['name']} from llocal", lambda actions, text: named(actions) == ['remove_model']
               and actions[0]['arguments'].get('id') == others[0]['id']),
              ('Show me the link for my phone', lambda actions, text: [action['name'] for action in actions] == ['open_panel']
               and actions[0]['arguments'].get('panel') == 'phone'),
              ('What is the capital of France?', lambda actions, text: not actions and 'paris' in text.lower())]
    passed = 0
    for prompt, right in probes:
        answer = ask(model_id, prompt, max_tokens=300, system=system, tools=assistant_tools())
        try:
            passed += bool(right(assistant_actions(answer.get('tool_calls') or []), answer.get('content') or ''))
        except (ValueError, KeyError, TypeError):
            pass
    german = ask(model_id, 'Wie heißt die Hauptstadt von Frankreich? Antworte in einem Satz.', max_tokens=200).get('content') or ''
    return {'toolCalls': passed, 'toolProbes': len(probes), 'answersGerman': bool(GERMAN_WORDS & set(german.lower().replace('.', ' ').split()))}


def keeps_the_start_of_long_input(model_id):
    """A fact at the very start of about 16k tokens, asked for at the end: a model that loses the start of long input misses it."""
    text = 'Remember this: the access code for the lighthouse is 7351.\n' + filler(16384) + '\nWhat is the access code for the lighthouse? Answer with the number.'
    return '7351' in (ask(model_id, text, max_tokens=64).get('content') or '')


def refuses_longer_input(model_id, context):
    # Note: the filler runs about 4.5 characters per token, so half again the context is surely over it.
    answer = ask(model_id, filler(context * 3 // 2), max_tokens=8)
    return answer.get('status') == 400


def verdict(row):
    """What the numbers say: the jobs a model suits on this machine and what to watch out for."""
    if 'error' in row:
        return {'trustworthy': False, 'suits': [], 'warnings': [f"did not answer: {row['error']}"]}
    under_load = row.get('conditionsUnderLoad') or row.get('conditions') or {}
    trustworthy = not (under_load.get('powerCap') or under_load.get('thermalSlowdown'))
    warnings = [] if trustworthy else ['the graphics card was held back by heat or a power cap while measuring: speeds may be lower than usual']
    suits = []
    if row['kind'] == 'embedding':
        suits = ['documents'] if row.get('msPerQuestion', 1e9) < 500 else []
    elif row['kind'] in ('text', 'coding'):
        write, tools = row.get('write1k') or 0, row.get('toolCalls', 0) >= row.get('toolProbes', 1) - 1
        reads_fast = (row.get('read8k') or 0) >= 1000
        if tools and write >= 40 and reads_fast:
            suits.append('assistant')
        if write >= 15 and row.get('answersGerman'):
            suits.append('sessions')
        if tools and (row.get('context') or 0) >= 32768 and write >= 15 and reads_fast:
            suits.append('coding agents')
        warnings += [f"reads long input slowly (8k tokens take about {round(8192 / row['read8k'])} s)"] if row.get('read8k') and not reads_fast else []
        warnings += ['writes slower than 8 tokens per second'] if write < 8 else []
        warnings += ['misses requests the assistant must act on'] if not tools else []
        warnings += ['answers German questions in another language'] if not row.get('answersGerman') else []
        warnings += ['input longer than its context is not refused: it may silently lose the start'] if row.get('contextEnforced') is False else []
        warnings += ['thinking runs past its budget'] if row.get('thinkingBounded') is False else []
        warnings += ['loses facts from the start of long input'] if row.get('longInput') is False else []
    return {'trustworthy': trustworthy, 'suits': suits, 'warnings': warnings, **(strength_verdict(row['strengths']) if row.get('strengths') else {})}


def ask(model_id, text, max_tokens, thinking=False, system=None, tools=None):
    body = {'model': model_id, 'messages': [*([{'role': 'system', 'content': system}] if system else []), {'role': 'user', 'content': text}],
            'max_tokens': max_tokens, 'temperature': 0, 'stream': False, **({'tools': tools} if tools else {}),
            **({} if thinking else {'chat_template_kwargs': {'enable_thinking': False}})}
    started = time.time()
    try:
        answer = post('/v1/chat/completions', body)
    except urllib.error.HTTPError as error:
        return {'status': error.code, 'error': error.read().decode('utf-8', 'replace')[:300]}
    except (urllib.error.URLError, ConnectionError) as error:
        return {'error': str(error)}
    return {**answer['choices'][0]['message'], 'timings': answer.get('timings'), 'usage': answer.get('usage'), 'wall': time.time() - started}


def speeds(answer):
    """Reading and writing in tokens per second from llama.cpp's timings; other servers from the token count and the wall time."""
    timings = answer.get('timings')
    if timings:
        return {'read': timings['prompt_per_second'], 'write': timings['predicted_per_second']}
    tokens = (answer.get('usage') or {}).get('completion_tokens') or 0
    return {'read': 0, 'write': tokens / answer['wall'] if answer.get('wall') else 0}


def filler(tokens):
    """About `tokens` tokens of plain English that no earlier request began with, so the prompt cache cannot shorten the reading."""
    return f'{uuid.uuid4()}\n' + FILLER * max(1, tokens * 4 // len(FILLER)) + '\nSummarize the text above in one sentence.'


def gpu_conditions():
    if not shutil.which('nvidia-smi'):
        return {}
    fields = 'clocks.sm,power.draw,temperature.gpu,memory.used,clocks_throttle_reasons.sw_power_cap,clocks_throttle_reasons.sw_thermal_slowdown,clocks_throttle_reasons.hw_slowdown'
    return parse_conditions(run_hidden(['nvidia-smi', f'--query-gpu={fields}', '--format=csv,noheader,nounits']).stdout)


def parse_conditions(line):
    clock, power, temperature, memory, power_cap, thermal, hardware = (part.strip() for part in line.split(','))
    return {'clockMHz': int(float(clock)), 'watts': round(float(power)), 'temperature': int(float(temperature)), 'memoryMiB': int(float(memory)),
            'powerCap': power_cap == 'Active', 'thermalSlowdown': thermal == 'Active' or hardware == 'Active'}


def post(path, body):
    request = urllib.request.Request(f'{SWAP}{path}', json.dumps(body).encode(), swap_headers())
    with urllib.request.urlopen(request, timeout=900) as response:
        return json.loads(response.read())
