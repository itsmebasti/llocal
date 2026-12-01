import pytest

import app.sessions
from app.chats import session
from app.state import current


@pytest.fixture
def restarts(monkeypatch):
    """llama-swap stands still: its stop, start and model loads are recorded instead of run."""
    calls = []
    monkeypatch.setattr(app.sessions, 'running_states', lambda: {'writer': 'ready'})
    monkeypatch.setattr(app.sessions, 'stop_swap', lambda: calls.append('stop llama-swap'))
    monkeypatch.setattr(app.sessions, 'start_swap', lambda: calls.append('start llama-swap'))
    monkeypatch.setattr(app.sessions, 'queue_load', lambda model_id: calls.append(f'load {model_id}'))
    return calls


def private(llocal, device, on=True):
    return llocal.post('/api/session', {'private': on}, device=device).json()


def test_a_private_session_belongs_to_the_device_that_started_it(llocal, restarts):
    assert private(llocal, 'phone') == {'private': True}
    assert llocal.get('/api/session', device='phone').json() == {'private': True}
    assert llocal.get('/api/session', device='pc').json() == {'private': False}
    private(llocal, 'phone', False)


def test_a_private_chat_is_seen_only_by_its_device_and_never_saved(llocal, restarts, tmp_path):
    private(llocal, 'phone')
    body, _ = llocal.chat('a unshared question', device='phone')
    assert [chat['id'] for chat in llocal.get('/api/chats', device='phone').json()] == [body['session']]
    assert llocal.get('/api/chats', device='pc').json() == []
    assert list((tmp_path / 'chats').glob('*.json')) == []
    private(llocal, 'phone', False)


def test_ending_a_private_session_wipes_its_chats(llocal, restarts):
    private(llocal, 'phone')
    llocal.chat('a unshared question', device='phone')
    private(llocal, 'phone', False)
    private(llocal, 'phone')
    assert llocal.get('/api/chats', device='phone').json() == []
    private(llocal, 'phone', False)


def test_private_prompts_stay_out_of_the_history(llocal, restarts):
    llocal.post('/api/history', {'mode': 'chat', 'text': 'shared prompt'}, device='pc')
    private(llocal, 'phone')
    llocal.post('/api/history', {'mode': 'chat', 'text': 'private prompt'}, device='phone')
    assert llocal.get('/api/history', device='phone').json() == {'chat': [], 'picture': []}
    private(llocal, 'phone', False)
    assert llocal.get('/api/history', device='pc').json()['chat'] == ['shared prompt']


def test_the_models_restart_when_the_last_private_session_ends(llocal, restarts):
    private(llocal, 'phone')
    private(llocal, 'pc')
    private(llocal, 'phone', False)
    assert restarts == []
    private(llocal, 'pc', False)
    assert restarts == ['stop llama-swap', 'start llama-swap', 'load writer']


def test_a_request_without_a_device_cookie_is_not_private_for_a_private_device(llocal, restarts):
    private(llocal, 'phone')
    assert llocal.get('/api/session').json() == {'private': False}
    private(llocal, 'phone', False)


def save_picture(name, device=None):
    current.device = device
    session['pictures'].save(name, b'\x89PNG data', {'format': 'png', 'caption': name, 'editedFrom': None})
    current.__dict__.clear()


def test_a_shared_picture_may_be_cached(llocal):
    save_picture('2026-10-28 10-00-00 fox')
    response = llocal.get('/pictures/2026-10-28%2010-00-00%20fox.png')
    assert response.status == 200 and response.body == b'\x89PNG data' and 'max-age' in response.headers['cache-control']


def test_a_private_picture_is_never_cached(llocal, restarts):
    private(llocal, 'phone')
    save_picture('unshared fox', 'phone')
    response = llocal.get('/pictures/unshared%20fox.png', device='phone')
    other_device = llocal.get('/pictures/unshared%20fox.png', device='pc')
    private(llocal, 'phone', False)
    assert response.status == 200 and response.headers['cache-control'] == 'no-store'
    assert other_device.status == 404



def test_the_status_tells_any_caller_whether_some_window_is_private_without_showing_it(llocal, restarts):
    assert llocal.get('/api/status').json() == {'private': False, 'jobs': 0, 'agentSessions': 0}
    llocal.request('POST', '/api/session', {'private': True}, device='pc', window='left')
    assert llocal.get('/api/status').json() == {'private': True, 'jobs': 0, 'agentSessions': 0}
    assert llocal.get('/api/session').json() == {'private': False}
    llocal.request('POST', '/api/session', {'private': False}, device='pc', window='left')


def test_a_private_session_belongs_to_the_window_not_the_device(llocal, restarts):
    llocal.request('POST', '/api/session', {'private': True}, device='pc', window='left')
    assert llocal.request('GET', '/api/session', device='pc', window='left').json() == {'private': True}
    assert llocal.request('GET', '/api/session', device='pc', window='right').json() == {'private': False}
    body = llocal.chat_body('only in the left window', None, 'writer', False)
    llocal.request('POST', '/api/chat', body, device='pc', window='left').events()
    assert [chat['id'] for chat in llocal.request('GET', '/api/chats', device='pc', window='left').json()] == [body['session']]
    assert llocal.request('GET', '/api/chats', device='pc', window='right').json() == []
    llocal.request('POST', '/api/session', {'private': False}, device='pc', window='left')


def test_another_windows_private_job_shows_as_a_private_block_that_can_still_be_stopped(llocal, restarts, swap):
    import threading
    import time
    from app.state import active_jobs
    llocal.request('POST', '/api/session', {'private': True}, device='pc', window='left')
    hold = threading.Event()
    swap.answer = lambda body: {'chunks': [hold, {'content': 'never'}]}
    body = {**llocal.chat_body('my unshared plan', None, 'writer', False), 'jobId': 'job-unshared'}
    asking = threading.Thread(target=lambda: llocal.request('POST', '/api/chat', body, device='pc', window='left').events())
    asking.start()
    deadline = time.time() + 5
    while 'job-unshared' not in active_jobs and time.time() < deadline:
        time.sleep(0.02)
    time.sleep(0.3)
    seen_by_right = llocal.request('GET', '/api/jobs', device='pc', window='right').json()
    seen_by_left = llocal.request('GET', '/api/jobs', device='pc', window='left').json()
    assert seen_by_right == [{**seen_by_left[0], 'text': 'private', 'session': None, 'stage': None, 'private': True}]
    assert seen_by_left[0]['text'] == 'my unshared plan' and seen_by_left[0]['private'] is False
    llocal.request('POST', '/api/jobs/stop', {'jobId': 'job-unshared'}, device='pc', window='right')
    asking.join(6)
    hold.set()
    assert not asking.is_alive()
    llocal.request('POST', '/api/session', {'private': False}, device='pc', window='left')


def test_another_windows_private_picture_job_shows_no_previews_or_picture_names_and_its_previews_are_refused(llocal):
    from app.state import active_jobs, job_previews
    job = {'jobId': '5ec2e7a0-0000-4000-8000-000000000001', 'text': 'a unshared picture', 'session': 'unshared-chat', 'model': 'moss', 'kind': 'picture', 'started': 1.0,
           'private': 'left', 'stage': 'drawing 1 of 2', 'previews': 1, 'drawn': ['unshared.png'], 'request': 'a unshared picture', 'progress': 0.5}
    active_jobs['5ec2e7a0-0000-4000-8000-000000000001'] = job
    job_previews['5ec2e7a0-0000-4000-8000-000000000001'] = [b'PNG of the unshared picture']
    try:
        seen_by_phone = llocal.request('GET', '/api/jobs', device='phone', window='phone').json()
        assert seen_by_phone == [{'jobId': '5ec2e7a0-0000-4000-8000-000000000001', 'model': 'moss', 'kind': 'picture', 'started': 1.0, 'progress': 0.5, 'state': 'waiting',
                                  'text': 'private', 'session': None, 'stage': None, 'private': True}]
        assert llocal.request('GET', '/api/jobs/5ec2e7a0-0000-4000-8000-000000000001/preview/0', device='phone', window='phone').status == 404
        assert llocal.request('GET', '/api/jobs/5ec2e7a0-0000-4000-8000-000000000001/preview/0', device='pc', window='left').body == b'PNG of the unshared picture'
    finally:
        active_jobs.pop('5ec2e7a0-0000-4000-8000-000000000001')
        job_previews.pop('5ec2e7a0-0000-4000-8000-000000000001')


def test_while_a_window_is_private_other_windows_see_a_note_instead_of_the_console(llocal, restarts):
    from app.console import add_console_line
    add_console_line('[llocal] drawing a unshared picture')
    llocal.request('POST', '/api/session', {'private': True}, device='pc', window='left')
    try:
        hidden = llocal.request('GET', '/api/console?version=0&known=0', device='phone', window='phone').json()
        assert hidden['total'] == 0 and len(hidden['lines']) == 1 and 'unshared' not in hidden['lines'][0] and 'private session' in hidden['lines'][0]
        seen = llocal.request('GET', '/api/console?version=0&known=0', device='pc', window='left').json()
        assert any('unshared' in line for line in seen['lines'])
    finally:
        llocal.request('POST', '/api/session', {'private': False}, device='pc', window='left')
