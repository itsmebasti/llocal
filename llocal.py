"""llocal: start the app (no arguments) or run one of its command-line helpers: setup, updates, restore-programs, inspect, hf-search, hf-files, ollama-files, bench, setup-strengths, assistant-apply, check-committed, features."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ctypes
import datetime
import json
import os
import sys
import threading
import urllib.request
from pathlib import Path
import webview

from app.config import APP_DATA, HERE, PORT, image_model, run_hidden, tie_children_to_this_process
from app.bench import profiled_models
from app.state import active_jobs, console, terminals
from app.notify import open_link, register_link_type
from app.resume import resume_unanswered
from app.updates import available_updates, restore_programs
from app.chats import number_unnumbered_chats, migrate_pictures_into_sessions
from app.models import inspect_gguf, start_swap, stop_swap, watch_memory
from app.comfy import follow_comfy
from app.mcp import start_containers
from app.assistant_work import download_model, hf_files, hf_search, ollama_files, pending_downloads, start_downloads
from app.features import FEATURES, feature_tools
from app.terminal import watch_agents
from app.setup import first_start, install_programs, missing_programs
from app.versions import snapshot_this_start
from app.history import uncommitted_report
from app.strengths import install_strength_tools
from app.server import Handler, start_phone, stop_everything


def features():
    """llocal's features as a tool server for agents: lists them and forwards each call to the running llocal, naming the agent session that asks."""

    def send_result(message_id, result):
        print(json.dumps({'jsonrpc': '2.0', 'id': message_id, 'result': result}), flush=True)

    def send_error(message_id, message):
        print(json.dumps({'jsonrpc': '2.0', 'id': message_id, 'error': {'code': -500, 'message': message}}), flush=True)

    def call_tool(name, arguments):
        answer = post_to_llocal(f'/api/features/{name}', {'arguments': arguments, 'asker': os.environ.get('LLOCAL_SESSION')},
                                FEATURES.get(name, {}).get('seconds', 120))
        if 'error' in answer:
            raise ValueError(answer['error'])
        return answer

    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            message = json.loads(line)
        except ValueError:
            send_error(None, 'invalid JSON')
            continue
        message_id = message.get('id')
        method = message.get('method')
        if method == 'notifications/initialized':
            continue
        if method == 'initialize':
            send_result(message_id, {'protocolVersion': '2025-06-18', 'capabilities': {'tools': {}},
                                   'serverInfo': {'name': 'llocal-features', 'version': '1'}})
        elif method == 'tools/list':
            send_result(message_id, {'tools': feature_tools()})
        elif method == 'tools/call':
            params = message.get('params', {})
            try:
                payload = call_tool(params['name'], params.get('arguments', {}))
            except (KeyError, ValueError, RuntimeError) as failure:
                send_result(message_id, {'content': [{'type': 'text', 'text': json.dumps({'error': str(failure)})}], 'isError': True})
                continue
            except OSError:
                send_result(message_id, {'content': [{'type': 'text', 'text': json.dumps({'error': 'llocal is not running; start it and ask again'})}], 'isError': True})
                continue
            send_result(message_id, {'content': [{'type': 'text', 'text': json.dumps(payload)}], 'isError': False})
        elif message_id is not None:
            send_error(message_id, f'unknown method: {method}')


def apply_through_llocal():
    """The assistant's apply goes through the running llocal, which restarts the tool servers and runs the downloads."""
    return post_to_llocal('/api/assistant/apply', {}, 120)


def bench_through_llocal(model_id, strengths):
    """A bench is a queue job of the running llocal: it waits for the graphics card like any other job; with strengths it takes half an hour or more."""
    return post_to_llocal('/api/bench', {'model': model_id, 'strengths': strengths}, 4 * 3600)


def bench_all(strengths, until=None):
    """Every text and coding model in turn through the running llocal, fastest first, one line each; with strengths, a model that has its profile is
    left out, and after `until` no new model starts."""
    done = profiled_models() if strengths else set()
    models = [model for model in get_from_llocal('/api/models') if model['kind'] in ('text', 'coding') and model['id'] not in done]
    for model in sorted(models, key=lambda model: -((model['speed'] or {}).get('write') or 0)):
        if until and now() >= until:
            print(json.dumps({'model': model['id'], 'notStarted': f'past {until:%H:%M}'}), flush=True)
            continue
        row = bench_through_llocal(model['id'], strengths)
        print(json.dumps({'model': model['id'], 'verdict': row.get('verdict'), 'strengths': row.get('strengths'), 'error': row.get('error')}), flush=True)


def now():
    return datetime.datetime.now()


def next_time(clock):
    """The next moment the clock shows this time (HH:MM): today if it is still ahead, else tomorrow."""
    hour, minute = map(int, clock.split(':'))
    moment = now().replace(hour=hour, minute=minute, second=0, microsecond=0)
    return moment + datetime.timedelta(days=1) if moment <= now() else moment


def get_from_llocal(path):
    with urllib.request.urlopen(f'http://127.0.0.1:{PORT}{path}', timeout=30) as response:
        return json.load(response)


def post_to_llocal(path, body, timeout):
    request = urllib.request.Request(f'http://127.0.0.1:{PORT}{path}', json.dumps(body).encode(), {'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        return {'error': json.load(error).get('error', str(error))}


if __name__ == '__main__' and sys.argv[1:2] == ['setup']:
    first_start()
    if missing_programs():
        install_programs()
    for model_id, download in pending_downloads():
        job_id = f'setup-{model_id}'
        active_jobs[job_id] = {'jobId': job_id, 'text': download.get('file', ''), 'model': model_id, 'kind': 'download'}
        download_model(job_id, download)
    stop_swap()
    print('\n'.join(line for line in console['lines']))
elif __name__ == '__main__' and sys.argv[1:2] == ['updates']:
    print(json.dumps(available_updates(), indent=1))
elif __name__ == '__main__' and sys.argv[1:2] == ['restore-programs']:
    restore_programs()
elif __name__ == '__main__' and sys.argv[1:2] == ['open']:
    try:
        open_link(sys.argv[2])
    except OSError:
        pass
elif __name__ == '__main__' and sys.argv[1:2] == ['inspect']:
    print(json.dumps(inspect_gguf({'path': sys.argv[2]}), indent=1))
elif __name__ == '__main__' and sys.argv[1:2] == ['hf-search']:
    print(json.dumps(hf_search(' '.join(sys.argv[2:])), indent=1))
elif __name__ == '__main__' and sys.argv[1:2] == ['hf-files']:
    print(json.dumps(hf_files(sys.argv[2]), indent=1))
elif __name__ == '__main__' and sys.argv[1:2] == ['ollama-files']:
    print(json.dumps(ollama_files(sys.argv[2]), indent=1))
elif __name__ == '__main__' and sys.argv[1:3] == ['bench', 'all']:
    bench_all('--strengths' in sys.argv, next_time(sys.argv[sys.argv.index('--until') + 1]) if '--until' in sys.argv else None)
elif __name__ == '__main__' and sys.argv[1:2] == ['bench']:
    print(json.dumps(bench_through_llocal(sys.argv[2], '--strengths' in sys.argv), indent=1))
elif __name__ == '__main__' and sys.argv[1:2] == ['setup-strengths']:
    install_strength_tools()
elif __name__ == '__main__' and sys.argv[1:2] == ['assistant-apply']:
    print(json.dumps(apply_through_llocal(), indent=1))
elif __name__ == '__main__' and sys.argv[1:2] == ['check-committed']:
    report = uncommitted_report(Path(sys.argv[2]) if sys.argv[2:] else HERE)
    print(report or 'Everything is committed.')
    sys.exit(1 if report else 0)
elif __name__ == '__main__' and sys.argv[1:2] == ['features']:
    features()
elif __name__ == '__main__':
    tie_children_to_this_process()
    first_start()
    snapshot_this_start()
    migrate_pictures_into_sessions()
    number_unnumbered_chats()
    register_link_type()
    if missing_programs():
        threading.Thread(target=install_programs, daemon=True).start()
    else:
        start_swap()
    threading.Thread(target=start_containers, daemon=True).start()
    start_downloads()
    server = ThreadingHTTPServer(('127.0.0.1', PORT), Handler)
    start_phone()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    resume_unanswered()
    threading.Thread(target=watch_memory, daemon=True).start()
    threading.Thread(target=watch_agents, daemon=True).start()
    if image_model():
        threading.Thread(target=follow_comfy, daemon=True).start()
    # Note: without its own app id, Windows groups the window under Python and shows Python's taskbar icon.
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('llocal')
    webview.create_window('llocal', f'http://127.0.0.1:{PORT}', width=1400, height=900, min_size=(900, 600), text_select=True)
    webview.start(icon=str(HERE / 'icon.ico'), private_mode=False, storage_path=str(APP_DATA / 'webview'))
    stop_everything(restart_swap=False)
    (APP_DATA / 'last-exit.log').write_text('\n'.join(list(console['lines'])[-80:]), encoding='utf-8')
