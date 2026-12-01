from datetime import datetime
import json
import re
import uuid

from .config import APP_DATA, CHATS, DOCUMENTS, HISTORY, image_model, read_json, read_settings, write_settings
from .documents import document_index_turn, document_text_turn
from .state import ASSISTANT_CHAT, chat_lock, current, history_lock, private_sessions
from .pictures import DiskPictures


def read_history():
    return read_json(HISTORY, {'chat': [], 'picture': []})


def add_to_history(mode, text):
    if session['private']:
        return
    with history_lock:
        history = read_history()
        entries = [entry for entry in history[mode] if entry != text] + [text]
        history[mode] = entries[-200:]
        APP_DATA.mkdir(parents=True, exist_ok=True)
        HISTORY.write_text(json.dumps(history, indent=2, ensure_ascii=False), encoding='utf-8')


class DiskChats:
    def all(self):
        CHATS.mkdir(parents=True, exist_ok=True)
        chats = [json.loads(path.read_text(encoding='utf-8')) for path in CHATS.glob('*.json')]
        return sorted(chats, key=lambda chat: chat['updated'], reverse=True)

    def get(self, chat_id):
        return json.loads((CHATS / f'{chat_id}.json').read_text(encoding='utf-8'))

    def exists(self, chat_id):
        return (CHATS / f'{chat_id}.json').exists()

    def save(self, chat):
        CHATS.mkdir(parents=True, exist_ok=True)
        unfinished = CHATS / f"{chat['id']}.json.tmp"
        unfinished.write_text(json.dumps(chat, ensure_ascii=False, indent=1), encoding='utf-8')
        unfinished.replace(CHATS / f"{chat['id']}.json")

    def remove(self, chat_id):
        (CHATS / f'{chat_id}.json').unlink()


class DiskDocuments:
    def all(self):
        DOCUMENTS.mkdir(parents=True, exist_ok=True)
        return [json.loads(path.read_text(encoding='utf-8')) for path in DOCUMENTS.glob('*.json')]

    def get(self, document_id):
        return json.loads((DOCUMENTS / f'{document_id}.json').read_text(encoding='utf-8'))

    def exists(self, document_id):
        return (DOCUMENTS / f'{document_id}.json').exists()

    def save(self, document):
        DOCUMENTS.mkdir(parents=True, exist_ok=True)
        (DOCUMENTS / f"{document['id']}.json").write_text(json.dumps(document, ensure_ascii=False, indent=1), encoding='utf-8')

    def remove(self, document_id):
        (DOCUMENTS / f'{document_id}.json').unlink(missing_ok=True)


class SessionDocuments:
    def __init__(self):
        self.documents = {}

    def all(self):
        return list(self.documents.values())

    def get(self, document_id):
        return self.documents[document_id]

    def exists(self, document_id):
        return document_id in self.documents

    def save(self, document):
        self.documents[document['id']] = document

    def remove(self, document_id):
        self.documents.pop(document_id, None)


class SessionChats:
    def __init__(self):
        self.chats = {}

    def all(self):
        return sorted(self.chats.values(), key=lambda chat: chat['updated'], reverse=True)

    def get(self, chat_id):
        return self.chats[chat_id]

    def exists(self, chat_id):
        return chat_id in self.chats

    def save(self, chat):
        self.chats[chat['id']] = chat

    def remove(self, chat_id):
        del self.chats[chat_id]


def chat_summary(chat):
    models = sorted({message['model'] for message in chat['messages'] if message.get('model')})
    pictures = [name for message in chat['messages'] for name in message.get('pictures', [])]
    return {'id': chat['id'], 'number': chat.get('number'), 'title': chat['title'], 'updated': chat['updated'], 'models': models,
            'messages': len(chat['messages']), 'pictures': len(pictures), 'cover': pictures[-1] if pictures else None}


def save_chat(chat):
    if chat['id'] != ASSISTANT_CHAT and not re.fullmatch(r'[0-9a-f-]{36}', chat['id']):
        raise ValueError('bad chat id')
    if chat['id'] != ASSISTANT_CHAT and not chat.get('number'):
        chat = {**chat, 'number': next_session_number()}
    # Note: milliseconds, since the page marks a session seen by this value and an answer can land within the same second.
    session['chats'].save({**chat, 'updated': datetime.now().isoformat(timespec='milliseconds')})


private_numbers = {'next': None}


def next_session_number():
    """Sessions count up from #1 across chats and agent sessions; a private session counts on in memory and writes nothing."""
    settings = read_settings()
    if session['private']:
        private_numbers['next'] = (private_numbers['next'] or settings.get('sessionCounter', 0)) + 1
        return private_numbers['next']
    number = settings.get('sessionCounter', 0) + 1
    write_settings({**settings, 'sessionCounter': number})
    return number


def number_unnumbered_chats():
    """Chats from before the numbers get theirs once, oldest first, so the numbers follow the order they were made in."""
    store = DiskChats()
    for chat in sorted((chat for chat in store.all() if chat['id'] != ASSISTANT_CHAT and not chat.get('number')), key=lambda chat: chat['updated']):
        store.save({**chat, 'number': next_session_number()})


def unanswered_prompts(chats):
    """The prompts after a chat's last answer, picture or error — what a closed llocal left in its queue."""
    found = []
    for chat in chats:
        messages = chat['messages']
        last_reply = max((index for index, message in enumerate(messages) if message['role'] != 'user'), default=-1)
        for message in messages[last_reply + 1:]:
            if 'document' in message:
                continue
            if message.get('jobId') or (message.get('job') or {}).get('jobId'):
                found.append({'session': chat['id'], 'message': message})
    return found


def chat_text(chat, existing=None):
    store = session['pictures']
    existing = set(store.names()) if existing is None else existing
    captions = [store.info(name)['caption'] for message in chat['messages'] for name in message.get('pictures', []) if name in existing]
    return '\n'.join([chat['title'], *(message.get('content') or '' for message in chat['messages']), *captions])


def user_chats():
    return [chat for chat in session['chats'].all() if chat['id'] != ASSISTANT_CHAT]


def change_chat(chat_id, change, new_title=None):
    with chat_lock:
        chats = session['chats']
        if not chats.exists(chat_id) and new_title is None:
            return
        chat = chats.get(chat_id) if chats.exists(chat_id) else {'id': chat_id, 'title': new_title[:80], 'messages': []}
        before = {id(message) for message in chat['messages']}
        change(chat['messages'])
        now = datetime.now().isoformat(timespec='seconds')
        for message in chat['messages']:
            if id(message) not in before:
                message.setdefault('time', now)
        save_chat(chat)


def delete_chat(chat_id):
    with chat_lock:
        if not session['chats'].exists(chat_id):
            return
        chat = session['chats'].get(chat_id)
        names = {name for message in chat['messages'] for name in message.get('pictures', [])}
        for name in names & set(session['pictures'].names()):
            delete_picture(name)
        for document_id in {message['document'] for message in chat['messages'] if message.get('document')}:
            session['documents'].remove(document_id)
        session['chats'].remove(chat_id)


def prompt_index(messages, job_id):
    return next(index for index, message in enumerate(messages)
                if message['role'] == 'user' and (message.get('jobId') or (message.get('job') or {}).get('jobId')) == job_id)


def without_round(reply):
    return {key: value for key, value in reply.items() if key != 'round'}


def insert_after_prompt(messages, job_id, answer):
    messages.insert(prompt_index(messages, job_id) + 1, answer)


def with_system(messages, text):
    if messages and messages[0]['role'] == 'system':
        return [{'role': 'system', 'content': f"{text}\n\n{messages[0]['content']}"}, *messages[1:]]
    return [{'role': 'system', 'content': text}, *messages]


def text_model_messages(messages):
    compacted = next((index for index in range(len(messages) - 1, -1, -1) if messages[index]['role'] == 'summary'), None)
    earlier = [] if compacted is None else [{'role': 'system', 'content': f"Earlier in this chat, compacted into notes:\n{messages[compacted]['content']}"}]
    documents = session['documents']
    # Note: a document read whole stays in the context after compaction; the notes could not carry its text.
    earlier += [{'role': 'user', 'content': document_text_turn(documents.get(message['document']))} for message in messages[:compacted or 0]
                if message.get('document') and message['role'] == 'user' and documents.exists(message['document']) and documents.get(message['document']).get('whole')]
    messages = messages if compacted is None else messages[compacted + 1:]
    image_id = (image_model() or {}).get('id')
    store = session['pictures']
    existing = set(store.names())
    caption = lambda name: store.info(name)['caption'] if name in existing else '(deleted since)'
    turns = []
    notes = ''
    for message in messages:
        if message.get('document') and message['role'] == 'user':
            document = documents.get(message['document']) if documents.exists(message['document']) else None
            turn = {'role': 'user', 'content': (document_text_turn(document) if document.get('whole') else document_index_turn(document)) if document
                    else f"(I uploaded the document {message['content']}; it has been deleted since.)"}
        elif message.get('job'):
            turn = {'role': 'user', 'content': f"(I asked the picture model: {message['content']})"}
        elif 'pictures' in message:
            made = '\n'.join(f'- {caption(name)}' for name in message['pictures'])
            turn = {'role': 'assistant', 'content': f'(The picture model made:\n{made})'}
        elif 'error' in message:
            failed = 'The picture model' if message.get('model') == image_id else 'The model'
            turn = {'role': 'assistant', 'content': f"({failed} failed: {message['error']})"}
        elif message.get('selection'):
            selected = '\n'.join(f'picture {index + 1}: {caption(name)}' for index, name in enumerate(message['selection']))
            turn = {'role': 'user', 'content': f"Pictures I selected:\n{selected}\n\n{message['content']}"}
        elif message['role'] == 'assistant':
            notes += ''.join(f"\n[You did: {action['name']} {json.dumps(action['arguments'])}]" for action in message.get('actions', []))
            turn = {'role': 'assistant', 'content': message['content']}
        else:
            turn = {'role': 'user', 'content': f'{notes.strip()}\n\n{message["content"]}' if notes else message['content']}
            notes = ''
        # Note: chat templates like Gemma's reject two turns of the same role in a row, which a failed answer or a picture step can leave.
        if turns and turns[-1]['role'] == turn['role']:
            turns[-1] = {**turns[-1], 'content': f"{turns[-1]['content']}\n\n{turn['content']}"}
        else:
            turns.append(turn)
    return earlier + turns


def migrate_pictures_into_sessions():
    store = DiskPictures()
    chats = DiskChats().all()
    used = {name for chat in chats for message in chat['messages'] for name in message.get('pictures', [])}
    infos = {name: store.info(name) for name in reversed(store.names()) if name not in used}
    parent = lambda info: info.get('variantOf') or info.get('editedFrom')
    root = lambda name: root(parent(infos[name])) if parent(infos[name]) in infos else name
    groups = {}
    for name in infos:
        groups.setdefault(root(name), []).append(name)
    for names in groups.values():
        messages = []
        for name in names:
            info = infos[name]
            last = messages[-1]['pictures'] if messages else []
            joins_last = info.get('variantOf') in last or (info.get('story', 1) > 1 and info.get('editedFrom') == (last or [None])[-1])
            if joins_last:
                last.append(name)
                continue
            job = {'text': info['request'], 'edit': info.get('editedFrom'), 'output': 'story' if info.get('story') else info['format'],
                   'promptHelp': info.get('promptHelp'), 'pictureModel': info.get('pictureModel'), 'steps': info.get('steps'), 'cfg': info.get('cfg'), 'sampler': info.get('sampler'), 'cache': info.get('cache'), 'changeStrength': info.get('changeStrength'), 'width': info['width'], 'height': info['height'],
                   'references': info.get('references'), 'clipSeconds': info.get('clipSeconds'), 'fps': info.get('fps'),
                   'pasted': info['request'] == 'pasted picture' and not info.get('editedFrom')}
            messages += [{'role': 'user', 'content': info['request'], 'job': job},
                         {'role': 'assistant', 'model': image_model()['id'], 'jobId': None, 'pictures': [name]}]
        first, newest = infos[names[0]], infos[names[-1]]
        DiskChats().save({'id': str(uuid.uuid4()), 'title': first['request'][:80], 'messages': messages, 'updated': newest['created']})


shared = {}


class Session:
    """What the request being handled sees: its device's private session while one runs, the shared stores otherwise."""

    def __getitem__(self, key):
        store = private_sessions.get(getattr(current, 'device', None))
        if key == 'private':
            return store is not None
        if not shared:
            shared.update(pictures=DiskPictures(), chats=DiskChats(), documents=DiskDocuments())
        return (store or shared)[key]


session = Session()


def list_pictures():
    store = session['pictures']
    return [{'name': name, **store.info(name)} for name in store.names()]


def delete_picture(name):
    store = session['pictures']
    info = store.info(name)
    pictures = list_pictures()
    for picture in pictures:
        if picture['editedFrom'] == name:
            store.save_info(picture['name'], {**store.info(picture['name']), 'editedFrom': info['editedFrom']})
    variants = sorted(picture['name'] for picture in pictures if picture.get('variantOf') == name)
    if variants:
        store.save_info(variants[0], {key: value for key, value in store.info(variants[0]).items() if key != 'variantOf'})
    for variant in variants[1:]:
        store.save_info(variant, {**store.info(variant), 'variantOf': variants[0]})
    store.remove(name)


def chat_documents(messages):
    """The documents a chat holds, for the model's tool."""
    store = session['documents']
    return [store.get(message['document']) for message in messages if message.get('document') and message['role'] == 'user' and store.exists(message['document'])]
