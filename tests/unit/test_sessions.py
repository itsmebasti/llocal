import uuid

import pytest

import app.sessions
from app.chats import add_to_history, change_chat, read_history, session
from app.console import add_console_line
from app.sessions import set_private
from app.state import console, current, private_sessions


@pytest.fixture
def restarts(monkeypatch, data_folders):
    """llama-swap stands still: its stop, start and model loads are recorded instead of run."""
    calls = []
    monkeypatch.setattr(app.sessions, 'running_states', lambda: {'writer': 'ready'})
    monkeypatch.setattr(app.sessions, 'stop_swap', lambda: calls.append('stop llama-swap'))
    monkeypatch.setattr(app.sessions, 'start_swap', lambda: calls.append('start llama-swap'))
    monkeypatch.setattr(app.sessions, 'queue_load', lambda model_id: calls.append(f'load {model_id}'))
    return calls


def on(device):
    current.device = device


def test_a_private_device_gets_its_own_memory_stores(restarts):
    on('phone')
    set_private(True)
    chat_id = str(uuid.uuid4())
    change_chat(chat_id, lambda messages: messages.append({'role': 'user', 'content': 'private'}), 'private')
    session['pictures'].save('unshared', b'png', {'format': 'png'})
    assert session['private'] and session['chats'].exists(chat_id)
    on('pc')
    assert not session['private'] and not session['chats'].exists(chat_id) and session['pictures'].names() == []
    on('phone')
    set_private(False)


def test_nothing_private_reaches_the_disk(restarts, data_folders):
    on('phone')
    set_private(True)
    change_chat(str(uuid.uuid4()), lambda messages: messages.append({'role': 'user', 'content': 'private'}), 'private')
    session['pictures'].save('unshared', b'png', {'format': 'png'})
    add_to_history('chat', 'private prompt')
    set_private(False)
    assert not any(data_folders.rglob('*.json')) and read_history()['chat'] == []


def test_ending_a_private_session_wipes_its_chats(restarts):
    on('phone')
    set_private(True)
    chat_id = str(uuid.uuid4())
    change_chat(chat_id, lambda messages: messages.append({'role': 'user', 'content': 'private'}), 'private')
    set_private(False)
    set_private(True)
    assert not session['chats'].exists(chat_id)
    set_private(False)


def test_switching_private_on_twice_keeps_the_session(restarts):
    on('phone')
    set_private(True)
    session['pictures'].save('kept', b'png', {'format': 'png'})
    set_private(True)
    assert session['pictures'].names() == ['kept']
    set_private(False)


def test_the_model_servers_restart_only_when_the_last_private_session_ends(restarts):
    on('phone')
    set_private(True)
    on('pc')
    set_private(True)
    set_private(False)
    assert restarts == [] and 'phone' in private_sessions
    on('phone')
    set_private(False)
    assert restarts == ['stop llama-swap', 'start llama-swap', 'load writer']


def test_the_console_is_wiped_when_the_last_private_session_ends(restarts):
    on('phone')
    set_private(True)
    add_console_line('private answer')
    set_private(False)
    assert list(console['lines']) == [] and console['total'] == 0


def test_a_device_that_is_not_private_ending_privacy_changes_nothing(restarts):
    on('pc')
    set_private(False)
    assert restarts == [] and private_sessions == {}
