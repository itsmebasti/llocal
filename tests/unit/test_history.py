"""The config history, the check for uncommitted work and the Back up button, against a throwaway repository and remote."""
import json
import subprocess

import pytest

import app.history
from app.config import APP_DATA
from app.history import back_up, commit_message, config_versions, remember_config, restore_config, uncommitted, uncommitted_report


def git(folder, *arguments):
    return subprocess.run(['git', *arguments], cwd=folder, capture_output=True, text=True, check=True).stdout.strip()


@pytest.fixture
def identity(monkeypatch):
    for name in ('AUTHOR', 'COMMITTER'):
        monkeypatch.setenv(f'GIT_{name}_NAME', 'llocal test')
        monkeypatch.setenv(f'GIT_{name}_EMAIL', 'test@llocal.invalid')


@pytest.fixture
def history(tmp_path, monkeypatch, identity):
    monkeypatch.setattr(app.history, 'APP_DATA', tmp_path)
    monkeypatch.setattr(app.history, 'HISTORY', tmp_path / 'config-history')
    return tmp_path


@pytest.fixture
def project(tmp_path, monkeypatch, identity):
    remote = tmp_path / 'remote.git'
    git(tmp_path, 'init', '-q', '--bare', str(remote))
    folder = tmp_path / 'project'
    folder.mkdir()
    git(folder, 'init', '-q')
    (folder / 'llocal.py').write_text('print("one")\n', encoding='utf-8')
    git(folder, 'add', '-A')
    git(folder, 'commit', '-q', '-m', 'First version')
    git(folder, 'remote', 'add', 'origin', str(remote))
    git(folder, 'push', '-q', '-u', 'origin', 'HEAD')
    monkeypatch.setattr(app.history, 'HERE', folder)
    return folder


def test_every_config_change_is_a_commit_with_its_message_and_an_unchanged_state_adds_none(history):
    (history / 'models.yaml').write_text('{"models": {}}', encoding='utf-8')
    (history / 'settings.json').write_text('{"accessCode": "secret"}', encoding='utf-8')
    remember_config('First models')
    remember_config('Nothing changed')
    (history / 'models.yaml').write_text('{"models": {"qwen36": {}}}', encoding='utf-8')
    remember_config('Assistant: added model "qwen36"')
    assert [version['message'] for version in config_versions()] == ['Assistant: added model "qwen36"', 'First models']
    assert 'settings.json' not in git(history, f'--git-dir={history / "config-history"}', 'ls-tree', '--name-only', 'HEAD')


def test_going_back_restores_the_files_and_is_itself_a_commit(history):
    (history / 'models.yaml').write_text('{"models": {}}', encoding='utf-8')
    remember_config('Empty list')
    (history / 'models.yaml').write_text('{"models": {"broken": {}}}', encoding='utf-8')
    remember_config('Added a broken model')
    empty = config_versions()[1]
    restore_config(empty['commit'])
    assert json.loads((history / 'models.yaml').read_text(encoding='utf-8')) == {'models': {}}
    assert config_versions()[0]['message'] == f"Back to {empty['date']}: Empty list"


def test_the_check_names_what_a_commit_would_miss(project):
    assert uncommitted(project) == [] and uncommitted_report(project) == ''
    (project / 'llocal.py').write_text('print("two")\n', encoding='utf-8')
    (project / 'features.py').write_text('FEATURES = {}\n', encoding='utf-8')
    assert uncommitted(project) == ['changed: llocal.py', 'new: features.py']
    assert 'Not committed, so a backup would miss it' in uncommitted_report(project) and 'new: features.py' in uncommitted_report(project)


def test_back_up_commits_everything_with_the_models_message_and_pushes(project, tmp_path, monkeypatch):
    monkeypatch.setattr(app.history, 'commit_message', lambda model_id, missing: 'Add the features list')
    (project / 'features.py').write_text('FEATURES = {}\n', encoding='utf-8')
    assert back_up('writer') == {'committed': 'Add the features list', 'pushed': True}
    assert git(tmp_path / 'remote.git', 'log', '-1', '--format=%s') == 'Add the features list' and uncommitted(project) == []
    assert back_up('writer') == {'committed': None, 'pushed': True}


def test_without_an_answering_model_the_message_names_the_changed_files(project):
    (project / 'features.py').write_text('FEATURES = {}\n', encoding='utf-8')
    git(project, 'add', '-A')
    assert commit_message('writer', ['new: features.py']) == 'Back up: features.py'
