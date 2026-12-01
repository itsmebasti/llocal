# ADR-0078: Sessions started from a chat open in the background as a card

- Date: 2026-11-04
- Status: Accepted

## Context

The llocal assistant can start assistant sessions and coding agent sessions. The page used to switch to the new
terminal at once, which pulled the user out of the chat they were in, without a word from the assistant first. The user
asked for the assistant to say that it starts a session and to show the session as a card in the chat to click, and for
the same everywhere, with no exceptions.

## Decision

Every session started from a chat opens in the background and shows as a session card in that chat: the assistant's
`start_assistant_session` and `start_session`, "Let a coding agent add it" and "Look further with the assistant".
A click on the card goes to the session, and continues it when it has ended. The assistant's two session actions run on
the server while the answer is written (`open_sessions`), and the saved action keeps the session's id, so the card is
there after a reload too. The tool descriptions tell the assistant to say in one line that it opens a session. A coding
agent without a folder cannot open unattended, so its card starts it on the click, which asks for the folder.

## Rejected

- Switching to the new terminal at once: it leaves the chat the user was in and hides what the assistant said.
- The page opening the session after the answer: the card would lose the session after a reload unless the page wrote
  the id back to the chat, and a session asked for from the phone would wait for the page.
- Opening directly when the user started it in Settings: the user wants one behaviour, not exceptions.

## Consequences

- The user decides when to look at a session; several can start while they keep chatting.
- A card shown by Settings, "Let a coding agent add it" or "Look further with the assistant" is not saved with the chat; the session stays in the
  session list.
