import json
import threading
import urllib.request

from .config import default_models, PORT
from .chats import DiskChats, unanswered_prompts
from .console import add_console_line
from .state import ASSISTANT_CHAT


def resume_unanswered():
    """Prompts a closed llocal left unanswered go back into the queue, through the same routes the page uses; each one is awaited."""
    threading.Thread(target=resume_all, daemon=True).start()


def resume_all():
    for found in unanswered_prompts(DiskChats().all()):
        message = found['message']
        try:
            if message.get('job'):
                send('/api/picture', {**message['job'], 'session': found['session'], 'resume': True})
            else:
                model_id = default_models()['assistant'] if message.get('model') == ASSISTANT_CHAT else message['model']
                if model_id:
                    send('/api/chat', {'session': found['session'], 'id': model_id, 'jobId': message['jobId'], 'text': message['content'], 'tools': True, 'resume': True})
        except Exception as error:
            add_console_line(f"[llocal] could not resume \"{message.get('content', '')[:60]}\": {error}")


def send(path, body):
    add_console_line(f"[llocal] resuming \"{body.get('text', '')[:60]}\" from before the last close")
    request = urllib.request.Request(f'http://127.0.0.1:{PORT}{path}', json.dumps(body).encode(), {'Content-Type': 'application/json'})
    with urllib.request.urlopen(request, timeout=24 * 3600) as response:
        for _ in response:
            pass
