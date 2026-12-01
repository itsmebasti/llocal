import json
import socket
import uuid

import pytest

import app.server
from app.state import job_queue


def roles_and_texts(messages):
    return [(message['role'], message.get('content') or message.get('error')) for message in messages]


def test_an_answer_streams_and_is_saved_right_after_its_prompt(llocal, swap):
    body, response = llocal.chat('Say hi.')
    events = response.events()
    assert events[0] == {'started': True} and events[-1] == {'done': True}
    assert ''.join(event.get('content', '') for event in events) == 'Hello from writer'
    messages = llocal.messages(body['session'])
    assert roles_and_texts(messages) == [('user', 'Say hi.'), ('assistant', 'Hello from writer')]
    assert messages[0]['model'] == 'writer' and messages[1]['model'] == 'writer' and messages[1]['jobId'] == body['jobId']


def test_the_model_gets_the_chat_as_its_messages(llocal, swap):
    body, _ = llocal.chat('First question')
    llocal.chat('Second question', session=body['session'])
    assert [(message['role'], message['content']) for message in swap.requests[-1]['messages'][1:]] == [
        ('user', 'First question'), ('assistant', 'Hello from writer'), ('user', 'Second question')]
    assert swap.requests[-1]['model'] == 'writer' and swap.requests[-1]['stream'] is True


def test_a_failing_model_is_saved_as_an_error_under_its_prompt(llocal, swap):
    swap.answer = lambda body: {'status': 500}
    body, response = llocal.chat('Say hi.')
    events = response.events()
    assert any('error' in event for event in events) and events[-1] == {'done': True}
    assert b'HTTP/1.0 500' not in response.body
    error = llocal.messages(body['session'])[1]
    assert error['role'] == 'assistant' and error['model'] == 'writer' and error['jobId'] == body['jobId'] and error['error']


def test_an_unreachable_llama_swap_is_saved_as_an_error_under_its_prompt(llocal):
    body, response = llocal.chat('Say hi.')
    assert any('error' in event for event in response.events())
    assert [message['role'] for message in llocal.messages(body['session'])] == ['user', 'assistant']
    assert 'error' in llocal.messages(body['session'])[1]


def test_prompts_queued_behind_each_other_keep_their_own_answers(llocal, swap, gpu_holder, waiting_for):
    chat_id = str(uuid.uuid4())
    swap.answer = lambda body: {'chunks': [{'content': f'answer to {swap.last_user_text(body)}'}]}
    first = llocal.chat_in_background('first', chat_id)
    waiting_for(2)
    second = llocal.chat_in_background('second', chat_id)
    waiting_for(3)
    gpu_holder.release()
    first.events()
    second.events()
    assert roles_and_texts(llocal.messages(chat_id)) == [('user', 'first'), ('assistant', 'answer to first'),
                                                         ('user', 'second'), ('assistant', 'answer to second')]
    assert 'second' not in json.dumps(swap.requests[0]['messages'])


def test_a_reordered_queue_answers_in_the_new_order(llocal, swap, gpu_holder, waiting_for):
    first = llocal.chat_in_background('first')
    waiting_for(2)
    second = llocal.chat_in_background('second')
    waiting_for(3)
    listed = llocal.post('/api/queue', {'order': [second.job_id, first.job_id]}).json()
    assert [job['text'] for job in listed] == ['holding the card', 'second', 'first']
    gpu_holder.release()
    first.events()
    second.events()
    assert [swap.last_user_text(request) for request in swap.requests] == ['second', 'first']


def test_a_stopped_waiting_prompt_is_taken_back(llocal, swap, gpu_holder, waiting_for):
    chat_id = str(uuid.uuid4())
    waiting = llocal.chat_in_background('never mind', chat_id)
    waiting_for(2)
    assert llocal.post('/api/jobs/stop', {'jobId': waiting.job_id}).json() == {'ok': True}
    assert waiting.events() == [{'stopped': True}, {'done': True}]
    assert llocal.messages(chat_id) == [] and swap.requests == []


def test_an_answer_is_saved_when_the_page_that_asked_is_gone(llocal, swap, eventually):
    gate = swap.gate()
    swap.answer = lambda body: {'chunks': [{'content': 'Hello '}, gate, {'content': 'after the reload'}]}
    chat_id = str(uuid.uuid4())
    body = {'id': 'writer', 'jobId': str(uuid.uuid4()), 'session': chat_id, 'text': 'Say hi.', 'selection': [], 'tools': False}
    page = socket.create_connection(('127.0.0.1', llocal.port), timeout=10)
    payload = json.dumps(body).encode()
    page.sendall(b'POST /api/chat HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Type: application/json\r\nContent-Length: '
                 + str(len(payload)).encode() + b'\r\n\r\n' + payload)
    received = b''
    while b'started' not in received:
        received += page.recv(4096)
    page.close()
    gate.set()
    eventually(lambda: len(llocal.messages(chat_id)) == 2)
    assert roles_and_texts(llocal.messages(chat_id))[1] == ('assistant', 'Hello after the reload')
    eventually(lambda: job_queue == [])


def test_ai_a_stopped_running_answer_keeps_what_was_written_so_far(llocal, swap, eventually):
    gate = swap.gate()
    swap.answer = lambda body: {'chunks': [{'content': 'Once upon'}, gate, {'content': ' a time'}, {'content': ' there was'}]}
    chat_id = str(uuid.uuid4())
    running = llocal.chat_in_background('Tell a story.', chat_id)
    eventually(lambda: swap.requests)
    llocal.post('/api/jobs/stop', {'jobId': running.job_id})
    gate.set()
    running.events()
    assert roles_and_texts(llocal.messages(chat_id))[1] == ('assistant', 'Once upon')


def test_thinking_is_kept_with_the_answer_and_not_sent_back(llocal, swap):
    swap.answer = lambda body: {'chunks': [{'reasoning_content': 'Let me think.'}, {'content': 'Four.'}]}
    body, response = llocal.chat('2 + 2?')
    assert {'content': '', 'reasoning': 'Let me think.'} in response.events()
    assert llocal.messages(body['session'])[1]['thoughts'] == 'Let me think.'
    llocal.chat('And 3 + 3?', session=body['session'])
    assert 'Let me think.' not in json.dumps(swap.requests[-1])


class LookupServer:
    def call(self, name, arguments):
        return f"page about {arguments['q']}"


@pytest.fixture
def lookup_tool(monkeypatch):
    monkeypatch.setattr(app.server, 'chat_tools', lambda: {'lookup': (LookupServer(), {'name': 'lookup', 'description': 'Look something up.',
                                                                                        'inputSchema': {'type': 'object'}})})


def tool_call(name='lookup', arguments='{"q": "foxes"}'):
    return {'tool_calls': [{'index': 0, 'id': 'call_1', 'function': {'name': name, 'arguments': arguments}}]}


def test_a_chat_answer_gets_at_most_ten_tool_rounds_then_one_without_tools(llocal, swap, lookup_tool):
    swap.answer = lambda body: {'chunks': [tool_call()] if body.get('tools') else [{'content': 'Here is what I found.'}]}
    body, _ = llocal.chat('Find foxes.', tools=True)
    assert [bool(request.get('tools')) for request in swap.requests] == [True] * 10 + [False]
    assert swap.requests[-1]['messages'][-1]['role'] == 'user'
    answer = llocal.messages(body['session'])[1]
    assert answer['content'] == 'Here is what I found.' and len(answer['tools']) == 10


def test_tool_results_reach_the_model_and_are_kept_only_with_the_answer_that_used_them(llocal, swap, lookup_tool):
    swap.answer = lambda body: {'chunks': [{'content': 'Foxes are red.'}] if body['messages'][-1]['role'] == 'tool' else [tool_call()]}
    body, response = llocal.chat('Find foxes.', tools=True)
    assert {'tool': {'name': 'lookup', 'arguments': {'q': 'foxes'}}} in response.events()
    assert swap.requests[1]['messages'][-1] == {'role': 'tool', 'tool_call_id': 'call_1', 'content': 'page about foxes'}
    assert llocal.messages(body['session'])[1]['tools'] == [{'name': 'lookup', 'arguments': {'q': 'foxes'}, 'result': 'page about foxes'}]
    swap.answer = lambda body: {'chunks': [{'content': 'Yes.'}]}
    llocal.chat('Sure?', session=body['session'])
    assert 'page about foxes' not in json.dumps(swap.requests[-1])


def test_a_tool_the_model_invents_is_answered_as_missing(llocal, swap, lookup_tool):
    swap.answer = lambda body: {'chunks': [{'content': 'Done.'}] if body['messages'][-1]['role'] == 'tool' else [tool_call('teleport', '{}')]}
    llocal.chat('Teleport me.', tools=True)
    assert 'teleport' in swap.requests[1]['messages'][-1]['content']


OVERFLOW = {'status': 400, 'message': 'request (60010 tokens) exceeds the available context size (40960 tokens), try increasing it', 'type': 'exceed_context_size_error'}


def test_a_prompt_the_model_cannot_fit_is_compacted_and_asked_again(llocal, swap):
    body, _ = llocal.chat('First question')
    answers = iter([OVERFLOW, {'chunks': [{'content': 'Notes: the user asked a first question.'}]}, {'chunks': [{'content': 'Hello again'}]}])
    swap.answer = lambda request: next(answers)
    second, response = llocal.chat('Second question', session=body['session'])
    events = response.events()
    assert {'compacting': True} in events and ''.join(event.get('content', '') for event in events) == 'Hello again'
    assert roles_and_texts(llocal.messages(body['session'])) == [('user', 'First question'), ('assistant', 'Hello from writer'),
                                                                 ('summary', 'Notes: the user asked a first question.'), ('user', 'Second question'), ('assistant', 'Hello again')]
    compacting, retry = swap.requests[-2], swap.requests[-1]
    assert compacting['messages'][0]['role'] == 'system' and 'First question' in json.dumps(compacting['messages'])
    assert retry['messages'][0]['role'] == 'system' and 'Notes: the user asked' in retry['messages'][0]['content']
    assert 'First question' not in json.dumps(retry['messages'][1:]) and retry['messages'][-1]['content'] == 'Second question'


def test_a_prompt_that_does_not_fit_even_after_compacting_is_an_error_under_its_prompt(llocal, swap):
    body, _ = llocal.chat('First question')
    swap.answer = lambda request: OVERFLOW if request['messages'][-1]['content'] == 'Second question' else {'chunks': [{'content': 'Notes.'}]}
    llocal.chat('Second question', session=body['session'])
    messages = llocal.messages(body['session'])
    assert [message['role'] for message in messages] == ['user', 'assistant', 'summary', 'user', 'assistant']
    assert 'exceeds the available context size' in messages[-1]['error']


def test_compact_on_request_appends_the_notes_and_the_model_gets_the_whole_chat(llocal, swap):
    body, _ = llocal.chat('First question')
    swap.answer = lambda request: {'chunks': [{'content': 'Notes: a first question was asked.'}]}
    assert llocal.post('/api/chats/compact', {'session': body['session'], 'id': 'writer'}).status == 200
    assert roles_and_texts(llocal.messages(body['session']))[-1] == ('summary', 'Notes: a first question was asked.')
    sent = swap.requests[-1]['messages']
    assert sent[0]['role'] == 'system' and [turn['content'] for turn in sent[1:3]] == ['First question', 'Hello from writer'] and sent[-1]['role'] == 'user'


def test_a_server_error_with_a_message_names_it(llocal, swap):
    swap.answer = lambda request: {'status': 500, 'message': 'the model crashed'}
    body, _ = llocal.chat('Say hi.')
    assert 'the model crashed' in llocal.messages(body['session'])[1]['error']


def test_an_answer_that_resumes_after_a_thinking_pause_goes_on_in_a_new_paragraph(llocal, swap):
    swap.answer = lambda body: {'chunks': [{'content': 'First point.'}, {'reasoning_content': 'Now the second.'}, {'content': 'Second point.'}]}
    body, response = llocal.chat('two points please')
    assert {'content': '\n\nSecond point.', 'reasoning': ''} in response.events()
    assert llocal.messages(body['session'])[1]['content'] == 'First point.\n\nSecond point.'


def test_a_model_server_that_drops_the_connection_gets_the_session_compacted_and_one_more_try(llocal, swap):
    calls = []

    def answer(body):
        calls.append(body)
        if len(calls) == 1:
            return {'drop': True}
        return {'chunks': [{'content': 'Notes so far.' if 'Write the notes now.' in json.dumps(body) else 'Second try worked.'}]}

    swap.answer = answer
    body, response = llocal.chat('hello after a long day')
    assert {'compacting': True} in response.events() and {'compacted': True} in response.events()
    messages = llocal.messages(body['session'])
    assert [message['role'] for message in messages] == ['summary', 'user', 'assistant'] and messages[-1]['content'] == 'Second try worked.'
    assert 'round' not in messages[-1]


def test_a_resumed_prompt_is_not_written_into_the_session_a_second_time(llocal, swap):
    body, response = llocal.chat('first time')
    chat_id = body['session']
    before = llocal.messages(chat_id)
    assert [message['role'] for message in before] == ['user', 'assistant']
    llocal.post('/api/chat', {'session': chat_id, 'id': 'writer', 'jobId': before[0]['jobId'], 'text': 'first time', 'resume': True}).events()
    after = llocal.messages(chat_id)
    assert [message['role'] for message in after] == ['user', 'assistant', 'assistant']


def test_the_job_says_what_the_model_is_doing_while_it_works(llocal, swap, lookup_tool):
    swap.answer = lambda body: {'chunks': [{'content': 'Foxes are red.'}] if body['messages'][-1]['role'] == 'tool' else [tool_call()]}
    body, response = llocal.chat('Find foxes.', tools=True)
    stages = [event['stage'] for event in response.events() if 'stage' in event]
    assert stages == ['reading the session', 'using lookup', 'reading the session again, with what the tools found', 'answering']


@pytest.fixture
def search_tool(monkeypatch):
    monkeypatch.setattr(app.server, 'chat_tools', lambda: {'searxng_web_search': (LookupServer(), {'name': 'searxng_web_search', 'description': 'Search.',
                                                                                                   'inputSchema': {'type': 'object'}})})
    monkeypatch.setattr(app.server, 'SEARCH_GAP_SECONDS', 0)


def test_searches_stop_at_their_budget_and_the_model_is_told_to_answer(llocal, swap, search_tool):
    swap.answer = lambda body: {'chunks': [{'content': 'Enough.'}] if sum(message['role'] == 'tool' for message in body['messages']) >= 7
                                else [tool_call('searxng_web_search')]}
    body, response = llocal.chat('Find everything about foxes.', tools=True)
    steps = llocal.messages(body['session'])[1]['tools']
    assert len(steps) == 7 and steps[5]['result'] == 'page about foxes' and steps[6]['result'].startswith('No more searches in this answer: 6 were already used')


def test_searches_are_paced_so_the_engines_do_not_block_them(llocal, swap, search_tool, monkeypatch):
    waits = []
    monkeypatch.setattr(app.server, 'SEARCH_GAP_SECONDS', 2.0)
    monkeypatch.setattr(app.server.time, 'sleep', lambda seconds: waits.append(round(seconds, 1)))
    app.server.last_search['at'] = app.server.time.time()
    swap.answer = lambda body: {'chunks': [{'content': 'Done.'}] if body['messages'][-1]['role'] == 'tool' else [tool_call('searxng_web_search')]}
    llocal.chat('Find foxes.', tools=True)
    assert waits and 0 < waits[0] <= 2.0


def test_stopping_a_silent_answer_ends_it_at_once_and_takes_the_prompt_back(llocal, swap):
    import threading
    import time
    from app.state import active_jobs
    hold = threading.Event()
    swap.answer = lambda body: {'chunks': [hold, {'content': 'never'}]}
    outcome = {}

    def ask():
        outcome['body'], outcome['response'] = llocal.chat('a slow one')

    asking = threading.Thread(target=ask)
    asking.start()
    deadline = time.time() + 5
    while not any(job.get('kind') == 'chat' for job in active_jobs.values()) and time.time() < deadline:
        time.sleep(0.02)
    time.sleep(0.3)
    job_id = next(job_id for job_id, job in active_jobs.items() if job.get('kind') == 'chat')
    stopped_at = time.time()
    llocal.post('/api/jobs/stop', {'jobId': job_id})
    asking.join(5)
    hold.set()
    assert not asking.is_alive() and time.time() - stopped_at < 4
    assert {'stopped': True} in outcome['response'].events()
    assert llocal.messages(outcome['body']['session']) == []


def test_a_document_is_read_in_parts_indexed_and_its_parts_can_be_read_through_the_tool(llocal, swap):
    import base64
    text = '\n\n'.join(f'Paragraph {index}: ' + 'word ' * 200 for index in range(20))
    swap.answer = lambda body: {'chunks': [{'content': ('Overview of the report.' if 'overview' in body['messages'][0]['content'] else 'Summary of a part.')}]}
    chat_id = str(uuid.uuid4())
    result = llocal.post('/api/documents/add', {'session': chat_id, 'jobId': str(uuid.uuid4()), 'name': 'report.txt', 'model': 'writer',
                                                'data': base64.b64encode(text.encode()).decode()}).json()
    assert result == {'ok': True}
    messages = llocal.messages(chat_id)
    assert [message['role'] for message in messages] == ['user', 'assistant'] and messages[0]['document'] and messages[1]['document'] == messages[0]['document']
    assert messages[1]['content'].startswith('Overview of the report.') and 'parts indexed' in messages[1]['content']

    swap.answer = lambda body: {'chunks': [{'content': 'It says word word.'}] if body['messages'][-1]['role'] == 'tool' else [tool_call('read_document_part', '{"document": "report.txt", "part": 2}')]}
    body, response = llocal.chat('what does part 2 say?', session=chat_id)
    request = json.dumps(swap.requests[-2])
    assert 'read in' in request and 'part 1: Summary of a part.' in request
    assert swap.requests[-1]['messages'][-1]['role'] == 'tool' and 'Paragraph 5' in swap.requests[-1]['messages'][-1]['content']


def test_a_document_that_fits_half_the_models_memory_is_read_whole_and_given_in_full_with_every_question(llocal, swap):
    import base64
    text = 'The lighthouse keeper writes: the lamp was lit at 18:40 and the fog came at nine.\n\n' + 'The sea was calm. ' * 100
    swap.answer = lambda body: {'chunks': [{'content': 'A keeper\'s log of one night.'}]}
    chat_id = str(uuid.uuid4())
    assert llocal.post('/api/documents/add', {'session': chat_id, 'jobId': str(uuid.uuid4()), 'name': 'log.txt', 'model': 'writer',
                                              'data': base64.b64encode(text.encode()).decode()}).json() == {'ok': True}
    assert len(swap.requests) == 1 and 'the lamp was lit at 18:40' in swap.requests[0]['messages'][-1]['content']
    answer = llocal.messages(chat_id)[1]
    assert answer['content'].startswith("A keeper's log of one night.") and 'read whole' in answer['content'].lower()
    swap.answer = lambda body: {'chunks': [{'content': 'At 18:40.'}]}
    llocal.chat('when was the lamp lit?', session=chat_id)
    request = swap.requests[-1]
    assert 'the lamp was lit at 18:40' in json.dumps(request['messages']) and 'read_document_part' not in json.dumps(request.get('tools', []))


def test_a_question_brings_the_matching_document_part_in_full_through_the_embeddings(llocal, swap):
    import base64
    text = 'The fox chapter: ' + 'fox ' * 2000 + '\n\n' + 'The dog chapter: ' + 'dog ' * 2000
    swap.answer = lambda body: {'chunks': [{'content': 'Summary.'}]}
    chat_id = str(uuid.uuid4())
    assert llocal.post('/api/documents/add', {'session': chat_id, 'jobId': str(uuid.uuid4()), 'name': 'animals.txt', 'model': 'writer',
                                              'data': base64.b64encode(text.encode()).decode()}).json() == {'ok': True}
    assert 'match a question are read in full' in llocal.messages(chat_id)[1]['content']
    swap.answer = lambda body: {'chunks': [{'content': 'Foxes, of course.'}]}
    llocal.chat('what about the fox?', session=chat_id)
    asked = swap.requests[-1]['messages'][-1]['content']
    assert 'match the question best' in asked and 'The fox chapter' in asked and 'The dog chapter' not in asked


def test_an_answer_keeps_how_much_of_the_models_memory_the_session_now_takes(llocal, swap):
    body, response = llocal.chat('How long is the session?')
    response.events()
    assert swap.requests[-1]['stream_options'] == {'include_usage': True}
    assert llocal.messages(body['session'])[1]['tokens'] == 1234


def test_the_model_list_says_how_much_each_llama_cpp_model_reads_at_once(llocal):
    models = {model['id']: model for model in llocal.get('/api/models').json()}
    assert models['writer']['context'] == 8192 and models['moss']['context'] is None


def test_after_an_answer_the_autocomplete_model_suggests_the_next_prompts_without_the_queue(llocal, swap):
    swap.answer = lambda body: {'chunks': [{'content': '1. Add garlic?\n2. Should I salt the water?'}]}
    suggestions = llocal.post('/api/autocomplete/follow-ups', {'prompt': 'How long do I cook pasta?', 'answer': 'Ten minutes.'}).json()
    assert suggestions == {'suggestions': ['Add garlic?', 'Should I salt the water?']}
    request = swap.requests[-1]
    assert request['model'] == 'suggester' and request['stream'] is False and request['chat_template_kwargs'] == {'enable_thinking': False}
    assert llocal.get('/api/jobs').json() == []


def test_a_prompt_being_typed_gets_the_rest_from_the_autocomplete_model(llocal, swap):
    swap.answer = lambda body: {'chunks': [{'content': 'sitting on a sofa'}]}
    assert llocal.post('/api/autocomplete/continue', {'text': 'draw a cat sitting'}).json() == {'continuation': ' on a sofa'}


def test_a_recording_becomes_text_and_an_answer_becomes_speech(llocal, monkeypatch):
    import base64
    import app.server
    heard = []
    monkeypatch.setattr(app.server, 'voice_status', lambda: {'hear': True, 'speak': True})
    monkeypatch.setattr(app.server, 'hear', lambda wav: heard.append(wav) or 'Zeichne einen Leuchtturm')
    monkeypatch.setattr(app.server, 'speak', lambda text: b'RIFF' + text.encode())
    assert llocal.get('/api/voice').json() == {'hear': True, 'speak': True}
    assert llocal.post('/api/voice/hear', {'audio': base64.b64encode(b'RIFFwav').decode()}).json() == {'text': 'Zeichne einen Leuchtturm'}
    assert heard == [b'RIFFwav']
    spoken = llocal.post('/api/voice/speak', {'text': 'Hallo'})
    assert spoken.headers['content-type'] == 'audio/wav' and spoken.body == b'RIFFHallo'



def test_llocal_sends_its_key_to_llama_swap(llocal, swap):
    llocal.chat('hello')[1].events()
    assert swap.keys[-1] == 'Bearer test-key'


def test_a_session_can_look_up_this_pc_and_llocals_help_on_request_without_web_tools(llocal, swap):
    llocal.chat('would a 27B model fit on this machine?')[1].events()
    request = swap.requests[-1]
    assert {'this_pc', 'llocal_help'} <= {tool['function']['name'] for tool in request['tools']}
    assert 'GB' not in request['messages'][0]['content']


def test_this_pc_names_the_graphics_card_the_ram_and_every_installed_model(llocal):
    from app.features import run_feature
    facts = run_feature('this_pc', {}, None)
    assert facts['graphicsCardGB'] == 16 and facts['ramGB'] > 0
    assert [(model['name'], model['status']) for model in facts['models']] == [(model['name'], model['status']) for model in llocal.get('/api/models').json()]


def test_a_chat_model_is_asked_to_put_picture_prompts_into_prompt_blocks(llocal, swap):
    llocal.chat('write me a prompt for a picture of a lighthouse')[1].events()
    system = swap.requests[-1]['messages'][0]
    assert system['role'] == 'system' and '```prompt' in system['content']
