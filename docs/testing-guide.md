# Testing guide

How to run the tests is in `ARCHITECTURE.md` (Structure). This is about writing tests worth having.

## The one idea

Coverage is a poor proxy; **fault detection** is the metric. The way to prove a test is good is to break the code it covers and watch it go red. A bug fix is therefore written **red first**: the test fails against the bug, then the fix turns it green.

## Three kinds of test, by trust

1. **Reasoned — `def test_…`.** The expected value comes from what the behaviour *should* be: a decision in `docs/adr/`, a line in `WIKI.md`, what a user expects. If it fails later, investigate the change, not the test.
2. **Characterization — `def test_ai_…`.** The expected value was taken from what the code *currently does*. It pins current behaviour, which may be wrong; the `ai_` prefix tells the next session to challenge it. Once the value is checked against intent, drop the prefix.
3. **Known bug — `@pytest.mark.xfail(strict=True, reason='…')`.** Asserts the *correct* behaviour for a bug not fixed yet. It passes today by failing; the day someone fixes the bug, the strict xfail turns red until the marker is removed.

Never skip or delete a failing test to get green; never `pytest.skip` a scenario you could run.

## Layers

- **Unit** (`tests/unit/`): pure functions and the stores, no server. Most tests live here. For pure functions prefer **properties** over examples (`hypothesis`): round trips, idempotence, invariants over generated inputs.
- **Server** (`tests/server/`): `app.server.Handler` on a free port, in-process, llama-swap dead or faked with a tiny HTTP stub. Covers routes, streaming, what is saved.
- **Page** (`tests/e2e/`, marker `e2e`): Playwright drives `web/` against the in-process server. Few, for user-visible flows: send a prompt and see the answer land under it, stop a job, the phone layout.
- **Prompt evals** (`tests/evals/`, marker `eval`): the prompts in `app/config.py` sent to a real local model through llama-swap, judged by simple checks (does the assistant pick the right action, does the picture prompt keep the subject). They cost GPU time, so they are not in the default run. How to run, read and extend them, and where misses are recorded, is the `prompt-eval` skill (`.claude/skills/prompt-eval/SKILL.md`); every miss goes into `tests/evals/known-misses.md`.

`pytest` runs unit and server; `pytest -m e2e` and `pytest -m eval` the rest.

## How weak tests fail

- **Mirroring the code** — asserting a mock was called with what the code passes it. Catches nothing.
- **Mocking the unit under test** — fake the externals (llama-swap, ComfyUI, the clock), keep the real logic.
- **Asserting internals** — private dict layouts, call order, exact HTML. A refactor that keeps behaviour must keep the test green.
- **Happy path only** — the error path and the stopped job are where the bugs were.
- **Test titles document the state, not the change** — "error is saved under its prompt", never "no longer drops the error".

## Isolation

`tests/conftest.py` sets `LOCALAPPDATA` to a temp folder and `LLOCAL_SWAP_PORT` to a dead port before the app is imported. Tests never read the real `%LOCALAPPDATA%\llocal`; fixtures are built in the test.
