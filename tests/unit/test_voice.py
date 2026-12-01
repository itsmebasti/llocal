from app.voice import language, speakable


def test_an_answer_is_read_without_code_tables_addresses_and_markdown_marks():
    answer = ('## Pasta\nCook it **ten minutes**, see [the guide](https://example.org/pasta).\n'
              '```python\nprint("hi")\n```\n| a | b |\n|---|---|\n| 1 | 2 |\nDone: https://example.org')
    assert speakable(answer) == 'Pasta Cook it ten minutes, see the guide. Done:'


def test_the_voice_follows_the_language_of_the_text():
    assert language('Ich zeichne dir einen Leuchtturm und das Meer bei Nacht.') == 'de'
    assert language('I draw you a lighthouse and the sea at night.') == 'en'
    assert language('Okay!') == 'en'
