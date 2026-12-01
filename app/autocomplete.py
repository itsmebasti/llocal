import json
import re
import urllib.request

from .config import CONTINUE_INSTRUCTIONS, FOLLOW_UP_INSTRUCTIONS, SWAP, default_models, swap_headers

ANSWER_CHARACTERS = 3000
SUGGESTIONS = 3
SUGGESTION_CHARACTERS = 120
FOLLOW_UP_TOKENS = 60
CONTINUE_TOKENS = 16
PUNCTUATION = tuple('.,;:!?')


def follow_ups(prompt, answer):
    """The prompts the user most likely sends next, from the Autocomplete model; none without one."""
    model_id = default_models()['autocomplete']
    if not model_id:
        return []
    messages = [{'role': 'user', 'content': prompt}, {'role': 'assistant', 'content': answer[-ANSWER_CHARACTERS:]},
                {'role': 'user', 'content': FOLLOW_UP_INSTRUCTIONS}]
    return suggestion_lines(complete(model_id, messages, FOLLOW_UP_TOKENS))


def continuation(text):
    """The few words the user most likely types after the text, from the Autocomplete model; empty without one."""
    model_id = default_models()['autocomplete']
    if not model_id:
        return ''
    rest = complete(model_id, [{'role': 'system', 'content': CONTINUE_INSTRUCTIONS}, {'role': 'user', 'content': f'"{text}"'}], CONTINUE_TOKENS)
    return without_overlap(text, (rest.strip().splitlines() or [''])[0])


def suggestion_lines(text):
    lines = [re.sub(r'^(?:[-*•]|\d+[.)])\s*', '', line.strip()).strip('"“”\' ') for line in text.splitlines()]
    return list(dict.fromkeys(line for line in lines if line and len(line) <= SUGGESTION_CHARACTERS))[:SUGGESTIONS]


def without_overlap(text, rest):
    """Small models often start again with the last words of the text; those go, and a space joins the rest unless it starts with punctuation."""
    typed = text.split()
    words = rest.strip().strip('"“”').split()
    repeated = next((size for size in range(min(len(typed), len(words)), 0, -1)
                     if [word.lower() for word in typed[-size:]] == [word.lower() for word in words[:size]]), 0)
    joined = ' '.join(words[repeated:])
    return '' if not joined else joined if text.endswith(' ') or joined.startswith(PUNCTUATION) else ' ' + joined


def complete(model_id, messages, tokens):
    body = {'model': model_id, 'messages': messages, 'stream': False, 'max_tokens': tokens, 'temperature': 0.3, 'chat_template_kwargs': {'enable_thinking': False}}
    request = urllib.request.Request(f'{SWAP}/v1/chat/completions', json.dumps(body).encode(), swap_headers())
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.load(response)['choices'][0]['message']['content'] or ''
