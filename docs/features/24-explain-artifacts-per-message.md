# 24. Explain traces beside the message, and machine-readable

One design idea proposed by the project owner, part of the set indexed in [`docs/features/README.md`](README.md) — read that first for how these ideas rank against each other and what they have in common.

---

## What was asked for

> Combine `EXPLAIN.md` (or an `EXPLAIN.json`?) with the current prompts (`.md`) for later
> analysis, put `EXPLAIN.md`/`json` in the directory of the analyzed email.

## What exists

[`summarize --explain N`](20-reading-the-models-reasoning.md) writes one `EXPLAIN.md` at the
**mailbox root**, holding every traced message, with the prompt's path and hash in the header and
the full prompt text in a fenced block. Twelve iterations of it produced the prompt now in
`prompts/structured_system.md`.

Two things about that shape are wrong for the use the owner describes.

## Per-message, and the objection that no longer applies

The root placement had a reason: a `.md` file written inside a message folder becomes a *source
document* on the next run, which is the "summarized its own summary" failure
`ANALYSIS_OUTPUT_NAMES` exists to prevent.

**That objection is already resolved.** `EXPLAIN_FILENAME` was registered in
`ANALYSIS_OUTPUT_NAMES` when the command was built, and `source_documents()` filters against that
set — so a per-folder `EXPLAIN.md` is excluded from extraction by machinery that is already in
place and already tested. The constraint that forced the root placement no longer binds.

Per-message is better for the obvious reason: a trace belongs with the message it explains, next
to the `analysis.json` it accounts for. Comparing "what the model said it was doing" with "what it
produced" currently means scrolling one large file to find the section for one folder.

The root file should not simply move, though. A run of ten messages wants both: a per-folder trace
for reading against one message, and something at the root for reading across the ten.

## Why JSON, and why not only JSON

The request's parenthetical — "or an `EXPLAIN.json`?" — is the more consequential half.

Markdown is for a person reading one trace. The reason to want JSON is the sentence that follows
it: *"combine with the current prompts for later analysis."* That is a request to compare traces
across prompt versions, and Markdown cannot be compared — it can only be diffed, and a diff of two
free-text reasoning traces is noise.

What makes comparison possible is that every trace already carries the prompt's identity: the
`prompt_hash` on `analysis.json` and the path and hash in the report header. With those as fields
rather than prose, twelve `EXPLAIN_N.md` files stop being twelve documents and become a dataset:

- which prompt produced which trace, without reading the header;
- how long the reasoning was, per prompt version — the `language` deliberation cost real budget
  and was found by reading, not measuring;
- whether a rule is *mentioned* in the reasoning at all, per version, which is the closest
  mechanical proxy for "is this rule being read" that we have.

So: JSON as the artifact, Markdown rendered from it. That matches how the rest of the pipeline is
built — `analysis.json` is the record and `email_summary.md` is a rendering, and `render` rebuilds
the second from the first with no model call. There is no reason for explain traces to invert
that relationship.

## Shape

Per message folder, beside `analysis.json`:

```
EXPLAIN.json     the record: prompt id, prompt text, per-chunk traces, timings, truncation
EXPLAIN.md       rendered from it, for reading
```

And at the mailbox root, a rendering across the run — the current file's job, kept.

The prompt text should be **embedded, not referenced**. A hash identifies a prompt; it does not
let anyone six months later read what it said. `prompts/structured_system.md` is a working file
that changes, and a trace that points at a path whose contents have moved on is a trace that
cannot be reread. Embedding costs a few kilobytes per message and is the difference between an
artifact and a pointer.

## Open questions

- **Does a trace expire?** An `EXPLAIN.json` beside an `analysis.json` produced by a *different*
  prompt is misleading in exactly the way this project keeps finding costly. The comparison is
  already available — both carry a prompt id — so `render` or `report` could mark a stale trace
  rather than let it sit there looking current.
- **How many runs are kept?** The owner's twelve iterations were preserved by hand as
  `EXPLAIN_1.md … EXPLAIN_12.md`. A per-folder file that overwrites loses exactly the history that
  made those twelve useful; keying the filename on the prompt id would keep them and make the set
  self-describing.
- **Does `report` learn to read them?** If the traces are structured, "which prompt version
  mentions rule 4 most often" is a query rather than an afternoon of reading. That may be the
  actual payoff, and it is worth deciding before the format is fixed.

## Depends on

- [20](20-reading-the-models-reasoning.md) for the command itself.
- [21](21-prompts-as-files.md) for `prompt_hash` and the prompt files this correlates against.

---

## What shipped

[Wave 34](../waves/34-the-trace-lived-at-the-root-away-from-the-records.md).

Per unit folder, beside `analysis.json`:

- **`EXPLAIN.json`** — the structured record: `schema_version` 1, `unit`, `subject`,
  `sent_at`, `generated_at`, `model`, `prompt_id`, `prompt_path`, `prompt_text`
  (embedded), `schema_id`, `chunk_budget`, `num_predict`, `analysis_prompt_hash`,
  and `chunks` (each: `label`, `thinking`, `answer`, `done_reason`, `elapsed_s`).
  `EXPLAIN_RECORD_FILENAME` is in `ANALYSIS_OUTPUT_NAMES`.
- **`EXPLAIN.md`** — rendered from that JSON. Grammar-off caveat, prompt in a
  fenced block, per-chunk reasoning and answer, truncation warning on
  `done_reason == "length"`.

At the archive root, `EXPLAIN.md` is kept as the run index: the prompt is embedded
once in the header, the per-unit sections follow. Not a second source of truth.

A **stale banner** (`This trace and analysis.json were produced under different
prompts.`) appears when `analysis.json`'s `prompt_hash` differs from the trace's
`prompt_id`. Empty `analysis_prompt_hash` is not stale. Matching hashes: no banner.
An explain run never rewrites `analysis.json`.

A second `--explain` of the same unit overwrites `EXPLAIN.json` / `EXPLAIN.md`.

**Decided: does a trace expire / how is a stale trace shown?**
Staleness is computed at explain-write time by comparing `analysis_prompt_hash` to
the trace's `prompt_id`. The banner names the mismatch and appears in both the
per-unit Markdown and the matching root section. `render` does not recompute the
banner — a later `summarize` that changes `analysis.json` will not refresh it
until the next `--explain`. The comparison field is already on the record so a
later `render`-time check would not need a format break.

**Decided: how many runs are kept?**
Overwrite, like `analysis.json`. The twelve hand-kept `EXPLAIN_N.md` iterations
were a prompt-development log at the root, not an archive of every unit per run.
Keying the filename on `prompt_id` (`EXPLAIN_<id>.json`) is the natural next step
and is deliberately left open — `prompt_id` is on the JSON, so a later history
scheme does not need a format break.

**Decided: does `report` learn to read them?**
Left open on purpose. "Which prompt version mentions rule 4 most often" is still
an afternoon of reading; the structure is in place and the query surface is not.
The traces are expensive (unconstrained inference); the format is stable. A
`report` sub-command that reads them can be added without changing either.
