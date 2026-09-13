# The trace lived at the root, away from the records

Wave 34: `summarize --explain N` now writes a structured record and a Markdown
rendering beside each traced unit, not only at the archive root. Part of the
development log split described in
[`docs/waves/README.md`](README.md).

---

[Feature 24](../features/24-explain-artifacts-per-message.md) named the gap:
`EXPLAIN.md` was always written at the mailbox root, holding every traced message
as one large file. The objection that forced that placement — "a `.md` beside the
sources becomes a source on the next run" — had already been dissolved:
`EXPLAIN_FILENAME` was registered in `ANALYSIS_OUTPUT_NAMES` before the command
shipped, and `source_documents()` filters against that set. Per-folder was always
the intended destination; the constraint that blocked it was gone.

A second reason to land in JSON as well as Markdown: the owner's request asked for
something that could *compare* traces across prompt versions. Plain Markdown cannot
be compared — it can only be diffed, and a diff of two free-text reasoning traces is
noise. The answer is JSON as the artifact, Markdown rendered from it — the same
relationship `analysis.json` and `email_summary.md` have.

## What changed

**Per unit folder**, beside `analysis.json`, a `summarize --explain N` run now writes:

- `EXPLAIN.json` — the structured record: `schema_version` 1, `unit`, `subject`,
  `sent_at`, `generated_at` (seconds via `timestamps.now()`), `model`, `prompt_id`,
  `prompt_path`, `prompt_text` (embedded, not referenced), `schema_id`,
  `chunk_budget`, `num_predict`, `analysis_prompt_hash`, and `chunks` — each with
  `label`, `thinking`, `answer`, `done_reason`, `elapsed_s`.
- `EXPLAIN.md` — rendered from that JSON: grammar-off caveat in the header, full
  prompt text in a fenced block, per-chunk reasoning and answer, and a truncation
  warning when `done_reason == "length"`.

**At the archive root**, `EXPLAIN.md` is kept and is still rendered from the
in-memory traces of the current run. The prompt is embedded once in the header rather
than once per unit. This file is the run index, not a second source of truth.

**Stale marker:** if `analysis.json` exists in the unit folder and its `prompt_hash`
differs from the trace's `prompt_id`, both the per-unit `EXPLAIN.md` and the
matching section in the root file carry:
`This trace and analysis.json were produced under different prompts.`
An empty `analysis_prompt_hash` (no analysis beside the trace) is not stale.
Matching hashes produce no banner. An explain run does not rewrite `analysis.json`.

**Constants:** `EXPLAIN_RECORD_FILENAME = "EXPLAIN.json"` added to
`ANALYSIS_OUTPUT_NAMES` (and therefore `PIPELINE_OUTPUT_NAMES`) in
`archive/units.py`, re-exported from `archive/storage.py`.

**Exclusion invariant unchanged:** an explain run writes no `analysis.json`, no
summary, and no timeline. Reading `analysis.json` for the stale check uses raw
`json.loads`, never `store.load` — which can migrate and rewrite.

**CLI help** updated.

**Tests** in `tests/test_explain.py`: `writes_nothing_else` now permits only the
two explain artifacts; per-unit JSON and Markdown; both names in
`ANALYSIS_OUTPUT_NAMES`; stale / not-stale banners; `analysis.json`
byte-identical after an explain run.

## What it deliberately left alone

- **History keyed on prompt id.** A second `--explain` of the same unit overwrites
  `EXPLAIN.json` and `EXPLAIN.md`. A history scheme would key the filename on
  `prompt_id` — `EXPLAIN_<id>.json` — and keep every version, the way the owner's
  twelve hand-kept files were a self-describing set. Deliberately deferred: `prompt_id`
  is on the record, so a later history scheme does not need a format break. Not keyed
  on prompt id now, like `analysis.json`.

- **`report` does not read traces.** "Which prompt version mentions rule 4 most
  often" is still an afternoon of reading. The structure is in place; the query
  surface is not.

- **`render` does not rebuild `EXPLAIN.md`.** Staleness is stamped at explain-write
  time from the snapshot `analysis_prompt_hash`. A later `summarize` that changes
  `analysis.json` will not refresh the banner until the next `--explain` run.

- **Grammar-off, `MAX_EXPLAIN=10`, thinking-channel requirement, and the
  "explains the prompt, not a run" constraint** are unchanged. This wave added a
  destination; it did not change what the command measures.

- **[Feature 22](../features/22-off-channel-resolution.md)** (off-channel resolution
  notes) stays unbuilt. An obligation settled off-channel is still listed as
  unanswered, and nothing can tell the tool otherwise.

- **[§7.4](../AUDIT-2026-08-22.md#74-not-audited--treat-as-unknown-not-clean)**
  remains the audit-spine item before the local-only gate is treated as proven. It is
  not the next product slice.

- **[Feature 35](../features/35-remote-models-on-explicit-request.md)** (remote
  models) is held — it amends a hard rule; the owner's call.

- **[Feature 29](../features/29-naming-what-this-became.md) / 14b rename pass**
  is not this wave; it waits on the write-path migration.

- **Next product slice is [feature 22](../features/22-off-channel-resolution.md)**
  — off-channel resolution notes.
