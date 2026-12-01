"""The page against llocal's own server in this process, with a fake llama-swap on the test port and fake status bar readings."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import json
import os
import threading
import time

import pytest
from playwright.sync_api import expect

import app.assistant_work
import app.models
import app.server
import app.sessions
import app.setup
from app.config import SWAP_PORT, configured_models
from app.server import Handler
from app.state import active_jobs, private_sessions
from llocal_page import CALL, FAIL, HOLD, THINK

# Note: tests/conftest.py points LOCALAPPDATA at a temp folder, where Playwright would look for its browsers.
os.environ.setdefault('PLAYWRIGHT_BROWSERS_PATH', str(Path(os.environ['USERPROFILE']) / 'AppData' / 'Local' / 'ms-playwright'))


class Server(ThreadingHTTPServer):
    allow_reuse_address = False
    daemon_threads = True


class FakeSwap(BaseHTTPRequestHandler):
    """llama-swap's /running, loads, unloads and streamed answers; a [hold] prompt streams keep-alives until released, [fail] gets HTTP 500."""
    running = []
    release = threading.Event()

    def log_message(self, format, *args):
        pass

    def do_GET(self):
        if self.path == '/running':
            self.send_json({'running': [{'model': model_id, 'state': 'ready'} for model_id in self.running]})
        elif self.path == '/models':
            self.send_json({'data': [{'id': model['id']} for model in configured_models()]})
        else:
            self.send_json({})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get('Content-Length', 0))) or b'{}')
        if self.path != '/v1/chat/completions':
            self.send_json({})
            return
        if body.get('stream') is False:
            content = 'on a sofa' if body['messages'][0]['role'] == 'system' else 'Make it bigger\nNow in blue\nWhat else can you do?'
            self.send_json({'choices': [{'index': 0, 'message': {'role': 'assistant', 'content': content}}]})
            return
        prompt = body['messages'][-1]['content']
        if FAIL in prompt:
            self.send_json({'error': 'the model crashed'}, 500)
            return
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream')
        self.end_headers()
        try:
            if CALL in prompt and body['messages'][-1]['role'] == 'user':
                name, arguments = prompt.split(CALL, 1)[1].rsplit(']', 1)[0].split(' ', 1)
                call = {'index': 0, 'id': 'call_1', 'type': 'function', 'function': {'name': name, 'arguments': arguments}}
                self.write(b'data: ' + json.dumps({'choices': [{'delta': {'tool_calls': [call]}}]}).encode() + b'\n\n')
                self.write(b'data: [DONE]\n\n')
                return
            while HOLD in prompt and not self.release.wait(0.1):
                self.write(b': keep-alive\n\n')
            words = f'Answer to: {prompt}'.split(' ')
            for index, word in enumerate(words):
                if THINK in prompt and index == len(words) // 2:
                    for _ in range(4):
                        self.write(b'data: ' + json.dumps({'choices': [{'delta': {'reasoning_content': 'hmm '}}]}).encode() + b'\n\n')
                        time.sleep(0.3)
                self.write(b'data: ' + json.dumps({'choices': [{'delta': {'content': word + ' '}}]}).encode() + b'\n\n')
                time.sleep(0.02)
            self.write(b'data: [DONE]\n\n')
        except OSError:
            pass

    def write(self, data):
        self.wfile.write(data)
        self.wfile.flush()

    def send_json(self, data, status=200):
        encoded = json.dumps(data).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)


@pytest.fixture(scope='session')
def browser_type_launch_args(browser_type_launch_args):
    """Chromium's stand-in microphone (a tone), allowed without asking."""
    return {**browser_type_launch_args, 'args': [*browser_type_launch_args.get('args', []), '--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream']}


@pytest.fixture(scope='session')
def base_url():
    app.setup.first_start()
    with pytest.MonkeyPatch.context() as patch:
        # Note: ending the last private session restarts llama-swap by killing whatever listens on its port, which here is this test process.
        patch.setattr(app.sessions, 'start_swap', lambda: None)
        patch.setattr(app.sessions, 'stop_swap', lambda: None)
        patch.setattr(app.sessions, 'queue_load', lambda model_id: None)
        patch.setattr(app.server, 'chat_tools', lambda: {})
        patch.setattr(app.assistant_work, 'config_problem', lambda path: '')
        patch.setattr(app.models, 'config_problem', lambda path: '')
        patch.setattr(app.assistant_work, 'start_downloads', lambda: None)
        patch.setattr(app.server, 'sensors', lambda: {'gpuPower': 40, 'gpuTemp': 50, 'gpuFan': 2000, 'cpuPower': 30, 'cpuTemp': 55, 'cpuFan': 2100})
        servers = [Server(('127.0.0.1', SWAP_PORT), FakeSwap), Server(('127.0.0.1', 0), Handler)]
        for server in servers:
            threading.Thread(target=server.serve_forever, daemon=True).start()
        yield f'http://127.0.0.1:{servers[1].server_address[1]}'
        for server in servers:
            server.shutdown()
            server.server_close()


@pytest.fixture
def text_models():
    return [model for model in configured_models() if model['kind'] == 'text']


@pytest.fixture(autouse=True)
def fake_swap(base_url, text_models):
    FakeSwap.running = [text_models[0]['id']]
    FakeSwap.release.clear()
    yield FakeSwap
    FakeSwap.release.set()
    deadline = time.time() + 10
    while active_jobs and time.time() < deadline:
        time.sleep(0.05)
    private_sessions.clear()


@pytest.fixture
def open_page(new_context):
    """Opens llocal in a fresh browser context (a new device), accepts every confirm and collects console errors on page.errors."""
    def opened(**context_options):
        page = new_context(**context_options).new_page()
        page.errors = []
        page.on('console', lambda message: page.errors.append(message.text) if message.type == 'error' else None)
        page.on('pageerror', lambda error: page.errors.append(str(error)))
        page.on('dialog', lambda dialog: dialog.accept())
        page.goto('/')
        expect(page.locator('#input')).to_be_enabled()
        return page
    return opened


@pytest.fixture
def page(open_page):
    return open_page()

