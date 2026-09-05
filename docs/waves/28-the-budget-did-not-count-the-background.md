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

## What changed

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

- **[A5](../AUDIT-2026-08-22.md#a5)/[A6](../AUDIT-2026-08-22.md#a6)** — landed as
  [wave 29](29-the-fingerprint-could-not-see-the-instruction-or-the-re-chunk.md).
  `prompt_id` now digests five ingredients: the schema, the extraction template
  before substitution, the context instruction (over a sentinel body), the four
  chunking inputs and decoding switches, and the rendered system prompt. Every
  stored analysis is stale; `--redo-changed-prompt` with `settings=` surfaces
  it. `--redo-changed-model` still compares only the model name — settings now
  ride `--redo-changed-prompt` via the hash.

- **[A1](../AUDIT-2026-08-22.md#a1)/[A2](../AUDIT-2026-08-22.md#a2)/[A8](../AUDIT-2026-08-22.md#a8)**
  — landed as
  [wave 30](30-the-caveat-could-not-see-the-cut-or-the-reason.md).
  `near_miss_threshold` is now wired through `_write_rendered`, `format_event`,
  and the full timeline path; `_grade_caveat` reads `verification_reason` so a
  verbatim low-confidence quote shows `"— ⚠️ low confidence"` rather than
  "paraphrased". A5/A6 is
  [wave 29](29-the-fingerprint-could-not-see-the-instruction-or-the-re-chunk.md).
- The unaudited areas in the audit's
  [§7.4](../AUDIT-2026-08-22.md#74-not-audited--treat-as-unknown-not-clean)
  (local-only gate re-attack first).
- **[`docs/AUDIT-2026-08-22.md`](../AUDIT-2026-08-22.md)** stays a snapshot.
- No mailbox is pointed at. No network. No re-summarise.

A5/A6 landed as
[wave 29](29-the-fingerprint-could-not-see-the-instruction-or-the-re-chunk.md).
A1/A2/A8 landed as
[wave 30](30-the-caveat-could-not-see-the-cut-or-the-reason.md). Next is the
unaudited areas in the audit's
[§7.4](../AUDIT-2026-08-22.md#74-not-audited--treat-as-unknown-not-clean),
local-only gate re-attack first. Not the rename pass, not folding the audit
into `docs/bugs/`.
