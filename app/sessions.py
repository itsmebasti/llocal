from .state import console, console_lock, current, private_sessions
from .pictures import SessionPictures
from .chats import SessionChats, SessionDocuments
from .models import queue_load, running_states, start_swap, stop_swap


def set_private(private):
    device = current.device
    if private == (device in private_sessions):
        return
    if private:
        private_sessions[device] = {'pictures': SessionPictures(), 'chats': SessionChats(), 'documents': SessionDocuments()}
        return
    private_sessions.pop(device)
    if not private_sessions:
        forget_private_session()


def forget_private_session():
    with console_lock:
        console['lines'].clear()
        console['rewrites'].clear()
        console['total'] = 0
        console['version'] += 1
    running = list(running_states())
    # Note: a fresh llama-swap also drops its in-memory log history and metrics, and every model server starts empty.
    stop_swap()
    start_swap()
    for model_id in running:
        queue_load(model_id)
