import subprocess
import sys
import time

import pytest
from hypothesis import given, strategies as strategy

from app.config import HERE, configured_models, image_model, model_by_id, read_json, run_hidden, write_json

json_values = strategy.recursive(strategy.none() | strategy.booleans() | strategy.integers() | strategy.text(),
                                 lambda children: strategy.lists(children, max_size=4) | strategy.dictionaries(strategy.text(), children, max_size=4),
                                 max_leaves=12)


def test_read_json_gives_the_default_for_a_missing_file(tmp_path):
    assert read_json(tmp_path / 'missing.json', {'chat': []}) == {'chat': []}


@given(json_values)
def test_written_json_reads_back_unchanged(tmp_path_factory, value):
    path = tmp_path_factory.mktemp('json') / 'nested' / 'value.json'
    write_json(path, value)
    assert read_json(path, None) == value


def test_configured_models_keep_the_file_order_and_lift_the_metadata():
    models = configured_models()
    assert [model['id'] for model in models] == ['writer', 'coder', 'moss', 'embed']
    assert models[0]['kind'] == 'text' and models[0]['note'] == 'Writes letters.' and models[0]['badges'] == ['Dense', '4-bit']


def test_check_endpoint_defaults_to_health():
    assert model_by_id('writer')['checkEndpoint'] == '/health'
    assert model_by_id('coder')['checkEndpoint'] == '/v1/models'


def test_image_model_is_the_entry_of_kind_image():
    assert image_model()['id'] == 'moss'
    assert image_model()['imageModel'] == 'moss.safetensors'


def test_an_unknown_model_id_is_an_error():
    with pytest.raises(StopIteration):
        model_by_id('nobody')


def test_every_program_llocal_starts_knows_the_project_folder_as_llocal_home():
    child = run_hidden([sys.executable, '-c', "import os; print(os.environ['LLOCAL_HOME'])"])
    assert child.stdout.strip() == str(HERE)


def started_by_a_tied_process(opener):
    """A short-lived Python ties its children to itself, starts a long ping through `opener` and exits; returns the ping's pid."""
    script = ('import subprocess, sys; sys.path.insert(0, sys.argv[1]); from app.config import open_for_user, tie_children_to_this_process; '
              'tie_children_to_this_process(); ' + opener + '; print(child.pid)')
    finished = subprocess.run([sys.executable, '-c', script, str(HERE)], capture_output=True, text=True, timeout=30)
    return int(finished.stdout.split()[-1])


def is_running(pid):
    return str(pid).encode() in subprocess.run(['tasklist', '/FI', f'PID eq {pid}', '/NH'], capture_output=True).stdout


def test_ai_children_end_with_llocal_even_when_it_does_not_stop_them():
    pid = started_by_a_tied_process("child = subprocess.Popen(['ping', '-n', '30', '127.0.0.1'], stdout=subprocess.DEVNULL)")
    deadline = time.time() + 5
    while is_running(pid) and time.time() < deadline:
        time.sleep(0.1)
    assert not is_running(pid)


def test_ai_what_llocal_opens_for_the_user_outlives_it():
    pid = started_by_a_tied_process("child = open_for_user(['ping', '-n', '30', '127.0.0.1'])")
    try:
        time.sleep(1)
        assert is_running(pid)
    finally:
        subprocess.run(['taskkill', '/F', '/PID', str(pid)], capture_output=True)


def test_a_process_the_tests_start_never_reaches_the_running_llocal():
    port = subprocess.run([sys.executable, '-c', 'from app.config import PORT; print(PORT)'], cwd=HERE, capture_output=True, text=True, check=True).stdout.strip()
    assert port != '7878'


def test_the_describer_is_a_default_role_filled_by_the_first_vision_model(monkeypatch):
    import app.config
    from app.config import default_models, load_config
    assert default_models()['describer'] is None
    config = load_config()
    config['models']['viewer'] = {**config['models']['writer'], 'metadata': {**config['models']['writer']['metadata'], 'kind': 'vision'}}
    monkeypatch.setattr(app.config, 'load_config', lambda: config)
    assert default_models()['describer'] == 'viewer'
