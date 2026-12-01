"""A model's strengths from public eval sets — math, German, knowledge, science, code, tool calls — run by Inspect AI (installed apart
from llocal in its own environment) on the same fixed sample for every model."""
import json
import os
import subprocess
import sys
import time

from .config import APP_DATA, SWAP, api_key
from .queue import is_cancelled

TOOLS = APP_DATA / 'tools' / 'inspect-venv'
INSPECT = TOOLS / 'Scripts' / 'inspect.exe'
LOGS = APP_DATA / 'strength-logs'
PINS = ('inspect-ai==0.3.286', 'inspect-evals==0.26.0', 'openai==3.41.0')
SAMPLES = 40
SETS = (('math', 'inspect_evals/gsm8k', {}), ('German', 'inspect_evals/mgsm', {'languages': '[de]'}), ('knowledge', 'inspect_evals/mmlu_pro', {}),
        ('science', 'inspect_evals/gpqa_diamond', {}), ('code', 'inspect_evals/humaneval', {}), ('tool calls', 'inspect_evals/bfcl', {}))
STRONG = {'math': 0.85, 'German': 0.8, 'knowledge': 0.6, 'science': 0.5, 'code': 0.8, 'tool calls': 0.8}


def install_strength_tools():
    """Inspect AI and its eval sets in an environment of their own, so their many packages never touch llocal's."""
    subprocess.run([sys.executable, '-m', 'venv', str(TOOLS)], check=True)
    subprocess.run([str(TOOLS / 'Scripts' / 'python.exe'), '-m', 'pip', 'install', '-q', *PINS], check=True)


def strength_scores(model_id, job, samples=SAMPLES):
    """Each set runs as its own Inspect process, kept on the job so that stopping the bench ends it."""
    if not INSPECT.exists():
        return {'strengthsSkipped': 'Inspect AI is not installed: run py -3.12 llocal.py setup-strengths'}
    scores = {}
    for name, task, parameters in SETS:
        started = time.time()
        log_folder = LOGS / model_id / name.replace(' ', '-')
        job['process'] = subprocess.Popen(strength_command(model_id, task, parameters, samples, log_folder), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                          text=True, encoding='utf-8', errors='replace', env={**os.environ, 'OPENAI_BASE_URL': f'{SWAP}/v1', 'OPENAI_API_KEY': api_key()},
                                          creationflags=subprocess.CREATE_NO_WINDOW)
        output, errors = job['process'].communicate(timeout=7200)
        if is_cancelled(job['jobId']):
            raise RuntimeError('stopped')
        logs = sorted((path for path in log_folder.glob('*.json') if path.stat().st_mtime >= started - 1), key=lambda path: path.stat().st_mtime)
        scores[name] = log_score(json.loads(logs[-1].read_text(encoding='utf-8'))) if logs else None
        if scores[name] is None:
            scores[f'{name} problem'] = (errors or output).strip()[-300:]
    return {'strengths': scores, 'strengthSamples': samples}


def strength_command(model_id, task, parameters, samples, log_folder):
    return [str(INSPECT), 'eval', task, '--model', f'openai/{model_id}', '--limit', str(samples), '--sample-shuffle', '42', '--epochs', '1',
            '--max-connections', '1', '--log-format', 'json', '--log-dir', str(log_folder), '--display', 'none', '-M', 'responses_api=false',
            *(f'-T{key}={value}' for key, value in parameters.items())]


def log_score(log):
    """The share of right answers from an Inspect log: its first scorer's accuracy, or its first metric."""
    if log.get('status') != 'success' or not log.get('results', {}).get('scores'):
        return None
    metrics = log['results']['scores'][0]['metrics']
    metric = metrics.get('accuracy') or next(iter(metrics.values()))
    return round(metric['value'], 2)


def strength_verdict(scores):
    strong = [name for name, value in scores.items() if name in STRONG and value is not None and value >= STRONG[name]]
    weak = [name for name, value in scores.items() if name in STRONG and value is not None and value < STRONG[name] / 2]
    return {'strongAt': strong, 'weakAt': weak}
