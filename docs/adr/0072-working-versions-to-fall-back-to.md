# ADR-0072: Working versions to fall back to

- Date: 2026-10-30
- Status: Accepted

## Context

Agents change llocal's own code, also through skills that integrate new technology, and the user wants to try such
changes freely. A change that breaks the start left nothing on the screen: the shortcuts ran `pythonw llocal.py`, which
has no console, so a traceback went nowhere and only a session with a shell could find out why.

## Decision

`start.py` starts llocal; the shortcuts point at it. It uses only the standard library and nothing from `app/`, and
changes only when the user asks, so it works when llocal does not. It waits until the page reports that it started; when
llocal ends or hangs before that, it shows the end of the start log and the working versions. `start.py --pick` shows
them right away; a second click on a running llocal brings its window to the front.

Every start keeps the code it runs as a git commit under `refs/llocal/started`, built through a temporary index so
uncommitted and new files are in it and the folder, its index and the stash stay untouched; the page's start (`POST
/api/booted`, the last line of `web/app.js`) makes it a working version under `refs/llocal/working/`, unless its code
equals the newest one. Ten are kept. A chosen version runs from its own folder, a git worktree under
`%LOCALAPPDATA%\llocal\versions`, with the same data; folders of versions no longer kept are removed. Started with
"let an agent repair this one", the earlier version opens an agent session on the broken folder whose task is the failed
start's log: the agent proposes one fix and changes files only when the user accepts, or proposes another.

Data written by any version must stay readable by the others: start-up migrations only move forward and can run again.

## Rejected

- Resetting the project folder to an earlier commit: it would destroy unfinished work, and another agent may be editing
  the folder at the time.
- Pushing every change to the remote as the safety net: it needs the user's push, which stays his own act; the local
  snapshots cover a broken start without leaving the machine.
- `git stash create` for the snapshot: it leaves out new files, so a snapshot taken while a new module was uncommitted
  would fail to import.

## Consequences

- A change that breaks the start costs one click to get back to working, and the broken folder can be repaired from there.
- The config files in `%LOCALAPPDATA%\llocal` are not versioned; an earlier version runs with today's config.
- While an earlier version runs, the `llocal://` link type points at its folder until the next normal start registers
  it again.
