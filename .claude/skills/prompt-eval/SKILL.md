---
name: prompt-eval
description: Run and extend llocal's prompt evals — the prompts in app/config.py and the assistant's actions, sent to a real local model through llama-swap and judged on outcomes. Use whenever an instruction text in app/config.py, an assistant tool description, the assistant's context or the default model changes, and when the user reports a model doing something odd in llocal.
---

# Prompt evals

The unit, server and page suites fake the model and prove llocal's code. The evals do the opposite: `tests/evals/` sends
the real prompts (assistant actions, picture captions, exact mode, stories, next scenes, video prompts, combine
instructions, titles, uploads, and a document read whole and in parts and asked about — `test_document_evals.py`, llocal's own server in
process on a frozen copy of ADRs 0040–0064 in `tests/evals/documents/`) to a real model and judges what comes back the way a person would: the right action with
the right ids, the subject kept, the medium first, the ending rule, nothing invented. Never exact wording.

## Running

```
py -3.12 -m pytest -m eval                         # every case once; prints a pass count per family
py -3.12 -m pytest -m eval -k "lighthouse or story" # cases whose id contains the words (pytest -k)
EVAL_RUNS=3 py -3.12 -m pytest -m eval -k lighthouse   # each selected case three times (ids end in #2, #3)
EVAL_MODEL=gemma12 py -3.12 -m pytest -m eval           # on that model; otherwise the loaded text model, or the fastest
```

- **llocal must be idle**: no job, no agent session, no private session in any window (`/api/status`; the suite refuses
  otherwise). The evals talk to the real llama-swap and use the model named in `EVAL_MODEL`, else the loaded text model,
  else the fastest, and unload a model they loaded. A full round holds the graphics card for minutes, longer on slow models.
- **The model answers differently each time.** Judge a change by the pass count over `EVAL_RUNS=3` on the cases it
  touches, before and after, on the same model. A single red case proves nothing.
- The upload case is skipped unless a vision model is loaded.

## Reading a miss

A miss is our fault until shown otherwise. Read what the model handed in (the failure prints it) next to the instruction
that governed it in `app/config.py` and the check in `tests/evals/test_prompt_evals.py`, in this order:
1. **Wrong case** — ambiguous words, an expectation nobody asked for → fix the case.
2. **Reasonable answer** — a person would accept it → loosen the check (criteria stay loose; "6 words is fine").
3. **Our gap** — an instruction that contradicts another, a rule the model's last words no longer carry (the creative
   paragraph once hid the ending rule), a slip code could catch → fix at the root, prefer code over text, text as one
   precise sentence or a near-miss example. Record the reason in the ADR of the prompt when it is a decision.
4. **Noise** — passes two of three runs with no pattern → record and move on.

Every miss goes into `tests/evals/known-misses.md` (Watched → To fix on the second sighting → Not fixable yet), one
line per sighting with date and model. No scores or logs there; scores go into the chat.

## Verifying a fix

The missed case 3× and its family 2× on the model it missed on; when the effect is unclear, an A/B: the same cases
without the fix. Keep a fix only when it beats its baseline; revert it otherwise. Run the full set once at the end on
frozen code, never in between.

## Adding a case

One case per behaviour and language, in the user's own words (`tests/evals/eval_cases.py`); language-sensitive
behaviour (asking vs telling, doubt words, relative dates) gets a German and an English case, neutral logic one. Check
outcomes with accepted sets (`'equals': {'model_id': ['gemma26', 'gemma12']}`) and regexes, never an exact caption.
Each case costs a model call on every run, so extend an existing case before adding a near-duplicate.
