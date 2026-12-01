from collections import deque
import threading

from .config import MEMORY, SPEEDS, read_json


swap = {}
window_state = {'fullscreen': False}
cancelled = set()
active_jobs = {}
job_queue = []
queue_state = {'running': None, 'riders': set()}
queue_turn = threading.Condition()
console = {'lines': deque(maxlen=2000), 'version': 0, 'total': 0, 'rewrites': []}
console_lock = threading.Lock()
history_lock = threading.Lock()
speeds = read_json(SPEEDS, {})
external = {'model': None, 'since': None, 'seen': 0}
model_activity = {}
memory = read_json(MEMORY, {})
sensor_state = {'read': 0, 'values': {}, 'asus': None, 'processor': None, 'graphics': None, 'sources': None}
sensor_lock = threading.Lock()
swap_inputs = {'stamp': None}
terminals = {}
mcp_servers = {}
mcp_lock = threading.Lock()
access = {'stamp': None, 'code': None}
phone = {}
job_previews = {}
interrupters = []
ASSISTANT_CHAT = 'assistant'
chat_lock = threading.Lock()
private_sessions = {}
current = threading.local()
