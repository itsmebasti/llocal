"""Agent sessions: an agent terminal is remembered with the program's own session id and resumed through it."""
from collections import deque
from pathlib import Path
import json
import shlex
import sqlite3
import subprocess
import threading
import time

import pytest

import app.assistant_work
import app.queue
import app.terminal
from app.config import AGENT_SESSIONS, write_json
from app.queue import run_job, stop_job
from app.state import active_jobs, job_queue, private_sessions, queue_state, terminals
from app.terminal import (agent_model, claude_title, close_terminal, delegate, take_turn, forget_session, agent_session_id, open_terminal, remember_session, repair_session, resume_flag,
                          saved_session, switch_model_at_next_prompt, terminal_input,
                          saved_sessions, terminal_list)


class EndedConsole:
    pid = 0

    def isalive(self):
        return False


def agent_terminal(**session):
    record = {'id': 'term-1', 'agent': 'opencode', 'model': 'coder', 'folder': 'C:\\projects\\shop', 'family': 'opencode', 'started': 1000.0,
              'agentSession': None, 'title': 'OpenCode · coder · shop', **session}
    return {'id': record['id'], 'name': record['title'], 'pty': EndedConsole(), 'chunks': deque(), 'seq': 0, 'ended': True, 'changed': threading.Condition(),
            'session': record}


@pytest.fixture(autouse=True)
def no_saved_sessions():
    AGENT_SESSIONS.unlink(missing_ok=True)
    private_sessions.clear()
    yield
    AGENT_SESSIONS.unlink(missing_ok=True)
    private_sessions.clear()


def test_an_agent_terminal_is_remembered_with_the_programs_own_session(monkeypatch):
    monkeypatch.setattr(app.terminal, 'agent_session_id', lambda family, folder, started: ('ses_42', 'Fix the checkout bug'))
    remember_session(agent_terminal())
    assert saved_session('term-1') == {'id': 'term-1', 'number': None, 'agent': 'opencode', 'model': 'coder', 'folder': 'C:\\projects\\shop', 'agentSession': 'ses_42',
                                       'title': 'Fix the checkout bug', 'updated': saved_sessions()[0]['updated']}


def test_a_terminal_whose_program_wrote_no_session_keeps_its_name_and_cannot_resume(monkeypatch):
    monkeypatch.setattr(app.terminal, 'agent_session_id', lambda family, folder, started: (None, None))
    remember_session(agent_terminal())
    assert saved_session('term-1')['agentSession'] is None and saved_session('term-1')['title'] == 'OpenCode · coder · shop'


def test_a_plain_terminal_and_a_private_session_leave_nothing_behind(monkeypatch):
    monkeypatch.setattr(app.terminal, 'agent_session_id', lambda family, folder, started: ('ses_42', 'Title'))
    remember_session({**agent_terminal(), 'session': None})
    private_sessions['phone'] = {}
    remember_session(agent_terminal())
    assert saved_sessions() == []


def test_remembering_again_replaces_the_record_and_forgetting_removes_it(monkeypatch):
    monkeypatch.setattr(app.terminal, 'agent_session_id', lambda family, folder, started: ('ses_42', 'Title'))
    remember_session(agent_terminal())
    remember_session(agent_terminal(agentSession='ses_42', title='Title'))
    assert len(saved_sessions()) == 1
    forget_session('term-1')
    assert saved_sessions() == []


def test_resuming_adds_the_programs_own_resume_flag():
    assert resume_flag({'mcp': 'opencode'}, 'ses_42') == ' --session ses_42'
    assert resume_flag({'mcp': 'claude'}, 'abc-123') == ' --resume abc-123'
    assert resume_flag({'name': 'Other'}, 'x') == ''


def test_an_opencode_session_is_found_in_its_database_by_folder_and_time(tmp_path, monkeypatch):
    db = tmp_path / 'opencode.db'
    with sqlite3.connect(db) as connection:
        connection.execute('create table session (id text, directory text, title text, time_created integer)')
        connection.executemany('insert into session values (?, ?, ?, ?)', [
            ('ses_old', 'C:/projects/shop', 'Earlier work', 900_000), ('ses_new', 'C:/projects/shop', 'Fix the checkout bug', 1_001_000),
            ('ses_other', 'C:/projects/blog', 'Blog', 1_002_000)])
    monkeypatch.setattr(app.terminal, 'opencode_db', lambda: db)
    assert agent_session_id('opencode', 'C:\\projects\\shop', 1000.0) == ('ses_new', 'Fix the checkout bug')
    assert agent_session_id('opencode', 'C:\\projects\\empty', 1000.0) == (None, None)


def test_a_claude_code_session_is_found_in_its_project_folder(tmp_path, monkeypatch):
    project = tmp_path / 'C--projects-shop'
    project.mkdir()
    (project / 'abc-123.jsonl').write_text('{"type": "mode"}\n{"type": "user", "message": {"role": "user", "content": "please fix the checkout"}}\n', encoding='utf-8')
    monkeypatch.setattr(app.terminal, 'claude_projects', lambda: tmp_path)
    assert agent_session_id('claude', 'C:\\projects\\shop', 0.0) == ('abc-123', 'please fix the checkout')
    assert claude_title(project / 'abc-123.jsonl') == 'please fix the checkout'
    assert agent_session_id('claude', 'C:\\projects\\nothing', 0.0) == (None, None)


class HeldConsole:
    """A program that runs until released; its output is what llocal reads."""
    pid = 4242

    def __init__(self):
        self.released = threading.Event()
        self.alive = True

    def read(self, size):
        self.released.wait(5)
        self.alive = False
        raise EOFError

    def isalive(self):
        return self.alive

    def write(self, text):
        pass

    def setwinsize(self, rows, columns):
        pass


def wait_until(condition, seconds=5):
    deadline = time.time() + seconds
    while not condition():
        assert time.time() < deadline, 'timed out'
        time.sleep(0.01)


@pytest.fixture
def program(monkeypatch):
    console = HeldConsole()
    monkeypatch.setattr(app.terminal.PtyProcess, 'spawn', lambda *arguments, **options: console)
    monkeypatch.setattr(app.terminal, 'kill_tree', lambda pid: console.released.set())
    monkeypatch.setattr(app.terminal, 'agent_session_id', lambda family, folder, started: ('ses_42', 'Fix the checkout bug'))
    terminals.clear()
    yield console
    for terminal_id in list(terminals):
        close_terminal(terminal_id)
    wait_until(lambda: not active_jobs)
    wait_until(lambda: not any('follow_terminal' in thread.name for thread in threading.enumerate()))


def test_an_agent_session_opens_at_once_and_takes_the_graphics_card_with_its_first_model_request(program, tmp_path):
    opened = open_terminal({'agent': 'opencode', 'model': 'coder', 'folder': str(tmp_path)})
    assert terminals[opened['id']]['pty'] is program and queue_state['running'] is None
    assert terminal_list()[0]['waiting'] is False and terminal_list()[0]['holding'] is False
    take_turn(opened['id'])
    assert queue_state['running'] == opened['id'] and terminal_list()[0]['holding'] is True
    close_terminal(opened['id'])
    wait_until(lambda: not active_jobs)
    assert queue_state['running'] is None and saved_session(opened['id'])['agentSession'] == 'ses_42'


def test_the_assistant_works_in_a_terminal_session_on_a_fresh_work_copy(program, tmp_path, monkeypatch):
    monkeypatch.setattr(app.assistant_work.shutil, 'which', lambda name: 'C:/opencode.cmd')
    monkeypatch.setattr(app.assistant_work, 'machine_facts', lambda: '')
    monkeypatch.setattr(app.assistant_work, 'APP_DATA', tmp_path)
    monkeypatch.setattr(app.terminal, 'APP_DATA', tmp_path)
    spawned = []
    monkeypatch.setattr(app.terminal.PtyProcess, 'spawn', lambda command, **options: spawned.append((command, options)) or program)
    opened = open_terminal({'assistant': 'add the Helper model', 'model': 'writer'})
    wait_until(lambda: terminals[opened['id']]['pty'] is program)
    work = tmp_path / 'assistant-work'
    task = (work / 'REQUEST.md').read_text(encoding='utf-8')
    assert opened['name'] == 'Assistant · writer' and (work / 'models.yaml').exists() and (work / 'skills' / 'models' / 'SKILL.md').exists()
    assert task.endswith('The request: add the Helper model') and 'llocal.py assistant-apply' in task and 'Only when the user agrees' in task
    command, options = spawned[0]
    assert command == 'cmd.exe /k opencode --model llocal/writer --prompt "Read REQUEST.md in this folder and do what it asks."' and options['cwd'] == str(work)
    permissions = json.loads(Path(options['env']['OPENCODE_CONFIG']).read_text(encoding='utf-8'))['permission']
    assert permissions['edit'] == 'allow' and permissions['bash']['*'] == 'deny' and any(key.endswith('assistant-apply*') for key in permissions['bash'])
    close_terminal(opened['id'])
    wait_until(lambda: not active_jobs)
    assert saved_session(opened['id'])['assistant'] is True and saved_session(opened['id'])['title'] == 'Fix the checkout bug'


def test_a_resumed_assistant_session_keeps_its_work_copy(program, tmp_path, monkeypatch):
    monkeypatch.setattr(app.assistant_work.shutil, 'which', lambda name: 'C:/opencode.cmd')
    monkeypatch.setattr(app.assistant_work, 'APP_DATA', tmp_path)
    monkeypatch.setattr(app.terminal, 'APP_DATA', tmp_path)
    work = tmp_path / 'assistant-work'
    work.mkdir()
    (work / 'models.yaml').write_text('edited by the earlier session', encoding='utf-8')
    spawned = []
    monkeypatch.setattr(app.terminal.PtyProcess, 'spawn', lambda command, **options: spawned.append(command) or program)
    write_json(AGENT_SESSIONS, [{'id': 's1', 'number': 3, 'agent': 'opencode', 'model': 'writer', 'folder': str(work), 'agentSession': 'ses_1', 'title': 'Assistant: add Helper', 'assistant': True}])
    opened = open_terminal({'session': 's1'})
    wait_until(lambda: terminals[opened['id']]['pty'] is program)
    assert opened['name'] == 'Assistant · writer' and spawned[0].endswith('--session ses_1') and not (work / 'REQUEST.md').exists()
    assert (work / 'models.yaml').read_text(encoding='utf-8') == 'edited by the earlier session'
    close_terminal(opened['id'])
    wait_until(lambda: not active_jobs)


def test_a_sessions_first_model_request_waits_behind_the_running_job_and_stopping_the_wait_closes_the_session(program, tmp_path):
    release = threading.Event()
    holder = threading.Thread(target=lambda: run_job({'jobId': 'hold', 'text': 'a picture', 'model': 'moss', 'kind': 'picture'}, lambda: release.wait(5)))
    holder.start()
    wait_until(lambda: queue_state['running'] == 'hold')
    opened = open_terminal({'agent': 'opencode', 'model': 'coder', 'folder': str(tmp_path)})
    asking = threading.Thread(target=lambda: take_turn(opened['id']))
    asking.start()
    wait_until(lambda: opened['id'] in job_queue)
    assert terminal_list()[0]['waiting'] is True and terminals[opened['id']]['pty'] is program
    stop_job(opened['id'])
    asking.join(5)
    assert not asking.is_alive() and opened['id'] not in terminals
    release.set()
    holder.join(5)
    wait_until(lambda: not active_jobs)


def test_a_failing_lookup_of_the_programs_session_still_remembers_the_terminal(monkeypatch):
    def broken(family, folder, started):
        raise OSError('database is locked')

    monkeypatch.setattr(app.terminal, 'agent_session_id', broken)
    remember_session(agent_terminal())
    assert saved_session('term-1')['title'] == 'OpenCode · coder · shop' and saved_session('term-1')['agentSession'] is None


def test_a_model_picked_during_an_agent_session_takes_over_at_the_next_enter_and_the_job_follows(program, tmp_path):
    opened = open_terminal({'agent': 'opencode', 'model': 'writer', 'folder': str(tmp_path)})
    take_turn(opened['id'])
    assert agent_model(opened['id'], 'writer') == 'writer'
    assert switch_model_at_next_prompt(opened['id'], 'coder') == {'model': 'writer', 'pending': 'coder'}
    assert agent_model(opened['id'], 'writer') == 'writer'
    terminal_input(opened['id'], 'next question\r')
    assert agent_model(opened['id'], 'writer') == 'coder' and active_jobs[opened['id']]['model'] == 'coder'
    assert terminal_list()[0]['model'] == 'coder' and terminal_list()[0]['pending'] is None


def test_a_model_the_agent_picks_itself_becomes_the_sessions_model(program, tmp_path):
    opened = open_terminal({'agent': 'opencode', 'model': 'writer', 'folder': str(tmp_path)})
    take_turn(opened['id'])
    agent_model(opened['id'], 'writer')
    assert agent_model(opened['id'], 'coder') == 'coder' and active_jobs[opened['id']]['model'] == 'coder'


def test_a_switch_can_be_taken_back_and_a_model_that_reads_less_is_refused(program, tmp_path, monkeypatch):
    monkeypatch.setattr(app.terminal, 'model_context', lambda model_id: {'writer': 32768, 'coder': 16384}[model_id])
    opened = open_terminal({'agent': 'opencode', 'model': 'writer', 'folder': str(tmp_path)})
    wait_until(lambda: terminals[opened['id']]['pty'] is program)
    with pytest.raises(ValueError, match='reads less at once'):
        switch_model_at_next_prompt(opened['id'], 'coder')
    monkeypatch.setattr(app.terminal, 'model_context', lambda model_id: 32768)
    switch_model_at_next_prompt(opened['id'], 'coder')
    assert switch_model_at_next_prompt(opened['id'], None) == {'model': 'writer', 'pending': None}
    terminal_input(opened['id'], '\r')
    assert terminal_list()[0]['model'] == 'writer'


class Agent:
    """An agent program: with an answer it prints it and ends, as a subtask's run does; without one it runs until released and keeps what is typed into it."""
    pid = 4343

    def __init__(self, answer=''):
        self.answer = answer
        self.ends = bool(answer)
        self.typed = []
        self.released = threading.Event()
        self.alive = True

    def read(self, size):
        if self.answer:
            answer, self.answer = self.answer, ''
            return answer
        if not self.ends:
            self.released.wait(10)
        self.alive = False
        raise EOFError

    def isalive(self):
        return self.alive

    def write(self, text):
        self.typed.append(text)

    def setwinsize(self, rows, columns):
        pass


def test_a_delegated_task_runs_once_in_the_same_folder_and_its_answer_is_typed_into_the_asking_session(tmp_path, monkeypatch):
    asking = Agent()
    subtask = Agent('I wrote the tests in tests/unit/test_mcp.py.\r\n\r\n$ py -3.12 -m pytest\r\n\r\nAll 12 tests pass.\r\n')
    spawned = []
    monkeypatch.setattr(app.terminal.PtyProcess, 'spawn', lambda command, **options: spawned.append((command, options['cwd'])) or (subtask if isinstance(command, list) else asking))
    monkeypatch.setattr(app.terminal, 'opencode_program', lambda: 'C:/npm/opencode.exe')
    monkeypatch.setattr(app.terminal, 'kill_tree', lambda pid: asking.released.set())
    monkeypatch.setattr(app.terminal, 'agent_session_id', lambda family, folder, started: (None, None))
    monkeypatch.setattr(app.queue, 'IDLE_SECONDS', 0)
    terminals.clear()
    opened = open_terminal({'agent': 'opencode', 'model': 'writer', 'folder': str(tmp_path)})
    wait_until(lambda: terminals[opened['id']]['pty'] is asking)
    queued = delegate({'task': 'Write the tests for the tool server.', 'model': 'coder'}, opened['id'])
    assert queued['queued'] is True and 'end your turn' in queued['note']
    wait_until(lambda: '\r' in asking.typed, seconds=10)
    assert asking.typed == ['[llocal] The subtask on coder ended. Its answer: All 12 tests pass.', '\r']
    command, folder = spawned[1]
    assert command[:5] == ['C:/npm/opencode.exe', 'run', '--model', 'llocal/coder', app.terminal.SUBTASK_PROMPT] and command[5] == '-f' and folder == str(tmp_path)
    assert Path(command[6]).read_text(encoding='utf-8') == 'Write the tests for the tool server.'
    subtask_id = next(terminal_id for terminal_id, terminal in terminals.items() if terminal['session'] and terminal['session'].get('asker'))
    close_terminal(subtask_id)
    close_terminal(opened['id'])
    wait_until(lambda: not active_jobs)
    assert saved_session(subtask_id) is None and saved_session(opened['id']) is not None


def test_only_an_agent_session_can_delegate_and_only_to_a_local_text_or_coding_model(program, tmp_path):
    with pytest.raises(ValueError, match="Only an agent session in llocal's terminal"):
        delegate({'task': 'Look at this.'}, 'no-such-session')
    opened = open_terminal({'agent': 'opencode', 'model': 'writer', 'folder': str(tmp_path)})
    wait_until(lambda: terminals[opened['id']]['pty'] is program)
    with pytest.raises(ValueError, match='moss is not a local text or coding model; the models are writer, coder'):
        delegate({'task': 'Draw a cat.', 'model': 'moss'}, opened['id'])


def test_a_repair_session_opens_on_the_broken_folder_with_the_failed_starts_log_as_its_task(program, tmp_path, monkeypatch):
    spawned = []
    monkeypatch.setattr(app.terminal.PtyProcess, 'spawn', lambda command, **options: spawned.append((command, options['cwd'])) or program)
    opened = repair_session(str(tmp_path))
    wait_until(lambda: spawned)
    command, folder = spawned[0]
    assert opened['opened'] and folder == str(tmp_path) and command.startswith('cmd.exe /k opencode --model llocal/coder --prompt "llocal in this folder does not start')
    assert str(app.terminal.START_LOG) in command and 'propose one fix' in command and 'when I reject or ask for another one' in command


def test_a_subtask_joins_the_queue_group_of_the_session_that_asked(monkeypatch):
    queued = []
    monkeypatch.setattr(app.terminal, 'run_agent_job', lambda *arguments, **options: queued.append(options))
    terminal = {'id': 'subtask', 'chunks': [], 'session': {'asker': 'asking'}}
    active_jobs['asking'] = {'jobId': 'asking', 'kind': 'agent', 'group': 'planner'}
    try:
        app.terminal.run_subtask(terminal, 'opencode run', {}, 'C:/project', 'coder')
    finally:
        active_jobs.pop('asking')
    assert queued == [{'group': 'planner'}]


def test_a_subtask_program_line_survives_winptys_own_splitting(monkeypatch):
    monkeypatch.setattr(app.terminal, 'opencode_program', lambda: 'C:/Program Files/npm/opencode.exe')
    program = app.terminal.subtask_program('opencode', 'coder', Path('C:/Users/me/AppData/Local/llocal/agents/task-1.md'))
    line = subprocess.list2cmdline(program[1:])
    assert shlex.split(f'"{program[0]}" {line}', posix=False)[1:] == [part if ' ' not in part else f'"{part}"' for part in program[1:]]


def test_an_agent_that_worked_a_while_and_now_waits_for_the_user_or_on_one_tool_for_minutes_is_noticed_once():
    from app.terminal import agent_answer_ended, agent_answer_started, waiting_notices
    sessions = {name: {'id': name, 'name': f'OpenCode · {name}', 'session': {'id': name, 'model': 'coder'}, 'ended': False} for name in ('quick', 'long', 'tool')}
    terminals.update(sessions)
    try:
        for name, (started, ended, tool) in {'quick': (1000, 1020, False), 'long': (1000, 1100, False), 'tool': (1000, 1010, True)}.items():
            agent_answer_started(name, now=started)
            agent_answer_ended(name, tool, now=ended)
        assert waiting_notices(now=1150) == [('Your turn', 'OpenCode · long')]
        assert waiting_notices(now=1200) == [('Waiting on a tool for 3 minutes', 'OpenCode · tool: it may ask for your permission')]
        assert waiting_notices(now=1500) == []
        agent_answer_started('long', now=1600)
        agent_answer_ended('long', False, now=1700)
        assert waiting_notices(now=1710) == [('Your turn', 'OpenCode · long')]
    finally:
        for name in sessions:
            terminals.pop(name, None)


def openai_step(name, arguments, text=''):
    return {'role': 'assistant', 'content': text, 'tool_calls': [{'id': 'x', 'type': 'function', 'function': {'name': name, 'arguments': arguments}}]}


def test_an_agent_taking_the_same_step_three_times_in_a_row_repeats_itself_in_either_message_format():
    from app.terminal import repeats_itself
    result = {'role': 'tool', 'tool_call_id': 'x', 'content': 'no such file'}
    read = openai_step('read', '{"path": "a.py"}')
    assert repeats_itself([{'role': 'user', 'content': 'fix it'}, read, result, read, result, read, result])
    assert not repeats_itself([read, result, read, result, openai_step('read', '{"path": "b.py"}'), result])
    assert not repeats_itself([read, result, openai_step('edit', '{}'), result, read, result, read, result])
    tests = {'role': 'assistant', 'content': [{'type': 'tool_use', 'id': 'y', 'name': 'bash', 'input': {'command': 'pytest'}}]}
    answer = {'role': 'user', 'content': [{'type': 'tool_result', 'tool_use_id': 'y', 'content': '1 failed'}]}
    assert repeats_itself([tests, answer, tests, answer, tests, answer])
    same_words = {'role': 'assistant', 'content': 'Let me look at the file again.'}
    assert repeats_itself([same_words, {'role': 'user', 'content': 'go on'}] * 3)
    assert not repeats_itself([{'role': 'assistant', 'content': ''}] * 3)


def test_an_agent_that_repeats_itself_is_noticed_once():
    from app.terminal import agent_answer_ended, agent_answer_started, waiting_notices
    terminals['looping'] = {'id': 'looping', 'name': 'OpenCode · looping', 'session': {'id': 'looping', 'model': 'coder'}, 'ended': False}
    try:
        agent_answer_started('looping', looping=True, now=1000)
        assert waiting_notices(now=1001) == [('Repeating itself', 'OpenCode · looping: the same step 3 times in a row')]
        agent_answer_ended('looping', True, now=1005)
        agent_answer_started('looping', looping=True, now=1010)
        assert waiting_notices(now=1011) == []
    finally:
        terminals.pop('looping', None)


def test_a_request_the_model_refused_is_noticed_once_with_its_words():
    from app.terminal import agent_answer_ended, agent_answer_started, waiting_notices
    terminals['refused'] = {'id': 'refused', 'name': 'OpenCode · qwen38', 'session': {'id': 'refused', 'model': 'qwen38'}, 'ended': False}
    try:
        agent_answer_started('refused', now=1000)
        agent_answer_ended('refused', False, refusal='the request exceeds the available context size', now=1002)
        assert waiting_notices(now=1003) == [('The model refused', 'OpenCode · qwen38: the request exceeds the available context size')]
        assert waiting_notices(now=1100) == []
    finally:
        terminals.pop('refused', None)


def test_an_agent_session_in_a_folder_outside_any_git_repository_makes_it_one_first(program, tmp_path):
    shop = tmp_path / 'shop'
    (shop / 'src').mkdir(parents=True)
    open_terminal({'agent': 'opencode', 'model': 'coder', 'folder': str(shop)})
    assert (shop / '.git').is_dir()
    open_terminal({'agent': 'opencode', 'model': 'coder', 'folder': str(shop / 'src')})
    assert not (shop / 'src' / '.git').exists()


def test_an_agent_session_never_creates_a_folder_nor_makes_a_broad_one_a_repository(program, tmp_path, monkeypatch):
    missing = tmp_path / 'typo'
    assert open_terminal({'agent': 'opencode', 'model': 'coder', 'folder': str(missing)}) == {'opened': False, 'error': f'There is no folder {missing} on this PC.'}
    assert not missing.exists()
    projects = tmp_path / 'projects'
    (projects / 'shop' / '.git').mkdir(parents=True)
    open_terminal({'agent': 'opencode', 'model': 'coder', 'folder': str(projects)})
    home = tmp_path / 'home'
    home.mkdir()
    monkeypatch.setattr(app.terminal.Path, 'home', lambda: home)
    open_terminal({'agent': 'opencode', 'model': 'coder', 'folder': str(home)})
    assert not (projects / '.git').exists() and not (home / '.git').exists()
