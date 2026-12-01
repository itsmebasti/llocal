"""The phone layout: composer on screen, panels as drawers, the sticky picture strip, and the purple lock."""
from datetime import datetime
import base64
import uuid

import pytest
from playwright.sync_api import expect

from app.chats import DiskChats
from app.pictures import DiskPictures
from llocal_page import PHONE, chat_entry, is_purple, turn_private_on

pytestmark = pytest.mark.e2e

ONE_PIXEL_PNG = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==')


@pytest.fixture
def phone(open_page):
    return open_page(**PHONE)


def test_phone_keeps_the_composer_on_screen_and_the_panels_in_drawers(phone):
    expect(phone.locator('#input')).to_be_in_viewport()
    expect(phone.locator('#send')).to_be_in_viewport()
    expect(phone.locator('aside')).not_to_be_in_viewport()
    expect(phone.locator('#chatList')).not_to_be_in_viewport()

    phone.locator('.topbar .drawer-button[data-drawer="aside"]').tap()
    expect(phone.locator('aside')).to_be_in_viewport()
    assert phone.locator('aside').bounding_box()['width'] == phone.viewport_size['width']
    expect(phone.locator('.status-bar .settings-button')).to_be_in_viewport()
    phone.locator('aside [data-close-drawer]').tap()
    expect(phone.locator('aside')).not_to_be_in_viewport()

    phone.locator('.topbar [data-drawer="side"]').tap()
    expect(phone.locator('#chatList')).to_be_in_viewport()


def test_phone_enter_makes_a_new_line_instead_of_sending(phone):
    phone.locator('#input').tap()
    phone.keyboard.type('first line')
    phone.keyboard.press('Enter')
    phone.keyboard.type('second line')
    expect(phone.locator('#input')).to_have_value('first line\nsecond line')
    expect(phone.locator('#log .message.user')).to_have_count(0)


def test_phone_picture_strip_stays_at_the_top_while_the_chat_scrolls(open_page):
    title = f'lighthouse {uuid.uuid4()}'
    seed_chat_with_a_picture(title)
    phone = open_page(**PHONE)
    phone.locator('.topbar [data-drawer="side"]').tap()
    chat_entry(phone, title).tap()
    strip = phone.locator('#strip')
    expect(strip.locator('.thumb')).to_have_count(1)

    scrolled = phone.locator('#chatScroll').evaluate('node => { node.scrollTop = node.scrollHeight; return node.scrollTop; }')
    assert scrolled > 0
    expect(strip).to_be_in_viewport()
    strip_top = strip.bounding_box()['y']
    scroll_top = phone.locator('#chatScroll').bounding_box()['y']
    assert abs(strip_top - scroll_top) < 2


def test_phone_private_session_shows_a_purple_lock_that_opens_end_private_session(phone):
    turn_private_on(phone)
    lock = phone.locator('.private-lock')
    expect(lock).to_be_visible()
    assert is_purple(lock.evaluate('node => getComputedStyle(node).backgroundColor'))

    lock.tap()
    expect(phone.locator('aside')).to_be_in_viewport()
    phone.get_by_role('button', name='End private session').tap()
    expect(phone.locator('body')).not_to_contain_class('private')
    expect(lock).to_be_hidden()


def test_phone_fits_long_code_tables_and_the_composer_row_to_the_screen(open_page):
    title = f'wide answer {uuid.uuid4()}'
    long_line = 'config = load_config()["models"]["devstral"]["metadata"]["download"]["file"]  # ' + 'x' * 120
    table = '| Model | Context | Note |\n|---|---|---|\n| devstral | 32768 | ' + 'dense coding model, ' * 8 + '|'
    answer = f'Here it is:\n```python\n{long_line}\n```\nand a table:\n\n{table}\n\nand a short sentence after it.'
    DiskChats().save({'id': str(uuid.uuid4()), 'title': title, 'updated': datetime.now().isoformat(timespec='seconds'), 'messages': [
        {'role': 'user', 'content': 'show me the line', 'model': 'any', 'jobId': str(uuid.uuid4())},
        {'role': 'assistant', 'content': answer, 'model': 'any'}]})
    phone = open_page(**PHONE)
    phone.locator('.topbar [data-drawer="side"]').tap()
    chat_entry(phone, title).tap()
    width = phone.viewport_size['width']
    expect(phone.locator('#log .message.model')).to_have_count(1)
    for message in phone.locator('#log .message').all():
        assert message.bounding_box()['x'] + message.bounding_box()['width'] <= width + 1
    tools = phone.locator('.composer-tools').bounding_box()
    assert tools['x'] + tools['width'] <= width + 1


def seed_chat_with_a_picture(title):
    name = f'2026-10-28 12-00-00 lighthouse {uuid.uuid4().hex[:8]}'
    DiskPictures().save(name, ONE_PIXEL_PNG, {'format': 'png', 'width': 1024, 'height': 1024, 'request': title, 'caption': 'A lighthouse.',
                                              'promptHelp': 'details', 'changeStrength': None, 'editedFrom': None,
                                              'created': datetime.now().isoformat(timespec='seconds')})
    talk = [message for turn in range(30) for message in ({'role': 'user', 'content': f'question {turn}', 'model': 'any', 'jobId': str(uuid.uuid4())},
                                                          {'role': 'assistant', 'content': f'answer {turn}\n' * 3, 'model': 'any'})]
    picture_prompt = {'role': 'user', 'content': title, 'job': {'jobId': str(uuid.uuid4()), 'text': title, 'output': 'png', 'promptHelp': 'details',
                                                                'width': 1024, 'height': 1024, 'edit': None, 'references': None}}
    picture_result = {'role': 'assistant', 'model': 'moss', 'jobId': None, 'pictures': [name]}
    DiskChats().save({'id': str(uuid.uuid4()), 'title': title, 'messages': [picture_prompt, picture_result, *talk],
                      'updated': datetime.now().isoformat(timespec='seconds')})
