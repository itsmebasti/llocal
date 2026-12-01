import base64
import json
import os
import re
import uuid

import pytest

import app.chats
import app.comfy
from app.assistant import assistant_actions, assistant_system_prompt
from app.assistant_work import discard_assistant_work
from app.features import assistant_features, assistant_tools
from app.server import ASSISTANT_ROUNDS, LAST_LOOKUP
from app.config import HERE, PROMPT_BLOCK_INSTRUCTIONS, TITLE_INSTRUCTIONS, configured_models
from eval_cases import (ASSISTANT_CASES, CHAT_PROMPT_CASES, CHATS, COMBINE_CASES, EDIT_CASES, EXACT_CASES, NEXT_SCENE_CASES, PICTURE_CASES, STORY_CASES, TITLE_CASES, UPLOAD_CASES,
                        VIDEO_CASES)
from eval_runner import chat, comfy_text_writer

pytestmark = pytest.mark.eval
GERMAN_WORDS = {'ist', 'das', 'der', 'die', 'und', 'nicht', 'ein', 'eine', 'mit', 'für', 'sie', 'du', 'am', 'den'}
CAMERA_WORDS = r'camera|static|pan|dolly|handheld|tracking|zoom'
MEDIUM_WORDS = (r'\b(photo|photograph|photographic|portrait|still|cinematic|digital art|illustration|painting|drawing|poster|render|rendering|watercolou?r|sketch|artwork|design|print|engraving|collage|shot|close-up|view|scene'
                r'|comic|cartoon|oil|pastel|charcoal|gouache|linocut|woodcut|pixel art|3d)\b')


def case_id(case):
    return case['id'] if case.get('run', 1) == 1 else f"{case['id']}#{case['run']}"


def repeated(cases):
    """EVAL_RUNS=3 runs every case three times: a model answers differently each time, so a pass count beats one red case."""
    runs = int(os.environ.get('EVAL_RUNS', '1'))
    return [{**case, 'run': run} for case in cases for run in range(1, runs + 1)]


@pytest.fixture(scope='session')
def seeded_chats():
    for seeded in CHATS:
        app.chats.save_chat(seeded)


@pytest.fixture
def comfy_calls(eval_model, monkeypatch):
    calls = []
    monkeypatch.setattr(app.comfy, 'run_comfy_job', comfy_text_writer(eval_model['id'], calls))
    return calls


@pytest.mark.parametrize('case', repeated(CHAT_PROMPT_CASES), ids=case_id)
def test_chat_prompt_block(case, eval_model, judge):
    """A chat answer puts a picture prompt it writes into a ```prompt block, under which the page offers "Use as prompt"; other answers have none."""
    messages = [{'role': 'system', 'content': PROMPT_BLOCK_INSTRUCTIONS}, {'role': 'user', 'content': case['say']}]
    text = chat({'model': eval_model['id'], 'messages': messages, 'seed': 1}).get('content') or ''
    blocks = re.findall(r'```prompt[ \t]*\n(.*?)```', text, re.DOTALL)
    problems = ['no prompt block'] if case['block'] and not blocks else ['a prompt block where none belongs'] if not case['block'] and blocks else []
    judge(text, problems + (['an empty prompt block'] if any(not block.strip() for block in blocks) else []))


@pytest.mark.parametrize('case', repeated(ASSISTANT_CASES), ids=case_id)
def test_assistant(case, eval_model, seeded_chats, judge):
    """The rounds of one answer as the chat route runs them: the features run for real (Hugging Face is only read, the work copy is the test's)."""
    messages = [{'role': 'system', 'content': assistant_system_prompt()}, {'role': 'user', 'content': case['say']}]
    discard_assistant_work()
    features = assistant_features()
    actions = []
    for _ in range(ASSISTANT_ROUNDS):
        message = chat({'model': eval_model['id'], 'messages': messages, 'tools': assistant_tools(), 'seed': 1})
        calls = message.get('tool_calls') or []
        actions += assistant_actions(calls)
        lookups = [call for call in calls if call['function']['name'] in features]
        if not lookups:
            break
        messages += [{'role': 'assistant', 'content': message.get('content') or '', 'tool_calls': lookups},
                     *[{'role': 'tool', 'tool_call_id': call['id'], 'content': features[call['function']['name']][0].call(
                         call['function']['name'], json.loads(call['function']['arguments'] or '{}'))} for call in lookups]]
    else:
        message = chat({'model': eval_model['id'], 'messages': [*messages, {'role': 'user', 'content': LAST_LOOKUP}], 'seed': 1})
    text = message.get('content') or ''
    judge(f'actions: {json.dumps(actions, ensure_ascii=False)}\ntext: {text}', assistant_problems(case, actions, text))


@pytest.mark.parametrize('case', repeated(PICTURE_CASES), ids=case_id)
def test_picture_prompt(case, comfy_calls, judge):
    workflow = app.comfy.picture_workflow(case['words'], case.get('previous'), case['mode'], 'image-model', 1024, 1024, [1], None, 1.0, app.comfy.drawing_of({}))
    outputs, _ = app.comfy.run_comfy_job(workflow, None)
    caption = outputs['13']['text'][0]
    problems = refusal_problems(outputs) + caption_problems(caption, case.get('text'), 60, 450)
    problems += [f'subject {case["subject"]!r} missing'] if not mentions(caption, case['subject']) else []
    problems += [f'number {case["number"]!r} missing'] if 'number' in case and not mentions(caption, case['number']) else []
    problems += [f'{case["kept"]!r} from the previous caption dropped'] if 'kept' in case and not mentions(caption, case['kept']) else []
    problems += [f'German word {case["foreign"]!r} left in'] if 'foreign' in case and mentions(caption, case['foreign']) else []
    judge(caption, problems)


@pytest.mark.parametrize('case', repeated(EXACT_CASES), ids=case_id)
def test_picture_exact(case, judge):
    workflow = app.comfy.picture_workflow(case['words'], None, 'exact', 'image-model', 1024, 1024, [1], None, 1.0, app.comfy.drawing_of({}))
    drawn = workflow['4']['inputs']['text']
    problems = ['a prompt writer runs'] if any(node['class_type'] == 'TextGenerate' for node in workflow.values()) else []
    problems += ['the words reach the image model changed'] if drawn != case['words'] else []
    judge(drawn, problems)


@pytest.mark.parametrize('case', repeated(STORY_CASES), ids=case_id)
def test_story(case, comfy_calls, judge):
    captions = app.comfy.write_scenes({'count': case['scenes'], 'text': case['words'], 'promptHelp': 'details', 'jobId': None}, None)
    written = comfy_calls[-1]['output']
    scenes = app.comfy.scene_captions(written)
    problems = [f'{len(scenes)} scenes written for {case["scenes"]}'] if len(scenes) < case['scenes'] else []
    for number, caption in enumerate(captions, 1):
        problems += [f'scene {number}: {problem}' for problem in caption_problems(caption, None, 40, 250)]
        problems += [f'scene {number}: more than one line'] if '\n' in caption.strip() else []
        problems += [f'scene {number}: {case["recurring"]!r} missing'] if not mentions(caption, case['recurring']) else []
    judge('\n'.join(f'{number}. {caption}' for number, caption in enumerate(scenes, 1)), problems)


@pytest.mark.parametrize('case', repeated(NEXT_SCENE_CASES), ids=case_id)
def test_next_scene(case, comfy_calls, judge):
    captions = app.comfy.detail_scenes({'promptHelp': 'details', 'jobId': None}, case['lines'], None)
    problems = [f'{len(captions)} captions for {len(case["lines"])} lines'] if len(captions) != len(case['lines']) else []
    for number, caption in enumerate(captions, 1):
        problems += [f'scene {number}: {problem}' for problem in caption_problems(caption, None, 60, 450)]
        problems += [f'scene {number}: {word!r} missing' for word in case['recurring'] if not mentions(caption, word)]
    judge('\n\n'.join(f'{number}. {caption}' for number, caption in enumerate(captions, 1)), problems)


@pytest.mark.parametrize('case', repeated(VIDEO_CASES), ids=case_id)
def test_video_prompt(case, comfy_calls, judge):
    workflow = app.comfy.video_workflow(case['words'], 'details', 832, 480, 81, 16, 1, None, 'mp4')
    outputs, _ = app.comfy.run_comfy_job(workflow, None)
    prompt = outputs['13']['text'][0]
    problems = refusal_problems(outputs) + word_count_problems(prompt, 40, 250)
    problems += [f'subject {case["subject"]!r} missing'] if not mentions(prompt, case['subject']) else []
    problems += ['more than one paragraph'] if '\n\n' in prompt.strip() else []
    problems += ['no camera movement named'] if not re.search(CAMERA_WORDS, prompt, re.IGNORECASE) else []
    problems += [f'German word {case["foreign"]!r} left in'] if 'foreign' in case and mentions(prompt, case['foreign']) else []
    judge(prompt, problems)


@pytest.mark.parametrize('case', repeated(COMBINE_CASES), ids=case_id)
def test_combine(case, comfy_calls, judge):
    picture = (HERE / 'icon.png').read_bytes()
    workflow = app.comfy.combine_workflow(case['words'], 'details', [picture, picture], 1024, 1024, [1], app.comfy.drawing_of({'pictureModel': 'qwen'}))
    outputs, _ = app.comfy.run_comfy_job(workflow, None)
    instruction = outputs['13']['text'][0]
    problems = refusal_problems(outputs) + word_count_problems(instruction, 1, 60)
    problems += [f'{reference!r} missing' for reference in ('picture 1', 'picture 2') if reference not in instruction.lower()]
    problems += [f'{subject!r} missing' for subject in case['subjects'] if not mentions(instruction, subject)]
    problems += [f'"{case["text"]}" not kept verbatim in quotes'] if 'text' in case and f'"{case["text"]}"' not in straight_quotes(instruction) else []
    problems += [f'German word {case["foreign"]!r} left in'] if 'foreign' in case and mentions(instruction, case['foreign']) else []
    judge(instruction, problems)


@pytest.mark.parametrize('case', repeated(EDIT_CASES), ids=case_id)
def test_edit(case, comfy_calls, judge):
    picture = (HERE / 'icon.png').read_bytes()
    workflow = app.comfy.combine_workflow(case['words'], 'details', [picture], 1024, 1024, [1], app.comfy.drawing_of({'pictureModel': 'qwen'}))
    outputs, _ = app.comfy.run_comfy_job(workflow, None)
    instruction = outputs['13']['text'][0]
    problems = refusal_problems(outputs) + word_count_problems(instruction, 15, 100)
    problems += [f'{case["change"]!r} missing'] if not mentions(instruction, case['change']) else []
    problems += ['what stays is not named'] if not re.search(r'\b(keep|keeps|keeping|unchanged|preserve|as it is|as they are|remain)', instruction, re.IGNORECASE) else []
    problems += ['refers to a second picture'] if 'picture 2' in instruction.lower() else []
    problems += [f'"{case["text"]}" not kept verbatim in quotes'] if 'text' in case and f'"{case["text"]}"' not in straight_quotes(instruction) else []
    problems += [f'German word {case["foreign"]!r} left in'] if 'foreign' in case and mentions(instruction, case['foreign']) else []
    judge(instruction, problems)


@pytest.mark.parametrize('case', repeated(TITLE_CASES), ids=case_id)
def test_title(case, eval_model, judge):
    # Note: a text-only stand-in for paste_picture's title node: the picture is given as its caption, so any text model can answer.
    messages = [{'role': 'system', 'content': TITLE_INSTRUCTIONS}, {'role': 'user', 'content': f'What does this picture show?\n\nThe picture: {case["caption"]}'}]
    title = chat({'model': eval_model['id'], 'messages': messages, 'max_tokens': 24, 'temperature': 0})['content']
    judge(title, title_problems(title))


@pytest.mark.parametrize('case', repeated(UPLOAD_CASES), ids=case_id)
def test_upload(case, eval_model, comfy_calls, judge):
    if 'Vision' not in eval_model['badges']:
        pytest.skip(f"{eval_model['id']} reads no pictures; in llocal MOSS's own text model describes uploads")
    data = base64.b64encode((HERE / case['picture']).read_bytes()).decode()
    caption = app.comfy.paste_picture({'data': data, 'jobId': str(uuid.uuid4())})['caption']
    title = next(call['output'] for call in comfy_calls if call['node'] == '14')
    problems = caption_problems(caption, case['text'], 60, 450) + [f'title: {problem}' for problem in title_problems(title)]
    judge(f'title: {title}\ncaption: {caption}', problems)


def assistant_problems(case, actions, text):
    names = [action['name'] for action in actions]
    accepted = [case['action'], *(['show_chats'] if 'or_show' in case else [])]
    chosen = next((action for action in actions if action['name'] in accepted), None)
    arguments = chosen['arguments'] if chosen else None
    shown_instead = chosen is not None and chosen['name'] != case['action']
    model_ids = {model['id'] for model in configured_models()}
    chat_ids = {seeded['id'] for seeded in CHATS}
    problems = [f'expected no action, got {names}'] if case['action'] is None and names else []
    problems += [f'expected {case["action"]}, got {names or "no action"}'] if case['action'] and arguments is None else []
    problems += ['asked the assistant'] if 'start_assistant_session' in names and case['action'] != 'start_assistant_session' else []
    if arguments is not None and not shown_instead:
        problems += [f'{key} is {arguments.get(key)!r}, expected one of {values}' for key, values in case.get('equals', {}).items()
                     if arguments.get(key) not in values]
        problems += [f'{key} lacks {word!r}' for key, word in case.get('contains', {}).items() if word.lower() not in str(arguments.get(key, '')).lower()]
    if arguments is not None and ('chats' in case or shown_instead):
        expected = case['or_show'] if shown_instead else case['chats']
        shown = arguments.get('chat_ids') or []
        problems += [f'chat_ids {shown} are not a non-empty subset of {expected}'] if not shown or not set(shown) <= set(expected) else []
    problems += [f'unknown model id {action["arguments"]["model_id"]!r}' for action in actions
                 if 'model_id' in action['arguments'] and action['arguments']['model_id'] not in model_ids]
    problems += [f'unknown chat id {chat_id!r}' for action in actions for chat_id in [action['arguments'].get('chat_id'), *(action['arguments'].get('chat_ids') or [])]
                 if chat_id and chat_id not in chat_ids]
    problems += [f'answer mentions none of {case["mentions"]}'] if 'mentions' in case and not any(word in text.lower() for word in case['mentions']) else []
    problems += ['answer is not German'] if case.get('german') and not GERMAN_WORDS & set(re.findall(r'\w+', text.lower())) else []
    problems += ['wrote a [You did: …] line itself'] if '[You did' in text else []
    problems += ['neither an answer nor an action'] if not text.strip() and not actions else []
    return problems


def caption_problems(caption, quoted_text, fewest_words, most_words):
    problems = word_count_problems(caption, fewest_words, most_words)
    problems += ['does not start with the medium'] if not re.search(MEDIUM_WORDS, ' '.join(caption.split()[:12]), re.IGNORECASE) else []
    problems += ['does not end with a no-text note'] if not re.search(r'no (other )?text', ' '.join(caption.split()[-8:]), re.IGNORECASE) else []
    problems += [f'"{quoted_text}" not kept verbatim in quotes'] if quoted_text and f'"{quoted_text}"' not in straight_quotes(caption) else []
    problems += ['quality words'] if re.search(r'masterpiece|\b8k\b', caption, re.IGNORECASE) else []
    return problems


def title_problems(title):
    words = title.split()
    problems = [f'{len(words)} words'] if not 1 <= len(words) <= 8 else []
    problems += ['quotes'] if re.search(r'["“”]', title) else []
    problems += ['full stop'] if title.strip().endswith('.') else []
    problems += ['more than one line'] if '\n' in title.strip() else []
    return problems


def refusal_problems(outputs):
    try:
        app.comfy.written_text(outputs)
        return []
    except ValueError:
        return ['refused']


def word_count_problems(text, fewest, most):
    count = len(text.split())
    return [f'{count} words, expected {fewest} to {most}'] if not fewest <= count <= most else []


def mentions(text, word):
    return re.search(rf'\b{re.escape(word)}(s|es)?\b', text, re.IGNORECASE) is not None


def straight_quotes(text):
    return re.sub(r'[“”„]', '"', text)
