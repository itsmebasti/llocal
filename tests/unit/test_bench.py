"""The bench's own logic: how speeds are read, how the graphics card's state is parsed, and what the numbers say a model suits."""
from app.bench import filler, parse_conditions, speeds, verdict
from app.strengths import log_score, strength_command, strength_verdict

FAST_ASSISTANT = {'kind': 'text', 'context': 40960, 'read8k': 3400, 'write1k': 150.0, 'toolCalls': 5, 'toolProbes': 6, 'answersGerman': True, 'contextEnforced': True,
                  'thinkingBounded': True, 'conditionsUnderLoad': {'powerCap': False, 'thermalSlowdown': False}}


def test_a_fast_model_with_working_tool_calls_and_german_suits_every_text_job():
    assert verdict(FAST_ASSISTANT) == {'trustworthy': True, 'suits': ['assistant', 'sessions', 'coding agents'], 'warnings': []}


def test_a_slow_model_is_left_to_sessions_and_a_short_context_keeps_it_from_agents():
    assert verdict({**FAST_ASSISTANT, 'write1k': 20.0, 'context': 8192})['suits'] == ['sessions']


def test_a_model_that_reads_slowly_is_kept_from_the_assistant_and_agents_which_read_long_prompts():
    result = verdict({**FAST_ASSISTANT, 'read8k': 300})
    assert result['suits'] == ['sessions'] and 'reads long input slowly (8k tokens take about 27 s)' in result['warnings']


def test_each_weakness_becomes_a_plain_warning():
    weak = {**FAST_ASSISTANT, 'write1k': 5.0, 'toolCalls': 4, 'answersGerman': False, 'contextEnforced': False, 'thinkingBounded': False}
    result = verdict(weak)
    assert result['suits'] == []
    assert result['warnings'] == ['writes slower than 8 tokens per second', 'misses requests the assistant must act on', 'answers German questions in another language',
                                  'input longer than its context is not refused: it may silently lose the start', 'thinking runs past its budget']


def test_speeds_measured_while_the_card_was_held_back_are_marked_as_maybe_low():
    held_back = verdict({**FAST_ASSISTANT, 'conditionsUnderLoad': {'powerCap': True, 'thermalSlowdown': False}})
    assert held_back['trustworthy'] is False and 'speeds may be lower than usual' in held_back['warnings'][0]


def test_a_model_that_did_not_answer_suits_nothing():
    assert verdict({'kind': 'text', 'error': 'HTTP 500'}) == {'trustworthy': False, 'suits': [], 'warnings': ['did not answer: HTTP 500']}


def test_an_embedding_model_suits_documents_when_a_question_takes_under_half_a_second():
    assert verdict({'kind': 'embedding', 'msPerQuestion': 27})['suits'] == ['documents']


def test_speeds_come_from_llama_cpps_timings_or_else_from_tokens_over_time():
    assert speeds({'timings': {'prompt_per_second': 2400.5, 'predicted_per_second': 151.2}}) == {'read': 2400.5, 'write': 151.2}
    assert speeds({'timings': None, 'usage': {'completion_tokens': 100}, 'wall': 4.0}) == {'read': 0, 'write': 25.0}


def test_nvidia_smis_line_becomes_the_conditions_of_a_run():
    assert parse_conditions('2310, 97.43, 71, 14211, Not Active, Not Active, Not Active\n') == {
        'clockMHz': 2310, 'watts': 97, 'temperature': 71, 'memoryMiB': 14211, 'powerCap': False, 'thermalSlowdown': False}
    assert parse_conditions('1200, 55.00, 88, 9000, Active, Active, Not Active')['powerCap'] is True


def test_every_filler_is_new_and_about_the_asked_length():
    first, second = filler(1024), filler(1024)
    assert first != second and first.splitlines()[0] != second.splitlines()[0]
    assert 3500 <= len(first) <= 4500


def test_a_model_that_loses_the_start_of_long_input_is_warned_about():
    assert 'loses facts from the start of long input' in verdict({**FAST_ASSISTANT, 'longInput': False})['warnings']


def test_strength_scores_become_what_a_model_is_strong_and_weak_at():
    scores = {'math': 0.9, 'German': 0.82, 'knowledge': 0.25, 'science': 0.4, 'code': 0.3, 'tool calls': None}
    assert strength_verdict(scores) == {'strongAt': ['math', 'German'], 'weakAt': ['knowledge', 'code']}
    assert verdict({**FAST_ASSISTANT, 'strengths': scores})['strongAt'] == ['math', 'German']


def test_a_score_is_the_first_scorers_accuracy_and_a_failed_run_has_none():
    assert log_score({'status': 'success', 'results': {'scores': [{'metrics': {'accuracy': {'value': 0.8251}, 'stderr': {'value': 0.05}}}]}}) == 0.83
    assert log_score({'status': 'success', 'results': {'scores': [{'metrics': {'mean': {'value': 0.5}}}]}}) == 0.5
    assert log_score({'status': 'error', 'results': {}}) is None


def test_every_model_gets_the_same_sample_one_request_at_a_time():
    command = strength_command('qwen36', 'inspect_evals/mgsm', {'languages': '[de]'}, 40, 'logs')
    assert command[1:5] == ['eval', 'inspect_evals/mgsm', '--model', 'openai/qwen36'] and '-Tlanguages=[de]' in command
    joined = ' '.join(command)
    assert '-M responses_api=false' in joined and '--limit 40' in joined and '--sample-shuffle 42' in joined and '--max-connections 1' in joined and '--epochs 1' in joined


def test_benching_all_goes_fastest_first_through_llocal_and_leaves_out_models_that_have_strengths(monkeypatch, tmp_path, capsys):
    import json
    import app.bench
    import llocal
    monkeypatch.setattr(app.bench, 'BENCH', tmp_path / 'bench.json')
    (tmp_path / 'bench.json').write_text(json.dumps([{'model': 'done', 'strengths': {'math': 0.8}}, {'model': 'slow', 'verdict': {}}]), encoding='utf-8')
    monkeypatch.setattr(llocal, 'get_from_llocal', lambda path: [
        {'id': 'slow', 'kind': 'coding', 'speed': {'write': 12}}, {'id': 'pictures', 'kind': 'image', 'speed': None},
        {'id': 'fast', 'kind': 'text', 'speed': {'write': 90}}, {'id': 'done', 'kind': 'text', 'speed': {'write': 50}}, {'id': 'new', 'kind': 'text', 'speed': None}])
    benched = []
    monkeypatch.setattr(llocal, 'post_to_llocal', lambda path, body, timeout: benched.append((path, body)) or {'verdict': {'suits': ['sessions']}})
    llocal.bench_all(strengths=True)
    assert benched == [('/api/bench', {'model': model_id, 'strengths': True}) for model_id in ('fast', 'slow', 'new')]
    assert [json.loads(line)['model'] for line in capsys.readouterr().out.splitlines()] == ['fast', 'slow', 'new']


def test_benching_all_starts_no_new_model_after_the_given_time(monkeypatch, tmp_path, capsys):
    import datetime
    import json
    import app.bench
    import llocal
    monkeypatch.setattr(app.bench, 'BENCH', tmp_path / 'bench.json')
    monkeypatch.setattr(llocal, 'get_from_llocal', lambda path: [{'id': 'fast', 'kind': 'text', 'speed': {'write': 90}}, {'id': 'slow', 'kind': 'text', 'speed': {'write': 9}}])
    clock = iter([datetime.datetime(2026, 10, 30, 23, 0), datetime.datetime(2026, 10, 31, 9, 5)])
    monkeypatch.setattr(llocal, 'now', lambda: next(clock))
    benched = []
    monkeypatch.setattr(llocal, 'post_to_llocal', lambda path, body, timeout: benched.append(body['model']) or {})
    llocal.bench_all(strengths=True, until=datetime.datetime(2026, 10, 31, 9, 0))
    assert benched == ['fast'] and json.loads(capsys.readouterr().out.splitlines()[-1]) == {'model': 'slow', 'notStarted': 'past 09:00'}
