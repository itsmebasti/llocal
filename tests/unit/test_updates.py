"""Which dependencies are behind, and who brings them up to date."""
import json

import pytest

import app.updates
from app.updates import available_updates, llama_cpp_version, llama_swap_version, mcp_rows, pip_rows, restore_programs, update_everything

RELEASES = [{'tag_name': 'b12000', 'assets': [{'name': 'llama-b12000-bin-win-cuda-13.4-x64.zip', 'browser_download_url': 'u'},
                                             {'name': 'cudart-llama-bin-win-cuda-13.4-x64.zip', 'browser_download_url': 'u'},
                                             {'name': 'llama-b12000-bin-win-vulkan-x64.zip', 'browser_download_url': 'u'}]}]
SWAP = {'tag_name': 'v270', 'assets': [{'name': 'llama-swap_270_windows_amd64.zip', 'browser_download_url': 'u'}]}


@pytest.fixture
def versions(monkeypatch, tmp_path):
    monkeypatch.setattr(app.updates, 'read_releases', lambda: (RELEASES, SWAP))
    monkeypatch.setattr(app.updates, 'cuda_available', lambda: True)
    monkeypatch.setattr(app.updates, 'version_output', lambda program: 'version: 0.6.0-dev (build 11564, commit 08ffba21e)' if 'llama-server' in str(program) else 'version: v267 (5fd9b70)')
    monkeypatch.setattr(app.updates, 'npm_latest', lambda package: {'search-server': '1.1.0', 'browser-server': '2.0.0', 'kinetograph': '0.3.0'}[package])
    monkeypatch.setattr(app.updates, 'pypi_latest', lambda package: {'pywebview': '6.2.1', 'pywinpty': '2.1.0'}.get(package, '0'))
    package = tmp_path / 'kinetograph' / 'node_modules' / 'kinetograph' / 'package.json'
    package.parent.mkdir(parents=True)
    package.write_text(json.dumps({'version': '0.2.5'}), encoding='utf-8')
    monkeypatch.setattr(app.updates, 'KINETOGRAPH', package)
    requirements = tmp_path / 'requirements.txt'
    requirements.write_text('pywebview==6.2.1\npywinpty==2.0.15\n', encoding='utf-8')
    monkeypatch.setattr(app.updates, 'HERE', tmp_path)
    monkeypatch.setattr(app.updates, 'configured_models', lambda: [{'id': 'writer', 'kind': 'text'}, {'id': 'pictures', 'kind': 'image'}, {'id': 'big', 'kind': 'text'}])
    monkeypatch.setattr(app.updates, 'load_config', lambda: {'models': {'writer': {'cmd': 'llama-server.exe -m w.gguf'}, 'pictures': {'cmd': 'comfyui.bat'},
                                                                      'big': {'cmd': 'C:\\strata-src\\Strata\\run-big.bat'}}})
    monkeypatch.setattr(app.updates, 'git_tag', lambda folder: {'ComfyUI': 'v0.43.0', 'Strata': 'v0.2.6'}.get(folder.name, ''))
    monkeypatch.setattr(app.updates, 'github_latest', lambda repo: {'Comfy-Org/ComfyUI': 'v0.44.1', 'Niko1221/Strata': 'v0.2.6'}[repo])
    monkeypatch.setattr(app.updates, 'installed_version', lambda program: {'opencode': '1.19.0', 'claude': '2.1.318'}.get(program, ''))
    monkeypatch.setattr(app.updates, 'npm_latest', lambda package: {'search-server': '1.1.0', 'browser-server': '2.0.0', 'kinetograph': '0.3.0',
                                                                     'opencode-ai': '1.20.0', '@anthropic-ai/claude-code': '2.1.318'}[package])


def test_the_programs_versions_are_read_from_their_own_output(versions):
    assert llama_cpp_version() == 'b11564' and llama_swap_version() == 'v267'


def test_only_what_is_behind_is_listed_with_who_updates_it(versions, monkeypatch):
    rows = {row['name']: row for row in available_updates()}
    assert rows['llama.cpp']['newest'] == 'b12000' and rows['llama.cpp']['how'] == 'program'
    assert rows['llama-swap'] == {'name': 'llama-swap', 'current': 'v267', 'newest': 'v270', 'how': 'program'}
    assert rows['search-server (tool server search)'] == {'name': 'search-server (tool server search)', 'package': 'search-server', 'current': '1.0.0', 'newest': '1.1.0', 'how': 'pin'}
    assert 'browser-server (tool server browser)' not in rows
    assert rows['kinetograph']['how'] == 'command' and 'kinetograph@0.3.0' in rows['kinetograph']['command']
    assert rows['pywinpty (Python package)']['newest'] == '2.1.0' and 'pywebview (Python package)' not in rows
    assert rows['pywinpty (Python package)']['how'] == 'code'
    assert {key: rows['ComfyUI'][key] for key in ('current', 'newest', 'how', 'stop')} == {'current': 'v0.43.0', 'newest': 'v0.44.1', 'how': 'command', 'stop': ['pictures']}
    assert rows['ComfyUI']['command'].endswith('update_comfyui_stable.bat') and 'Strata' not in rows
    monkeypatch.setattr(app.updates, 'github_latest', lambda repo: 'v0.2.10')
    strata = {row['name']: row for row in available_updates()}['Strata']
    assert strata['how'] == 'command' and strata['command'].endswith('UPDATE.bat') and strata['stop'] == ['big']
    assert rows['OpenCode (coding agent)'] == {'name': 'OpenCode (coding agent)', 'current': '1.19.0', 'newest': '1.20.0', 'how': 'after',
                                               'command': 'npm install -g opencode-ai@1.20.0'}
    assert 'Claude Code (coding agent)' not in rows


def test_a_program_that_is_not_installed_has_no_row(versions, monkeypatch):
    monkeypatch.setattr(app.updates, 'git_tag', lambda folder: '')
    monkeypatch.setattr(app.updates, 'installed_version', lambda program: '')
    assert [row['name'] for row in available_updates() if row['name'] in ('ComfyUI', 'Strata') or 'coding agent' in row['name']] == []


def test_a_pin_without_a_version_is_not_a_row(versions, monkeypatch):
    monkeypatch.setattr(app.updates, 'read_json', lambda path, default: {'servers': {'k': {'command': 'node', 'args': ['%LOCALAPPDATA%/k/cli.js', 'mcp']}}})
    assert mcp_rows() == []


@pytest.fixture
def programs(monkeypatch, tmp_path):
    """llama.cpp and llama-swap as two folders, llama-swap's stop and start recorded."""
    order = []
    folders = [tmp_path / 'llama.cpp' / 'bin', tmp_path / 'llama-swap']
    for folder in folders:
        folder.mkdir(parents=True)
        (folder / 'program.exe').write_text(f'old {folder.name}', encoding='utf-8')
    monkeypatch.setattr(app.updates, 'PROGRAM_FOLDERS', folders)
    monkeypatch.setattr(app.updates, 'stop_swap', lambda: order.append('stop'))
    monkeypatch.setattr(app.updates, 'start_swap', lambda: order.append('start'))
    monkeypatch.setattr(app.updates, 'stop_model', lambda model_id: order.append(f'unload {model_id}'))
    monkeypatch.setattr(app.updates, 'stop_mcp_servers', lambda: order.append('tool servers'))
    monkeypatch.setattr(app.updates, 'remember_config', lambda message: order.append('remembered'))
    return folders, order


def behind_until_updated(monkeypatch, rows, fixed):
    """`available_updates` before the job lists the rows; afterwards only the ones not in `fixed`."""
    calls = []
    monkeypatch.setattr(app.updates, 'available_updates', lambda: calls.append(1) or [row for row in rows if len(calls) == 1 or row['name'] not in fixed])


def test_update_everything_does_every_row_llocal_can_and_names_what_is_left(monkeypatch, tmp_path, programs):
    folders, order = programs
    mcp = tmp_path / 'mcp.yaml'
    mcp.write_text(json.dumps({'servers': {'search': {'command': 'npx', 'args': ['-y', 'search-server@1.0.0']}, 'local': {'command': 'node'}}}), encoding='utf-8')
    monkeypatch.setattr(app.updates, 'MCP', mcp)
    script = tmp_path / 'update.bat'
    script.write_text('@echo updating in %CD%\n', encoding='utf-8')
    rows = [{'name': 'llama.cpp', 'current': 'b1', 'newest': 'b2', 'how': 'program'},
            {'name': 'search-server (tool server search)', 'package': 'search-server', 'current': '1.0.0', 'newest': '1.1.0', 'how': 'pin'},
            {'name': 'ComfyUI', 'current': 'v1', 'newest': 'v2', 'how': 'command', 'command': str(script), 'stop': ['pictures']},
            {'name': 'OpenCode (coding agent)', 'current': '1', 'newest': '2', 'how': 'after', 'command': 'npm install -g opencode-ai@2'},
            {'name': 'pywinpty (Python package)', 'current': '1', 'newest': '2', 'how': 'code', 'command': 'py -3.12 -m pip install pywinpty==2'}]
    behind_until_updated(monkeypatch, rows, {'llama.cpp', 'search-server (tool server search)', 'ComfyUI'})
    monkeypatch.setattr(app.updates, 'fetch_programs', lambda job_id: order.append('fetch'))
    outcome = update_everything()
    assert outcome['updated'] == ['llama.cpp', 'search-server (tool server search)', 'ComfyUI'] and outcome['failed'] == {}
    assert [row['name'] for row in outcome['left']] == ['OpenCode (coding agent)', 'pywinpty (Python package)']
    assert json.loads(mcp.read_text(encoding='utf-8'))['servers'] == {'search': {'command': 'npx', 'args': ['-y', 'search-server@1.1.0']}, 'local': {'command': 'node'}}
    assert order == ['stop', 'fetch', 'remembered', 'tool servers', 'unload pictures']
    assert [(folder.with_name(folder.name + '-previous') / 'program.exe').read_text(encoding='utf-8') for folder in folders] == ['old bin', 'old llama-swap']


def test_a_failed_row_is_named_with_its_reason_and_the_next_row_still_runs(monkeypatch, tmp_path, programs):
    folders, order = programs
    script = tmp_path / 'update.bat'
    script.write_text('@echo the network is gone\n@exit /b 3\n', encoding='utf-8')
    rows = [{'name': 'llama.cpp', 'current': 'b1', 'newest': 'b2', 'how': 'program'},
            {'name': 'Strata', 'current': 'v1', 'newest': 'v2', 'how': 'command', 'command': str(script), 'stop': []},
            {'name': 'kinetograph', 'current': '1', 'newest': '2', 'how': 'command', 'command': 'echo done'}]
    behind_until_updated(monkeypatch, rows, {'kinetograph'})

    def half_done(job_id):
        (folders[0] / 'program.exe').write_text('half new', encoding='utf-8')
        raise KeyError('llama-b12116-bin-win-cuda-13.4-x64.zip')

    monkeypatch.setattr(app.updates, 'fetch_programs', half_done)
    outcome = update_everything()
    assert outcome['updated'] == ['kinetograph'] and list(outcome['failed']) == ['llama.cpp', 'Strata']
    assert 'llama-b12116' in outcome['failed']['llama.cpp'] and 'the network is gone' in outcome['failed']['Strata']
    assert [(folder / 'program.exe').read_text(encoding='utf-8') for folder in folders] == ['old bin', 'old llama-swap'] and order[-1] == 'start'


def test_a_row_still_behind_after_its_update_counts_as_failed(monkeypatch, tmp_path, programs):
    rows = [{'name': 'kinetograph', 'current': '1', 'newest': '2', 'how': 'command', 'command': 'echo nothing changed'}]
    behind_until_updated(monkeypatch, rows, set())
    outcome = update_everything()
    assert outcome['updated'] == [] and outcome['failed'] == {'kinetograph': 'still 1 after the update, newest is 2'}


def test_restore_programs_puts_the_kept_programs_back(monkeypatch, programs):
    folders, order = programs
    for folder in folders:
        kept = folder.with_name(folder.name + '-previous')
        kept.mkdir()
        (kept / 'program.exe').write_text(f'kept {folder.name}', encoding='utf-8')
    restore_programs()
    assert [(folder / 'program.exe').read_text(encoding='utf-8') for folder in folders] == ['kept bin', 'kept llama-swap'] and order == ['stop', 'start']
