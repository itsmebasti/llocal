"""What llocal depends on, which version is here and which is newest; "Update everything" brings up to date what llocal can and names the rest."""
import json
import os
import re
import shutil
import subprocess
import urllib.request
import uuid
from pathlib import Path

from .config import HERE, LLAMA_SERVER_EXE, MCP, SWAP_EXE, configured_models, load_config, read_json, run_hidden, write_json
from .console import add_console_line
from .history import remember_config
from .mcp import stop_mcp_servers
from .queue import run_job
from .models import start_swap, stop_model, stop_swap
from .state import active_jobs
from .setup import fetch_programs, program_downloads, read_releases, cuda_available

KINETOGRAPH = Path(os.environ['LOCALAPPDATA']) / 'kinetograph' / 'node_modules' / 'kinetograph' / 'package.json'
COMFYUI = Path(os.environ['LOCALAPPDATA']) / 'comfyui-dl' / 'ComfyUI_windows_portable'
STRATA = Path(os.environ['LOCALAPPDATA']) / 'strata-src' / 'Strata'
PROGRAM_FOLDERS = [LLAMA_SERVER_EXE.parent, SWAP_EXE.parent]
AGENT_PACKAGES = {'opencode': ('OpenCode', 'opencode-ai'), 'claude': ('Claude Code', '@anthropic-ai/claude-code')}
BY_LLOCAL = ('program', 'pin', 'command')
COMMAND_SECONDS = 1800
OUTPUT_LINES = 40


def available_updates():
    """One row per dependency: its name, the version here, the newest one, and how it is updated: llocal does `program` (llama.cpp, llama-swap),
    `pin` (a tool server's version in mcp.yaml) and `command` (the row's command, after unloading the models in `stop`); the user does `after` (a coding
    agent, which cannot replace itself while it runs) and `code` (llocal's own Python packages, changed with its tests)."""
    rows = program_rows() + mcp_rows() + kinetograph_rows() + pip_rows() + comfyui_rows() + strata_rows() + agent_rows()
    return [row for row in rows if row['current'] != row['newest']]


def program_rows():
    releases, swap_release = read_releases()
    llama_tag = program_downloads(releases, swap_release, cuda_available())[0][0].split('-bin-')[0].removeprefix('llama-')
    return [{'name': 'llama.cpp', 'current': llama_cpp_version(), 'newest': llama_tag, 'how': 'program'},
            {'name': 'llama-swap', 'current': llama_swap_version(), 'newest': swap_release['tag_name'], 'how': 'program'}]


def llama_cpp_version():
    build = re.search(r'build (\d+)', version_output(LLAMA_SERVER_EXE))
    return f'b{build[1]}' if build else 'unknown'


def llama_swap_version():
    version = re.search(r'version: (v\d+)', version_output(SWAP_EXE))
    return version[1] if version else 'unknown'


def version_output(program):
    if not Path(program).exists():
        return ''
    finished = run_hidden([str(program), '--version'])
    return finished.stdout + finished.stderr


def mcp_rows():
    rows = []
    for server_id, server in read_json(MCP, {'servers': {}})['servers'].items():
        for argument in server.get('args', []):
            pinned = re.fullmatch(r'(@?[\w./-]+)@(\d[\w.-]*)', argument)
            if pinned:
                rows.append({'name': f"{pinned[1]} (tool server {server_id})", 'package': pinned[1], 'current': pinned[2], 'newest': npm_latest(pinned[1]), 'how': 'pin'})
    return rows


def kinetograph_rows():
    if not KINETOGRAPH.exists():
        return []
    current = json.loads(KINETOGRAPH.read_text(encoding='utf-8'))['version']
    return [{'name': 'kinetograph', 'current': current, 'newest': npm_latest('kinetograph'), 'how': 'command',
             'command': f'npm install --prefix "{KINETOGRAPH.parents[2]}" --ignore-scripts kinetograph@{npm_latest("kinetograph")}'}]


def comfyui_rows():
    """ComfyUI's portable build carries its own update scripts; the stable one moves to the newest release tag."""
    current = git_tag(COMFYUI / 'ComfyUI')
    if not current:
        return []
    return [{'name': 'ComfyUI', 'current': current, 'newest': github_latest('Comfy-Org/ComfyUI'), 'how': 'command',
             'command': str(COMFYUI / 'update' / 'update_comfyui_stable.bat'), 'stop': [model['id'] for model in configured_models() if model['kind'] == 'image']}]


def strata_rows():
    """Strata is a git clone with its own UPDATE.bat: the newest code, its engine and packages; the model files stay."""
    current = git_tag(STRATA)
    if not current:
        return []
    strata_models = [model_id for model_id, entry in load_config()['models'].items() if 'strata-src' in entry['cmd'].lower()]
    return [{'name': 'Strata', 'current': current, 'newest': github_latest('Niko1221/Strata'), 'how': 'command', 'command': str(STRATA / 'UPDATE.bat'),
             'stop': strata_models}]


def agent_rows():
    rows = []
    for program, (name, package) in AGENT_PACKAGES.items():
        current = installed_version(program)
        if current:
            newest = npm_latest(package)
            rows.append({'name': f'{name} (coding agent)', 'current': current, 'newest': newest, 'how': 'after', 'command': f'npm install -g {package}@{newest}'})
    return rows


def git_tag(folder):
    if not (folder / '.git').exists():
        return ''
    return run_hidden(['git', '-C', str(folder), 'describe', '--tags', '--abbrev=0']).stdout.strip()


def installed_version(program):
    path = shutil.which(program)
    if not path:
        return ''
    found = re.search(r'\d+\.\d+\.\d+', run_hidden([path, '--version']).stdout)
    return found[0] if found else ''


def github_latest(repo):
    return read_json_url(f'https://api.github.com/repos/{repo}/releases/latest')['tag_name']


def pip_rows():
    rows = []
    for line in (HERE / 'requirements.txt').read_text(encoding='utf-8').splitlines():
        pinned = re.fullmatch(r'([\w.-]+)==([\w.]+)', line.strip())
        if pinned:
            rows.append({'name': f'{pinned[1]} (Python package)', 'current': pinned[2], 'newest': pypi_latest(pinned[1]), 'how': 'code',
                         'command': f'py -3.12 -m pip install {pinned[1]}=={pypi_latest(pinned[1])}  (then the pin in requirements.txt)'})
    return rows


def npm_latest(package):
    return read_json_url(f'https://registry.npmjs.org/{package}/latest')['version']


def pypi_latest(package):
    return read_json_url(f'https://pypi.org/pypi/{package}/json')['info']['version']


def read_json_url(url):
    with urllib.request.urlopen(url, timeout=30) as response:
        return json.loads(response.read())


def update_everything():
    """A queue job: every row llocal can do, one after another; a row that fails is named with its reason (the programs put back as they were)
    and the next one still runs. Afterwards the list is read again, so a row still behind counts as failed."""
    job_id = str(uuid.uuid4())
    job = {'jobId': job_id, 'text': 'updating everything', 'model': 'llocal', 'kind': 'download', 'stage': 'looking up what is behind'}
    outcome = run_job(job, lambda: update_rows(job_id))
    add_console_line(f"[llocal] update: updated {', '.join(outcome['updated']) or 'nothing'}; failed {', '.join(outcome['failed']) or 'nothing'}")
    return outcome


def update_rows(job_id):
    rows = available_updates()
    failed = {}
    programs = [row for row in rows if row['how'] == 'program']
    if programs:
        active_jobs[job_id]['stage'] = 'updating llama.cpp and llama-swap'
        failed |= attempt([row['name'] for row in programs], lambda: replace_programs(job_id), restore_programs)
    pins = [row for row in rows if row['how'] == 'pin']
    if pins:
        active_jobs[job_id]['stage'] = 'raising the tool servers\' versions'
        failed |= attempt([row['name'] for row in pins], lambda: raise_pins(pins))
    for row in rows:
        if row['how'] == 'command':
            active_jobs[job_id]['stage'] = f"updating {row['name']}"
            failed |= attempt([row['name']], lambda row=row: run_update_command(row))
    active_jobs[job_id]['stage'] = 'checking'
    behind = {row['name']: row for row in available_updates()}
    for row in rows:
        if row['how'] in BY_LLOCAL and row['name'] in behind and row['name'] not in failed:
            failed[row['name']] = f"still {behind[row['name']]['current']} after the update, newest is {behind[row['name']]['newest']}"
    return {'updated': [row['name'] for row in rows if row['how'] in BY_LLOCAL and row['name'] not in failed], 'failed': failed,
            'left': [row for row in behind.values() if row['how'] not in BY_LLOCAL]}


def attempt(names, work, undo=None):
    """One updater failing must not stop the others: its rows get the reason, and `undo` puts back what it changed."""
    failed = {}
    try:
        work()
    except Exception as error:
        if undo:
            undo()
        failed = dict.fromkeys(names, str(error) if isinstance(error, RuntimeError) else repr(error))
    return failed


def raise_pins(rows):
    newest = {row['package']: row['newest'] for row in rows}
    config = read_json(MCP, {'servers': {}})
    for server in config['servers'].values():
        if 'args' in server:
            server['args'] = [newer_pin(argument, newest) for argument in server['args']]
    write_json(MCP, config)
    remember_config(f"Update: tool servers {', '.join(f'{package} {version}' for package, version in newest.items())}")
    stop_mcp_servers()


def newer_pin(argument, newest):
    pinned = re.fullmatch(r'(@?[\w./-]+)@(\d[\w.-]*)', argument)
    return f'{pinned[1]}@{newest[pinned[1]]}' if pinned and pinned[1] in newest else argument


def run_update_command(row):
    """The program's own updater, with the models that use the program unloaded, so its files are not in use; its output goes to the console."""
    for model_id in row.get('stop', []):
        stop_model(model_id)
    script = Path(row['command'])
    command = f'"{script}"' if script.is_file() else row['command']
    finished = subprocess.run(command, shell=True, cwd=script.parent if script.is_file() else None, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                              errors='replace', timeout=COMMAND_SECONDS, creationflags=subprocess.CREATE_NO_WINDOW)
    output = (finished.stdout + finished.stderr).strip().splitlines()[-OUTPUT_LINES:]
    for line in output:
        add_console_line(f"[{row['name']}] {line}")
    if finished.returncode:
        raise RuntimeError(f"its update command ended with code {finished.returncode}: {' / '.join(output[-3:])}")


def replace_programs(job_id):
    """Before the new versions arrive, the programs there are kept next to them as "<folder>-previous", so restore_programs can put them back."""
    stop_swap()
    for folder in PROGRAM_FOLDERS:
        kept = folder.with_name(folder.name + '-previous')
        shutil.rmtree(kept, ignore_errors=True)
        shutil.copytree(folder, kept)
    fetch_programs(job_id)
    add_console_line('[llocal] llama.cpp and llama-swap are updated; the versions before are kept as bin-previous and llama-swap-previous')


def restore_programs():
    """`llocal.py restore-programs`: llama.cpp and llama-swap as they were before the last update."""
    stop_swap()
    for folder in PROGRAM_FOLDERS:
        shutil.rmtree(folder)
        shutil.copytree(folder.with_name(folder.name + '-previous'), folder)
    start_swap()
