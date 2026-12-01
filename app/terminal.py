from collections import deque
from pathlib import Path
from winpty import PtyProcess
import json
import os
import re
import sqlite3
import threading
import time
import uuid
import webview

from .config import ANSI_ESCAPES, APP_DATA, AGENT_SESSIONS, default_models, kill_tree, model_by_id, read_json, run_hidden, write_json
from .chats import next_session_number
from .console import add_console_line
from .state import active_jobs, model_activity, private_sessions, terminals
from .notify import llocal_in_front, show_toast
from .queue import run_job, stop_job
from .assistant_work import agent_command, closing_words, load_agents, opencode_program, assistant_session_command, switchable_models, work_folder
from .models import model_context
from .versions import REPAIR_PROMPT, START_LOG
from .history import uncommitted

RESUME_FLAGS = {'opencode': '--session', 'claude': '--resume'}
PROMPT_FLAGS = {'opencode': ' --prompt "{prompt}"', 'claude': ' "{prompt}"'}
SUBTASK_PROMPT = 'Do the task in the attached file. End with a short answer: what you found or changed.'
remember_lock = threading.Lock()
sessions_file_lock = threading.Lock()
YOUR_TURN_AFTER_SECONDS = 60
TOOL_NOTICE_SECONDS = 180
LOOP_STEPS = 3
INTERRUPT_KEYS = {'opencode': ['\x1b', '\x1b'], 'claude': ['\x1b']}
INTERRUPT_PAUSE = 0.3
AGENT_STAGES = {'refused': 'the model refused', 'tool': 'running a tool', 'your turn': 'your turn'}
turn_lock = threading.Lock()
agent_lock = threading.Lock()


def open_terminal(request):
    saved = saved_session(request['session']) if request.get('session') else None
    if saved and saved['id'] in terminals:
        return {'opened': True, 'id': saved['id'], 'name': terminals[saved['id']]['name']}
    if saved or request.get('agent') or request.get('assistant'):
        assistant = saved.get('assistant', False) if saved else bool(request.get('assistant'))
        agent_id = saved['agent'] if saved else 'opencode' if assistant else request['agent']
        model_id = request.get('model') or saved['model']
        session_id = saved['id'] if saved else str(uuid.uuid4())
        if assistant:
            command, environment = assistant_session_command(model_id, None if saved else request['assistant'], session_id)
            folder = str(work_folder())
        else:
            folder = saved['folder'] if saved else request.get('folder') or pick_folder()
            if not folder:
                return {'opened': False}
            if not Path(folder).is_dir():
                return {'opened': False, 'error': f'There is no folder {folder} on this PC.'}
            ensure_repository(folder)
            command, environment = agent_command(agent_id, model_id, session_id)
        agent = load_agents()[agent_id]
        if saved and saved.get('agentSession'):
            command += resume_flag(agent, saved['agentSession'])
        if request.get('prompt'):
            command += PROMPT_FLAGS[agent['mcp']].format(prompt=request['prompt'])
        name = f'Assistant · {model_id}' if assistant else f"{agent['name']} · {model_id} · {Path(folder).name}"
        title = f"Assistant: {request['assistant']}" if assistant and not saved else 'New session'
        session = {**(saved or {'id': session_id, 'agentSession': None, 'title': title, 'number': next_session_number()}), 'agent': agent_id, 'model': model_id, 'folder': folder,
                   'family': agent.get('mcp'), 'started': None, 'assistant': assistant, 'pending': None, 'sent': None}
        terminal = new_terminal(session['id'], name, None, session)
        terminal['turn'] = None
        run_agent(terminal, command, environment, folder, '/k', wait=False)
    else:
        name = 'Terminal'
        terminal = new_terminal(str(uuid.uuid4()), name, PtyProcess.spawn('powershell.exe -NoLogo', cwd=os.environ['USERPROFILE'], dimensions=(24, 80)), None)
        threading.Thread(target=follow_terminal, args=(terminal,), daemon=True).start()
    return {'opened': True, 'id': terminal['id'], 'name': name}


def ensure_repository(folder):
    """A project folder outside any git repository becomes one: OpenCode treats every path outside a work tree as outside the project, and agents
    commit their work. A broad folder (home, a drive, one holding repositories) is left alone, since a commit there would take everything below."""
    path = Path(folder).resolve()
    if run_hidden(['git', '-C', folder, 'rev-parse', '--is-inside-work-tree']).returncode == 0:
        return
    if path in (Path.home().resolve(), Path(path.anchor)) or any((child / '.git').exists() for child in path.iterdir() if child.is_dir()):
        add_console_line(f'[llocal] {folder} is in no git repository, and too broad to become one; the agent may write files outside it')
        return
    run_hidden(['git', 'init', '-q', folder])
    add_console_line(f'[llocal] {folder} was in no git repository; it is one now, so the agent can work and commit in it')


def new_terminal(terminal_id, name, pty, session):
    terminals[terminal_id] = {'id': terminal_id, 'name': name, 'pty': pty, 'chunks': deque(maxlen=500), 'seq': 0, 'ended': False, 'changed': threading.Condition(),
                              'session': session, 'size': (24, 80)}
    return terminals[terminal_id]


def run_agent_job(terminal, command, environment, folder, model_id, shell='/k', group=None):
    """A subtask is a queue job from the start: its run begins when its turn comes and holds the card until it ends."""
    job = {'jobId': terminal['id'], 'text': terminal['name'], 'model': model_id, 'kind': 'agent', 'end': lambda: close_terminal(terminal['id']), 'group': group}
    try:
        run_job(job, lambda: run_agent(terminal, command, environment, folder, shell))
    except RuntimeError:
        end_terminal(terminal, '[llocal] stopped before it started')


def run_agent(terminal, command, environment, folder, shell, wait=True):
    terminal['session']['started'] = time.time()
    program = command if isinstance(command, list) else f'cmd.exe {shell} {command}'
    terminal['pty'] = PtyProcess.spawn(program, cwd=folder, env={**os.environ, **environment}, dimensions=terminal['size'])
    threading.Thread(target=follow_terminal, args=(terminal,), daemon=True).start()
    if wait:
        wait_for_end(terminal)


def take_turn(terminal_id):
    """An agent session takes the graphics card with its first request to a model and holds it until it ends; opening it needs no card."""
    terminal = terminals.get(terminal_id)
    if not terminal or 'turn' not in terminal:
        return
    with turn_lock:
        if terminal['turn'] is None:
            terminal['turn'] = threading.Event()
            threading.Thread(target=hold_turn, args=(terminal,), daemon=True).start()
    terminal['turn'].wait()


def hold_turn(terminal):
    job = {'jobId': terminal['id'], 'text': terminal['name'], 'model': terminal['session']['model'], 'kind': 'agent', 'end': lambda: close_terminal(terminal['id'])}
    try:
        run_job(job, lambda: terminal['turn'].set() or wait_for_end(terminal))
    except RuntimeError:
        close_terminal(terminal['id'])
    terminal['turn'].set()


def wait_for_end(terminal):
    with terminal['changed']:
        terminal['changed'].wait_for(lambda: terminal['ended'] or terminal.get('closed'))


def repair_session(folder):
    """An earlier version started to repair the broken one opens an agent session on its folder with the failed start's log as the task."""
    agent_id = next(iter(load_agents()))
    model_id = default_models()['agents'].get(agent_id) or default_models()['assistant']
    return open_terminal({'agent': agent_id, 'model': model_id, 'folder': folder, 'prompt': REPAIR_PROMPT.format(log=START_LOG)})


def delegate(arguments, asker):
    """A subtask from an agent session: one run of the same agent on the given model in the same folder, queued like any session; when it ends,
    its answer is typed into the asking session."""
    asking = (terminals.get(asker or '') or {}).get('session')
    if not asking:
        raise ValueError("Only an agent session in llocal's terminal can delegate a task.")
    model_id = arguments.get('model') or asking['model']
    if model_id not in switchable_models():
        raise ValueError(f"{model_id} is not a local text or coding model; the models are {', '.join(switchable_models())}.")
    agent = load_agents()[asking['agent']]
    session_id = str(uuid.uuid4())
    task = APP_DATA / 'agents' / f'task-{session_id}.md'
    task.parent.mkdir(parents=True, exist_ok=True)
    task.write_text(arguments['task'], encoding='utf-8')
    environment = agent_command(asking['agent'], model_id, session_id)[1]
    command = subtask_program(agent['mcp'], model_id, task)
    name = f"{agent['name']} · {model_id} · subtask"
    session = {'id': session_id, 'agentSession': None, 'title': f"Subtask: {arguments['task'][:60]}", 'number': next_session_number(), 'agent': asking['agent'],
               'model': model_id, 'folder': asking['folder'], 'family': agent['mcp'], 'started': None, 'assistant': False, 'pending': None, 'sent': None, 'asker': asker}
    terminal = new_terminal(session_id, name, None, session)
    say(terminal, f'[llocal] {name} waits for its turn on the graphics card')
    threading.Thread(target=run_subtask, args=(terminal, command, environment, asking['folder'], model_id), daemon=True).start()
    return {'queued': True, 'session': name, 'note': ('The subtask waits for the graphics card and then works on its own. Its answer arrives in this '
                                                      'session as a message when it ends; end your turn now unless you have other work.')}


def subtask_program(family, model_id, task):
    """A subtask's program and its arguments, started without a shell line: winpty would re-quote a shell line's nested quotes."""
    if family == 'opencode':
        # Note: OpenCode's -f takes every argument after it as a file, so the message comes first.
        return [opencode_program(), 'run', '--model', f'llocal/{model_id}', SUBTASK_PROMPT, '-f', str(task)]
    return ['cmd.exe', '/c', 'claude', '-p', '--model', model_id, f'Read the task in {task} and do it. End with a short answer: what you found or changed.']


def run_subtask(terminal, command, environment, folder, model_id):
    asker = terminal['session']['asker']
    run_agent_job(terminal, command, environment, folder, model_id, group=active_jobs.get(asker, {}).get('group') or asker)
    output = ANSI_ESCAPES.sub('', ''.join(text for _, text in terminal['chunks'])).replace('\r', '')
    asking = terminals.get(terminal['session']['asker'])
    left = uncommitted(Path(folder)) if (Path(folder) / '.git').exists() else []
    if asking and asking['pty']:
        terminal_input(asking['id'], f"[llocal] The subtask on {model_id} ended. Its answer: {' '.join(closing_words(output).split())}"
                                     f"{' Left uncommitted: ' + ', '.join(left[:10]) + (f' and {len(left) - 10} more' if len(left) > 10 else '') + '.' if left else ''}")
        # Note: the agent's input box takes the text first; an Enter in the same write is read as part of it.
        time.sleep(1)
        terminal_input(asking['id'], '\r')


def say(terminal, text):
    with terminal['changed']:
        terminal['seq'] += 1
        terminal['chunks'].append((terminal['seq'], f'\r\n{text}\r\n'))
        terminal['changed'].notify_all()


def end_terminal(terminal, text):
    say(terminal, text)
    with terminal['changed']:
        terminal['ended'] = True
        terminal['changed'].notify_all()


def terminal_input(terminal_id, text):
    terminal = terminals[terminal_id]
    session = terminal.get('session')
    if session and session.get('pending') and '\r' in text:
        use_model(terminal_id, session.pop('pending'))
        session['pending'] = None
    if terminal['pty']:
        terminal['pty'].write(text)


def switch_model_at_next_prompt(terminal_id, model_id):
    """A model picked while an agent session is shown takes over at the user's next Enter there; None keeps the current one."""
    session = terminals[terminal_id]['session']
    if model_id is not None:
        if model_id not in switchable_models():
            raise ValueError(f'{model_id} is not a text or coding model')
        smaller, current = model_context(model_id), model_context(session['model'])
        if smaller and current and smaller < current:
            raise ValueError(f"{model_by_id(model_id)['name']} reads less at once ({smaller // 1024}k tokens) than this session's model "
                             f"({current // 1024}k), and the agent keeps counting with the larger size; switch with /models inside the agent, or start a new session")
    session['pending'] = None if model_id == session['model'] else model_id
    return {'model': session['model'], 'pending': session['pending']}


def agent_model(terminal_id, requested):
    """The model an agent's request goes to: the session's current one; a different model the agent asks for itself (its own /models) becomes current."""
    terminal = terminals.get(terminal_id)
    session = terminal and terminal.get('session')
    if not session:
        return requested
    if session['sent'] is not None and requested != session['sent'] and requested in switchable_models():
        use_model(terminal_id, requested)
    session['sent'] = requested
    model_activity[session['model']] = time.time()
    return session['model']


def use_model(terminal_id, model_id):
    session = terminals[terminal_id]['session']
    session['model'] = model_id
    if terminal_id in active_jobs:
        active_jobs[terminal_id]['model'] = model_id


def interrupt_agent(terminal_id):
    """The keys an agent's program stops its current work with: OpenCode asks for Esc twice, Claude Code takes one."""
    for key in INTERRUPT_KEYS[terminals[terminal_id]['session']['family']]:
        terminal_input(terminal_id, key)
        time.sleep(INTERRUPT_PAUSE)


def terminal_resize(terminal_id, rows, cols):
    terminals[terminal_id]['size'] = (rows, cols)
    if terminals[terminal_id]['pty']:
        terminals[terminal_id]['pty'].setwinsize(rows, cols)


def resume_flag(agent, agent_session):
    flag = RESUME_FLAGS.get(agent.get('mcp'))
    return f' {flag} {agent_session}' if flag else ''


def remember_session(terminal):
    """An agent terminal becomes a saved session once its program's own session id is known; nothing is written while any device is private."""
    # Note: closing a terminal and its reader thread both end here; only the first one writes, a second writer would find the file locked.
    with remember_lock:
        if terminal.get('remembered'):
            return
        terminal['remembered'] = True
    session = terminal.get('session')
    if session and session.get('asker'):
        return
    if not session or not session.get('started') or private_sessions:
        if session and not private_sessions:
            add_console_line(f"[llocal] session {session.get('title')} not remembered: its program never started")
        return
    if not session.get('agentSession'):
        try:
            session['agentSession'], title = agent_session_id(session['family'], session['folder'], session['started'])
        except Exception as error:
            add_console_line(f"[llocal] could not look up the agent's own session: {error}")
            title = None
        session['title'] = title or session['title']
    add_console_line(f"[llocal] remembered session #{session.get('number')} {session['title']}")
    record = {key: session.get(key) for key in ('id', 'number', 'agent', 'model', 'folder', 'agentSession', 'title')} | {'updated': time.strftime('%Y-%m-%dT%H:%M')}
    if session.get('assistant'):
        record['assistant'] = True
    with sessions_file_lock:
        write_json(AGENT_SESSIONS, [record] + [saved for saved in saved_sessions() if saved['id'] != record['id']])


def agent_session_id(family, folder, started):
    """The id and title of the session the agent itself wrote for this folder since the terminal started."""
    if family == 'opencode' and opencode_db().exists():
        with sqlite3.connect(f'file:{opencode_db().as_posix()}?mode=ro', uri=True) as connection:
            row = connection.execute('select id, title from session where directory = ? and time_created >= ? order by time_created desc limit 1',
                                     (folder.replace('\\', '/'), int((started - 60) * 1000))).fetchone()
        return (row[0], row[1]) if row else (None, None)
    if family == 'claude':
        folder_slug = re.sub(r'[^A-Za-z0-9]', '-', folder)
        transcripts = sorted((file for file in (claude_projects() / folder_slug).glob('*.jsonl') if file.stat().st_mtime >= started - 60), key=lambda file: file.stat().st_mtime)
        return (transcripts[-1].stem, claude_title(transcripts[-1])) if transcripts else (None, None)
    return None, None


def opencode_db():
    return Path(os.environ['USERPROFILE']) / '.local' / 'share' / 'opencode' / 'opencode.db'


def claude_projects():
    return Path(os.environ['USERPROFILE']) / '.claude' / 'projects'


def claude_title(transcript):
    for line in transcript.read_text(encoding='utf-8', errors='replace').splitlines():
        entry = json.loads(line)
        if entry.get('type') == 'user' and isinstance(entry.get('message', {}).get('content'), str):
            return entry['message']['content'].strip()[:80]
    return None


def saved_sessions():
    return read_json(AGENT_SESSIONS, [])


def saved_session(session_id):
    return next((saved for saved in saved_sessions() if saved['id'] == session_id), None)


def forget_session(session_id):
    with sessions_file_lock:
        write_json(AGENT_SESSIONS, [saved for saved in saved_sessions() if saved['id'] != session_id])


def pick_folder():
    folders = webview.windows[0].create_file_dialog(webview.FileDialog.FOLDER)
    return (folders[0] if isinstance(folders, (list, tuple)) else folders) if folders else None


def follow_terminal(terminal):
    while True:
        try:
            chunk = terminal['pty'].read(4096)
        except (EOFError, OSError):
            break
        with terminal['changed']:
            terminal['seq'] += 1
            terminal['chunks'].append((terminal['seq'], chunk))
            terminal['changed'].notify_all()
    with terminal['changed']:
        terminal['ended'] = True
        terminal['changed'].notify_all()
    remember_session(terminal)


def terminal_chunks(terminal, since):
    with terminal['changed']:
        terminal['changed'].wait_for(lambda: terminal['ended'] or (terminal['chunks'] and terminal['chunks'][-1][0] > since), timeout=15)
        return [(seq, text) for seq, text in terminal['chunks'] if seq > since], terminal['ended']


def agent_answer_started(terminal_id, looping=False, now=None):
    terminal = terminals.get(terminal_id)
    if not terminal:
        return
    now = now or time.time()
    with agent_lock:
        state = terminal.setdefault('agent', {'state': None, 'requests': 0, 'loopNoticed': False})
        busy_since = state['busySince'] if state['state'] in ('answering', 'tool') else now
        state.update(state='answering', since=now, busySince=busy_since, requests=state['requests'] + 1, noticed=False, looping=looping,
                     loopNoticed=looping and state['loopNoticed'])


def repeats_itself(messages):
    """Whether an agent's last few steps are one and the same: the same tool calls with the same arguments, or the same words."""
    steps = [step_of(message) for message in messages if message.get('role') == 'assistant']
    return len(steps) >= LOOP_STEPS and bool(steps[-1]) and len(set(steps[-LOOP_STEPS:])) == 1


def step_of(message):
    content = message.get('content')
    blocks = content if isinstance(content, list) else [{'type': 'text', 'text': content or ''}]
    calls = [(call['function']['name'], call['function']['arguments']) for call in message.get('tool_calls') or []]
    calls += [(block['name'], json.dumps(block.get('input'), sort_keys=True)) for block in blocks if block.get('type') == 'tool_use']
    words = ' '.join(block.get('text', '') for block in blocks if block.get('type') == 'text').strip()
    return json.dumps([words, calls]) if words or calls else ''


def agent_answer_ended(terminal_id, used_tool, refusal='', now=None):
    """When the last answer in flight ends, the agent runs the tool it called, or it is the user's turn, or the model refused the request."""
    state = (terminals.get(terminal_id) or {}).get('agent')
    if not state:
        return
    with agent_lock:
        state['requests'] -= 1
        if state['requests'] == 0:
            name = 'refused' if refusal else 'tool' if used_tool else 'your turn'
            state.update(state=name, since=now or time.time(), noticed=False, refusal=refusal)
            if terminal_id in active_jobs:
                active_jobs[terminal_id].update(stage=AGENT_STAGES[name], looping=state['looping'])


def waiting_notices(now=None):
    """The agent sessions to tell the user about, once each: one that worked a minute or more and now waits for them, one waiting on one tool for minutes."""
    now = now or time.time()
    notices = []
    for terminal in list(terminals.values()):
        state = terminal.get('agent')
        if state and state['looping'] and not state['loopNoticed'] and not terminal['ended']:
            notices.append(('Repeating itself', f"{terminal['name']}: the same step {LOOP_STEPS} times in a row"))
            state['loopNoticed'] = True
        if not state or state['noticed'] or terminal['ended']:
            continue
        your_turn = state['state'] == 'your turn' and state['since'] - state['busySince'] >= YOUR_TURN_AFTER_SECONDS
        long_tool = state['state'] == 'tool' and now - state['since'] >= TOOL_NOTICE_SECONDS and not terminal.get('feature')
        if state['state'] == 'refused':
            notices.append(('The model refused', f"{terminal['name']}: {state['refusal']}"))
        elif your_turn or long_tool:
            notices.append(('Your turn', terminal['name']) if your_turn else
                           (f'Waiting on a tool for {TOOL_NOTICE_SECONDS // 60} minutes', f"{terminal['name']}: it may ask for your permission"))
        state['noticed'] = state['state'] == 'refused' or your_turn or long_tool
    return notices


def watch_agents():
    while True:
        time.sleep(10)
        for title, text in waiting_notices():
            if not llocal_in_front():
                show_toast(title, text)


def card_state(terminal):
    """Where an agent session stands with the graphics card: waiting for it, holding it, or not needing it yet."""
    if terminal['ended'] or not terminal.get('session'):
        return None
    turn = terminal.get('turn')
    if terminal['pty'] is None or (turn is not None and not turn.is_set()):
        return 'waiting'
    return 'holding' if terminal['id'] in active_jobs else None


def close_terminal(terminal_id):
    terminal = terminals.pop(terminal_id, None)
    if not terminal:
        return
    if terminal['pty'] is None:
        stop_job(terminal_id)
    elif terminal['pty'].isalive():
        kill_tree(terminal['pty'].pid)
    with terminal['changed']:
        terminal['closed'] = True
        terminal['changed'].notify_all()
    remember_session(terminal)


def terminal_list():
    return [{'id': terminal['id'], 'name': terminal['name'], 'ended': terminal['ended'], 'waiting': card_state(terminal) == 'waiting', 'holding': card_state(terminal) == 'holding',
             'number': (terminal.get('session') or {}).get('number'), 'model': (terminal.get('session') or {}).get('model'),
             'title': (terminal.get('session') or {}).get('title'), 'agent': (terminal.get('session') or {}).get('agent'), 'folder': (terminal.get('session') or {}).get('folder'),
             'pending': (terminal.get('session') or {}).get('pending'), 'asker': (terminal.get('session') or {}).get('asker'),
             'agentState': (terminal.get('agent') or {}).get('state'), 'agentLooping': bool((terminal.get('agent') or {}).get('looping')),
             'agentError': (terminal.get('agent') or {}).get('refusal') or None, 'agentFeature': terminal.get('feature'),
             'agentSeconds': round(time.time() - terminal['agent']['since']) if terminal.get('agent') else None} for terminal in terminals.values()]
