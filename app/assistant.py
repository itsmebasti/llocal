from datetime import datetime
import json

from .config import ASSISTANT_INSTRUCTIONS, HERE, SWAP, configured_models, default_models, listed_agents
from .assistant_work import apply_assistant_work, discard_assistant_work
from .chats import change_chat, chat_text, session, user_chats
from .models import model_statuses
from .state import ASSISTANT_CHAT
from .terminal import open_terminal


def assistant_model():
    return default_models()['assistant']


def assistant_tool(name, description, properties=None, required=()):
    return {'type': 'function', 'function': {'name': name, 'description': description,
                                             'parameters': {'type': 'object', 'properties': properties or {}, 'required': list(required)}}}


ASSISTANT_TOOLS = [
    assistant_tool('open_chat', 'Open one chat.', {'chat_id': {'type': 'string'}}, ['chat_id']),
    assistant_tool('show_chats', 'Show the user chats to pick from, as cards they can tap: the ids of the chats about exactly what they look for, best match first; leave out chats that are only related.',
                   {'chat_ids': {'type': 'array', 'items': {'type': 'string'}}}, ['chat_ids']),
    assistant_tool('new_chat', 'Start a new chat with a model; optionally put a first prompt into the input for the user to send.',
                   {'model_id': {'type': 'string'}, 'prompt': {'type': 'string'}}, ['model_id']),
    assistant_tool('pick_model', 'Pick the model the next prompt goes to, in the open chat.', {'model_id': {'type': 'string'}}, ['model_id']),
    assistant_tool('open_panel', 'Open a panel for the user to look at: settings (what is installed) or phone (phone access link). To change anything, use start_assistant_session.',
                   {'panel': {'type': 'string', 'enum': ['settings', 'phone']}}, ['panel']),
    assistant_tool('set_picture_options', 'Set the picture options under the input.', {
        'output': {'type': 'string', 'enum': ['picture', 'video', 'gif', 'story']},
        'count': {'type': 'integer', 'description': 'pictures at once (1, 2, 4) or story scenes (3, 4, 6)'},
        'shape': {'type': 'string', 'enum': ['square', 'landscape', 'portrait']},
        'prompt_help': {'type': 'string', 'enum': ['exact', 'details', 'creative']},
        'picture_model': {'type': 'string', 'enum': ['moss', 'moss-fast', 'qwen', 'qwen-full'], 'description': 'moss: detailed, slower; moss-fast: quick, simpler; qwen: exact changes and lettering; qwen-full: Qwen-Image in full steps, slower than qwen'}}),
    assistant_tool('start_assistant_session', 'Open a terminal session in which you add, change, remove or download models, coding agents and MCP tool servers together with the user. '
                   'Pass the request in the user\'s own words; the user talks on in the terminal and agrees there before anything is applied. '
                   'Say in one line that you open a session for it; it opens in the background and the user goes there from the card under your answer.', {'request': {'type': 'string'}}, ['request']),
    assistant_tool('offer_feature', 'When the user asks llocal to do something none of your tools can do but new code in llocal could (like closing the app or '
                   'changing its colors): describe that missing feature in one English sentence. It only shows the offer with a button; the user decides there, so call it '
                   'instead of asking whether they want it.',
                   {'feature': {'type': 'string'}}, ['feature']),
    assistant_tool('start_private_session', 'Start a private session: nothing is saved until it ends. Only when the user asks for it.'),
    assistant_tool('update_everything', 'Update everything llocal runs on at once: llama.cpp, llama-swap, the tool servers, ComfyUI, Strata and Kinetograph. '
                   'Every model stops while it runs; the result shows under your answer. Whenever the user asks to update, in any words.'),
    assistant_tool('start_session', 'Open a coding agent (OpenCode or Claude Code) in a terminal inside llocal with a model, in a project folder; without a folder the user picks one. '
                   'Say in one line that you open it; it opens in the background and the user goes there from the card under your answer.',
                   {'agent_id': {'type': 'string'}, 'model_id': {'type': 'string'}, 'folder': {'type': 'string', 'description': 'full path on the PC'}}, ['agent_id', 'model_id']),
]


def assistant_system_prompt():
    statuses = model_statuses()
    return ASSISTANT_INSTRUCTIONS.format(today=datetime.now().strftime('%A, %d %B %Y'), wiki=(HERE / 'WIKI.md').read_text(encoding='utf-8'),
                                         models=assistant_models_text(statuses), agents=assistant_agents_text(), chats=assistant_chats_text(),
                                         live=assistant_live_text(statuses))


def assistant_models_text(statuses):
    return (f'Other programs on this PC reach every model through llama-swap at {SWAP}/v1 (OpenAI-compatible), with the model id as the model name '
            'and the key from the environment variable LLOCAL_API_KEY as "Authorization: Bearer"; '
            'llama-swap loads the model. The port after each model is its own server, which answers only while that model runs.\n'
            + '\n'.join(f"- id {model['id']}: {model['name']} ({model['kind']}, port {model['port']}). {model['note']} Tags: {', '.join(model['badges'])}." for model in statuses))


def assistant_actions(calls):
    """The assistant's tool calls as actions; an agent named by its display name ("OpenCode") becomes its id."""
    actions = [{'name': call['function']['name'], 'arguments': json.loads(call['function']['arguments'] or '{}')} for call in calls]
    agents = listed_agents()
    by_name = {agent['name'].lower(): agent_id for agent_id, agent in agents.items()}
    for action in actions:
        named = str(action['arguments'].get('agent_id', ''))
        if action['name'] == 'start_session' and named not in agents:
            action['arguments']['agent_id'] = by_name.get(named.lower(), named)
    return actions


def open_sessions(actions):
    """Sessions the assistant asks for open in the background; the action keeps the session's id for the card under the answer. A coding agent
    without a folder, or with an agent or model that does not exist, stays a card the user starts it from."""
    model_ids = {model['id'] for model in configured_models()}
    for action in actions:
        values = action['arguments']
        if action['name'] == 'start_assistant_session':
            values['session'] = open_terminal({'assistant': values['request'], 'model': assistant_model()})['id']
        elif action['name'] == 'start_session' and values.get('folder') and values['agent_id'] in listed_agents() and values['model_id'] in model_ids:
            opened = open_terminal({'agent': values['agent_id'], 'model': values['model_id'], 'folder': values['folder']})
            values['session' if opened.get('id') else 'error'] = opened.get('id') or opened.get('error')
    return actions


def decide_prepared_change(job_id, apply):
    """The user's Apply or Drop under a change the assistant prepared; the answer keeps the outcome, so the buttons do not come back."""
    result = apply_assistant_work() if apply else {'changes': [], 'dropped': discard_assistant_work() is None}

    def record(messages):
        answer = next(message for message in messages if message.get('jobId') == job_id and message['role'] == 'assistant')
        for action in answer['actions']:
            if action['name'] == 'prepared_change':
                action['arguments']['outcome'] = 'applied' if apply else 'dropped'

    change_chat(ASSISTANT_CHAT, record)
    return result


def assistant_agents_text():
    return '\n'.join(f"- id {agent_id}: {agent['name']}" for agent_id, agent in listed_agents().items())


def assistant_live_text(statuses):
    lines = []
    for model in statuses:
        used = model['memory']
        memory_text = f", uses {used['gpu'] / 1024:.1f} GB GPU and {used['ram'] / 1024:.1f} GB RAM" if used else ''
        speed_text = f", writes {model['speed']['write']} tokens/s" if (model['speed'] or {}).get('write') else ''
        lines.append(f"- {model['id']}: {model['status']}{speed_text}{memory_text}")
    return '\n'.join(lines)


def assistant_chats_text():
    existing = set(session['pictures'].names())
    return '\n'.join(f"- id {chat['id']} (#{chat.get('number', '?')}, {chat['updated'][:10]}): {' | '.join(chat_text(chat, existing).split(chr(10)))[:300]}"
                     for chat in user_chats()[:80])
