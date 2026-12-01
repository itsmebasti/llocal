import ctypes
import os
import subprocess
import sys
from pathlib import Path

from .config import HERE, PORT

MIN_SECONDS = 8
LABELS = {'chat': 'Answer ready', 'assistant': 'The llocal assistant answered', 'compact': 'Chat compacted', 'condense': 'Prompt condensed',
          'download': 'Download finished', 'agent': 'Session ended', 'document': 'Document read', 'bench': 'Benchmark finished', 'backup': 'Backup pushed'}
PICTURE_LABELS = {'png': 'Picture ready', 'mp4': 'Video ready', 'gif': 'GIF ready', 'story': 'Story ready'}


def notify_done(job, seconds, remote=False):
    """A Windows notification when a job that took a while ends while llocal's window is not in front; nothing for the phone, loads and uploads."""
    label = PICTURE_LABELS.get(job.get('output')) if job.get('kind') == 'picture' and not job.get('pasted') else LABELS.get(job.get('kind'))
    if not label or remote or job.get('private') or seconds < MIN_SECONDS or llocal_in_front():
        return
    show_toast(label, ' '.join(str(job.get('text') or '').split())[:150] or label, f"llocal://open/{job.get('session', '')}/{job.get('jobId', '')}")


def llocal_in_front():
    user32 = ctypes.windll.user32
    title = ctypes.create_unicode_buffer(64)
    user32.GetWindowTextW(user32.GetForegroundWindow(), title, 64)
    return title.value == 'llocal'


def show_toast(title, text, launch=''):
    """notify.ps1 shows the toast as llocal (its Start Menu shortcut carries llocal's app id; the script creates it on first use); a click opens the launch link."""
    environment = {**os.environ, 'LLOCAL_TITLE': title, 'LLOCAL_TEXT': text, 'LLOCAL_LAUNCH': launch, 'LLOCAL_ICON_PNG': str(HERE / 'icon.png'),
                   'LLOCAL_ICON_ICO': str(HERE / 'icon.ico'), 'LLOCAL_TARGET': windowed_python(), 'LLOCAL_ARGS': f'"{HERE / "llocal.py"}"', 'LLOCAL_WORKDIR': str(HERE)}
    subprocess.Popen(['powershell', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File', str(HERE / 'app' / 'notify.ps1')], env=environment,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)


def windowed_python():
    windowed = Path(sys.executable).with_name('pythonw.exe')
    return str(windowed if windowed.exists() else sys.executable)


def register_link_type():
    """llocal:// links (from notifications) run `llocal.py open <link>` for this user; no admin rights, re-written at every start."""
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r'Software\Classes\llocal') as key:
        winreg.SetValueEx(key, '', 0, winreg.REG_SZ, 'URL:llocal')
        winreg.SetValueEx(key, 'URL Protocol', 0, winreg.REG_SZ, '')
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r'Software\Classes\llocal\shell\open\command') as key:
        winreg.SetValueEx(key, '', 0, winreg.REG_SZ, f'"{windowed_python()}" "{HERE / "llocal.py"}" open "%1"')


def open_link(link):
    """`llocal.py open llocal://open/<session>/<job>`: tells the running llocal to show that prompt and come to the front."""
    import json
    import urllib.request
    session_id, _, job_id = link.removeprefix('llocal://open/').strip('/').partition('/')
    request = urllib.request.Request(f'http://127.0.0.1:{PORT}/api/focus', json.dumps({'session': session_id, 'job': job_id}).encode(), {'Content-Type': 'application/json'})
    urllib.request.urlopen(request, timeout=5).read()
