# ADR-0032: The input never waits; the server saves each answer under its prompt

- Date: 2026-10-28
- Status: Accepted

## Context

The user wanted to keep typing and send further prompts while earlier ones wait or run, without waiting for answers. The page used to stream an answer and save the chat, so a reloaded or closed page lost the answer, and two prompts in a row could not each keep their own answer. Phone and PC use the same chats.

## Decision

The server writes the chat, not the page. It adds each prompt when it arrives and each answer or picture result right after its own prompt when the job ends, under a lock. A text model sees the chat only up to its own prompt. Answers are saved even when the page that asked was reloaded or closed. Each chat file is written to a temporary file and swapped in whole, so the other device never reads a half-written file. A model failure during an answer is saved as an error message after the prompt instead of being lost in the stream. A picture that finishes after its chat was deleted is discarded.

## Consequences

- Prompts can be queued freely, in the same chat or another.
- A queued prompt does not know answers that arrive after it was sent.
- The page only renders; the server is the single writer of chats.
