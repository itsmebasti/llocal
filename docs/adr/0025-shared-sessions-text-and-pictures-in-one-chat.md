# ADR-0025: Shared sessions: text and pictures in one chat

- Date: 2026-10-28
- Status: Accepted

## Context

Pictures had their own gallery and text chats their own list, so a picture could not be discussed with a text model, and a picture view on the phone kept getting in the way. After a day of feedback the picture screen had grown hard to follow, and the user designed a messenger-style model: everything in a chat is its context, pictures are selectable, and selection must work on the phone. An earlier split between the shown picture and the change target was reverted, because the real complaint was only the phone keyboard popping up.

## Decision

- A session is a chat that holds text and pictures. Pictures made in it sit in a strip at the top; the conversation is below; one list holds all chats.
- A tapped or newly made picture goes into the focus (the large view) and is the selection. Several pictures are picked as numbered refs; once a ref exists, the focus is no longer selected. Chips above the input show what the next prompt uses, each with × to leave it out. Refs clear after the job that used them and come back on stop.
- Nothing selected makes a new picture; the focus is changed, animated or continued as a story; one ref is changed; two or more refs are combined.
- The picture model gets only the current prompt plus the selected pictures' descriptions, not the chat, so earlier requests cannot creep back in. Text models get the whole chat, with pictures turned into their descriptions. Selected pictures also go to text models as descriptions.
- Videos cannot be selected. Deleting a chat deletes its pictures. Existing gallery pictures were migrated into one chat per picture sequence.

## Consequences

- Text models only read descriptions, not the pictures themselves.
- Undoing the migration means restoring the code and the chats folder from the backup, never deleting sessions in the new page, because that deletes their pictures.
- Uploaded pictures need a description (written by MOSS's text model) to take part in changes, text chats and search.
