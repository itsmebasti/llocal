"""Pictures are described by the describer model: shrunk first, a caption and a title asked for, nothing when it declines or none is set up."""
import io

from PIL import Image

import app.describe
from app.config import DESCRIBE_INSTRUCTIONS, TITLE_INSTRUCTIONS
from app.describe import declines, describe, shrunk


def png(width, height):
    out = io.BytesIO()
    Image.new('RGB', (width, height), (30, 120, 200)).save(out, 'PNG')
    return out.getvalue()


def test_a_big_picture_is_shrunk_to_1536_pixels_as_a_jpeg_and_a_small_one_keeps_its_size():
    big = Image.open(io.BytesIO(shrunk(png(4032, 3024))))
    assert big.size == (1536, 1152) and big.format == 'JPEG'
    assert Image.open(io.BytesIO(shrunk(png(640, 480)))).size == (640, 480)


def test_the_describer_gets_the_shrunk_picture_with_llocals_instructions_and_answers_a_caption_and_a_short_title(monkeypatch):
    asked = []

    def answer(body):
        asked.append(body)
        return 'Photograph of a blue square, no text' if body['max_tokens'] > 50 else '"A small blue square on white paper here."'

    monkeypatch.setattr(app.describe, 'describer_model', lambda: {'id': 'viewer'})
    monkeypatch.setattr(app.describe, 'chat', answer)
    assert describe(png(640, 480)) == ('Photograph of a blue square, no text', 'A small blue square on white')
    assert [body['model'] for body in asked] == ['viewer', 'viewer'] and asked[0]['temperature'] == 0
    assert [body['messages'][0]['content'] for body in asked] == [DESCRIBE_INSTRUCTIONS, TITLE_INSTRUCTIONS]
    assert asked[0]['messages'][1]['content'][1]['image_url']['url'].startswith('data:image/jpeg;base64,')


def test_a_declined_description_and_a_missing_describer_both_give_no_caption(monkeypatch):
    monkeypatch.setattr(app.describe, 'describer_model', lambda: {'id': 'viewer'})
    monkeypatch.setattr(app.describe, 'chat', lambda body: "I can't describe this picture.")
    assert describe(png(8, 8)) == ('', '')
    monkeypatch.setattr(app.describe, 'describer_model', lambda: None)
    assert describe(png(8, 8)) == ('', '')
    assert declines("I'm sorry, but no.") and declines('Sorry, I cannot.') and not declines('Illustration of a fox.') and not declines('In a quiet forest, a fox.')
