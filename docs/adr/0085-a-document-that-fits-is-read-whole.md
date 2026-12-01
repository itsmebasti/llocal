# ADR-0085: A document that fits is read whole

- Date: 2026-11-05
- Status: Accepted

## Context

Every document was cut into parts of about 6,000 characters, each summarized, and the model worked from that index,
reading a part in full through a tool (ADR-0058). For a document that fits into the model's memory, that is a detour:
the answer depends on the summaries and on the model deciding to read the right part, and indexing costs one answer per
part. The user asked whether llocal would not do better reading such a document as it is.

## Decision

A document whose text takes at most half of the picked model's memory (characters divided by 3.5 against its context
size) is read whole: one answer writes an overview of it, the document is saved as `whole`, and the model gets its full
text in the user's turn with every question, without the part tool and without embeddings. The other half stays for the
conversation. After compaction the full text is given again, since the notes cannot carry it. Longer documents are read
in parts as ADR-0058 decides.

## Rejected

- Parts for every document: answers from summaries and from the right part being picked, where the whole text fits.
- Whole up to the full context: nothing would be left for the questions and answers, and every turn would compact.
- Counting tokens through llama-server: a call per document for a threshold that is a rough share anyway.

## Consequences

- Questions about short documents are answered from the full text; uploading one costs one answer instead of one per part.
- Every question in that session carries the document, so answers start slower on a slow reader.
- A model whose reading falls off on long inputs gets up to half of its memory at once; the bench's reading numbers tell
  which models read long inputs well.
