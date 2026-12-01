# ADR-0081: Voice through whisper.cpp and Piper on the processor

- Date: 2026-11-04
- Status: Accepted

## Context

The user wanted to talk to llocal and hear its answers, in German and English. Everything in llocal runs locally, and the
graphics card belongs to one model at a time through the queue. A round trip with made-up sentences was measured on the
processor: whisper.cpp's large-v3-turbo model heard both sentences word for word but needed several seconds for five
seconds of speech, most of it for guessing the language; the small model needed under two seconds with the language
guessed and made small mistakes; the OpenBLAS build of whisper.cpp was no faster. Piper spoke a sentence in under a second.

## Decision

Speech becomes text with whisper.cpp's command-line program and its small multilingual model, guessing the language;
text becomes speech with Piper and one German and one English voice, picked by the language of the text. Both run as
programs started per request on the processor, outside the queue. A spoken prompt is sent at once and its answer is read
aloud; any saved answer can be read aloud on demand. The page records with the browser's own audio API and sends WAV.

## Rejected

- The browser's speech recognition and voices: WebView2's recognition sends the audio to an online service.
- whisper.cpp's large-v3-turbo model: more exact, but a spoken prompt took too long to feel like talking.
- whisper.cpp on the graphics card: fast, but it would take memory from the loaded model or wait for the queue.
- Kokoro and other newer voices: no German voice; Piper has one.

## Consequences

- No graphics card time for voice; each request starts a program and loads its model from disk again.
- The phone gets the microphone only because its link is https (ADR-0082).
- The small model mishears a word now and then; the prompt shows what was heard.
