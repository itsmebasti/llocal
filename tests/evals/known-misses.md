# Known eval misses

Every miss of every model goes through three stages, so none is lost and none is fixed on a single sighting:

1. **Watched** — seen once: date, model, case, what the model handed in.
2. **To fix** — seen a second time (the same case again, or another case with the same cause): a pattern. Fixed at its
   root, our side first (the case, the check, the prompt, the code), verified on the model it occurred on.
3. **Not fixable yet** — a pattern no fix has held for: what was tried and why it did not hold, so it is retried with a
   newer model or a new idea.

One line per sighting with date and model, from full rounds, subset runs and fix checks alike. No round scores and no
fix stories here: scores go into chat, the reasons behind a prompt rule into the ADRs.

## To fix

- **show-cat-chats, show-cat-chats-german** — 2026-10-29, qwen36: the cat chats plus the dog chat ("pets") in two family runs. Tried: `show_chats` asks for chats "about exactly what they look for … leave out chats that are only
  related" — the family then passed, but the German case missed once more in the next full round.
  2026-10-29, gemma26: both languages showed the cat chats plus the third seeded chat — a second model with the same
  widening, so the cause is on our side (the chat digest or the case), not one model's habit.

## Not fixable yet

## Watched

- **whole-document question, read in parts** — 2026-11-05, qwen36, two of five runs: the answer quoted the file name
  "decisions-0040-0064.md", whose 0064 the check took for a named record; the check now leaves the file name out.
- **baker-6** (story) — 2026-11-05, qwen36: none of the six scenes ended with the no-text note (the story planner's ending rule); the same answer on all three runs, the evals' seed being fixed.
- **fox-details, astronaut-german-4** — 2026-11-05, qwen36: the captions began with "A photographic portrait" and "Cinematic still", media the check did not know; reasonable, so the check now accepts photographic, portrait, still, cinematic and digital art.

- **red-fox-3-lines** (next scene) — 2026-10-29, gemma12: scene 1 carried quality words (the rule is no quality words).
- **qwen38, one round 2026-10-29** — `explain-moe-german`: showed a chat card instead of only explaining;
  `lighthouse-ideas`: the caption did not start with the medium; `cat-windowsill` (title): empty title; the whole-document
  question named ADR-0050 and ADR-0058 as superseded (invented) — the same invention the matching-parts fix cured on qwen36.

- **story-four-scenes-german** — 2026-10-29, qwen36, in two full rounds: "Ich möchte eine Bildergeschichte mit vier
  Szenen machen" got a question back ("Möchtest du dazu auch direkt einen Prompt eingeben?") instead of
  `set_picture_options`. The instructions now say a wish to make something the app makes is a request to set it up.
- **opencode-session, astronaut-german-4** — 2026-10-29: our side. The evals did not see the agent list (now
  `AGENTS` points at the real one too, and an agent's display name maps to its id), and a "no text" written as its own
  last item became a scene (now attached to every scene). Both passed their repeat runs after the fix.

- **lighthouse-ideas** — 2026-10-28 and 2026-10-29, qwen36: the "ideas" caption did not end with "no text". Cause found
  2026-10-29: `CREATIVE_INSTRUCTIONS` was appended after the ending rule and became the model's last word; it now
  repeats the rule. Verified 2026-10-29: lighthouse-ideas, lighthouse-ideas-german and poster-ideas-german passed their repeat runs on qwen36.
- **open-paris-chat** — 2026-10-28, qwen36: "open the chat about my trip to Paris" showed a card (`show_chats`) instead
  of opening it (`open_chat`). Passed 2026-10-29 without a change; a reasonable answer either way — if it
  misses again, accept both in the case.
  2026-10-29, qwen36: missed again the same way; the case now accepts a card with only the Paris chat.
