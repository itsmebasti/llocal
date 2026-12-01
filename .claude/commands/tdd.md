---
description: Test-driven mode for the rest of this session — the failing test first, then the code to green.
argument-hint: '[the change to start with]'
---

Work test-first until told otherwise. For every change:

1. **Red** — the smallest test that pins the intended behaviour, at the cheapest layer (`docs/testing-guide.md` → Layers). Run it (`py -3.12 -m pytest tests/<file>`) and confirm it fails for the right reason, not a typo.
2. **Green** — the minimum code that passes. Run the affected layer.
3. **Refactor** — with the test as the net; keep it green.

Rules:
- No behaviour ships without a test. A flow only reachable in the browser gets a page test (`tests/e2e/`), not a stub.
- The loop runs at the fast layers; pure visual CSS work iterates live with the user looking, then one page test pins the result.
- Assert behaviour, not implementation; never mock the thing under test.
- Titles document the state, not the change.

If `$ARGUMENTS` names a change, start test-driving it now; otherwise apply this to whatever comes next.
