"""History and backup: the config files keep a local git history of every change, the project's state is committed and pushed by the
Back up button, and a check names what an agent left uncommitted."""
import json
import subprocess
import urllib.request

from .config import APP_DATA, HERE, SWAP, swap_headers

HISTORY = APP_DATA / 'config-history'
TRACKED = ('models.yaml', 'agents.yaml', 'mcp.yaml', 'overrides.json')
COMMIT_MESSAGE_PROMPT = ('Write one git commit message line, at most 72 characters, in English, saying what these changes do and why if it shows; '
                         'answer with the line only.\n\n{changes}')


def remember_config(message):
    """The config files as they are now become a commit of the config history, if anything changed."""
    if not HISTORY.exists():
        config_git('init', '-q')
    present = [name for name in TRACKED if (APP_DATA / name).exists()]
    if present:
        config_git('add', '--', *present)
    if config_git('diff', '--cached', '--name-only'):
        config_git('commit', '-q', '-m', message)


def config_versions(count=15):
    if not HISTORY.exists():
        return []
    lines = config_git('log', f'-{count}', '--format=%H%x09%ad%x09%s', '--date=format:%Y-%m-%d %H:%M').splitlines()
    return [dict(zip(('commit', 'date', 'message'), line.split('\t', 2))) for line in lines]


def restore_config(commit):
    """The config files go back to how they were at that commit; the step back is itself a commit, so it can be undone too."""
    version = next(item for item in config_versions(100) if item['commit'] == commit)
    config_git('checkout', commit, '--', *[name for name in TRACKED if config_git('ls-tree', '--name-only', commit, name)])
    remember_config(f"Back to {version['date']}: {version['message']}")
    return version


def config_git(*arguments):
    return git_in(APP_DATA, f'--git-dir={HISTORY}', f'--work-tree={APP_DATA}', *arguments)


def uncommitted(folder=None):
    """What git would leave out of a commit of the folder (llocal's own by default): changed and new files, as 'changed: path' or 'new: path'."""
    lines = git_in(folder or HERE, 'status', '--porcelain', '--untracked-files=all', trim=False).splitlines()
    return [f"{'new' if line.startswith('??') else 'changed'}: {line[3:]}" for line in lines]


def uncommitted_report(folder=None):
    missing = uncommitted(folder)
    if not missing:
        return ''
    return ('Not committed, so a backup would miss it:\n  ' + '\n  '.join(missing) +
            '\nCommit it with a message that says what changed and why.')


def back_up(model_id):
    """The Back up button: everything in the project is committed with a message a model wrote from the changes, then pushed."""
    missing = uncommitted()
    if missing:
        git_in(HERE, 'add', '-A')
        git_in(HERE, 'commit', '-q', '-m', commit_message(model_id, missing))
    pushed = subprocess.run(['git', 'push'], cwd=HERE, capture_output=True, text=True, encoding='utf-8', errors='replace', creationflags=subprocess.CREATE_NO_WINDOW)
    if pushed.returncode:
        raise ValueError(f"Committed, but the push failed: {(pushed.stderr or pushed.stdout).strip()[-300:]}")
    return {'committed': git_in(HERE, 'log', '-1', '--format=%s') if missing else None, 'pushed': True}


def commit_message(model_id, missing):
    changes = git_in(HERE, 'diff', '--cached', '--stat') + '\n\n' + git_in(HERE, 'diff', '--cached')[:6000]
    request = urllib.request.Request(f'{SWAP}/v1/chat/completions', json.dumps({
        'model': model_id, 'max_tokens': 300, 'chat_template_kwargs': {'enable_thinking': False},
        'messages': [{'role': 'user', 'content': COMMIT_MESSAGE_PROMPT.format(changes=changes)}]}).encode(), swap_headers())
    try:
        with urllib.request.urlopen(request, timeout=300) as response:
            line = (json.load(response)['choices'][0]['message']['content'] or '').strip().splitlines()
    except OSError:
        line = []
    files = ', '.join(entry.split(': ', 1)[1] for entry in missing[:6]) + (' and more' if len(missing) > 6 else '')
    return (line[0].strip('"` ')[:100] if line and line[0].strip('"` ') else f'Back up: {files}')


def git_in(folder, *arguments, trim=True):
    output = subprocess.run(['git', *arguments], cwd=folder, capture_output=True, text=True, encoding='utf-8', errors='replace', check=True,
                            creationflags=subprocess.CREATE_NO_WINDOW).stdout
    return output.strip() if trim else output
