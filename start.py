"""Starts llocal and stays until its page is up. When llocal does not start, it shows why and offers the last working versions, which run
from their own folder with the same data; one of them can open an agent session to repair this folder. With --pick it offers the versions
right away. Standard library only and nothing from app/: it has to work when llocal does not."""
import json
import os
import subprocess
import sys
import time
import tkinter
import urllib.request
from pathlib import Path
from tkinter import ttk

HERE = Path(__file__).resolve().parent
DATA = Path(os.environ['LOCALAPPDATA']) / 'llocal'
VERSIONS = DATA / 'versions'
PORT = int(os.environ.get('LLOCAL_PORT', 7878))
WAIT_SECONDS = 120


def main():
    if is_running():
        post('/api/focus', {})
        return
    if '--pick' not in sys.argv and start(HERE, DATA / 'last-start.log'):
        return
    choice = ask(failure_text(), working_versions())
    if choice:
        version, repair = choice
        start(version_folder(version), DATA / 'recovery-start.log', {'LLOCAL_REPAIR': str(HERE)} if repair else {})


def is_running():
    try:
        with urllib.request.urlopen(f'http://127.0.0.1:{PORT}/api/status', timeout=3):
            return True
    except OSError:
        return False


def post(path, body):
    request = urllib.request.Request(f'http://127.0.0.1:{PORT}{path}', json.dumps(body).encode(), {'Content-Type': 'application/json'})
    with urllib.request.urlopen(request, timeout=5):
        pass


def start(folder, log, environment=None):
    """Starts llocal.py from the folder and waits until its page reports that it started; False when it ends or hangs before that."""
    started = time.time()
    with open(log, 'w', encoding='utf-8') as output:
        process = subprocess.Popen([str(Path(sys.executable).with_name('pythonw.exe')), str(folder / 'llocal.py')], cwd=folder, stdout=output,
                                   stderr=subprocess.STDOUT, env={**os.environ, **(environment or {})})
    while time.time() - started < WAIT_SECONDS:
        if booted_since(started):
            return True
        if process.poll() is not None:
            return False
        time.sleep(1)
    subprocess.run(['taskkill', '/T', '/F', '/PID', str(process.pid)], capture_output=True)
    return False


def booted_since(moment):
    try:
        running = json.loads((DATA / 'running.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return False
    return bool(running.get('booted')) and running['booted'] >= moment


def failure_text():
    log = DATA / 'last-start.log'
    lines = log.read_text(encoding='utf-8', errors='replace').strip().splitlines()[-25:] if log.exists() else []
    if '--pick' in sys.argv:
        return 'Pick a version of llocal to start.'
    return 'llocal did not start. The end of its log:\n\n' + ('\n'.join(lines) or '(nothing was written)')


def working_versions():
    lines = git('for-each-ref', 'refs/llocal/working', '--sort=-refname', '--format=%(objectname)%09%(contents:subject)').splitlines()
    return [dict(zip(('commit', 'subject'), line.split('\t', 1))) for line in lines if line]


def version_folder(version):
    """An earlier version runs from its own folder under %LOCALAPPDATA%\\llocal\\versions; folders of versions no longer kept are removed."""
    kept = {item['commit'][:12] for item in working_versions()}
    for folder in VERSIONS.glob('*') if VERSIONS.exists() else []:
        if folder.name not in kept:
            git('worktree', 'remove', '--force', str(folder))
    folder = VERSIONS / version['commit'][:12]
    if not folder.exists():
        git('worktree', 'add', '--detach', str(folder), version['commit'])
    git('worktree', 'prune')
    return folder


def git(*arguments):
    return subprocess.run(['git', *arguments], cwd=HERE, capture_output=True, text=True, encoding='utf-8', errors='replace', check=True,
                          creationflags=subprocess.CREATE_NO_WINDOW).stdout.strip()


def ask(text, versions):
    """The recovery window: why llocal did not start, and the working versions to start instead; returns the pick and whether to repair."""
    window = tkinter.Tk()
    window.title('llocal')
    window.minsize(560, 0)
    chosen = {}
    ttk.Label(window, text=text, wraplength=760, justify='left', font=('Consolas', 9)).pack(fill='x', padx=16, pady=(16, 8))
    if not versions:
        ttk.Label(window, text='There is no working version yet: one is kept each time llocal starts.').pack(fill='x', padx=16, pady=8)
    listing = tkinter.Listbox(window, height=min(len(versions), 10) or 1, activestyle='none')
    for version in versions:
        listing.insert('end', version['subject'])
    if versions:
        listing.selection_set(0)
        listing.pack(fill='x', padx=16, pady=8)
    buttons = ttk.Frame(window)
    buttons.pack(fill='x', padx=16, pady=(8, 16))

    def pick(repair):
        if listing.curselection():
            chosen.update(version=versions[listing.curselection()[0]], repair=repair)
        window.destroy()

    if versions:
        ttk.Button(buttons, text='Start this version', command=lambda: pick(False)).pack(side='left')
        ttk.Button(buttons, text='Start it and let an agent repair this one', command=lambda: pick(True)).pack(side='left', padx=8)
    ttk.Button(buttons, text='Close', command=window.destroy).pack(side='right')
    window.mainloop()
    return (chosen['version'], chosen['repair']) if chosen else None


if __name__ == '__main__':
    main()
