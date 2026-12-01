---
description: Write real regression tests for an area or the uncommitted changes, at the cheapest layer that catches a regression, and run the suite to green.
argument-hint: '[area, file, or additional instructions]'
---

Write regression tests for the area named in the arguments, or — with no arguments — for `git diff HEAD` (the uncommitted changes). Never fabricate a passing test: every assertion comes from source you read and a run you watched.

## Additional instructions from the user
$ARGUMENTS

## Procedure

1. **Name the behaviours** needing coverage and pick the cheapest layer for each (`docs/testing-guide.md` → Layers): unit → server → page (e2e) → prompt eval. Reuse the fixtures in `tests/conftest.py` and the layer's own `conftest.py` before writing new ones.
2. **Derive the expected value from intent** — the ADR, `WIKI.md`, the decision made this session — not from what the code prints. A value you only got by running the code makes the test `test_ai_…`. A known bug you are not fixing now is a strict `xfail`, never a skip.
3. **Run to green**: `py -3.12 -m pytest` from the project folder (`-m e2e` / `-m eval` for the slow layers). Run twice: the suite must be rerun-safe.
4. **Report**: files added or changed, passing count per layer, and any bug the tests surfaced — pinned as `xfail`, not fixed.

## Constraints

- Never change `app/` or `web/` for testability; say so instead.
- House style: `if(`/`for(`/`while(` with no space, full words, no comments unless a one-line `# Note:` guard is load-bearing.
- Nothing is committed.
