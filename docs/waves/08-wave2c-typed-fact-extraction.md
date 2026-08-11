# Wave 2c landed — typed fact extraction

The `analysis/` package: schemas kept in sync with a startup assertion, quote verification, deterministic dedupe, the 120k-character chunking/recovery test, and the new `render` command that rebuilds output with zero LLM calls. Part of the development log split described in
[`docs/waves/README.md`](README.md); see that index for the full timeline.

---

### Wave 2c landed — typed fact extraction

`analysis/` package: `schema.py` (frozen dataclasses + both JSON Schemas + a
dependency-free validator), `store.py` (versioned `analysis.json` + MIGRATIONS
registry), `verify.py`, `render.py`, `pipeline.py`, `analyzers/{base,prose,structured}.py`.
`timeline_summarizer.py` is a shim; both console scripts still work.

- Schemas are hand-written beside the dataclasses and `_assert_schemas_in_sync()`
  runs at import, so drift is an ImportError rather than a review miss.
- Verification: NFC → collapse whitespace → casefold → exact substring, with a
  bounded fuzzy fallback anchored on the quote's three longest tokens, scoring
  coverage of the quote rather than `ratio()` (the window is wider than the quote,
  so `ratio()` caps low even on a perfect match).
- `SourceRef.file` is overwritten with the file actually sent — the model's copy
  is not trusted.
- Dedupe: events on (date, kind, normalised description) with unioned actors and
  max confidence; first occurrence keeps its position, so merges are deterministic.
- 120k-char fixture splits across calls and recovers all 160 markers including
  0001, 0080 and 0160 at a 0% drop rate.
- Fixed: the `email_summary.md` feedback loop (one `ANALYSIS_OUTPUT_NAMES` list plus
  sibling rules for translations and superseded legacy sidecars), the O(n²) timeline
  rewrite, folder-name subject parsing (reads `export_metadata.json`), and the
  4000-char truncation.
- New `render` command rebuilds everything from `analysis.json` with zero LLM calls.
