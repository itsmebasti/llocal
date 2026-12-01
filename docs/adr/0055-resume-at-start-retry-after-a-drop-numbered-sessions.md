# ADR-0055: Unanswered prompts resume at start; a dropped connection means compact and retry; sessions are numbered

- Date: 2026-10-29
- Status: Accepted

## Context

Closing llocal (or the ⏻ button) ended every job; prompts still waiting in the queue were saved in their chats as
prompts without answers and stayed that way. Strata closes the connection without a word when a request no longer fits
its context, so the compaction of ADR-0047, which waits for llama-server's clean rejection, never fired and the user
saw "the remote host closed the connection". And sessions were hard to refer to in conversation.

## Decision

- **Resume at start.** A prompt is "unanswered" when no later message in its chat carries its job id (no answer, no
  picture, no error). At start llocal posts each one again, oldest first, through the page's own routes with
  `resume: true`, which skips writing the prompt a second time; the answers land under their prompts as usual. The
  chats are the record of the queue; no separate queue file.
- **A dropped connection is read as "too long".** When the model server closes the connection before any content
  arrived, llocal compacts the chat once and tries again, exactly like a context rejection; a drop in the middle of
  an answer is reported as an error.
- **Numbers.** Every chat and harness session gets the next number from one counter (`sessionCounter` in
  `settings.json`), shown as `#n` on its card and given to the assistant in its digest. Chats from before are
  numbered once at start, oldest first. A private session counts on in memory and writes nothing.

## Consequences

- A prompt whose job was stopped on purpose is removed from the chat by the stop, so it is not resumed.
- A resumed prompt uses the model it was written for; a prompt for a model that no longer exists fails under its
  prompt like any other.
- Numbers have gaps after private sessions and deleted chats; they are labels, not a count.
