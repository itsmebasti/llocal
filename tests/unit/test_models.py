import json
import os
import shutil
import threading
from pathlib import Path

import pytest
from hypothesis import given, strategies as strategy

import app.models
from app.config import load_config
from app.models import (command_stamp, apply_settings, estimate_settings, external_model, gguf_metadata, gpu_now, model_files, model_files_size, model_statuses, note_activity, inspect_gguf, load_if_idle,
                        model_settings, note_memory, note_speed, option, plan_memory, record_speed, remove_model, save_settings_as_default, settings_of, status_of, with_settings,
                        without_options, write_config, write_swap_config)
from app.state import active_jobs, memory, private_sessions, speeds, swap_inputs

base_commands = strategy.sampled_from([
    '${llama-server} -m model.gguf --alias writer',
    '${llama-server} -m model.gguf --alias writer -c 4096 --reasoning-budget 0',
    '${llama-server} -m model.gguf -c 32768 -ctk q8_0 -ctv q8_0 --spec-type draft-mtp --spec-draft-n-max 2 --model-draft draft.gguf --jinja',
])
setting_values = strategy.fixed_dictionaries({}, optional={'context': strategy.integers(1, 262144), 'thinking': strategy.integers(-1, 8192),
                                                           'kv': strategy.sampled_from(['f16', 'q8_0', 'q4_0']), 'mtp': strategy.booleans()})


@given(base_commands, setting_values)
def test_settings_read_back_from_the_command_they_were_written_into(command, values):
    assert settings_of(with_settings(command, values)) == {**settings_of(command), **values}


@given(base_commands, setting_values)
def test_writing_the_same_settings_twice_never_repeats_an_option(command, values):
    twice = with_settings(with_settings(command, values), values)
    tokens = twice.split()
    assert settings_of(twice) == settings_of(with_settings(command, values))
    assert all(tokens.count(flag) <= 1 for flag in ('-c', '--reasoning-budget', '-ctk', '-ctv', '--spec-type', '--spec-draft-n-max', '--model-draft'))


@given(base_commands, setting_values)
def test_settings_keep_the_model_file_and_the_other_options(command, values):
    tokens = with_settings(command, values).split()
    assert option(tokens, '-m') == 'model.gguf' and tokens[0] == '${llama-server}'
    assert ('--jinja' in tokens) == ('--jinja' in command)


def test_switching_mtp_off_drops_the_draft_model():
    command = with_settings('${llama-server} -m m.gguf --spec-type draft-mtp --spec-draft-n-max 2 --model-draft d.gguf', {'mtp': False})
    assert command == '${llama-server} -m m.gguf'


def test_full_precision_context_memory_needs_no_option():
    assert with_settings('${llama-server} -m m.gguf -ctk q8_0 -ctv q8_0', {'kv': 'f16'}) == '${llama-server} -m m.gguf'


def test_a_command_without_settings_has_the_defaults():
    assert settings_of('${llama-server} -m m.gguf') == {'context': None, 'mtp': False, 'thinking': -1, 'kv': 'f16'}


def test_without_options_drops_each_flag_with_its_value():
    assert without_options(['a', '-c', '10', 'b', '-x', '1'], {'-c', '-x'}) == ['a', 'b']


def test_status_follows_llama_swap_and_the_running_load():
    model = {'id': 'writer'}
    assert status_of(model, {'writer': 'ready'}, set()) == 'ready'
    assert status_of(model, {'writer': 'starting'}, set()) == 'loading'
    assert status_of(model, {}, {'writer'}) == 'loading'
    assert status_of(model, {'coder': 'ready'}, set()) == 'stopped'


@pytest.fixture
def speed_file(tmp_path, monkeypatch):
    monkeypatch.setattr(app.models, 'SPEEDS', tmp_path / 'speeds.json')
    monkeypatch.setitem(speeds, 'writer', {})
    return tmp_path / 'speeds.json'


def test_read_speed_counts_only_inputs_of_100_tokens_or_more(speed_file):
    record_speed('writer', {'prompt_n': 99, 'prompt_per_second': 900.0, 'predicted_per_second': 41.6})
    assert speeds['writer'] == {'write': 42}
    record_speed('writer', {'prompt_n': 100, 'prompt_per_second': 812.4})
    assert speeds['writer'] == {'write': 42, 'read': 812}
    assert json.loads(speed_file.read_text(encoding='utf-8'))['writer'] == {'write': 42, 'read': 812}


def test_speeds_are_not_written_during_a_private_session(speed_file):
    private_sessions['phone'] = {}
    record_speed('writer', {'predicted_per_second': 30})
    private_sessions.clear()
    assert speeds['writer'] == {'write': 30} and not speed_file.exists()


def test_speeds_are_read_from_llama_cpp_output(speed_file, monkeypatch):
    monkeypatch.setattr(app.models, 'running_states', lambda: {'writer': 'ready'})
    note_speed('prompt eval time =     812.34 ms /   250 tokens (    3.25 ms per token,   307.75 tokens per second)')
    note_speed('       eval time =    2000.00 ms /   100 tokens (   20.00 ms per token,    50.00 tokens per second)')
    note_speed('srv  update_slots: all slots are idle')
    assert speeds['writer'] == {'read': 308, 'write': 50}


@pytest.fixture
def card_click(monkeypatch):
    calls = []
    states = {}
    monkeypatch.setattr(app.models, 'running_states', lambda: states)
    monkeypatch.setattr(app.models, 'queue_load', lambda model_id: calls.append(('load', model_id)))
    monkeypatch.setattr(app.models, 'stop_job', lambda job_id: calls.append(('stop job', job_id)))
    monkeypatch.setattr(app.models, 'stop_model', lambda model_id: calls.append(('unload', model_id)))
    monkeypatch.setattr(app.models, 'external_model', lambda: states.get('busy from outside'))
    yield calls, states
    active_jobs.clear()


def job(job_id, kind, model):
    active_jobs[job_id] = {'jobId': job_id, 'kind': kind, 'model': model, 'text': ''}


def test_a_card_click_loads_when_nothing_is_loaded_or_queued(card_click):
    calls, _ = card_click
    load_if_idle('writer')
    assert calls == [('load', 'writer')]


def test_a_card_click_swaps_out_a_loaded_model_that_is_idle(card_click):
    calls, states = card_click
    states['coder'] = 'ready'
    load_if_idle('writer')
    assert calls == [('load', 'writer')]


def test_a_card_click_does_not_load_while_another_program_uses_a_model(card_click):
    calls, states = card_click
    states['coder'] = 'ready'
    states['busy from outside'] = 'coder'
    load_if_idle('writer')
    assert calls == []


def test_a_click_on_the_card_of_the_loaded_model_changes_nothing(card_click):
    calls, states = card_click
    states['writer'] = 'ready'
    load_if_idle('writer')
    assert calls == []


def test_a_card_click_never_loads_while_a_prompt_waits(card_click):
    calls, _ = card_click
    job('prompt', 'chat', 'coder')
    load_if_idle('writer')
    assert calls == []


def test_a_second_card_click_replaces_the_load_the_first_one_queued(card_click):
    calls, _ = card_click
    job('first click', 'load', 'coder')
    load_if_idle('writer')
    assert calls == [('stop job', 'first click'), ('unload', 'coder'), ('load', 'writer')]


def test_a_click_starts_a_processor_model_at_once_even_while_a_prompt_waits(card_click, monkeypatch):
    calls, _ = card_click
    started = threading.Event()
    monkeypatch.setattr(app.models, 'persistent_models', lambda: {'embed'})
    monkeypatch.setattr(app.models, 'start_model', lambda model_id: (calls.append(('start', model_id)), started.set()))
    job('prompt', 'chat', 'coder')
    app.models.start_on_click('embed')
    assert started.wait(5) and calls == [('start', 'embed')]


def test_a_click_on_a_graphics_card_model_keeps_the_rule_for_cards(card_click, monkeypatch):
    calls, _ = card_click
    monkeypatch.setattr(app.models, 'persistent_models', lambda: {'embed'})
    job('prompt', 'chat', 'coder')
    app.models.start_on_click('writer')
    assert calls == []


def test_clicking_the_card_that_is_loading_changes_nothing(card_click):
    calls, _ = card_click
    job('first click', 'load', 'writer')
    load_if_idle('writer')
    assert calls == []


def test_a_running_download_does_not_block_a_card_click(card_click):
    calls, _ = card_click
    job('download', 'download', 'coder')
    load_if_idle('writer')
    assert calls == [('load', 'writer')]


def test_overrides_go_into_swap_yaml_and_leave_models_yaml_alone(project, monkeypatch):
    monkeypatch.setitem(swap_inputs, 'stamp', None)
    before = (project / 'models.yaml').read_text(encoding='utf-8')
    (project / 'overrides.json').write_text(json.dumps({'writer': {'context': 16384}, 'coder': {'context': 1}}), encoding='utf-8')
    write_swap_config()
    swapped = json.loads((project / 'swap.yaml').read_text(encoding='utf-8'))['models']
    assert option(swapped['writer']['cmd'].split(), '-c') == '16384'
    assert swapped['coder']['cmd'] == 'run-coder.bat'
    assert (project / 'models.yaml').read_text(encoding='utf-8') == before


def test_llama_swap_answers_browsers_only_on_its_own_page(project, monkeypatch):
    monkeypatch.setitem(swap_inputs, 'stamp', None)
    write_swap_config()
    swapped = json.loads((project / 'swap.yaml').read_text(encoding='utf-8'))
    assert swapped['security'] == {'cors': {'allowedOrigins': [app.models.SWAP]}}


def test_keys_of_other_systems_in_models_yaml_open_llama_swap_and_the_llama_cpp_servers_too(project, monkeypatch):
    monkeypatch.setitem(swap_inputs, 'stamp', None)
    config = json.loads((project / 'models.yaml').read_text(encoding='utf-8'))
    (project / 'models.yaml').write_text(json.dumps({**config, 'apiKeys': ['other-system-key', '${env.HOME_SERVER_KEY}']}), encoding='utf-8')
    write_swap_config()
    swapped = json.loads((project / 'swap.yaml').read_text(encoding='utf-8'))
    assert swapped['apiKeys'] == ['${env.LLOCAL_API_KEY}', 'other-system-key', '${env.HOME_SERVER_KEY}']
    assert swapped['models']['writer']['env'] == ['LLAMA_API_KEY=${env.LLOCAL_API_KEY},other-system-key,${env.HOME_SERVER_KEY}']
    assert 'env' not in swapped['models']['coder']


def test_llama_swap_wants_the_key_from_the_environment_never_written_into_its_config(project, monkeypatch):
    monkeypatch.setitem(swap_inputs, 'stamp', None)
    write_swap_config()
    text = (project / 'swap.yaml').read_text(encoding='utf-8')
    assert json.loads(text)['apiKeys'] == ['${env.LLOCAL_API_KEY}'] and 'test-key' not in text


@pytest.fixture
def nothing_running(monkeypatch):
    monkeypatch.setattr(app.models, 'running_states', lambda: {})
    monkeypatch.setitem(swap_inputs, 'stamp', None)


def overrides(project):
    return json.loads((project / 'overrides.json').read_text(encoding='utf-8'))


def test_applied_settings_keep_only_what_differs_from_the_defaults(project, nothing_running):
    apply_settings('writer', {'context': 16384, 'thinking': -1, 'kv': 'f16', 'mtp': False})
    assert overrides(project) == {'writer': {'context': 16384}}


def test_applying_the_defaults_resets_the_model(project, nothing_running):
    apply_settings('writer', {'context': 16384})
    apply_settings('writer', {'context': 8192})
    assert overrides(project) == {}


def test_changed_settings_reset_the_measured_memory(project, nothing_running, monkeypatch):
    monkeypatch.setitem(memory, 'writer', {'gpu': 9000, 'ram': 2000})
    apply_settings('writer', {'context': 16384})
    assert 'writer' not in memory


def test_save_as_default_writes_the_overrides_into_models_yaml(project, nothing_running):
    apply_settings('writer', {'context': 16384, 'kv': 'q8_0'})
    save_settings_as_default('writer')
    command = load_config()['models']['writer']['cmd']
    assert settings_of(command)['context'] == 16384 and settings_of(command)['kv'] == 'q8_0'
    assert overrides(project) == {}


def test_the_picture_model_cannot_be_removed(project):
    with pytest.raises(ValueError):
        remove_model({'id': 'moss'})
    assert 'moss' in load_config()['models']


def test_removing_a_model_takes_it_out_of_models_yaml(project, monkeypatch):
    monkeypatch.setitem(swap_inputs, 'stamp', None)
    remove_model({'id': 'coder'})
    assert list(load_config()['models']) == ['writer', 'moss', 'embed']


def test_a_config_llama_swap_rejects_is_not_saved(project, monkeypatch):
    monkeypatch.setattr(app.models, 'config_problem', lambda path: 'models.writer.cmd is missing')
    before = (project / 'models.yaml').read_text(encoding='utf-8')
    with pytest.raises(ValueError, match='cmd is missing'):
        write_config({'models': {}})
    assert (project / 'models.yaml').read_text(encoding='utf-8') == before


def test_a_moe_model_is_badged_with_its_active_share(gguf_file):
    path = gguf_file({'general.architecture': 'qwen3moe', 'general.name': 'Qwen3 30B-A3B', 'general.size_label': '30B-A3B',
                      'qwen3moe.expert_count': 128, 'qwen3moe.expert_used_count': 8, 'qwen3moe.context_length': 262144, 'general.file_type': 15,
                      'qwen3moe.block_count': 48, 'qwen3moe.attention.head_count': 32, 'qwen3moe.attention.head_count_kv': 4,
                      'qwen3moe.attention.key_length': 128, 'qwen3moe.attention.value_length': 128,
                      'tokenizer.ggml.tokens': ['<s>', '</s>'], 'tokenizer.ggml.token_type': [1, 3]})
    assert inspect_gguf({'path': str(path)}) == {'name': 'Qwen3 30B-A3B', 'badges': ['MoE', '3B of 30B active', '4-bit'], 'mtp': False,
                                                 'trainedContext': 262144, 'contextBytesPerToken': 52224}


def test_a_hybrid_model_counts_cache_memory_only_for_its_attention_layers(gguf_file):
    path = gguf_file({'general.architecture': 'qwen35moe', 'general.name': 'Qwen3.6 35B-A3B', 'qwen35moe.block_count': 40, 'qwen35moe.attention.head_count': 16,
                      'qwen35moe.attention.head_count_kv': 2, 'qwen35moe.attention.key_length': 256, 'qwen35moe.attention.value_length': 256,
                      'qwen35moe.full_attention_interval': 4})
    assert inspect_gguf({'path': str(path)})['contextBytesPerToken'] == 10880


def test_a_dense_model_with_mtp_gets_its_size_added_to_the_name(gguf_file):
    path = gguf_file({'general.architecture': 'glm4', 'general.name': 'GLM', 'general.size_label': '9B', 'glm4.nextn_predict_layers': 1,
                      'glm4.context_length': 131072, 'general.file_type': 7})
    facts = inspect_gguf({'path': str(path)})
    assert facts['name'].startswith('GLM') and '9B' in facts['name'] and facts['badges'] == ['Dense', 'MTP', '8-bit'] and facts['mtp'] is True


def test_ai_a_moe_model_without_a_size_label_counts_its_experts(gguf_file):
    path = gguf_file({'general.architecture': 'mixtral', 'general.name': 'Mixtral', 'mixtral.expert_count': 8, 'mixtral.expert_used_count': 2})
    assert inspect_gguf({'path': str(path)})['badges'] == ['MoE', '2 of 8 experts active']


def test_a_file_that_is_not_gguf_is_refused(tmp_path):
    (tmp_path / 'model.gguf').write_bytes(b'NOPE' + bytes(20))
    with pytest.raises(ValueError):
        gguf_metadata(tmp_path / 'model.gguf')


utf8_text = strategy.text(alphabet=strategy.characters(blacklist_categories=['Cs']), max_size=20)
metadata_values = strategy.one_of(strategy.integers(0, 2**32 - 1), utf8_text, strategy.lists(utf8_text, max_size=4),
                                  strategy.lists(strategy.integers(0, 2**32 - 1), max_size=4))


@given(strategy.dictionaries(utf8_text.filter(bool), metadata_values, max_size=8))
def test_gguf_metadata_reads_every_scalar_and_skips_arrays(gguf_file, metadata):
    path = gguf_file(metadata)
    assert gguf_metadata(path) == {key: None if isinstance(value, list) else value for key, value in metadata.items()}


@pytest.fixture
def writer_file(gguf_file, monkeypatch):
    monkeypatch.setattr(app.models, 'gpu_now', lambda: {'used': 1000, 'total': 16384})
    return gguf_file({'general.architecture': 'llama', 'general.name': 'Writer', 'general.size_label': '8B', 'llama.context_length': 32768},
                     Path(os.environ['LOCALAPPDATA']) / 'test-models' / 'writer.gguf')


def test_settings_show_defaults_overrides_and_the_trained_context(project, writer_file, nothing_running):
    apply_settings('writer', {'context': 16384})
    settings = model_settings('writer')
    assert settings['defaults'] == {'context': 8192, 'mtp': False, 'thinking': -1, 'kv': 'f16'}
    assert settings['overrides'] == {'context': 16384} and settings['current']['context'] == 16384
    assert settings['trainedContext'] == 32768 and settings['mtpPossible'] is False and settings['available'] is True


def test_a_model_not_run_by_llama_cpp_has_no_settings(writer_file):
    assert model_settings('coder') == {'available': False, 'gpu': {'used': 1000, 'total': 16384}}


def test_without_nvidia_smi_the_settings_know_no_graphics_card(monkeypatch):
    monkeypatch.setattr(shutil, 'which', lambda name: None)
    assert gpu_now() is None
    assert model_settings('writer')['gpu'] is None


def test_without_nvidia_smi_the_memory_estimate_says_so_instead_of_failing(monkeypatch):
    monkeypatch.setattr(shutil, 'which', lambda name: None)
    assert estimate_settings('writer', {})['error'].startswith('No NVIDIA graphics card')


@pytest.fixture
def quiet_servers(monkeypatch):
    from app.state import active_jobs, external
    external.update(model=None, since=None, seen=0)
    monkeypatch.setattr(app.models, 'running_states', lambda: {'writer': 'ready'})
    active_jobs.clear()
    yield active_jobs
    active_jobs.clear()
    external.update(model=None, since=None, seen=0)


def test_a_request_llocal_did_not_start_marks_the_running_model_busy_from_outside(quiet_servers):
    note_activity('slot launch_slot_: id  0 | task 7 | processing task', now=1000)
    assert external_model(now=1001) == 'writer'
    note_activity('slot release: id  0 | task 7 | stop processing: n_past = 300, truncated = 0', now=1005)
    assert external_model(now=1006) is None


def test_llocals_own_jobs_are_not_outside_requests(quiet_servers):
    quiet_servers['j1'] = {'jobId': 'j1', 'model': 'writer', 'kind': 'chat'}
    note_activity('[strata] answering: 120 of max 20000 tokens, 40 tok/s, 3 s', now=1000)
    assert external_model(now=1001) is None


def test_a_server_that_went_quiet_is_not_busy_any_more(quiet_servers):
    note_activity('[strata] reading the prompt: 7,628 tokens, 10 s so far', now=1000)
    assert external_model(now=1100) == 'writer'
    assert external_model(now=1200) is None


def test_the_model_list_says_which_model_is_busy_from_outside(quiet_servers, monkeypatch):
    note_activity('slot update_slots: id  0 | task 3 | new prompt, n_ctx_slot = 8192', now=1000)
    monkeypatch.setattr(app.models.time, 'time', lambda: 1001)
    flags = {model['id']: model['external'] for model in model_statuses()}
    assert flags['writer'] is True and flags['coder'] is False


def test_a_card_names_the_port_its_model_server_listens_on(quiet_servers):
    ports = {model['id']: model['port'] for model in model_statuses()}
    assert ports['embed'] == 8091 and ports['writer'] == 8199


def test_models_of_a_persistent_group_are_marked_as_served_beside_the_graphics_card_model(quiet_servers, project):
    config = json.loads((project / 'models.yaml').read_text(encoding='utf-8'))
    config['groups'] = {'processor': {'swap': False, 'exclusive': False, 'persistent': True, 'members': ['embed']}}
    (project / 'models.yaml').write_text(json.dumps(config), encoding='utf-8')
    persistent = {model['id']: model['persistent'] for model in model_statuses()}
    assert persistent['embed'] is True and persistent['writer'] is False


def test_a_cards_context_badge_follows_the_context_in_use(quiet_servers, project):
    config = json.loads((project / 'models.yaml').read_text(encoding='utf-8'))
    config['models']['writer']['metadata']['badges'] = ['Dense', '4-bit', '64k context']
    (project / 'models.yaml').write_text(json.dumps(config), encoding='utf-8')
    badges = {model['id']: model['badges'] for model in model_statuses()}
    assert badges['writer'] == ['Dense', '4-bit', '8k context'] and badges['coder'] == ['MoE']
    apply_settings('writer', {'context': 32768})
    assert next(model for model in model_statuses() if model['id'] == 'writer')['badges'] == ['Dense', '4-bit', '32k context']


def test_stratas_progress_lines_refine_the_stage_of_llocals_own_job(quiet_servers):
    quiet_servers['j1'] = {'jobId': 'j1', 'model': 'writer', 'kind': 'chat', 'stage': 'reading the session'}
    note_activity('[strata] reading the prompt: 22,231 tokens, 10 s so far', now=1000)
    assert quiet_servers['j1']['stage'] == 'reading 22,231 tokens of the session' and external_model(now=1001) is None
    note_activity('[strata] thinking: 26 of budget 35529 (max 47372) tokens, 26.0 tok/s, 22 s', now=1002)
    assert quiet_servers['j1']['stage'] == 'thinking'
    note_activity('[strata] writing a tool call: web_url_read: 79 of max 47372 tokens, 37.9 tok/s, 24 s', now=1003)
    assert quiet_servers['j1']['stage'] == 'writing a tool call'


def test_a_queued_load_can_be_stopped_by_unloading(monkeypatch):
    import threading
    from app.models import load_in_turn
    from app.state import active_jobs
    unloaded = []
    release = threading.Event()
    monkeypatch.setattr(app.models, 'stop_model', lambda model_id: unloaded.append(model_id))
    monkeypatch.setattr(app.models, 'start_model', lambda model_id: release.wait(5))
    job = {'jobId': 'load-1', 'text': '', 'model': 'writer', 'kind': 'load'}
    loading = threading.Thread(target=load_in_turn, args=(job,))
    loading.start()
    try:
        deadline = __import__('time').time() + 5
        while 'load-1' not in active_jobs and __import__('time').time() < deadline:
            __import__('time').sleep(0.01)
        active_jobs['load-1']['end']()
        assert unloaded == ['writer']
    finally:
        release.set()
        loading.join(5)


def test_a_llama_cpp_models_files_are_its_options_with_every_shard(tmp_path):
    for name in ('big-00001-of-00003.gguf', 'big-00002-of-00003.gguf', 'big-00003-of-00003.gguf', 'draft.gguf', 'mm.gguf'):
        (tmp_path / name).write_bytes(b'x' * 2**20)
    entry = {'cmd': f'${{llama-server}} -m {tmp_path}\\big-00001-of-00003.gguf --model-draft {tmp_path}\\draft.gguf --mmproj {tmp_path}\\mm.gguf', 'metadata': {}}
    assert [path.name for path in model_files(entry)] == ['big-00001-of-00003.gguf', 'big-00002-of-00003.gguf', 'big-00003-of-00003.gguf', 'draft.gguf', 'mm.gguf']
    assert model_files_size(entry) == 5


def test_a_model_with_its_own_command_names_its_weights_in_metadata(tmp_path, monkeypatch):
    monkeypatch.setenv('WEIGHTS', str(tmp_path))
    (tmp_path / 'pack').mkdir()
    (tmp_path / 'pack' / 'experts.bin').write_bytes(b'x' * 3 * 2**20)
    (tmp_path / 'mtp.gguf').write_bytes(b'x' * 2**20)
    entry = {'cmd': 'run-swift.bat', 'metadata': {'files': ['${env.WEIGHTS}\\pack', '${env.WEIGHTS}\\mtp.gguf', '${env.WEIGHTS}\\gone.gguf']}}
    assert model_files_size(entry) == 4


def test_a_planned_memory_gives_way_to_the_first_measurement(monkeypatch):
    monkeypatch.setattr(app.models, 'write_json', lambda path, data: None)
    monkeypatch.setitem(memory, 'writer', {'gpu': 12000, 'ram': 0, 'planned': True, 'gpuTotal': 16000, 'ramTotal': 32000})
    note_memory('writer', {'gpu': 9000, 'ram': 2000}, {'gpuTotal': 16000, 'ramTotal': 32000})
    assert memory['writer'] == {'gpu': 9000, 'ram': 2000, 'gpuTotal': 16000, 'ramTotal': 32000}
    note_memory('writer', {'gpu': 9500, 'ram': 1000}, {'gpuTotal': 16000, 'ramTotal': 32000})
    assert memory['writer'] == {'gpu': 9500, 'ram': 2000, 'gpuTotal': 16000, 'ramTotal': 32000}


def test_memory_is_planned_for_llama_cpp_models_that_never_ran(project, tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    (tmp_path / 'test-models').mkdir()
    (tmp_path / 'test-models' / 'writer.gguf').write_bytes(b'gguf')
    monkeypatch.setattr(app.models, 'gpu_now', lambda: {'used': 0, 'total': 16000})
    monkeypatch.setattr(app.models, 'ram_total', lambda: 32000)
    monkeypatch.setattr(app.models, 'estimate_settings', lambda model_id, values: {'total': 16000, 'free': 5000})
    monkeypatch.setattr(app.models, 'write_json', lambda path, data: None)
    monkeypatch.setitem(memory, 'embed', {'gpu': 800, 'ram': 100, 'gpuTotal': 16000, 'ramTotal': 32000})
    try:
        plan_memory()
        assert memory['writer'] == {'gpu': 11000, 'ram': 0, 'planned': True, 'gpuTotal': 16000, 'ramTotal': 32000}
        assert memory['embed'] == {'gpu': 800, 'ram': 100, 'gpuTotal': 16000, 'ramTotal': 32000} and 'coder' not in memory and 'moss' not in memory
    finally:
        memory.pop('writer', None)


def test_a_model_writing_far_slower_than_its_newest_bench_of_the_same_command_is_flagged_on_its_card(quiet_servers, speed_file, tmp_path, monkeypatch):
    monkeypatch.setattr(app.models, 'BENCH', tmp_path / 'bench.json')
    monkeypatch.setitem(speeds, 'coder', {})
    stamp = {model_id: command_stamp(entry, None) for model_id, entry in load_config()['models'].items()}
    (tmp_path / 'bench.json').write_text(json.dumps([{'model': 'writer', 'write1k': 20, 'command': stamp['writer']}, {'model': 'writer', 'write1k': 50, 'command': stamp['writer']},
                                                     {'model': 'coder', 'write1k': 40, 'command': stamp['coder']}]), encoding='utf-8')
    record_speed('writer', {'predicted_per_second': 15})
    record_speed('coder', {'predicted_per_second': 30})
    flagged = {model['id']: model['slowerThanBench'] for model in model_statuses()}
    assert flagged['writer'] == {'write': 15, 'bench': 50} and flagged['coder'] is None and flagged['embed'] is None
    apply_settings('writer', {'context': 4096})
    assert next(model for model in model_statuses() if model['id'] == 'writer')['slowerThanBench'] is None
