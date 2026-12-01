"""Pictures described by the describer model, a vision model run by llama-swap like any other: a caption the picture model can draw from, and a title."""
from io import BytesIO
import base64
import json
import re
import urllib.request

from PIL import Image

from .config import DESCRIBE_INSTRUCTIONS, SWAP, TITLE_INSTRUCTIONS, default_models, model_entry, swap_headers

LONGEST_SIDE = 1536
CAPTION_TOKENS = 300
TITLE_TOKENS = 24


def describer_model():
    return model_entry(default_models()['describer'])


def describe(picture):
    """The caption and a title of at most six words for a picture (PNG or JPEG bytes); both empty when the describer declines or none is set up."""
    caption = caption_of(picture)
    if not caption:
        return '', ''
    title = ask(describer_model()['id'], TITLE_INSTRUCTIONS, 'What does this picture show?', shrunk(picture), TITLE_TOKENS)
    return caption, ' '.join(title.strip().strip('".').split()[:6])


def caption_of(picture):
    """The caption alone; empty when the describer declines or none is set up."""
    model = describer_model()
    if model is None:
        return ''
    caption = ask(model['id'], DESCRIBE_INSTRUCTIONS, 'Describe this picture.', shrunk(picture), CAPTION_TOKENS).strip()
    return '' if declines(caption) else caption


def declines(text):
    return bool(re.match(r"\s*(I|I'm|Sorry)\b", text))


def shrunk(picture):
    """The picture as a JPEG with its longer side at most LONGEST_SIDE pixels: the describer reads pictures at full size, and a phone photo has 4000."""
    image = Image.open(BytesIO(picture))
    image.thumbnail((LONGEST_SIDE, LONGEST_SIDE))
    out = BytesIO()
    image.convert('RGB').save(out, 'JPEG', quality=90)
    return out.getvalue()


def ask(model_id, instructions, question, jpeg, max_tokens):
    encoded = base64.b64encode(jpeg).decode()
    return chat({'model': model_id, 'max_tokens': max_tokens, 'temperature': 0, 'messages': [
        {'role': 'system', 'content': instructions},
        {'role': 'user', 'content': [{'type': 'text', 'text': question}, {'type': 'image_url', 'image_url': {'url': f'data:image/jpeg;base64,{encoded}'}}]}]})


def chat(body):
    request = urllib.request.Request(f'{SWAP}/v1/chat/completions', json.dumps(body).encode(), swap_headers())
    with urllib.request.urlopen(request, timeout=900) as response:
        return json.load(response)['choices'][0]['message']['content'] or ''
