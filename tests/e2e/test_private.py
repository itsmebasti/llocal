"""The private session: the switch, purple bar, nothing saved, one device only."""
import uuid

import pytest
from playwright.sync_api import expect

from app.config import CHATS, HISTORY
from llocal_page import queue_row, HOLD, answer_under, chat_entry, is_purple, send, turn_private_on

pytestmark = pytest.mark.e2e


def test_private_session_turns_the_bar_purple_saves_nothing_and_is_wiped_at_the_end(page):
    turn_private_on(page)
    assert is_purple(page.locator('.topbar').evaluate('node => getComputedStyle(node).backgroundColor'))

    prompt = f'unshared {uuid.uuid4()}'
    send(page, prompt)
    expect(answer_under(page, prompt)).to_contain_text(f'Answer to: {prompt}')
    expect(chat_entry(page, prompt)).to_be_visible()
    page.locator('#input').fill('an unsent unshared')
    assert not any(prompt in path.read_text(encoding='utf-8') for path in CHATS.glob('*.json'))
    assert not HISTORY.exists() or prompt not in HISTORY.read_text(encoding='utf-8')
    assert page.evaluate("localStorage.getItem('llocal-draft')") == ''
    assert page.evaluate("localStorage.getItem('llocal-state')") == ''

    page.locator('#endPrivate').click()
    expect(page.locator('body')).not_to_contain_class('private')
    expect(chat_entry(page, prompt)).to_have_count(0)
    page.reload()
    expect(chat_entry(page, prompt)).to_have_count(0)


def test_private_session_belongs_to_one_device(open_page):
    private_device = open_page()
    turn_private_on(private_device)
    prompt = f'only here {uuid.uuid4()}'
    send(private_device, prompt)
    expect(chat_entry(private_device, prompt)).to_be_visible()

    other_device = open_page()
    expect(other_device.locator('body')).not_to_contain_class('private')
    expect(chat_entry(other_device, prompt)).to_have_count(0)
    expect(private_device.locator('body')).to_contain_class('private')



def test_a_second_window_of_the_same_browser_stays_public_and_sees_private_jobs_only_as_blocks(page, fake_swap):
    turn_private_on(page)
    unshared = f'{HOLD} unshared {uuid.uuid4()}'
    send(page, unshared)
    other = page.context.new_page()
    other.on('dialog', lambda dialog: dialog.accept())
    other.goto('/')
    expect(other.locator('#input')).to_be_enabled()
    expect(other.locator('body')).not_to_contain_class('private')
    expect(other.locator('#chats .chat-entry[data-chat]').filter(has_text=unshared)).to_have_count(0)
    row = other.locator('#queue .queue-row.private')
    expect(row).to_have_count(1)
    expect(row).to_contain_text('private')
    expect(row).not_to_contain_text('unshared')
    expect(queue_row(page, unshared)).to_contain_class('running')
    fake_swap.release.set()
    other.close()
