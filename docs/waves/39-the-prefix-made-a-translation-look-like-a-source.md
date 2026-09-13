# The prefix made a translation look like a source

Wave 39: §7.4's `translator.py` re-attack. Part of the development log split
described in [`docs/waves/README.md`](README.md).

---

Feature 1 modernised `translator.py` and closed [bugs 1, 2 and 4](../bugs/translator.md) in
commit `75ef5fb`. The 22 August audit listed the module as §7.4 — not audited, treat as
unknown. The §7.4 programme (waves 36–38) probed the gate, parity, and chunking without
touching translation itself. This wave is the probe of `translator.py` under the current code.

A probe found two false-negatives — cases where the code does the wrong thing — and confirmed
the rest of the three known claims. Both holes are now closed and pinned by tests.

## Bug 61: the `summary_` prefix made a translation look like a source (High)

`_looks_like_translation` decided "is this file a translation?" by inverting
`_is_analysis_output`. `_is_analysis_output` returns true for `name in ANALYSIS_OUTPUT_NAMES`
or `name.startswith(("summary_",))`. A pre-provenance file named `summary_German.md` — a
translation of legacy `summary.md` — started with `summary_`, so `_is_analysis_output`
returned true, `_looks_like_translation` inverted it to false, and the file was classified as
a source.

That misclassification activated bug 2's shape in a folder that held both files. With `--force`:
`summary.md` was REFUSED (the `refusal_reason` check encountered `summary_German.md` in analysis
names before the pre-provenance-translation allowance), and `summary_German.md` — the
translation — was fed back through the model to produce `summary_German_German.md`.

**Fix:** `_looks_like_translation` now tests in priority order:

1. Name in `ANALYSIS_OUTPUT_NAMES` → **not** a translation (analysis output stays an analysis
   output).
2. `is_attachment_sidecar` → **not** a translation (extracted text stays extracted text; see the
   deliberate change below).
3. Stem ends with `_{configured language}` → **is** a translation.
4. Name starts with `summary_` → **not** a translation (`summary_2024.md` is a source, not
   a translated summary).
5. Else: `is_generated_markdown` decides.

`refusal_reason` was also reordered: the pre-provenance `_looks_like_translation` allowance
now comes **before** the pipeline/analysis reserved-name refusal. The result: `summary.md`,
`summary_2024.md`, and `email_summary.md` are still refused as write targets; `summary_German.md`
may be rewritten by `--force` from `summary.md`, as intended.

Closed as [bug 61](../bugs/translator.md). Pinned by
`test_a_legacy_summarys_translation_is_not_translated_again` and
`test_a_legacy_summarys_translation_may_still_be_rewritten`.

## Bug 62: a UTF-8 BOM hid the provenance block (Medium)

`parse_front_matter` required the text to start with `---`. A file with a UTF-8 BOM
(`\ufeff`) before the dashes caused `read_provenance` to return None. The filename fallback
still caught `*_German.md`, so an ordinary named translation was skipped correctly. But a
file written by an external tool with a BOM, whose stem does *not* end `_German` (e.g.
`Angebot_final.md`), had no provenance record and no language-suffix match — so it fell
through to a fresh translation of content that was already translated.

**Fix:** `parse_front_matter` strips the UTF-8 BOM with `removeprefix("\ufeff")` before
testing for `---`. The writer still does not emit a BOM. `read_provenance` still opens files
as `utf-8` — a decoded BOM is the Unicode character U+FEFF, which `removeprefix` then finds.

Closed as [bug 62](../bugs/translator.md). Pinned by
`test_a_leading_byte_order_mark_does_not_hide_the_block` and
`test_a_byte_order_mark_does_not_turn_output_back_into_a_source`.

## Pins (already-correct behaviour now tested)

- `--files` pointing at `notes_German.md` with or without `--force`: SKIPPED, no model call,
  no `notes_German_German.md`, bytes unchanged. This is the audit's "pointed at its own output"
  concern — confirmed clean and now pinned.
- A directory of only translations: nothing translated.
- `--files` twice is byte-idempotent (traversal idempotency already existed).
- Nested `notes_German_German.md` is recognised by filename alone.
- Attachment sidecar classification still wins over language suffix.

## What changed

- `_looks_like_translation` in `src/email_to_disk/analysis/translator.py` — priority order
  rewritten; `is_attachment_sidecar` now step 2; `summary_` prefix now step 4 (source, not
  translation).
- `refusal_reason` — pre-provenance translation allowance promoted above the reserved-name
  refusal, so `summary_German.md` may be overwritten from its source.
- `parse_front_matter` — strips UTF-8 BOM before the `---` test.
- `tests/test_translator.py` — 19 tests added (collect was 37 at feature 1 ship; now 56).

## Deliberate behaviour change: superseded legacy sidecars are sources again

Step 2 of the new `_looks_like_translation` order (`is_attachment_sidecar` → not a
translation) changes a leftover the old order skipped by accident: `letter.md` beside
`letter.docx` and `letter.docx.md`. That leftover is still extracted text — the legacy
sidecar name — so `is_attachment_sidecar` is true. The old fallback never asked; it called
`is_generated_markdown`, which marks a superseded legacy sidecar as generated, and skipped
the file as if it were already a translation.

Both names are extracted text. Translating both writes two new files (`letter_German.md`
and `letter.docx_German.md`) and overwrites neither sidecar. That is feature 1's rule —
a sidecar is a source — not a regression. Pinned by
`test_a_superseded_legacy_sidecar_is_still_a_source`.

## What it deliberately left alone

- **OCR provenance, `.sidecars.json` merge under concurrency, and macOS NFC-NFD
  case-folding.** These are the remaining §7.4 unknowns. They are not clean; they are not a
  product slice. This wave does not touch them.
- **Feature 35 (remote models on explicit request).** Still held; the owner's call.
- **14b and feature 29.** Remaining unbuilt product; this wave does not move them.
- **Chunking, overlap zero, and `--inplace`'s no-op status.** The chunking mechanics landed
  with feature 1 and were not re-examined here.
- **`find_markdown_files` still lists translations.** The skip is in `_translate_one`, so
  `--files` can be pointed at output and still skip honestly.
- **`--force` is not byte-idempotent.** It rewrites from source (new `generated_at`). This is
  existing, intentional behaviour.
- **The 22 August audit snapshot.** `docs/AUDIT-2026-08-22.md` is not rewritten.
