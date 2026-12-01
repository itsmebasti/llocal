"""First start: the local config grows from shipped defaults, missing programs are fetched from their GitHub releases and unpacked flat."""
import http.server
import io
import json
import threading
import zipfile

import pytest

import app.history
import app.setup
from app.setup import extract_flat, first_start, install_programs, missing_programs, program_downloads

LLAMA_RELEASES = [
    {'tag_name': 'v0.8.0', 'assets': [{'name': 'source.tar.gz', 'browser_download_url': 'https://x/source.tar.gz'}]},
    {'tag_name': 'b11971', 'assets': [{'name': name, 'browser_download_url': f'https://x/{name}'} for name in (
        'cudart-llama-bin-win-cuda-12.4-x64.zip', 'cudart-llama-bin-win-cuda-13.4-x64.zip', 'llama-b11971-bin-win-cpu-x64.zip',
        'llama-b11971-bin-win-cuda-12.4-x64.zip', 'llama-b11971-bin-win-cuda-13.4-x64.zip', 'llama-b11971-bin-win-vulkan-x64.zip',
        'llama-b11971-bin-ubuntu-vulkan-x64.tar.gz')]},
]
SWAP_RELEASE = {'tag_name': 'v268', 'assets': [{'name': 'llama-swap_268_linux_amd64.tar.gz', 'browser_download_url': 'https://x/linux'},
                                              {'name': 'llama-swap_268_windows_amd64.zip', 'browser_download_url': 'https://x/llama-swap_268_windows_amd64.zip'}]}


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(app.setup, 'APP_DATA', tmp_path / 'llocal')
    monkeypatch.setattr(app.setup, 'LLAMA_CPP', tmp_path / 'llama.cpp')
    monkeypatch.setattr(app.setup, 'LLAMA_SERVER_EXE', tmp_path / 'llama.cpp' / 'bin' / 'llama-server.exe')
    monkeypatch.setattr(app.setup, 'SWAP_EXE', tmp_path / 'llama-swap' / 'llama-swap.exe')
    monkeypatch.setattr(app.setup, 'AGENTS', tmp_path / 'llocal' / 'agents.yaml')
    monkeypatch.setattr(app.setup, 'AGENT_SESSIONS', tmp_path / 'llocal' / 'agent-sessions.json')
    monkeypatch.setattr(app.setup, 'MCP', tmp_path / 'llocal' / 'mcp.yaml')
    monkeypatch.setattr(app.history, 'APP_DATA', tmp_path / 'llocal')
    monkeypatch.setattr(app.history, 'HISTORY', tmp_path / 'llocal' / 'config-history')
    return tmp_path


def test_files_from_before_the_agent_name_are_renamed_once_at_start(home):
    folder = home / 'llocal'
    folder.mkdir()
    (folder / 'harnesses.yaml').write_text(json.dumps({'harnesses': {'opencode': {'name': 'OpenCode', 'command': 'opencode'}}}), encoding='utf-8')
    (folder / 'harness-sessions.json').write_text(json.dumps([{'id': 's1', 'harness': 'opencode', 'model': 'coder', 'folder': 'C:/shop', 'harnessSession': 'ses_1', 'title': 'Fix'}]), encoding='utf-8')
    (folder / 'mcp.yaml').write_text(json.dumps({'servers': {'search': {'command': 'npx', 'chat': True, 'harnesses': True}}}), encoding='utf-8')
    (folder / 'harnesses').mkdir()
    first_start()
    assert json.loads((folder / 'agents.yaml').read_text(encoding='utf-8')) == {'agents': {'opencode': {'name': 'OpenCode', 'command': 'opencode'}}}
    assert json.loads((folder / 'agent-sessions.json').read_text(encoding='utf-8')) == [{'id': 's1', 'model': 'coder', 'folder': 'C:/shop', 'title': 'Fix', 'agent': 'opencode', 'agentSession': 'ses_1'}]
    assert json.loads((folder / 'mcp.yaml').read_text(encoding='utf-8'))['servers']['search'] == {'command': 'npx', 'chat': True, 'agents': True}
    assert (folder / 'agents').is_dir() and not (folder / 'harnesses.yaml').exists() and not (folder / 'harness-sessions.json').exists() and not (folder / 'harnesses').exists()


def test_files_from_before_the_assistant_name_are_renamed_once_at_start(home):
    folder = home / 'llocal'
    (folder / 'maintain-work').mkdir(parents=True)
    (folder / 'tools').mkdir()
    (folder / 'tools' / 'maintain-opencode.json').write_text('{}', encoding='utf-8')
    (folder / 'agent-sessions.json').write_text(json.dumps([{'id': 's1', 'agent': 'opencode', 'title': 'Assistant: add Helper', 'maintain': True},
                                                            {'id': 's2', 'agent': 'opencode', 'title': 'Fix'}]), encoding='utf-8')
    first_start()
    first_start()
    sessions = json.loads((folder / 'agent-sessions.json').read_text(encoding='utf-8'))
    assert sessions == [{'id': 's1', 'agent': 'opencode', 'title': 'Assistant: add Helper', 'assistant': True}, {'id': 's2', 'agent': 'opencode', 'title': 'Fix'}]
    assert (folder / 'assistant-work').is_dir() and not (folder / 'maintain-work').exists() and not (folder / 'tools' / 'maintain-opencode.json').exists()


def test_first_start_copies_the_defaults_and_never_overwrites_them(home):
    first_start()
    local = home / 'llocal' / 'models.yaml'
    assert set(json.loads(local.read_text(encoding='utf-8'))) >= {'macros', 'models'}
    assert json.loads((home / 'llocal' / 'mcp.yaml').read_text(encoding='utf-8')) == json.loads((app.setup.DEFAULTS / 'mcp.yaml').read_text(encoding='utf-8'))
    local.write_text('{"mine": true}', encoding='utf-8')
    first_start()
    assert local.read_text(encoding='utf-8') == '{"mine": true}'


def test_the_shipped_starter_model_downloads_itself():
    starter = json.loads((app.setup.DEFAULTS / 'models.yaml').read_text(encoding='utf-8'))['models']
    assert len(starter) == 1
    (entry,) = starter.values()
    assert entry['metadata']['kind'] == 'text' and entry['metadata']['download']['repo'] and entry['metadata']['download']['file'].endswith('.gguf')
    assert entry['metadata']['download']['file'] in entry['cmd'] and '--context-shift' not in entry['cmd']


def test_missing_programs_names_what_is_not_installed(home):
    assert missing_programs() == ['llama.cpp', 'llama-swap']
    app.setup.SWAP_EXE.parent.mkdir(parents=True)
    app.setup.SWAP_EXE.write_bytes(b'exe')
    assert missing_programs() == ['llama.cpp']


def test_an_nvidia_card_gets_the_newest_cuda_build_with_its_runtime(home):
    downloads = program_downloads(LLAMA_RELEASES, SWAP_RELEASE, cuda=True)
    assert [(name, str(target.relative_to(home))) for name, _, target in downloads] == [
        ('llama-b11971-bin-win-cuda-13.4-x64.zip', 'llama.cpp\\bin'), ('cudart-llama-bin-win-cuda-13.4-x64.zip', 'llama.cpp\\bin'),
        ('llama-swap_268_windows_amd64.zip', 'llama-swap')]
    assert all(url == f'https://x/{name}' for name, url, _ in downloads)


def test_any_other_card_gets_the_vulkan_build(home):
    assert [name for name, _, _ in program_downloads(LLAMA_RELEASES, SWAP_RELEASE, cuda=False)] == [
        'llama-b11971-bin-win-vulkan-x64.zip', 'llama-swap_268_windows_amd64.zip']


def zip_bytes(files):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return buffer.getvalue()


@pytest.mark.parametrize('layout', ['flat', 'one folder'])
def test_an_archive_unpacks_to_files_directly_in_the_target(tmp_path, layout):
    prefix = '' if layout == 'flat' else 'llama-b11971-bin-win/'
    archive = tmp_path / 'build.zip'
    archive.write_bytes(zip_bytes({f'{prefix}llama-server.exe': b'exe', f'{prefix}ggml.dll': b'dll', f'{prefix}docs/README.md': b'doc'}))
    extract_flat(archive, tmp_path / 'bin')
    assert (tmp_path / 'bin' / 'llama-server.exe').read_bytes() == b'exe' and (tmp_path / 'bin' / 'docs' / 'README.md').read_bytes() == b'doc'


def test_install_fetches_every_program_unpacks_it_and_then_starts_llama_swap(home, monkeypatch):
    archives = {'/llama.zip': zip_bytes({'llama-server.exe': b'server', 'ggml.dll': b'dll'}), '/cudart.zip': zip_bytes({'cudart64_13.dll': b'cuda'}),
                '/swap.zip': zip_bytes({'llama-swap_268_windows_amd64/llama-swap.exe': b'swap'})}

    class Files(http.server.BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def do_GET(self):
            self.send_response(200)
            self.send_header('Content-Length', str(len(archives[self.path])))
            self.end_headers()
            self.wfile.write(archives[self.path])

    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Files)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f'http://127.0.0.1:{server.server_address[1]}'
    started = []
    monkeypatch.setattr(app.setup, 'program_downloads', lambda releases, swap_release, cuda: [
        ('llama.zip', f'{base}/llama.zip', app.setup.LLAMA_CPP / 'bin'), ('cudart.zip', f'{base}/cudart.zip', app.setup.LLAMA_CPP / 'bin'),
        ('swap.zip', f'{base}/swap.zip', app.setup.SWAP_EXE.parent)])
    monkeypatch.setattr(app.setup, 'read_releases', lambda: ([], {}))
    monkeypatch.setattr(app.setup, 'start_swap', lambda: started.append(True))
    install_programs()
    server.shutdown()
    assert missing_programs() == [] and (app.setup.LLAMA_CPP / 'bin' / 'cudart64_13.dll').read_bytes() == b'cuda'
    assert app.setup.SWAP_EXE.read_bytes() == b'swap' and started == [True]
    assert not list((home / 'llocal' / 'downloads').glob('*')) and not app.state.active_jobs


def test_an_existing_install_gets_the_llocal_assistant_server_once_and_keeps_its_own_servers(home):
    folder = home / 'llocal'
    folder.mkdir()
    (folder / 'mcp.yaml').write_text(json.dumps({'servers': {'mine': {'command': 'npx', 'args': ['mine'], 'chat': True, 'agents': False},
                                                             'old-llocal': {'command': 'llocal.py', 'args': ['features'], 'chat': False, 'agents': True}}}), encoding='utf-8')
    first_start()
    first_start()
    servers = json.loads((folder / 'mcp.yaml').read_text(encoding='utf-8'))['servers']
    assert sorted(servers) == ['llocal-features', 'mine'] and servers['llocal-features']['command'] == '{llocal}'


def test_a_release_still_uploading_its_files_is_skipped_for_the_newest_complete_one(home):
    uploading = {'tag_name': 'b11980', 'assets': [{'name': 'cudart-llama-bin-win-cuda-13.4-x64.zip', 'browser_download_url': 'https://x/cudart-new'},
                                                  {'name': 'llama-b11980-bin-win-cpu-x64.zip', 'browser_download_url': 'https://x/cpu-new'}]}
    names = [name for name, _, _ in program_downloads([LLAMA_RELEASES[0], uploading, *LLAMA_RELEASES[1:]], SWAP_RELEASE, cuda=True)]
    assert names == ['llama-b11971-bin-win-cuda-13.4-x64.zip', 'cudart-llama-bin-win-cuda-13.4-x64.zip', 'llama-swap_268_windows_amd64.zip']
