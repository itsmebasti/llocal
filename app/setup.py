import json
import re
import shutil
import urllib.request
import uuid
import zipfile

from .config import AGENT_SESSIONS, AGENTS, APP_DATA, DEFAULTS, LLAMA_CPP, LLAMA_SERVER_EXE, MCP, SWAP_EXE, read_json, write_json
from .history import remember_config
from .state import active_jobs
from .console import add_console_line
from .queue import run_job
from .models import start_swap
from .assistant_work import fetch

LLAMA_CPP_RELEASES = 'https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=5'
SWAP_RELEASE = 'https://api.github.com/repos/mostlygeek/llama-swap/releases/latest'


def first_start():
    APP_DATA.mkdir(parents=True, exist_ok=True)
    rename_harnesses_to_agents()
    rename_old_assistant_files()
    for name in ('models.yaml', 'agents.yaml', 'mcp.yaml'):
        if not (APP_DATA / name).exists():
            shutil.copy(DEFAULTS / name, APP_DATA / name)
    ensure_builtin_mcp()
    remember_config('Found at start: changed outside llocal, by a new llocal version or at the first start')


def ensure_builtin_mcp():
    """Existing installs get the current built-in assistant server, while a person's own servers and edits stay."""
    defaults = read_json(DEFAULTS / 'mcp.yaml', {})['servers']
    builtin = {server_id: server for server_id, server in defaults.items() if server.get('command') == '{llocal}'}
    if not builtin:
        return
    mcp = read_json(MCP, {'servers': {}})
    servers = mcp.setdefault('servers', {})
    changed = False
    for server_id, server in list(servers.items()):
        if (server.get('command') == 'llocal.py' or server.get('command') == '{llocal}'):
            servers.pop(server_id)
            changed = True
    for server_id, server in builtin.items():
        if server_id not in servers:
            servers[server_id] = server
            changed = True
    if changed:
        write_json(MCP, mcp)


def rename_harnesses_to_agents():
    """Files written before coding harnesses became agents (ADR-0062) get their new names and keys, once."""
    old_agents = APP_DATA / 'harnesses.yaml'
    if old_agents.exists() and not AGENTS.exists():
        write_json(AGENTS, {'agents': read_json(old_agents, {})['harnesses']})
        old_agents.unlink()
    old_sessions = APP_DATA / 'harness-sessions.json'
    if old_sessions.exists() and not AGENT_SESSIONS.exists():
        write_json(AGENT_SESSIONS, [{**{key: value for key, value in saved.items() if key not in ('harness', 'harnessSession')},
                                     'agent': saved['harness'], 'agentSession': saved.get('harnessSession')} for saved in read_json(old_sessions, [])])
        old_sessions.unlink()
    if (APP_DATA / 'harnesses').exists() and not (APP_DATA / 'agents').exists():
        (APP_DATA / 'harnesses').rename(APP_DATA / 'agents')
    mcp = read_json(MCP, {})
    if any('harnesses' in server for server in mcp.get('servers', {}).values()):
        for server in mcp['servers'].values():
            if 'harnesses' in server:
                server['agents'] = server.pop('harnesses')
        write_json(MCP, mcp)


def rename_old_assistant_files():
    """Files written before the assistant got its name in the code too (ADR-0070) get the new names and keys, once."""
    sessions = read_json(AGENT_SESSIONS, [])
    if any('maintain' in saved for saved in sessions):
        write_json(AGENT_SESSIONS, [{**{key: value for key, value in saved.items() if key != 'maintain'},
                                     **({'assistant': saved['maintain']} if 'maintain' in saved else {})} for saved in sessions])
    if (APP_DATA / 'maintain-work').exists() and not (APP_DATA / 'assistant-work').exists():
        (APP_DATA / 'maintain-work').rename(APP_DATA / 'assistant-work')
    (APP_DATA / 'tools' / 'maintain-opencode.json').unlink(missing_ok=True)


def missing_programs():
    return [name for name, program in (('llama.cpp', LLAMA_SERVER_EXE), ('llama-swap', SWAP_EXE)) if not program.exists()]


def install_programs():
    job_id = str(uuid.uuid4())
    job = {'jobId': job_id, 'text': ' and '.join(missing_programs()), 'model': 'llocal', 'kind': 'download', 'stage': 'looking up the newest releases'}
    try:
        run_job(job, lambda: fetch_programs(job_id))
    except Exception as error:
        add_console_line(f'[llocal] the setup failed: {error}')


def fetch_programs(job_id):
    releases, swap_release = read_releases()
    folder = APP_DATA / 'downloads'
    folder.mkdir(parents=True, exist_ok=True)
    for name, url, target in program_downloads(releases, swap_release, cuda_available()):
        archive = folder / name
        fetch(url, archive, job_id)
        active_jobs[job_id]['stage'] = f'unpacking {name}'
        extract_flat(archive, target)
        archive.unlink()
    add_console_line('[llocal] llama.cpp and llama-swap are installed')
    start_swap()


def read_releases():
    return read_json_url(LLAMA_CPP_RELEASES), read_json_url(SWAP_RELEASE)


def read_json_url(url):
    with urllib.request.urlopen(url, timeout=30) as response:
        return json.loads(response.read())


def cuda_available():
    return shutil.which('nvidia-smi') is not None


def program_downloads(releases, swap_release, cuda):
    """The newest llama.cpp release that has every file this PC needs: a release appears on GitHub before its files finish uploading."""
    llama, assets, wanted = next(found for found in (llama_files(release, cuda) for release in releases) if found[2] and all(name in found[1] for name in found[2]))
    swap = next(asset for asset in swap_release['assets'] if asset['name'].endswith('windows_amd64.zip'))
    return [(name, assets[name], LLAMA_CPP / 'bin') for name in wanted] + [(swap['name'], swap['browser_download_url'], SWAP_EXE.parent)]


def llama_files(release, cuda):
    assets = {asset['name']: asset['browser_download_url'] for asset in release['assets']}
    versions = re.findall(r'bin-win-cuda-([\d.]+)-x64\.zip', ' '.join(assets))
    if not any('-bin-win-' in name for name in assets) or (cuda and not versions):
        return release, assets, []
    version = max(versions, key=lambda text: [int(part) for part in text.split('.')]) if cuda else None
    wanted = ([f"llama-{release['tag_name']}-bin-win-cuda-{version}-x64.zip", f'cudart-llama-bin-win-cuda-{version}-x64.zip'] if cuda
              else [f"llama-{release['tag_name']}-bin-win-vulkan-x64.zip"])
    return release, assets, wanted


def extract_flat(archive, target):
    target.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as bundle:
        names = [name for name in bundle.namelist() if not name.endswith('/')]
        top = names[0].partition('/')[0] + '/'
        skipped = len(top) if '/' in names[0] and all(name.startswith(top) for name in names) else 0
        for name in names:
            file = target / name[skipped:]
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(bundle.read(name))
