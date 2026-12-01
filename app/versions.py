"""Every start keeps a snapshot of the code it runs; once the page has started, the snapshot becomes a working version that start.py can run
again when a later change breaks llocal."""
import os
import subprocess
import tempfile
import time

from .config import APP_DATA, HERE, read_json, write_json

RUNNING = APP_DATA / 'running.json'
VERSIONS = APP_DATA / 'versions'
START_LOG = APP_DATA / 'last-start.log'
KEPT = 10
REPAIR_PROMPT = ('llocal in this folder does not start; its start log is {log}. Find the cause and propose one fix: say what is wrong and show '
                 'the change, then wait for my answer. Change files only when I accept, then run py -3.12 -m pytest; when I reject or ask for '
                 'another one, propose a different fix.')


def snapshot_this_start():
    """The code as it is now, uncommitted and new files included, kept under refs/llocal/started; the folder and its index stay untouched."""
    if HERE.parent == VERSIONS or not (HERE / '.git').exists():
        write_json(RUNNING, {'snapshot': None, 'started': time.time(), 'booted': None})
        return
    with tempfile.TemporaryDirectory() as folder:
        index = {'GIT_INDEX_FILE': os.path.join(folder, 'index')}
        git('read-tree', 'HEAD', **index)
        git('add', '-A', **index)
        tree = git('write-tree', **index)
    subject = git('log', '-1', '--format=%s')[:100]
    snapshot = git('commit-tree', tree, '-p', 'HEAD', '-m', f"{time.strftime('%Y-%m-%d %H:%M')} {subject}")
    git('update-ref', 'refs/llocal/started', snapshot)
    write_json(RUNNING, {'snapshot': snapshot, 'started': time.time(), 'booted': None})


def mark_working():
    """The page has started: this start's snapshot becomes the newest working version, unless its code equals the newest one; ten are kept."""
    running = read_json(RUNNING, {})
    if running.get('booted'):
        return False
    write_json(RUNNING, {**running, 'booted': time.time()})
    snapshot = running.get('snapshot')
    if snapshot:
        newest = working_versions()[:1]
        if not newest or git('rev-parse', f'{newest[0]["commit"]}^{{tree}}') != git('rev-parse', f'{snapshot}^{{tree}}'):
            git('update-ref', f'refs/llocal/working/{time.time_ns()}', snapshot)
        for version in working_versions()[KEPT:]:
            git('update-ref', '-d', version['ref'])
    return True


def working_versions():
    lines = git('for-each-ref', 'refs/llocal/working', '--sort=-refname', '--format=%(refname)%09%(objectname)%09%(contents:subject)').splitlines()
    return [dict(zip(('ref', 'commit', 'subject'), line.split('\t'))) for line in lines if line]


def git(*arguments, **environment):
    return subprocess.run(['git', *arguments], cwd=HERE, capture_output=True, text=True, encoding='utf-8', errors='replace', check=True, env={**os.environ, **environment},
                          creationflags=subprocess.CREATE_NO_WINDOW).stdout.strip()
