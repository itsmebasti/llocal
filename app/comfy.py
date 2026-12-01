from datetime import datetime
from pathlib import Path
import base64
import json
import random
import re
import secrets
import socket
import struct
import time
import urllib.request

from .config import COMBINE_INSTRUCTIONS, COMFY_CLIENT, COMFY_STAGES, ADJUSTABLE_SAMPLING, CREATIVE_INSTRUCTIONS, EDIT_INSTRUCTIONS, FAST_STEPS, FIXED_SAMPLING, FOUR_STEP_LORA, NEGATIVE_PROMPT, NEXT_SCENE_INSTRUCTIONS, PICTURE_PROMPT_INSTRUCTIONS, QWEN_IMAGE, STORY_SCENE_PREFIX, STORY_INSTRUCTIONS, SUMMARY_INSTRUCTIONS, TEXT_ENCODER, VIDEO_NEGATIVE_PROMPT, VIDEO_PROMPT_INSTRUCTIONS, image_model
from .state import active_jobs, interrupters, job_previews
from .console import add_console_line
from .pictures import picture_name
from .chats import change_chat, delete_picture, insert_after_prompt, session
from .describe import declines, describe, describer_model
from .queue import is_cancelled, run_job, stop_job
from .models import failure_text, load_model


def comfy_address():
    return image_model()['proxy']


def comfy_call(path, body=None):
    request = urllib.request.Request(comfy_address() + path, json.dumps(body).encode() if body else None, {'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.read()
    except urllib.error.HTTPError as error:
        raise RuntimeError(f'ComfyUI refused it: {error.read().decode()[:800]}') from None


def picture_workflow(request_text, previous_caption, prompt_help, image_model, width, height, seeds, source_png, denoise, drawing):
    """A new picture, or a change of one redrawn partly from itself (denoise below 1), as `drawing` says (see drawing_of): by MOSS, or by
    Qwen-Image for new pictures only (Qwen changes a picture by editing it, see combine_workflow)."""
    exact = prompt_help == 'exact'
    user_message = request_text if not previous_caption else f'Previous caption:\n{previous_caption}\n\nChange requested:\n{request_text}'
    instructions = PICTURE_PROMPT_INSTRUCTIONS + (CREATIVE_INSTRUCTIONS if prompt_help == 'creative' else '')
    writer_nodes = {} if exact else text_nodes(user_message, instructions, 1024)
    if drawing['model'].startswith('qwen'):
        return {**writer_nodes, **({} if exact else {'2': TEXT_ENCODER}), **qwen_nodes(request_text if exact else ['11', 0], {}, 1024, width, height, seeds, drawing)}
    latent_nodes = {
        '20': {'class_type': 'LlocalImageFromBase64', 'inputs': {'data': base64.b64encode(source_png).decode()}},
        '21': {'class_type': 'ImageScale', 'inputs': {'image': ['20', 0], 'upscale_method': 'lanczos', 'width': width, 'height': height, 'crop': 'center'}},
        '6': {'class_type': 'VAEEncode', 'inputs': {'pixels': ['21', 0], 'vae': ['3', 0]}},
    } if source_png else {
        '6': {'class_type': 'EmptyFlux2LatentImage', 'inputs': {'width': width, 'height': height, 'batch_size': 1}},
    }
    fast = drawing['model'] == 'moss-fast'
    cache = {'16': {'class_type': 'EasyCache', 'inputs': {'model': ['1', 0], 'reuse_threshold': 0.2, 'start_percent': 0.15, 'end_percent': 0.95,
                                                          'verbose': False}}} if drawing['cache'] else {}
    return {
        **writer_nodes,
        '1': {'class_type': 'UNETLoader', 'inputs': {'unet_name': image_model, 'weight_dtype': 'default'}},
        **({'10': {'class_type': 'LoraLoaderModelOnly', 'inputs': {'model': ['1', 0], 'lora_name': FOUR_STEP_LORA, 'strength_model': 1}}} if fast else {}),
        **cache,
        '2': TEXT_ENCODER,
        '3': {'class_type': 'VAELoader', 'inputs': {'vae_name': 'flux2-vae_small.safetensors'}},
        '4': {'class_type': 'CLIPTextEncode', 'inputs': {'clip': ['2', 0], 'text': request_text if exact else ['11', 0]}},
        '5': {'class_type': 'CLIPTextEncode', 'inputs': {'clip': ['2', 0], 'text': NEGATIVE_PROMPT}},
        **latent_nodes,
        **{node: value for index, seed in enumerate(seeds) for node, value in drawing_nodes(index, seed, denoise, drawing).items()},
    }


def text_nodes(prompt, instructions, max_length, clip='2', image=None, sampling=True):
    generate, preview = '11', '13'
    sampling_inputs = {'sampling_mode': 'on', 'sampling_mode.temperature': 0.7, 'sampling_mode.top_k': 64, 'sampling_mode.top_p': 0.95,
                       'sampling_mode.min_p': 0.05, 'sampling_mode.repetition_penalty': 1.05, 'sampling_mode.seed': random.randrange(2**31)} if sampling else {'sampling_mode': 'off'}
    return {
        generate: {'class_type': 'TextGenerate', 'inputs': {
            'clip': [clip, 0], 'prompt': prompt, 'max_length': max_length, **sampling_inputs, **({'image': [image, 0]} if image else {}),
            'thinking': False, 'use_default_template': True, 'mtp': 'auto', 'system_prompt': instructions}},
        preview: {'class_type': 'PreviewAny', 'inputs': {'source': [generate, 0]}},
    }


def with_written_prompt(workflow, job_id, words):
    """Runs only the text model's part of a workflow first, so a refusal costs seconds instead of a whole render: the workflow then draws from the
    written prompt, or from the user's words as they are when the text model declined. Returns the workflow to draw, its prompt and whether it declined."""
    if '13' not in workflow:
        return workflow, words, False
    written, _ = run_comfy_job(subgraph(workflow, '13'), job_id)
    text = written['13']['text'][0]
    declined = declines(text)
    prompt = words if declined else text
    if declined:
        add_console_line('[llocal] the text model would not write the prompt; drawing from the words as they are')
    drawing = {node: {**value, 'inputs': {key: prompt if item == ['11', 0] else item for key, item in value['inputs'].items()}}
               for node, value in workflow.items() if node not in ('11', '13')}
    return drawing, prompt, declined


def subgraph(workflow, node):
    """The node and every node it takes an input from."""
    needed, waiting = set(), [node]
    while waiting:
        current_node = waiting.pop()
        if current_node not in needed:
            needed.add(current_node)
            waiting += [item[0] for item in workflow[current_node]['inputs'].values() if isinstance(item, list) and len(item) == 2 and item[0] in workflow]
    return {key: value for key, value in workflow.items() if key in needed}


def written_text(outputs):
    text = outputs['13']['text'][0]
    if declines(text):
        raise ValueError(f'The text model refused this request. It wrote: {text[:300]}')
    return text


def drawing_nodes(index, seed, denoise, drawing):
    suffix = f's{index}' if index else ''
    model = ['10', 0] if drawing['model'] == 'moss-fast' else ['16', 0] if drawing['cache'] else ['1', 0]
    return {
        f'7{suffix}': {'class_type': 'KSampler', 'inputs': {'model': model, 'positive': ['4', 0], 'negative': ['5', 0], 'latent_image': ['6', 0], 'seed': seed,
                                                          'steps': drawing['steps'], 'cfg': drawing['cfg'], 'sampler_name': drawing['sampler'],
                                                          'scheduler': 'simple', 'denoise': denoise}},
        f'8{suffix}': {'class_type': 'VAEDecode', 'inputs': {'samples': [f'7{suffix}', 0], 'vae': ['3', 0]}},
        f'9{suffix}': {'class_type': 'LlocalImageToBase64', 'inputs': {'images': [f'8{suffix}', 0]}},
    }


def drawing_of(request):
    """The model choice of a request and how it samples: MOSS and Qwen-Image in full take the request's steps, guidance and sampler (MOSS also
    its step cache); the 4-step LoRA and Qwen-Image Turbo sample as they were distilled, the LoRA with more steps for bigger pictures
    (FAST_STEPS, by its author)."""
    model = request.get('pictureModel') or 'moss'
    if model in ADJUSTABLE_SAMPLING:
        sampling = {'cache': False, **{key: default if request.get(key) is None else request[key] for key, default in ADJUSTABLE_SAMPLING[model].items()}}
    else:
        megapixels = int(request.get('width') or 1024) * int(request.get('height') or 1024) / 2**20
        steps = next(steps for limit, steps in FAST_STEPS if megapixels <= limit) if model == 'moss-fast' else FIXED_SAMPLING[model]['steps']
        sampling = {**FIXED_SAMPLING[model], 'steps': steps}
    return {'model': model, **sampling}


def first_seeds(request, count, start_seed):
    """A fixed seed from the request counts up for each picture; otherwise the first is the changed picture's seed or random, the rest random."""
    fixed = request.get('seed')
    if fixed is not None:
        return [(int(fixed) + index) % 2**32 for index in range(count)]
    return [start_seed if start_seed is not None else random.randrange(2**32)] + [random.randrange(2**32) for _ in range(count - 1)]


def make_picture(request):
    if request['output'] == 'story':
        return make_story(request)
    if request['output'] != 'png':
        return make_video(request)
    if request.get('references'):
        return combine_pictures(request)
    store = session['pictures']
    edited_name = request.get('edit')
    edited = store.info(edited_name) if edited_name else None
    count = int(request.get('count') or 1)
    seeds = first_seeds(request, count, edited['seed'] if edited else None)
    width, height = snap_to_grid(request['width']), snap_to_grid(request['height'])
    drawing = drawing_of(request)
    qwen_edit = bool(edited) and drawing['model'].startswith('qwen')
    denoise = float(request['changeStrength']) if edited and not qwen_edit else 1.0
    source_png = store.media(edited_name) if qwen_edit or denoise < 1 else None
    workflow = (combine_workflow(request['text'], request['promptHelp'], [source_png], width, height, seeds, drawing) if qwen_edit
                else picture_workflow(request['text'], edited and edited['caption'], request['promptHelp'], image_model()['imageModel'],
                                      width, height, seeds, source_png, denoise, drawing))
    workflow, caption, declined = with_written_prompt(workflow, request['jobId'], request['text'])
    base = picture_name(request['text'])
    names = [base + (f' {index + 1}' if count > 1 else '') for index in range(count)]

    def info(slot, place, caption, seconds):
        return {'request': request['text'], 'promptHelp': request['promptHelp'], 'caption': caption, 'seed': seeds[slot], 'width': width,
                'height': height, 'editedFrom': edited_name, 'changeStrength': denoise if edited and not qwen_edit else None, 'seconds': seconds,
                'created': datetime.now().isoformat(timespec='seconds'), 'format': 'png', **picture_drawing(drawing),
                **({'variant': place + 1} if count > 1 else {}), **({'variantOf': names[0]} if place and not edited else {}),
                **({'writerDeclined': True} if declined else {})}

    name_of = {}

    def save_drawn():
        """Each picture is saved with its picture prompt and shown in its session as soon as it is drawn, under the next free name, so the newest
        comes last in its batch (ComfyUI finishes them in any order); its time follows when all are done."""
        drawn = list(zip(job_previews.get(request['jobId'], []), active_jobs[request['jobId']].get('previewSlots', [])))
        if len(drawn) == len(name_of):
            return
        for preview, slot in drawn[len(name_of):]:
            name_of[slot] = names[len(name_of)]
            store.save(name_of[slot], preview, info(slot, names.index(name_of[slot]), caption, None))
        active_jobs[request['jobId']]['saved'] = len(name_of)
        show_pictures(request, [name for name in names if name in name_of.values()])

    outputs, seconds = run_comfy_job(workflow, request['jobId'], save_drawn)
    for slot in range(count):
        if slot not in name_of:
            name_of[slot] = next(name for name in names if name not in name_of.values())
        png = base64.b64decode(outputs[f"9{f's{slot}' if slot else ''}"]['png_base64'][0])
        store.save(name_of[slot], png, info(slot, names.index(name_of[slot]), caption, round(seconds / count)))
    return {'name': names[0], 'names': names}


def make_story(request):
    store = session['pictures']
    start_name = request.get('edit')
    start = store.info(start_name) if start_name else None
    lines = [line.strip() for line in request['text'].splitlines() if line.strip()]
    exact = request['promptHelp'] == 'exact'
    one_line_per_scene = exact or len(lines) > 1
    captions = lines if exact else detail_scenes(request, lines, start) if one_line_per_scene else write_scenes(request, start)
    seed = first_seeds(request, 1, start['seed'] if start else None)[0]
    width, height = snap_to_grid(request['width']), snap_to_grid(request['height'])
    base = picture_name(request['text'])
    names = []
    previous = start_name
    for index, caption in enumerate(captions):
        active_jobs[request['jobId']]['scene'] = index + 1
        # Note: each scene takes the one before as its reference picture, so people, places and style carry over from scene to scene.
        scene_seed = (seed + index) % 2**32
        drawing = qwen_drawing(request) if previous else drawing_of(request)
        workflow = (combine_workflow(STORY_SCENE_PREFIX + caption, 'exact', [store.media(previous)], width, height, [scene_seed], drawing) if previous
                    else picture_workflow(caption, None, 'exact', image_model()['imageModel'], width, height, [scene_seed], None, 1.0, drawing))
        outputs, seconds = run_comfy_job(workflow, request['jobId'])
        name = f'{base} scene {index + 1}'
        scene_request = lines[index] if one_line_per_scene else request['text'] if index == 0 else f"{request['text']} (scene {index + 1})"
        info = {'request': scene_request, 'promptHelp': request['promptHelp'], 'caption': caption,
                'seed': scene_seed, 'width': width, 'height': height, 'editedFrom': previous, 'changeStrength': None, 'story': index + 1,
                'seconds': seconds, 'created': datetime.now().isoformat(timespec='seconds'), 'format': 'png', **picture_drawing(drawing)}
        store.save(name, base64.b64decode(outputs['9']['png_base64'][0]), info)
        names.append(name)
        show_pictures(request, list(names))
        previous = name
    return {'name': names[0], 'names': names}


def detail_scenes(request, lines, start):
    instructions = PICTURE_PROMPT_INSTRUCTIONS + (CREATIVE_INSTRUCTIONS if request['promptHelp'] == 'creative' else '') + NEXT_SCENE_INSTRUCTIONS
    captions = []
    previous = start and start['caption']
    for line in lines:
        user_message = line if not previous else f'Previous scene:\n{previous}\n\nNext scene:\n{line}'
        writer = {
            '2': TEXT_ENCODER,
            **text_nodes(user_message, instructions, 1024),
        }
        written, _ = run_comfy_job(writer, request['jobId'])
        text = written['13']['text'][0]
        previous = line if declines(text) else text
        captions.append(previous)
    return captions


def write_scenes(request, start):
    scenes = int(request['count'])
    task = f"Number of scenes: {scenes}\nStory: {request['text']}"
    if start:
        task += f"\nThe story continues from an existing picture; write the {scenes} scenes that follow it. Its caption:\n{start['caption']}"
    writer = {'2': TEXT_ENCODER, **text_nodes(task, STORY_INSTRUCTIONS, 3000)}
    # Note: ComfyUI only takes UUIDs as job ids; reusing the story's id is safe because each finished job is deleted from its history.
    written, _ = run_comfy_job(writer, request['jobId'])
    text = written['13']['text'][0]
    captions = scene_captions(text)
    if not text.strip(' []\n'):
        raise ValueError('The text model planned no scene for this story (it wrote an empty list), which usually means it would not write it. '
                         'Write one line per scene with "Use my words exactly", which draws your words without it.')
    if len(captions) < scenes:
        raise ValueError(f'The text model did not write a usable scene list; send the story again. It wrote: {text[:400]}')
    return captions[:scenes]


def scene_captions(text):
    if '[' in text and ']' in text:
        try:
            return with_closing_note([str(caption) for caption in json.loads(text[text.index('['):text.rindex(']') + 1])])
        except ValueError:
            pass
    numbered = re.findall(r'^\s*(?:scene\s*)?\d+[.:)]\s*(.+?)\s*$', text, re.IGNORECASE | re.MULTILINE)
    paragraphs = [re.sub(r'^\s*scene\s*\d+[.:)]\s*', '', part.strip(), flags=re.IGNORECASE) for part in re.split(r'\n\s*\n', text)]
    return with_closing_note(numbered if len(numbered) > 1 else [part for part in paragraphs if len(part.split()) >= 10 or is_text_note(part)])


def with_closing_note(captions):
    """A "no text" written as an item of its own after the scenes belongs at the end of every scene."""
    if len(captions) < 2 or not is_text_note(captions[-1]):
        return captions
    note = captions[-1].strip().rstrip('.')
    return [caption if re.search(r'no (other )?text\.?$', caption, re.IGNORECASE) else f"{caption.rstrip().rstrip('.')}, {note}" for caption in captions[:-1]]


def is_text_note(caption):
    return bool(re.fullmatch(r'\s*no (other )?text\.?\s*', caption, re.IGNORECASE))


def combine_pictures(request):
    store = session['pictures']
    references = [Path(name).name for name in request['references']]
    seed = random.randrange(2**32)
    width, height = snap_to_grid(request['width']), snap_to_grid(request['height'])
    drawing = qwen_drawing(request)
    workflow = combine_workflow(request['text'], request['promptHelp'], [store.media(name) for name in references], width, height, [seed], drawing)
    workflow, caption, declined = with_written_prompt(workflow, request['jobId'], request['text'])
    outputs, seconds = run_comfy_job(workflow, request['jobId'])
    name = picture_name(request['text'])
    info = {'request': request['text'], 'promptHelp': request['promptHelp'], 'caption': caption, 'seed': seed, 'width': width, 'height': height,
            'editedFrom': None, 'references': references, 'changeStrength': None, 'seconds': seconds,
            'created': datetime.now().isoformat(timespec='seconds'), 'format': 'png', **picture_drawing(drawing), **({'writerDeclined': True} if declined else {})}
    store.save(name, base64.b64decode(outputs['9']['png_base64'][0]), info)
    return {'name': name, **info}


def qwen_drawing(request):
    """Pictures drawn from refs are always drawn by Qwen-Image: in full with the request's sampling when the request chose it, otherwise Turbo."""
    return drawing_of(request if request.get('pictureModel') == 'qwen-full' else {'pictureModel': 'qwen'})


def picture_drawing(drawing):
    """What a picture's info keeps of how it was drawn."""
    return {'pictureModel': drawing['model'], 'steps': drawing['steps'], 'cfg': drawing['cfg'], 'sampler': drawing['sampler'], 'cache': drawing['cache']}


def combine_workflow(request_text, prompt_help, reference_pngs, width, height, seeds, drawing):
    """Qwen-Image 2.1 (Turbo or full, as `drawing` says) draws from the reference pictures (one reference: an edit of it); MOSS's text model,
    the prompt writer, only tidies the words first."""
    exact = prompt_help == 'exact'
    # Note: every reference lengthens what the model attends to at each step, so three or more are scaled smaller.
    resolution = snap_to_grid(1024 * min(1.0, 2 / len(reference_pngs)) ** 0.5, 32)
    reference_nodes = {f'4{index}0': {'class_type': 'LlocalImageFromBase64', 'inputs': {'data': base64.b64encode(png).decode()}}
                       for index, png in enumerate(reference_pngs)}
    images = {f'images.image_{index + 1}': [f'4{index}0', 0] for index in range(len(reference_pngs))}
    instructions = EDIT_INSTRUCTIONS if len(reference_pngs) == 1 else COMBINE_INSTRUCTIONS
    writer_nodes = {} if exact else {'33': TEXT_ENCODER, **text_nodes(request_text, instructions, 300, clip='33', sampling=False)}
    return {**reference_nodes, **writer_nodes, **qwen_nodes(request_text if exact else ['11', 0], images, resolution, width, height, seeds, drawing)}


def qwen_nodes(prompt, images, resolution, width, height, seeds, drawing):
    """Turbo runs the fixed schedule it was distilled for; the full model the template's simple schedule over its steps."""
    full = drawing['model'] == 'qwen-full'
    sigmas = ({'class_type': 'BasicScheduler', 'inputs': {'model': ['31', 0], 'scheduler': 'simple', 'steps': drawing['steps'], 'denoise': 1}} if full
              else {'class_type': 'ManualSigmas', 'inputs': {'sigmas': QWEN_IMAGE['sigmas']}})
    shared = {
        '28': {'class_type': 'EmptyLatentImage', 'inputs': {'width': width, 'height': height, 'batch_size': 1}},
        '30': {'class_type': 'UNETLoader', 'inputs': {'unet_name': QWEN_IMAGE['fullModel' if full else 'model'], 'weight_dtype': 'default'}},
        '31': {'class_type': 'QwenImage21Cache', 'inputs': {'model': ['30', 0], 'device': 'auto', 'dtype': 'default'}},
        '35': {'class_type': 'CLIPLoader', 'inputs': {'clip_name': QWEN_IMAGE['textEncoder'], 'type': 'qwen_image', 'device': 'default'}},
        '34': {'class_type': 'VAELoader', 'inputs': {'vae_name': QWEN_IMAGE['vae']}},
        '39': {'class_type': 'TextEncodeQwenImage21', 'inputs': {'clip': ['35', 0], 'prompt': prompt, 'negative_prompt': '', 'vae': ['34', 0],
                                                                  'resolution': resolution, **images}},
        '32': {'class_type': 'CFGGuider', 'inputs': {'model': ['31', 0], 'positive': ['39', 0], 'negative': ['39', 1], 'cfg': drawing['cfg']}},
        '27': {'class_type': 'KSamplerSelect', 'inputs': {'sampler_name': drawing['sampler']}},
        '26': sigmas,
    }
    drawings = {}
    for index, seed in enumerate(seeds):
        suffix = f's{index}' if index else ''
        drawings |= {
            f'36{suffix}': {'class_type': 'RandomNoise', 'inputs': {'noise_seed': seed}},
            f'37{suffix}': {'class_type': 'SamplerCustomAdvanced', 'inputs': {'noise': [f'36{suffix}', 0], 'guider': ['32', 0], 'sampler': ['27', 0],
                                                                              'sigmas': ['26', 0], 'latent_image': ['28', 0]}},
            f'38{suffix}': {'class_type': 'VAEDecode', 'inputs': {'samples': [f'37{suffix}', 0], 'vae': ['34', 0]}},
            f'9{suffix}': {'class_type': 'LlocalImageToBase64', 'inputs': {'images': [f'38{suffix}', 0]}},
        }
    return {**shared, **drawings}


def make_video(request):
    store = session['pictures']
    source_name = request.get('edit')
    source = store.info(source_name) if source_name else None
    width, height = snap_to_grid(request['width'], 32), snap_to_grid(request['height'], 32)
    seed = random.randrange(2**32)
    fps = int(request['fps'])
    clip_seconds = min(5.0, max(0.5, float(request['clipSeconds'])))
    # Note: Wan 2.2 compresses 4 frames into one latent, so the frame count must be 4 * n + 1.
    frames = 4 * max(1, round(clip_seconds * fps / 4)) + 1
    workflow = video_workflow(request['text'], request['promptHelp'], width, height, frames, fps, seed,
                              store.media(source_name) if source else None, request['output'])
    workflow, caption, declined = with_written_prompt(workflow, request['jobId'], request['text'])
    outputs, seconds = run_comfy_job(workflow, request['jobId'])
    name = picture_name(request['text'])
    info = {'request': request['text'], 'promptHelp': request['promptHelp'], 'caption': caption, 'seed': seed,
            'width': width, 'height': height, 'editedFrom': source_name, 'changeStrength': None,
            'seconds': seconds, 'created': datetime.now().isoformat(timespec='seconds'), 'format': request['output'],
            'fps': fps, 'clipSeconds': clip_seconds, **({'writerDeclined': True} if declined else {})}
    store.save(name, base64.b64decode(outputs['9']['video_base64'][0]), info)
    return {'name': name, **info}


def video_workflow(request_text, prompt_help, width, height, frames, fps, seed, source_png, output):
    exact = prompt_help == 'exact'
    instructions = VIDEO_PROMPT_INSTRUCTIONS + (CREATIVE_INSTRUCTIONS if prompt_help == 'creative' else '')
    source_nodes = {
        '20': {'class_type': 'LlocalImageFromBase64', 'inputs': {'data': base64.b64encode(source_png).decode()}},
        '21': {'class_type': 'ImageScale', 'inputs': {'image': ['20', 0], 'upscale_method': 'lanczos', 'width': width, 'height': height, 'crop': 'center'}},
    } if source_png else {}
    source_input = {'start_image': ['21', 0]} if source_png else {}
    writer_nodes = {} if exact else {'12': TEXT_ENCODER, **text_nodes(request_text, instructions, 600, clip='12', image='20' if source_png else None)}
    return {
        **source_nodes,
        **writer_nodes,
        '1': {'class_type': 'UNETLoader', 'inputs': {'unet_name': 'wan2.2_ti2v_5B_fp16.safetensors', 'weight_dtype': 'default'}},
        '30': {'class_type': 'ModelSamplingSD3', 'inputs': {'model': ['1', 0], 'shift': 8}},
        '2': {'class_type': 'CLIPLoader', 'inputs': {'clip_name': 'umt5_xxl_fp8_e4m3fn_scaled.safetensors', 'type': 'wan', 'device': 'default'}},
        '3': {'class_type': 'VAELoader', 'inputs': {'vae_name': 'wan2.2_vae.safetensors'}},
        '4': {'class_type': 'CLIPTextEncode', 'inputs': {'clip': ['2', 0], 'text': request_text if exact else ['11', 0]}},
        '5': {'class_type': 'CLIPTextEncode', 'inputs': {'clip': ['2', 0], 'text': VIDEO_NEGATIVE_PROMPT}},
        '6': {'class_type': 'Wan22ImageToVideoLatent', 'inputs': {'vae': ['3', 0], 'width': width, 'height': height, 'length': frames,
                                                                  'batch_size': 1, **source_input}},
        '7': {'class_type': 'KSampler', 'inputs': {'model': ['30', 0], 'positive': ['4', 0], 'negative': ['5', 0], 'latent_image': ['6', 0],
                                                   'seed': seed, 'steps': 20, 'cfg': 5, 'sampler_name': 'uni_pc', 'scheduler': 'simple', 'denoise': 1}},
        # Note: decoding a whole clip at once ran out of GPU memory and crashed ComfyUI on this 16 GB card; tiles keep the peak small.
        '8': {'class_type': 'VAEDecodeTiled', 'inputs': {'samples': ['7', 0], 'vae': ['3', 0], 'tile_size': 512, 'overlap': 64,
                                                         'temporal_size': 32, 'temporal_overlap': 8}},
        '9': {'class_type': 'LlocalVideoToBase64', 'inputs': {'images': ['8', 0], 'fps': fps, 'format': output}},
    }


def paste_picture(request):
    """An uploaded picture, described by the describer model so it can be changed in words; kept without a description when the describer declines."""
    store = session['pictures']
    png = base64.b64decode(request['data'])
    started = time.time()
    caption, title = describe(png)
    width, height = int.from_bytes(png[16:20], 'big'), int.from_bytes(png[20:24], 'big')
    name = picture_name('pasted picture')
    info = {'request': 'pasted picture', 'summary': title or 'not described', 'promptHelp': 'details', 'caption': caption, 'seed': random.randrange(2**32),
            'width': width, 'height': height, 'editedFrom': None, 'changeStrength': None, 'seconds': round(time.time() - started),
            'created': datetime.now().isoformat(timespec='seconds'), 'format': 'png'}
    store.save(name, png, info)
    return {'name': name, **info}


def summarize_path(request):
    store = session['pictures']
    names = set(store.names())
    steps = []
    name = request['name']
    while name in names:
        info = store.info(name)
        steps.insert(0, info)
        name = info['editedFrom']
    lines = [f"{index}. {step_label(index, step)}: {step['caption'] if step['request'] == 'pasted picture' else step['request']}"
             for index, step in enumerate(steps, 1)]
    workflow = {'2': TEXT_ENCODER, **text_nodes('\n'.join(lines), SUMMARY_INSTRUCTIONS, 300, sampling=False)}
    job = {'jobId': request['jobId'], 'text': 'condense', 'model': image_model()['id'], 'kind': 'condense', 'comfy': True}
    outputs, _ = run_job(job, lambda: run_comfy_job(workflow, request['jobId']))
    text = written_text(outputs).strip()
    answer = {'role': 'assistant', 'model': image_model()['id'], 'jobId': request['jobId'],
              'content': f'Every change that led to this picture, merged into one prompt:\n\n```prompt\n{text}\n```'}
    change_chat(request['session'], lambda messages: messages.append(answer))
    return {'text': text}


def step_label(index, step):
    if index == 1:
        return 'Pasted picture showing' if step['request'] == 'pasted picture' else 'New picture'
    return {'mp4': 'Video of it', 'gif': 'GIF of it'}.get(step['format'], 'Change')


def tracked(request, pasted=False):
    keys = ('jobId', 'session', 'text', 'edit', 'output', 'promptHelp', 'pictureModel', 'steps', 'cfg', 'sampler', 'cache', 'seed', 'changeStrength', 'width', 'height', 'references', 'clipSeconds', 'fps', 'count')
    model = (describer_model() or image_model())['id'] if pasted else image_model()['id']
    return {**{key: request.get(key) for key in keys}, 'pasted': pasted, 'model': model, 'kind': 'picture', 'comfy': not pasted,
            **({'text': 'pasted picture'} if pasted else {})}


def run_comfy_job(workflow, job_id, while_waiting=None):
    load_model(image_model()['id'])
    started = time.time()
    return run_on_comfy(workflow, job_id, while_waiting), round(time.time() - started)


def follow_comfy():
    while True:
        try:
            address = urllib.parse.urlparse(comfy_address())
            with socket.create_connection((address.hostname, address.port), timeout=10) as comfy:
                key = base64.b64encode(secrets.token_bytes(16)).decode()
                comfy.sendall((f'GET /ws?clientId={COMFY_CLIENT} HTTP/1.1\r\nHost: {address.netloc}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n'
                               f'Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n').encode())
                reader = comfy.makefile('rb')
                if b' 101 ' not in reader.readline():
                    raise OSError('ComfyUI refused the websocket')
                while reader.readline() not in (b'\r\n', b''):
                    pass
                comfy.settimeout(None)
                for opcode, payload in websocket_frames(reader):
                    if opcode == 1:
                        note_comfy_event(json.loads(payload))
                    elif opcode == 9:
                        comfy.sendall(b'\x8a\x80' + secrets.token_bytes(4))
                    elif opcode == 8:
                        break
        except (OSError, ValueError):
            pass
        time.sleep(2)


def websocket_frames(reader):
    while True:
        head = reader.read(2)
        if len(head) < 2:
            return
        length = head[1] & 0x7F
        if length == 126:
            length = struct.unpack('>H', reader.read(2))[0]
        elif length == 127:
            length = struct.unpack('>Q', reader.read(8))[0]
        if head[1] & 0x80:
            reader.read(4)
        yield head[0] & 0x0F, reader.read(length)


def note_comfy_event(message):
    data = message.get('data') or {}
    job = active_jobs.get(data.get('prompt_id'))
    if not job:
        return
    node = str(data.get('node') or '')
    drawing = re.fullmatch(r'(7|37)(s\d+)?', node)
    if message['type'] == 'executed' and (data.get('output') or {}).get('png_base64'):
        job_previews.setdefault(job['jobId'], []).append(base64.b64decode(data['output']['png_base64'][0]))
        job['previews'] = len(job_previews[job['jobId']])
        # Note: ComfyUI finishes the pictures of a batch in any order; each preview keeps which picture it is, from its output node (9, 9s1, 9s2 …).
        picture = re.fullmatch(r'9(?:s(\d+))?', node)
        job.setdefault('previewSlots', []).append(int(picture[1] or 0) if picture else job['previews'] - 1)
    elif message['type'] == 'executing' and node:
        job['stage'] = 'writing the scenes' if job.get('output') == 'story' and node == '11' else COMFY_STAGES.get(re.sub(r's\d+$', '', node), job.get('stage'))
        if drawing:
            job['progress'] = 0
            job['drawn'] = sorted({*job.get('drawn', []), node})
    elif message['type'] == 'progress' and drawing:
        done, count = job.get('scene') or len(job.get('drawn') or [node]), int(job.get('count') or 1)
        part = '' if count <= 1 else f' ({done} of {count} scenes)' if job.get('output') == 'story' else f' (picture {done} of {count})'
        job['stage'] = f"drawing {data['value']}/{data['max']}{part}"
        job['progress'] = data['value'] / data['max']


def interrupt_comfy(job_id):
    comfy_call('/queue', {'delete': [job_id]})
    comfy_call('/interrupt', {'prompt_id': job_id})


interrupters.append(interrupt_comfy)


def run_on_comfy(workflow, job_id, while_waiting=None):
    prompt_id = json.loads(comfy_call('/prompt', {'prompt': workflow, 'prompt_id': job_id, 'client_id': COMFY_CLIENT}))['prompt_id']
    if is_cancelled(prompt_id):
        stop_job(prompt_id)
    while True:
        # Note: read the queue before the history; a job that has left the queue has its final history entry by then.
        queued = is_cancelled(prompt_id) and is_queued(prompt_id)
        history = json.loads(comfy_call(f'/history/{prompt_id}'))
        if prompt_id in history:
            break
        if is_cancelled(prompt_id) and not queued:
            raise RuntimeError('stopped')
        if while_waiting:
            while_waiting()
        time.sleep(1)
    comfy_call('/history', {'delete': [prompt_id]})
    if is_cancelled(prompt_id):
        raise RuntimeError('stopped')
    entry = history[prompt_id]
    if entry.get('status', {}).get('status_str') == 'error':
        raise RuntimeError(json.dumps(entry['status'].get('messages'))[:800])
    return entry['outputs']


def is_queued(prompt_id):
    queue = json.loads(comfy_call('/queue'))
    return any(item[1] == prompt_id for item in queue['queue_running'] + queue['queue_pending'])


def snap_to_grid(pixels, grid=16):
    return min(2048, max(256, round(int(pixels) / grid) * grid))


def drop_prompt(messages, job_id):
    messages[:] = [message for message in messages if (message.get('job') or {}).get('jobId') != job_id]


def run_session_job(request, make, pasted=False):
    job = tracked(request, pasted)
    prompt = {'role': 'user', 'content': job['text'], 'job': job}
    result_of = lambda fields: {'role': 'assistant', 'model': job['model'], 'jobId': request['jobId'], **fields}
    if not request.get('resume'):
        change_chat(request['session'], lambda messages: messages.append(prompt), job['text'])
    try:
        result = run_job(job, lambda: make(request))
    except Exception as error:
        if is_cancelled(request['jobId']):
            change_chat(request['session'], lambda messages: take_back_prompt(messages, request['jobId']))
        else:
            change_chat(request['session'], lambda messages: insert_after_prompt(messages, request['jobId'], result_of({'error': failure_text(error)})))
        raise
    names = result.get('names', [result['name']])
    if not session['chats'].exists(request['session']):
        for name in names:
            delete_picture(name)
        return result
    show_pictures(request, names)
    return result


def show_pictures(request, names):
    """The answer under a picture prompt lists its pictures: added with the first one saved, and growing with the others."""
    def show(messages):
        answer = next((message for message in messages if message.get('jobId') == request['jobId'] and message['role'] == 'assistant' and 'pictures' in message), None)
        if answer:
            answer['pictures'] = names
        else:
            insert_after_prompt(messages, request['jobId'], {'role': 'assistant', 'model': image_model()['id'], 'jobId': request['jobId'], 'pictures': names})

    change_chat(request['session'], show)


def take_back_prompt(messages, job_id):
    """A stopped prompt leaves the session, unless pictures of it were already saved."""
    if not any(message.get('jobId') == job_id and message.get('pictures') for message in messages):
        drop_prompt(messages, job_id)
