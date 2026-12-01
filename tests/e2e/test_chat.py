"""Sending prompts: the model list, answers landing under their prompts, failures, and the chat list."""
import json
import re
import uuid
from urllib.parse import quote

import pytest
from playwright.sync_api import expect

import app.terminal

from app.config import AGENT_SESSIONS, configured_models, write_json
from llocal_page import FAIL, THINK, answer_under, chat_entry, send, tool_call

ASSISTANT = 'assistant'

pytestmark = pytest.mark.e2e


def test_page_loads_with_every_configured_model_and_no_console_errors(page):
    models = configured_models()
    expect(page.locator('aside .model')).to_have_count(len(models))
    for model in models:
        expect(page.locator('aside .model-name', has_text=model['name']).first).to_be_visible()
    expect(page.locator('#models h2')).to_have_text(['Text', 'Coding', 'Images'])
    expect(page.locator('#statusReadings')).to_contain_text('GPU')
    page.wait_for_timeout(2500)
    assert page.errors == []


def test_answer_streams_in_under_its_prompt(page, text_models):
    prompt = f'hello {uuid.uuid4()}'
    page.locator('#input').fill(prompt)
    page.locator('#input').press('Enter')
    expect(answer_under(page, prompt)).to_contain_text(f'Answer to: {prompt}')
    expect(answer_under(page, prompt)).to_contain_text(text_models[0]['name'])
    expect(page.locator('#input')).to_have_value('')


def test_failed_answer_shows_under_its_prompt_and_stays_after_a_reload(page):
    prompt = f'{FAIL} {uuid.uuid4()}'
    send(page, prompt)
    expect(answer_under(page, prompt)).to_contain_text('500')
    page.reload()
    chat_entry(page, prompt).click()
    expect(answer_under(page, prompt)).to_contain_text('500')


def test_new_chat_appears_in_the_list_and_opens_on_click(page):
    prompt = f'about owls {uuid.uuid4()}'
    send(page, prompt)
    expect(answer_under(page, prompt)).to_contain_text('Answer to:')
    expect(chat_entry(page, prompt)).to_be_visible()

    page.locator('#input').fill('typed but not sent')
    page.locator('#chats [data-new-chat]').click()
    expect(page.locator('#log .message')).to_have_count(0)
    expect(page.locator('#input')).to_have_value('typed but not sent')

    chat_entry(page, prompt).click()
    expect(answer_under(page, prompt)).to_contain_text(f'Answer to: {prompt}')
    expect(chat_entry(page, prompt)).to_contain_class('selected')


def two_answered_sessions(page):
    prompts = []
    for topic in ('owls', 'herons'):
        page.locator('#chats [data-new-chat]').click()
        prompts.append(f'about {topic} {uuid.uuid4()}')
        send(page, prompts[-1])
        expect(answer_under(page, prompts[-1])).to_contain_text('Answer to:')
    expect(chat_entry(page, prompts[-1])).to_contain_class('selected')
    return prompts


def test_a_session_picked_while_another_one_still_loads_stays_open_with_its_own_messages(page):
    slow, picked = two_answered_sessions(page)
    slow_id = chat_entry(page, slow).get_attribute('data-chat')

    def late(route):
        page.wait_for_timeout(1500)
        route.continue_()
    page.route(f'**/api/chats/{slow_id}', late)
    chat_entry(page, slow).click()
    chat_entry(page, picked).click()
    page.wait_for_timeout(2500)
    expect(chat_entry(page, picked)).to_contain_class('selected')
    expect(page.locator('#log .message.user')).to_have_count(1)
    expect(page.locator('#log .message.user')).to_contain_text(picked)
    page.unroute(f'**/api/chats/{slow_id}')


def test_a_click_on_a_session_counts_when_the_list_is_redrawn_between_pressing_and_releasing(page):
    first, second = two_answered_sessions(page)
    box = chat_entry(page, first).locator('b').bounding_box()
    page.mouse.move(box['x'] + 5, box['y'] + 5)
    page.mouse.down()
    page.evaluate("chatSummaries = chatSummaries.map((summary) => ({ ...summary, title: `${summary.title} renamed` })); renderChatList()")
    page.mouse.up()
    expect(chat_entry(page, first)).to_contain_class('selected')
    expect(page.locator('#log .message.user')).to_have_count(1)
    expect(page.locator('#log .message.user')).to_contain_text(first)


def test_slash_compact_turns_the_chat_so_far_into_notes(page):
    prompt = f'about herons {uuid.uuid4()}'
    send(page, prompt)
    expect(answer_under(page, prompt)).to_contain_text('Answer to:')
    send(page, '/compact')
    expect(page.locator('#log .message.summary')).to_have_count(1)
    expect(page.locator('#log .message.summary')).to_contain_text('Answer to:')
    expect(page.locator('#log .message.user')).to_have_count(1)
    expect(page.locator('#input')).to_have_value('')


def test_slash_commands_list_themselves_pick_a_model_and_clear_the_chat(page, text_models, fake_swap):
    send(page, '/help')
    expect(page.locator('#log .message.model').last).to_contain_text('/compact')
    send(page, '/model nothing-like-this')
    expect(page.locator('#log .message.model').last).to_contain_text('No model')
    send(page, f"/model {text_models[0]['name'].split()[0]}")
    expect(page.locator('aside .model.active')).to_contain_text(text_models[0]['name'])
    prompt = f'hello {uuid.uuid4()}'
    send(page, prompt)
    expect(answer_under(page, prompt)).to_contain_text('Answer to')
    send(page, '/clear')
    expect(page.locator('#log .message.user', has_text=prompt)).to_have_count(0)


def test_slash_private_starts_and_ends_the_private_session(page):
    send(page, '/private')
    expect(page.locator('body')).to_contain_class('private')
    send(page, '/private')
    expect(page.locator('body')).not_to_contain_class('private')


def test_an_agent_session_starts_from_the_chat_list_and_asks_for_a_model_first(page, text_models):
    expect(page.locator('#chats [data-new-session]')).to_have_count(2)
    page.locator('#chats [data-new-session="opencode"]').click()
    expect(page.locator('#sessionStart')).to_be_visible()
    expect(page.locator('#sessionStart [data-session-model]').first).to_contain_text(text_models[0]['name'])
    expect(page.locator('#log')).to_be_hidden()
    page.locator('#chats [data-new-chat]').click()
    expect(page.locator('#sessionStart')).to_be_hidden()
    expect(page.locator('#log')).to_be_visible()


def test_a_saved_agent_session_opens_again_with_the_same_card_text_and_x_removes_it_for_good(page, monkeypatch):
    monkeypatch.setattr(app.terminal, 'agent_session_id', lambda family, folder, started: ('ses_42', 'Fix the checkout bug'))
    write_json(AGENT_SESSIONS, [{'id': '11111111-1111-4111-8111-111111111111', 'agent': 'opencode', 'model': 'gemma4', 'folder': str(AGENT_SESSIONS.parent),
                                   'agentSession': 'ses_42', 'title': 'Fix the checkout bug', 'updated': '2026-10-29T17:00'}])
    page.reload()
    place = f'OpenCode · Gemma 4 E4B · {AGENT_SESSIONS.parent.name}'
    saved = page.locator('#chats [data-session]')
    expect(saved.locator('b')).to_have_text('Fix the checkout bug')
    expect(saved).to_contain_text(place)
    saved.click()
    expect(page.locator('#terminalPanel')).to_be_visible()
    expect(page.locator('#terminalName')).to_contain_text('OpenCode')
    opened = page.locator('#chats [data-terminal]')
    expect(opened.locator('b')).to_have_text('Fix the checkout bug')
    expect(opened).to_contain_text(place)
    expect(page.locator('#chats [data-session]')).to_have_count(0)
    opened.hover()
    opened.locator('[data-forget-session]').click()
    expect(page.locator('#terminalPanel')).to_be_hidden()
    expect(page.locator('#chats .chat-entry', has_text='Fix the checkout bug')).to_have_count(0)
    page.reload()
    expect(page.locator('#chats .chat-entry', has_text='Fix the checkout bug')).to_have_count(0)
    AGENT_SESSIONS.unlink(missing_ok=True)


def test_leaving_a_terminal_closes_its_output_stream_so_switching_often_never_runs_out_of_connections(page):
    prompt = f'about owls {uuid.uuid4()}'
    send(page, prompt)
    expect(answer_under(page, prompt)).to_contain_text('Answer to:')
    open_streams = set()
    page.on('request', lambda request: open_streams.add(request) if '/stream?' in request.url else None)
    page.on('requestfinished', lambda request: open_streams.discard(request))
    page.on('requestfailed', lambda request: open_streams.discard(request))
    page.locator('#chats [data-new-terminal]').click()
    terminal = page.locator('#chats [data-terminal]')
    for _ in range(8):
        expect(page.locator('#terminalPanel')).to_be_visible()
        chat_entry(page, prompt).click()
        expect(page.locator('#terminalPanel')).to_be_hidden()
        expect(page.locator('#log .message.user')).to_contain_text(prompt)
        terminal.click()
    expect(page.locator('#terminalPanel')).to_be_visible()
    page.wait_for_timeout(500)
    assert len(open_streams) == 1
    page.locator('#chats [data-close-terminal]').click()


def test_links_in_prompts_and_answers_are_clickable_without_their_trailing_punctuation(page):
    prompt = f'see https://example.com/docs?x=1&y=2, ok {uuid.uuid4()}'
    send(page, prompt)
    expect(answer_under(page, prompt)).to_contain_text('Answer to')
    for role in ('user', 'model'):
        link = page.locator(f'#log .message.{role} a[href="https://example.com/docs?x=1&y=2"]')
        expect(link).to_have_text('https://example.com/docs?x=1&y=2')
        expect(link).to_have_attribute('target', '_blank')


def test_a_thinking_pause_shows_while_it_lasts_and_the_answer_goes_on_in_a_new_paragraph(page):
    prompt = f'{THINK} tell me two things {uuid.uuid4()}'
    send(page, prompt)
    answer = answer_under(page, prompt)
    expect(answer.locator('.thinking-now')).to_be_visible()
    expect(answer.locator('.thinking-now')).to_have_count(0)
    expect(answer).to_contain_text(prompt.split()[-1])
    assert '\n\n' in answer.inner_text()


def test_an_attached_short_text_file_is_read_whole_and_its_overview_lands_in_the_session(page, tmp_path):
    document = tmp_path / 'notes.txt'
    document.write_text('\n\n'.join(f'Paragraph {index} about foxes.' for index in range(3)), encoding='utf-8')
    page.locator('#attach').set_input_files(str(document))
    expect(page.locator('#log .message.user.document', has_text='notes.txt')).to_be_visible()
    expect(page.locator('#log .message.model', has_text='Read whole')).to_be_visible(timeout=15000)


def test_answers_show_markdown_formatting_and_every_message_its_time(page):
    prompt = f'**bold {uuid.uuid4().hex[:6]}** and `code` and <b>raw</b>'
    page.locator('#input').fill(prompt)
    page.locator('#input').press('Enter')
    answer = answer_under(page, prompt.split('**')[1])
    expect(answer.locator('strong')).to_contain_text('bold')
    expect(answer.locator('code')).to_have_text('code')
    expect(answer.locator('b')).to_have_count(0)
    expect(answer).to_contain_text('<b>raw</b>')
    expect(answer.locator('.message-model')).to_have_text(re.compile(r'· \d{1,2}:\d{2}'))


def test_markdown_blocks_render_as_tables_code_lists_and_headings(page):
    html = page.evaluate("""formatted([
        '## Plan', '- first **step**', '1. numbered', '> quoted', '',
        '| Model | Speed |', '|---|---:|', '| Qwen | 66 t/s |', '| Gemma | 40 t/s |', '',
        '```python', 'print("<hi>")', '```', 'see [docs](https://example.com/a?b=1&c=2) or https://example.com/x.', '---', 'end'].join(String.fromCharCode(10)))""")
    assert '<strong class="md-heading">Plan</strong>' in html and '• first <strong>step</strong>' in html and '1. numbered' in html
    assert '<span class="md-quote">quoted</span>' in html
    assert '<table class="md-table"><tr><th>Model</th><th>Speed</th></tr><tr><td>Qwen</td><td>66 t/s</td></tr><tr><td>Gemma</td><td>40 t/s</td></tr></table>' in html
    assert '<pre class="md-code"><code>print("&lt;hi&gt;")</code></pre>' in html
    assert '<a href="https://example.com/a?b=1&amp;c=2" target="_blank" rel="noopener">docs</a>' in html
    assert '<a href="https://example.com/x" target="_blank" rel="noopener">https://example.com/x</a>.' in html and '<hr>end' in html


@pytest.fixture
def second_text_model():
    import app.config
    original = app.config.CONFIG.read_text(encoding='utf-8')
    settings = app.config.read_settings()
    config = json.loads(original)
    first_id, first = next((model_id, entry) for model_id, entry in config['models'].items() if entry['metadata']['kind'] == 'text')
    config['models']['second'] = {**first, 'name': 'Second Writer', 'metadata': {**first['metadata'], 'note': 'Another writer.'}}
    app.config.CONFIG.write_text(json.dumps(config), encoding='utf-8')
    yield {'id': first_id, 'name': first['name']}, {'id': 'second', 'name': 'Second Writer'}
    app.config.CONFIG.write_text(original, encoding='utf-8')
    app.config.write_settings(settings)


def test_picking_another_model_in_an_answered_session_shows_a_note_that_takes_it_back(page, second_text_model):
    first, second = second_text_model
    page.reload()
    page.locator('aside .model', has_text=first['name']).first.click()
    prompt = f'note {uuid.uuid4().hex[:6]}'
    page.locator('#input').fill(prompt)
    page.locator('#input').press('Enter')
    expect(answer_under(page, prompt)).to_contain_text('Answer to:')
    page.locator('aside .model', has_text=second['name']).first.click()
    expect(page.locator('#switchNote')).to_be_visible()
    expect(page.locator('#switchText')).to_have_text(f"Your next prompt goes to {second['name']}.")
    page.locator('#switchDismiss').click()
    expect(page.locator('#switchNote')).to_be_hidden()
    expect(page.locator('aside .model.active')).to_contain_text(first['name'])


def test_settings_open_from_the_status_bar_and_close_with_a_click_beside_them(page):
    page.reload()
    expect(page.locator('#menuButton')).to_have_count(0)
    expect(page.locator('[data-new-terminal]')).to_have_text('+ Terminal')
    page.locator('.settings-button').click()
    expect(page.locator('#settings')).to_be_visible()
    expect(page.locator('#settings h2')).to_have_text('Settings')
    page.mouse.click(5, 5)
    expect(page.locator('#settings')).to_be_hidden()


def test_when_the_assistant_picks_its_model_the_model_button_follows_and_the_next_prompt_still_goes_to_it(page, second_text_model):
    second = second_text_model[1]
    page.reload()
    page.locator(f'.chat-entry[data-chat="{ASSISTANT}"]').click()
    send(page, 'switch to ' + tool_call('pick_model', model_id=second['id']))
    expect(page.locator('#log .done')).to_contain_text(f'Picked {second["name"]}')
    expect(page.locator('#modelPill')).to_have_text(second['name'])
    send(page, 'Test')
    expect(page.locator('#log .message.user:has-text("Test") .message-model')).to_contain_text('to llocal assistant')


def test_a_model_its_benchmark_keeps_from_the_assistant_is_not_picked_and_the_page_says_why(page, second_text_model, tmp_path, monkeypatch):
    import app.bench
    monkeypatch.setattr(app.bench, 'BENCH', tmp_path / 'bench.json')
    write_json(tmp_path / 'bench.json', [{'model': 'second', 'date': '2026-10-30T09:00:00', 'verdict': {'suits': ['sessions'], 'warnings': ['writes slower than 8 tokens per second']}}])
    first, second = second_text_model
    page.reload()
    page.locator(f'.chat-entry[data-chat="{ASSISTANT}"]').click()
    send(page, 'switch to ' + tool_call('pick_model', model_id=second['id']))
    expect(page.locator('#switchText')).to_contain_text('Second Writer does not suit the assistant')
    expect(page.locator('#modelPill')).not_to_have_text(second['name'])


def test_a_change_the_assistant_prepared_is_applied_with_its_button_and_the_buttons_do_not_come_back(page, second_text_model):
    page.reload()
    page.locator(f'.chat-entry[data-chat="{ASSISTANT}"]').click()
    send(page, 'remove it ' + tool_call('remove_model', id='second'))
    expect(page.locator('#log .prepared')).to_contain_text('removed model "second"')
    assert 'second' in [model['id'] for model in configured_models()]
    page.locator('#log .prepared button', has_text='Apply').click()
    expect(page.locator('#log .prepared')).to_contain_text('Applied')
    assert 'second' not in [model['id'] for model in configured_models()]
    expect(page.locator('#log .prepared button')).to_have_count(0)
    page.reload()
    page.locator(f'.chat-entry[data-chat="{ASSISTANT}"]').click()
    expect(page.locator('#log .prepared')).to_contain_text('Applied')
    expect(page.locator('#log .prepared button')).to_have_count(0)


def test_a_feature_llocal_lacks_is_offered_with_a_button_for_a_coding_agent(page):
    page.locator(f'.chat-entry[data-chat="{ASSISTANT}"]').click()
    send(page, 'close the app ' + tool_call('offer_feature', feature='Close the app from the chat'))
    offer = page.locator('#log .prepared').last
    expect(offer).to_contain_text('llocal cannot do this yet: Close the app from the chat')
    expect(offer.locator('button')).to_have_text('Let a coding agent add it')


def test_the_colors_set_in_settings_change_the_page_at_once_and_stay_after_a_reload(page):
    import app.theme
    page.locator('.settings-button').click()
    page.locator('[data-theme-mode]').select_option('dark')
    expect(page.locator('html')).to_have_attribute('data-theme', 'dark')
    page.locator('[data-theme-accent]').evaluate("(input) => { input.value = '#1f5c3a'; input.dispatchEvent(new Event('change', { bubbles: true })); }")
    expect(page.locator('#settingsBody .panel-message')).to_have_text('Made lighter here so it stays readable.')
    accent = app.theme.theme()['colors']['dark']['accent']
    assert page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--accent').trim()") == accent
    page.reload()
    expect(page.locator('html')).to_have_attribute('data-theme', 'dark')
    page.wait_for_function(f"getComputedStyle(document.documentElement).getPropertyValue('--accent').trim() === '{accent}'")
    page.locator('.settings-button').click()
    page.locator('[data-theme-default]').click()
    page.locator('[data-theme-mode]').select_option('light')
    expect(page.locator('html')).to_have_attribute('data-theme', 'light')
    assert app.theme.theme() == {'mode': 'light', 'accent': None, 'colors': None}
    app.theme.set_theme(mode='system')


def test_an_agent_session_says_in_the_list_when_it_waits_for_the_user_runs_a_long_tool_repeats_itself_or_was_refused(page, monkeypatch):
    from collections import deque
    from types import SimpleNamespace
    import threading
    import time
    from app.state import active_jobs
    monkeypatch.setattr(app.terminal, 'INTERRUPT_PAUSE', 0)
    terminal_id = str(uuid.uuid4())
    typed = []
    app.terminal.terminals[terminal_id] = {'id': terminal_id, 'name': 'OpenCode · coder · shop', 'pty': SimpleNamespace(write=typed.append), 'ended': False, 'seq': 0,
                                           'chunks': deque(), 'changed': threading.Condition(),
                                           'session': {'id': terminal_id, 'model': 'coder', 'number': 7, 'family': 'opencode'}}
    active_jobs[terminal_id] = {'jobId': terminal_id, 'text': 'OpenCode · coder · shop', 'model': 'coder', 'kind': 'agent', 'started': time.time()}
    try:
        app.terminal.agent_answer_started(terminal_id)
        app.terminal.agent_answer_ended(terminal_id, False)
        entry = page.locator(f'#chats [data-terminal="{terminal_id}"]')
        expect(entry).to_contain_text('your turn')
        app.terminal.agent_answer_started(terminal_id)
        app.terminal.agent_answer_ended(terminal_id, True, now=time.time() - 200)
        expect(entry).to_contain_text('running a tool for 3 min, maybe asking you')
        entry.locator('[data-interrupt]').click()
        deadline = time.time() + 5
        while typed != ['\x1b', '\x1b'] and time.time() < deadline:
            time.sleep(0.05)
        assert typed == ['\x1b', '\x1b']
        app.terminal.agent_answer_started(terminal_id, looping=True)
        app.terminal.agent_answer_ended(terminal_id, True)
        expect(entry).to_contain_text('repeats itself')
        app.terminal.agent_answer_started(terminal_id)
        app.terminal.agent_answer_ended(terminal_id, False, refusal='the request exceeds the available context size')
        expect(entry).to_contain_text('the model refused: the request exceeds the available context size')
    finally:
        active_jobs.pop(terminal_id, None)
        app.terminal.terminals.pop(terminal_id, None)


def test_keys_typed_into_a_terminal_while_one_input_is_on_its_way_follow_together_in_order(page):
    import time
    sent = []

    def slow_input(route):
        sent.append(json.loads(route.request.post_data)['text'])
        time.sleep(0.3)
        route.continue_()

    page.route('**/api/terminals/*/input', slow_input)
    page.locator('[data-new-terminal]').click()
    expect(page.locator('#terminalPanel')).to_be_visible()
    page.locator('#terminalBox .xterm-helper-textarea').focus()
    page.keyboard.type('echo ordered-keys', delay=10)
    page.wait_for_timeout(1500)
    typed = [text for text in sent if text not in ('[I', '[O')]
    assert ''.join(typed).replace('[I', '') == 'echo ordered-keys' and len(typed) <= 4, typed
    page.unroute('**/api/terminals/*/input')
    page.locator('#chats [data-terminal]').hover()
    page.locator('#chats [data-close-terminal]').click()
    expect(page.locator('#terminalPanel')).to_be_hidden()


def test_a_model_writing_far_slower_than_its_bench_says_so_on_its_card(page, text_models, tmp_path, monkeypatch):
    import app.models
    model = text_models[0]
    monkeypatch.setattr(app.models, 'BENCH', tmp_path / 'bench.json')
    entry = app.models.load_config()['models'][model['id']]
    write_json(tmp_path / 'bench.json', [{'model': model['id'], 'write1k': 60, 'command': app.models.command_stamp(entry, app.models.read_overrides().get(model['id']))}])
    monkeypatch.setitem(app.models.speeds, model['id'], {'write': 9})
    page.reload()
    expect(page.locator('.model .speed.looping').first).to_contain_text('Writes 9 t/s, its benchmark 60 t/s: part of it may have spilled out of the graphics card')


def test_a_disk_running_low_shows_in_the_status_bar(page, monkeypatch):
    import app.server
    monkeypatch.setattr(app.server, 'sensors', lambda: {'gpuPower': 40, 'gpuTemp': 50, 'diskFree': 7})
    page.reload()
    expect(page.locator('#statusReadings .hot')).to_have_text('disk 7 GB free')


def test_a_graphics_card_windows_lost_shows_in_the_status_bar_in_place_of_its_readings(page, monkeypatch):
    import app.server
    monkeypatch.setattr(app.server, 'sensors', lambda: {'gpuLost': True, 'cpuTemp': 60})
    page.reload()
    expect(page.locator('#statusReadings .hot')).to_have_text('GPU not reachable')
    assert 'restart the PC' in page.locator('#statusReadings .hot').get_attribute('title')
    expect(page.locator('#statusReadings')).not_to_contain_text('GPU 0')


def test_messages_show_all_their_content_when_a_session_holds_more_than_the_log_shows(page):
    from app.chats import change_chat
    from app.state import ASSISTANT_CHAT
    steps = [{'name': 'model_files', 'arguments': {'repo': 'org/A-GGUF'}, 'result': '{"files": []}'}]
    actions = [{'name': 'prepared_change', 'arguments': {'changes': ['removed model "coder"']}}, {'name': 'offer_feature', 'arguments': {'feature': 'Close it'}}]
    change_chat(ASSISTANT_CHAT, lambda messages: messages.extend(
        message for index in range(12) for message in ({'role': 'user', 'content': f'question {index}', 'model': ASSISTANT_CHAT, 'jobId': f'j{index}'},
                                                       {'role': 'assistant', 'content': f'answer {index}\nwith a second line', 'model': 'writer', 'jobId': f'j{index}',
                                                        'tools': steps, 'actions': actions})), 'llocal assistant')
    page.reload()
    page.locator(f'.chat-entry[data-chat="{ASSISTANT}"]').click()
    expect(page.locator('#log .message').first).to_be_attached()
    cut = page.locator('#log .message').evaluate_all('(nodes) => nodes.filter((node) => node.scrollHeight > node.clientHeight + 1).length')
    assert cut == 0
    expect(page.locator('#log .message.model').last).to_contain_text('with a second line')


def test_each_picture_of_a_batch_shows_as_its_own_thumbnail_once_drawn_and_opens_big_while_the_next_one_loads(page):
    dot = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=='
    page.evaluate(f"""() => {{
        jobs.push({{ id: 'batch-1', state: 'running', session: chatId, text: 'two foxes', count: 2, progress: 0.4, previews: ['{dot}'] }});
        renderStrip();
    }}""")
    expect(page.locator('#strip .thumb.drawn')).to_have_count(1)
    expect(page.locator('#strip .thumb.pending')).to_have_count(1)
    expect(page.locator('#strip .thumb.pending .placeholder')).to_have_count(1)
    page.locator('#strip .thumb.drawn').click()
    expect(page.locator('#strip .thumb.drawn.focused')).to_have_count(1)
    expect(page.locator('#focus figcaption')).to_contain_text('two foxes · drawn, saved when every picture of this prompt is done')
    expect(page.locator('#fullscreen')).to_be_hidden()
    page.locator('#strip .thumb.drawn').dblclick()
    expect(page.locator('#fullscreen')).to_be_visible()
    assert page.locator('#fullscreen img').get_attribute('src') == dot
    page.keyboard.press('Escape')
    page.evaluate("() => { jobs = jobs.filter((job) => job.id !== 'batch-1'); renderStrip(); }")


def test_the_large_view_of_pictures_being_drawn_can_be_closed_and_the_loading_square_brings_it_back(page):
    dot = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=='
    page.evaluate(f"""() => {{
        jobs.push({{ id: 'batch-2', state: 'running', session: chatId, text: 'two owls', count: 2, progress: 0.4, previews: ['{dot}'] }});
        renderFocus();
        renderStrip();
    }}""")
    expect(page.locator('#focus .preview-grid')).to_be_visible()
    page.locator('#focus [data-close-focus]').click()
    expect(page.locator('#focus')).to_be_hidden()
    page.evaluate('() => { renderFocus(); renderStrip(); }')
    expect(page.locator('#focus')).to_be_hidden()
    page.locator('#strip .thumb.pending').click()
    expect(page.locator('#focus .preview-grid')).to_be_visible()
    page.evaluate("() => { jobs = jobs.filter((job) => job.id !== 'batch-2'); renderFocus(); renderStrip(); }")


def test_full_screen_steps_through_the_strip_in_its_order_including_pictures_drawn_but_not_saved_yet(page):
    red = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8AARgYGBhAAAdwBALmS6UEAAAAASUVORK5CYII='
    blue = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwADgwGAbpVR8QAAAABJRU5ErkJggg=='
    page.evaluate(f"""() => {{
        jobs.push({{ id: 'batch-3', state: 'running', session: chatId, text: 'two cats', count: 4, progress: 0.4, previews: ['{red}', '{blue}'] }});
        renderStrip();
    }}""")
    page.locator('#strip .thumb.drawn').last.click()
    page.locator('#strip .thumb.drawn').last.dblclick()
    expect(page.locator('#fullscreenLabel')).to_contain_text('2 of 2')
    page.keyboard.press('ArrowLeft')
    expect(page.locator('#fullscreenLabel')).to_contain_text('1 of 2')
    assert page.locator('#fullscreen img').get_attribute('src') == red
    page.keyboard.press('ArrowLeft')
    expect(page.locator('#fullscreenLabel')).to_contain_text('1 of 2')
    page.keyboard.press('Escape')
    page.evaluate("() => { jobs = jobs.filter((job) => job.id !== 'batch-3'); renderStrip(); }")


def seed_session_with_pictures(count, model='moss'):
    import base64
    from datetime import datetime
    from app.chats import DiskChats
    from app.pictures import DiskPictures
    one_pixel = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==')
    title = f'lighthouses {uuid.uuid4().hex[:8]}'
    names = [f'2026-10-28 12-00-0{index} lighthouse {uuid.uuid4().hex[:8]}' for index in range(count)]
    for name in names:
        DiskPictures().save(name, one_pixel, {'format': 'png', 'width': 1024, 'height': 1024, 'request': name, 'caption': 'A lighthouse.', 'promptHelp': 'details',
                                              'changeStrength': None, 'editedFrom': None, 'created': datetime.now().isoformat(timespec='seconds')})
    prompt = {'role': 'user', 'content': title, 'job': {'jobId': str(uuid.uuid4()), 'text': title, 'output': 'png', 'promptHelp': 'details', 'width': 1024,
                                                        'height': 1024, 'edit': None, 'references': None, 'model': model}}
    DiskChats().save({'id': str(uuid.uuid4()), 'title': title, 'updated': datetime.now().isoformat(timespec='seconds'),
                      'messages': [prompt, {'role': 'assistant', 'model': model, 'jobId': None, 'pictures': names}]})
    return title, names


def test_left_and_right_step_through_the_gallery_while_a_picture_is_selected_and_the_input_is_empty(page):
    title, names = seed_session_with_pictures(3)
    page.reload()
    chat_entry(page, title).click()
    page.locator('#strip .thumb[data-name]').nth(1).click()
    expect(page.locator('#strip .thumb.focused')).to_have_attribute('data-name', quote(names[1]))
    page.keyboard.press('ArrowRight')
    expect(page.locator('#strip .thumb.focused')).to_have_attribute('data-name', quote(names[2]))
    page.keyboard.press('ArrowLeft')
    page.keyboard.press('ArrowLeft')
    expect(page.locator('#strip .thumb.focused')).to_have_attribute('data-name', quote(names[0]))
    page.locator('#input').fill('a red roof')
    page.locator('#input').press('ArrowRight')
    expect(page.locator('#strip .thumb.focused')).to_have_attribute('data-name', quote(names[0]))


def test_deleting_a_picture_selects_the_one_after_it_or_else_the_one_before_it(page):
    title, names = seed_session_with_pictures(3)
    page.reload()
    chat_entry(page, title).click()
    page.locator('#strip .thumb[data-name]').nth(1).click()
    page.locator('#focus [data-delete-picture]').click()
    expect(page.locator('#strip .thumb.focused')).to_have_attribute('data-name', quote(names[2]))
    page.locator('#focus [data-delete-picture]').click()
    expect(page.locator('#strip .thumb.focused')).to_have_attribute('data-name', quote(names[0]))


def test_the_delete_key_deletes_the_selected_picture_but_not_while_typing(page):
    title, names = seed_session_with_pictures(3)
    page.reload()
    chat_entry(page, title).click()
    page.locator('#strip .thumb[data-name]').first.click()
    page.locator('#input').fill('a red roof')
    page.locator('#input').press('Delete')
    expect(page.locator('#strip .thumb[data-name]')).to_have_count(3)
    page.locator('#input').fill('')
    page.locator('#input').press('Delete')
    expect(page.locator('#strip .thumb[data-name]')).to_have_count(2)
    expect(page.locator('#strip .thumb.focused')).to_have_attribute('data-name', quote(names[1]))


def test_the_delete_key_in_full_view_deletes_that_picture_and_shows_the_next(page):
    title, names = seed_session_with_pictures(3)
    page.reload()
    chat_entry(page, title).click()
    page.locator('#strip .thumb[data-name]').first.click()
    page.locator('#focus img').first.dblclick()
    expect(page.locator('#fullscreen')).to_be_visible()
    page.keyboard.press('Delete')
    expect(page.locator('#strip .thumb[data-name]')).to_have_count(2)
    expect(page.locator('#fullscreen')).to_be_visible()
    assert page.evaluate('fullscreenItem') == names[1]
    page.keyboard.press('Delete')
    expect(page.locator('#strip .thumb[data-name]')).to_have_count(1)
    page.keyboard.press('Delete')
    expect(page.locator('#strip .thumb[data-name]')).to_have_count(0)
    expect(page.locator('#fullscreen')).to_be_hidden()


def test_a_session_opens_with_the_model_it_was_last_used_with(page, second_text_model):
    from datetime import datetime
    from app.chats import DiskChats
    title = f'about otters {uuid.uuid4().hex[:8]}'
    DiskChats().save({'id': str(uuid.uuid4()), 'title': title, 'updated': datetime.now().isoformat(timespec='seconds'), 'messages': [
        {'role': 'user', 'content': 'otters?', 'model': 'second', 'jobId': str(uuid.uuid4())}, {'role': 'assistant', 'content': 'Otters!', 'model': 'second'}]})
    page.reload()
    chat_entry(page, title).click()
    expect(page.locator('#modelPill')).to_have_text('Second Writer')


def test_a_finished_batch_keeps_the_picture_you_look_at_and_selects_its_own_only_when_none_is(page):
    title, names = seed_session_with_pictures(1)
    page.reload()
    chat_entry(page, title).click()
    page.locator('#strip .thumb[data-name]').first.click()
    assert page.evaluate("() => focusAfterFinish({ name: 'new picture' })") == names[0]
    page.evaluate('() => setFocus(null)')
    assert page.evaluate("() => focusAfterFinish({ name: 'new picture' })") == 'new picture'


def test_the_input_grows_with_its_text_up_to_two_fifths_of_the_window_then_scrolls_and_has_no_drag_handle(page):
    page.set_viewport_size({'width': 1400, 'height': 1000})
    page.reload()
    input_box = page.locator('#input')
    expect(input_box).to_be_enabled()
    input_box.fill('')
    empty = input_box.evaluate('node => node.offsetHeight')
    input_box.fill('\n'.join(f'line {number}' for number in range(6)))
    six_lines = input_box.evaluate('node => node.offsetHeight')
    input_box.fill('\n'.join(f'line {number}' for number in range(200)))
    long = input_box.evaluate('node => [node.offsetHeight, node.scrollHeight > node.clientHeight]')
    assert 44 <= empty < 70 and six_lines > empty + 80 and long == [400, True]
    input_box.fill('')
    assert input_box.evaluate('node => node.offsetHeight') == empty and page.locator('.composer .resizer').count() == 0


def test_the_open_picture_is_made_taller_by_dragging_the_edge_below_it_and_reset_by_a_double_click(page):
    title, names = seed_session_with_pictures(1)
    page.set_viewport_size({'width': 1600, 'height': 1400})
    page.reload()
    chat_entry(page, title).click()
    page.locator('#strip .thumb[data-name]').first.click()
    picture = page.locator('#focus figure > img')
    picture.evaluate("node => new Promise((done) => { const canvas = document.createElement('canvas'); canvas.width = canvas.height = 2048; node.onload = done; node.src = canvas.toDataURL(); })")
    edge = page.locator('.session-top > .resizer')
    expect(edge).to_be_visible()
    before = [picture.evaluate('node => node.offsetHeight'), page.evaluate("el('log').offsetHeight")]
    box = edge.bounding_box()
    page.mouse.move(box['x'] + box['width'] / 2, box['y'] + box['height'] / 2)
    page.mouse.down()
    page.mouse.move(box['x'] + box['width'] / 2, box['y'] + box['height'] / 2 + 200, steps=8)
    page.mouse.up()
    after = [picture.evaluate('node => node.offsetHeight'), page.evaluate("el('log').offsetHeight")]
    assert after[0] - before[0] == pytest.approx(200, abs=4) and after[1] < before[1] - 150
    edge.dblclick()
    assert picture.evaluate('node => node.offsetHeight') == before[0]
    page.locator('#focus .focus-close').click()
    expect(edge).to_be_hidden()


def test_pictures_of_a_batch_already_saved_are_not_shown_again_as_drawn_previews(page):
    dot = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=='
    page.evaluate(f"""() => {{
        jobs.push({{ id: 'batch-4', state: 'running', session: chatId, text: 'three bears', count: 3, progress: 0.4, saved: 1, previews: ['{dot}#0', '{dot}#1'] }});
        renderStrip();
    }}""")
    expect(page.locator('#strip .thumb.drawn')).to_have_count(1)
    expect(page.locator('#strip .thumb.drawn')).to_have_attribute('data-name', quote(f'{dot}#1', safe=''))
    page.evaluate("() => { jobs = jobs.filter((job) => job.id !== 'batch-4'); renderStrip(); }")


def test_the_full_view_plays_a_slideshow_through_the_gallery_at_the_chosen_speed_and_starts_over(page):
    title, names = seed_session_with_pictures(3)
    page.reload()
    chat_entry(page, title).click()
    page.locator('#strip .thumb[data-name]').first.click()
    page.locator('#strip .thumb[data-name]').first.dblclick()
    expect(page.locator('#fullscreenLabel')).to_contain_text('1 of 3')
    page.locator('#slideshowSpeed').fill('1')
    expect(page.locator('#slideshowSeconds')).to_have_text('1 s')
    page.locator('#slideshowPlay').click()
    expect(page.locator('#fullscreenLabel')).to_contain_text('2 of 3', timeout=2500)
    expect(page.locator('#fullscreenLabel')).to_contain_text('3 of 3', timeout=2500)
    expect(page.locator('#fullscreenLabel')).to_contain_text('1 of 3', timeout=2500)
    page.keyboard.press('Escape')
    assert page.evaluate('slideshowTimer') is None


def test_the_bar_above_the_session_shows_how_much_of_the_models_memory_it_takes_and_when_it_compacts(page, text_models):
    from datetime import datetime
    from app.chats import DiskChats
    model = text_models[0]
    title = f'long talk {uuid.uuid4().hex[:8]}'
    DiskChats().save({'id': str(uuid.uuid4()), 'title': title, 'updated': datetime.now().isoformat(timespec='seconds'), 'messages': [
        {'role': 'user', 'content': 'tell me a lot', 'model': model['id'], 'jobId': 'j1'},
        {'role': 'assistant', 'content': 'A lot.', 'model': model['id'], 'jobId': 'j1', 'tokens': 12800}]})
    page.reload()
    chat_entry(page, title).click()
    context = page.evaluate('activeModel().context')
    expect(page.locator('#topbar')).to_contain_text(f'12.5k of {round(context / 1024)}k used')
    bar = page.locator('#topbar .memory-bar')
    expect(bar).to_be_visible()
    assert abs(float(bar.locator('span').evaluate('(fill) => fill.style.width').rstrip('%')) - 12800 / context * 100) < 0.5
    page.evaluate("() => { liveAnswers['j2'] = { session: chatId, compacting: true }; renderTopbar(); }")
    expect(page.locator('#topbar')).to_contain_text('compacting the session')
    expect(bar).to_have_class(re.compile('compacting'))
    page.evaluate("() => { delete liveAnswers['j2']; renderTopbar(); }")


def test_the_memory_bar_shows_in_the_assistant_chat_too_with_the_model_that_answered(page, text_models):
    model = text_models[0]
    page.evaluate(f"""() => {{ chat = [{{ role: 'user', content: 'hi', model: 'assistant' }},
                                  {{ role: 'assistant', content: 'Hello', model: '{model['id']}', tokens: 2048 }}]; renderTopbar(); }}""")
    expect(page.locator('#topbar .memory-bar')).to_be_visible()
    page.evaluate("() => { chat = [{ role: 'user', content: 'hi' }]; renderTopbar(); }")
    expect(page.locator('#topbar .memory-bar')).to_have_count(0)


@pytest.fixture
def helper_models():
    import app.config
    original = app.config.CONFIG.read_text(encoding='utf-8')
    config = json.loads(original)
    first = next(entry for entry in config['models'].values() if entry['metadata']['kind'] == 'text')
    config['models']['viewer'] = {**first, 'name': 'Picture Viewer', 'metadata': {**first['metadata'], 'kind': 'vision', 'note': 'Describes pictures.'}}
    app.config.CONFIG.write_text(json.dumps(config), encoding='utf-8')
    yield
    app.config.CONFIG.write_text(original, encoding='utf-8')


def test_a_click_on_a_model_that_cannot_chat_says_what_it_is_for_and_keeps_the_picked_model(page, helper_models, text_models):
    page.reload()
    expect(page.locator('#modelPill')).to_have_text(text_models[0]['name'])
    picked = page.locator('#modelPill').inner_text()
    card = page.locator('#models .model.helper', has_text='Picture Viewer')
    card.click()
    expect(page.locator('#switchText')).to_contain_text('Picture Viewer describes uploaded pictures; it does not chat. Settings')
    expect(page.locator('#modelPill')).to_have_text(picked)


def test_a_slash_shows_the_commands_and_tab_takes_the_first_match(page):
    page.locator('#input').fill('')
    page.locator('#input').press_sequentially('/c')
    expect(page.locator('#commandMenu')).to_be_visible()
    expect(page.locator('#commandMenu .command')).to_have_count(2)
    expect(page.locator('#commandMenu')).to_contain_text('/compact')
    expect(page.locator('#commandMenu')).to_contain_text('/clear')
    page.locator('#input').press('Tab')
    expect(page.locator('#input')).to_have_value('/compact')
    page.locator('#input').fill('hello')
    page.locator('#input').dispatch_event('input')
    expect(page.locator('#commandMenu')).to_be_hidden()


def test_an_earlier_prompt_that_starts_the_same_way_is_offered_in_grey_and_tab_takes_it(page):
    unique = uuid.uuid4().hex[:6]
    page.evaluate(f"() => {{ history.chat = [...history.chat, 'draw a lighthouse at night {unique}']; }}")
    page.locator('#input').fill('')
    page.locator('#input').press_sequentially('draw a lig')
    expect(page.locator('#ghost .suggestion')).to_have_text(f'hthouse at night {unique}')
    page.locator('#input').press('Tab')
    expect(page.locator('#input')).to_have_value(f'draw a lighthouse at night {unique}')
    expect(page.locator('#ghost .suggestion')).to_have_count(0)
    page.locator('#input').fill('')
    page.locator('#input').press_sequentially('draw a lix')
    expect(page.locator('#ghost .suggestion')).to_have_count(0)


@pytest.mark.parametrize('leave', ['send', 'history'])
def test_no_grey_suggestion_is_left_behind_when_the_page_changes_the_input_itself(page, leave):
    unique = uuid.uuid4().hex[:6]
    page.evaluate(f"() => {{ history.chat = [...history.chat, 'draw a lighthouse at night {unique}']; }}")
    page.locator('#input').fill('')
    page.locator('#input').press_sequentially('draw a lig')
    expect(page.locator('#ghost .suggestion')).to_be_visible()
    if leave == 'send':
        page.locator('#send').click()
        expect(page.locator('#input')).to_have_value('')
    else:
        page.locator('#input').press('ArrowUp')
        expect(page.locator('#input')).not_to_have_value('draw a lig')
    expect(page.locator('#ghost')).not_to_contain_text('draw a lig')


def test_slash_update_runs_the_whole_update_shows_the_result_and_offers_to_look_further(page, monkeypatch):
    import app.server
    outcome = {'updated': ['llama.cpp', 'ComfyUI'], 'failed': {'Strata': 'its update command ended with code 1: no network'},
               'left': [{'name': 'OpenCode (coding agent)', 'current': '1.19.0', 'newest': '1.19.5', 'how': 'after', 'command': 'npm install -g opencode-ai@1.19.5'}]}
    monkeypatch.setattr(app.server, 'update_everything', lambda: outcome)
    opened = []
    monkeypatch.setattr(app.server, 'open_terminal', lambda request: opened.append(request) or {'opened': True, 'id': 'further', 'name': 'Assistant · coder'})
    monkeypatch.setattr(app.server, 'terminal_list', lambda: [{'id': 'further', 'name': 'Assistant · coder', 'number': 8, 'ended': False, 'agentState': 'answering'}] if opened else [])
    send(page, '/update')
    answer = page.locator('#log .message.model').last
    expect(answer).to_contain_text('✓ Updated: llama.cpp, ComfyUI')
    expect(answer).to_contain_text('✗ Strata: its update command ended with code 1: no network')
    expect(answer).to_contain_text('npm install -g opencode-ai@1.19.5')
    answer.locator('[data-look-further]').click()
    expect(answer.locator('[data-open-session="further"]')).to_contain_text('#8')
    assert 'look-for-updates' in opened[0]['assistant']


@pytest.fixture
def autocomplete_model():
    import app.config
    original = app.config.CONFIG.read_text(encoding='utf-8')
    config = json.loads(original)
    first = next(entry for entry in config['models'].values() if entry['metadata']['kind'] == 'text')
    config['models']['suggester'] = {**first, 'name': 'Suggester', 'metadata': {**first['metadata'], 'kind': 'autocomplete', 'note': 'Suggests what you type next.'}}
    app.config.CONFIG.write_text(json.dumps(config), encoding='utf-8')
    yield
    app.config.CONFIG.write_text(original, encoding='utf-8')


def test_after_an_answer_the_next_prompts_are_offered_and_a_click_puts_one_in_the_input(page, autocomplete_model, text_models):
    page.reload()
    page.locator('#models .model', has_text=text_models[0]['name']).first.click()
    send(page, 'tell me about lighthouses')
    chips = page.locator('#followUps .follow-up')
    expect(chips).to_have_count(3)
    expect(chips.first).to_have_text('Make it bigger')
    chips.nth(1).click()
    expect(page.locator('#input')).to_have_value('Now in blue')
    expect(page.locator('#followUps')).to_be_hidden()


def test_a_pause_while_typing_shows_the_models_rest_in_grey_and_tab_takes_it(page, autocomplete_model):
    page.reload()
    page.locator('#input').fill('')
    page.locator('#input').press_sequentially('draw a cat zz')
    expect(page.locator('#ghost .suggestion')).to_have_text(' on a sofa')
    page.locator('#input').press('Tab')
    expect(page.locator('#input')).to_have_value('draw a cat zz on a sofa')


@pytest.fixture
def voice(monkeypatch):
    import app.server
    calls = {'heard': [], 'spoken': []}
    monkeypatch.setattr(app.server, 'voice_status', lambda: {'hear': True, 'speak': True})
    monkeypatch.setattr(app.server, 'hear', lambda wav: calls['heard'].append(wav) or 'tell me about lighthouses')
    monkeypatch.setattr(app.server, 'speak', lambda text: calls['spoken'].append(text) or b'')
    return calls


def test_a_spoken_prompt_is_sent_and_its_answer_is_read_aloud(page, voice, text_models):
    page.reload()
    page.locator('#models .model', has_text=text_models[0]['name']).first.click()
    page.locator('#talk').click()
    expect(page.locator('#talk')).to_have_class(re.compile('listening'))
    page.wait_for_timeout(600)
    page.locator('#talk').click()
    expect(page.locator('#log .message.model').last).to_contain_text('Answer to: tell me about lighthouses')
    page.wait_for_timeout(500)
    assert voice['heard'][0][:4] == b'RIFF' and len(voice['heard'][0]) > 44 * 100
    assert voice['spoken'] and 'tell me about lighthouses' in voice['spoken'][0]


def test_the_speaker_under_an_answer_reads_it_aloud(page, voice):
    send(page, 'what is a lighthouse')
    expect(page.locator('#log .message.model').last).to_contain_text('Answer to: what is a lighthouse')
    page.reload()
    page.locator('#log [data-read-aloud]').last.click()
    page.wait_for_timeout(500)
    assert voice['spoken'] and 'what is a lighthouse' in voice['spoken'][-1]


def test_phone_link_in_settings_shows_the_link_on_top_and_not_behind_settings(page):
    page.evaluate('openSettings()')
    page.locator('#settingsBody button', has_text='Phone link').click()
    link = page.locator('#phoneBody .phone-link').first
    expect(link).to_contain_text('https://')
    expect(link).to_contain_text('?key=')
    on_top = link.evaluate('(box) => { const area = box.getBoundingClientRect(); return box.contains(document.elementFromPoint(area.x + area.width / 2, area.y + area.height / 2)); }')
    assert on_top


def test_a_private_window_lists_no_saved_agent_sessions(page, monkeypatch):
    import app.server
    saved = {'id': '00000000-0000-4000-8000-0000000000a1', 'number': 9, 'title': 'Refactor the parser', 'agent': 'opencode', 'model': 'writer',
             'folder': 'C:/projects/parser', 'updated': '2026-11-04T23:17'}
    monkeypatch.setattr(app.server, 'saved_sessions', lambda: [saved])
    page.reload()
    expect(page.locator('#chats [data-session]', has_text='Refactor the parser')).to_have_count(1)
    page.evaluate('setPrivate(true)')
    expect(page.locator('body')).to_have_class(re.compile('private'))
    expect(page.locator('#chats [data-session]', has_text='Refactor the parser')).to_have_count(0)
    page.evaluate('setPrivate(false)')
    expect(page.locator('#chats [data-session]', has_text='Refactor the parser')).to_have_count(1)


def choose(page, element, value):
    page.evaluate(f"() => {{ el('{element}').value = '{value}'; el('{element}').dispatchEvent(new Event('change', {{ bubbles: true }})); }}")


def open_render_settings(page):
    if page.locator('#renderPanel').is_hidden():
        page.locator('#renderChip').click()
    expect(page.locator('#renderPanel')).to_be_visible()


def pick_drawing_model(page, name):
    open_render_settings(page)
    page.locator('.render-model', has_text=name).click()


def slide(page, element, value):
    page.evaluate(f"() => {{ el('{element}').value = '{value}'; el('{element}').dispatchEvent(new Event('input', {{ bubbles: true }})); }}")


@pytest.fixture
def picture_session(page, picture_model):
    title, names = seed_session_with_pictures(2)
    page.reload()
    chat_entry(page, title).click()
    page.evaluate('selectModel(imageModel().id)')
    yield names
    page.evaluate("() => localStorage.removeItem('llocal-picture-options')")


def test_render_settings_show_steps_guidance_and_sampler_for_moss_and_qwen_in_full_each_with_its_own_values_and_name_the_fixed_ones(page, picture_session):
    open_render_settings(page)
    for field in ('#stepsField', '#cfgField', '#samplerField', '#seedField'):
        expect(page.locator(field)).to_be_visible()
    for hidden in ('#samplingNote', '#denoiseField', '#qwenEditNote', '#combineNote', '#storyNote'):
        expect(page.locator(hidden)).to_be_hidden()
    expect(page.locator('#renderSummary')).to_have_text('MOSS · 25 steps · CFG 2.5 · cache')
    slide(page, 'steps', '33')
    expect(page.locator('#stepsValue')).to_have_text('33')
    expect(page.locator('#renderSummary')).to_have_text('MOSS · 33 steps · CFG 2.5 · cache')
    page.locator('#stepCache').uncheck()
    expect(page.locator('#renderSummary')).to_have_text('MOSS · 33 steps · CFG 2.5')
    pick_drawing_model(page, 'MOSS · fast')
    expect(page.locator('#stepsField')).to_be_hidden()
    expect(page.locator('#cacheField')).to_be_hidden()
    expect(page.locator('#samplingNote')).to_contain_text('4 steps · CFG 1 · euler')
    choose(page, 'shape', 'custom')
    page.locator('#customWidth').fill('1536')
    page.locator('#customHeight').fill('1536')
    page.locator('#customHeight').dispatch_event('change')
    expect(page.locator('#renderSummary')).to_have_text('MOSS fast · 6 steps')
    choose(page, 'shape', '1024x1024')
    expect(page.locator('#renderSummary')).to_have_text('MOSS fast · 4 steps')
    pick_drawing_model(page, 'Qwen-Image · Turbo')
    expect(page.locator('#samplingNote')).to_contain_text('8 steps · CFG 1')
    expect(page.locator('#renderSummary')).to_have_text('Qwen · 8 steps')
    pick_drawing_model(page, 'Qwen-Image · full')
    for field in ('#stepsField', '#cfgField', '#samplerField', '#samplingNote'):
        expect(page.locator(field)).to_be_visible()
    expect(page.locator('#cacheField')).to_be_hidden()
    expect(page.locator('#samplingNote')).to_contain_text('CFG 2 over-sharpens')
    expect(page.locator('#renderSummary')).to_have_text('Qwen full · 40 steps · CFG 1')
    estimate = page.locator('#renderEstimate').text_content()
    slide(page, 'cfg', '2')
    expect(page.locator('#renderSummary')).to_have_text('Qwen full · 40 steps · CFG 2')
    assert page.locator('#renderEstimate').text_content() != estimate
    pick_drawing_model(page, 'MOSS · detailed')
    expect(page.locator('#stepsValue')).to_have_text('33')
    expect(page.locator('#renderSummary')).to_have_text('MOSS · 33 steps · CFG 2.5')
    pick_drawing_model(page, 'Qwen-Image · full')
    expect(page.locator('#renderSummary')).to_have_text('Qwen full · 40 steps · CFG 2')
    page.route('**/api/picture', lambda route: route.fulfill(json={'error': 'not drawn in this test'}))
    page.keyboard.press('Escape')
    with page.expect_request('**/api/picture') as sent:
        send(page, 'a harbour at dusk')
    body = sent.value.post_data_json
    assert (body['pictureModel'], body['steps'], body['cfg'], body['sampler'], body['cache']) == ('qwen-full', 40, 2, 'euler', False)
    page.unroute('**/api/picture')
    pick_drawing_model(page, 'MOSS · detailed')
    page.keyboard.press('Escape')
    expect(page.locator('#renderPanel')).to_be_hidden()


def test_changing_a_picture_offers_denoise_with_moss_and_an_edit_note_with_qwen(page, picture_session):
    page.locator('#strip .thumb[data-name]').first.click()
    open_render_settings(page)
    expect(page.locator('#denoiseField')).to_be_visible()
    expect(page.locator('#renderSummary')).to_contain_text('denoise 0.85')
    slide(page, 'changeStrength', '0.6')
    expect(page.locator('#denoiseHint')).to_contain_text('Keeps the layout')
    expect(page.locator('#seedHint')).to_contain_text("picture's own seed")
    pick_drawing_model(page, 'Qwen-Image · Turbo')
    expect(page.locator('#denoiseField')).to_be_hidden()
    expect(page.locator('#qwenEditNote')).to_be_visible()
    expect(page.locator('#renderSummary')).to_have_text('Qwen · 8 steps · edit')
    page.route('**/api/picture', lambda route: route.fulfill(json={'error': 'not drawn in this test'}))
    with page.expect_request('**/api/picture') as sent:
        send(page, 'make it night')
    body = sent.value.post_data_json
    assert body['pictureModel'] == 'qwen' and body['changeStrength'] is None and body['edit'] == picture_session[0]
    page.unroute('**/api/picture')


def test_video_hides_the_render_settings_a_story_explains_its_later_scenes_and_combining_is_always_qwen_turbo_or_full(page, picture_session):
    open_render_settings(page)
    choose(page, 'output', 'mp4')
    expect(page.locator('#renderChip')).to_be_hidden()
    expect(page.locator('#renderPanel')).to_be_hidden()
    choose(page, 'output', 'story')
    open_render_settings(page)
    expect(page.locator('#storyNote')).to_be_visible()
    choose(page, 'output', 'png')
    page.evaluate(f"() => {{ references = {picture_session!r}; renderSession(); }}")
    open_render_settings(page)
    expect(page.locator('#combineNote')).to_be_visible()
    expect(page.locator('#seedField')).to_be_hidden()
    expect(page.locator('[name="pictureModelChoice"][value="qwen"]')).to_be_checked()
    expect(page.locator('[name="pictureModelChoice"][value="moss"]')).to_be_disabled()
    pick_drawing_model(page, 'Qwen-Image · full')
    expect(page.locator('[name="pictureModelChoice"][value="qwen-full"]')).to_be_checked()
    expect(page.locator('#renderSummary')).to_have_text('Qwen full · 40 steps · CFG 1')
    page.locator('.render-model', has_text='Qwen-Image · Turbo').click()
    page.evaluate('() => { references = []; renderSession(); }')
    expect(page.locator('[name="pictureModelChoice"][value="qwen"]')).to_be_checked()
    expect(page.locator('[name="pictureModelChoice"][value="moss"]')).to_be_enabled()


def test_a_remembered_model_that_no_longer_exists_falls_back_to_moss_detailed(page, picture_session):
    page.evaluate("() => localStorage.setItem('llocal-picture-options', JSON.stringify({ pictureModel: 'gone-model' }))")
    page.reload()
    page.wait_for_function('() => imageModel()')
    page.evaluate('selectModel(imageModel().id)')
    open_render_settings(page)
    expect(page.locator('#renderSummary')).to_have_text('MOSS · 25 steps · CFG 2.5 · cache')


def test_a_fixed_seed_and_moss_settings_are_sent_and_remembered_and_defaults_reset_them(page, picture_session):
    open_render_settings(page)
    expect(page.locator('#seed')).to_be_disabled()
    page.locator('#fixedSeed').check()
    page.locator('#seed').fill('1234')
    slide(page, 'cfg', '4')
    page.locator('#sampler').select_option('dpmpp_2m')
    expect(page.locator('#renderSummary')).to_have_text('MOSS · 25 steps · CFG 4 · cache · seed 1234')
    page.route('**/api/picture', lambda route: route.fulfill(json={'error': 'not drawn in this test'}))
    with page.expect_request('**/api/picture') as sent:
        send(page, 'a fox')
    body = sent.value.post_data_json
    assert (body['pictureModel'], body['steps'], body['cfg'], body['sampler'], body['cache'], body['seed']) == ('moss', 25, 4, 'dpmpp_2m', True, 1234)
    page.unroute('**/api/picture')
    page.reload()
    open_render_settings(page)
    expect(page.locator('#fixedSeed')).to_be_checked()
    assert page.evaluate("[el('seed').value, el('cfg').value, el('sampler').value]") == ['1234', '4', 'dpmpp_2m']
    page.locator('#renderReset').click()
    expect(page.locator('#renderSummary')).to_have_text('MOSS · 25 steps · CFG 2.5 · cache')
    expect(page.locator('#fixedSeed')).not_to_be_checked()


def test_the_picture_options_are_remembered_on_this_device_and_selecting_a_picture_keeps_them(page):
    title, names = seed_session_with_pictures(1)
    choose(page, 'promptHelp', 'creative')
    choose(page, 'shape', '768x1344')
    choose(page, 'count', '4')
    page.reload()
    assert page.evaluate("[el('promptHelp').value, el('shape').value, el('count').value]") == ['creative', '768x1344', '4']
    chat_entry(page, title).click()
    page.locator('#strip .thumb[data-name]').first.click()
    assert page.evaluate("el('promptHelp').value") in ('creative', 'details')
    assert page.evaluate("el('shape').value") == 'keep'
    page.evaluate('setFocus(null)')
    assert page.evaluate("el('shape').value") == '768x1344'
    page.evaluate("() => localStorage.removeItem('llocal-picture-options')")


def test_without_remembered_options_the_pc_draws_landscape_and_the_phone_portrait(page):
    page.evaluate("() => localStorage.removeItem('llocal-picture-options')")
    page.reload()
    assert page.evaluate("el('shape').value") == '1344x768'
    page.set_viewport_size({'width': 400, 'height': 800})
    page.reload()
    assert page.evaluate("el('shape').value") == '768x1344'
    page.set_viewport_size({'width': 1400, 'height': 900})


def test_another_windows_private_picture_jobs_never_show_as_loading_pictures_in_an_empty_session(page):
    private_job = {'jobId': '5ec2e7a0-0000-4000-8000-0000000000b2', 'model': 'moss', 'kind': 'picture', 'started': 1.0, 'progress': 0.3, 'state': 'running',
                   'text': 'private', 'session': None, 'stage': None, 'private': True}
    page.route('**/api/jobs', lambda route: route.fulfill(json=[private_job]))
    page.evaluate('newChat()')
    page.evaluate('syncJobs()')
    page.wait_for_timeout(500)
    assert page.evaluate('jobs.length') == 0 and page.evaluate('runningPictureJobs().length') == 0
    expect(page.locator('#queue [data-queue]')).to_have_count(1)
    page.unroute('**/api/jobs')


def test_a_page_opening_on_an_empty_session_picks_the_model_that_is_already_loaded(page, second_text_model):
    loaded, other = second_text_model
    page.evaluate(f"() => localStorage.setItem('llocal-state', JSON.stringify({{ chatId: null, activeId: '{other['id']}', focus: null, focusIgnored: false, references: [] }}))")
    page.reload()
    expect(page.locator('#modelPill')).to_have_text(loaded['name'])
    assert page.evaluate('activeId') == loaded['id']



@pytest.fixture
def picture_model():
    import app.config
    original = app.config.CONFIG.read_text(encoding='utf-8')
    config = json.loads(original)
    first = next(entry for entry in config['models'].values() if entry['metadata']['kind'] == 'text')
    config['models']['pictures'] = {**first, 'name': 'Picture Maker', 'metadata': {**first['metadata'], 'kind': 'image', 'note': 'Draws pictures.'}}
    app.config.CONFIG.write_text(json.dumps(config), encoding='utf-8')
    yield
    app.config.CONFIG.write_text(original, encoding='utf-8')


def test_a_prompt_block_in_an_answer_offers_use_as_prompt_which_puts_it_into_a_new_picture_prompt(page, picture_model):
    page.reload()
    page.evaluate("""() => { chat = [{ role: 'user', content: 'write me a prompt' },
        { role: 'assistant', content: 'Here it is:\\n\\n```prompt\\nA lighthouse at night, waves, no text\\n```' }]; renderLog(); }""")
    page.locator('#log [data-use-prompt]').click()
    expect(page.locator('#input')).to_have_value('A lighthouse at night, waves, no text')
    assert page.evaluate('pictureMode()') and page.evaluate('selection().length') == 0
