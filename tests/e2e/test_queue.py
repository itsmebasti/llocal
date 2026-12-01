"""The one queue: typing while a job runs, the queue panel, and stopping waiting and running jobs."""
import uuid

import pytest
from playwright.sync_api import expect

from llocal_page import HOLD, answer_under, queue_row, send

pytestmark = pytest.mark.e2e


def test_input_never_waits_while_a_job_runs_and_each_answer_lands_under_its_prompt(page, fake_swap):
    first = f'{HOLD} first {uuid.uuid4()}'
    second = f'second {uuid.uuid4()}'
    send(page, first)
    expect(queue_row(page, first)).to_contain_class('running')

    expect(page.locator('#input')).to_be_enabled()
    send(page, second)
    expect(page.locator('#log .message.user', has_text=second)).to_be_visible()
    expect(queue_row(page, second)).to_be_visible()

    fake_swap.release.set()
    expect(answer_under(page, first)).to_contain_text(f'Answer to: {first}')
    expect(answer_under(page, second)).to_contain_text(f'Answer to: {second}')


def test_queue_names_each_job_and_its_model_and_reorders_the_waiting_ones(page, text_models):
    running, later, last = f'{HOLD} running {uuid.uuid4()}', f'later {uuid.uuid4()}', f'last {uuid.uuid4()}'
    send(page, running)
    expect(queue_row(page, running)).to_contain_class('running')
    send(page, later)
    send(page, last)
    rows = page.locator('#queue .queue-row')
    expect(rows).to_have_count(3)
    for row in rows.all():
        expect(row).to_contain_text(text_models[0]['name'])
    expect(rows.nth(1)).to_contain_text(later)
    expect(rows.nth(2)).to_contain_text(last)

    queue_row(page, later).locator('[data-move="1"]').click()
    expect(rows.nth(0)).to_contain_text(running)
    expect(rows.nth(1)).to_contain_text(last)
    expect(rows.nth(2)).to_contain_text(later)


def test_stopping_a_waiting_job_removes_it_and_its_prompt(page, fake_swap):
    running, stopped = f'{HOLD} running {uuid.uuid4()}', f'stopped {uuid.uuid4()}'
    send(page, running)
    expect(queue_row(page, running)).to_contain_class('running')
    send(page, stopped)
    queue_row(page, stopped).locator('[data-stop]').click()
    expect(queue_row(page, stopped)).to_have_count(0)

    fake_swap.release.set()
    expect(answer_under(page, running)).to_contain_text(f'Answer to: {running}')
    expect(page.locator('#log .message', has_text=stopped)).to_have_count(0)
    expect(page.locator('#queue')).to_be_hidden()


def test_ai_stopped_waiting_prompt_goes_back_into_the_input(page):
    running, stopped = f'{HOLD} running {uuid.uuid4()}', f'stopped {uuid.uuid4()}'
    send(page, running)
    expect(queue_row(page, running)).to_contain_class('running')
    send(page, stopped)
    queue_row(page, stopped).locator('[data-stop]').click()
    expect(page.locator('#input')).to_have_value(stopped)


def test_stopping_a_running_answer_frees_the_queue_for_the_next_prompt(page):
    running, after = f'{HOLD} running {uuid.uuid4()}', f'after {uuid.uuid4()}'
    send(page, running)
    expect(queue_row(page, running)).to_contain_class('running')
    queue_row(page, running).locator('[data-stop]').click()
    expect(page.locator('#queue')).to_be_hidden()

    send(page, after)
    expect(answer_under(page, after)).to_contain_text(f'Answer to: {after}')


def test_under_serving_at_each_loaded_model_names_its_handle_port_and_state_and_its_name_jumps_to_its_card(page, text_models, fake_swap):
    prompt = f'{HOLD} held {uuid.uuid4()}'
    send(page, prompt)
    expect(queue_row(page, prompt)).to_contain_class('running')

    expect(page.locator('aside .swap-address + #servedModels + #queue .queue-row')).to_contain_text(prompt)
    served = page.locator('#servedModels .served-model')
    expect(served).to_have_count(1)
    expect(served.locator('.served-name')).to_have_text(text_models[0]['name'])
    expect(served.locator('.status')).to_have_text('working')
    port = page.locator('#models .model', has_text=text_models[0]['name']).locator('.model-address').inner_text().split('port ')[1]
    expect(served.locator('.served-address')).to_contain_text(f"{text_models[0]['id']} · port {port}")
    card = page.locator('#models .model', has_text=text_models[0]['name'])
    page.evaluate("document.querySelector('aside').scrollTop = 10000")
    served.locator('.served-name').click()
    expect(card).to_be_in_viewport()
    fake_swap.release.set()
    expect(served.locator('.status')).to_have_text('idle')


def test_chat_cards_show_the_running_and_waiting_jobs_and_a_new_answer_since_the_last_visit(page, fake_swap):
    first = f'{HOLD} first {uuid.uuid4()}'
    send(page, first)
    expect(queue_row(page, first)).to_contain_class('running')
    card = page.locator('#chats .chat-entry[data-chat]').filter(has_text=first)
    expect(card.locator('.chat-state.running')).to_be_visible()
    card = page.locator(f'#chats .chat-entry[data-chat="{card.get_attribute("data-chat")}"]')
    send(page, f'second {uuid.uuid4()}')
    expect(card.locator('.chat-state.waiting')).to_contain_text('1 waiting')
    page.locator('#chats [data-new-chat]').click()
    fake_swap.release.set()
    expect(card.locator('.chat-state')).to_have_count(0)
    expect(card.locator('.unread')).to_be_visible()
    card.click()
    expect(card.locator('.unread')).to_have_count(0)


def test_a_queue_row_opens_its_session_at_the_prompt(page, fake_swap):
    held = f'{HOLD} held {uuid.uuid4()}'
    send(page, held)
    expect(queue_row(page, held)).to_contain_class('running')
    page.locator('#chats [data-new-chat]').click()
    expect(page.locator('#log .message.user', has_text=held)).to_have_count(0)
    queue_row(page, held).locator('.queue-text').click()
    expect(page.locator('#log .message.user', has_text=held)).to_be_visible()
    expect(page.locator('#log .message.user.spotlight', has_text=held)).to_have_count(1)
    fake_swap.release.set()


def test_the_model_on_the_graphics_card_is_listed_first_then_the_persistent_helpers_which_start_on_click_and_each_loaded_one_stops(page, text_models):
    loaded = {'yes': True}

    def models(route):
        listed = [{**model, 'status': 'stopped'} for model in route.fetch().json()]
        main = {**next(model for model in listed if model['id'] == text_models[0]['id']), 'status': 'ready', 'memory': {'gpu': 6000, 'ram': 0, 'files': 6000, 'gpuTotal': 16384}}
        helper = {**main, 'id': 'autocomplete', 'name': 'Helper autocomplete', 'kind': 'autocomplete', 'port': 8092, 'persistent': True,
                  'status': 'ready' if loaded['yes'] else 'stopped', 'memory': {'gpu': 0, 'ram': 1100, 'files': 1200}}
        embed = {**helper, 'id': 'embed', 'name': 'Helper embeddings', 'kind': 'embedding', 'port': 8091, 'status': 'stopped', 'memory': None}
        others = [model for model in listed if model['id'] != main['id']]
        route.fulfill(json=[helper, embed, main if loaded['yes'] else {**main, 'status': 'stopped'}, *others])
    page.route('**/api/models', models)
    served = page.locator('#servedModels .served-model')
    expect(served.locator('.served-name')).to_have_text([text_models[0]['name'], 'Helper autocomplete', 'Helper embeddings'])
    expect(served.nth(0).locator('.served-address')).to_contain_text(f"{text_models[0]['id']} · port ")
    expect(served.nth(0).locator('.served-address')).to_contain_text(' · GPU')
    expect(served.nth(1).locator('.served-address')).to_have_text('autocomplete · port 8092 · CPU')
    expect(served.nth(2).locator('[data-start-model]')).to_have_text('starts on first use')
    expect(served.nth(2).locator('.served-address')).to_have_text('embed · port 8091')
    sent = []

    def record(route):
        sent.append((route.request.url.rsplit('/', 1)[1], route.request.post_data_json['id']))
        route.fulfill(json={'ok': True})
    for action in ('start', 'stop'):
        page.route(f'**/api/{action}', record)
    served.nth(2).locator('[data-start-model]').click()
    served.nth(1).locator('[data-stop-model]').click()
    expect(served.locator('[data-stop-model]')).to_have_count(2)
    page.wait_for_timeout(300)
    assert sent == [('start', 'embed'), ('stop', 'autocomplete')]
    for action in ('start', 'stop'):
        page.unroute(f'**/api/{action}')
    loaded['yes'] = False
    expect(served.locator('.served-name')).to_have_text(['Helper autocomplete', 'Helper embeddings'])
    page.unroute('**/api/models')


def test_stopping_the_picked_model_leaves_no_model_picked_until_one_is_picked_again(page, text_models):
    prompt = f'loads it {uuid.uuid4()}'
    send(page, prompt)
    card = page.locator('#models .model', has_text=text_models[0]['name'])
    expect(card.locator('.status')).to_have_text('ready')
    expect(card).to_contain_class('active')
    card.get_by_role('button', name='Stop').click()
    expect(card).not_to_contain_class('active')
    expect(page.locator('#modelPill')).to_have_text('Pick a model')
    page.wait_for_timeout(2500)
    expect(card).not_to_contain_class('active')


def test_a_click_on_a_queue_row_counts_while_the_queue_is_redrawn_with_a_new_stage(page, fake_swap):
    held = f'{HOLD} held {uuid.uuid4()}'
    send(page, held)
    expect(queue_row(page, held)).to_contain_class('running')
    page.locator('#chats [data-new-chat]').click()
    box = queue_row(page, held).locator('.queue-text').bounding_box()
    page.mouse.move(box['x'] + 5, box['y'] + 5)
    page.mouse.down()
    page.evaluate("serverQueue = serverQueue.map((job) => ({ ...job, stage: 'drawing 3/25' })); renderQueue()")
    page.mouse.up()
    expect(page.locator('#log .message.user.spotlight', has_text=held)).to_have_count(1)
    expect(queue_row(page, held).locator('.queue-stage')).to_have_text('drawing 3/25')
    fake_swap.release.set()


def test_a_cards_memory_is_one_bar_of_the_graphics_card_with_its_free_part_then_ram_and_ssd(open_page, text_models, monkeypatch):
    import app.models
    monkeypatch.setitem(app.models.memory, text_models[0]['id'], {'gpu': 6144, 'ram': 2048, 'gpuTotal': 16384, 'ramTotal': 32768})
    monkeypatch.setattr(app.models, 'model_files_size', lambda entry: 10240)
    card = open_page().locator('#models .model', has_text=text_models[0]['name'])
    parts = card.locator('.memory-stack i')
    expect(parts).to_have_count(4)
    assert parts.evaluate_all('parts => parts.map(part => part.style.width)') == ['30%', '50%', '10%', '10%']
    expect(card.locator('.memory-legend span')).to_have_text(['GPU 6.0 GB', 'free 10.0 GB', 'RAM 2.0 GB', 'SSD 2.0 GB'])
    assert '16.0 GB' in card.locator('.memory-legend span').first.get_attribute('title')
