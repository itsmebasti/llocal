import codecs
import re

from .config import ANSI_ESCAPES
from .state import console, console_lock


def collect_output(stream, on_line=None):
    decoder = codecs.getincrementaldecoder('utf-8')(errors='replace')
    pending = ''
    replace_next = False
    for chunk in iter(lambda: stream.read1(65536), b''):
        parts = re.split(r'(\r\n|\n|\r)', pending + decoder.decode(chunk))
        pending = parts.pop()
        for text, ending in zip(parts[0::2], parts[1::2]):
            add_console_line(text, replace_next)
            replace_next = ending == '\r'
            if on_line:
                on_line(text)


def add_console_line(text, replace_last=False):
    text = ANSI_ESCAPES.sub('', text)
    with console_lock:
        if replace_last and console['lines']:
            console['lines'].pop()
            console['total'] -= 1
            console['rewrites'].append((console['version'] + 1, console['total']))
        console['lines'].append(text)
        console['total'] += 1
        console['version'] += 1


def console_since(version, known):
    with console_lock:
        if version == console['version']:
            return {'version': version}
        first = console['total'] - len(console['lines'])
        console['rewrites'] = [(at, index) for at, index in console['rewrites'] if index >= first]
        rewritten = [index for at, index in console['rewrites'] if at > version]
        start = max(first, min(known, console['total'], *rewritten))
        return {'version': console['version'], 'start': start, 'total': console['total'], 'lines': list(console['lines'])[start - first:]}
