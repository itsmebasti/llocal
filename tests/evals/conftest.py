import os
from pathlib import Path

import pytest

import app.config
import app.models
from eval_runner import LLOCAL, SWAP, get_json


@pytest.fixture(autouse=True, scope='session')
def a_test_api_key():
    """The evals talk to the real llama-swap, which wants the user's real key, not the other layers' test key."""
    with pytest.MonkeyPatch.context() as patch:
        patch.delenv('LLOCAL_API_KEY', raising=False)
        yield


@pytest.fixture(scope='session', autouse=True)
def real_models():
    # Note: the other layers see a temp data folder; the evals judge the prompts with the models actually installed here.
    real = Path(os.environ['LLOCAL_REAL_LOCALAPPDATA']) / 'llocal'
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(app.config, 'CONFIG', real / 'models.yaml')
        patch.setattr(app.models, 'CONFIG', real / 'models.yaml')
        patch.setattr(app.config, 'AGENTS', real / 'agents.yaml')
        patch.setattr(app.config, 'MCP', real / 'mcp.yaml')
        patch.setattr(app.models, 'SWAP_EXE', real.parent / 'llama-swap' / 'llama-swap.exe')
        yield


@pytest.fixture(scope='session')
def eval_model(real_models):
    status = get_json(f'{LLOCAL}/api/status')
    assert status['jobs'] == 0 and status['agentSessions'] == 0, 'llocal is running a job or an agent session; run the evals when it is idle'
    assert status['private'] is False, 'a private session is running in some window'
    statuses = get_json(f'{LLOCAL}/api/models')
    loaded = next((model['id'] for model in statuses if model['status'] == 'ready' and model['kind'] in ('text', 'coding')), None)
    fastest = next(model['id'] for model in app.config.configured_models() if model['kind'] == 'text' and 'fastest' in model['note'].lower())
    chosen = os.environ.get('EVAL_MODEL') or loaded or fastest
    yield next(model for model in app.config.configured_models() if model['id'] == chosen)
    if chosen != loaded:
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(app.config, 'SWAP', SWAP)
            app.models.stop_model(chosen)


@pytest.fixture(autouse=True)
def real_swap(monkeypatch):
    # Note: patched per eval test, not via LLOCAL_SWAP_PORT: other layers import app first, and their dead port must stay.
    monkeypatch.setattr(app.config, 'SWAP', SWAP)


@pytest.fixture
def judge(request):
    def judged(output, problems):
        request.node.user_properties.append(('output', output))
        assert not problems, '; '.join(problems)
    return judged


def pytest_terminal_summary(terminalreporter):
    reports = [report for outcome in ('passed', 'failed', 'skipped') for report in terminalreporter.stats.get(outcome, [])
               if report.when == 'call' and '/evals/' in report.nodeid.replace('\\', '/')]
    if not reports:
        return
    groups = {}
    for report in reports:
        groups.setdefault(report.nodeid.split('::')[1].split('[')[0].removeprefix('test_'), []).append(report)
    terminalreporter.section('prompt evals')
    for group, group_reports in groups.items():
        passed = sum(report.passed for report in group_reports)
        skipped = sum(report.skipped for report in group_reports)
        terminalreporter.write_line(f'{group}: {passed}/{len(group_reports) - skipped} passed' + (f', {skipped} skipped' if skipped else ''))
        for report in group_reports:
            if report.failed:
                case = report.nodeid.split('[', 1)[1].rstrip(']') if '[' in report.nodeid else group
                output = dict(report.user_properties).get('output', '')
                terminalreporter.write_line(f'  FAIL {case}: {report.longrepr.reprcrash.message.splitlines()[0]}')
                terminalreporter.write_line('    ' + output[:3000].replace('\n', '\n    '))
