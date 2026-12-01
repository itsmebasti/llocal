import json
import uuid

import pytest
from hypothesis import given, strategies as strategy

from app.chats import (DiskChats, SessionChats, add_to_history, change_chat, chat_summary, chat_text, delete_chat, delete_picture, insert_after_prompt,
                       migrate_pictures_into_sessions, next_session_number, number_unnumbered_chats, read_history, save_chat, session,
                       text_model_messages, unanswered_prompts, user_chats, with_system)
from app.pictures import DiskPictures
from app.state import ASSISTANT_CHAT


def new_id():
    return str(uuid.uuid4())


def picture(name, caption, **fields):
    session['pictures'].save(name, b'png', {'format': 'png', 'caption': caption, 'editedFrom': None, **fields})


@pytest.fixture(params=['disk', 'session'])
def store(request, data_folders):
    return DiskChats() if request.param == 'disk' else SessionChats()


def test_a_saved_chat_reads_back(store):
    chat = {'id': new_id(), 'title': 'Foxes', 'messages': [{'role': 'user', 'content': 'hi'}], 'updated': '2026-10-28T10:00:00'}
    store.save(chat)
    assert store.exists(chat['id']) and store.get(chat['id']) == chat


def test_chats_are_listed_newest_first(store):
    for updated in ('2026-10-01T10:00:00', '2026-10-03T10:00:00', '2026-10-02T10:00:00'):
        store.save({'id': new_id(), 'title': updated, 'messages': [], 'updated': updated})
    assert [chat['updated'] for chat in store.all()] == ['2026-10-03T10:00:00', '2026-10-02T10:00:00', '2026-10-01T10:00:00']


def test_a_removed_chat_is_gone(store):
    chat_id = new_id()
    store.save({'id': chat_id, 'title': 'x', 'messages': [], 'updated': '2026-10-28T10:00:00'})
    store.remove(chat_id)
    assert not store.exists(chat_id) and store.all() == []


def test_a_chat_file_is_swapped_in_whole_without_a_leftover(data_folders):
    DiskChats().save({'id': 'a' * 36, 'title': 'x', 'messages': [], 'updated': '2026-10-28T10:00:00'})
    assert [path.name for path in (data_folders / 'chats').iterdir()] == [f"{'a' * 36}.json"]


@given(strategy.text(max_size=40).filter(lambda text: text != ASSISTANT_CHAT and ('/' in text or '\\' in text or '.' in text or len(text) != 36)))
def test_a_chat_id_that_could_name_another_file_is_refused(chat_id):
    with pytest.raises(ValueError):
        save_chat({'id': chat_id, 'title': 'x', 'messages': []})


def test_saving_a_chat_stamps_the_time(data_folders):
    chat_id = new_id()
    save_chat({'id': chat_id, 'title': 'x', 'messages': []})
    assert session['chats'].get(chat_id)['updated'][:2] == '20'


def test_the_assistant_chat_id_is_accepted(data_folders):
    save_chat({'id': ASSISTANT_CHAT, 'title': 'llocal assistant', 'messages': []})
    assert session['chats'].exists(ASSISTANT_CHAT)


def test_the_assistant_chat_is_not_a_user_chat(data_folders):
    save_chat({'id': ASSISTANT_CHAT, 'title': 'llocal assistant', 'messages': []})
    chat_id = new_id()
    save_chat({'id': chat_id, 'title': 'mine', 'messages': []})
    assert [chat['id'] for chat in user_chats()] == [chat_id]


def test_a_summary_lists_the_models_and_takes_the_last_picture_as_cover():
    chat = {'id': 'c', 'number': 7, 'title': 'Foxes', 'updated': '2026-10-28T10:00:00', 'messages': [
        {'role': 'user', 'content': 'a fox', 'model': 'moss'}, {'role': 'assistant', 'model': 'moss', 'pictures': ['fox 1', 'fox 2']},
        {'role': 'user', 'content': 'tell me', 'model': 'writer'}, {'role': 'assistant', 'content': 'It is red.', 'model': 'writer'}]}
    assert chat_summary(chat) == {'id': 'c', 'number': 7, 'title': 'Foxes', 'updated': '2026-10-28T10:00:00', 'models': ['moss', 'writer'], 'messages': 4,
                                  'pictures': 2, 'cover': 'fox 2'}


def test_a_chat_without_pictures_has_no_cover():
    assert chat_summary({'id': 'c', 'title': 't', 'updated': 'u', 'messages': []})['cover'] is None


def test_a_new_chat_takes_its_first_prompt_as_title_cut_to_80(data_folders):
    chat_id = new_id()
    change_chat(chat_id, lambda messages: messages.append({'role': 'user', 'content': 'x'}), 'w' * 100)
    assert session['chats'].get(chat_id)['title'] == 'w' * 80


def test_a_deleted_chat_stays_deleted_when_a_late_result_arrives(data_folders):
    chat_id = new_id()
    change_chat(chat_id, lambda messages: messages.append({'role': 'user', 'content': 'x'}), 'x')
    delete_chat(chat_id)
    change_chat(chat_id, lambda messages: messages.append({'role': 'assistant', 'content': 'late result'}))
    assert not session['chats'].exists(chat_id)


def test_deleting_a_chat_deletes_its_pictures_and_keeps_the_others(data_folders):
    picture('2026-10-28 10-00-00 a', 'a lighthouse')
    picture('2026-10-28 10-00-01 b', 'a cat')
    chat_id = new_id()
    change_chat(chat_id, lambda messages: messages.append({'role': 'assistant', 'pictures': ['2026-10-28 10-00-00 a']}), 'x')
    delete_chat(chat_id)
    assert session['pictures'].names() == ['2026-10-28 10-00-01 b'] and not session['chats'].exists(chat_id)


@given(strategy.lists(strategy.sampled_from(['plain', 'prompt', 'picture prompt']), min_size=1, max_size=8), strategy.data())
def test_an_answer_lands_right_after_its_own_prompt(kinds, data):
    messages = []
    for index, kind in enumerate(kinds):
        if kind == 'prompt':
            messages.append({'role': 'user', 'content': str(index), 'jobId': f'job {index}'})
        elif kind == 'picture prompt':
            messages.append({'role': 'user', 'content': str(index), 'job': {'jobId': f'job {index}'}})
        else:
            messages.append({'role': 'assistant', 'content': str(index)})
    prompts = [index for index, kind in enumerate(kinds) if kind != 'plain']
    if not prompts:
        return
    chosen = data.draw(strategy.sampled_from(prompts))
    insert_after_prompt(messages, f'job {chosen}', {'role': 'assistant', 'content': 'answer'})
    assert messages[chosen + 1] == {'role': 'assistant', 'content': 'answer'}
    assert len(messages) == len(kinds) + 1


message_kinds = strategy.sampled_from(['user', 'selection', 'picture job', 'assistant', 'pictures', 'error', 'actions'])


def message_of(kind, index):
    return {
        'user': {'role': 'user', 'content': f'question {index}'},
        'selection': {'role': 'user', 'content': f'about these {index}', 'selection': ['fox']},
        'picture job': {'role': 'user', 'content': f'draw {index}', 'job': {'jobId': f'job {index}'}},
        'assistant': {'role': 'assistant', 'content': f'answer {index}', 'thoughts': 'hidden thinking', 'tools': [{'result': 'raw tool page'}]},
        'pictures': {'role': 'assistant', 'model': 'moss', 'pictures': ['fox']},
        'error': {'role': 'assistant', 'model': 'writer', 'error': f'broke {index}'},
        'actions': {'role': 'assistant', 'content': f'done {index}', 'actions': [{'name': 'open_chat', 'arguments': {'chat_id': 'c'}}]},
    }[kind]


@given(strategy.lists(message_kinds, max_size=12))
def test_the_text_model_never_gets_two_turns_of_the_same_role_in_a_row(data_folders, kinds):
    picture('fox', 'A red fox.')
    turns = text_model_messages([message_of(kind, index) for index, kind in enumerate(kinds)])
    assert all(first['role'] != second['role'] for first, second in zip(turns, turns[1:]))


@given(strategy.lists(message_kinds, max_size=12))
def test_thinking_and_raw_tool_results_are_never_sent_back(data_folders, kinds):
    picture('fox', 'A red fox.')
    sent = json.dumps(text_model_messages([message_of(kind, index) for index, kind in enumerate(kinds)]))
    assert 'hidden thinking' not in sent and 'raw tool page' not in sent


@given(strategy.lists(message_kinds, max_size=12))
def test_every_prompt_and_answer_reaches_the_text_model(data_folders, kinds):
    picture('fox', 'A red fox.')
    sent = json.dumps(text_model_messages([message_of(kind, index) for index, kind in enumerate(kinds)]))
    expected = {'user': 'question', 'selection': 'about these', 'picture job': 'draw', 'assistant': 'answer', 'error': 'broke', 'actions': 'done'}
    assert all(f'{expected[kind]} {index}' in sent for index, kind in enumerate(kinds) if kind in expected)


def test_pictures_reach_the_text_model_as_their_descriptions(data_folders):
    picture('fox', 'A red fox in the snow.')
    turns = text_model_messages([{'role': 'user', 'content': 'a fox', 'job': {'jobId': 'j'}}, {'role': 'assistant', 'pictures': ['fox']},
                                 {'role': 'user', 'content': 'what colour is it?', 'selection': ['fox']}])
    assert 'A red fox in the snow.' in turns[1]['content']
    assert 'A red fox in the snow.' in turns[2]['content'] and turns[2]['content'].endswith('what colour is it?')


def test_ai_a_deleted_picture_is_described_as_deleted(data_folders):
    turns = text_model_messages([{'role': 'user', 'content': 'a fox', 'job': {'jobId': 'j'}}, {'role': 'assistant', 'pictures': ['gone']}])
    assert turns[1]['content'] == '(The picture model made:\n- (deleted since))'


def test_actions_are_records_at_the_start_of_the_next_user_message():
    turns = text_model_messages([{'role': 'user', 'content': 'open the fox chat'},
                                 {'role': 'assistant', 'content': 'Opening it.', 'actions': [{'name': 'open_chat', 'arguments': {'chat_id': 'c1'}}]},
                                 {'role': 'user', 'content': 'thanks'}])
    assert turns[1]['content'] == 'Opening it.'
    assert turns[2]['content'].startswith('[You did: open_chat {"chat_id": "c1"}]') and turns[2]['content'].endswith('thanks')



def test_chat_text_holds_title_prompts_and_picture_descriptions(data_folders):
    picture('fox', 'A red fox.')
    chat = {'title': 'Foxes', 'messages': [{'role': 'user', 'content': 'draw a fox'}, {'role': 'assistant', 'pictures': ['fox', 'gone']}]}
    assert {'Foxes', 'draw a fox', 'A red fox.'} <= set(chat_text(chat).split('\n'))


def test_history_moves_a_repeated_prompt_to_the_end(data_folders):
    for text in ('a fox', 'a cat', 'a fox'):
        add_to_history('picture', text)
    assert read_history() == {'chat': [], 'picture': ['a cat', 'a fox']}


def test_history_keeps_the_last_200_prompts(data_folders):
    for index in range(205):
        add_to_history('chat', f'prompt {index}')
    assert read_history()['chat'] == [f'prompt {index}' for index in range(5, 205)]


def test_deleting_a_picture_keeps_the_pictures_made_from_it(data_folders):
    picture('a', 'first')
    picture('b', 'changed', editedFrom='a')
    picture('c', 'changed again', editedFrom='b')
    delete_picture('b')
    assert session['pictures'].names() == ['c', 'a'] and session['pictures'].info('c')['editedFrom'] == 'a'


def test_deleting_the_first_variant_makes_the_next_one_the_first(data_folders):
    picture('fox 1', 'one')
    picture('fox 2', 'two', variantOf='fox 1')
    picture('fox 3', 'three', variantOf='fox 1')
    delete_picture('fox 1')
    store = session['pictures']
    assert 'variantOf' not in store.info('fox 2') and store.info('fox 3')['variantOf'] == 'fox 2'


def sidecar(name, request, created, **fields):
    DiskPictures().save(name, b'png', {'request': request, 'caption': f'{request}.', 'format': 'png', 'width': 64, 'height': 64, 'created': created,
                                       'editedFrom': None, 'promptHelp': 'details', **fields})


def test_loose_pictures_are_grouped_into_one_chat_per_sequence(data_folders):
    sidecar('2026-10-01 10-00-00 lighthouse', 'a lighthouse', '2026-10-01T10:00:00')
    sidecar('2026-10-01 10-00-01 lighthouse 2', 'a lighthouse', '2026-10-01T10:00:01', variantOf='2026-10-01 10-00-00 lighthouse')
    sidecar('2026-10-01 10-05-00 storm', 'add a storm', '2026-10-01T10:05:00', editedFrom='2026-10-01 10-00-00 lighthouse', changeStrength=0.7)
    sidecar('2026-10-02 10-00-00 scene 1', 'a fox story', '2026-10-02T10:00:00', story=1)
    sidecar('2026-10-02 10-00-01 scene 2', 'a fox story (scene 2)', '2026-10-02T10:00:01', story=2, editedFrom='2026-10-02 10-00-00 scene 1')
    sidecar('2026-10-03 10-00-00 pasted', 'pasted picture', '2026-10-03T10:00:00')
    sidecar('2026-10-04 10-00-00 kept', 'already in a chat', '2026-10-04T10:00:00')
    DiskChats().save({'id': new_id(), 'title': 'old', 'updated': '2026-10-04T10:00:00',
                      'messages': [{'role': 'assistant', 'pictures': ['2026-10-04 10-00-00 kept']}]})
    migrate_pictures_into_sessions()
    chats = {chat['title']: chat for chat in DiskChats().all()}
    listed = [name for chat in chats.values() for message in chat['messages'] for name in message.get('pictures', [])]
    assert sorted(listed) == sorted(DiskPictures().names())
    assert sorted(chats) == ['a fox story', 'a lighthouse', 'old', 'pasted picture']
    lighthouse = chats['a lighthouse']
    assert [message.get('pictures') for message in lighthouse['messages'] if message['role'] == 'assistant'] == [
        ['2026-10-01 10-00-00 lighthouse', '2026-10-01 10-00-01 lighthouse 2'], ['2026-10-01 10-05-00 storm']]
    assert lighthouse['updated'] == '2026-10-01T10:05:00'
    assert [message.get('pictures') for message in chats['a fox story']['messages'] if message['role'] == 'assistant'] == [
        ['2026-10-02 10-00-00 scene 1', '2026-10-02 10-00-01 scene 2']]
    assert chats['pasted picture']['messages'][0]['job']['pasted'] is True


def test_migrating_twice_adds_nothing(data_folders):
    sidecar('2026-10-01 10-00-00 lighthouse', 'a lighthouse', '2026-10-01T10:00:00')
    migrate_pictures_into_sessions()
    migrate_pictures_into_sessions()
    assert len(DiskChats().all()) == 1


def test_a_compacted_chat_reaches_the_text_model_as_the_notes_and_what_came_after(data_folders):
    turns = text_model_messages([{'role': 'user', 'content': 'old question'}, {'role': 'assistant', 'content': 'old answer'},
                                 {'role': 'summary', 'content': 'The user asked about owls.'},
                                 {'role': 'user', 'content': 'and now?'}])
    assert turns[0]['role'] == 'system' and 'The user asked about owls.' in turns[0]['content']
    assert [(turn['role'], turn['content']) for turn in turns[1:]] == [('user', 'and now?')]


def test_only_the_latest_compaction_counts(data_folders):
    turns = text_model_messages([{'role': 'summary', 'content': 'first notes'}, {'role': 'user', 'content': 'middle'},
                                 {'role': 'assistant', 'content': 'middle answer'}, {'role': 'summary', 'content': 'second notes'}])
    assert 'second notes' in turns[0]['content'] and 'first notes' not in json.dumps(turns) and 'middle' not in json.dumps(turns)


def test_instructions_join_the_notes_in_one_system_message():
    turns = with_system([{'role': 'system', 'content': 'Earlier: owls.'}, {'role': 'user', 'content': 'hi'}], 'Today is Monday.')
    assert [turn['role'] for turn in turns] == ['system', 'user']
    assert turns[0]['content'].startswith('Today is Monday.') and 'Earlier: owls.' in turns[0]['content']
    assert with_system([{'role': 'user', 'content': 'hi'}], 'Today is Monday.')[0] == {'role': 'system', 'content': 'Today is Monday.'}


def test_sessions_are_numbered_from_one_in_the_order_they_are_made():
    first, second = new_id(), new_id()
    save_chat({'id': first, 'title': 'first', 'messages': []})
    save_chat({'id': second, 'title': 'second', 'messages': []})
    numbers = {chat['id']: chat['number'] for chat in session['chats'].all()}
    assert numbers[second] == numbers[first] + 1
    assert chat_summary(session['chats'].get(first))['number'] == numbers[first]
    save_chat({**session['chats'].get(first), 'title': 'renamed'})
    assert session['chats'].get(first)['number'] == numbers[first]


def test_chats_from_before_the_numbers_get_theirs_oldest_first():
    store = DiskChats()
    store.save({'id': new_id(), 'title': 'newer', 'messages': [], 'updated': '2026-10-28T12:00:00'})
    store.save({'id': new_id(), 'title': 'older', 'messages': [], 'updated': '2026-10-27T12:00:00'})
    number_unnumbered_chats()
    numbered = {chat['title']: chat['number'] for chat in store.all() if chat['title'] in ('older', 'newer')}
    assert numbered['older'] + 1 == numbered['newer']


def test_a_private_session_counts_on_but_writes_no_number_to_disk():
    from app.config import read_settings
    from app.chats import private_numbers
    private_numbers['next'] = None
    before = read_settings().get('sessionCounter', 0)
    session_private = next_session_number()
    assert session_private == before + 1 and read_settings().get('sessionCounter', 0) == before + 1
    from app.pictures import SessionPictures
    from app.state import current, private_sessions
    current.device = 'numbers-test'
    private_sessions['numbers-test'] = {'pictures': SessionPictures(), 'chats': SessionChats()}
    try:
        assert next_session_number() == before + 2 and read_settings().get('sessionCounter', 0) == before + 1
    finally:
        private_sessions.pop('numbers-test')
        del current.device


def test_unanswered_prompts_are_the_ones_without_an_answer_a_picture_or_an_error():
    job_a, job_b, job_c, job_d = new_id(), new_id(), new_id(), new_id()
    chats = [{'id': new_id(), 'messages': [
        {'role': 'user', 'content': 'answered', 'jobId': job_a}, {'role': 'assistant', 'content': 'yes', 'jobId': job_a},
        {'role': 'user', 'content': 'failed', 'jobId': job_b}, {'role': 'assistant', 'error': 'boom', 'jobId': job_b},
        {'role': 'user', 'content': 'a cat', 'job': {'jobId': job_c, 'text': 'a cat'}}, {'role': 'assistant', 'pictures': ['cat.png'], 'jobId': job_c},
        {'role': 'user', 'content': 'still open', 'jobId': job_d}]},
        {'id': new_id(), 'messages': [{'role': 'user', 'content': 'old prompt', 'jobId': new_id()}, {'role': 'assistant', 'content': 'an answer without a job id'}]}]
    assert [found['message']['content'] for found in unanswered_prompts(chats)] == ['still open']


def test_a_message_gets_the_time_it_was_added_and_earlier_ones_keep_theirs(monkeypatch):
    chat_id = str(uuid.uuid4())
    change_chat(chat_id, lambda messages: messages.append({'role': 'user', 'content': 'first'}), 'times')
    first = DiskChats().get(chat_id)['messages'][0]['time']
    change_chat(chat_id, lambda messages: messages.append({'role': 'assistant', 'content': 'answer', 'time': '2026-10-29T21:00:00'}))
    change_chat(chat_id, lambda messages: messages[0].update(content='edited'))
    messages = DiskChats().get(chat_id)['messages']
    assert messages[0]['time'] == first and len(first) == 19 and messages[1]['time'] == '2026-10-29T21:00:00'


def test_a_session_is_marked_changed_to_the_millisecond_so_an_answer_in_the_same_second_still_shows_as_new():
    chat_id = str(uuid.uuid4())
    change_chat(chat_id, lambda messages: messages.append({'role': 'user', 'content': 'first'}), 'seen')
    seen = DiskChats().get(chat_id)['updated']
    change_chat(chat_id, lambda messages: messages.append({'role': 'assistant', 'content': 'answer'}))
    assert len(seen) == len('2026-10-29T21:05:03.123') and DiskChats().get(chat_id)['updated'] > seen


def test_a_document_read_whole_stays_in_the_context_after_compaction(data_folders):
    document = {'id': 'doc-1', 'name': 'log.txt', 'created': '2026-11-05T03:00:00', 'overview': 'A log.', 'embedded': False, 'whole': True,
                'parts': [{'summary': '', 'text': 'The lamp was lit at 18:40.'}]}
    session['documents'].save(document)
    messages = [{'role': 'user', 'content': 'log.txt', 'document': 'doc-1'}, {'role': 'assistant', 'content': 'A log.', 'document': 'doc-1'},
                {'role': 'user', 'content': 'tell me more'}, {'role': 'assistant', 'content': 'More.'},
                {'role': 'summary', 'content': 'The user asked about a log.'}, {'role': 'user', 'content': 'when was the lamp lit?'}]
    sent = json.dumps(text_model_messages(messages))
    assert 'The lamp was lit at 18:40.' in sent and 'The user asked about a log.' in sent
