from pathlib import Path
import ctypes
from ctypes import wintypes
import json
import os
import re
import secrets
import subprocess
import urllib.request
import winreg


HERE = Path(__file__).resolve().parents[1]
os.environ['LLOCAL_HOME'] = str(HERE)
PORT = int(os.environ.get('LLOCAL_PORT', 7878))
SWAP_PORT = int(os.environ.get('LLOCAL_SWAP_PORT', 8100))
SWAP = f'http://127.0.0.1:{SWAP_PORT}'
SWAP_EXE = Path(os.environ['LOCALAPPDATA']) / 'llama-swap' / 'llama-swap.exe'
APP_DATA = Path(os.environ['LOCALAPPDATA']) / 'llocal'
DEFAULTS = HERE / 'defaults'
CONFIG = APP_DATA / 'models.yaml'
AGENTS = APP_DATA / 'agents.yaml'
MCP = APP_DATA / 'mcp.yaml'
SKILLS = HERE / 'skills'
LLAMA_CPP = Path(os.environ['LOCALAPPDATA']) / 'llama.cpp'
LLAMA_SERVER_EXE = LLAMA_CPP / 'bin' / 'llama-server.exe'
FIT_PARAMS = LLAMA_CPP / 'bin' / 'llama-fit-params.exe'
MODELS_DIR = LLAMA_CPP / 'models'
HUGGING_FACE = 'https://huggingface.co'
OLLAMA_LIBRARY = 'https://registry.ollama.ai/v2/library'
FILE_TYPE_BITS = {0: 32, 1: 16, 2: 4, 3: 4, 7: 8, 8: 5, 9: 5, 10: 2, 11: 3, 12: 3, 13: 3, 14: 4, 15: 4, 16: 5, 17: 5, 18: 6, 19: 2, 20: 2,
                  21: 2, 22: 3, 23: 3, 24: 1, 25: 4, 26: 3, 27: 3, 28: 2, 29: 2, 30: 4, 31: 2, 32: 16}
PICTURES = APP_DATA / 'pictures'
CHATS = APP_DATA / 'chats'
HISTORY = APP_DATA / 'history.json'
SPEEDS = APP_DATA / 'speeds.json'
BENCH = APP_DATA / 'bench.json'
MEMORY = APP_DATA / 'memory.json'
SWAP_CONFIG = APP_DATA / 'swap.yaml'
SETTINGS = APP_DATA / 'settings.json'
AGENT_SESSIONS = APP_DATA / 'agent-sessions.json'
DOCUMENTS = APP_DATA / 'documents'
PHONE_PORT = 7880
OVERRIDES = APP_DATA / 'overrides.json'
ANSI_ESCAPES = re.compile(r'\x1b\[[0-9;?]*[A-Za-z]')
MEDIA_TYPES = {'png': 'image/png', 'mp4': 'video/mp4', 'gif': 'image/gif'}
VIDEO_NEGATIVE_PROMPT = ('色调艳丽，过曝，静态，细节模糊不清，字幕，风格，作品，画作，画面，静止，整体发灰，最差质量，低质量，JPEG压缩残留，丑陋的，残缺的，'
                         '多余的手指，画得不好的手部，画得不好的脸部，畸形的，毁容的，形态畸形的肢体，手指融合，静止不动的画面，杂乱的背景，三条腿，背景人很多，倒着走')
NEGATIVE_PROMPT = 'nsfw, worst quality, bad anatomy, watermark, jpeg artifact'
COMPACT_INSTRUCTIONS = (
    'Write notes on the conversation so far, for yourself, so you can continue it without the original messages: what the user '
    'wants and has asked for, what was decided or answered, facts, names, numbers, file and picture names exactly as written, and '
    'what is still open. Plain text, at most 400 words, no preamble and no closing words.'
)
PICTURE_PROMPT_INSTRUCTIONS = (
    'You are a prompt engineer for an image generation model. The user sends a short, casual request in German, English or '
    'another language. Expand it into a detailed, self-contained English caption that goes straight into the image model.\n\n'
    'Output only the caption. No title, preamble, explanation, alternatives or questions.\n\n'
    'Start with the medium and the subject, for example "Photograph of ...", "Watercolor illustration of ...", "Poster of ...". '
    'Describe the finished picture as it looks, never as an instruction to an editor.\n\n'
    'Keep everything the user specifies: subjects, their number, actions, clothing, style, era, composition, colors and exclusions. '
    'Add only plausible visual detail the user left open: setting, framing, light, palette, texture and atmosphere. '
    'Never add new people or real names.\n\n'
    'Text in the picture: only when the user asks for written words, such as a sign, title, label or words in quotes. A request '
    'that only names a subject is never text to show. When text is asked for, keep the user\'s wording verbatim in its original '
    'language inside double quotes, and say where it sits, its size, typeface and color. The caption\'s last words are exactly '
    '"no other text" when it shows written words, and exactly "no text" when it shows none; nothing follows them.\n\n'
    'Write 150 to 300 words of flowing natural language in two or three paragraphs, ordered the way the eye moves through the picture. '
    'No tag lists and no quality words such as "masterpiece" or "8k".\n\n'
    'When a previous caption is given, the request is a change to that picture. Copy the previous caption word for word wherever '
    'the change does not touch it, including framing, light and colors unless the change is about them, and drop what is removed. '
    'Describe whatever the change adds or alters with the same care as a new picture: concrete appearance, pose, expression, '
    'materials and textures, how the light falls on it and how it fits into the scene. Rewrite every sentence the change makes wrong.'
)
NEXT_SCENE_INSTRUCTIONS = (
    '\n\nThe pictures form a story. When a previous scene is given, the request is the next scene, not a change to the previous '
    'picture. Copy the people, animals and recurring objects from the previous scene word for word: their appearance, hair, '
    'clothing and colors, unless the request changes them. Keep the same medium, style and palette. Write the moment, the place, '
    'the framing and the light new from the request, and leave out everything from the previous scene that no longer fits there.'
)
DESCRIBE_INSTRUCTIONS = (
    'You write captions for an image generation model. Describe the picture you are given as a detailed, self-contained English '
    'caption that would let the model draw it again. Output only the caption.\n\n'
    'Start with the medium and the subject, for example "Photograph of ...", "Watercolor illustration of ...". Describe what is '
    'visible: subjects, their number, poses, clothing, setting, framing, light, palette, texture and atmosphere. Never name real people.\n\n'
    'Text in the picture: quote it verbatim in double quotes and say where it sits, then end the caption with "no other text". '
    'If there is no text, end the caption with "no text".\n\n'
    'Write 150 to 300 words of flowing natural language, ordered the way the eye moves through the picture.'
)
VIDEO_PROMPT_INSTRUCTIONS = (
    'You are a prompt engineer for a video generation model. The user sends a short, casual request in German, English or another '
    'language. Expand it into one English paragraph of 80 to 150 words for a short clip. Output only the prompt.\n\n'
    'Describe the subject and the setting, then what moves and how, as it happens during the clip, and the camera: static, slow pan, '
    'dolly-in, handheld. Keep everything the user specifies. Add only plausible detail the user left open. Never add real names.\n\n'
    'When a picture is given, the clip starts from exactly that picture: keep its subject, setting, colors and style, and describe '
    'only the motion that brings it to life.'
)
COMBINE_INSTRUCTIONS = (
    'You tidy up a request for combining numbered pictures into one new picture. The user writes in German, English or another '
    'language. Rewrite it as one clear English instruction of at most 60 words, for example "Put the cat from picture 1 on the sofa '
    'from picture 2": which person, object or place comes from which picture and what happens. Keep every reference to a picture '
    'by its number exactly ("picture 1", "picture 2"). Keep everything the user asks for. Only when the user asks for written words '
    '(a sign, a title, words in quotes), keep them verbatim; never ask for other text in the picture. Output only the instruction.'
)
EDIT_INSTRUCTIONS = (
    'You tidy up a request to change a picture, for an image editing model that sees the picture. The user writes in German, '
    'English or another language. Rewrite it as one clear English instruction of 30 to 100 words. First describe the change as '
    'the finished picture should show it, concretely: for "make it rain", rain falling in visible streaks, wet ground mirroring '
    'the light, an overcast sky. Then name what stays, for example "Keep the composition, the camera framing and everything '
    'else exactly as it is." Change only what the user asks for. Only when the user asks for written words (a sign, a title, '
    'words in quotes), keep them verbatim in quotes; never ask for other text in the picture. Output only the instruction.'
)
STORY_INSTRUCTIONS = (
    'You plan a picture story. Your whole reply is one JSON array of strings, one string per scene: it starts with [ and ends '
    'with ], with no words before or after it. The user describes a story in German, English or another language and says how '
    'many scenes it should have; the array has exactly that many strings. Split the story into that many moments that tell it '
    'in order.\n\n'
    'Each string is a self-contained English caption for an image generation model of 80 to 160 words. Its first words are the '
    'medium and the subject, for example "Watercolor illustration of an old baker ..."; the framing (wide shot, close-up) comes '
    'later in the caption, never first. Then the moment, the place and what each character does. Describe recurring characters, '
    'animals and places with the same words in every scene (appearance, clothing, colors, distinctive features), and keep the '
    'same medium, style, palette and light across scenes unless the story changes them, so the pictures look like one series. '
    'Call characters what the user calls them ("the baker", "the girl"); never invent names. Never put text in the pictures unless '
    'the user asks for it. The last two words of every caption are "no text".\n\n'
    'Remember: only the JSON array, exactly the requested number of strings, nothing else.'
)
SUMMARY_INSTRUCTIONS = (
    'You get the requests a user made for a picture, in order: the first one created it (or describes a pasted picture), each '
    'later one changed it, and a video or GIF step describes motion. Write one request that would create the final result '
    'directly. Merge them; a later request overrides an earlier one, and something taken back is left out. Describe motion only '
    'when the last step is a video or GIF. Keep the user\'s language and casual tone, and words meant to appear in the picture '
    'verbatim. Output only the request, at most 60 words.'
)
CREATIVE_INSTRUCTIONS = (
    '\n\nThe request may be only a word or a short idea. Treat it as a starting point and invent a complete, striking picture '
    'around it: a fitting medium and style, a concrete scene with a moment of story, an interesting composition, light and mood. '
    'Whatever the user did specify still stays exactly as given, and the caption still ends with exactly "no text", or "no other text" '
    'when it shows written words.'
)


def read_json(path, default):
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else default


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1), encoding='utf-8')


def run_hidden(command):
    return subprocess.run(command, capture_output=True, text=True, errors='replace', creationflags=subprocess.CREATE_NO_WINDOW)


def assistant_files():
    return {'models.yaml': CONFIG, 'agents.yaml': AGENTS, 'mcp.yaml': MCP, 'ASSISTANT.md': HERE / 'ASSISTANT.md'}


def load_config():
    return json.loads(CONFIG.read_text(encoding='utf-8'))


def configured_models():
    return [{'id': model_id, 'name': entry['name'], 'checkEndpoint': entry.get('checkEndpoint', '/health'), **entry['metadata']}
            for model_id, entry in load_config()['models'].items()]


def listed_agents():
    return read_json(AGENTS, {}).get('agents', {})


def default_models():
    """The model each role uses: the user's picks in settings.json under `defaults`, else the first model of the fitting kind."""
    picked = read_settings().get('defaults', {})
    models = configured_models()
    ids = {model['id'] for model in models}

    def choose(pick, kinds):
        return pick if pick in ids else next((model['id'] for kind in kinds for model in models if model['kind'] == kind), None)

    return {'assistant': choose(picked.get('assistant'), ('text', 'coding')), 'chat': choose(picked.get('chat'), ('text', 'coding')),
            'picture': choose(picked.get('picture'), ('image',)), 'embedding': choose(picked.get('embedding'), ('embedding',)),
            'describer': choose(picked.get('describer'), ('vision',)), 'autocomplete': choose(picked.get('autocomplete'), ('autocomplete',)),
            'agents': {agent_id: choose(picked.get('agents', {}).get(agent_id), ('coding',)) for agent_id in listed_agents()}}


def set_default(role, model_id, agent_id=None):
    settings = read_settings()
    defaults = settings.get('defaults', {})
    defaults = {**defaults, 'agents': {**defaults.get('agents', {}), agent_id: model_id}} if agent_id else {**defaults, role: model_id}
    write_settings({**settings, 'defaults': defaults})


def embedding_model():
    return model_entry(default_models()['embedding'])


def image_model():
    return model_entry(default_models()['picture'])


def model_entry(model_id):
    if model_id is None:
        return None
    entry = load_config()['models'][model_id]
    return {'id': model_id, **entry, **entry['metadata']}


def model_by_id(model_id):
    return next(model for model in configured_models() if model['id'] == model_id)


def api_key():
    """The key llama-swap and the llama.cpp servers want (ADR-0087): LLOCAL_API_KEY of this Windows user, made once and kept in the user's environment."""
    if not os.environ.get('LLOCAL_API_KEY'):
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, 'Environment') as environment:
            try:
                key = winreg.QueryValueEx(environment, 'LLOCAL_API_KEY')[0]
            except FileNotFoundError:
                key = secrets.token_urlsafe(32)
                winreg.SetValueEx(environment, 'LLOCAL_API_KEY', 0, winreg.REG_SZ, key)
                announce_environment_change()
        os.environ['LLOCAL_API_KEY'] = key
    return os.environ['LLOCAL_API_KEY']


def announce_environment_change():
    # Note: without this broadcast, programs started from Explorer see the new variable only after the next sign-in.
    ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, 'Environment', 0x0002, 5000, ctypes.byref(wintypes.DWORD()))


def user_environment():
    """The Windows user's own environment variables as they are now, so a key set after llocal started reaches llama-swap at its next start."""
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, 'Environment') as environment:
        count = winreg.QueryInfoKey(environment)[1]
        values = [winreg.EnumValue(environment, index) for index in range(count)]
    return {name: os.path.expandvars(value) for name, value, kind in values if kind in (winreg.REG_SZ, winreg.REG_EXPAND_SZ)}


def swap_headers():
    return {'Content-Type': 'application/json', 'Authorization': f'Bearer {api_key()}'}


def swap_call(path, body=None, timeout=10):
    request = urllib.request.Request(SWAP + path, json.dumps(body).encode() if body is not None else None, swap_headers())
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def is_answering_on_port(port):
    try:
        urllib.request.urlopen(f'http://127.0.0.1:{port}/', timeout=1)
        return True
    except urllib.error.HTTPError:
        return True
    except (urllib.error.URLError, OSError):
        return False


def kill_tree(pid):
    run_hidden(['taskkill', '/T', '/F', '/PID', str(pid)])


KILL_ON_JOB_CLOSE = 0x2000
BREAKAWAY_OK = 0x800
EXTENDED_LIMIT_INFORMATION = 9
job_handle = []


class BasicLimits(ctypes.Structure):
    _fields_ = [('perProcessUserTime', ctypes.c_int64), ('perJobUserTime', ctypes.c_int64), ('limitFlags', wintypes.DWORD),
                ('minimumWorkingSet', ctypes.c_size_t), ('maximumWorkingSet', ctypes.c_size_t), ('activeProcesses', wintypes.DWORD),
                ('affinity', ctypes.c_size_t), ('priorityClass', wintypes.DWORD), ('schedulingClass', wintypes.DWORD)]


class ExtendedLimits(ctypes.Structure):
    _fields_ = [('basic', BasicLimits), ('io', ctypes.c_uint64 * 6), ('processMemory', ctypes.c_size_t), ('jobMemory', ctypes.c_size_t),
                ('peakProcessMemory', ctypes.c_size_t), ('peakJobMemory', ctypes.c_size_t)]


def tie_children_to_this_process():
    """Every process llocal starts, and theirs, ends when llocal's process ends, also on a crash or a kill: a Windows job closed with it."""
    kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    job = kernel32.CreateJobObjectW(None, None)
    limits = ExtendedLimits()
    limits.basic.limitFlags = KILL_ON_JOB_CLOSE | BREAKAWAY_OK
    if not (job and kernel32.SetInformationJobObject(wintypes.HANDLE(job), EXTENDED_LIMIT_INFORMATION, ctypes.byref(limits), ctypes.sizeof(limits))
            and kernel32.AssignProcessToJobObject(wintypes.HANDLE(job), wintypes.HANDLE(kernel32.GetCurrentProcess()))):
        raise OSError(ctypes.get_last_error(), "could not tie llocal's child processes to it")
    job_handle.append(job)


def open_for_user(command):
    """A program the user keeps after llocal ends (a browser, a folder window) starts outside llocal's job."""
    return subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_BREAKAWAY_FROM_JOB)


def listening_pids(ports):
    script = ('Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue | Where-Object { @(%s) -contains $_.LocalPort } '
              '| Select-Object -ExpandProperty OwningProcess -Unique') % ','.join(str(port) for port in ports)
    result = run_hidden(['powershell', '-NoProfile', '-Command', script])
    return [int(line) for line in result.stdout.split() if line.strip().isdigit()]


def read_overrides():
    return read_json(OVERRIDES, {})


DOCUMENT_PART_INSTRUCTIONS = (
    'You index one part of a long document so that questions about it can be answered later. Summarize the part in at most 60 words of '
    'plain language, keeping names, numbers, dates and the terms the text itself uses. Then, on a new line, write "Keywords:" with up to '
    'eight keywords. Output only the summary and the keywords, in the language of the text.'
)
DOCUMENT_WHOLE_INSTRUCTIONS = (
    'You get a whole document. Write an overview of at most 150 words in its language: what the document is and its main points. '
    'Output only the overview.'
)
DOCUMENT_OVERVIEW_INSTRUCTIONS = (
    'You get the part summaries of a document, in order. Write an overview of at most 150 words in the language of the summaries: what '
    'the document is, its main points, and in which parts they are (say "part 3"). Output only the overview.'
)
TOOL_INSTRUCTIONS = (
    'Today is {today}. You can use tools, for example to search the web and read pages. Use them when a question needs current '
    'facts, details you are not sure about, or the content of a specific page; answer directly when you already know. '
    'Search sparingly: two or three well-aimed searches beat ten, since search engines block rapid repeated requests; at most six '
    'searches and eight page reads per answer. After using web results, name the pages you relied on with their links.'
)


def read_settings():
    return read_json(SETTINGS, {})


def write_settings(settings):
    write_json(SETTINGS, settings)


TEXT_ENCODER = {'class_type': 'CLIPLoader', 'inputs': {'clip_name': 'qwen3.5_9b_w4a8_gptq.safetensors', 'type': 'moss_image', 'device': 'default'}}
FOUR_STEP_LORA = 'moss_image_sft_4step_v2.0.safetensors'
ADJUSTABLE_SAMPLING = {'moss': {'steps': 25, 'cfg': 2.5, 'sampler': 'er_sde', 'cache': True}, 'qwen-full': {'steps': 40, 'cfg': 1, 'sampler': 'euler'}}
FIXED_SAMPLING = {'moss-fast': {'steps': 4, 'cfg': 1, 'sampler': 'euler', 'cache': False}, 'qwen': {'steps': 8, 'cfg': 1, 'sampler': 'euler', 'cache': False}}
FAST_STEPS = ((1.2, 4), (2.5, 6), (float('inf'), 8))
QWEN_IMAGE = {'model': 'qwen_image_2.1_turbo_int8_convrot.safetensors', 'fullModel': 'qwen_image_2.1_int8_convrot.safetensors', 'textEncoder': 'qwen3vl_8b_w4a8.safetensors', 'vae': 'qwen_image_2.1_vae_bf16.safetensors',
              'sigmas': '1.0, 0.978453, 0.95418, 0.926626, 0.89508, 0.845148, 0.704534, 0.414568, 0'}
ADD_FEATURE_PROMPT = ('The user asked the llocal assistant for something llocal cannot do yet: {feature} Build it into llocal, the project in this folder. '
                      'Read CLAUDE.md first; search ARCHITECTURE.md and the code for what you need instead of reading them whole, your memory is short. '
                      'When a model should be able to call it too, make it a feature in app/features.py, tested like tests/unit/test_features.py. '
                      'Say in a few lines what you will build, then build it with its tests and docs, and commit. You run inside the terminal of llocal itself: '
                      'never close or restart llocal and never run code that stops its processes; when your change needs a restart, say so at the end.')
LOOK_FURTHER_REQUEST = ('llocal has just updated what it can. Look further than its update list, as the skill look-for-updates says: '
                        'newer versions of the models here and what is left for the user.')
PROMPT_BLOCK_INSTRUCTIONS = ('When you write a prompt for a picture or a video, put only the prompt in a code block marked prompt (```prompt), '
                             'one block per prompt: llocal shows a button under it that sends it to its picture model.')
STORY_SCENE_PREFIX = ('Draw a new picture for the next scene of a story: the same character as in picture 1, in the same illustration style, '
                      'but in a new place, pose and view, with nothing of the background of picture 1. The scene: ')
FOLLOW_UP_INSTRUCTIONS = ('Suggest the three messages the user is most likely to send next in this conversation. Each is one short line in the user\'s '
                          'own voice and language, at most 12 words, a natural next step (a follow-up question, a change, the next task). The user asks or tells; '
                          'never write what the assistant would ask the user. Answer only with the three lines, no numbering, no quotes.')
CONTINUE_INSTRUCTIONS = ('You finish what someone is typing to an AI assistant. Reply with only the words that come next, at most 8, never repeating the text and in its '
                         'language. Examples:\n"draw a dog running" -> " on a beach at sunset"\n"Wie spät ist es" -> " gerade in Tokio?"\n"How do I" -> " reverse a list in Python?"')
TITLE_INSTRUCTIONS = 'Answer with a title of at most five English words for the picture. Output only the title, without quotes or a full stop.'
COMFY_CLIENT = 'llocal'
COMFY_STAGES = {'1': 'loading the model', '2': 'loading the model', '3': 'loading the model', '30': 'loading the model', '12': 'loading the prompt writer',
                '11': 'writing the picture prompt', '13': 'writing the picture prompt', '4': 'reading the prompt', '20': 'reading the picture',
                '35': 'loading the model', '39': 'reading the prompt', '7': 'drawing', '37': 'drawing', '8': 'finishing', '38': 'finishing', '9': 'saving'}
ASSISTANT_INSTRUCTIONS = (
    'You are the llocal assistant, built into llocal, an app that runs AI models on this PC. '
    'Questions about how llocal works or which model fits: answer them from the help text and the model list, in words, without tools. '
    'To remove a model, or to add one from an exact Hugging Face repo id the user writes (like unsloth/Devstral-Small-2-24B-Instruct-2512-GGUF, often with a '
    'quantization like Q4_K_M), do it here: look it up '
    'with model_files and fit, then prepare it with add_model or remove_model, and say in one sentence what you '
    'prepared; the user applies it with the button under your answer. When a call is refused, read the sentence and fix the call. '
    'To find a model (whether one exists, the newest or best one, a size or quantization), search here with search_models, look at the files of the '
    'best matches with model_files and check one with fit; then answer with the repo ids and files you found, and add one only when the user asks, '
    'with add_model as above. Questions and searches are always answered here, never in an assistant session. '
    'A model file already on this PC (a path like C:\\models\\…gguf) is added in an assistant session. '
    'For everything else the user wants installed or changed (MCP servers, coding agents), call start_assistant_session with their request in their '
    'words; a terminal session opens in which the user and you work it out, and nothing changes before the user agrees there. '
    'Opening the Settings panel alone does nothing. '
    'Lines in square brackets like [You did: …] at the start of a user message are '
    'records of what your tools did after your previous answer; never write such lines yourself: to act, call a tool. '
    'Use a tool only when the user asks you to do something in the app: open, find, show or start a chat, pick a model, open a panel, '
    'set picture options, start a private session, open a coding agent session (start_session), update everything (update_everything), '
    'find, add or remove a model (the steps above), or set up or change coding agents and MCP tool servers (start_assistant_session). '
    'Only when nothing in llocal does what the user asks (no tool of yours, no assistant session, no button in the help text), call offer_feature, so a coding agent can build it. '
    'When the user asks for something one of your tools does, in any language, call it at once instead of asking whether to; saying they want to make '
    'something the app makes ("I want a picture story with four scenes") is such a request. '
    'Keep answers short and plain, in the language the user writes in. Use only ids that appear below. '
    'When you recommend a model, say in one sentence why.\n\n# Help text\n{wiki}\n\n# Models\n{models}\n\n# Coding agents\n{agents}\n\n# Chats, newest first\n{chats}\n\n# Right now\nToday is {today}.\n{live}'
)
