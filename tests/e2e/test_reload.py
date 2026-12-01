"""F5 reloads the page and the device comes back where it was left: unsent input, open chat, picked model."""
import uuid

import pytest
from playwright.sync_api import expect

from llocal_page import HOLD, answer_under, chat_entry, queue_row, send, wait_until_the_open_chat_is_remembered

pytestmark = pytest.mark.e2e


def test_reload_keeps_the_unsent_input_the_open_chat_and_the_picked_model(page, text_models):
    picked = text_models[-1]['name']
    page.locator('aside .model').filter(has_text=picked).first.click()
    expect(page.locator('#modelPill')).to_have_text(picked)
    prompt = f'remember me {uuid.uuid4()}'
    send(page, prompt)
    expect(answer_under(page, prompt)).to_contain_text(f'Answer to: {prompt}')
    wait_until_the_open_chat_is_remembered(page)
    page.locator('#input').fill('half a thought')

    with page.expect_navigation():
        page.keyboard.press('F5')

    expect(page.locator('#input')).to_have_value('half a thought')
    expect(answer_under(page, prompt)).to_contain_text(f'Answer to: {prompt}')
    expect(chat_entry(page, prompt)).to_contain_class('selected')
    expect(page.locator('#modelPill')).to_have_text(picked)


def test_reload_while_the_first_answer_runs_reopens_its_chat_and_the_answer_lands_there(page, fake_swap):
    prompt = f'{HOLD} still running {uuid.uuid4()}'
    send(page, prompt)
    expect(queue_row(page, prompt)).to_contain_class('running')

    with page.expect_navigation():
        page.keyboard.press('F5')
    fake_swap.release.set()

    expect(answer_under(page, prompt)).to_contain_text(f'Answer to: {prompt}')
