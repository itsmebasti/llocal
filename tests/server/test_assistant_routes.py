import json
import shutil
import uuid

import pytest

import app.assistant_work
import app.bench
import app.features
import app.server
from app.assistant import ASSISTANT_TOOLS
from app.features import ASSISTANT_FEATURES
from app.chats import change_chat
from app.config import HERE, load_config, write_settings
from app.state import ASSISTANT_CHAT



def tool_call(name, arguments):
    return {'tool_calls': [{'index': 0, 'id': 'call_1', 'function': {'name': name, 'arguments': json.dumps(arguments)}}]}


def ask(llocal, text, model='writer'):
    body = {'id': model, 'jobId': str(uuid.uuid4()), 'session': ASSISTANT_CHAT, 'text': text,
            'selection': [], 'tools': False}
    return llocal.post('/api/chat', body)


def assistant_messages(llocal):
    return llocal.messages(ASSISTANT_CHAT)


def test_the_assistant_is_answered_by_the_picked_text_model_with_its_own_prompt_and_actions(llocal, swap):
    ask(llocal, 'Which model writes fastest?')
    request = swap.requests[-1]
    assert request['model'] == 'writer' and request['chat_template_kwargs'] == {'enable_thinking': False}
    assert request['messages'][0]['role'] == 'system' and '# Help text' in request['messages'][0]['content']
    assert sorted(tool['function']['name'] for tool in request['tools']) == sorted([tool['function']['name'] for tool in ASSISTANT_TOOLS] + list(ASSISTANT_FEATURES))
    assert [(message['role'], message['model']) for message in assistant_messages(llocal)] == [('user', ASSISTANT_CHAT), ('assistant', 'writer')]


def test_the_assistant_answers_with_its_default_model_whatever_the_page_picked(llocal, swap):
    write_settings({'defaults': {'assistant': 'coder'}})
    ask(llocal, 'Hello', model='moss')
    assert swap.requests[-1]['model'] == 'coder'


def test_default_models_are_read_and_set_through_the_api(llocal):
    assert llocal.get('/api/defaults').json()['chat'] == 'writer'
    changed = llocal.post('/api/defaults', {'role': 'agents', 'model': 'writer', 'agent': 'opencode'}).json()
    assert changed['agents']['opencode'] == 'writer'
    assert llocal.post('/api/defaults', {'role': 'chat', 'model': 'coder'}).json()['chat'] == 'coder'


def test_a_model_its_newest_benchmark_keeps_from_the_assistant_is_refused_as_the_assistants_model(llocal, tmp_path, monkeypatch):
    monkeypatch.setattr(app.bench, 'BENCH', tmp_path / 'bench.json')
    (tmp_path / 'bench.json').write_text(json.dumps([
        {'model': 'coder', 'date': '2026-10-29T21:00:00', 'verdict': {'suits': ['assistant', 'sessions'], 'warnings': []}},
        {'model': 'coder', 'date': '2026-10-30T09:00:00', 'verdict': {'suits': ['sessions'], 'warnings': ['misses requests the assistant must act on']}}]))
    refused = llocal.post('/api/defaults', {'role': 'assistant', 'model': 'coder'})
    assert refused.status == 400 and refused.json()['error'] == ('Coder 30B does not suit the assistant: its benchmark of 30 October says it '
                                                                 'misses requests the assistant must act on. Pick another model, or benchmark it again.')
    assert llocal.get('/api/defaults').json()['assistant'] == 'writer'
    assert llocal.post('/api/defaults', {'role': 'chat', 'model': 'coder'}).json()['chat'] == 'coder'
    assert llocal.post('/api/defaults', {'role': 'assistant', 'model': 'writer'}).json()['assistant'] == 'writer'


def answers_in_turn(*answers):
    pending = iter(answers)
    return lambda body: next(pending)


def test_the_assistant_looks_things_up_with_llocals_features_and_answers_with_what_they_found(llocal, swap, monkeypatch):
    monkeypatch.setattr(app.features, 'hf_files', lambda repo: {'files': [{'file': 'Coder-Q3.gguf', 'gb': 12.0}]})
    swap.answer = answers_in_turn({'chunks': [tool_call('model_files', {'repo': 'org/Coder-GGUF'})]}, {'chunks': [{'content': 'It has one file of 12 GB.'}]})
    ask(llocal, 'Which files does org/Coder-GGUF have?')
    found = swap.requests[-1]['messages'][-1]
    assert found['role'] == 'tool' and json.loads(found['content']) == {'files': [{'file': 'Coder-Q3.gguf', 'gb': 12.0}]}
    assert {'model_files', 'fit', 'add_model', 'remove_model'} <= {tool['function']['name'] for tool in swap.requests[-1]['tools']}
    answer = assistant_messages(llocal)[1]
    assert answer['content'] == 'It has one file of 12 GB.' and [step['name'] for step in answer['tools']] == ['model_files'] and answer['actions'] == []


def test_an_assistant_still_looking_things_up_when_its_rounds_run_out_answers_with_what_it_found(llocal, swap, monkeypatch):
    monkeypatch.setattr(app.features, 'hf_files', lambda repo: {'files': []})
    swap.answer = lambda body: {'chunks': [tool_call('model_files', {'repo': 'org/A-GGUF'})]} if body.get('tools') else {'chunks': [{'content': 'I found no files.'}]}
    ask(llocal, 'Which files does org/A-GGUF have?')
    assert len(swap.requests) == app.server.ASSISTANT_ROUNDS + 1 and 'tools' not in swap.requests[-1]
    assert assistant_messages(llocal)[1]['content'] == 'I found no files.'


def test_a_wrong_feature_call_reaches_the_assistant_as_one_plain_sentence(llocal, swap):
    swap.answer = answers_in_turn({'chunks': [tool_call('remove_model', {'id': 'helper'})]}, {'chunks': [{'content': 'There is no Helper.'}]})
    ask(llocal, 'Remove Helper')
    assert swap.requests[-1]['messages'][-1]['content'] == 'There is no model helper; the ids are writer, coder, moss, embed, suggester.'
    assert assistant_messages(llocal)[1]['actions'] == []


def test_a_change_the_assistant_prepares_waits_for_the_users_apply_and_the_chat_keeps_the_outcome(llocal, swap):
    swap.answer = answers_in_turn({'chunks': [tool_call('remove_model', {'id': 'coder'})]}, {'chunks': [{'content': 'Prepared; apply it below.'}]})
    events = ask(llocal, 'Remove the coder model').events()
    prepared = {'name': 'prepared_change', 'arguments': {'changes': ['removed model "coder"']}}
    assert {'actions': [prepared]} in events and 'coder' in load_config()['models']
    answer = assistant_messages(llocal)[1]
    assert answer['actions'] == [prepared]
    assert llocal.post('/api/assistant/prepared', {'jobId': answer['jobId'], 'apply': True}).json()['changes'] == ['removed model "coder"']
    assert 'coder' not in load_config()['models']
    assert assistant_messages(llocal)[1]['actions'] == [{**prepared, 'arguments': {**prepared['arguments'], 'outcome': 'applied'}}]


def test_a_change_prepared_after_the_models_changed_elsewhere_starts_from_them_and_never_undoes_them(llocal, swap, project):
    swap.answer = answers_in_turn({'chunks': [tool_call('remove_model', {'id': 'coder'})]}, {'chunks': [{'content': 'Prepared.'}]},
                                  {'chunks': [tool_call('remove_model', {'id': 'embed'})]}, {'chunks': [{'content': 'Prepared.'}]})
    ask(llocal, 'Remove the coder model')
    llocal.post('/api/assistant/prepared', {'jobId': assistant_messages(llocal)[1]['jobId'], 'apply': True})
    config = load_config()
    config['models']['helper'] = {**config['models']['writer'], 'name': 'Helper'}
    (project / 'models.yaml').write_text(json.dumps(config), encoding='utf-8')
    ask(llocal, 'Remove the embeddings model')
    assert assistant_messages(llocal)[3]['actions'][0]['arguments']['changes'] == ['removed model "embed"']


def test_a_prepared_change_is_not_applied_over_models_changed_since(llocal, swap):
    swap.answer = answers_in_turn({'chunks': [tool_call('remove_model', {'id': 'coder'})]}, {'chunks': [{'content': 'Prepared.'}]})
    ask(llocal, 'Remove the coder model')
    llocal.post('/api/assistant/remove', {'id': 'writer'})
    refused = llocal.post('/api/assistant/prepared', {'jobId': assistant_messages(llocal)[1]['jobId'], 'apply': True})
    assert refused.status == 400 and refused.json()['error'].startswith('The models, coding agents or tool servers changed since this was prepared')
    assert 'coder' in load_config()['models'] and 'writer' not in load_config()['models']


def test_a_dropped_change_leaves_the_models_as_they_were(llocal, swap):
    swap.answer = answers_in_turn({'chunks': [tool_call('remove_model', {'id': 'coder'})]}, {'chunks': [{'content': 'Prepared.'}]})
    ask(llocal, 'Remove the coder model')
    answer = assistant_messages(llocal)[1]
    llocal.post('/api/assistant/prepared', {'jobId': answer['jobId'], 'apply': False})
    assert 'coder' in load_config()['models'] and assistant_messages(llocal)[1]['actions'][0]['arguments']['outcome'] == 'dropped'


def test_actions_are_streamed_and_saved_with_the_answer(llocal, swap):
    swap.answer = lambda body: {'chunks': [{'content': 'Opening it.'}, tool_call('open_chat', {'chat_id': 'c1'})]}
    events = ask(llocal, 'Open my fox chat').events()
    assert {'actions': [{'name': 'open_chat', 'arguments': {'chat_id': 'c1'}}]} in events
    answer = assistant_messages(llocal)[1]
    assert answer['content'] == 'Opening it.' and answer['actions'] == [{'name': 'open_chat', 'arguments': {'chat_id': 'c1'}}]


def test_earlier_actions_reach_the_model_as_records_in_the_next_user_message(llocal, swap):
    swap.answer = lambda body: {'chunks': [{'content': 'Opening it.'}, tool_call('open_chat', {'chat_id': 'c1'})]}
    ask(llocal, 'Open my fox chat')
    swap.answer = lambda body: {'chunks': [{'content': 'Done.'}]}
    ask(llocal, 'Thanks')
    messages = swap.requests[-1]['messages']
    assert messages[-2] == {'role': 'assistant', 'content': 'Opening it.'}
    assert messages[-1]['content'].startswith('[You did: open_chat {"chat_id": "c1"}]') and messages[-1]['content'].endswith('Thanks')


@pytest.fixture
def work_copy(project, tmp_path):
    work = tmp_path / 'assistant-work'
    work.mkdir()
    for name in ('models.yaml', 'agents.yaml', 'mcp.yaml'):
        shutil.copy(project / name, work / name)
    (work / '.live-stamp').write_text(app.assistant_work.live_stamp(), encoding='utf-8')
    return work


def test_a_session_the_assistant_starts_opens_in_the_background_and_its_answer_keeps_the_session_for_the_card(llocal, swap, monkeypatch):
    import app.assistant
    opened_with = []
    monkeypatch.setattr(app.assistant, 'open_terminal', lambda request: opened_with.append(request) or {'opened': True, 'id': 's1', 'name': 'Assistant · writer'})
    swap.answer = lambda body: {'chunks': [{'content': 'Opening a session for it.'}, tool_call('start_assistant_session', {'request': 'add the Helper model'})]}
    events = ask(llocal, 'Please add the Helper model').events()
    action = {'name': 'start_assistant_session', 'arguments': {'request': 'add the Helper model', 'session': 's1'}}
    assert {'actions': [action]} in events and assistant_messages(llocal)[1]['actions'] == [action]
    assert opened_with == [{'assistant': 'add the Helper model', 'model': app.server.assistant_model()}]


def test_a_coding_agent_the_assistant_starts_opens_only_with_a_known_agent_model_and_folder(llocal, swap, monkeypatch, tmp_path):
    import app.assistant
    opened_with = []
    monkeypatch.setattr(app.assistant, 'open_terminal', lambda request: opened_with.append(request) or {'opened': True, 'id': 's2', 'name': 'OpenCode'})
    coder = app.server.model_statuses()[0]['id']
    calls = [tool_call('start_session', {'agent_id': 'opencode', 'model_id': coder, 'folder': str(tmp_path)}),
             tool_call('start_session', {'agent_id': 'opencode', 'model_id': coder}),
             tool_call('start_session', {'agent_id': 'opencode', 'model_id': 'no-such-model', 'folder': str(tmp_path)})]
    for index, call in enumerate(calls):
        call['tool_calls'][0] |= {'index': index, 'id': f'call_{index}'}
    swap.answer = lambda body: {'chunks': [{'content': 'Starting OpenCode.'}, *calls]}
    ask(llocal, 'Start OpenCode').events()
    sessions = [action['arguments'].get('session') for action in assistant_messages(llocal)[1]['actions']]
    assert sessions == ['s2', None, None] and opened_with == [{'agent': 'opencode', 'model': coder, 'folder': str(tmp_path)}]


def test_asking_the_assistant_for_a_change_opens_a_terminal_session_on_the_work_copy(llocal, swap, tmp_path, monkeypatch):
    opened_with = []
    monkeypatch.setattr(app.server, 'open_terminal', lambda request: opened_with.append(request) or {'opened': True, 'id': 't1', 'name': 'Assistant · writer'})
    assert llocal.post('/api/assistant/session', {'request': 'add the Helper model'}).json() == {'opened': True, 'id': 't1', 'name': 'Assistant · writer'}
    assert opened_with == [{'assistant': 'add the Helper model', 'model': app.server.assistant_model()}]


def test_a_feature_llocal_lacks_is_built_by_a_coding_agent_in_llocals_folder_when_the_user_says_so(llocal, swap, monkeypatch):
    swap.answer = lambda body: {'chunks': [{'content': 'llocal cannot close itself yet.'}, tool_call('offer_feature', {'feature': 'Close the app from the chat'})]}
    events = ask(llocal, 'Close llocal').events()
    assert {'actions': [{'name': 'offer_feature', 'arguments': {'feature': 'Close the app from the chat'}}]} in events
    opened_with = []
    monkeypatch.setattr(app.server, 'open_terminal', lambda request: opened_with.append(request) or {'opened': True, 'id': 't1', 'name': 'OpenCode · coder · llocal'})
    assert llocal.post('/api/assistant/add-feature', {'feature': 'Close the "app" from the chat'}).json()['id'] == 't1'
    request = opened_with[0]
    assert (request['agent'], request['model'], request['folder']) == ('opencode', 'coder', str(HERE))
    assert "Close the 'app' from the chat" in request['prompt'] and '"' not in request['prompt']


def test_a_missing_feature_is_built_with_the_coding_model_that_reads_the_most_unless_its_benchmark_keeps_it_from_agents(llocal, project, tmp_path, monkeypatch):
    config = json.loads((project / 'models.yaml').read_text(encoding='utf-8'))
    config['models']['bigcoder'] = {**config['models']['writer'], 'name': 'Big Coder', 'cmd': config['models']['writer']['cmd'].replace('-c 8192', '-c 65536'),
                                    'metadata': {**config['models']['writer']['metadata'], 'kind': 'coding'}}
    (project / 'models.yaml').write_text(json.dumps(config), encoding='utf-8')
    monkeypatch.setattr(app.bench, 'BENCH', tmp_path / 'bench.json')
    opened_with = []
    monkeypatch.setattr(app.server, 'open_terminal', lambda request: opened_with.append(request) or {'opened': True, 'id': 't1', 'name': 'OpenCode'})
    llocal.post('/api/assistant/add-feature', {'feature': 'Close the app'})
    (tmp_path / 'bench.json').write_text(json.dumps([{'model': 'bigcoder', 'date': '2026-10-30T09:00:00', 'verdict': {'suits': ['sessions'], 'warnings': []}}]))
    llocal.post('/api/assistant/add-feature', {'feature': 'Close the app'})
    assert [request['model'] for request in opened_with] == ['bigcoder', 'coder']


def test_without_a_coding_model_a_text_model_builds_the_feature_and_without_either_the_page_hears_why(llocal, project, monkeypatch):
    opened_with = []
    monkeypatch.setattr(app.server, 'open_terminal', lambda request: opened_with.append(request) or {'opened': True, 'id': 't1', 'name': 'OpenCode'})
    config = json.loads((project / 'models.yaml').read_text(encoding='utf-8'))
    del config['models']['coder']
    (project / 'models.yaml').write_text(json.dumps(config), encoding='utf-8')
    llocal.post('/api/assistant/add-feature', {'feature': 'Close the app'})
    assert opened_with[0]['model'] == 'writer'
    del config['models']['writer']
    (project / 'models.yaml').write_text(json.dumps(config), encoding='utf-8')
    refused = llocal.post('/api/assistant/add-feature', {'feature': 'Close the app'})
    assert refused.status == 400 and refused.json() == {'error': 'There is no text or coding model to build it with; add one first.'}


def test_apply_writes_the_work_copy_into_the_real_files(llocal, swap, work_copy):
    config = json.loads((work_copy / 'models.yaml').read_text(encoding='utf-8'))
    config['models']['helper'] = {'name': 'Helper', 'cmd': 'helper.bat', 'metadata': {'kind': 'text', 'note': 'Helps.', 'badges': []}}
    (work_copy / 'models.yaml').write_text(json.dumps(config), encoding='utf-8')
    result = llocal.post('/api/assistant/apply', {}).json()
    assert result['changes'] == ['added model "helper"'] and 'helper' in load_config()['models']


def test_a_work_copy_that_cannot_be_applied_changes_nothing(llocal, swap, work_copy, project):
    (work_copy / 'models.yaml').write_text('models: [broken', encoding='utf-8')
    before = (project / 'models.yaml').read_text(encoding='utf-8')
    response = llocal.post('/api/assistant/apply', {})
    assert response.status == 500 and 'models.yaml' in response.json()['error']
    assert (project / 'models.yaml').read_text(encoding='utf-8') == before


def test_the_assistant_overview_lists_models_skills_and_tool_servers(llocal):
    overview = llocal.get('/api/assistant').json()
    assert [model['id'] for model in overview['models']] == ['writer', 'coder', 'moss', 'embed', 'suggester']
    assert [skill['id'] for skill in overview['skills']] == ['models'] and [server['id'] for server in overview['servers']] == ['search']


def test_agents_are_listed_with_their_ids(llocal):
    assert [(agent['id'], agent['name']) for agent in llocal.get('/api/agents').json()] == [('opencode', 'OpenCode')]


def test_a_bench_runs_as_a_queue_job_and_answers_with_its_row(llocal, monkeypatch):
    from app.state import active_jobs
    seen = []
    monkeypatch.setattr(app.server, 'bench_model', lambda job, strengths: seen.append(([job['kind'] for job in active_jobs.values()], strengths)) or {'model': job['model'], 'verdict': {}})
    assert llocal.post('/api/bench', {'model': 'writer'}).json() == {'model': 'writer', 'verdict': {}}
    llocal.post('/api/bench', {'model': 'writer', 'strengths': True})
    assert seen == [(['bench'], False), (['bench'], True)]


def test_a_stopped_bench_ends_its_strength_run_and_keeps_no_row(llocal, monkeypatch, tmp_path):
    import sys
    import threading
    import time
    import app.bench
    import app.strengths
    from app.state import active_jobs
    started = tmp_path / 'started'
    monkeypatch.setattr(app.bench, 'gpu_conditions', lambda: {})
    monkeypatch.setattr(app.bench, 'text_numbers', lambda model_id, entry, job: {})
    monkeypatch.setattr(app.strengths, 'INSPECT', tmp_path)
    monkeypatch.setattr(app.strengths, 'strength_command', lambda *arguments: [sys.executable, '-c', f"open(r'{started}', 'w').close(); import time; time.sleep(60)"])
    answer = {}
    bench = threading.Thread(target=lambda: answer.update(response=llocal.post('/api/bench', {'model': 'writer', 'strengths': True})))
    bench.start()
    deadline = time.time() + 15
    while not started.exists() and time.time() < deadline:
        time.sleep(0.1)
    llocal.post('/api/jobs/stop', {'jobId': next(iter(active_jobs))})
    bench.join(10)
    assert not bench.is_alive() and answer['response'].json() == {'error': 'stopped'}
    assert not app.bench.BENCH.exists()


def test_a_feature_runs_in_llocal_and_a_refusal_comes_back_as_a_sentence(llocal):
    overview = llocal.post('/api/features/overview', {'arguments': {}, 'asker': None}).json()
    assert [model['id'] for model in overview['models']] == ['writer', 'coder', 'moss', 'embed', 'suggester'] and [agent['id'] for agent in overview['agents']] == ['opencode']
    refused = llocal.post('/api/features/delegate', {'arguments': {'task': 'Look at this.'}, 'asker': 'no-such-session'})
    assert refused.status == 400 and refused.json() == {'error': "Only an agent session in llocal's terminal can delegate a task."}
    assert llocal.post('/api/features/delegate', {'arguments': {}, 'asker': None}).json() == {'error': 'delegate takes task, model; missing: task.'}
    assert llocal.post('/api/features/install', {'arguments': {}}).json() == {'error': 'There is no feature "install"; the features are this_pc, llocal_help, overview, search_models, model_files, fit, add_model, remove_model, apply, discard, set_theme, draw_picture, bench, ask_model, delegate.'}


def test_the_pages_start_marks_a_working_version_and_a_repair_start_opens_the_repair_session(llocal, monkeypatch, tmp_path):
    repaired = []
    monkeypatch.setattr(app.server, 'mark_working', lambda: True)
    monkeypatch.setattr(app.server, 'repair_session', lambda folder: repaired.append(folder))
    assert llocal.post('/api/booted', {}).json() == {'ok': True} and repaired == []
    monkeypatch.setenv('LLOCAL_REPAIR', str(tmp_path))
    llocal.post('/api/booted', {})
    assert repaired == [str(tmp_path)]


def test_the_colors_are_read_and_set_through_the_api_and_a_wrong_one_is_refused(llocal):
    assert llocal.get('/api/theme').json() == {'mode': 'system', 'accent': None, 'colors': None}
    chosen = llocal.post('/api/theme', {'mode': 'dark', 'accent': '#1f5c3a'}).json()
    assert chosen['mode'] == 'dark' and chosen['colors']['dark']['adjusted'] and llocal.get('/api/theme').json() == chosen
    refused = llocal.post('/api/theme', {'accent': 'green'})
    assert refused.status == 400 and refused.json()['error'].startswith('accent is a colour as #rrggbb')
