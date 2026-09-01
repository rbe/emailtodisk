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

- **[A5](../AUDIT-2026-08-22.md#a5)/[A6](../AUDIT-2026-08-22.md#a6)** — this is
  next. `prompt_id` (`analysis/prompts.py`) digests the rendered system prompt,
  `EXTRACTION_JSON_SCHEMA`, and `structured_extraction.md` **before
  substitution**. Two ingredients are still outside it, which is [§6.3](../AUDIT-2026-08-22.md#a5)
  of the audit and sequencing item 18.

  **A5.** `${context}` in the template is a placeholder. The instruction that
  fills it — *"Extract NOTHING from it: no events, no action items, no
  participants, no quotes"* — is a Python string in `_context_section`
  (`analysis/analyzers/structured.py`). Inverting that instruction leaves
  `prompt_hash` identical; `--redo-changed-prompt` reports nothing stale. That
  is [bug 55](../bugs/analysis.md)'s shape, one file over: the template *file*
  is hashed, the substituted section is not.

  **A6.** Chunk count is derived from `llm.num_ctx`,
  `analysis.prompt_overhead_tokens`, `analysis.response_reserve_tokens` and
  `analysis.chunk_overlap_tokens`. None is in `prompt_id`.
  `--redo-changed-model` compares only the model *name*, so
  `enable_thinking`, temperature, `num_predict` and the provider sit on no
  staleness axis. Raising `num_ctx` re-chunks every document and nothing is
  marked stale. `enable_thinking` silently defeats constrained decoding on
  oMLX ([`docs/backends.md`](../backends.md)).

  **Fix shape** (the audit's, not a new one): fold the substituted context
  *section* — the instruction, not the per-message body — the four chunking
  inputs and the decoding switches into `prompt_id`, centrally, for the reason
  `prompts.py` already gives. Hashing per-message context would make every
  unit's hash unique and answer nothing.

  **Cost:** every stored analysis is stale. That is a *new* prompt batch in
  [`docs/DECISIONS.md`](../DECISIONS.md), not an item on the spent one. Batch
  with any other pending prompt or schema change that is ready; do not start
  four separate archive re-runs. A fingerprint-only change still wants a test
  that inverting the instruction, changing `num_ctx`, or flipping
  `enable_thinking` moves `prompt_hash` and that `--redo-changed-prompt` sees
  it. Wording in the same batch wants
  [`bench-a-change`](../../.claude/skills/bench-a-change/SKILL.md).

- **[A1](../AUDIT-2026-08-22.md#a1)/[A2](../AUDIT-2026-08-22.md#a2)/[A8](../AUDIT-2026-08-22.md#a8)**
  — after A5/A6. Wire `near_miss_threshold` through the render path and
  `format_event`. The caveat must read `verification_reason` so a verbatim
  low-confidence quote is not labelled "paraphrased".
- The unaudited areas in the audit's
  [§7.4](../AUDIT-2026-08-22.md#74-not-audited--treat-as-unknown-not-clean)
  (local-only gate re-attack first).
- **[`docs/AUDIT-2026-08-22.md`](../AUDIT-2026-08-22.md)** stays a snapshot.
- No mailbox is pointed at. No network. No re-summarise.

Next is A5/A6, and it is a prompt-fingerprint change. Not prompt wording, not
the rename pass, not folding the audit into `docs/bugs/`.
