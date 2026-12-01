import pytest
from hypothesis import given, strategies as strategy

from app.console import add_console_line, collect_output, console_since
from app.state import console

line_text = strategy.text(alphabet=strategy.characters(blacklist_categories=['Cs', 'Cc']), max_size=12)


class Page:
    """What the page keeps of the console: the lines it was sent, by their position since llocal started."""

    def __init__(self):
        self.version = console['version']
        self.lines = dict(enumerate(console['lines'], console['total'] - len(console['lines'])))
        self.total = console['total']

    def poll(self):
        result = console_since(self.version, self.total)
        self.version = result['version']
        if 'lines' in result:
            self.lines = {index: text for index, text in self.lines.items() if index < result['start']}
            self.lines.update(enumerate(result['lines'], result['start']))
            self.total = result['total']

    def matches_the_server(self):
        first = console['total'] - len(console['lines'])
        return [self.lines.get(index) for index in range(first, console['total'])] == list(console['lines'])


class Chunks:
    def __init__(self, chunks):
        self.chunks = list(chunks)

    def read1(self, size):
        return self.chunks.pop(0) if self.chunks else b''


def last_lines(count):
    return list(console['lines'])[-count:]


def test_escape_codes_are_left_out():
    add_console_line('\x1b[32mloaded\x1b[0m model')
    assert last_lines(1) == ['loaded model']


def test_a_carriage_return_rewrites_the_line_in_place():
    collect_output(Chunks([b'start\nprogress 10%\rprogress 50%\rprogress 100%\ndone\n']))
    assert last_lines(3) == ['start', 'progress 100%', 'done']


@given(strategy.lists(line_text, min_size=1, max_size=6), strategy.data())
def test_lines_survive_any_split_of_the_bytes(texts, data):
    payload = ''.join(f'{text}\n' for text in texts).encode('utf-8')
    cuts = sorted(data.draw(strategy.lists(strategy.integers(0, len(payload)), max_size=5)))
    chunks = [payload[start:end] for start, end in zip([0, *cuts], [*cuts, len(payload)]) if end > start]
    seen = []
    collect_output(Chunks(chunks), seen.append)
    assert seen == texts
    assert last_lines(len(texts)) == texts


def test_an_unchanged_console_sends_no_lines():
    add_console_line('one')
    version = console['version']
    assert console_since(version, console['total']) == {'version': version}


operations = strategy.lists(strategy.tuples(strategy.sampled_from(['add', 'replace', 'poll']), line_text), max_size=30)


@given(operations)
def test_the_page_matches_the_console_when_at_most_one_line_is_rewritten_between_polls(steps):
    page = Page()
    rewritten = False
    for action, text in steps:
        if action == 'poll' or (action == 'replace' and rewritten):
            page.poll()
            rewritten = False
        if action != 'poll':
            add_console_line(text, action == 'replace')
            rewritten = rewritten or action == 'replace'
    page.poll()
    assert page.matches_the_server()


def test_two_progress_lines_rewritten_between_polls_both_reach_the_page():
    page = Page()
    add_console_line('loading 10%')
    page.poll()
    add_console_line('loading 100%', True)
    add_console_line('downloading 10%')
    add_console_line('downloading 90%', True)
    page.poll()
    assert page.matches_the_server()
