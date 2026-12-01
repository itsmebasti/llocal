---
description: End-of-change sweep for llocal — remove what the change left behind, then bring every documentation home up to date (README, ARCHITECTURE, WIKI, ASSISTANT, skills, ADRs, CLAUDE.md). Default scope is the uncommitted change; arguments widen it or add instructions.
argument-hint: '[a scope such as "since a71f6f4" or "repo", or additional instructions]'
---

Wrap up the change: first sweep its leftovers, then make the documentation say what *is*. Default scope: the files
touched since the last commit (`git status`, `git diff HEAD`, untracked files). Arguments can widen it ("repo",
"since <commit>") or add instructions. Follow `CLAUDE.md` (notably: nothing is committed unless asked).

Additional instructions: $ARGUMENTS

**Making no change is a common, valid outcome.** Do not manufacture work: no reworded sentences that were right, no
removed thing that was alive, no new file to look thorough. If nothing needs doing, say so.

## 1. The sweep — removal is part of the change

Inventory inline, no subagents. A zero grep hit is a candidate, not a verdict: check configs, the page, the skills
and the tests before removing anything.

- **Dead code**: functions in `app/` nobody calls, page functions nobody references, CSS classes the page no longer
  emits, routes in `app/server.py` the page and tests never hit.
- **Orphaned files**: files no import, route, page or doc references (scripts, images, old copies).
- **Stale references**: paths, functions, routes, ids and labels named in `README.md`, `ARCHITECTURE.md`, `WIKI.md`, `ASSISTANT.md`,
  `CLAUDE.md`, `skills/*/SKILL.md`, `docs/` and the ADR index that no longer exist (moved, renamed,
  deleted, relabelled). Mechanical dangling references here; whether a description is still *true* is step 2.
- **Leftover wiring**: `requirements.txt` entries nothing imports, `pyproject.toml` markers no test uses, `.gitignore`
  lines for files no longer generated, `defaults/` keys the code no longer reads.
- **Comment bloat** in the change: every `#`/`//` comment that is not a one-line `# Note:` / `// Note:` guard the code
  cannot carry is deleted, not shortened; a *why* longer than one line moves to the ADR or ARCHITECTURE.md it belongs to.
- **Instruction-file residue**: lines added to `CLAUDE.md`, `.claude/commands/*`, `.claude/skills/*` or
  `skills/*/SKILL.md` that only mean something to the conversation that wrote them (comparisons, reassurance,
  narration of the diff) — cut them.
- **Memory redundancy** (whole memory folder, not diff-scoped): a memory whose content now lives in `CLAUDE.md`,
  a README or the docs is a duplicate that drifts; delete it or trim it to a pointer.

Run `py -3.12 -m pytest` (and `-m e2e` when the page or server changed) after removals: a red suite means the dead
thing was alive. A test a removal makes obsolete goes in the same pass.

## 2. The documentation — the current state, in its one home

Route every fact by the table in `CLAUDE.md` ("Where things are written down"), and put it in one place only:
- `ARCHITECTURE.md` — how it is built and runs: a changed mechanism, route, file, port, folder or feature behaviour.
- `README.md` — what llocal is, for people who do not know it: only when its purpose or a distinctive feature changes.
- `WIKI.md` — what the user sees or does, in plain words; also what the llocal assistant knows, so a new control, label
  or command the user meets goes here.
- `ASSISTANT.md` and `skills/*/SKILL.md` — entry formats and the assistant's recipes.
- `docs/adr/` — a direction chosen, changed or reversed this change gets a record, written and replaced by the rules
  in `docs/adr/README.md`; the *why* and the rejected alternatives live here, never in comments.
- `CLAUDE.md` — a working rule given or changed, tersely; detail goes to the home it points at.
- Tests — a behaviour verified or fixed this change without a test gets one at the cheapest layer, red-first for a bug
  (`docs/testing-guide.md`); a known bug left in place is a strict `xfail`.
- Numbers that change (counts, scores, timings) never go into a doc; name where to read them live.

Fix descriptions the change made untrue; edit the existing sentence rather than appending a second one; keep the
plain-words voice of the user-facing texts (gloss a term the first time).

## 3. Finish

Report in a few lines: what was removed, what was flagged and kept (why), which doc homes changed and what was
deliberately left out. Nothing is committed; say so.
