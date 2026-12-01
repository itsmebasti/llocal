import app.autocomplete
from app.autocomplete import continuation, follow_ups, suggestion_lines, without_overlap


def test_suggestions_lose_numbering_bullets_quotes_repeats_and_overlong_lines_and_stop_at_three():
    text = '1. Make it daytime\n- "Add a ship"\n\n2) Make it daytime\n• Now as a video\n' + 'x' * 200 + '\nOne more'
    assert suggestion_lines(text) == ['Make it daytime', 'Add a ship', 'Now as a video']


def test_a_continuation_drops_the_words_the_model_repeated_from_the_end_of_the_text():
    assert without_overlap('Can you explain how the', 'the concept of entropy') == ' concept of entropy'
    assert without_overlap('draw a cat sitting on', 'a fluffy orange cushion') == ' a fluffy orange cushion'
    assert without_overlap('Mach mir bitte eine Liste mit', 'Mach mir bitte eine Liste mit') == ''
    assert without_overlap('draw a cat ', '"on a sofa"') == 'on a sofa'
    assert without_overlap('Wie spät ist es', '? In Tokio') == '? In Tokio'


def test_without_an_autocomplete_model_there_are_no_suggestions_and_no_request(monkeypatch):
    monkeypatch.setattr(app.autocomplete, 'default_models', lambda: {'autocomplete': None})
    monkeypatch.setattr(app.autocomplete, 'complete', lambda *arguments: (_ for _ in ()).throw(AssertionError('asked a model')))
    assert follow_ups('How long do I cook pasta?', 'Ten minutes.') == [] and continuation('draw a cat') == ''


def test_follow_ups_send_the_last_exchange_and_the_instructions_to_the_autocomplete_model(monkeypatch):
    asked = []
    monkeypatch.setattr(app.autocomplete, 'default_models', lambda: {'autocomplete': 'suggester'})
    monkeypatch.setattr(app.autocomplete, 'complete', lambda model_id, messages, tokens: asked.append((model_id, messages)) or 'Add garlic?\nShould I salt the water?')
    assert follow_ups('How long do I cook pasta?', 'Ten minutes.') == ['Add garlic?', 'Should I salt the water?']
    model_id, messages = asked[0]
    assert model_id == 'suggester' and [message['role'] for message in messages] == ['user', 'assistant', 'user']
    assert messages[0]['content'] == 'How long do I cook pasta?' and messages[1]['content'] == 'Ten minutes.'
