# ADR-0058: Long documents are read in parts, indexed by their summaries, and dived into through a tool

- Date: 2026-10-29
- Status: Accepted

## Context

A document longer than the model's context cannot be read in one go, and compaction cannot help one oversized message
(ADR-0047). The user wanted long documents, with an index of the findings to dive into. Two ways were open: chunked
reading (summaries per part, the model works from them) and retrieval with embeddings (an index of vectors, matching
parts go into the prompt). The models here have 32k–64k contexts and no embedding model is set up.

## Decision

- A document longer than half of the model's memory (ADR-0085 reads shorter ones whole): the file's text is cut into parts of about 6,000 characters between paragraphs. The picked text model writes a
  summary with keywords for every part and an overview of the summaries; that is the document's index, saved beside
  the chats (in memory during a private session, deleted with the chat).
- The model sees the index as the user's turn whenever the chat holds the document, and gets `read_document_part`
  as a tool in every answer of that chat, Tools switch or not, so it reads the parts whose summaries match the
  question. PDF text comes through `pypdf` (the one new dependency, pinned); Word through its XML, the rest as text.
- Embeddings from the first version on (the user's decision): an entry of kind `embedding` (BGE-M3, multilingual)
  runs llama-server in embedding mode on its own port, in a llama-swap group that stays loaded next to the text
  model; every part gets a vector when the document is indexed, every question is embedded, and the best-matching
  parts go into the prompt in full before the model answers. The assistant adds the entry on request (the
  `models` skill holds it); without it, the summaries alone carry the document.

## Consequences

- The embedding model takes about a gigabyte of the card and stays loaded; it is the one model that does not swap.
- Indexing costs one model answer per part; a hundred-page book is a few minutes on a fast model, long on Swift.
- The index itself takes context: the first 80 part summaries are shown, the rest counted.
- A scanned PDF without a text layer yields no text; that is reported, not OCR'd.
