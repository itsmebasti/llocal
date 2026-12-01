"""The bench on a real model: every number is there and plausible, and the verdict follows from them."""
import pytest

import app.bench
import app.models
from eval_runner import SWAP

pytestmark = pytest.mark.eval


def test_the_bench_measures_the_loaded_text_model(eval_model, judge, monkeypatch):
    for module in (app.bench, app.models):
        monkeypatch.setattr(module, 'SWAP', SWAP)
    row = app.bench.bench_model({'jobId': 'bench-eval', 'model': eval_model['id']})
    problems = [f"did not answer: {row['error']}"] if 'error' in row else []
    problems += [f'{key} is {row.get(key)!r}' for key in ('read1k', 'write1k', 'loadSeconds') if not row.get(key) or row[key] <= 0]
    problems += [f"toolCalls is {row.get('toolCalls')!r}"] if row.get('toolCalls') is None else []
    problems += ['no verdict'] if 'suits' not in row.get('verdict', {}) else []
    judge('\n'.join(f'{key}: {value}' for key, value in row.items()), problems)
