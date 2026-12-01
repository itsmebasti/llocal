import json
import shutil
import subprocess
import urllib.error
from types import SimpleNamespace

import pytest
from hypothesis import given, strategies as strategy

import app.assistant_work
import app.mcp
import app.models
from app.config import DEFAULTS, MODELS_DIR, PORT, SWAP
from app.assistant_work import (assistant_commands, closing_words, download_files, download_source, download_target, filled, agent_command, list_skills, machine_facts, assistant_changes,
                          assistant_overview, ollama_file_name, pending_downloads)
from app.mcp import mcp_for_claude, mcp_for_opencode

TOOL_LINE_STARTS = ('$ ', '→', '|', 'Error:', '[', '#')


def test_the_assistant_answer_is_its_last_words_without_tool_lines():
    output = ('$ py -3.12 llocal.py inspect "model.gguf"\n\n→ Read ASSISTANT.md\n\nI added Qwen3 8B as a text model with 32k context.\n\n'
              '$ llama-swap -validate -config models.yaml\n\n[validate] config is valid')
    assert closing_words(output) == 'I added Qwen3 8B as a text model with 32k context.'


def test_a_silent_run_points_to_its_terminal():
    assert closing_words('$ ls\n\n→ Read models.yaml\n\nError: no such file') == 'It said nothing; its steps are in its terminal.'


@given(strategy.lists(strategy.text(max_size=300).filter(lambda text: '\n\n' not in text), max_size=8))
def test_the_assistant_answer_is_short_and_never_a_tool_line(paragraphs):
    answer = closing_words('\n\n'.join(paragraphs))
    assert len(answer) <= 1200
    assert 'Console' in answer or not answer.strip().startswith(TOOL_LINE_STARTS)


@pytest.mark.parametrize('name, kind, file', [('qwen3:8b', 'model', 'qwen3-8b.gguf'), ('qwen3', 'model', 'qwen3-latest.gguf'),
                                              ('gemma3:12b', 'projector', 'gemma3-12b-mmproj.gguf')])
def test_ollama_layers_are_saved_as_name_tag_files(name, kind, file):
    assert ollama_file_name(name, kind) == file


def test_downloads_land_in_the_llama_cpp_models_folder():
    assert download_target({'repo': 'org/Model-GGUF', 'file': 'q4/Model-Q4_K_M.gguf'}) == MODELS_DIR / 'Model-Q4_K_M.gguf'
    assert download_target({'ollama': 'qwen3:8b'}) == MODELS_DIR / 'qwen3-8b.gguf'


def test_a_download_names_where_it_comes_from():
    assert download_source({'repo': 'org/Model-GGUF', 'file': 'm.gguf'}) == 'huggingface.co/org/Model-GGUF'
    assert download_source({'ollama': 'qwen3:8b'}) == 'ollama.com/library/qwen3:8b'


def test_only_entries_whose_file_is_missing_are_downloaded(tmp_path, monkeypatch):
    monkeypatch.setattr(app.assistant_work, 'MODELS_DIR', tmp_path)
    (tmp_path / 'there.gguf').write_bytes(b'')
    config = {'models': {'have': {'metadata': {'download': {'repo': 'a/b', 'file': 'there.gguf'}}},
                         'need': {'metadata': {'download': {'repo': 'a/b', 'file': 'missing.gguf'}}}, 'plain': {'metadata': {}}}}
    assert [model_id for model_id, _ in pending_downloads(config)] == ['need']


def test_a_model_with_an_extra_file_is_downloaded_until_every_file_is_there(tmp_path, monkeypatch):
    monkeypatch.setattr(app.assistant_work, 'MODELS_DIR', tmp_path)
    (tmp_path / 'describer.gguf').write_bytes(b'')
    download = {'repo': 'org/Vision-GGUF', 'file': 'describer.gguf', 'extra': ['mmproj-describer.gguf'], 'gb': 5.0}
    assert [model_id for model_id, _ in pending_downloads({'models': {'describer': {'metadata': {'download': download}}}})] == ['describer']
    assert download_files(download) == [('https://huggingface.co/org/Vision-GGUF/resolve/main/describer.gguf', tmp_path / 'describer.gguf'),
                                        ('https://huggingface.co/org/Vision-GGUF/resolve/main/mmproj-describer.gguf', tmp_path / 'mmproj-describer.gguf')]
    (tmp_path / 'mmproj-describer.gguf').write_bytes(b'')
    assert pending_downloads({'models': {'describer': {'metadata': {'download': download}}}}) == []


placeholder_free = strategy.recursive(strategy.integers() | strategy.text(alphabet=strategy.characters(blacklist_characters='{}"\\')),
                                      lambda children: strategy.lists(children, max_size=3) | strategy.dictionaries(strategy.text(max_size=5), children, max_size=3),
                                      max_leaves=8)


@given(placeholder_free)
def test_filling_leaves_values_without_placeholders_alone(value):
    assert filled(value, 'writer', 'C:\\x\\config.json') == value


def test_filling_puts_in_the_model_llama_swap_and_the_config_file():
    value = {'command': 'tool --model {model}', 'env': {'URL': '{llama_swap}/v1', 'CONFIG': '{config_file}'}}
    assert filled(value, 'writer', 'C:\\data\\config.json') == {'command': 'tool --model writer',
                                                                'env': {'URL': f'{SWAP}/v1', 'CONFIG': 'C:/data/config.json'}}


def test_opencode_reaches_the_models_through_llocal_lists_every_text_and_coding_model_and_gets_the_agent_tools():
    command, environment = agent_command('opencode', 'writer', 'session-1')
    config = json.loads(open(environment['OPENCODE_CONFIG'], encoding='utf-8').read())
    assert command == 'opencode --model llocal/writer'
    assert config['provider']['llocal']['options']['baseURL'] == f'http://127.0.0.1:{PORT}/agent/session-1/v1'
    assert sorted(config['provider']['llocal']['models']) == ['coder', 'writer'] and config['small_model'] == 'llocal/writer'
    assert sorted(config['mcp']) == ['browser', 'search']


def test_claude_code_gets_its_anthropic_settings_and_an_mcp_config():
    command, environment = agent_command('claude', 'writer', 'session-2')
    assert command.startswith('claude --model writer --mcp-config "')
    assert environment == {'ANTHROPIC_BASE_URL': f'http://127.0.0.1:{PORT}/agent/session-2', 'ANTHROPIC_MODEL': 'writer'}
    mcp_file = command.split('--mcp-config ')[1].strip('"')
    assert sorted(json.loads(open(mcp_file, encoding='utf-8').read())['mcpServers']) == ['browser', 'search']


def test_the_browser_tool_server_is_for_agents_only_and_every_server_knows_the_asking_session():
    assert list(mcp_for_opencode('chat', 'session-1')) == ['search']
    servers = mcp_for_claude('agents', 'session-1')['mcpServers']
    assert sorted(servers) == ['browser', 'search'] and servers['search']['env']['LLOCAL_SESSION'] == 'session-1'


def test_skills_are_listed_from_their_front_matter():
    assert list_skills() == [{'id': 'models', 'name': 'Models', 'description': 'Add, change or remove a model.'}]


def test_the_overview_lists_models_skills_and_tool_servers():
    overview = assistant_overview()
    assert [model['id'] for model in overview['models']] == ['writer', 'coder', 'moss', 'embed'] and overview['skills'][0]['id'] == 'models'
    assert overview['servers'] == [{'id': 'search', 'name': 'Web search', 'chat': True, 'agents': True},
                                   {'id': 'browser', 'name': 'Browser', 'chat': False, 'agents': True}]


@pytest.fixture
def work(project, tmp_path, monkeypatch):
    monkeypatch.setattr(app.assistant_work.shutil, 'disk_usage', lambda path: SimpleNamespace(free=100 * 2**30))
    folder = tmp_path / 'assistant-work'
    folder.mkdir()
    for name in ('models.yaml', 'agents.yaml', 'mcp.yaml'):
        shutil.copy(project / name, folder / name)
    return folder


def edit(folder, name, change):
    data = json.loads((folder / name).read_text(encoding='utf-8'))
    change(data)
    (folder / name).write_text(json.dumps(data), encoding='utf-8')


def test_an_untouched_work_copy_changes_nothing(work):
    assert assistant_changes(work) == {'changes': [], 'valid': True, 'problem': ''}


def test_the_changes_of_the_work_copy_are_listed(work):
    def change_models(data):
        data['models']['helper'] = {'name': 'Helper', 'cmd': 'helper.bat', 'metadata': {'kind': 'text'}}
        del data['models']['coder']
        data['models']['writer']['name'] = 'Writer 9B'

    edit(work, 'models.yaml', change_models)
    edit(work, 'agents.yaml', lambda data: data['agents'].pop('claude'))
    edit(work, 'mcp.yaml', lambda data: data['servers'].update(video={'name': 'Video', 'command': 'npx', 'args': []}))
    assert sorted(assistant_changes(work)['changes']) == sorted(['added model "helper"', 'removed model "coder"', 'changed model "writer"',
                                                                'removed agent "claude"', 'added server "video"'])


def test_a_download_is_listed_with_its_file_size_and_source(work):
    edit(work, 'models.yaml', lambda data: data['models'].update(helper={'name': 'Helper', 'cmd': 'x', 'metadata': {
        'kind': 'text', 'download': {'repo': 'org/Helper-GGUF', 'file': 'Helper-Q4.gguf', 'gb': 0.1}}}))
    result = assistant_changes(work)
    download = next(change for change in result['changes'] if change.startswith('download'))
    assert 'Helper-Q4.gguf' in download and '0.1 GB' in download and 'huggingface.co/org/Helper-GGUF' in download and result['valid']


def test_a_download_bigger_than_the_free_disk_space_is_refused(work):
    edit(work, 'models.yaml', lambda data: data['models'].update(helper={'name': 'Helper', 'cmd': 'x', 'metadata': {
        'kind': 'text', 'download': {'ollama': 'huge:1t', 'gb': 96}}}))
    result = assistant_changes(work)
    assert result['valid'] is False and 'GB' in result['problem']


def test_a_work_copy_that_is_no_longer_json_is_not_valid(work):
    (work / 'mcp.yaml').write_text('servers:\n  broken: yes', encoding='utf-8')
    result = assistant_changes(work)
    assert result['valid'] is False and 'mcp.yaml' in result['problem']


def test_a_work_copy_llama_swap_rejects_is_not_valid(work, monkeypatch):
    monkeypatch.setattr(app.assistant_work, 'config_problem', lambda path: 'unknown key "ttl2"')
    assert assistant_changes(work) == {'changes': [], 'valid': False, 'problem': 'unknown key "ttl2"'}


def test_the_assistant_is_told_the_graphics_card_memory(monkeypatch):
    monkeypatch.setattr(shutil, 'which', lambda name: 'C:/nvidia-smi.exe')
    monkeypatch.setattr(app.assistant_work, 'gpu_now', lambda: {'used': 1000, 'total': 16376})
    assert 'graphics card has 16 GB' in machine_facts()


def test_the_assistant_is_told_when_there_is_no_nvidia_card(monkeypatch):
    monkeypatch.setattr(shutil, 'which', lambda name: None)
    assert 'no NVIDIA graphics card' in machine_facts()


def opencode_config_for(model_id):
    command, environment = agent_command('opencode', model_id, 'session-3')
    return json.loads(open(environment['OPENCODE_CONFIG'], encoding='utf-8').read())


def test_opencode_is_told_a_llama_cpp_models_context_so_it_compacts_in_time():
    assert opencode_config_for('writer')['provider']['llocal']['models']['writer']['limit'] == {'context': 8192, 'output': 2048}


def test_a_context_changed_in_settings_reaches_opencode(monkeypatch):
    monkeypatch.setattr(app.models, 'read_overrides', lambda: {'writer': {'context': 4096}})
    assert opencode_config_for('writer')['provider']['llocal']['models']['writer']['limit'] == {'context': 4096, 'output': 1024}


def test_the_context_badge_tells_opencode_what_another_server_can_read(monkeypatch):
    config = app.models.load_config()
    config['models']['coder']['metadata']['badges'] = ['MoE', '64k context']
    monkeypatch.setattr(app.models, 'load_config', lambda: config)
    assert opencode_config_for('coder')['provider']['llocal']['models']['coder']['limit'] == {'context': 65536, 'output': 8192}


def test_without_a_known_context_opencode_gets_no_limit():
    assert 'limit' not in opencode_config_for('coder')['provider']['llocal']['models']['coder']



def test_the_assistant_commands_run_llocal_py_which_has_the_command_line():
    commands = assistant_commands()
    assert commands['hf_search'].endswith("llocal.py hf-search") and commands['updates'].endswith("llocal.py updates")
    assert all('app/assistant_work.py' not in command for command in commands.values())


def test_a_new_request_starts_from_a_clean_work_copy_that_is_its_own_git_repository(project, tmp_path, monkeypatch):
    monkeypatch.setattr(app.assistant_work, 'APP_DATA', tmp_path)
    stale = tmp_path / 'assistant-work' / 'harnesses.yaml'
    stale.parent.mkdir()
    stale.write_text('{}', encoding='utf-8')
    work = app.assistant_work.prepare_assistant_work()
    assert not stale.exists() and (work / 'models.yaml').exists() and (work / 'skills').is_dir()
    assert (work / '.git').is_dir()


def test_a_download_written_next_to_metadata_instead_of_inside_it_is_not_valid(work):
    edit(work, 'models.yaml', lambda config: config['models']['writer'].update(download={'repo': 'unsloth/x', 'file': 'x.gguf', 'gb': 1}))
    result = assistant_changes(work)
    assert result['valid'] is False and 'inside "metadata"' in result['problem'] and '"writer"' in result['problem']


def test_the_shipped_tool_servers_give_agents_the_llocal_assistant_and_chats_nothing():
    servers = json.loads((DEFAULTS / 'mcp.yaml').read_text(encoding='utf-8'))['servers']
    assert servers['llocal-features'] == {'name': 'llocal features', 'command': '{llocal}', 'args': ['features'], 'chat': False, 'agents': True}


def test_a_server_running_llocal_itself_gets_python_and_the_script_path(tmp_path, monkeypatch):
    mcp_file = tmp_path / 'mcp.yaml'
    mcp_file.write_text(json.dumps({'servers': {'llocal-features': {'name': 'llocal features', 'command': '{llocal}', 'args': ['features'], 'chat': False, 'agents': True},
                                                'search': {'command': 'npx', 'args': ['-y', 'search'], 'chat': True, 'agents': True}}}), encoding='utf-8')
    monkeypatch.setattr(app.mcp, 'MCP', mcp_file)
    monkeypatch.setattr(app.mcp, 'HERE', tmp_path)
    monkeypatch.setattr(app.mcp.sys, 'executable', str(tmp_path / 'pythonw.exe'))
    (tmp_path / 'python.exe').write_text('', encoding='utf-8')
    servers = app.mcp.load_mcp()
    assert servers['llocal-features']['command'] == str(tmp_path / 'python.exe') and servers['llocal-features']['args'] == [str(tmp_path / 'llocal.py'), 'features']
    assert servers['search']['command'] == 'npx'
    assert mcp_for_opencode('agents', 'session-1')['llocal-features']['command'] == ['cmd', '/c', str(tmp_path / 'python.exe'), str(tmp_path / 'llocal.py'), 'features']


def test_a_repo_hugging_face_does_not_know_is_refused_with_one_sentence(monkeypatch):
    def refuse(url, timeout):
        raise urllib.error.HTTPError(url, 401, 'Unauthorized', {}, None)
    monkeypatch.setattr(app.assistant_work.urllib.request, 'urlopen', refuse)
    with pytest.raises(ValueError, match='^Hugging Face has no repo Qwen/Qwen-Newest-GGUF, or it is private; model_files takes the id exactly as Hugging Face shows it.$'):
        app.assistant_work.hf_files('Qwen/Qwen-Newest-GGUF')
