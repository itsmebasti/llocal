from collections import deque
import threading
import uuid

import pytest

import app.features

from app.config import AGENT_SESSIONS, write_json
from app.state import terminals


class FakePseudoConsole:
    pid = 0

    def __init__(self):
        self.typed = []
        self.sizes = []

    def write(self, text):
        self.typed.append(text)

    def setwinsize(self, rows, columns):
        self.sizes.append((rows, columns))

    def isalive(self):
        return False


@pytest.fixture
def terminal():
    terminal_id = str(uuid.uuid4())
    terminals[terminal_id] = {'id': terminal_id, 'name': 'OpenCode · coder · project', 'pty': FakePseudoConsole(), 'seq': 3, 'ended': False,
                              'chunks': deque([(1, 'PS> '), (2, 'dir\r\n'), (3, 'file.txt\r\n')], maxlen=500), 'changed': threading.Condition()}
    yield terminals[terminal_id]
    terminals.pop(terminal_id, None)


def test_open_terminals_are_listed(llocal, terminal):
    assert llocal.get('/api/terminals').json() == [{'id': terminal['id'], 'name': 'OpenCode · coder · project', 'ended': False, 'waiting': False, 'holding': False, 'number': None, 'model': None, 'title': None, 'agent': None, 'folder': None,
                                                       'pending': None, 'asker': None, 'agentState': None, 'agentLooping': False, 'agentError': None, 'agentFeature': None,
                                                       'agentSeconds': None}]


def test_a_reconnecting_page_gets_what_it_missed_and_the_end(llocal, terminal):
    terminal['ended'] = True
    events = llocal.get(f"/api/terminals/{terminal['id']}/stream?since=1").events()
    assert events == [{'seq': 2, 'text': 'dir\r\n'}, {'seq': 3, 'text': 'file.txt\r\n'}, {'ended': True}]


def test_keystrokes_and_sizes_reach_the_terminal(llocal, terminal):
    llocal.post(f"/api/terminals/{terminal['id']}/input", {'text': 'exit\r'})
    llocal.post(f"/api/terminals/{terminal['id']}/resize", {'rows': '40', 'cols': '120'})
    assert terminal['pty'].typed == ['exit\r'] and terminal['pty'].sizes == [(40, 120)]


def test_a_closed_terminal_is_no_longer_listed(llocal, terminal):
    assert llocal.post(f"/api/terminals/{terminal['id']}/close").json() == {'ok': True}
    assert llocal.get('/api/terminals').json() == []


def test_saved_agent_sessions_are_listed_and_can_be_forgotten(llocal):
    write_json(AGENT_SESSIONS, [{'id': 'term-1', 'agent': 'opencode', 'model': 'coder', 'folder': 'C:\\projects\\shop', 'agentSession': 'ses_42',
                                   'title': 'Fix the checkout bug', 'updated': '2026-10-29T17:00'}])
    assert [saved['title'] for saved in llocal.get('/api/agent-sessions').json()] == ['Fix the checkout bug']
    assert llocal.post('/api/agent-sessions/forget', {'id': 'term-1'}).json() == {'ok': True}
    assert llocal.get('/api/agent-sessions').json() == []


def test_the_stop_button_ends_jobs_terminals_tool_servers_and_models_but_not_llocal(llocal, terminal, monkeypatch):
    import app.server
    from app.state import active_jobs
    calls = []
    def failing_mcp_stop():
        calls.append('mcp')
        raise RuntimeError('a tool server would not die')

    monkeypatch.setattr(app.server, 'stop_mcp_servers', failing_mcp_stop)
    monkeypatch.setattr(app.server, 'stop_swap', lambda: calls.append('stop swap'))
    monkeypatch.setattr(app.server, 'start_swap', lambda: calls.append('start swap'))
    monkeypatch.setattr(app.server, 'run_hidden', lambda command: calls.append(command[-1]))
    monkeypatch.setattr(app.server, 'stop_job', lambda job_id: calls.append(f'job {job_id}'))
    active_jobs['j1'] = {'jobId': 'j1', 'text': 'x', 'model': 'writer', 'kind': 'chat'}
    try:
        assert llocal.post('/api/shutdown').json() == {'ok': True}
    finally:
        active_jobs.pop('j1', None)
    assert calls[:1] == ['job j1'] and 'mcp' in calls and calls[-1] == 'start swap' and 'llama-server.exe' in calls
    assert llocal.get('/api/terminals').json() == []


def test_a_focus_request_is_handed_to_the_page_once(llocal, monkeypatch):
    import app.server
    monkeypatch.setattr(app.server, 'bring_window_to_front', lambda: None)
    assert llocal.post('/api/focus', {'session': 'abc', 'job': 'job-1'}).json() == {'ok': True}
    assert llocal.get('/api/focus').json() == {'session': 'abc', 'job': 'job-1'}
    assert llocal.get('/api/focus').json() == {}


def test_the_update_list_the_whole_update_and_looking_further_have_routes(llocal, monkeypatch):
    import app.server
    monkeypatch.setattr(app.server, 'available_updates', lambda: [{'name': 'llama-swap', 'current': 'v267', 'newest': 'v270', 'how': 'program'}])
    outcome = {'updated': ['llama-swap'], 'failed': {}, 'left': []}
    monkeypatch.setattr(app.server, 'update_everything', lambda: outcome)
    opened_with = []
    monkeypatch.setattr(app.server, 'open_terminal', lambda request: opened_with.append(request) or {'opened': True, 'id': 's1', 'name': 'Assistant · coder'})
    assert llocal.get('/api/updates').json()[0]['newest'] == 'v270'
    assert llocal.post('/api/updates/everything').json() == outcome
    assert llocal.post('/api/updates/look-further').json()['id'] == 's1'
    assert opened_with[0]['model'] == (app.server.widest_agent_model() or app.server.assistant_model()) and 'look-for-updates' in opened_with[0]['assistant']


@pytest.fixture
def agent_session(terminal):
    terminal['session'] = {'id': terminal['id'], 'model': 'coder', 'pending': None, 'sent': None}
    return terminal


def test_an_agents_request_reaches_llama_swap_with_the_sessions_model_and_streams_back(llocal, swap, agent_session):
    body = {'model': 'writer', 'stream': True, 'messages': [{'role': 'user', 'content': 'hi'}]}
    response = llocal.request('POST', f"/agent/{agent_session['id']}/v1/chat/completions", body)
    assert response.status == 200 and response.headers['content-type'] == 'text/event-stream'
    assert swap.requests[-1]['model'] == 'coder' and swap.requests[-1]['messages'] == body['messages']
    assert b'from coder' in response.body and response.body.rstrip().endswith(b'data: [DONE]')


def test_messages_of_the_same_role_in_a_row_reach_the_model_as_one_and_tool_results_stay_apart(llocal, swap, agent_session):
    call = {'id': 'call_1', 'type': 'function', 'function': {'name': 'read', 'arguments': '{}'}}
    body = {'model': 'coder', 'messages': [
        {'role': 'system', 'content': 'You are OpenCode.'}, {'role': 'system', 'content': 'The project is llocal.'},
        {'role': 'user', 'content': 'Write a title.'}, {'role': 'user', 'content': [{'type': 'text', 'text': 'Fix the bug.'}]},
        {'role': 'assistant', 'content': '', 'tool_calls': [call]},
        {'role': 'tool', 'tool_call_id': 'call_1', 'content': 'one'}, {'role': 'tool', 'tool_call_id': 'call_2', 'content': 'two'}]}
    llocal.request('POST', f"/agent/{agent_session['id']}/v1/chat/completions", body)
    assert swap.requests[-1]['messages'] == [
        {'role': 'system', 'content': 'You are OpenCode.\n\nThe project is llocal.'},
        {'role': 'user', 'content': [{'type': 'text', 'text': 'Write a title.'}, {'type': 'text', 'text': 'Fix the bug.'}]},
        {'role': 'assistant', 'content': '', 'tool_calls': [call]},
        {'role': 'tool', 'tool_call_id': 'call_1', 'content': 'one'}, {'role': 'tool', 'tool_call_id': 'call_2', 'content': 'two'}]


def test_an_error_from_llama_swap_reaches_the_agent_unchanged(llocal, swap, agent_session):
    swap.answer = lambda body: {'status': 400, 'message': 'the request exceeds the available context size'}
    response = llocal.request('POST', f"/agent/{agent_session['id']}/v1/chat/completions", {'model': 'coder', 'messages': []})
    assert response.status == 400 and b'exceeds the available context size' in response.body


def test_a_model_switch_is_asked_for_and_refused_through_the_terminal_route(llocal, agent_session, monkeypatch):
    import app.terminal
    monkeypatch.setattr(app.terminal, 'model_context', lambda model_id: {'coder': 32768, 'writer': 8192}.get(model_id))
    refused = llocal.post(f"/api/terminals/{agent_session['id']}/model", {'model': 'writer'})
    assert 'reads less at once' in refused.json()['error']
    monkeypatch.setattr(app.terminal, 'model_context', lambda model_id: None)
    assert llocal.post(f"/api/terminals/{agent_session['id']}/model", {'model': 'writer'}).json() == {'model': 'coder', 'pending': 'writer'}


def test_a_long_agent_answer_keeps_its_session_active_while_it_streams(llocal, swap, agent_session):
    import time
    from app.state import model_activity
    pause = swap.gate()
    swap.answer = lambda body: {'chunks': [{'content': 'thinking long '}, pause, {'content': 'done'}]}
    answered = threading.Thread(target=lambda: llocal.request('POST', f"/agent/{agent_session['id']}/v1/chat/completions", {'model': 'coder', 'messages': []}))
    answered.start()
    deadline = time.time() + 5
    while not swap.requests and time.time() < deadline:
        time.sleep(0.02)
    time.sleep(0.2)
    model_activity['coder'] = 0
    resumed = time.time()
    pause.set()
    answered.join(10)
    assert model_activity['coder'] >= resumed


def listed(llocal, terminal):
    return next(entry for entry in llocal.get('/api/terminals').json() if entry['id'] == terminal['id'])


def test_after_an_answer_with_a_tool_call_the_agent_runs_the_tool_and_after_one_without_it_is_the_users_turn(llocal, swap, agent_session):
    url = f"/agent/{agent_session['id']}/v1/chat/completions"
    assert listed(llocal, agent_session)['agentState'] is None
    swap.answer = lambda body: {'chunks': [{'content': 'Reading it.'}, {'tool_calls': [{'index': 0, 'id': 'call_1', 'function': {'name': 'read', 'arguments': '{}'}}]}]}
    llocal.request('POST', url, {'model': 'coder', 'stream': True, 'messages': []})
    assert listed(llocal, agent_session)['agentState'] == 'tool'
    swap.answer = lambda body: {'chunks': [{'content': 'Done, the bug is fixed.'}]}
    llocal.request('POST', url, {'model': 'coder', 'stream': True, 'messages': []})
    entry = listed(llocal, agent_session)
    assert entry['agentState'] == 'your turn' and 0 <= entry['agentSeconds'] < 5


def test_an_agent_sending_the_same_step_for_the_third_time_is_listed_as_repeating_itself(llocal, swap, agent_session):
    step = {'role': 'assistant', 'content': '', 'tool_calls': [{'id': 'call_1', 'type': 'function', 'function': {'name': 'read', 'arguments': '{"path": "a.py"}'}}]}
    result = {'role': 'tool', 'tool_call_id': 'call_1', 'content': 'no such file'}
    url = f"/agent/{agent_session['id']}/v1/chat/completions"
    llocal.request('POST', url, {'model': 'coder', 'messages': [{'role': 'user', 'content': 'fix it'}, step, result, step, result]})
    assert listed(llocal, agent_session)['agentLooping'] is False
    llocal.request('POST', url, {'model': 'coder', 'messages': [{'role': 'user', 'content': 'fix it'}, step, result, step, result, step, result]})
    assert listed(llocal, agent_session)['agentLooping'] is True


def test_a_request_the_model_refuses_is_listed_with_the_models_words(llocal, swap, agent_session):
    swap.answer = lambda body: {'status': 400, 'message': 'request (33209 tokens) exceeds the available context size (32768 tokens)'}
    llocal.request('POST', f"/agent/{agent_session['id']}/v1/chat/completions", {'model': 'coder', 'messages': []})
    entry = listed(llocal, agent_session)
    assert entry['agentState'] == 'refused' and entry['agentError'] == 'request (33209 tokens) exceeds the available context size (32768 tokens)'


def test_the_words_of_a_refusal_come_from_any_shape_of_error_answer():
    from app.server import refusal_words
    assert refusal_words(b'{"error": {"message": "too long", "type": "exceed_context_size_error"}}') == 'too long'
    assert refusal_words(b'{"error": "model not found"}') == 'model not found'
    assert refusal_words(b'"model not found"') == 'model not found'
    assert refusal_words(b'Bad Gateway') == 'Bad Gateway'
    assert refusal_words(b'{"detail": "no"}') == '{"detail": "no"}'


def test_an_agent_waiting_on_one_of_llocals_features_is_shown_so_and_not_noticed_as_a_long_tool(llocal, swap, agent_session, monkeypatch):
    import time
    from app.terminal import waiting_notices
    started = threading.Event()
    release = threading.Event()
    monkeypatch.setitem(app.features.FEATURES, 'slow', {'description': '', 'arguments': {}, 'required': [], 'run': lambda arguments, asker: started.set() or release.wait(10) or {}})
    swap.answer = lambda body: {'chunks': [{'tool_calls': [{'index': 0, 'id': 'call_1', 'function': {'name': 'slow', 'arguments': '{}'}}]}]}
    llocal.request('POST', f"/agent/{agent_session['id']}/v1/chat/completions", {'model': 'coder', 'stream': True, 'messages': []})
    calling = threading.Thread(target=lambda: llocal.post('/api/features/slow', {'arguments': {}, 'asker': agent_session['id']}))
    calling.start()
    started.wait(5)
    try:
        assert listed(llocal, agent_session)['agentFeature'] == 'slow'
        assert waiting_notices(now=time.time() + 600) == []
    finally:
        release.set()
        calling.join(10)
    assert listed(llocal, agent_session)['agentFeature'] is None


def test_interrupting_an_agent_types_the_keys_its_program_stops_its_work_with(llocal, agent_session, monkeypatch):
    import app.terminal
    monkeypatch.setattr(app.terminal, 'INTERRUPT_PAUSE', 0)
    agent_session['session']['family'] = 'opencode'
    llocal.post(f"/api/terminals/{agent_session['id']}/interrupt", {})
    assert agent_session['pty'].typed == ['\x1b', '\x1b']
    agent_session['pty'].typed.clear()
    agent_session['session']['family'] = 'claude'
    llocal.post(f"/api/terminals/{agent_session['id']}/interrupt", {})
    assert agent_session['pty'].typed == ['\x1b']
