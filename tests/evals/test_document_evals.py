"""A document asked about, read whole as llocal reads one that fits and in parts as it reads a longer one: the answer comes from the right place,
also for a question about the whole document."""
import base64
import json
import re
import threading
import urllib.request
import uuid
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

import app.documents
import app.server
from eval_runner import SWAP

pytestmark = pytest.mark.eval

DOCUMENT = Path(__file__).parent / 'documents' / 'decisions-0040-0064.md'
SUPERSEDED = {'0040': '0062', '0041': '0059', '0043': '0061', '0060': '0061'}


@pytest.fixture(scope='module', params=['whole', 'parts'])
def reader(eval_model, request):
    """llocal's own server in this process, reading through the real llama-swap, with a session that holds the frozen document, read whole
    (it fits the models here) or in parts as a longer document would be."""
    with pytest.MonkeyPatch.context() as patch:
        for module in (app.server, app.documents):
            patch.setattr(module, 'SWAP', SWAP)
        patch.setattr(app.server, 'fits_whole', lambda text, context: request.param == 'whole')
        server = ThreadingHTTPServer(('127.0.0.1', 0), app.server.Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        address = f'http://127.0.0.1:{server.server_address[1]}'
        session = str(uuid.uuid4())
        post(address, '/api/documents/add', {'session': session, 'jobId': str(uuid.uuid4()), 'name': DOCUMENT.name, 'model': eval_model['id'],
                                             'data': base64.b64encode(DOCUMENT.read_bytes()).decode()})
        yield lambda question: answer(address, session, eval_model['id'], question)
        server.shutdown()


def post(address, path, body):
    request = urllib.request.Request(address + path, json.dumps(body).encode(), {'Content-Type': 'application/json'})
    with urllib.request.urlopen(request, timeout=1800) as response:
        return response.read().decode('utf-8', 'replace')


def answer(address, session, model_id, question):
    events = [json.loads(line[6:]) for line in post(address, '/api/chat', {'session': session, 'id': model_id, 'jobId': str(uuid.uuid4()), 'text': question,
                                                                            'selection': [], 'tools': False}).splitlines() if line.startswith('data: ')]
    return ''.join(event.get('content', '') for event in events), [event['stage'] for event in events if event.get('stage')]


def test_a_question_about_one_section_is_answered_from_it(reader, judge):
    text, stages = reader('Why do the processes llocal starts end together with it, and what does it open so that it survives?')
    problems = [] if 'job' in text.lower() else ['the answer does not name the Windows job']
    problems += [] if re.search(r'browser|folder', text, re.IGNORECASE) else ['the answer does not name what is opened outside']
    judge(f'stages: {stages}\n{text}', problems)


def test_a_question_about_the_whole_document_finds_everything_and_invents_nothing(reader, judge):
    text, stages = reader('Go through the whole document: list every decision record in it whose status says it is superseded, '
                          'with the number of the record that supersedes it.')
    named = set(re.findall(r'\b(00[4-6]\d)\b', text.replace(DOCUMENT.name, 'the document')))
    problems = [f'missed ADR-{number}' for number in SUPERSEDED if number not in named]
    problems += [f'named ADR-{number}, which is not superseded and supersedes none of them' for number in named - set(SUPERSEDED) - set(SUPERSEDED.values())]
    judge(f'stages: {stages}\n{text}', problems)
