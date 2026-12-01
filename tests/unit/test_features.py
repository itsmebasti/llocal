"""llocal's features as a tool server for agents: the protocol over stdin and stdout, the features as its tools, and every call
forwarded to the running llocal with the asking session."""
import io
import json
import shutil
import sys
import urllib.error

import llocal
import app.assistant_work
import app.features
import pytest
from app.features import FEATURES



@pytest.fixture
def project_config():
    shutil.rmtree(app.assistant_work.work_folder(), ignore_errors=True)
    yield
    shutil.rmtree(app.assistant_work.work_folder(), ignore_errors=True)


def conversation(monkeypatch, capsys, *messages, llocal_answers=None):
    """Sends the messages to the server as an agent would and returns its answers by id; the running llocal is faked."""
    posted = []

    def post(path, body, timeout):
        posted.append((path, body))
        if llocal_answers is None:
            raise urllib.error.URLError('connection refused')
        return llocal_answers[path]

    monkeypatch.setattr(llocal, 'post_to_llocal', post)
    monkeypatch.setenv('LLOCAL_SESSION', 'session-1')
    monkeypatch.setattr(sys, 'stdin', io.StringIO(''.join(json.dumps(message) + '\n' for message in messages)))
    llocal.features()
    answers = {answer['id']: answer for answer in map(json.loads, capsys.readouterr().out.splitlines())}
    return answers, posted


def call(message_id, name, arguments=None):
    return {'jsonrpc': '2.0', 'id': message_id, 'method': 'tools/call', 'params': {'name': name, 'arguments': arguments or {}}}


def tool_text(answer):
    return json.loads(answer['result']['content'][0]['text'])


def test_an_agent_learns_llocals_features_as_tools(monkeypatch, capsys):
    answers, _ = conversation(monkeypatch, capsys, {'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {}},
                              {'jsonrpc': '2.0', 'method': 'notifications/initialized'}, {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list'})
    assert answers[1]['result']['serverInfo']['name'] == 'llocal-features'
    tools = {tool['name']: tool for tool in answers[2]['result']['tools']}
    assert list(tools) == list(FEATURES) and tools['delegate']['inputSchema']['required'] == ['task']


def test_a_call_goes_to_the_running_llocal_with_the_asking_session(monkeypatch, capsys):
    answers, posted = conversation(monkeypatch, capsys, call(1, 'delegate', {'task': 'write the tests', 'model': 'coder'}),
                                   llocal_answers={'/api/features/delegate': {'queued': True}})
    assert posted == [('/api/features/delegate', {'arguments': {'task': 'write the tests', 'model': 'coder'}, 'asker': 'session-1'})]
    assert answers[1]['result']['isError'] is False and tool_text(answers[1]) == {'queued': True}


def test_a_refusal_and_a_stopped_llocal_come_back_as_error_results_and_the_server_keeps_answering(monkeypatch, capsys):
    answers, _ = conversation(monkeypatch, capsys, call(1, 'delegate', {}), {'jsonrpc': '2.0', 'id': 2, 'method': 'resources/list'},
                              llocal_answers={'/api/features/delegate': {'error': 'delegate takes task, model; missing: task.'}})
    assert answers[1]['result']['isError'] is True and tool_text(answers[1]) == {'error': 'delegate takes task, model; missing: task.'}
    assert answers[2]['error']['message'] == 'unknown method: resources/list'
    answers, _ = conversation(monkeypatch, capsys, call(1, 'overview'))
    assert answers[1]['result']['isError'] is True and 'llocal is not running' in tool_text(answers[1])['error']


def test_a_model_is_added_with_an_entry_code_builds_and_only_when_it_fits(project_config, monkeypatch):
    monkeypatch.setattr(app.features, 'hf_files', lambda repo: {'files': [{'file': 'Coder-Q3.gguf', 'gb': 12.0}, {'file': 'Coder-Q8.gguf', 'gb': 31.0}]})
    monkeypatch.setattr(app.features, 'hf_file_metadata', lambda repo, file: {
        'general.architecture': 'qwen3moe', 'general.name': 'Coder 30B-A3B', 'general.size_label': '30B-A3B', 'general.file_type': 12,
        'qwen3moe.expert_count': 128, 'qwen3moe.expert_used_count': 8, 'qwen3moe.context_length': 262144, 'qwen3moe.block_count': 48,
        'qwen3moe.attention.head_count': 32, 'qwen3moe.attention.head_count_kv': 4, 'qwen3moe.attention.key_length': 128, 'qwen3moe.attention.value_length': 128})
    monkeypatch.setattr(app.features, 'gpu_now', lambda: {'used': 0, 'total': 16376})
    with pytest.raises(ValueError, match='more than the 16376 MB card has; the largest context that fits is 0'):
        app.features.add_model({'id': 'coder8', 'repo': 'unsloth/Coder-GGUF', 'file': 'Coder-Q8.gguf', 'kind': 'coding', 'context': 65536}, None)
    with pytest.raises(ValueError, match='^repo is a Hugging Face repo id like unsloth/Devstral-Small-2-24B-Instruct-2512-GGUF; a model file already on this PC is set up in an assistant session.$'):
        app.features.add_model({'id': 'devstral', 'repo': 'local', 'file': 'Devstral-Q4.gguf', 'kind': 'coding', 'context': 65536}, None)
    with pytest.raises(ValueError, match='has no file Coder-Q2.gguf; its files are Coder-Q3.gguf, Coder-Q8.gguf'):
        app.features.add_model({'id': 'coder2', 'repo': 'unsloth/Coder-GGUF', 'file': 'Coder-Q2.gguf', 'kind': 'coding', 'context': 65536}, None)
    added = app.features.add_model({'id': 'coder3', 'repo': 'unsloth/Coder-GGUF', 'file': 'Coder-Q3.gguf', 'kind': 'coding', 'context': 32768}, None)
    assert added['changes'] == ['added model "coder3"', 'download Coder-Q3.gguf (12.0 GB) from huggingface.co/unsloth/Coder-GGUF for "coder3"']
    assert added['fit']['verdict'] == 'fits'
    entry = json.loads((app.assistant_work.work_folder() / 'models.yaml').read_text(encoding='utf-8'))['models']['coder3']
    assert entry['cmd'].endswith('\\llama.cpp\\models\\Coder-Q3.gguf --alias coder3 -ctk q8_0 -ctv q8_0 -c 32768') and entry['name'] == 'Coder 30B-A3B'
    assert entry['metadata'] == {'kind': 'coding', 'note': 'Added by an agent; not measured yet.', 'badges': ['MoE', '3B of 30B active', '3-bit', '32k context'],
                                 'download': {'repo': 'unsloth/Coder-GGUF', 'file': 'Coder-Q3.gguf', 'gb': 12.0}}
    with pytest.raises(ValueError, match='The id coder3 is taken'):
        app.features.add_model({'id': 'coder3', 'repo': 'unsloth/Coder-GGUF', 'file': 'Coder-Q3.gguf', 'kind': 'coding', 'context': 8192}, None)


def test_a_removal_is_prepared_and_a_wrong_id_gets_the_list(project_config):
    with pytest.raises(ValueError, match='There is no model nothere; the ids are writer'):
        app.features.remove_model({'id': 'nothere'}, None)
    assert app.features.remove_model({'id': 'writer'}, None)['changes'] == ['removed model "writer"']


def test_a_picture_is_drawn_in_a_session_of_its_own_and_copied_into_the_asking_sessions_folder(monkeypatch, tmp_path):
    from app.chats import session
    from app.state import terminals
    drawn = []

    def draw(request, make):
        drawn.append(request)
        session['pictures'].save('a red fox', b'PNG', {'format': 'png'})
        return {'name': 'a red fox', 'names': ['a red fox']}

    monkeypatch.setattr(app.features, 'run_session_job', draw)
    monkeypatch.setitem(terminals, 'agent-1', {'session': {'folder': str(tmp_path)}})
    result = app.features.run_feature('draw_picture', {'prompt': 'a red fox in the snow', 'shape': 'landscape', 'file': 'images/fox.png'}, 'agent-1')
    assert {key: drawn[0][key] for key in ('text', 'output', 'promptHelp', 'width', 'height', 'count')} == {
        'text': 'a red fox in the snow', 'output': 'png', 'promptHelp': 'details', 'width': 1344, 'height': 768, 'count': 1}
    assert result == {'picture': 'a red fox', 'session': drawn[0]['session'], 'file': str(tmp_path / 'images' / 'fox.png')}
    assert (tmp_path / 'images' / 'fox.png').read_bytes() == b'PNG'
    with pytest.raises(ValueError, match='^shape is square, landscape or portrait.$'):
        app.features.run_feature('draw_picture', {'prompt': 'a fox', 'shape': 'wide'}, 'agent-1')
    with pytest.raises(ValueError, match='^file is a full path here, since no agent session asks; or leave it out.$'):
        app.features.run_feature('draw_picture', {'prompt': 'a fox', 'file': 'fox.png'}, None)
