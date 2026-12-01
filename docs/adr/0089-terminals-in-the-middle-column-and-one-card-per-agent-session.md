# ADR-0089: Terminals in the middle column, one card per agent session

- Date: 2026-11-17
- Status: Accepted

## Context

A terminal once covered the whole window, and agents were started from buttons on the coding models' cards. The user
expected the terminal where the session is, with the model list and the session list still in view, and agent sessions
started where sessions start. An agent session then had two cards: a saved one (its title, agent, model, folder, date;
× forgot it) and, once opened, a terminal entry (the terminal's name and state; × ended the program). Opening one
changed its card text, which chats never do, and × on the open entry turned it back into the saved card, so the user
could not remove it.

## Decision

- The terminal panel and the model chooser live in the middle column and replace the session and its input while shown;
  the top bar with the drawer buttons stays.
- The session list offers "+ <agent>" per agent in `agents.yaml` next to "+ Session"; open terminals are listed there,
  selected while shown, and keep running when a session is opened.
- An agent session has one card text, open or not: its title, then agent · model · folder, then the date when saved or its
  live state when open (`terminal_list` hands the session's `title`, `agent` and `folder` to the page). A new session is
  titled "New session" until its program gives it a title.
- × on an agent session removes it: its terminal closes if open, and it is forgotten here; the program keeps its own
  history. × on a plain terminal (PowerShell) closes it. Stop on the queue row ends an agent session's program and keeps it.
- A session uses the picked model when it is a coding model; otherwise the middle column shows the coding models (text
  models as a second row, or alone when there is none) as buttons, and one tap goes on to the folder.
- The assistant can start a session (`start_session` with agent, model and folder; without a folder the dialog asks).

## Rejected

- A terminal over the whole window: the model and session lists went out of view.
- Separate cards for a saved and an open agent session: selecting changed the card's text, and × on the open card only
  ended the program, so the session came back as a saved card and seemed impossible to delete.
- × ending the program and keeping the session: removing is what × does on every other card.

## Consequences

- The phone gets the same: the terminal fills the middle, the session drawer lists sessions and terminals.
- Ending an agent's program without forgetting the session goes through stop on its queue row.
