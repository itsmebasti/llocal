"""llocal's features as coding agents call them through its tool server: each has a name, a description, typed arguments and
the code that runs it inside the running llocal."""
from pathlib import Path
import json
import re
import urllib.request
import uuid

from .assistant import ASSISTANT_TOOLS
from .config import HERE, SWAP, image_model, swap_headers
from .mcp import function_definitions
from .queue import run_job
from .models import gguf_facts, gpu_now, model_statuses, ram_total
from .assistant_work import (apply_assistant_work, assistant_changes, assistant_overview, discard_assistant_work, hf_file_metadata, hf_files, hf_search,
                             load_agents, prepare_assistant_work, work_folder, work_is_current)
from .bench import bench_model
from .chats import session
from .comfy import make_picture, run_session_job
from .state import terminals
from .terminal import delegate
from .theme import set_theme

SHAPES = {'square': (1024, 1024), 'landscape': (1344, 768), 'portrait': (768, 1344)}
SESSION_FEATURES = ('this_pc', 'llocal_help')
ASSISTANT_FEATURES = ('search_models', 'model_files', 'fit', 'add_model', 'remove_model', 'set_theme')
RESERVED_MB = 1024
COMPUTE_MB = 400


def overview(arguments, asker):
    return {**assistant_overview(), 'agents': [{'id': agent_id, **agent} for agent_id, agent in load_agents().items()]}


def this_pc(arguments, asker):
    gpu = gpu_now()
    return {'graphicsCardGB': round(gpu['total'] / 1024) if gpu else None, 'ramGB': round(ram_total() / 1024),
            'models': [{key: model[key] for key in ('id', 'name', 'kind', 'note', 'badges', 'memory', 'status')} for model in model_statuses()]}


def llocal_help(arguments, asker):
    return {'help': (HERE / 'WIKI.md').read_text(encoding='utf-8')}


def search_models(arguments, asker):
    return {'repos': hf_search(arguments['words'])}


def model_files(arguments, asker):
    return hf_files(arguments['repo'])


def fit(arguments, asker):
    return {key: value for key, value in fit_estimate(arguments['repo'], arguments['file'], int(arguments.get('context') or 0)).items() if key != 'facts'}


def fit_estimate(repo, file, context):
    """Whether a GGUF file on Hugging Face fits this graphics card with the given context, from its size and its cache memory per token."""
    if not re.fullmatch(r'[\w.-]+/[\w.-]+', repo):
        raise ValueError('repo is a Hugging Face repo id like unsloth/Devstral-Small-2-24B-Instruct-2512-GGUF; a model file already on this PC is set up in an assistant session.')
    listed = {entry['file']: entry['gb'] for entry in hf_files(repo)['files']}
    if file not in listed:
        raise ValueError(f"{repo} has no file {file}; its files are {', '.join(listed) or 'none'}.")
    card = gpu_now()
    if card is None:
        raise ValueError('No NVIDIA graphics card was found, so there is nothing to fit the model into.')
    facts = gguf_facts(hf_file_metadata(repo, file))
    model_mb = round(listed[file] * 1024)
    context = context or facts['trainedContext'] or 8192
    context_mb = round(facts['contextBytesPerToken'] * context / 2**20)
    needed = model_mb + context_mb + COMPUTE_MB
    room = card['total'] - RESERVED_MB
    largest = max(0, (room - model_mb - COMPUTE_MB) * 2**20 // max(facts['contextBytesPerToken'], 1)) // 1024 * 1024
    verdict = 'fits' if needed <= room else 'tight' if needed <= card['total'] - 300 else 'too big'
    return {'verdict': verdict, 'neededMb': needed, 'cardMb': card['total'], 'modelMb': model_mb, 'contextMb': context_mb, 'context': context,
            'largestContext': min(largest, facts['trainedContext'] or largest), 'gb': listed[file], 'facts': facts}


def add_model(arguments, asker):
    """A model from Hugging Face becomes an entry in the prepared change: code builds its start command, name and badges and checks that it fits."""
    model_id, kind, context = arguments['id'], arguments['kind'], int(arguments['context'])
    if not re.fullmatch(r'[a-z0-9][a-z0-9-]*', model_id):
        raise ValueError('id takes small letters, digits and dashes, like qwen3coder or devstral-small.')
    if kind not in ('text', 'coding'):
        raise ValueError('kind is "text" or "coding".')
    config = prepared_config()
    if model_id in config['models']:
        raise ValueError(f"The id {model_id} is taken; the ids in use are {', '.join(config['models'])}.")
    estimate = fit_estimate(arguments['repo'], arguments['file'], context)
    if estimate['verdict'] == 'too big':
        raise ValueError(f"{arguments['file']} with {context} tokens of context needs about {estimate['neededMb']} MB, more than the "
                         f"{estimate['cardMb']} MB card has; the largest context that fits is {estimate['largestContext']}, or pick a smaller file.")
    template = next(entry for entry in config['models'].values() if entry['cmd'].startswith('${llama-server}'))
    facts = estimate['facts']
    command = (f"${{llama-server}} -m ${{env.LOCALAPPDATA}}\\llama.cpp\\models\\{arguments['file']} --alias {model_id}"
               f"{' --spec-type draft-mtp --spec-draft-n-max 2' if facts['mtp'] else ''} -ctk q8_0 -ctv q8_0 -c {context}")
    config['models'][model_id] = {
        'name': arguments.get('name') or facts['name'], 'cmd': command, 'ttl': template.get('ttl', 0), 'proxy': template['proxy'],
        'metadata': {'kind': kind, 'note': arguments.get('note') or 'Added by an agent; not measured yet.', 'badges': [*facts['badges'], f'{context // 1024}k context'],
                     'download': {'repo': arguments['repo'], 'file': arguments['file'], 'gb': estimate['gb']}}}
    return with_checked_change(config, {'fit': {key: estimate[key] for key in ('verdict', 'neededMb', 'cardMb', 'largestContext')}})


def remove_model(arguments, asker):
    config = prepared_config()
    if arguments['id'] not in config['models']:
        raise ValueError(f"There is no model {arguments['id']}; the ids are {', '.join(config['models'])}.")
    if arguments['id'] == (image_model() or {}).get('id'):
        raise ValueError('Pictures and video are built for this entry; it cannot be removed.')
    del config['models'][arguments['id']]
    return with_checked_change(config, {})


def prepared_config():
    """The work copy's models; a copy older than the live files starts over, unless an assistant session works in it."""
    in_use = any((terminal.get('session') or {}).get('assistant') for terminal in list(terminals.values()))
    if not work_folder().exists() or not (work_is_current() or in_use):
        prepare_assistant_work()
    return json.loads((work_folder() / 'models.yaml').read_text(encoding='utf-8'))


def with_checked_change(config, extra):
    (work_folder() / 'models.yaml').write_text(json.dumps(config, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    result = assistant_changes(work_folder())
    if not result['valid']:
        raise ValueError(result['problem'])
    return {**result, **extra, 'next': 'Show the changes to the user; apply puts them into place and starts the downloads, discard drops them.'}


def apply(arguments, asker):
    return apply_assistant_work()


def discard(arguments, asker):
    discard_assistant_work()
    return {'discarded': True}


def bench(arguments, asker):
    job = {'jobId': str(uuid.uuid4()), 'text': f"benchmark {arguments['model']}", 'model': arguments['model'], 'kind': 'bench'}
    return run_job(job, lambda: bench_model(job, strengths=bool(arguments.get('strengths'))))


def ask_model(arguments, asker):
    """One question to another local model, answered as a queue job; the answer comes back as text."""
    job = {'jobId': str(uuid.uuid4()), 'text': arguments['question'][:80], 'model': arguments['model'], 'kind': 'chat'}

    def answer():
        request = urllib.request.Request(f'{SWAP}/v1/chat/completions', json.dumps({
            'model': arguments['model'], 'max_tokens': 4000, 'messages': [{'role': 'user', 'content': arguments['question']}]}).encode(),
            swap_headers())
        with urllib.request.urlopen(request, timeout=3600) as response:
            return {'answer': json.load(response)['choices'][0]['message']['content']}

    return run_job(job, answer)


def draw_picture(arguments, asker):
    """A picture from llocal's picture model as a queue job, in a session of its own; with a file, also as a PNG there (relative to the asking session's folder)."""
    shape, help = arguments.get('shape') or 'square', arguments.get('prompt_help') or 'details'
    if shape not in SHAPES:
        raise ValueError('shape is square, landscape or portrait.')
    if help not in ('exact', 'details', 'creative'):
        raise ValueError('prompt_help is exact (draw these words), details (llocal adds details) or creative.')
    target = Path(arguments['file']) if arguments.get('file') else None
    if target and not target.is_absolute():
        if asker not in terminals:
            raise ValueError('file is a full path here, since no agent session asks; or leave it out.')
        target = Path(terminals[asker]['session']['folder']) / target
    width, height = SHAPES[shape]
    request = {'jobId': str(uuid.uuid4()), 'session': str(uuid.uuid4()), 'text': arguments['prompt'], 'output': 'png', 'promptHelp': help,
               'width': width, 'height': height, 'count': 1}
    result = run_session_job(request, make_picture)
    if target:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(session['pictures'].media(result['name']))
    return {'picture': result['name'], 'session': request['session'], **({'file': str(target)} if target else {})}


def colors(arguments, asker):
    return set_theme(arguments.get('mode'), arguments.get('accent'))


def text(description):
    return {'type': 'string', 'description': description}


FEATURES = {
    'this_pc': {'description': ('This PC and the models installed in llocal: the graphics card\'s and the RAM\'s size in GB, and every model with its kind, '
                                'note, tags, the memory in MB it used on the graphics card and in RAM, and its status (ready: loaded and running now). Call it when a question depends on this machine, '
                                'like whether a model fits or which installed one suits a task, instead of asking the user.'),
                'arguments': {}, 'required': [], 'run': this_pc},
    'llocal_help': {'description': 'llocal\'s help text: how to use the app you run in, its features and settings. Call it for questions about llocal.',
                    'arguments': {}, 'required': [], 'run': llocal_help},
    'overview': {'description': 'Show the models, coding agents, tool servers and assistant skills llocal has now.', 'arguments': {}, 'required': [], 'run': overview},
    'search_models': {'description': 'Search Hugging Face for GGUF models; returns repos with their download counts.',
                      'arguments': {'words': text('Search words, like "Qwen3 Coder 30B" or "Devstral".')}, 'required': ['words'], 'run': search_models},
    'model_files': {'description': "List a Hugging Face repo's GGUF files with their sizes in GB.",
                    'arguments': {'repo': text('The repo id, like "unsloth/Devstral-Small-2-24B-Instruct-2512-GGUF".')}, 'required': ['repo'], 'run': model_files},
    'fit': {'description': ("Check whether a GGUF file fits this graphics card with a context size, before downloading it: 'fits', 'tight' or 'too big', "
                            'the memory it needs and the largest context that fits.'),
            'arguments': {'repo': text('The Hugging Face repo id.'), 'file': text('The .gguf file name as model_files lists it.'),
                          'context': {'type': 'integer', 'description': 'Context size in tokens, like 32768; the trained size if left out.'}},
            'required': ['repo', 'file'], 'run': fit},
    'add_model': {'description': ('Prepare adding a GGUF model from Hugging Face (a file already on this PC goes to an assistant session): llocal checks the file and the fit and builds the whole entry. Returns the '
                                  'changes; nothing is downloaded or changed until apply.'),
                  'arguments': {'id': text('A short id: small letters, digits and dashes, like "devstral".'),
                                'repo': text('The Hugging Face repo id, like "unsloth/Devstral-Small-2-24B-Instruct-2512-GGUF"; never a file on this PC.'),
                                'file': text('The .gguf file name.'), 'kind': text('"text" for chatting, "coding" for coding agents.'),
                                'context': {'type': 'integer', 'description': 'Context size in tokens; fit tells the largest that fits.'},
                                'name': text('The name shown on its card; read from the file if left out.'),
                                'note': text('One sentence for its card about what it is good for.')},
                  'required': ['id', 'repo', 'file', 'kind', 'context'], 'run': add_model},
    'remove_model': {'description': 'Prepare removing a model by its id; nothing changes until apply.', 'arguments': {'id': text('The model id.')},
                     'required': ['id'], 'run': remove_model},
    'apply': {'description': 'Put the prepared changes into place: writes the config, restarts the tool servers and starts the downloads.',
              'arguments': {}, 'required': [], 'run': apply},
    'discard': {'description': 'Drop the prepared changes.', 'arguments': {}, 'required': [], 'run': discard},
    'set_theme': {'description': ("Set llocal's colors; the page changes at once. llocal keeps the accent readable by making it lighter or darker "
                                  'where the background needs it.'),
                  'arguments': {'mode': text('"light", "dark" or "system" (as Windows is set).'),
                                'accent': text('The color of buttons and highlights as #rrggbb, like "#1f5c3a" for dark green, or "default" for llocal\'s own.')},
                  'required': [], 'run': colors},
    'draw_picture': {'description': ("Draw a picture with llocal's picture model; it waits for the graphics card (a minute or more) and shows up as a "
                                     'session in llocal. With file, it is also saved there as a PNG.'),
                     'arguments': {'prompt': text('What the picture shows, in plain words.'), 'shape': text('"square", "landscape" or "portrait"; square if left out.'),
                                   'prompt_help': text('"details" (llocal writes a detailed picture prompt from yours, the default), "exact" or "creative".'),
                                   'file': text("Where to save the PNG: a path in this project's folder, like images/hero.png.")},
                     'required': ['prompt'], 'run': draw_picture, 'seconds': 3600},
    'bench': {'description': ('Measure an installed model on this machine: load time, reading and writing speed, context, thinking, tool calls, German; '
                              'with strengths also math, knowledge, science and code (half an hour or more). Waits for the graphics card.'),
              'arguments': {'model': text('The model id.'), 'strengths': {'type': 'boolean', 'description': 'Also run the public test sets.'}},
              'required': ['model'], 'run': bench, 'seconds': 4 * 3600},
    'ask_model': {'description': ('Ask another local model one question and get its answer, for example a second opinion, a translation or a review. '
                                  'Waits for the graphics card; another model is loaded if needed.'),
                  'arguments': {'model': text('The id of a local text or coding model.'), 'question': text('The whole question with everything it needs.')},
                  'required': ['model', 'question'], 'run': ask_model, 'seconds': 3600},
    'delegate': {'description': ('Hand a self-contained task to another agent session in this project folder, on this or another local model. It waits '
                                 "for the graphics card in llocal's queue and works on its own; its answer arrives in this session as a message when it "
                                 'ends, so end your turn after delegating unless you have other work. Write the task with everything the other agent needs.'),
                 'arguments': {'task': text('The task in full: goal, files, constraints, and what to answer with.'),
                               'model': text("The id of a local text or coding model (see overview); this session's model if left out.")},
                 'required': ['task'], 'run': delegate},
}


def run_feature(name, arguments, asker):
    if name not in FEATURES:
        raise ValueError(f"There is no feature \"{name}\"; the features are {', '.join(FEATURES)}.")
    feature = FEATURES[name]
    unknown = sorted(set(arguments) - set(feature['arguments']))
    missing = [key for key in feature['required'] if not arguments.get(key)]
    if unknown or missing:
        raise ValueError(f"{name} takes {', '.join(feature['arguments']) or 'no arguments'}"
                         f"{'; unknown: ' + ', '.join(unknown) if unknown else ''}{'; missing: ' + ', '.join(missing) if missing else ''}.")
    return feature['run'](arguments, asker)


class FeatureServer:
    """llocal's features in the shape of a tool server for a chat; a refusal comes back as its sentence."""

    def call(self, name, arguments):
        try:
            result = json.dumps(run_feature(name, arguments, None), ensure_ascii=False)
        except ValueError as refused:
            result = str(refused)
        return result


def assistant_features():
    return features_named(ASSISTANT_FEATURES)


def session_features():
    """What every session's model may look up on request: this PC with its models, and llocal's help."""
    return features_named(SESSION_FEATURES)


def features_named(names):
    server = FeatureServer()
    return {tool['name']: (server, tool) for tool in feature_tools() if tool['name'] in names}


def assistant_tools():
    """What the assistant chat can call: the actions the page runs and the features it looks things up and prepares changes with."""
    return ASSISTANT_TOOLS + function_definitions(assistant_features())


def feature_tools():
    return [{'name': name, 'description': feature['description'],
             'inputSchema': {'type': 'object', 'properties': feature['arguments'], 'required': feature['required']}} for name, feature in FEATURES.items()]
