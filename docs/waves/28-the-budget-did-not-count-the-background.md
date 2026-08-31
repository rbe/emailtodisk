# The budget did not count the background

Wave 28: start of audit Phase 3. `budget` sizes a chunk as if the
earlier-context block were not there. It is attached to every chunk after the
body is split, so a chat unit overflowed while the preflight stayed green.
Part of the development log split described in
[`docs/waves/README.md`](README.md).

---

The 22 August audit's instrument question was whether the things you run
*before* a long run describe the run. `budget` reported all-green on a
configuration that overflowed as soon as a chat unit attached its carried
context. Ollama does not refuse an over-long prompt; it shifts the window, so
the loss lands on the front — the system prompt carrying the extraction rules.

This wave does not rewrite the audit snapshot.

## B1 — subtract the block that is attached after the split

`chunk_prompts` lifts the marked context, fills the whole remaining window
with body, and re-attaches the wrapped block to every chunk. The only slack
absorbing it was inside `prompt_overhead_tokens`. A few KB of context is
ordinary for a chat unit (three previous messages plus up to six pulled reply
targets). Past the window, the runtime shifts; the truncation error, when it
comes, blames `num_predict`.

`compute_chunk_budget` now takes `extra_input_tokens`. Each document's budget
subtracts `context_overhead_tokens` of its own wrapped block, so filling the
body cannot overflow the window once the block is put back. `budget` keeps the
bare-wrapper check (the mail path) and adds one that exercises a carried
block: the largest marked context in the archive, or a representative 1100
characters when the archive has none — a planner that only sizes mail stays
green on the configuration that overflows the first chat unit.

A test builds a long chat document with a 1100-character context and asserts
each prompt plus the reserve still fits `num_ctx`. Another asserts the new
check fails when the block eats the window and the bare-wrapper check does
not.

## What it deliberately left alone

- **[A5](../AUDIT-2026-08-22.md)/[A6](../AUDIT-2026-08-22.md)** — folding the
  substituted context instruction, the four chunking inputs and the decoding
  switches into `prompt_id`. That marks every stored analysis stale, so it
  batches with any other pending prompt change.
- **[A1](../AUDIT-2026-08-22.md)/[A2](../AUDIT-2026-08-22.md)/[A8](../AUDIT-2026-08-22.md)**
  — the near-miss threshold on the render path, and a verbatim quote labelled
  "paraphrased".
- The unaudited areas in the audit's §7.4 (local-only gate re-attack first).
- **[`docs/AUDIT-2026-08-22.md`](../AUDIT-2026-08-22.md)** stays a snapshot.
- No mailbox is pointed at. No network. No re-summarise.

Next is A5/A6, and it is a prompt-fingerprint change. Not prompt wording, not
the rename pass, not folding the audit into `docs/bugs/`.
