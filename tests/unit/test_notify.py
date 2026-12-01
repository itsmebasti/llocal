"""Windows notifications: a finished job tells the user when llocal's window is not in front."""
import pytest

import app.notify
import app.queue
from app.notify import notify_done, show_toast
from app.queue import run_job
from app.state import current


@pytest.fixture
def toasts(monkeypatch):
    shown = []
    monkeypatch.setattr(app.notify, 'show_toast', lambda title, text, launch='': shown.append((title, text)))
    monkeypatch.setattr(app.notify, 'llocal_in_front', lambda: False)
    monkeypatch.setattr(app.notify, 'MIN_SECONDS', 0)
    current.remote = False
    yield shown
    current.remote = False


def test_a_finished_job_notifies_with_its_kind_and_text(toasts):
    run_job({'jobId': 'j1', 'text': 'draw a  cat\non the sofa', 'model': 'moss', 'kind': 'picture', 'output': 'png'}, lambda: None)
    run_job({'jobId': 'j2', 'text': 'what is MTP?', 'model': 'writer', 'kind': 'chat'}, lambda: None)
    assert toasts == [('Picture ready', 'draw a cat on the sofa'), ('Answer ready', 'what is MTP?')]


def test_videos_stories_and_downloads_have_their_own_words(toasts):
    notify_done({'kind': 'picture', 'output': 'mp4', 'text': 'waves'}, 30)
    notify_done({'kind': 'picture', 'output': 'story', 'text': 'a baker'}, 30)
    notify_done({'kind': 'download', 'text': 'qwen.gguf'}, 30)
    assert [title for title, text in toasts] == ['Video ready', 'Story ready', 'Download finished']


def test_nothing_when_llocal_is_in_front_the_job_came_from_the_phone_a_model_loads_or_an_upload_is_described(toasts, monkeypatch):
    notify_done({'kind': 'chat', 'text': 'hi'}, 30, remote=True)
    notify_done({'kind': 'load', 'text': 'writer'}, 30)
    notify_done({'kind': 'picture', 'output': 'png', 'pasted': True, 'text': 'pasted picture'}, 30)
    monkeypatch.setattr(app.notify, 'llocal_in_front', lambda: True)
    notify_done({'kind': 'chat', 'text': 'hi'}, 30)
    assert toasts == []


def test_a_stopped_job_does_not_notify(toasts):
    def stopped():
        raise RuntimeError('stopped')

    with pytest.raises(RuntimeError):
        run_job({'jobId': 'j3', 'text': 'hi', 'model': 'writer', 'kind': 'chat'}, stopped)
    assert toasts == []


def test_a_phone_request_marks_its_jobs_as_remote(toasts):
    current.remote = True
    run_job({'jobId': 'j4', 'text': 'hi', 'model': 'writer', 'kind': 'chat'}, lambda: None)
    assert toasts == []


def test_a_quick_job_stays_silent(toasts, monkeypatch):
    monkeypatch.setattr(app.notify, 'MIN_SECONDS', 8)
    notify_done({'kind': 'chat', 'text': 'hi'}, 3)
    notify_done({'kind': 'chat', 'text': 'a long one'}, 9)
    assert toasts == [('Answer ready', 'a long one')]


def test_the_notification_runs_llocals_toast_script_with_name_icon_and_shortcut_target(monkeypatch):
    started = []
    monkeypatch.setattr(app.notify.subprocess, 'Popen', lambda command, **options: started.append((command, options['env'])))
    show_toast('Answer ready', 'hello')
    command, environment = started[0]
    assert command[-1].endswith('notify.ps1') and environment['LLOCAL_TITLE'] == 'Answer ready' and environment['LLOCAL_TEXT'] == 'hello'
    assert environment['LLOCAL_LAUNCH'] == ''
    assert environment['LLOCAL_ICON_PNG'].endswith('icon.png') and environment['LLOCAL_ARGS'].endswith('llocal.py"')
    assert environment['LLOCAL_TARGET'].endswith('.exe')


def test_a_notification_links_to_its_session_and_prompt(toasts, monkeypatch):
    links = []
    monkeypatch.setattr(app.notify, 'show_toast', lambda title, text, launch='': links.append(launch))
    notify_done({'kind': 'chat', 'text': 'hi', 'session': 'abc', 'jobId': 'job-1'}, 30)
    assert links == ['llocal://open/abc/job-1']


def test_opening_a_link_asks_the_running_llocal_to_show_that_prompt(monkeypatch):
    sent = []
    monkeypatch.setattr(app.notify.urllib.request if hasattr(app.notify, 'urllib') else __import__('urllib.request').request, 'urlopen',
                        lambda request, timeout=0: sent.append((request.full_url, request.data)) or type('R', (), {'read': lambda self: b''})())
    app.notify.open_link('llocal://open/abc/job-1')
    assert sent[0][0].endswith('/api/focus') and sent[0][1] == b'{"session": "abc", "job": "job-1"}'
