"""Server fixtures: app.server.Handler in-process on a free port, a synthetic project, and llama-swap on a per-test port: dead, or the fake below."""
import hashlib
import http.client
import json
import socket
import struct
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

import app.chats
import app.config
import app.documents
import app.assistant_work
import app.autocomplete
import app.mcp
import app.models
import app.phone
import app.pictures
import app.server
from app.queue import run_job
from app.server import Handler
from app.state import active_jobs, current, job_queue, private_sessions, queue_state, terminals

PROJECT_FILES = ('defaults/models.yaml', 'defaults/agents.yaml', 'defaults/mcp.yaml', 'ASSISTANT.md')


def free_port():
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        return probe.getsockname()[1]


def models_config(swap_address):
    return {'logLevel': 'info', 'captureBuffer': 0, 'macros': {'llama-server': 'llama-server.exe --host 127.0.0.1 --port 8090'}, 'models': {
        'writer': {'name': 'Writer 8B', 'cmd': '${llama-server} -m ${env.LOCALAPPDATA}\\test-models\\writer.gguf --alias writer -c 8192',
                   'proxy': swap_address, 'ttl': 0, 'metadata': {'kind': 'text', 'note': 'Writes letters.', 'badges': ['Dense', '4-bit']}},
        'coder': {'name': 'Coder 30B', 'cmd': 'run-coder.bat', 'proxy': swap_address, 'checkEndpoint': '/v1/models', 'ttl': 0,
                  'metadata': {'kind': 'coding', 'note': 'Writes code.', 'badges': ['MoE']}},
        'moss': {'name': 'MOSS-Image', 'cmd': 'comfyui.bat', 'proxy': swap_address, 'checkEndpoint': '/system_stats', 'ttl': 0,
                 'metadata': {'kind': 'image', 'note': 'Draws pictures.', 'badges': [], 'imageModel': 'moss.safetensors'}},
        'embed': {'name': 'Embeddings', 'cmd': 'embed.bat', 'proxy': swap_address, 'ttl': 0,
                  'metadata': {'kind': 'embedding', 'note': 'Vectors for documents.', 'badges': ['Embeddings']}},
        'suggester': {'name': 'Suggester 2B', 'cmd': 'suggest.bat', 'proxy': swap_address, 'ttl': 0,
                      'metadata': {'kind': 'autocomplete', 'note': 'Suggests what you type next.', 'badges': []}},
    }}


def agents_config():
    return {'agents': {'opencode': {'name': 'OpenCode', 'command': 'opencode --model llocal/{model}', 'env': {'OPENCODE_CONFIG': '{config_file}'}}}}


def mcp_config():
    return {'servers': {'search': {'name': 'Web search', 'command': 'npx', 'args': ['-y', 'search-server@1.0.0'], 'chat': True, 'agents': True}}}


def gguf_bytes(metadata):
    def text(value):
        encoded = value.encode('utf-8')
        return struct.pack('<Q', len(encoded)) + encoded

    def entry(key, value):
        return text(key) + (struct.pack('<II', 4, value) if isinstance(value, int) else struct.pack('<I', 8) + text(value))

    return b'GGUF' + struct.pack('<IQQ', 3, 0, len(metadata)) + b''.join(entry(key, value) for key, value in metadata.items())


def fingerprints():
    return {name: hashlib.sha256((app.config.HERE / name).read_bytes()).hexdigest() for name in PROJECT_FILES}


@pytest.fixture(scope='session', autouse=True)
def project_files_stay_untouched():
    before = fingerprints()
    yield
    assert fingerprints() == before


@pytest.fixture(autouse=True)
def swap_port(monkeypatch):
    """Each test gets its own llama-swap port, so a test run of another layer on 8199 never answers here."""
    port = free_port()
    for module in (app.config, app.models, app.server, app.assistant_work, app.documents, app.autocomplete):
        monkeypatch.setattr(module, 'SWAP', f'http://127.0.0.1:{port}')
    for module in (app.config, app.models):
        monkeypatch.setattr(module, 'SWAP_PORT', port)
    return port


@pytest.fixture(autouse=True)
def project(tmp_path, monkeypatch, swap_port):
    folder = tmp_path / 'project'
    (folder / 'skills' / 'models').mkdir(parents=True)
    for name, content in (('models.yaml', models_config(f'http://127.0.0.1:{swap_port}')), ('agents.yaml', agents_config()), ('mcp.yaml', mcp_config())):
        (folder / name).write_text(json.dumps(content, indent=2), encoding='utf-8')
    (folder / 'ASSISTANT.md').write_text('# Assistant\n', encoding='utf-8')
    (folder / 'skills' / 'models' / 'SKILL.md').write_text('---\nname: Models\ndescription: Models.\n---\n', encoding='utf-8')
    model_file = app.config.APP_DATA.parent / 'test-models' / 'writer.gguf'
    model_file.parent.mkdir(parents=True, exist_ok=True)
    model_file.write_bytes(gguf_bytes({'general.architecture': 'llama', 'general.name': 'Writer', 'general.size_label': '8B',
                                       'llama.context_length': 32768}))
    for module, name, path in ((app.config, 'CONFIG', folder / 'models.yaml'), (app.models, 'CONFIG', folder / 'models.yaml'),
                               (app.config, 'AGENTS', folder / 'agents.yaml'), (app.assistant_work, 'AGENTS', folder / 'agents.yaml'),
                               (app.config, 'MCP', folder / 'mcp.yaml'), (app.assistant_work, 'MCP', folder / 'mcp.yaml'), (app.mcp, 'MCP', folder / 'mcp.yaml'),
                               (app.assistant_work, 'HERE', folder), (app.assistant_work, 'SKILLS', folder / 'skills'), (app.assistant_work, 'APP_DATA', tmp_path),
                               (app.config, 'OVERRIDES', folder / 'overrides.json'), (app.models, 'OVERRIDES', folder / 'overrides.json'),
                               (app.models, 'SWAP_CONFIG', folder / 'swap.yaml'), (app.models, 'SPEEDS', tmp_path / 'speeds.json'),
                               (app.config, 'SETTINGS', tmp_path / 'settings.json'), (app.phone, 'SETTINGS', tmp_path / 'settings.json'),
                               (app.chats, 'CHATS', tmp_path / 'chats'), (app.chats, 'HISTORY', tmp_path / 'history.json'),
                               (app.pictures, 'PICTURES', tmp_path / 'pictures')):
        monkeypatch.setattr(module, name, path)
    monkeypatch.setattr(app.models, 'config_problem', lambda path: '')
    monkeypatch.setattr(app.assistant_work, 'config_problem', lambda path: '')
    monkeypatch.setattr(app.models, 'gpu_now', lambda: {'used': 1000, 'total': 16384})
    monkeypatch.setitem(app.state.swap_inputs, 'stamp', None)
    return folder


@pytest.fixture(autouse=True)
def leaves_no_job_or_session_behind():
    yield
    leftovers = {'queue': list(job_queue), 'running': queue_state['running'], 'jobs': list(active_jobs), 'private': list(private_sessions),
                 'terminals': list(terminals)}
    job_queue.clear()
    queue_state.update({'running': None, 'riders': set()})
    active_jobs.clear()
    private_sessions.clear()
    terminals.clear()
    current.__dict__.clear()
    assert leftovers == {'queue': [], 'running': None, 'jobs': [], 'private': [], 'terminals': []}


class Response:
    def __init__(self, status, headers, body):
        self.status = status
        self.headers = headers
        self.body = body

    def json(self):
        return json.loads(self.body)

    def events(self):
        return [json.loads(line[6:]) for line in self.body.decode('utf-8').splitlines() if line.startswith('data: ')]


class Client:
    def __init__(self, port):
        self.port = port

    def request(self, method, path, body=None, device=None, timeout=30, window=None, headers=None):
        connection = http.client.HTTPConnection('127.0.0.1', self.port, timeout=timeout)
        headers = {'Content-Type': 'application/json', **({'Cookie': f'llocal_device={device}'} if device else {}),
                   **({'X-Llocal-Window': window} if window else {}), **(headers or {})}
        connection.request(method, path, json.dumps(body) if body is not None else None, headers)
        response = connection.getresponse()
        result = Response(response.status, {name.lower(): value for name, value in response.getheaders()}, response.read())
        connection.close()
        return result

    def get(self, path, device=None):
        return self.request('GET', path, device=device)

    def post(self, path, body=None, device=None):
        return self.request('POST', path, body if body is not None else {}, device)

    def chat_body(self, text, session=None, model='writer', tools=False):
        return {'id': model, 'jobId': str(uuid.uuid4()), 'session': session or str(uuid.uuid4()), 'text': text, 'selection': [], 'tools': tools}

    def chat(self, text, session=None, model='writer', device=None, tools=False):
        body = self.chat_body(text, session, model, tools)
        return body, self.post('/api/chat', body, device)

    def chat_in_background(self, text, session=None, model='writer'):
        return Background(self, self.chat_body(text, session, model))

    def messages(self, chat_id, device=None):
        return self.get(f'/api/chats/{chat_id}', device).json()['messages']


class Background:
    """A prompt sent from another thread, as a page does while the user types on."""

    def __init__(self, client, body):
        self.body = body
        self.job_id = body['jobId']
        self.sent = {}
        self.thread = threading.Thread(target=lambda: self.sent.update(response=client.post('/api/chat', body)))
        self.thread.start()

    def events(self):
        self.thread.join(30)
        assert not self.thread.is_alive()
        return self.sent['response'].events()


@pytest.fixture(scope='session')
def server():
    httpd = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    httpd.daemon_threads = True
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield httpd
    httpd.shutdown()
    httpd.server_close()


@pytest.fixture
def llocal(server):
    return Client(server.server_port)


def wait_until(condition, seconds=10):
    deadline = time.time() + seconds
    while not condition():
        assert time.time() < deadline, 'timed out'
        time.sleep(0.02)


class FakeSwap:
    """llama-swap as llocal sees it: /running, model loads and unloads, and streamed OpenAI chat completions, recorded in arrival order."""

    def __init__(self):
        self.requests = []
        self.keys = []
        self.running = {}
        self.gates = []
        self.answer = lambda body: {'chunks': [{'content': 'Hello '}, {'content': f"from {body['model']}"}]}

    def gate(self):
        event = threading.Event()
        self.gates.append(event)
        return event

    def last_user_text(self, body):
        return next(message['content'] for message in reversed(body['messages']) if message['role'] == 'user')


def fake_swap_handler(fake):
    class FakeSwapHandler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def send(self, status, data):
            body = json.dumps(data).encode()
            self.send_response(status)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == '/running':
                self.send(200, {'running': [{'model': model, 'state': state} for model, state in fake.running.items()]})
            elif self.path.startswith('/upstream/'):
                self.send(200, {'status': 'ok'})
            else:
                self.send(404, {'error': 'not found'})

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers.get('Content-Length', 0))) or b'{}')
            if self.path.startswith('/api/models/unload/'):
                self.send(200, {})
            elif self.path == '/v1/chat/completions':
                fake.requests.append(body)
                fake.keys.append(self.headers.get('Authorization'))
                if body.get('stream') is not False:
                    self.stream(fake.answer(body), (body.get('stream_options') or {}).get('include_usage'))
                else:
                    content = ''.join(step.get('content', '') for step in fake.answer(body)['chunks'] if isinstance(step, dict))
                    self.send(200, {'choices': [{'index': 0, 'message': {'role': 'assistant', 'content': content}}]})
            elif self.path == '/v1/embeddings':
                texts = body['input'] if isinstance(body['input'], list) else [body['input']]
                self.send(200, {'data': [{'index': index, 'embedding': [text.lower().count('fox') + 0.01, text.lower().count('dog') + 0.01, 1.0]}
                                         for index, text in enumerate(texts)]})
            else:
                self.send(404, {'error': 'not found'})

        def stream(self, reply, with_usage=False):
            if reply.get('drop'):
                self.close_connection = True
                self.connection.close()
                return
            if 'status' in reply:
                self.send(reply['status'], {'error': {'message': reply.get('message', 'the model crashed'), 'type': reply.get('type', 'server_error')}})
                return
            self.send_response(200)
            self.send_header('Content-Type', 'text/event-stream')
            self.end_headers()
            for step in reply['chunks']:
                if isinstance(step, threading.Event):
                    step.wait(30)
                    continue
                self.wfile.write(b'data: ' + json.dumps({'choices': [{'index': 0, 'delta': step}]}).encode() + b'\n\n')
                self.wfile.flush()
            finish = 'tool_calls' if any(isinstance(step, dict) and 'tool_calls' in step for step in reply['chunks']) else 'stop'
            self.wfile.write(b'data: ' + json.dumps({'choices': [{'index': 0, 'delta': {}, 'finish_reason': finish}]}).encode() + b'\n\n')
            if with_usage:
                usage = {'prompt_tokens': 1200, 'completion_tokens': 34, 'total_tokens': 1234}
                self.wfile.write(b'data: ' + json.dumps({'choices': [], 'usage': usage}).encode() + b'\n\n')
            self.wfile.write(b'data: [DONE]\n\n')

    return FakeSwapHandler


class ExclusiveServer(ThreadingHTTPServer):
    allow_reuse_address = False
    daemon_threads = True

    def server_bind(self):
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


@pytest.fixture
def swap(swap_port):
    fake = FakeSwap()
    httpd = ExclusiveServer(('127.0.0.1', swap_port), fake_swap_handler(fake))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield fake
    for gate in fake.gates:
        gate.set()
    httpd.shutdown()
    httpd.server_close()


class GpuHolder:
    """A job that holds the graphics card until released, so the jobs sent after it wait in the queue."""

    def __init__(self):
        self.job_id = str(uuid.uuid4())
        self.release_event = threading.Event()
        job = {'jobId': self.job_id, 'text': 'holding the card', 'model': 'moss', 'kind': 'picture'}
        self.thread = threading.Thread(target=run_job, args=(job, lambda: self.release_event.wait(30)))
        self.thread.start()
        wait_until(lambda: queue_state['running'] == self.job_id)

    def release(self):
        self.release_event.set()
        self.thread.join(30)


@pytest.fixture
def gpu_holder():
    holder = GpuHolder()
    yield holder
    holder.release()


@pytest.fixture
def waiting_for():
    def wait(count):
        wait_until(lambda: len(job_queue) == count)
    return wait


@pytest.fixture
def eventually():
    return wait_until
