from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import base64
import ctypes
import os
import http.client
import ipaddress
import json
import re
import queue as thread_queue
import secrets
import socket
import ssl
import threading
import time
import urllib.error
import urllib.request
import uuid
import webview

from .config import api_key, swap_headers, ADD_FEATURE_PROMPT, LOOK_FURTHER_REQUEST, PROMPT_BLOCK_INSTRUCTIONS, DOCUMENT_OVERVIEW_INSTRUCTIONS, DOCUMENT_WHOLE_INSTRUCTIONS, DOCUMENT_PART_INSTRUCTIONS, embedding_model, run_hidden, COMPACT_INSTRUCTIONS, HERE, MEDIA_TYPES, PHONE_PORT, PICTURES, SWAP, TOOL_INSTRUCTIONS, listed_agents, model_by_id, default_models, set_default, open_for_user
from .state import ASSISTANT_CHAT, active_jobs, current, job_previews, model_activity, phone, private_sessions, terminals, window_state
from .console import add_console_line, console_since
from .chats import chat_documents, without_round, add_to_history, change_chat, chat_summary, delete_chat, delete_picture, insert_after_prompt, list_pictures, prompt_index, read_history, session, text_model_messages, user_chats, with_system
from .queue import is_cancelled, queued_jobs, reorder_queue, run_job, stop_job
from .models import (apply_settings, write_swap_config, estimate_settings, failure_text, start_on_click, model_context, model_settings, model_statuses, record_speed, remove_model, save_settings_as_default,
                     start_swap, stop_model, stop_swap)
from .comfy import make_picture, paste_picture, run_session_job, summarize_path
from .autocomplete import continuation, follow_ups
from .voice import hear, speak, voice_status
from .describe import caption_of, describer_model
from .assistant import assistant_actions, assistant_model, assistant_system_prompt, decide_prepared_change, open_sessions
from .bench import bench_model, unsuited_reason, widest_agent_model
from .mcp import chat_tools, function_definitions, stop_containers, stop_mcp_servers
from .documents import document_tools, embed, extract_text, fits_whole, matches_turn, matching_parts, split_into_parts
from .assistant_work import apply_assistant_work, assistant_changes, load_agents, assistant_overview, remove_agent, work_folder
from .features import assistant_features, assistant_tools, run_feature, session_features
from .updates import available_updates, update_everything
from .versions import mark_working
from .history import back_up, config_versions, restore_config
from .terminal import agent_answer_ended, agent_answer_started, agent_model, interrupt_agent, repeats_itself, take_turn, close_terminal, forget_session, open_terminal, repair_session, saved_sessions, switch_model_at_next_prompt, terminal_chunks, terminal_input, terminal_list, terminal_resize
from .sensors import sensors
from .theme import set_theme, theme
from .phone import PC_ONLY, access_code, authority_certificate, new_access_code, phone_certificate, phone_status
from .sessions import set_private


def stop_everything(restart_swap=True):
    """The stop button and the end of llocal: every job, terminal, tool server and model server ends; llocal itself stays (or is closing)."""
    steps = [*(lambda job_id=job_id: stop_job(job_id) for job_id in list(active_jobs)),
             *(lambda terminal_id=terminal_id: close_terminal(terminal_id) for terminal_id in list(terminals)),
             stop_mcp_servers, stop_swap,
             *(lambda image_name=image_name: run_hidden(['taskkill', '/F', '/IM', image_name]) for image_name in ('llama-server.exe', 'ollama.exe', 'ollama app.exe')),
             *([start_swap] if restart_swap else [stop_containers])]
    for step in steps:
        try:
            step()
        except Exception as error:
            add_console_line(f'[llocal] while stopping everything: {error!r}')


def lines_until_stopped(response, job_id):
    """The stream's lines from a reader thread, so a stop is noticed every two seconds while the model is silent.

    A socket timeout would break Python's buffered reader after its first firing, and a socket closed from another thread does not
    wake a reader on Windows; so the reader blocks on its own thread, and a stop closes the connection, which makes llama-server
    end the generation at its next token."""
    lines = thread_queue.Queue()

    def pump():
        try:
            for line in response:
                lines.put(line)
            lines.put(None)
        except Exception as error:
            lines.put(error)
        finally:
            response.close()

    threading.Thread(target=pump, daemon=True).start()
    while True:
        try:
            item = lines.get(timeout=2)
        except thread_queue.Empty:
            if is_cancelled(job_id):
                try:
                    response.fp.raw._sock.shutdown(socket.SHUT_RDWR)
                except (AttributeError, OSError):
                    pass
                raise RuntimeError('stopped') from None
            continue
        if item is None:
            return
        if isinstance(item, Exception):
            raise item
        yield item


def with_roles_alternating(messages):
    """Messages of the same role in a row become one, since strict chat templates (Mistral's) refuse them; tool calls and tool results stay apart."""
    merged = []
    for message in messages:
        previous = merged[-1] if merged else None
        if (previous and previous['role'] == message['role'] and message['role'] in ('system', 'user', 'assistant')
                and not previous.get('tool_calls') and not message.get('tool_calls') and set(previous) == set(message) == {'role', 'content'}):
            merged[-1] = {'role': message['role'], 'content': joined(previous['content'], message['content'])}
        else:
            merged.append(message)
    return merged


def joined(first, second):
    if isinstance(first, str) and isinstance(second, str):
        return f'{first}\n\n{second}'
    return [*as_parts(first), *as_parts(second)]


def as_parts(content):
    return [{'type': 'text', 'text': content}] if isinstance(content, str) else content


def bring_window_to_front():
    user32 = ctypes.windll.user32
    handle = user32.FindWindowW(None, 'llocal')
    if handle:
        user32.ShowWindow(handle, 9)
        user32.SetForegroundWindow(handle)


PRIVATE_JOB_FIELDS = ('jobId', 'model', 'kind', 'started', 'progress', 'state')


def visible_jobs(jobs, device):
    """Another window's private job shows as a private block: it can be stopped and moved; of its fields only PRIVATE_JOB_FIELDS reach others."""
    return [{**{key: job[key] for key in PRIVATE_JOB_FIELDS if key in job}, 'text': 'private', 'session': None, 'stage': None, 'private': True}
            if job.get('private') and job['private'] != device else {**job, 'private': False} for job in jobs]


def someone_elses_private_job(job_id):
    owner = active_jobs.get(job_id, {}).get('private')
    return bool(owner) and owner != current.device


def page_html():
    """The page with llama-swap's address filled in and its own files stamped by their change time, so a browser fetches a changed file instead of a cached one."""
    html = (HERE / 'web' / 'index.html').read_text(encoding='utf-8')
    html = html.replace('LLAMA_SWAP_ADDRESS', f'{SWAP}/v1')
    for name in ('app.css', 'app.js'):
        html = html.replace(f'/web/{name}"', f'/web/{name}?v={(HERE / "web" / name).stat().st_mtime_ns}"')
    return html


def start_phone():
    phone['server'] = phone_server_on(('0.0.0.0', PHONE_PORT))
    threading.Thread(target=phone['server'].serve_forever, daemon=True).start()


def phone_server_on(address):
    """The phone's server speaks https only: browsers allow the microphone on a secure address alone."""
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(*phone_certificate())
    server = ThreadingHTTPServer(address, PhoneHandler)
    server.daemon_threads = True
    # Note: the handshake runs in each request's own thread, so one slow phone does not hold up the others.
    server.socket = context.wrap_socket(server.socket, server_side=True, do_handshake_on_connect=False)
    return server


TOOL_STAGES = {'this_pc': 'looking up this PC', 'llocal_help': "reading llocal's help", 'searxng_web_search': 'searching the web', 'web_url_read': 'reading a page', 'searxng_search_suggestions': 'asking for search suggestions',
               'read_document_part': 'reading a part of the document', 'search_models': 'searching Hugging Face',
               'model_files': 'listing the files of a model', 'fit': 'checking whether it fits the graphics card', 'add_model': 'preparing the new model',
               'remove_model': 'preparing the removal', 'set_theme': 'changing the colors'}
TOOL_BUDGETS = {'searxng_web_search': (6, 'searches'), 'web_url_read': (8, 'page reads')}
SEARCH_GAP_SECONDS = 2.0
ASSISTANT_ROUNDS = 6
CONSOLE_HIDDEN = 'The console is hidden while a private session runs in another window; it shows again when that session ends.'
LAST_LOOKUP = '(That was the last lookup you can use for this answer. Answer now with what you found.)'
TOOL_FINISH = re.compile(rb'"(?:finish|stop)_reason"\s*:\s*"tool_(?:calls|use)"')
last_search = {'at': 0.0}


def refusal_words(body):
    """What the model server said when it refused a request: the message of its JSON error, or its first words."""
    text = body.decode('utf-8', 'replace').strip()
    try:
        error = json.loads(text)
    except ValueError:
        error = text
    while isinstance(error, dict):
        error = error.get('error') or error.get('message')
    return str(error or text)[:300]


def active_jobs_id_of(reply):
    return reply.get('jobId')


class ConnectionDropped(Exception):
    pass


class ContextOverflow(Exception):
    pass


class Handler(BaseHTTPRequestHandler):
    remote = False

    def log_message(self, format, *args):
        pass

    def parse_request(self):
        if not super().parse_request():
            return False
        if from_another_site(self.headers, self.command):
            self.send_error(403, 'llocal answers only its own pages')
            return False
        return True

    def send_json(self, data, status=200):
        self.send_bytes(json.dumps(data).encode(), 'application/json', status)

    def send_bytes(self, body, content_type, status=200, cache=False):
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'max-age=31536000, immutable' if cache else 'no-store')
        self.end_headers()
        self.wfile.write(body)

    def read_json(self):
        length = int(self.headers.get('Content-Length', 0))
        return json.loads(self.rfile.read(length) or b'{}')

    def window_id(self):
        """Who is asking: the page's window (a header, or ?w= on picture links), else the device cookie, else the address."""
        query = urllib.parse.parse_qs(self.path.partition('?')[2])
        return self.headers.get('X-Llocal-Window') or query.get('w', [None])[0] or self.cookies().get('llocal_device', self.client_address[0])

    def cookies(self):
        return dict(part.strip().split('=', 1) for part in self.headers.get('Cookie', '').split(';') if '=' in part)

    def do_GET(self):
        if self.path.startswith('/agent/'):
            self.relay_agent()
            return
        current.device = self.window_id()
        current.remote = self.remote
        path, _, query = self.path.partition('?')
        if path == '/api/client':
            self.send_json({'remote': self.remote})
        elif path == '/api/config-history':
            self.send_json(config_versions())
        elif path == '/api/phone':
            self.send_json(phone_status())
        elif path == '/':
            self.send_bytes(page_html().encode('utf-8'), 'text/html; charset=utf-8')
        elif path == '/icon.png':
            self.send_bytes((HERE / 'icon.png').read_bytes(), 'image/png')
        elif path.startswith(('/vendor/', '/web/')) and (HERE / path.split('/')[1] / Path(path).name).is_file():
            file = HERE / path.split('/')[1] / Path(path).name
            self.send_bytes(file.read_bytes(), 'text/css' if file.suffix == '.css' else 'application/javascript', cache=path.startswith('/vendor/'))
        elif path == '/api/terminals':
            self.send_json(terminal_list())
        elif path == '/api/agent-sessions':
            self.send_json(saved_sessions())
        elif path == '/api/focus':
            self.send_json(window_state.pop('focus', None) or {})
        elif path == '/api/updates':
            self.send_json(available_updates())
        elif stream := re.fullmatch(r'/api/terminals/([0-9a-f-]{36})/stream', path):
            self.stream_terminal(terminals[stream[1]], int(urllib.parse.parse_qs(query).get('since', ['0'])[0]))
        elif path == '/api/models':
            self.send_json(model_statuses())
        elif path == '/api/defaults':
            self.send_json(default_models())
        elif path == '/api/voice':
            self.send_json(voice_status())
        elif path == '/api/console':
            wanted = urllib.parse.parse_qs(query)
            hidden = private_sessions and current.device not in private_sessions
            # Note: version -1 and total 0 make the page ask for the whole console again once the private session has ended.
            self.send_json({'version': -1, 'start': 0, 'total': 0, 'lines': [CONSOLE_HIDDEN]} if hidden
                           else console_since(int(wanted['version'][0]), int(wanted.get('known', ['0'])[0])))
        elif path == '/api/history':
            self.send_json({'chat': [], 'picture': []} if session['private'] else read_history())
        elif path == '/api/session':
            self.send_json({'private': session['private']})
        elif path == '/api/status':
            self.send_json({'private': bool(private_sessions), 'jobs': len(active_jobs), 'agentSessions': sum(1 for terminal in terminals.values() if terminal.get('session'))})
        elif path == '/api/pictures':
            self.send_json(list_pictures())
        elif path == '/api/jobs':
            self.send_json(visible_jobs(queued_jobs(), current.device))
        elif preview := re.fullmatch(r'/api/jobs/([0-9a-f-]{36})/preview/(\d+)', path):
            if someone_elses_private_job(preview[1]):
                self.send_json({'error': 'not found'}, 404)
            else:
                self.send_bytes(job_previews[preview[1]][int(preview[2])], 'image/png')
        elif path == '/api/sensors':
            self.send_json(sensors())
        elif path == '/api/assistant':
            self.send_json(assistant_overview())
        elif path == '/api/theme':
            self.send_json(theme())
        elif path == '/api/chats':
            self.send_json([chat_summary(chat) for chat in user_chats()])
        elif path == f'/api/chats/{ASSISTANT_CHAT}':
            self.send_json(session['chats'].get(ASSISTANT_CHAT) if session['chats'].exists(ASSISTANT_CHAT)
                           else {'id': ASSISTANT_CHAT, 'title': 'llocal assistant', 'messages': []})
        elif path.startswith('/api/chats/') and re.fullmatch(r'[0-9a-f-]{36}', path.rsplit('/', 1)[1]) and session['chats'].exists(path.rsplit('/', 1)[1]):
            self.send_json(session['chats'].get(path.rsplit('/', 1)[1]))
        elif path == '/api/agents':
            self.send_json([{'id': agent_id, **agent} for agent_id, agent in load_agents().items()])
        elif path == '/api/settings':
            self.send_json(model_settings(urllib.parse.parse_qs(query)['id'][0]))
        elif path.startswith('/pictures/') and session['pictures'].exists(Path(urllib.parse.unquote(path)).stem):
            name = Path(urllib.parse.unquote(path)).stem
            self.send_bytes(session['pictures'].media(name), MEDIA_TYPES[session['pictures'].info(name)['format']], cache=not session['private'])
        else:
            self.send_json({'error': 'not found'}, 404)

    def do_POST(self):
        if self.path.startswith('/agent/'):
            self.relay_agent()
            return
        current.device = self.window_id()
        current.remote = self.remote
        try:
            body = self.read_json()
            if self.path == '/api/start':
                start_on_click(body['id'])
                self.send_json({'ok': True})
            elif self.path == '/api/stop':
                stop_model(body['id'])
                self.send_json({'ok': True})
            elif self.path == '/api/chat':
                self.stream_chat(body)
            elif self.path == '/api/history':
                add_to_history(body['mode'], body['text'])
                self.send_json({'ok': True})
            elif self.path == '/api/session':
                set_private(body['private'])
                self.send_json({'private': session['private']})
            elif self.path == '/api/picture':
                self.send_json(run_session_job({**body, 'edit': body.get('edit') and Path(body['edit']).name}, make_picture))
            elif self.path == '/api/chats/compact':
                model = model_by_id(assistant_model() if body['session'] == ASSISTANT_CHAT else body['id'])
                job = {'jobId': str(uuid.uuid4()), 'session': body['session'], 'text': 'compact the session', 'model': model['id'], 'kind': 'compact'}
                run_job(job, lambda: self.compact(body['session'], model['id'], job['jobId']))
                self.send_json({'ok': True})
            elif self.path == '/api/pictures/summary':
                self.send_json(summarize_path(body))
            elif self.path == '/api/open-swap-page':
                open_for_user(['explorer', SWAP + '/ui'])
                self.send_json({'ok': True})
            elif self.path == '/api/settings/estimate':
                self.send_json(estimate_settings(body['id'], body['values']))
            elif self.path == '/api/settings/apply':
                apply_settings(body['id'], body['values'])
                self.send_json({'ok': True})
            elif self.path == '/api/settings/save':
                save_settings_as_default(body['id'])
                self.send_json({'ok': True})
            elif self.path == '/api/chats/delete':
                delete_chat(Path(body['id']).name)
                self.send_json({'ok': True})
            elif self.path == '/api/terminals':
                self.send_json(open_terminal(body))
            elif self.path.startswith('/api/terminals/'):
                terminal_id, action = self.path.split('/')[3:5]
                if action == 'input':
                    terminal_input(terminal_id, body['text'])
                elif action == 'resize':
                    terminal_resize(terminal_id, int(body['rows']), int(body['cols']))
                elif action == 'close':
                    close_terminal(terminal_id)
                elif action == 'interrupt':
                    interrupt_agent(terminal_id)
                elif action == 'model':
                    self.send_json(switch_model_at_next_prompt(terminal_id, body['model']))
                    return
                self.send_json({'ok': True})
            elif self.path == '/api/agent-sessions/forget':
                forget_session(body['id'])
                self.send_json({'ok': True})
            elif self.path == '/api/agents/remove':
                remove_agent(body)
                self.send_json({'ok': True})
            elif self.path == '/api/defaults':
                refused = unsuited_reason(body['model'], 'assistant') if body['role'] == 'assistant' else ''
                if refused:
                    self.send_json({'error': refused}, 400)
                else:
                    set_default(body['role'], body['model'], body.get('agent'))
                    self.send_json(default_models())
            elif self.path == '/api/voice/hear':
                self.send_json({'text': hear(base64.b64decode(body['audio']))})
            elif self.path == '/api/voice/speak':
                self.send_bytes(speak(body['text']), 'audio/wav')
            elif self.path == '/api/autocomplete/follow-ups':
                self.send_json({'suggestions': follow_ups(body['prompt'], body['answer'])})
            elif self.path == '/api/autocomplete/continue':
                self.send_json({'continuation': continuation(body['text'])})
            elif self.path == '/api/assistant/session':
                self.send_json(open_terminal({'assistant': body['request'], 'model': assistant_model()}))
            elif self.path.startswith('/api/features/'):
                asking = terminals.get(body.get('asker')) or {}
                asking['feature'] = self.path.split('/')[3]
                try:
                    self.send_json(run_feature(self.path.split('/')[3], body.get('arguments', {}), body.get('asker')))
                except ValueError as refused:
                    self.send_json({'error': str(refused)}, 400)
                finally:
                    asking.pop('feature', None)
            elif self.path == '/api/bench':
                job = {'jobId': str(uuid.uuid4()), 'text': f"benchmark {model_by_id(body['model'])['name']}", 'model': body['model'], 'kind': 'bench'}
                self.send_json(run_job(job, lambda: bench_model(job, strengths=bool(body.get('strengths')))))
            elif self.path == '/api/theme':
                try:
                    self.send_json(set_theme(body.get('mode'), body.get('accent')))
                except ValueError as refused:
                    self.send_json({'error': str(refused)}, 400)
            elif self.path == '/api/assistant/add-feature':
                model_id = widest_agent_model()
                if model_id:
                    self.send_json(open_terminal({'agent': next(iter(listed_agents())), 'model': model_id, 'folder': str(HERE),
                                                  'prompt': ADD_FEATURE_PROMPT.format(feature=body['feature'].replace('"', "'"))}))
                else:
                    self.send_json({'error': 'There is no text or coding model to build it with; add one first.'}, 400)
            elif self.path == '/api/assistant/prepared':
                try:
                    self.send_json(decide_prepared_change(body['jobId'], body['apply']))
                except ValueError as failed:
                    self.send_json({'error': str(failed)}, 400)
            elif self.path == '/api/assistant/apply':
                self.send_json(apply_assistant_work())
            elif self.path == '/api/phone/new-code':
                new_access_code()
                self.send_json(phone_status())
            elif self.path == '/api/assistant/remove':
                remove_model(body)
                self.send_json({'ok': True})
            elif self.path == '/api/queue':
                reorder_queue(body['order'])
                self.send_json(visible_jobs(queued_jobs(), current.device))
            elif self.path == '/api/updates/everything':
                self.send_json(update_everything())
            elif self.path == '/api/updates/look-further':
                self.send_json(open_terminal({'assistant': LOOK_FURTHER_REQUEST, 'model': widest_agent_model() or assistant_model()}))
            elif self.path == '/api/config-history/restore':
                version = restore_config(body['commit'])
                write_swap_config()
                stop_mcp_servers()
                self.send_json(version)
            elif self.path == '/api/backup':
                job = {'jobId': str(uuid.uuid4()), 'text': 'back up the project', 'model': assistant_model(), 'kind': 'backup'}
                try:
                    self.send_json(run_job(job, lambda: back_up(job['model'])))
                except ValueError as failed:
                    self.send_json({'error': str(failed)}, 400)
            elif self.path == '/api/booted':
                if mark_working() and os.environ.get('LLOCAL_REPAIR'):
                    repair_session(os.environ['LLOCAL_REPAIR'])
                self.send_json({'ok': True})
            elif self.path == '/api/focus':
                window_state['focus'] = {'session': body.get('session'), 'job': body.get('job')}
                bring_window_to_front()
                self.send_json({'ok': True})
            elif self.path == '/api/open-url':
                if not body['url'].startswith(('http://', 'https://')):
                    self.send_json({'error': 'only http and https links are opened'}, 400)
                else:
                    open_for_user(['explorer', body['url']])
                    self.send_json({'ok': True})
            elif self.path == '/api/jobs/stop':
                stop_job(body['jobId'])
                self.send_json({'ok': True})
            elif self.path == '/api/documents/add':
                self.send_json(self.add_document(body))
            elif self.path == '/api/pictures/paste':
                self.send_json(run_session_job(body, paste_picture, pasted=True))
            elif self.path == '/api/pictures/delete':
                for name in body['names']:
                    delete_picture(Path(name).name)
                self.send_json({'ok': True})
            elif self.path == '/api/pictures/open-folder':
                PICTURES.mkdir(parents=True, exist_ok=True)
                open_for_user(['explorer', str(PICTURES)])
                self.send_json({'ok': True})
            elif self.path == '/api/fullscreen':
                if body['on'] != window_state['fullscreen']:
                    webview.windows[0].toggle_fullscreen()
                    window_state['fullscreen'] = body['on']
                self.send_json({'ok': True})
            elif self.path == '/api/shutdown':
                stop_everything()
                self.send_json({'ok': True})
            else:
                self.send_json({'error': 'not found'}, 404)
        except Exception as error:
            self.send_json({'error': str(error)}, 500)


    def stream_terminal(self, terminal, since):
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream')
        self.streaming = True
        self.send_header('Cache-Control', 'no-cache')
        self.end_headers()
        while not self.page_gone:
            chunks, ended = terminal_chunks(terminal, since)
            for seq, text in chunks:
                self.event({'seq': seq, 'text': text})
                since = seq
            if ended:
                self.event({'ended': True})
                return
            if not chunks:
                self.event({'ping': True})

    def stream_chat(self, body):
        assisting = body['session'] == ASSISTANT_CHAT
        model = model_by_id(assistant_model() if assisting else body['id'])
        job_id = body['jobId']
        user_message = {'role': 'user', 'content': body['text'], 'model': ASSISTANT_CHAT if assisting else model['id'], 'jobId': job_id,
                        **({'selection': body['selection']} if body.get('selection') else {})}
        if not body.get('resume'):
            change_chat(body['session'], lambda messages: messages.append(user_message), 'llocal assistant' if assisting else body['text'])
        job = {'jobId': job_id, 'session': body['session'], 'text': body['text'], 'model': model['id'], 'kind': 'assistant' if assisting else 'chat'}
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream')
        self.streaming = True
        self.send_header('Cache-Control', 'no-cache')
        self.end_headers()
        started = []

        partial = {'role': 'assistant', 'content': '', 'model': model['id'], 'jobId': job_id, 'thoughts': '', 'tools': []}

        def answer():
            started.append(True)
            self.event({'started': True})
            reply = self.answer(model['id'], body, job_id, partial)
            change_chat(body['session'], lambda messages: insert_after_prompt(messages, job_id, without_round(reply)))

        try:
            run_job(job, answer)
        except Exception as error:
            if is_cancelled(job_id):
                if partial['content']:
                    partial['content'] += '\n\n(stopped here)'
                    change_chat(body['session'], lambda messages: insert_after_prompt(messages, job_id, without_round(partial)))
                else:
                    change_chat(body['session'], lambda messages: messages.remove(user_message))
                self.event({'stopped': True})
            elif started:
                failed = {'role': 'assistant', 'model': model['id'], 'jobId': job_id, 'error': failure_text(error)}
                change_chat(body['session'], lambda messages: insert_after_prompt(messages, job_id, failed))
                add_console_line(f"[llocal] {model['name']} could not answer: {error}")
                self.event({'error': failed['error']})
            else:
                change_chat(body['session'], lambda messages: messages.remove(user_message))
                self.event({'stopped': True})
        self.event({'done': True})

    def answer(self, model_id, body, job_id, reply=None):
        reply = reply if reply is not None else {'role': 'assistant', 'content': '', 'model': model_id, 'jobId': job_id, 'thoughts': '', 'tools': []}
        try:
            return self.converse(model_id, body, job_id, reply)
        except (ContextOverflow, ConnectionDropped):
            self.event({'compacting': True})
            self.compact(body['session'], model_id, job_id, before=job_id)
            self.event({'compacted': True})
            reply.update(content='', thoughts='', tools=[])
            return self.converse(model_id, body, job_id, reply)

    def compact(self, session_id, model_id, job_id, before=None):
        self.stage(job_id, 'writing notes on the session so far')
        chat = session['chats'].get(session_id)['messages']
        turns = text_model_messages(chat[:prompt_index(chat, before) if before else len(chat)])
        messages = with_system([*turns, {'role': 'user', 'content': 'Write the notes now.'}], COMPACT_INSTRUCTIONS)
        _, notes = self.stream_round(model_id, messages, [], job_id, {'content': '', 'thoughts': ''}, {'chat_template_kwargs': {'enable_thinking': False}}, quiet=True)
        summary = {'role': 'summary', 'content': notes.strip(), 'model': model_id, 'jobId': job_id}
        change_chat(session_id, lambda messages: messages.insert(prompt_index(messages, before) if before else len(messages), summary))

    def converse(self, model_id, body, job_id, reply):
        chat = session['chats'].get(body['session'])['messages']
        messages = text_model_messages(chat[:prompt_index(chat, job_id) + 1])
        if body['session'] == ASSISTANT_CHAT:
            return self.assist(model_id, messages, job_id, reply)
        documents = chat_documents(chat)
        tools = {**(chat_tools() if body.get('tools') else {}), **document_tools(documents), **session_features()}
        if any(part.get('vector') for document in documents for part in document['parts']):
            self.stage(job_id, 'finding the matching parts of the document')
            try:
                question = embed([body['text']])
                matches = matching_parts(documents, question[0]) if question else []
            except Exception as error:
                add_console_line(f'[llocal] could not embed the question: {error}')
                matches = []
            if matches:
                messages[-1] = {**messages[-1], 'content': f"{messages[-1]['content']}\n\n{matches_turn(matches)}"}
        definitions = function_definitions(tools)
        messages = with_system(messages, PROMPT_BLOCK_INSTRUCTIONS)
        if tools:
            messages = with_system(messages, TOOL_INSTRUCTIONS.format(today=datetime.now().strftime('%A, %d %B %Y')))
        for round_number in range(10):
            self.stage(job_id, 'reading the session' if round_number == 0 else 'reading the session again, with what the tools found')
            calls, text = self.stream_round(model_id, messages, definitions, job_id, reply)
            if not calls or is_cancelled(job_id):
                return reply
            messages.append({'role': 'assistant', 'content': text, 'tool_calls': calls})
            for call in calls:
                messages.append({'role': 'tool', 'tool_call_id': call['id'], 'content': self.run_tool(tools, call, reply)})
        messages.append({'role': 'user', 'content': '(That was the last search or page you can use for this answer. Answer now with what you found.)'})
        self.stage(job_id, 'answering with what it found')
        self.stream_round(model_id, messages, [], job_id, reply)
        return reply

    def assist(self, model_id, messages, job_id, reply):
        messages = with_system(messages, assistant_system_prompt())
        features = assistant_features()
        definitions = assistant_tools()
        reply['actions'] = []
        for _ in range(ASSISTANT_ROUNDS):
            calls, text = self.stream_round(model_id, messages, definitions, job_id, reply, {'chat_template_kwargs': {'enable_thinking': False}})
            lookups = [call for call in calls if call['function']['name'] in features]
            reply['actions'] += open_sessions(assistant_actions([call for call in calls if call not in lookups]))
            if not lookups or is_cancelled(job_id):
                break
            messages.append({'role': 'assistant', 'content': text, 'tool_calls': lookups})
            for call in lookups:
                messages.append({'role': 'tool', 'tool_call_id': call['id'], 'content': self.run_tool(features, call, reply)})
        else:
            messages.append({'role': 'user', 'content': LAST_LOOKUP})
            self.stage(job_id, 'answering with what it found')
            self.stream_round(model_id, messages, [], job_id, reply, {'chat_template_kwargs': {'enable_thinking': False}})
        prepared = assistant_changes(work_folder()) if any(step['name'] in ('add_model', 'remove_model') for step in reply['tools']) and work_folder().exists() else {}
        if prepared.get('changes'):
            reply['actions'].append({'name': 'prepared_change', 'arguments': {'changes': prepared['changes']}})
        if reply['actions']:
            self.event({'actions': reply['actions']})
        return reply

    def stream_round(self, model_id, messages, tool_definitions, job_id, reply, extra=None, quiet=False):
        request = {'model': model_id, 'messages': messages, 'stream': True, 'stream_options': {'include_usage': True}, **(extra or {})}
        if tool_definitions:
            request['tools'] = tool_definitions
        upstream = urllib.request.Request(SWAP + '/v1/chat/completions', json.dumps(request).encode(), swap_headers())
        calls = {}
        reply['round'] = ''
        try:
            response = urllib.request.urlopen(upstream, timeout=600)
        except urllib.error.HTTPError as error:
            problem = json.loads(error.read() or b'{}').get('error') or {}
            problem = problem if isinstance(problem, dict) else {'message': problem}
            if problem.get('type') == 'exceed_context_size_error':
                raise ContextOverflow(problem['message']) from None
            raise RuntimeError(f"{error} ({problem['message']})" if problem.get('message') else str(error)) from None
        except (urllib.error.URLError, ConnectionResetError, http.client.RemoteDisconnected):
            if is_cancelled(job_id):
                raise RuntimeError('stopped') from None
            raise ConnectionDropped(f'{model_id} closed the connection before answering') from None
        try:
            self.read_stream(response, model_id, job_id, reply, calls, quiet)
        except (ConnectionResetError, http.client.IncompleteRead, urllib.error.URLError, ValueError):
            if is_cancelled(job_id):
                raise RuntimeError('stopped') from None
            if reply['content'] or calls:
                raise RuntimeError(f'{model_id} closed the connection in the middle of the answer') from None
            raise ConnectionDropped(f'{model_id} closed the connection before answering') from None
        return [{**call, 'id': call['id'] or f'call_{index}'} for index, call in sorted(calls.items())], reply['round']

    def read_stream(self, response, model_id, job_id, reply, calls, quiet):
        text = ''
        paused = False
        for line in lines_until_stopped(response, job_id):
            if is_cancelled(job_id):
                break
            if not line.startswith(b'data: {'):
                continue
            chunk = json.loads(line[6:])
            if chunk.get('timings'):
                record_speed(model_id, chunk['timings'])
            if chunk.get('usage'):
                reply['tokens'] = chunk['usage']['total_tokens']
            delta = (chunk.get('choices') or [{}])[0].get('delta', {})
            for part in delta.get('tool_calls', []):
                call = calls.setdefault(part.get('index', 0), {'id': '', 'type': 'function', 'function': {'name': '', 'arguments': ''}})
                call['id'] = part.get('id') or call['id']
                call['function']['name'] += part.get('function', {}).get('name') or ''
                call['function']['arguments'] += part.get('function', {}).get('arguments') or ''
            piece, thought = delta.get('content') or '', delta.get('reasoning_content') or ''
            if thought and not reply['round'] and not quiet and (active_jobs.get(job_id) or {}).get('stage') != 'thinking':
                self.stage(job_id, 'thinking')
            if piece and not quiet and (active_jobs.get(job_id) or {}).get('stage') != 'answering':
                self.stage(job_id, 'answering')
            if thought and reply['content']:
                paused = True
            if piece and paused:
                piece = piece if reply['content'].endswith('\n') else '\n\n' + piece
                paused = False
            text += piece
            reply['content'] += piece
            reply['thoughts'] += thought
            if (piece or thought) and not quiet:
                self.event({'content': piece, 'reasoning': thought})
        reply['round'] = text

    def relay_agent(self):
        """An agent's request to the models, passed on to llama-swap with the session's current model put in, the answer streamed back as it comes."""
        terminal_id, _, rest = self.path[len('/agent/'):].partition('/')
        body = self.rfile.read(int(self.headers.get('Content-Length') or 0))
        model_id, looping = None, False
        if body:
            request = json.loads(body)
            looping = repeats_itself(request.get('messages') or [])
            if 'model' in request:
                take_turn(terminal_id)
                model_id = request['model'] = agent_model(terminal_id, request['model'])
            if 'messages' in request:
                request['messages'] = with_roles_alternating(request['messages'])
            body = json.dumps(request).encode()
        upstream = urllib.request.Request(f'{SWAP}/{rest}', body or None, relayed_headers(self.headers), method=self.command)
        if model_id:
            agent_answer_started(terminal_id, looping)
        used_tool, tail, refused = False, b'', b''
        try:
            try:
                response = urllib.request.urlopen(upstream, timeout=3600)
            except urllib.error.HTTPError as error:
                response = error
            with response:
                self.send_response(response.status)
                for name, value in relayed_headers(response.headers).items():
                    self.send_header(name, value)
                self.send_header('Connection', 'close')
                self.end_headers()
                while chunk := response.read1(65536):
                    self.wfile.write(chunk)
                    self.wfile.flush()
                    used_tool = used_tool or bool(TOOL_FINISH.search(tail + chunk))
                    tail = chunk[-40:]
                    refused += chunk if response.status >= 400 else b''
                    if model_id:
                        model_activity[model_id] = time.time()
        finally:
            if model_id:
                agent_answer_ended(terminal_id, used_tool, refusal_words(refused) if refused else '')
        self.close_connection = True

    def add_document(self, body):
        """A document is read in parts by the picked text model: a summary per part is its index, an overview the answer in the chat."""
        model = model_by_id(body['model'])
        job_id = body['jobId']
        user_message = {'role': 'user', 'content': body['name'], 'model': model['id'], 'jobId': job_id, 'document': None}
        change_chat(body['session'], lambda messages: messages.append(user_message), body['name'])
        job = {'jobId': job_id, 'session': body['session'], 'text': f"reading {body['name']}", 'model': model['id'], 'kind': 'document'}

        def describe_picture(png):
            job['stage'] = 'describing a picture of the document'
            return caption_of(png)

        def read():
            text = extract_text(body['name'], base64.b64decode(body['data']), describe_picture if describer_model() else None)
            parts = split_into_parts(text)
            if not parts:
                raise ValueError('no text was found in the file')
            if fits_whole(text, model_context(model['id'])):
                job['stage'] = 'reading the whole document'
                overview = self.quiet_round(model['id'], text, DOCUMENT_WHOLE_INSTRUCTIONS, job_id)
                document = {'id': str(uuid.uuid4()), 'name': body['name'], 'created': datetime.now().isoformat(timespec='seconds'), 'overview': overview,
                            'embedded': False, 'whole': True, 'parts': [{'summary': '', 'text': part} for part in parts]}
                session['documents'].save(document)
                attach_answer(document, f'{overview}\n\nRead whole: the full text goes with every question you ask about it.')
                return
            summaries = []
            for index, part in enumerate(parts, 1):
                job['stage'] = f'reading part {index} of {len(parts)}'
                summaries.append(self.quiet_round(model['id'], part, DOCUMENT_PART_INSTRUCTIONS, job_id))
            job['stage'] = 'writing the overview'
            overview = self.quiet_round(model['id'], '\n\n'.join(f'Part {index}: {summary}' for index, summary in enumerate(summaries, 1)), DOCUMENT_OVERVIEW_INSTRUCTIONS, job_id)
            vectors = None
            if embedding_model():
                job['stage'] = 'embedding the parts'
                vectors = embed(parts)
            document = {'id': str(uuid.uuid4()), 'name': body['name'], 'created': datetime.now().isoformat(timespec='seconds'), 'overview': overview, 'embedded': bool(vectors),
                        'parts': [{'summary': summary, 'text': part, **({'vector': vector} if vector else {})}
                                  for summary, part, vector in zip(summaries, parts, vectors or [None] * len(parts))]}
            session['documents'].save(document)
            hint = ('Ask about the document; the parts that match a question are read in full.' if vectors
                    else 'Ask about the document; I read a part in full when its summary is not enough. For sharper lookups, ask the llocal assistant to add an embedding model.')
            attach_answer(document, f"{overview}\n\n{len(parts)} part{'s' if len(parts) != 1 else ''} indexed. {hint}")

        def attach_answer(document, content):
            answer = {'role': 'assistant', 'model': model['id'], 'jobId': job_id, 'document': document['id'], 'content': content}

            def attach(messages):
                for message in messages:
                    if message.get('jobId') == job_id and message['role'] == 'user':
                        message['document'] = document['id']
                insert_after_prompt(messages, job_id, answer)

            change_chat(body['session'], attach)

        try:
            run_job(job, read)
        except Exception as error:
            if is_cancelled(job_id):
                change_chat(body['session'], lambda messages: messages.remove(user_message))
                return {'stopped': True}
            failed = {'role': 'assistant', 'model': model['id'], 'jobId': job_id, 'error': f'could not read the document: {error}'}
            change_chat(body['session'], lambda messages: insert_after_prompt(messages, job_id, failed))
            return {'error': str(error)}
        return {'ok': True}

    def quiet_round(self, model_id, content, instructions, job_id):
        _, text = self.stream_round(model_id, with_system([{'role': 'user', 'content': content}], instructions), [], job_id, {'content': '', 'thoughts': ''},
                                    {'chat_template_kwargs': {'enable_thinking': False}}, quiet=True)
        return text.strip()

    def stage(self, job_id, text):
        """What the model is doing right now, for the queue row and the answer bubble; a request that streams nothing looks idle otherwise."""
        job = active_jobs.get(job_id)
        if job is not None:
            job['stage'] = text
        if getattr(self, 'streaming', False):
            self.event({'stage': text})

    def run_tool(self, tools, call, reply):
        name = call['function']['name']
        arguments = json.loads(call['function']['arguments'] or '{}')
        self.stage(active_jobs_id_of(reply), TOOL_STAGES.get(name, f'using {name}'))
        self.event({'tool': {'name': name, 'arguments': arguments}})
        budget, label = TOOL_BUDGETS.get(name, (None, ''))
        used = sum(1 for step in reply['tools'] if step['name'] == name)
        if name not in tools:
            result = f'There is no tool named {name}.'
        elif budget and used >= budget:
            result = f'No more {label} in this answer: {budget} were already used, and search engines block rapid repeated requests. Answer with what you found.'
        else:
            if name == 'searxng_web_search':
                wait = SEARCH_GAP_SECONDS - (time.time() - last_search['at'])
                if wait > 0:
                    time.sleep(wait)
                last_search['at'] = time.time()
            try:
                result = tools[name][0].call(name, arguments)
            except Exception as error:
                result = f'The tool failed: {error}'
        self.event({'toolResult': {'name': name, 'result': result[:2000]}})
        reply['tools'].append({'name': name, 'arguments': arguments, 'result': result[:2000]})
        return result[:12000]

    def event(self, data):
        if self.page_gone:
            return
        try:
            self.wfile.write(b'data: ' + json.dumps(data).encode() + b'\n\n')
            self.wfile.flush()
        except OSError:
            # Note: a reloaded or closed page must not end its queued answers; the server saves them into the chat anyway.
            self.page_gone = True


Handler.page_gone = False


def relayed_headers(headers):
    """The agent's headers llama-swap needs, with llocal's key in place of whatever key the agent sends."""
    return {**{name: value for name, value in headers.items() if name.lower() in ('content-type', 'accept', 'anthropic-version', 'anthropic-beta')},
            'Authorization': f'Bearer {api_key()}'}


def from_another_site(headers, method):
    """A request a web site made: addressed to a name that is not localhost or an IP (a site's name pointed at this PC), or, for anything but
    GET, sent from a page of another origin (browsers send such a POST without asking first)."""
    host = headers.get('Host', '')
    named = (urllib.parse.urlsplit(f'//{host}').hostname or '') != 'localhost' and not is_address(urllib.parse.urlsplit(f'//{host}').hostname or '')
    origin = headers.get('Origin')
    foreign_page = method != 'GET' and ((origin is not None and origin.partition('://')[2] != host) or headers.get('Sec-Fetch-Site') == 'cross-site')
    return named or foreign_page


def is_address(host):
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return False
    return True


class PhoneHandler(Handler):
    remote = True

    def do_GET(self):
        path, _, query = self.path.partition('?')
        key = urllib.parse.parse_qs(query).get('key', [None])[0]
        if path == '/llocal-ca.crt':
            self.send_bytes(authority_certificate(), 'application/x-x509-ca-cert')
        elif path == '/' and key == access_code():
            self.send_response(303)
            self.send_header('Location', '/')
            self.send_header('Set-Cookie', f'llocal_key={key}; Max-Age=31536000; HttpOnly; Secure; SameSite=Lax; Path=/')
            self.send_header('Content-Length', '0')
            self.end_headers()
        elif self.allowed():
            super().do_GET()

    def do_POST(self):
        if self.allowed():
            super().do_POST()

    def allowed(self):
        if not secrets.compare_digest(self.cookies().get('llocal_key', ''), access_code()):
            self.send_bytes(('This device has no access to llocal yet. Open the whole phone link once: on the PC, Settings, Phone link; it ends with ?key=. '
                             'A phone link stops working when the PC gets a new address in the network or a new code.').encode(), 'text/plain; charset=utf-8', 401)
            return False
        if self.path.startswith(PC_ONLY):
            self.send_json({'error': 'Only available on the PC.'}, 403)
            return False
        return True
