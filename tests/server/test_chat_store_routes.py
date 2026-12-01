import http.client
import uuid

import pytest

from app.chats import change_chat, session
from app.state import ASSISTANT_CHAT


def seed_chat(title, messages):
    chat_id = str(uuid.uuid4())
    change_chat(chat_id, lambda existing: existing.extend(messages), title)
    return chat_id


def seed_picture(name, caption, **fields):
    session['pictures'].save(name, b'\x89PNG ' + name.encode(), {'format': 'png', 'caption': caption, 'editedFrom': None, 'request': caption, **fields})


def test_the_chat_list_summarises_every_chat_but_the_assistant(llocal):
    seed_picture('fox', 'A fox.')
    chat_id = seed_chat('Foxes', [{'role': 'user', 'content': 'a fox', 'model': 'moss'}, {'role': 'assistant', 'model': 'moss', 'pictures': ['fox']}])
    change_chat(ASSISTANT_CHAT, lambda messages: messages.append({'role': 'user', 'content': 'hi'}), 'llocal assistant')
    listed = llocal.get('/api/chats').json()
    assert [(chat['id'], chat['title'], chat['pictures'], chat['cover'], chat['models']) for chat in listed] == [(chat_id, 'Foxes', 1, 'fox', ['moss'])]


def test_a_chat_is_served_whole(llocal):
    chat_id = seed_chat('Hello', [{'role': 'user', 'content': 'hi'}, {'role': 'assistant', 'content': 'hello', 'model': 'writer'}])
    chat = llocal.get(f'/api/chats/{chat_id}').json()
    assert chat['id'] == chat_id and chat['title'] == 'Hello' and len(chat['messages']) == 2


def test_the_assistant_chat_starts_empty(llocal):
    assert llocal.get(f'/api/chats/{ASSISTANT_CHAT}').json() == {'id': ASSISTANT_CHAT, 'title': 'llocal assistant', 'messages': []}


def test_deleting_a_chat_deletes_its_pictures(llocal):
    seed_picture('fox', 'A fox.')
    seed_picture('cat', 'A cat.')
    chat_id = seed_chat('Foxes', [{'role': 'assistant', 'pictures': ['fox']}])
    assert llocal.post('/api/chats/delete', {'id': chat_id}).json() == {'ok': True}
    assert [picture['name'] for picture in llocal.get('/api/pictures').json()] == ['cat']
    assert llocal.get('/api/chats').json() == []


def test_a_chat_delete_cannot_reach_outside_the_chats_folder(llocal, tmp_path):
    (tmp_path / 'settings.json').write_text('{}', encoding='utf-8')
    llocal.post('/api/chats/delete', {'id': '../settings'})
    assert (tmp_path / 'settings.json').exists()


def test_pictures_are_listed_with_their_sidecar(llocal):
    seed_picture('2026-10-28 10-00-00 fox', 'A fox.', seed=7)
    assert llocal.get('/api/pictures').json() == [{'name': '2026-10-28 10-00-00 fox', 'format': 'png', 'caption': 'A fox.', 'editedFrom': None,
                                                  'request': 'A fox.', 'seed': 7}]


def test_deleting_a_picture_keeps_the_pictures_made_from_it(llocal):
    seed_picture('a', 'first')
    seed_picture('b', 'changed', editedFrom='a')
    seed_picture('c', 'changed again', editedFrom='b')
    llocal.post('/api/pictures/delete', {'names': ['b']})
    pictures = {picture['name']: picture for picture in llocal.get('/api/pictures').json()}
    assert sorted(pictures) == ['a', 'c'] and pictures['c']['editedFrom'] == 'a'


def test_a_picture_is_served_with_its_media_type(llocal):
    session['pictures'].save('clip', b'GIF89a', {'format': 'gif', 'caption': 'c', 'editedFrom': None})
    response = llocal.get('/pictures/clip.gif')
    assert response.status == 200 and response.headers['content-type'] == 'image/gif' and response.body == b'GIF89a'


def test_an_unknown_picture_answers_404(llocal):
    assert llocal.get('/pictures/nothing.png').status == 404


def test_an_unknown_chat_answers_404(llocal):
    assert llocal.get(f'/api/chats/{uuid.uuid4()}').status == 404

