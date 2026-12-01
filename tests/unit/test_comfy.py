import base64
import io
import struct
import uuid

import pytest
from hypothesis import given, strategies as strategy

import app.comfy
import app.models
from app.chats import change_chat, delete_chat, session
from app.comfy import (combine_pictures, drawing_of, first_seeds, combine_workflow, make_story, make_video, scene_captions, make_picture, note_comfy_event, paste_picture, picture_workflow, run_session_job, snap_to_grid, step_label,
                       summarize_path, tracked, video_workflow, websocket_frames, write_scenes, written_text)
from app.config import COMBINE_INSTRUCTIONS, CREATIVE_INSTRUCTIONS, EDIT_INSTRUCTIONS, PICTURE_PROMPT_INSTRUCTIONS, QWEN_IMAGE
from app.state import active_jobs, cancelled, job_previews

PNG = b'\x89PNG\r\n\x1a\n' + bytes(4) + b'IHDR' + (640).to_bytes(4, 'big') + (480).to_bytes(4, 'big') + bytes(20)
FILE_NODES = {'SaveImage', 'LoadImage', 'SaveVideo', 'SaveAnimatedWEBP', 'SaveAnimatedPNG', 'PreviewImage'}


class FakeComfy:
    """Stands in for ComfyUI: keeps every workflow it gets and answers with what its writer and output nodes would return."""

    def __init__(self, written='Photograph of a fox in the snow, no text', title='"A fox in snow."'):
        self.written = written
        self.title = title
        self.workflows = []

    def __call__(self, workflow, job_id, while_waiting=None):
        self.workflows.append(workflow)
        outputs = {'13': {'text': [self.written]}, '15': {'text': [self.title]}}
        for node, value in workflow.items():
            if value['class_type'].startswith('Llocal') and value['class_type'].endswith('ToBase64'):
                encoded = base64.b64encode(f'media of {node}'.encode()).decode()
                outputs[node] = {'png_base64': [encoded], 'video_base64': [encoded]}
        return outputs, 8


@pytest.fixture
def comfy(monkeypatch, data_folders):
    fake = FakeComfy()
    monkeypatch.setattr(app.comfy, 'run_comfy_job', fake)
    return fake


def class_types(workflow):
    return [node['class_type'] for node in workflow.values()]


MOSS = drawing_of({})
TURBO = drawing_of({'pictureModel': 'qwen'})


def request(text='a fox', **fields):
    return {'jobId': str(uuid.uuid4()), 'session': str(uuid.uuid4()), 'text': text, 'output': 'png', 'promptHelp': 'details', 'width': 1024,
            'height': 1024, **fields}


@given(strategy.integers(-5000, 50000), strategy.sampled_from([16, 32]))
def test_sizes_snap_to_the_grid_within_the_drawable_range(pixels, grid):
    snapped = snap_to_grid(pixels, grid)
    assert snapped % grid == 0 and 256 <= snapped <= 2048 and snap_to_grid(snapped, grid) == snapped


@pytest.mark.parametrize('text', ["I can't help with that.", "I'm sorry, but no.", 'Sorry, I cannot draw this.', '  I will not.'])
def test_a_refusing_prompt_writer_fails_the_job_with_its_words(text):
    with pytest.raises(ValueError, match='refused'):
        written_text({'13': {'text': [text]}})


@pytest.mark.parametrize('text', ['Illustration of a fox.', 'In a quiet forest, a fox.', 'Image of a cat.'])
def test_a_caption_is_not_mistaken_for_a_refusal(text):
    assert written_text({'13': {'text': [text]}}) == text


def test_use_my_words_exactly_skips_the_prompt_writer():
    workflow = picture_workflow('a fox', None, 'exact', 'moss.safetensors', 1024, 1024, [7], None, 1.0, MOSS)
    assert 'TextGenerate' not in class_types(workflow) and workflow['4']['inputs']['text'] == 'a fox'


def test_add_details_lets_the_text_model_write_the_prompt():
    workflow = picture_workflow('a fox', None, 'details', 'moss.safetensors', 1024, 1024, [7], None, 1.0, MOSS)
    assert workflow['11']['inputs']['system_prompt'] == PICTURE_PROMPT_INSTRUCTIONS and workflow['4']['inputs']['text'] == ['11', 0]


def test_add_details_and_ideas_asks_the_writer_to_invent():
    workflow = picture_workflow('a fox', None, 'creative', 'moss.safetensors', 1024, 1024, [7], None, 1.0, MOSS)
    assert workflow['11']['inputs']['system_prompt'] == PICTURE_PROMPT_INSTRUCTIONS + CREATIVE_INSTRUCTIONS


def test_a_change_redraws_from_the_picture_with_its_old_caption():
    workflow = picture_workflow('make it night', 'A fox at noon.', 'details', 'moss.safetensors', 512, 512, [7], b'old png', 0.7, MOSS)
    assert 'A fox at noon.' in workflow['11']['inputs']['prompt'] and 'make it night' in workflow['11']['inputs']['prompt']
    assert workflow['20']['inputs']['data'] == base64.b64encode(b'old png').decode() and workflow['6']['class_type'] == 'VAEEncode'
    assert workflow['7']['inputs']['denoise'] == 0.7


def test_moss_fast_draws_through_the_four_step_lora_in_four_unguided_steps_and_moss_in_twenty_five_guided_ones():
    def sampling(drawn_by):
        workflow = picture_workflow('make it night', 'A fox at noon.', 'details', 'moss.safetensors', 512, 512, [7, 8], b'old png', 0.85, drawing_of({'pictureModel': drawn_by}))
        samplers = [node['inputs'] for node in workflow.values() if node['class_type'] == 'KSampler']
        return {(workflow[sampler['model'][0]]['class_type'], sampler['steps'], sampler['cfg'], sampler['denoise']) for sampler in samplers}
    assert sampling('moss-fast') == {('LoraLoaderModelOnly', 4, 1, 0.85)} and sampling('moss') == {('EasyCache', 25, 2.5, 0.85)}


def test_moss_in_full_draws_with_the_steps_guidance_and_sampler_asked_for_while_the_fast_models_keep_theirs(comfy):
    asked = {'steps': 40, 'cfg': 4.5, 'sampler': 'dpmpp_2m', 'cache': False}
    name = make_picture(request('a fox', promptHelp='exact', **asked))['name']
    sampler = comfy.workflows[-1]['7']['inputs']
    assert (sampler['steps'], sampler['cfg'], sampler['sampler_name'], sampler['model']) == (40, 4.5, 'dpmpp_2m', ['1', 0])
    assert {key: session['pictures'].info(name)[key] for key in ('pictureModel', 'steps', 'cfg', 'sampler', 'cache')} == {'pictureModel': 'moss', **asked}
    assert drawing_of({'pictureModel': 'moss-fast', **asked}) == {'model': 'moss-fast', 'steps': 4, 'cfg': 1, 'sampler': 'euler', 'cache': False}
    assert drawing_of({}) == {'model': 'moss', 'steps': 25, 'cfg': 2.5, 'sampler': 'er_sde', 'cache': True}


def test_moss_in_full_skips_steps_that_barely_change_through_easycache_unless_it_is_turned_off():
    def model_of_sampler(cache):
        workflow = picture_workflow('a fox', None, 'exact', 'moss.safetensors', 1024, 1024, [1], None, 1.0, drawing_of({'cache': cache}))
        return workflow[workflow['7']['inputs']['model'][0]]
    cached = model_of_sampler(None)
    assert cached['class_type'] == 'EasyCache' and cached['inputs']['model'] == ['1', 0] and model_of_sampler(False)['class_type'] == 'UNETLoader'


@pytest.mark.parametrize('width, height, steps', [(1024, 1024, 4), (1344, 768, 4), (1536, 1536, 6), (2048, 1536, 8)])
def test_moss_fast_takes_more_steps_for_bigger_pictures_as_its_author_advises(width, height, steps):
    assert drawing_of({'pictureModel': 'moss-fast', 'width': width, 'height': height})['steps'] == steps


def test_a_fixed_seed_counts_up_for_each_picture_and_wins_over_the_changed_pictures_seed():
    assert first_seeds({'seed': 7}, 3, 99) == [7, 8, 9]
    assert first_seeds({'seed': None}, 2, 99)[0] == 99 and first_seeds({}, 1, None)[0] >= 0


def test_qwen_draws_a_new_picture_from_the_written_prompt_once_per_seed():
    workflow = picture_workflow('a fox', None, 'details', 'moss.safetensors', 1216, 832, [1, 2], None, 1.0, drawing_of({'pictureModel': 'qwen'}))
    assert workflow['39']['inputs']['prompt'] == ['11', 0] and workflow['30']['inputs']['unet_name'] == QWEN_IMAGE['model']
    assert not [key for key in workflow['39']['inputs'] if key.startswith('images.')]
    assert [workflow[node]['inputs']['noise_seed'] for node in ('36', '36s1')] == [1, 2] and {'9', '9s1'} <= set(workflow)


def test_changing_a_picture_with_qwen_edits_it_and_has_no_change_strength(comfy):
    start = make_picture(request('a lighthouse', promptHelp='exact'))['name']
    changed = make_picture(request('make it night', edit=start, pictureModel='qwen', changeStrength=None))['name']
    encoder = comfy.workflows[-1]['39']['inputs']
    assert comfy.workflows[-1][encoder['images.image_1'][0]]['inputs']['data'] == base64.b64encode(session['pictures'].media(start)).decode()
    info = session['pictures'].info(changed)
    assert info['editedFrom'] == start and info['changeStrength'] is None and info['pictureModel'] == 'qwen'


def test_several_pictures_share_one_written_prompt_and_differ_by_seed():
    workflow = picture_workflow('a fox', None, 'details', 'moss.safetensors', 1024, 1024, [1, 2, 3], None, 1.0, MOSS)
    samplers = [node['inputs'] for node in workflow.values() if node['class_type'] == 'KSampler']
    assert sorted(sampler['seed'] for sampler in samplers) == [1, 2, 3]
    assert {tuple(sampler['positive']) for sampler in samplers} == {('4', 0)} and class_types(workflow).count('TextGenerate') == 1


def test_each_story_scene_is_drawn_from_the_previous_scenes_picture_so_the_pictures_build_on_each_other(comfy):
    result = run_session_job(request('a girl finds a puppy\nthey play in the park\nthey fall asleep', output='story', promptHelp='exact'), make_story)
    first, second, third = comfy.workflows
    assert 'LlocalImageFromBase64' not in class_types(first) and first['4']['inputs']['text'] == 'a girl finds a puppy'
    scenes = [session['pictures'].media(name) for name in result['names']]
    assert second['400']['inputs']['data'] == base64.b64encode(scenes[0]).decode() and second['39']['inputs']['prompt'].endswith('they play in the park')
    assert third['400']['inputs']['data'] == base64.b64encode(scenes[1]).decode() and third['39']['inputs']['prompt'].endswith('they fall asleep')
    assert [session['pictures'].info(name)['story'] for name in result['names']] == [1, 2, 3]
    assert len({first['7']['inputs']['seed'], second['36']['inputs']['noise_seed'], third['36']['inputs']['noise_seed']}) == 3


def test_a_story_that_goes_on_from_a_picture_draws_its_first_scene_from_that_picture(comfy):
    start = make_picture(request('a lighthouse', promptHelp='exact'))['name']
    run_session_job(request('a storm comes\nthe sun returns', output='story', promptHelp='exact', edit=start), make_story)
    assert comfy.workflows[1]['400']['inputs']['data'] == base64.b64encode(session['pictures'].media(start)).decode()


def test_combining_shows_qwen_image_every_reference_in_order_and_draws_in_its_eight_turbo_steps():
    workflow = combine_workflow('the cat from picture 1 on the sofa of picture 2', 'details', [b'cat', b'sofa'], 1216, 832, [5], TURBO)
    encoder = workflow['39']['inputs']
    assert workflow[encoder['clip'][0]]['inputs']['clip_name'] == QWEN_IMAGE['textEncoder'] and encoder['prompt'] == ['11', 0]
    assert [workflow[encoder[f'images.image_{number}'][0]]['inputs']['data'] for number in (1, 2)] == [base64.b64encode(png).decode() for png in (b'cat', b'sofa')]
    assert workflow['30']['inputs']['unet_name'] == QWEN_IMAGE['model'] and workflow['11']['inputs']['system_prompt'] == COMBINE_INSTRUCTIONS
    assert workflow['28']['inputs']['width'] == 1216 and workflow['28']['inputs']['height'] == 832
    assert len(workflow[workflow['37']['inputs']['sigmas'][0]]['inputs']['sigmas'].split(',')) == 9


def test_qwen_in_full_draws_with_the_full_model_on_the_simple_schedule_over_its_steps():
    workflow = picture_workflow('a fox', None, 'exact', 'moss.safetensors', 1024, 1024, [1], None, 1.0, drawing_of({'pictureModel': 'qwen-full'}))
    sigmas = workflow[workflow['37']['inputs']['sigmas'][0]]
    assert workflow['30']['inputs']['unet_name'] == QWEN_IMAGE['fullModel'] and workflow['39']['inputs']['prompt'] == 'a fox'
    assert sigmas['class_type'] == 'BasicScheduler' and sigmas['inputs']['scheduler'] == 'simple' and sigmas['inputs']['steps'] == drawing_of({'pictureModel': 'qwen-full'})['steps']


def test_qwen_in_full_draws_with_the_steps_guidance_and_sampler_asked_for_also_from_refs_while_turbo_keeps_its_own(comfy):
    asked = {'steps': 30, 'cfg': 2, 'sampler': 'dpmpp_2m', 'cache': True}

    def sampling(workflow):
        return (workflow['26']['inputs'].get('steps'), workflow['32']['inputs']['cfg'], workflow['27']['inputs']['sampler_name'])
    assert sampling(picture_workflow('a fox', None, 'exact', 'm', 1024, 1024, [1], None, 1.0, drawing_of({'pictureModel': 'qwen-full', **asked}))) == (30, 2, 'dpmpp_2m')
    assert drawing_of({'pictureModel': 'qwen-full', **asked})['cache'] is False and drawing_of({'pictureModel': 'qwen-full'})['cfg'] == 1
    assert sampling(picture_workflow('a fox', None, 'exact', 'm', 1024, 1024, [1], None, 1.0, drawing_of({'pictureModel': 'qwen', **asked}))) == (None, 1, 'euler')
    first = make_picture(request('a cat', promptHelp='exact'))['name']
    second = make_picture(request('a sofa', promptHelp='exact'))['name']
    combined = combine_pictures(request('the cat on the sofa', references=[first, second], pictureModel='qwen-full', **asked))
    assert sampling(comfy.workflows[-1]) == (30, 2, 'dpmpp_2m') and (combined['steps'], combined['cfg'], combined['sampler']) == (30, 2, 'dpmpp_2m')
    changed = make_picture(request('make it night', edit=first, pictureModel='qwen-full', changeStrength=None, **asked))['name']
    assert sampling(comfy.workflows[-1]) == (30, 2, 'dpmpp_2m') and session['pictures'].info(changed)['steps'] == 30


@pytest.mark.parametrize('picked, drawn_by', [('qwen-full', 'qwen-full'), ('moss', 'qwen'), ('qwen', 'qwen')])
def test_refs_changes_and_later_story_scenes_are_drawn_by_qwen_in_full_only_when_it_is_picked(comfy, picked, drawn_by):
    model_file = QWEN_IMAGE['fullModel' if drawn_by == 'qwen-full' else 'model']
    first = make_picture(request('a cat', promptHelp='exact'))['name']
    second = make_picture(request('a sofa', promptHelp='exact'))['name']
    combined = combine_pictures(request('the cat on the sofa', references=[first, second], pictureModel=picked))
    assert comfy.workflows[-1]['30']['inputs']['unet_name'] == model_file and combined['pictureModel'] == drawn_by
    run_session_job(request('a storm comes\nthe sun returns', output='story', promptHelp='exact', edit=first, pictureModel=picked), make_story)
    assert comfy.workflows[-1]['30']['inputs']['unet_name'] == model_file
    if picked != 'moss':
        changed = make_picture(request('make it night', edit=first, pictureModel=picked, changeStrength=None))['name']
        assert comfy.workflows[-1]['30']['inputs']['unet_name'] == model_file and session['pictures'].info(changed)['changeStrength'] is None


def test_a_change_of_one_picture_is_written_as_the_finished_result_and_what_stays_and_a_combination_as_who_comes_from_where():
    def instructions(count):
        return combine_workflow('make it rain', 'details', [b'png'] * count, 1024, 1024, [5], TURBO)['11']['inputs']['system_prompt']
    assert instructions(1) == EDIT_INSTRUCTIONS and instructions(2) == instructions(3) == COMBINE_INSTRUCTIONS


def test_combining_with_my_words_exactly_hands_the_words_to_qwen_image_without_the_writer():
    workflow = combine_workflow('mix them', 'exact', [b'a', b'b'], 1024, 1024, [5], TURBO)
    assert workflow['39']['inputs']['prompt'] == 'mix them' and 'TextGenerate' not in class_types(workflow)


@pytest.mark.parametrize('count, resolution', [(1, 1024), (2, 1024), (3, 832), (4, 736)])
def test_three_or_more_references_are_scaled_down(count, resolution):
    workflow = combine_workflow('mix them', 'exact', [b'png'] * count, 1024, 1024, [5], TURBO)
    assert workflow['39']['inputs']['resolution'] == resolution


def test_clips_are_decoded_in_tiles():
    workflow = video_workflow('waves', 'exact', 1280, 704, 121, 24, 3, None, 'mp4')
    decode = workflow['8']
    assert decode['class_type'] == 'VAEDecodeTiled' and decode['inputs']['tile_size'] == 512 and decode['inputs']['temporal_size'] == 32


def test_a_clip_from_a_picture_starts_from_it_and_shows_it_to_the_writer():
    workflow = video_workflow('waves', 'details', 640, 640, 49, 24, 3, b'start png', 'gif')
    assert workflow['6']['inputs']['start_image'] == ['21', 0] and workflow['11']['inputs']['image'] == ['20', 0]


@given(strategy.sampled_from(['exact', 'details', 'creative']), strategy.booleans(), strategy.integers(1, 4), strategy.sampled_from(['moss', 'moss-fast', 'qwen', 'qwen-full']))
def test_pictures_pass_comfyui_as_data_never_as_files(prompt_help, from_picture, count, drawn_by):
    workflows = [picture_workflow('a fox', 'old' if from_picture else None, prompt_help, 'moss', 512, 512, list(range(count)),
                                  b'png' if from_picture else None, 0.7 if from_picture else 1.0, drawing_of({'pictureModel': drawn_by})),
                 combine_workflow('mix', prompt_help, [b'a', b'b'] * count, 512, 512, [1], drawing_of({'pictureModel': drawn_by if drawn_by.startswith('qwen') else 'qwen'})),
                 video_workflow('waves', prompt_help, 512, 512, 49, 24, 1, b'png' if from_picture else None, 'mp4')]
    assert not any(FILE_NODES & set(class_types(workflow)) for workflow in workflows)


@given(strategy.floats(0, 20), strategy.sampled_from([24, 16, 12]))
def test_a_clip_is_at_most_five_seconds_with_4n_plus_1_frames(monkeypatch, data_folders, seconds, fps):
    fake = FakeComfy()
    monkeypatch.setattr(app.comfy, 'run_comfy_job', fake)
    info = app.comfy.make_video(request('waves', output='mp4', clipSeconds=seconds, fps=fps, promptHelp='exact', width=1000, height=600))
    frames = fake.workflows[-1]['6']['inputs']['length']
    assert frames % 4 == 1 and 0.5 <= info['clipSeconds'] <= 5 and info['width'] % 32 == 0
    session['pictures'].remove(info['name'])


def test_several_pictures_at_once_are_variants_of_the_first(comfy):
    result = make_picture(request(count=2))
    store = session['pictures']
    first, second = (store.info(name) for name in result['names'])
    assert len(result['names']) == 2 and second['variantOf'] == result['names'][0] and 'variantOf' not in first
    assert first['caption'] == second['caption'] == 'Photograph of a fox in the snow, no text'


def test_a_change_keeps_the_seed_and_names_the_picture_it_came_from(comfy):
    original = make_picture(request())['name']
    seed = session['pictures'].info(original)['seed']
    changed = make_picture(request('make it night', edit=original, changeStrength='0.7'))['name']
    info = session['pictures'].info(changed)
    assert info['seed'] == seed and info['editedFrom'] == original and info['changeStrength'] == 0.7
    assert comfy.workflows[-1]['20']['inputs']['data'] == base64.b64encode(session['pictures'].media(original)).decode()


def test_redrawing_from_the_description_starts_from_noise(comfy):
    original = make_picture(request())['name']
    make_picture(request('a wolf instead', edit=original, changeStrength='1.0'))
    assert 'EmptyFlux2LatentImage' in class_types(comfy.workflows[-1]) and '20' not in comfy.workflows[-1]


def test_the_picture_prompt_is_written_first_and_the_pictures_are_drawn_from_it(comfy):
    result = make_picture(request('a fox', count=2))
    writer, drawing = comfy.workflows
    assert '13' in writer and 'KSampler' not in class_types(writer)
    assert '11' not in drawing and drawing['4']['inputs']['text'] == 'Photograph of a fox in the snow, no text'
    assert session['pictures'].info(result['name'])['caption'] == 'Photograph of a fox in the snow, no text'


def test_a_refused_picture_prompt_draws_from_the_words_as_they_are_and_says_so(comfy):
    comfy.written = "I'm sorry, I can't create that."
    result = make_picture(request('a fox in the snow', count=2))
    drawing = comfy.workflows[-1]
    assert '11' not in drawing and drawing['4']['inputs']['text'] == 'a fox in the snow'
    info = session['pictures'].info(result['name'])
    assert info['caption'] == 'a fox in the snow' and info['writerDeclined'] is True and len(result['names']) == 2


def test_a_refused_video_prompt_films_the_words_as_they_are_instead_of_failing_after_the_render(comfy):
    comfy.written = 'I cannot help with this request.'
    result = make_video(request('waves at night', output='mp4', fps='16', clipSeconds='2'))
    drawing = comfy.workflows[-1]
    assert '11' not in drawing and drawing['4']['inputs']['text'] == 'waves at night'
    assert result['caption'] == 'waves at night' and result['writerDeclined'] is True


def test_a_refused_combination_prompt_combines_from_the_words_as_they_are(comfy):
    first = make_picture(request('a cat', promptHelp='exact'))['name']
    second = make_picture(request('a sofa', promptHelp='exact'))['name']
    comfy.written = "Sorry, I can't help with that."
    result = combine_pictures(request('the cat on the sofa', references=[first, second]))
    assert comfy.workflows[-1]['39']['inputs']['prompt'] == 'the cat on the sofa' and result['writerDeclined'] is True


def test_a_pasted_picture_is_described_by_the_describer_and_saved_with_its_caption_and_title(comfy, monkeypatch):
    monkeypatch.setattr(app.comfy, 'describe', lambda picture: ('Photograph of a fox in the snow, no text', 'A small red fox sitting in'))
    result = paste_picture({'jobId': str(uuid.uuid4()), 'data': base64.b64encode(PNG).decode()})
    assert result['width'] == 640 and result['height'] == 480 and result['request'] == 'pasted picture'
    assert result['summary'] == 'A small red fox sitting in' and result['caption'] == 'Photograph of a fox in the snow, no text'
    assert session['pictures'].media(result['name']) == PNG and comfy.workflows == []


def test_story_planning_samples_and_keeps_the_asked_number_of_scenes(comfy):
    comfy.written = 'Here they are: ["one", "two", "three", "four"]'
    assert write_scenes({'jobId': 'j', 'text': 'a fox story', 'count': '3'}, None) == ['one', 'two', 'three']
    assert comfy.workflows[-1]['11']['inputs']['sampling_mode'] == 'on'


def test_an_unusable_scene_list_shows_what_the_model_wrote(comfy):
    comfy.written = 'Once upon a time there was a fox.'
    with pytest.raises(ValueError, match='Once upon a time'):
        write_scenes({'jobId': 'j', 'text': 'a fox story', 'count': '3'}, None)


def test_condensing_walks_the_whole_path_of_changes_in_order(comfy):
    store = session['pictures']
    store.save('a', PNG, {'format': 'png', 'request': 'pasted picture', 'caption': 'A fox.', 'editedFrom': None})
    store.save('b', PNG, {'format': 'png', 'request': 'make it night', 'caption': 'x', 'editedFrom': 'a'})
    store.save('c', b'gif', {'format': 'gif', 'request': 'let it run', 'caption': 'y', 'editedFrom': 'b'})
    summarize_path({'jobId': str(uuid.uuid4()), 'name': 'c', 'session': str(uuid.uuid4())})
    lines = comfy.workflows[-1]['11']['inputs']['prompt'].split('\n')
    assert [line.split(': ', 1)[1] for line in lines] == ['A fox.', 'make it night', 'let it run']


def test_ai_condense_steps_are_labelled_by_what_they_did():
    assert step_label(1, {'request': 'pasted picture', 'format': 'png'}) == 'Pasted picture showing'
    assert step_label(1, {'request': 'a fox', 'format': 'png'}) == 'New picture'
    assert [step_label(2, {'request': 'r', 'format': kind}) for kind in ('png', 'mp4', 'gif')] == ['Change', 'Video of it', 'GIF of it']


@pytest.fixture
def comfy_job():
    job_id = str(uuid.uuid4())
    active_jobs[job_id] = {'jobId': job_id, 'kind': 'picture', 'comfy': True, 'count': 1}
    yield active_jobs[job_id]
    active_jobs.pop(job_id)
    job_previews.pop(job_id, None)


def event(kind, job, **data):
    note_comfy_event({'type': kind, 'data': {'prompt_id': job['jobId'], **data}})


def test_drawing_progress_is_written_into_the_job(comfy_job):
    event('executing', comfy_job, node='7')
    assert comfy_job['progress'] == 0
    event('progress', comfy_job, node='7', value=5, max=25)
    assert comfy_job['progress'] == 0.2 and '5/25' in comfy_job['stage']


def test_preview_frames_are_kept_and_counted(comfy_job):
    for frame in (b'first', b'second'):
        event('executed', comfy_job, node='37', output={'png_base64': [base64.b64encode(frame).decode()]})
    assert comfy_job['previews'] == 2 and job_previews[comfy_job['jobId']] == [b'first', b'second']


def test_ai_the_stage_names_the_step_comfyui_runs(comfy_job):
    event('executing', comfy_job, node='11')
    assert comfy_job['stage'] == 'writing the picture prompt'
    comfy_job.update(output='story', count=4)
    event('executing', comfy_job, node='7')
    event('executing', comfy_job, node='7s1')
    event('progress', comfy_job, node='7s1', value=3, max=25)
    assert comfy_job['stage'] == 'drawing 3/25 (2 of 4 scenes)'


def test_events_of_other_comfyui_jobs_are_ignored():
    note_comfy_event({'type': 'progress', 'data': {'prompt_id': 'not ours', 'node': '7', 'value': 1, 'max': 2}})


def frame(opcode, payload):
    length = len(payload)
    if length < 126:
        head = struct.pack('>BB', 0x80 | opcode, length)
    elif length < 2**16:
        head = struct.pack('>BBH', 0x80 | opcode, 126, length)
    else:
        head = struct.pack('>BBQ', 0x80 | opcode, 127, length)
    return head + payload


@given(strategy.lists(strategy.tuples(strategy.sampled_from([1, 2, 8, 9, 10]), strategy.binary(max_size=300)), max_size=5),
       strategy.sampled_from([0, 126, 70000]))
def test_websocket_frames_read_back_in_order(frames, padding):
    frames = [*frames, (1, b'x' * padding)]
    reader = io.BytesIO(b''.join(frame(opcode, payload) for opcode, payload in frames))
    assert list(websocket_frames(reader)) == frames


def test_a_picture_job_saves_its_pictures_right_after_its_prompt(data_folders):
    job = request('a lighthouse')
    session['pictures'].save('a', b'', {'caption': 'a lighthouse', 'format': 'png', 'editedFrom': None})
    run_session_job(job, lambda request: {'name': 'a', 'names': ['a']})
    messages = session['chats'].get(job['session'])['messages']
    assert [message['role'] for message in messages] == ['user', 'assistant']
    assert messages[0]['job']['jobId'] == job['jobId'] and messages[1]['pictures'] == ['a'] and messages[1]['model'] == 'moss'


def test_a_failed_picture_job_saves_the_error_under_its_prompt(data_folders, monkeypatch):
    monkeypatch.setattr(app.models, 'gpu_now', lambda: {'used': 1000, 'total': 16376})
    job = request('broken')

    def failing(request):
        raise RuntimeError('ComfyUI refused it')

    with pytest.raises(RuntimeError):
        run_session_job(job, failing)
    messages = session['chats'].get(job['session'])['messages']
    assert {key: value for key, value in messages[1].items() if key != 'time'} == {'role': 'assistant', 'model': 'moss', 'jobId': job['jobId'], 'error': 'ComfyUI refused it'}


def test_a_stopped_picture_job_takes_its_prompt_back(data_folders):
    job = request('stopped one')
    cancelled.add(job['jobId'])
    with pytest.raises(RuntimeError):
        run_session_job(job, lambda request: {'name': 'never'})
    assert session['chats'].get(job['session'])['messages'] == []


def test_a_picture_whose_chat_was_deleted_meanwhile_is_discarded(data_folders):
    job = request('a test square')

    def make(request):
        delete_chat(job['session'])
        session['pictures'].save('test square', b'\x89PNG test', {'format': 'png', 'caption': 'A square.', 'editedFrom': None})
        return {'name': 'test square'}

    run_session_job(job, make)
    assert session['pictures'].names() == [] and not session['chats'].exists(job['session'])


def test_a_pasted_picture_job_is_listed_as_pasted_picture():
    job = tracked({'jobId': 'j', 'session': 's', 'text': '', 'data': 'base64 bytes'}, pasted=True)
    assert job['text'] == 'pasted picture' and job['pasted'] is True and 'data' not in job and job['kind'] == 'picture'



@pytest.mark.parametrize('layout', ['numbered lines', 'paragraphs'])
def test_a_scene_list_written_as_prose_is_still_a_scene_list(comfy, layout):
    scenes = ['Watercolor illustration of a fox in the snow, no text', 'Watercolor illustration of the fox by a lake, no text',
              'Watercolor illustration of the fox asleep, no text']
    comfy.written = ('\n'.join(f'{number}. {scene}' for number, scene in enumerate(scenes, 1)) if layout == 'numbered lines'
                     else 'Here is the story:\n\n' + '\n\n'.join(f'Scene {number}: {scene}' for number, scene in enumerate(scenes, 1)))
    assert write_scenes({'jobId': 'j', 'text': 'a fox story', 'count': '3'}, None) == scenes


def test_prose_with_fewer_scenes_than_asked_is_not_a_scene_list(comfy):
    comfy.written = '1. Watercolor illustration of a fox, no text\n2. Watercolor illustration of a lake, no text'
    with pytest.raises(ValueError, match='usable scene list'):
        write_scenes({'jobId': 'j', 'text': 'a fox story', 'count': '3'}, None)


def test_a_closing_no_text_line_after_the_scenes_is_put_at_the_end_of_every_scene():
    text = '1. A wide shot of an astronaut landing.\n2. The astronaut meets a robot, no text\n3. They play football on the moon.\n4. no text'
    assert scene_captions(text) == ['A wide shot of an astronaut landing, no text', 'The astronaut meets a robot, no text', 'They play football on the moon, no text']


def test_scenes_that_already_end_with_their_note_are_left_alone():
    assert scene_captions('1. A baker at night, no text\n2. The town wakes up, no other text') == ['A baker at night, no text', 'The town wakes up, no other text']


def test_a_scene_list_written_as_json_gets_its_closing_note_too():
    assert scene_captions('["A girl finds a puppy.", "They play in the park.", "no text"]') == ['A girl finds a puppy, no text', 'They play in the park, no text']


def test_each_picture_of_a_batch_is_saved_and_shown_in_its_session_as_soon_as_it_is_drawn(data_folders, monkeypatch):
    job = request('two foxes', count=2)
    seen = []

    def drawing(workflow, job_id, while_waiting=None):
        if 'KSampler' not in class_types(workflow):
            return {'13': {'text': ['Photograph of two foxes in the snow, no text']}}, 1
        for index in range(2):
            comfy_drew(job_id, index, f'picture {index}'.encode())
            while_waiting()
            answer = next(message for message in session['chats'].get(job['session'])['messages'] if message['role'] == 'assistant')
            seen.append((answer['pictures'], active_jobs[job_id]['saved'], [session['pictures'].media(name) for name in answer['pictures']]))
        encoded = {f"9{f's{index}' if index else ''}": {'png_base64': [base64.b64encode(f'picture {index}'.encode()).decode()]} for index in range(2)}
        return {'13': {'text': ['Photograph of two foxes in the snow, no text']}, **encoded}, 8

    monkeypatch.setattr(app.comfy, 'run_comfy_job', drawing)
    names = run_session_job(job, make_picture)['names']
    assert [(len(pictures), saved, media) for pictures, saved, media in seen] == [(1, 1, [b'picture 0']), (2, 2, [b'picture 0', b'picture 1'])]
    messages = session['chats'].get(job['session'])['messages']
    assert [message['role'] for message in messages] == ['user', 'assistant'] and messages[1]['pictures'] == names
    assert [session['pictures'].info(name)['caption'] for name in names] == ['Photograph of two foxes in the snow, no text'] * 2


def comfy_drew(job_id, index, png):
    """ComfyUI's message that the output node of one picture of the batch has its picture."""
    node = f"9{f's{index}' if index else ''}"
    note_comfy_event({'type': 'executed', 'data': {'prompt_id': job_id, 'node': node, 'output': {'png_base64': [base64.b64encode(png).decode()]}}})


def test_pictures_of_a_batch_finished_out_of_order_take_the_next_name_so_the_newest_comes_last_and_keep_it(data_folders, monkeypatch):
    job = request('four bears', count=4)
    seen = []

    def drawing(workflow, job_id, while_waiting=None):
        if 'KSampler' not in class_types(workflow):
            return {'13': {'text': ['Photograph of four bears, no text']}}, 1
        for index in (0, 1, 3, 2):
            comfy_drew(job_id, index, f'picture {index}'.encode())
            while_waiting()
            answer = next(message for message in session['chats'].get(job['session'])['messages'] if message['role'] == 'assistant')
            seen.append({name[-1]: session['pictures'].media(name) for name in answer['pictures']})
        encoded = {f"9{f's{index}' if index else ''}": {'png_base64': [base64.b64encode(f'picture {index}'.encode()).decode()]} for index in range(4)}
        return {'13': {'text': ['Photograph of four bears, no text']}, **encoded}, 8

    monkeypatch.setattr(app.comfy, 'run_comfy_job', drawing)
    names = run_session_job(job, make_picture)['names']
    assert seen[2] == {'1': b'picture 0', '2': b'picture 1', '3': b'picture 3'}
    assert seen[3] == {'1': b'picture 0', '2': b'picture 1', '3': b'picture 3', '4': b'picture 2'}
    assert [session['pictures'].media(name) for name in names] == [b'picture 0', b'picture 1', b'picture 3', b'picture 2']


def test_a_batch_stopped_after_its_first_picture_keeps_that_picture_and_its_prompt(data_folders, monkeypatch):
    job = request('two owls', count=2)

    def stopped_after_one(workflow, job_id, while_waiting=None):
        if 'KSampler' not in class_types(workflow):
            return {'13': {'text': ['Photograph of two owls, no text']}}, 1
        comfy_drew(job_id, 0, b'picture 0')
        while_waiting()
        cancelled.add(job_id)
        raise RuntimeError('stopped')

    monkeypatch.setattr(app.comfy, 'run_comfy_job', stopped_after_one)
    with pytest.raises(RuntimeError):
        run_session_job(job, make_picture)
    messages = session['chats'].get(job['session'])['messages']
    assert [message['role'] for message in messages] == ['user', 'assistant'] and len(messages[1]['pictures']) == 1


def test_an_empty_scene_list_is_told_as_the_text_model_declining_with_the_way_around_it(comfy):
    comfy.written = '[]'
    with pytest.raises(ValueError, match=r'^The text model planned no scene for this story \(it wrote an empty list\)'):
        write_scenes({'jobId': 'j', 'text': 'a fox story', 'count': '3'}, None)


def test_a_picture_the_describer_will_not_describe_is_still_uploaded_without_a_description(comfy, monkeypatch):
    monkeypatch.setattr(app.comfy, 'describe', lambda picture: ('', ''))
    result = paste_picture({'jobId': str(uuid.uuid4()), 'data': base64.b64encode(PNG).decode()})
    assert session['pictures'].media(result['name']) == PNG
    assert (result['caption'], result['summary'], result['width'], result['height']) == ('', 'not described', 640, 480)


def test_a_pasted_pictures_job_runs_on_the_describer_not_on_comfyui(monkeypatch):
    monkeypatch.setattr(app.comfy, 'describer_model', lambda: {'id': 'viewer'})
    job = tracked({'jobId': 'j', 'session': 's'}, pasted=True)
    assert job['model'] == 'viewer' and job['comfy'] is False and job['text'] == 'pasted picture'
    assert tracked({'jobId': 'j', 'session': 's', 'text': 'a fox'})['model'] == 'moss'


def test_a_story_scene_whose_prompt_is_refused_is_drawn_from_its_line(comfy):
    comfy.written = "I'm sorry, I can't write that scene."
    result = run_session_job(request('a fox finds a den\nit falls asleep', output='story', promptHelp='details'), make_story)
    assert [session['pictures'].info(name)['caption'] for name in result['names']] == ['a fox finds a den', 'it falls asleep']


def test_condense_answers_in_the_session_with_the_merged_prompt_in_a_prompt_block(comfy):
    chat_id = str(uuid.uuid4())
    change_chat(chat_id, lambda messages: None, 'foxes')
    original = make_picture(request('a fox', promptHelp='exact'))['name']
    changed = make_picture(request('make it night', edit=original, changeStrength='0.7', promptHelp='exact'))['name']
    comfy.written = 'A fox at night in the snow, no text'
    result = summarize_path({'name': changed, 'jobId': str(uuid.uuid4()), 'session': chat_id})
    answer = session['chats'].get(chat_id)['messages'][-1]
    assert result['text'] == 'A fox at night in the snow, no text'
    assert answer['role'] == 'assistant' and '```prompt\nA fox at night in the snow, no text\n```' in answer['content']
