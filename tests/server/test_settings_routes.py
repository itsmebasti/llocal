import json

from app.config import load_config
from app.models import settings_of
from app.state import memory


def test_settings_show_the_defaults_and_the_trained_context(llocal, swap):
    settings = llocal.get('/api/settings?id=writer').json()
    assert settings['available'] is True and settings['defaults'] == {'context': 8192, 'mtp': False, 'thinking': -1, 'kv': 'f16'}
    assert settings['overrides'] == {} and settings['trainedContext'] == 32768 and settings['gpu'] == {'used': 1000, 'total': 16384}


def test_a_model_not_run_by_llama_cpp_has_no_settings(llocal):
    assert llocal.get('/api/settings?id=coder').json()['available'] is False


def test_applied_settings_are_overrides_in_swap_yaml_and_models_yaml_stays(llocal, swap, project):
    before = (project / 'models.yaml').read_text(encoding='utf-8')
    assert llocal.post('/api/settings/apply', {'id': 'writer', 'values': {'context': 16384, 'thinking': 0}}).json() == {'ok': True}
    settings = llocal.get('/api/settings?id=writer').json()
    assert settings['overrides'] == {'context': 16384, 'thinking': 0} and settings['current']['context'] == 16384
    swapped = json.loads((project / 'swap.yaml').read_text(encoding='utf-8'))['models']['writer']['cmd']
    assert settings_of(swapped)['context'] == 16384 and settings_of(swapped)['thinking'] == 0
    assert (project / 'models.yaml').read_text(encoding='utf-8') == before


def test_reset_to_defaults_drops_the_overrides(llocal, swap):
    llocal.post('/api/settings/apply', {'id': 'writer', 'values': {'context': 16384}})
    llocal.post('/api/settings/apply', {'id': 'writer', 'values': {'context': 8192}})
    assert llocal.get('/api/settings?id=writer').json()['overrides'] == {}


def test_save_as_default_writes_the_settings_into_models_yaml(llocal, swap):
    llocal.post('/api/settings/apply', {'id': 'writer', 'values': {'context': 16384}})
    assert llocal.post('/api/settings/save', {'id': 'writer'}).json() == {'ok': True}
    assert settings_of(load_config()['models']['writer']['cmd'])['context'] == 16384
    assert llocal.get('/api/settings?id=writer').json()['overrides'] == {}


def test_changed_settings_reset_the_measured_memory(llocal, swap):
    memory['writer'] = {'gpu': 9000, 'ram': 2000}
    llocal.post('/api/settings/apply', {'id': 'writer', 'values': {'context': 16384}})
    assert 'writer' not in memory


def test_model_cards_show_their_status_and_badges(llocal, swap):
    swap.running = {'writer': 'ready'}
    statuses = {model['id']: model for model in llocal.get('/api/models').json()}
    assert [statuses[model_id]['status'] for model_id in ('writer', 'coder', 'moss')] == ['ready', 'stopped', 'stopped']
    assert statuses['writer']['badges'] == ['Dense', '4-bit', '8k context'] and statuses['writer']['note'] == 'Writes letters.'


def test_a_model_llama_swap_is_starting_shows_as_loading(llocal, swap):
    swap.running = {'coder': 'starting'}
    assert {model['id']: model['status'] for model in llocal.get('/api/models').json()}['coder'] == 'loading'
