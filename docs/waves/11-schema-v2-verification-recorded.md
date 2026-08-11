# Schema v2 — verification is recorded, not destructive

Prompted by a user question about where the per-email drop rate was recorded: it wasn't. `analysis.json` moves to schema version 2, verification results are stored instead of discarded, and dropping unverified records becomes a rendering choice instead of an inference-time one. Part of the development log split described in
[`docs/waves/README.md`](README.md); see that index for the full timeline.

---

## Schema v2 — verification is recorded, not destructive

Found because the user asked whether the per-email drop rate scrolling past during a
434-message run was recorded anywhere. It was not:

- `verify_analysis` returned a `VerificationReport` that was printed and dropped on
  the floor — no field on `EmailAnalysis`, nothing in `analysis.json`.
- Worse, with `drop_unverified=True` (the default) failing records were stripped
  *before* `store.save`, so the flagged claim, its date, and the quote that failed
  were never written anywhere at all.
- Reused analyses skip verification entirely, so a re-run could not regenerate them
  without `--force` and a full re-inference.

That contradicted the "artifact, not a cache" premise: the expensive part was being
discarded on what reads like a display preference.

Changes:
- `SCHEMA_VERSION = 2`. `Event`/`ActionItem` gain `verification_reason`
  (`"" | quote | missing-source | confidence`); `EmailAnalysis` gains a
  `VerificationSummary` (total/verified/unverified/low_confidence/missing_sources
  /legacy).
- `verify_analysis` no longer takes `drop_unverified` and never discards. It
  annotates and returns the analysis with its summary attached.
- Filtering moved to `render_email_summary`/`render_master_timeline` via
  `include_unverified`. `drop_unverified` is now a *rendering* choice, so flipping it
  costs one `render` and zero LLM calls.
- Migration 1→2 backfills counts from surviving records and marks them
  `legacy: true` — a v1 file had already lost its failures, so a 100%-verified
  summary from one is not evidence the model behaved.
- `render --include-unverified` added; `--keep-unverified` still works.

Eight tests asserted the old destructive contract and were rewritten to the new one
(records stored flagged, hidden at render, shown on request). 374 tests pass.
