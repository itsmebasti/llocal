# ADR-0045: The assistant finds chats; the search box is gone

- Date: 2026-10-28
- Status: Accepted

## Context

The chat list had a text search over titles, prompts and picture descriptions, and the assistant's `show_chats` action showed matches as small chips. Two ways to find a chat, one of them a plain substring match.

## Decision

The search box and its endpoint are removed. Finding a chat is the assistant's job: its prompt already carries every chat's title, prompts and picture descriptions, and `show_chats` renders the matches with the same cards as the chat list (one `chatCard` function, cover picture included); a tap opens the chat. The "+ New chat" card lost its note and uses the accent colour.

## Consequences

- One way to find things, in natural words, on both devices.
- Finding a chat costs an assistant turn (seconds) instead of a keystroke.
- The chat list in the assistant's prompt is the limit: the newest 80 chats, 300 characters each.
