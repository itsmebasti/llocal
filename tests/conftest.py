"""Loaded before any test imports the app: a fresh temp data folder and dead llocal and llama-swap ports, so no test, nor a process it starts, touches the real llocal."""
import os
import tempfile

os.environ['LLOCAL_REAL_LOCALAPPDATA'] = os.environ['LOCALAPPDATA']
os.environ['LOCALAPPDATA'] = tempfile.mkdtemp(prefix='llocal-test-')
os.environ['LLOCAL_SWAP_PORT'] = '8199'
os.environ['LLOCAL_PORT'] = '8198'


import pytest


@pytest.fixture(autouse=True, scope='session')
def a_test_api_key():
    """llocal's key comes from the user's environment; tests never read or write the real one."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv('LLOCAL_API_KEY', 'test-key')
        yield


@pytest.fixture(autouse=True, scope='session')
def no_windows_notifications():
    """Jobs in tests finish like real ones; they must not pop up notifications on the machine."""
    import app.notify
    real = app.notify.show_toast
    app.notify.show_toast = lambda title, text: None
    yield
    app.notify.show_toast = real
