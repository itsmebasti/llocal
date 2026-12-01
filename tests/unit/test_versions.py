"""Working versions: every start keeps a snapshot of its code, the page's start makes it a working version, and start.py runs one again
when llocal does not start. All against a throwaway git repository, never llocal's own."""
import ast
import json
import subprocess
import sys
import time

import pytest

import app.versions
import start
from app.config import HERE
from app.versions import mark_working, snapshot_this_start, working_versions


def git(folder, *arguments):
    return subprocess.run(['git', *arguments], cwd=folder, capture_output=True, text=True, check=True).stdout.strip()


@pytest.fixture
def project(tmp_path, monkeypatch):
    for name in ('AUTHOR', 'COMMITTER'):
        monkeypatch.setenv(f'GIT_{name}_NAME', 'llocal test')
        monkeypatch.setenv(f'GIT_{name}_EMAIL', 'test@llocal.invalid')
    folder = tmp_path / 'project'
    folder.mkdir()
    git(folder, 'init', '-q')
    (folder / 'llocal.py').write_text('print("one")\n', encoding='utf-8')
    git(folder, 'add', '-A')
    git(folder, 'commit', '-q', '-m', 'First version')
    monkeypatch.setattr(app.versions, 'HERE', folder)
    monkeypatch.setattr(app.versions, 'RUNNING', tmp_path / 'running.json')
    monkeypatch.setattr(start, 'HERE', folder)
    monkeypatch.setattr(start, 'DATA', tmp_path)
    monkeypatch.setattr(start, 'VERSIONS', tmp_path / 'versions')
    return folder


def test_a_snapshot_holds_uncommitted_and_new_files_and_leaves_the_folder_untouched(project):
    (project / 'llocal.py').write_text('print("two")\n', encoding='utf-8')
    (project / 'features.py').write_text('FEATURES = {}\n', encoding='utf-8')
    status = git(project, 'status', '--porcelain')
    snapshot_this_start()
    started = git(project, 'rev-parse', 'refs/llocal/started')
    assert git(project, 'show', f'{started}:llocal.py') == 'print("two")' and git(project, 'show', f'{started}:features.py') == 'FEATURES = {}'
    assert git(project, 'status', '--porcelain') == status and 'First version' in git(project, 'log', '-1', '--format=%s', started)


def test_a_start_becomes_a_working_version_once_and_unchanged_code_adds_none(project, monkeypatch):
    monkeypatch.setattr(app.versions, 'KEPT', 2)
    snapshot_this_start()
    assert mark_working() is True and mark_working() is False and len(working_versions()) == 1
    snapshot_this_start()
    mark_working()
    assert len(working_versions()) == 1
    for text in ('two', 'three'):
        (project / 'llocal.py').write_text(f'print("{text}")\n', encoding='utf-8')
        snapshot_this_start()
        mark_working()
    newest = working_versions()
    assert len(newest) == 2 and git(project, 'show', f"{newest[0]['commit']}:llocal.py") == 'print("three")'


def test_a_start_from_a_versions_folder_keeps_no_snapshot(project, tmp_path, monkeypatch):
    monkeypatch.setattr(app.versions, 'HERE', app.versions.VERSIONS / 'abc123')
    snapshot_this_start()
    assert mark_working() is True and json.loads((tmp_path / 'running.json').read_text(encoding='utf-8'))['snapshot'] is None


def test_the_launcher_uses_only_the_standard_library():
    tree = ast.parse((HERE / 'start.py').read_text(encoding='utf-8'))
    modules = {alias.name.split('.')[0] for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
    modules |= {node.module.split('.')[0] for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    assert modules <= sys.stdlib_module_names


def test_the_launcher_sees_a_start_that_crashes_and_keeps_its_log(project, tmp_path):
    (project / 'llocal.py').write_text('raise ImportError("cannot import name \'features\'")\n', encoding='utf-8')
    assert start.start(project, tmp_path / 'last-start.log') is False
    assert "ImportError: cannot import name 'features'" in start.failure_text()


def test_the_launcher_sees_a_start_whose_page_came_up(project, tmp_path):
    (project / 'llocal.py').write_text(f'import json, time\nopen(r"{tmp_path / "running.json"}", "w").write(json.dumps({{"booted": time.time()}}))\n'
                                       'time.sleep(30)\n', encoding='utf-8')
    began = time.time()
    assert start.start(project, tmp_path / 'last-start.log') is True and time.time() - began < 20


def test_an_earlier_version_runs_from_its_own_folder_and_folders_of_dropped_versions_go(project, tmp_path):
    first = git(project, 'rev-parse', 'HEAD')
    git(project, 'update-ref', 'refs/llocal/working/1', first)
    stale = tmp_path / 'versions' / 'stale'
    git(project, 'worktree', 'add', '--detach', str(stale), first)
    (project / 'llocal.py').write_text('print("two")\n', encoding='utf-8')
    git(project, 'commit', '-q', '-am', 'Second version')
    folder = start.version_folder(start.working_versions()[0])
    assert (folder / 'llocal.py').read_text(encoding='utf-8') == 'print("one")\n' and not stale.exists()
    assert start.working_versions() == [{'commit': first, 'subject': 'First version'}]


def test_the_launcher_finds_no_running_llocal_on_a_dead_port():
    assert start.is_running() is False


def test_a_commit_subject_with_any_character_does_not_stop_the_start(project):
    (project / 'llocal.py').write_text('print("two")\n', encoding='utf-8')
    git(project, 'commit', '-q', '-am', 'No ☰ menu: Settings open with ⚙')
    snapshot_this_start()
    mark_working()
    assert working_versions()[0]['subject'].endswith('No ☰ menu: Settings open with ⚙')
    assert start.working_versions()[0]['subject'].endswith('No ☰ menu: Settings open with ⚙')
