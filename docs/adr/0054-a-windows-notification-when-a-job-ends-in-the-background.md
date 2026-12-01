# ADR-0054: A Windows notification when a job ends in the background

- Date: 2026-10-29
- Status: Accepted

## Context

Jobs take from seconds to minutes (a picture, a story, a download, an assistant run, a long answer), and the user
works in other windows meanwhile. The user already uses a Windows balloon tip from PowerShell to be told when a
Claude Code turn ends, and wanted the same from llocal.

## Decision

- When a job finishes (not when it is stopped), took more than a few seconds, and llocal's window is not the
  foreground window, llocal shows a Windows toast: the kind as the title ("Picture ready", "Answer ready", "Download
  finished", …) and the job's text, cut to one line.
- The toast is sent through the Windows toast API from a hidden PowerShell (`app/notify.ps1`) under llocal's own app
  id. Windows shows a toast as an app's — name, icon, its entry in the notification centre — only when a Start Menu
  shortcut carries that AppUserModelID, so the script creates `llocal.lnk` there on first use (a `NotifyIcon` balloon,
  the simpler way, is always attributed to PowerShell). No new Python dependency.
- No notification for jobs started from the phone (the phone shows the result), for model loads, or for the
  description of an uploaded picture.
- The hook is the one place every job passes: `run_job` in `app/queue.py`; the request marks phone jobs through
  `current.remote`.

## Consequences

- Each notification is a short-lived PowerShell process; the first one also compiles the shortcut helper and takes a few seconds.
- The Start Menu gains an "llocal" entry that starts the app with the Python it was last run with.
- Tests silence the notifier at the root (`tests/conftest.py`): a job in a test finishes like a real one.
- The foreground check compares the window title, so a renamed window would notify always.
- A setting to turn it off can come when it annoys; today it is always on in the background.
