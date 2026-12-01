"""What the page tests share: prompt markers the fake llama-swap reacts to, the phone device, and the page's landmarks."""
import colorsys
import json
import re

from playwright.sync_api import expect

HOLD = '[hold]'
FAIL = '[fail]'
THINK = '[think]'
CALL = '[call:'


def tool_call(name, **arguments):
    return f'{CALL}{name} {json.dumps(arguments)}]'
PHONE = {'viewport': {'width': 390, 'height': 844}, 'is_mobile': True, 'has_touch': True}


def send(page, text):
    page.locator('#input').fill(text)
    page.locator('#send').click()


def answer_under(page, prompt):
    return page.locator(f'#log .message.user:has-text("{prompt}") + .message')


def queue_row(page, text):
    return page.locator('#queue .queue-row').filter(has_text=text)


def chat_entry(page, title):
    return page.locator('#chats .chat-entry[data-chat]').filter(has_text=title)


def turn_private_on(page):
    send(page, '/private')
    expect(page.locator('body')).to_contain_class('private')


def is_purple(css_color):
    red, green, blue = (int(part) / 255 for part in re.findall(r'\d+', css_color)[:3])
    hue, _, saturation = colorsys.rgb_to_hls(red, green, blue)
    return 250 <= hue * 360 <= 310 and saturation > 0.3


def wait_until_the_open_chat_is_remembered(page):
    page.wait_for_function("JSON.parse(localStorage.getItem('llocal-state') || '{}').chatId")
