# The fingerprint could not see the instruction or the re-chunk

Wave 29: `prompt_id` now digests five ingredients — the context instruction and
the four chunking inputs and decoding switches join the schema, the extraction
template and the rendered prompt already there. Inverting "Extract NOTHING" or
raising `num_ctx` now moves the hash. Part of the development log split
described in [`docs/waves/README.md`](README.md).

---

Before this wave, `prompt_id` in `analysis/prompts.py` saw three of the five
things that shape what the model is asked: the extraction JSON schema (bug 46),
the extraction template before substitution (bug 55), and the rendered system
prompt. Two were invisible.

**A5.** `${context}` in `structured_extraction.md` is a placeholder. The
instruction that fills it — *"Extract NOTHING from it: no events, no action
items, no participants, no quotes"* — was a Python string `_context_section`
inside `structured.py`. Inverting that instruction left `prompt_hash`
byte-identical; `--redo-changed-prompt` reported nothing stale. Same shape as
bug 55, one file over.

**A6.** Chunk count is derived from `llm.num_ctx`,
`analysis.prompt_overhead_tokens`, `analysis.response_reserve_tokens` and
`analysis.chunk_overlap_tokens`. Raising `num_ctx` re-chunks every document —
one chunk sees the whole document, four see four disjoint windows, and the
schema's per-chunk caps apply to each — and nothing was marked stale.
`enable_thinking`, temperature, `num_predict` and the provider sat on no
staleness axis at all. `--redo-changed-model` compares only the model *name*,
so a decoding switch was invisible even to that.

## What changed

`prompt_id` now combines five ingredients, assembled in one function rather
than at call sites:

1. `extraction_schema_id()` — the JSON schema, in declaration order (bug 46).
2. `template_id(prompt_dir)` — the extraction template before substitution (bug 55).
3. `context_instruction_id()` — `wrap_earlier_context` applied to a sentinel
   string `"<earlier-context>"`, using the module-global `CONTEXT_RULE`. The
   instruction is what the fingerprint is about; hashing a real body would give
   every chat unit its own hash and answer nothing.
4. `question_settings_id(settings)` — eight settings in a fixed order:
   `num_ctx`, `prompt_overhead_tokens`, `response_reserve_tokens`,
   `chunk_overlap_tokens`, `enable_thinking`, `temperature`, `num_predict`,
   `provider`. `settings` is keyword-only; `None` uses `LLMSettings()` and
   `AnalysisSettings()` defaults rather than omitting the ingredient, so a
   caller without a settings object still produces a comparable hash.
5. `text` — the rendered system prompt the caller passes in.

Signature: `prompt_id(text, prompt_dir=None, *, settings=None)`. The older
two-argument form keeps working.

`_context_section` was removed from `structured.py`. The analyzer and
`context_overhead_tokens` call `wrap_earlier_context` from `prompts.py`
directly. `CONTEXT_RULE` lives in `prompts.py` as a module global — not a local
constant — so a test can invert it and watch the fingerprint move without
reaching into the analyzer.

Stored analyses and `--redo-changed-prompt` pass `settings=` so a `num_ctx`
change is visible to the staleness check. `--redo-changed-model` is unchanged:
it compares the model name. Settings now ride `--redo-changed-prompt` via the
hash.

This is a fingerprint-only change. Prompt wording is unchanged. It marks
**every stored analysis stale** — the same cost as any prompt change, and the
reason the change was batched rather than split into four separate archive
re-runs.

Hermetic tests in `tests/test_prompts.py` cover: inverting `CONTEXT_RULE` moves
the hash; changing `num_ctx`, `enable_thinking` and the remaining settings each
move the hash; changing the provider moves the hash; omitting `settings` uses
the dataclass defaults and produces a hash comparable with a settings-supplied
one; the staleness helper detects a `num_ctx` change and an inverted rule.

## What it deliberately left alone

- **[A1](../AUDIT-2026-08-22.md#a1)/[A2](../AUDIT-2026-08-22.md#a2)/[A8](../AUDIT-2026-08-22.md#a8)**
  — landed as
  [wave 30](30-the-caveat-could-not-see-the-cut-or-the-reason.md).
  `near_miss_threshold` is now wired through the render path and `format_event`.
  The caveat reads `verification_reason`, so a verbatim low-confidence quote
  is not labelled "paraphrased".
- The unaudited areas in the audit's
  [§7.4](../AUDIT-2026-08-22.md#74-not-audited--treat-as-unknown-not-clean)
  (local-only gate re-attack first).
- **[`docs/AUDIT-2026-08-22.md`](../AUDIT-2026-08-22.md)** stays a snapshot.
- No mailbox is pointed at. No network. No re-summarise.
- Prompt wording was not changed, so no `bench-a-change` run was needed or
  made — do not claim otherwise.
- The rename pass and folding the audit into `docs/bugs/` are not this wave.
- `--redo-changed-model` still compares only the model name. Settings now ride
  `--redo-changed-prompt` via the hash; there is still no fifth staleness axis
  for a model-name change that carries a different decoding profile.

A1/A2/A8 landed as
[wave 30](30-the-caveat-could-not-see-the-cut-or-the-reason.md). Next is the
unaudited areas in the audit's
[§7.4](../AUDIT-2026-08-22.md#74-not-audited--treat-as-unknown-not-clean),
local-only gate re-attack first. Not A5/A6 — that is this wave.
