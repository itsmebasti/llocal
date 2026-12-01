import uuid

import pytest

import app.assistant
from app.assistant import (ASSISTANT_TOOLS, assistant_actions, assistant_chats_text, assistant_live_text, assistant_model, assistant_models_text,
                           assistant_system_prompt)
from app.chats import save_chat, session
from app.config import default_models, read_settings, set_default, write_settings
from app.state import ASSISTANT_CHAT


def status(model_id, kind='text', state='stopped', speed=None, memory=None):
    return {'id': model_id, 'name': model_id.title(), 'kind': kind, 'note': f'{model_id} note.', 'badges': ['Dense', '4-bit'], 'status': state,
            'speed': speed, 'memory': memory, 'port': 8090}


def test_the_assistant_offers_exactly_its_named_actions():
    assert sorted(tool['function']['name'] for tool in ASSISTANT_TOOLS) == ['new_chat', 'offer_feature', 'open_chat', 'open_panel', 'pick_model', 'set_picture_options',
                                                                            'show_chats', 'start_assistant_session', 'start_private_session', 'start_session', 'update_everything']


def test_the_assistant_answers_with_its_default_model_whatever_is_picked():
    set_default('assistant', 'coder')
    assert assistant_model() == 'coder'


def test_without_a_pick_each_role_gets_the_first_model_of_its_kind():
    assert default_models() == {'assistant': 'writer', 'chat': 'writer', 'picture': 'moss', 'embedding': 'embed', 'describer': None, 'autocomplete': None, 'agents': {'opencode': 'coder', 'claude': 'coder'}}


def test_a_pick_of_a_model_that_is_gone_falls_back_to_the_first_of_its_kind():
    write_settings({'defaults': {'assistant': 'removed model', 'agents': {'opencode': 'removed model'}}})
    assert default_models()['assistant'] == 'writer' and default_models()['agents']['opencode'] == 'coder'


def test_setting_an_agents_default_keeps_the_other_settings():
    write_settings({'phone': True, 'defaults': {'chat': 'coder'}})
    set_default('agents', 'writer', agent_id='opencode')
    assert read_settings() == {'phone': True, 'defaults': {'chat': 'coder', 'agents': {'opencode': 'writer'}}}


def test_the_model_list_gives_id_name_kind_port_note_and_tags():
    line = assistant_models_text([status('writer')]).split('\n')[-1]
    assert all(part in line for part in ('id writer', 'Writer', 'text', 'port 8090', 'writer note.', 'Dense', '4-bit'))


def test_the_model_list_starts_with_llama_swaps_address_for_other_programs():
    assert f'{app.assistant.SWAP}/v1' in assistant_models_text([status('writer')]).split('\n')[0]


def test_ai_live_figures_give_state_speed_and_memory_in_gb():
    lines = assistant_live_text([status('writer', state='ready', speed={'write': 42}, memory={'gpu': 9728, 'ram': 1536}), status('coder')])
    assert lines.split('\n') == ['- writer: ready, writes 42 tokens/s, uses 9.5 GB GPU and 1.5 GB RAM', '- coder: stopped']


def test_the_chat_digests_leave_out_the_assistant_chat_and_hold_titles_and_prompts(data_folders):
    save_chat({'id': ASSISTANT_CHAT, 'title': 'llocal assistant', 'messages': [{'role': 'user', 'content': 'unshared question'}]})
    chat_id = str(uuid.uuid4())
    session['pictures'].save('fox', b'', {'format': 'png', 'caption': 'A red fox in snow.'})
    save_chat({'id': chat_id, 'title': 'Foxes', 'messages': [{'role': 'user', 'content': 'draw a fox'}, {'role': 'assistant', 'pictures': ['fox']}]})
    text = assistant_chats_text()
    assert 'unshared question' not in text and chat_id in text and 'Foxes' in text and 'draw a fox' in text and 'A red fox in snow.' in text


def test_the_chat_digests_are_capped(data_folders):
    for index in range(85):
        save_chat({'id': str(uuid.uuid4()), 'title': f'chat {index}', 'messages': [{'role': 'user', 'content': 'word ' * 200}]})
    lines = assistant_chats_text().split('\n')
    assert len(lines) == 80 and all(len(line) < 400 for line in lines)


def test_the_system_prompt_keeps_the_stable_part_first_and_the_live_figures_last(data_folders, monkeypatch):
    monkeypatch.setattr(app.assistant, 'model_statuses', lambda: [status('writer', state='ready', speed={'write': 42})])
    prompt = assistant_system_prompt()
    markers = ('\n# Help text\n', 'llocal help', '\n# Models\n', '- id writer', '\n# Chats, newest first\n', '\n# Right now\n', 'writes 42 tokens/s')
    positions = [prompt.index(marker) for marker in markers]
    assert positions == sorted(positions)


def test_the_assistant_knows_the_coding_agents_by_id():
    assert '- id opencode: OpenCode' in assistant_system_prompt()


def test_the_date_sits_in_the_live_part_so_the_cached_prefix_survives_the_day(data_folders):
    prompt = assistant_system_prompt()
    assert prompt.index('Today is') > prompt.index('\n# Right now\n')


def test_an_agent_named_by_its_display_name_becomes_its_id():
    call = {'function': {'name': 'start_session', 'arguments': '{"agent_id": "OpenCode", "model_id": "coder"}'}}
    assert assistant_actions([call]) == [{'name': 'start_session', 'arguments': {'agent_id': 'opencode', 'model_id': 'coder'}}]
    unknown = {'function': {'name': 'start_session', 'arguments': '{"agent_id": "Aider", "model_id": "coder"}'}}
    assert assistant_actions([unknown])[0]['arguments']['agent_id'] == 'Aider'
    assert assistant_actions([{'function': {'name': 'pick_model', 'arguments': ''}}]) == [{'name': 'pick_model', 'arguments': {}}]
