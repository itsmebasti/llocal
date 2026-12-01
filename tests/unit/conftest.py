"""Unit fixtures: every test sees a synthetic models.yaml, agents.yaml, mcp.yaml and skills folder, never the project's own files."""
import hashlib
import json
import struct

import pytest
from hypothesis import HealthCheck, settings

import app.assistant
import app.chats
import app.comfy
import app.config
import app.assistant_work
import app.mcp
import app.models
import app.phone
import app.updates
import app.pictures
from app.state import active_jobs, current, job_queue, private_sessions, queue_state

settings.register_profile('llocal', suppress_health_check=[HealthCheck.function_scoped_fixture], deadline=None, database=None)
settings.load_profile('llocal')

PROJECT_FILES = ('defaults/models.yaml', 'defaults/agents.yaml', 'defaults/mcp.yaml', 'ASSISTANT.md')
DEAD_PORT = 'http://127.0.0.1:8199'


def models_config():
    return {'logLevel': 'info', 'captureBuffer': 0, 'macros': {'llama-server': 'llama-server.exe --host 127.0.0.1 --port 8090'}, 'models': {
        'writer': {'name': 'Writer 8B', 'cmd': '${llama-server} -m ${env.LOCALAPPDATA}\\test-models\\writer.gguf --alias writer -c 8192',
                   'proxy': DEAD_PORT, 'ttl': 0, 'metadata': {'kind': 'text', 'note': 'Writes letters.', 'badges': ['Dense', '4-bit']}},
        'coder': {'name': 'Coder 30B', 'cmd': 'run-coder.bat', 'proxy': DEAD_PORT, 'checkEndpoint': '/v1/models', 'ttl': 0,
                  'metadata': {'kind': 'coding', 'note': 'Writes code.', 'badges': ['MoE']}},
        'moss': {'name': 'MOSS-Image', 'cmd': 'comfyui.bat', 'proxy': DEAD_PORT, 'checkEndpoint': '/system_stats', 'ttl': 0,
                 'metadata': {'kind': 'image', 'note': 'Draws pictures.', 'badges': [], 'imageModel': 'moss.safetensors'}},
        'embed': {'name': 'Embeddings', 'cmd': '${llama-server} -m ${env.LOCALAPPDATA}\\test-models\\embed.gguf --alias embed --embedding --port 8091',
                  'proxy': 'http://127.0.0.1:8091', 'ttl': 0, 'metadata': {'kind': 'embedding', 'note': 'Vectors for documents.', 'badges': ['Embeddings']}},
    }}


def agents_config():
    return {'agents': {
        'opencode': {'name': 'OpenCode', 'command': 'opencode --model llocal/{model}', 'env': {'OPENCODE_CONFIG': '{config_file}'},
                     'config': {'provider': {'llocal': {'options': {'baseURL': '{llama_swap}/v1'}, 'models': {'{model}': {'name': '{model}'}}}}},
                     'mcp': 'opencode'},
        'claude': {'name': 'Claude Code', 'command': 'claude --model {model}', 'env': {'ANTHROPIC_BASE_URL': '{llama_swap}', 'ANTHROPIC_MODEL': '{model}'},
                   'mcp': 'claude'},
    }}


def mcp_config():
    return {'servers': {
        'search': {'name': 'Web search', 'command': 'npx', 'args': ['-y', 'search-server@1.0.0'], 'env': {'SEARCH_URL': 'http://127.0.0.1:8888'},
                   'chat': True, 'agents': True},
        'browser': {'name': 'Browser', 'command': 'npx', 'args': ['-y', 'browser-server@2.0.0'], 'chat': False, 'agents': True},
    }}


def gguf_bytes(metadata):
    def text(value):
        encoded = value.encode('utf-8')
        return struct.pack('<Q', len(encoded)) + encoded

    def entry(key, value):
        if isinstance(value, bool):
            return text(key) + struct.pack('<I?', 7, value)
        if isinstance(value, int):
            return text(key) + struct.pack('<II', 4, value)
        if isinstance(value, float):
            return text(key) + struct.pack('<If', 6, value)
        if isinstance(value, str):
            return text(key) + struct.pack('<I', 8) + text(value)
        if all(isinstance(item, str) for item in value):
            return text(key) + struct.pack('<IIQ', 9, 8, len(value)) + b''.join(text(item) for item in value)
        return text(key) + struct.pack('<IIQ', 9, 4, len(value)) + b''.join(struct.pack('<I', item) for item in value)

    return b'GGUF' + struct.pack('<IQQ', 3, 0, len(metadata)) + b''.join(entry(key, value) for key, value in metadata.items())


def fingerprints():
    return {name: hashlib.sha256((app.config.HERE / name).read_bytes()).hexdigest() for name in PROJECT_FILES}


@pytest.fixture(scope='session', autouse=True)
def project_files_stay_untouched():
    before = fingerprints()
    yield
    assert fingerprints() == before


@pytest.fixture(autouse=True)
def project(tmp_path_factory, monkeypatch):
    folder = tmp_path_factory.mktemp('project')
    for name, content in (('models.yaml', models_config()), ('agents.yaml', agents_config()), ('mcp.yaml', mcp_config())):
        (folder / name).write_text(json.dumps(content, indent=2), encoding='utf-8')
    (folder / 'ASSISTANT.md').write_text('# Assistant\n', encoding='utf-8')
    (folder / 'skills' / 'models').mkdir(parents=True)
    (folder / 'skills' / 'models' / 'SKILL.md').write_text(
        '---\nname: Models\ndescription: Add, change or remove a model.\n---\n\nThe steps.\n', encoding='utf-8')
    for module, name, path in ((app.config, 'CONFIG', folder / 'models.yaml'), (app.models, 'CONFIG', folder / 'models.yaml'),
                               (app.config, 'AGENTS', folder / 'agents.yaml'), (app.assistant_work, 'AGENTS', folder / 'agents.yaml'),
                               (app.config, 'MCP', folder / 'mcp.yaml'), (app.assistant_work, 'MCP', folder / 'mcp.yaml'), (app.mcp, 'MCP', folder / 'mcp.yaml'),
                               (app.updates, 'MCP', folder / 'mcp.yaml'),
                               (app.assistant_work, 'HERE', folder), (app.assistant_work, 'SKILLS', folder / 'skills'),
                               (app.config, 'OVERRIDES', folder / 'overrides.json'), (app.models, 'OVERRIDES', folder / 'overrides.json'),
                               (app.models, 'SWAP_CONFIG', folder / 'swap.yaml'), (app.config, 'SETTINGS', folder / 'settings.json'),
                               (app.phone, 'SETTINGS', folder / 'settings.json')):
        monkeypatch.setattr(module, name, path)
    monkeypatch.setattr(app.models, 'config_problem', lambda path: '')
    monkeypatch.setattr(app.assistant_work, 'config_problem', lambda path: '')
    return folder


@pytest.fixture
def gguf_file(tmp_path_factory):
    """Writes a GGUF file holding only the given metadata and returns its path."""
    def write(metadata, path=None):
        path = path or tmp_path_factory.mktemp('gguf') / 'model.gguf'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(gguf_bytes(metadata))
        return path
    return write


@pytest.fixture
def data_folders(tmp_path, monkeypatch):
    """Chats, pictures and the prompt history in this test's own folder."""
    monkeypatch.setattr(app.chats, 'CHATS', tmp_path / 'chats')
    monkeypatch.setattr(app.chats, 'HISTORY', tmp_path / 'history.json')
    monkeypatch.setattr(app.pictures, 'PICTURES', tmp_path / 'pictures')
    return tmp_path


@pytest.fixture(autouse=True)
def leaves_no_job_or_session_behind():
    yield
    leftovers = {'queue': list(job_queue), 'running': queue_state['running'], 'jobs': list(active_jobs), 'private': list(private_sessions)}
    job_queue.clear()
    queue_state.update({'running': None, 'riders': set()})
    active_jobs.clear()
    private_sessions.clear()
    current.__dict__.clear()
    assert leftovers == {'queue': [], 'running': None, 'jobs': [], 'private': []}
