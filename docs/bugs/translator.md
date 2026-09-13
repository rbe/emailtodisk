# Bugs — Translator

Findings scoped to the `translate` stage — `analysis/translator.py`, the one stage that predated the rest
of the project's safety conventions (see [modernise `translator.py`](../features/01-modernise-translator.md),
now built). Part of the bug tracker split described in
[`docs/bugs/README.md`](README.md) — see that index for the full status/severity summary
across all areas and for the cross-area "Recurring patterns", "Suspected but unproven",
and "Cleared" sections. Bug numbers are preserved from the original audits and are not
renumbered here; within a status/severity group they appear in numeric order.

**In this file:** Fixed: 5 · **Total: 5**

All three of the original entries closed together, by the rewrite in commit `75ef5fb` rather
than by three separate patches — which is what [feature 1](../features/01-modernise-translator.md)
argued for: the three entries were one design gap (a module predating the conventions), not
three coding mistakes. Bugs 61 and 62 were found during the §7.4 re-attack ([wave 39](../waves/39-the-prefix-made-a-translation-look-like-a-source.md)),
not by the original rewrite — they surfaced only when the modernised code was probed against
edge cases the feature 1 test suite had not covered.

---

## Fixed

### Critical

#### 1. `translator.py` has no exclusion filter — a plain run can overwrite extracted attachment text with its own translation

**Severity:** Critical (was) · **Status:** Fixed, verified in current source

Every other stage excluded the pipeline's own output from being re-read as input;
`translate_markdown_exports` did not. Its default traversal was a bare `rglob("*.md")` with no
exclusions, so a plain `email-pipeline translate` picked up `email_summary.md`,
`MASTER_TIMELINE.md` and every attachment sidecar (`report.pdf.md` — the actual OCR/MarkItDown
output), and `--inplace` wrote the translation back over the same file, permanently replacing
extracted text that costs hours of OCR to regenerate.

Current source closes this at both ends — what may be *read*, and what may be *written*:

- **Discovery** now goes through the shared filter. `_looks_like_translation`
  delegates to `storage.is_generated_markdown` rather than re-deriving the rules, inheriting
  its precedence — a file that is demonstrably the sidecar of an attachment on disk is an
  input whatever its name looks like. Analysis output (`email_summary.md`, `MASTER_TIMELINE.md`,
  a dated `summary_2024.md`) *is* generated, but by a different stage, which makes it a
  legitimate thing to translate. The language suffix is tested before the `summary_` prefix,
  so `summary_German.md` is a translation of `summary.md` rather than a dated summary
  (bug 61 below).
- **Writing** goes through `refusal_reason`, whose checks are ordered by how much they prove:
  this stage's own front matter, then "this is the extracted text of an attachment sitting in
  the same folder" (`is_attachment_sidecar`), then the filename shape of a pre-provenance
  translation, then the pipeline's reserved filenames. The pre-provenance allowance sits
  ahead of the reserved names because they overlap on `summary_German.md` (bug 61). Anything
  reaching the end is refused with `"it was not written by the translate stage"` — unknown
  authorship is not permission.
- **`--inplace` was removed, not restricted** (`:424-436`). The flag only ever meant "write the
  translation over its source", and a source is by definition a file this stage did not create,
  so restricting it to files translation itself produced would have left it with an empty domain
  — a flag that silently does nothing. It survives on the CLI as a no-op that says so
  (`:591-596`, help text "Deprecated and ignored"), and a run that passes it prints
  `--inplace is no longer supported: it overwrote extracted text that cannot be recovered` and
  writes `<stem>_<Language>.md` alongside instead.

**Beyond what the entry asked for:** the decision is now recorded rather than inferred. Every
translation is written with a front-matter block naming the stage, the source file and the
language pair (`GENERATOR = "email-to-disk.translate"`, `:45`; `write_translation`, `:530-546`),
and `is_translation_output` (`:184-193`) consults that record first and the filename rules only
as a fallback for files written before the block existed. Only the first
`FRONT_MATTER_SCAN_BYTES = 4096` bytes are read (`:48-51`), so recognising a file does not mean
reading every candidate document in the mailbox in full. This is the narrow first slice of the
[provenance-tracking idea](../features/02-sidecar-provenance-tracking.md), on the write side of
one stage.

Pinned by `tests/test_translator.py` (37 tests, in a module that had none — see bug 4).

#### 2. Translator retranslates its own prior output, destroying it — reachable via plain `--force`, no `--inplace` needed

**Severity:** Critical (was) · **Status:** Fixed, verified in current source

`output_file` used to be computed as `md_file` itself whenever the stem already ended
`_{to_lang}`, so `--force` — which disabled the "already exists → skip" check — re-processed
every previously-translated `*_German.md` file, feeding already-German content back through the
model with `from_lang="English"` and overwriting it in place.

Current source splits the two things `--force` used to conflate. `_translate_one` (`:481-486`)
drops any source that `is_translation_output` recognises, before `--force` is consulted at all,
with the reasoning stated in the code: `--force` says whether a *new* translation may replace an
old one, never whether the stage may read its own output back in. `--force` now governs exactly
one branch — whether an existing output file may be rewritten (`:494-496`) — which is the
separation the entry asked for.

### High

#### 4. `translator.py` never chunks — a large document silently exceeds `num_ctx` with no error and no warning

**Severity:** High (was) · **Status:** Fixed, verified in current source

`translate_markdown_content` used to build one prompt from the entire file and make a single
`generate()` call with no length check. Ollama truncates an over-budget prompt without error, so
an over-long document returned HTTP 200 and counted as a full success.

Current source routes through `llm.chunking` the way the analyzers do (`:332-359`), with two
differences that are specific to translation and are documented at their definitions:

- **The response reserve scales with the chunk.** Analysis can reserve a flat 1024 tokens because
  its answer is a handful of records however long the input was; a translation returns the whole
  input again. `compute_translation_budget` (`:281-308`) divides the window left after the system
  prompt and the instructional wrapper between input and output at `1 : RESPONSE_EXPANSION`, with
  `RESPONSE_EXPANSION = 1.35` (`:56-62`) — above parity, because German renders longer than
  English and non-English text costs more tokens per character under most tokenizers.
- **Overlap is zero** (`:351`). Overlap exists so a fact straddling a boundary is not lost by both
  sides of a *summary*; a translation reproduces its input, so overlapped text would come back
  twice and appear as a duplicated paragraph. `split_text` breaks on paragraph boundaries, which
  is where a translation can be cut without losing the thread.

The completeness post-condition is the part worth knowing about, and it has no analogue in the
analysis stage: `reassemble` (`:311-329`) refuses to produce a document unless every chunk came
back non-empty, raising `TranslationError` rather than concatenating what it has. Analysis merges
whatever each chunk yielded; a dropped translation chunk is a silently missing passage in a file
that otherwise looks complete, so the file is not written at all and the previous content is left
as it was (`_translate_one`, `:509-525`).

`tests/test_translator.py` now exists — 37 tests at feature 1 ship, 56 at wave 39 —
including `test_a_lost_chunk_leaves_no_partial_file` and
`test_every_chunk_is_within_the_computed_budget`, which pin the two claims above.

#### 61. `_looks_like_translation` inverted `_is_analysis_output`, so `summary_German.md` was treated as a source

**Severity:** High · **Status:** Fixed

`_is_analysis_output` returns true when a filename starts with `summary_`. `_looks_like_translation`
inverted that result, so a pre-provenance `summary_German.md` was classified as a source rather
than a translation. In a folder containing both `summary.md` and `summary_German.md`, `--force`
refused `summary.md` (it hit the `summary_German.md` analysis-name check before the
pre-provenance allowance) and retranslated `summary_German.md` into `summary_German_German.md`
— bug 2's shape, still reachable after the feature 1 rewrite.

Fix: `_looks_like_translation` now tests in priority order — analysis names first (not
translation), then `is_attachment_sidecar` (not translation), then the `_{language}` stem
suffix (translation), then `summary_` prefix (source), then `is_generated_markdown`. The
`refusal_reason` allowance for pre-provenance translations also moves above the reserved-name
refusal, so `summary_German.md` can be overwritten from its source under `--force`.

Closed as [wave 39](../waves/39-the-prefix-made-a-translation-look-like-a-source.md).

### Medium

#### 62. A UTF-8 BOM before the front-matter dashes hid the provenance block

**Severity:** Medium · **Status:** Fixed

`parse_front_matter` tested `text.startswith("---")`. A file beginning with a UTF-8 BOM
(`\ufeff`) before the dashes caused the check to fail, so `read_provenance` returned None.
The filename fallback still caught `*_German.md` by suffix, but a file with a BOM whose stem
does not end in the configured language (e.g. `Angebot_final.md`, written by an external tool)
had no provenance record and no language-suffix match — it fell through to a fresh model call
on content that was already translated.

Fix: `parse_front_matter` strips the BOM with `text.removeprefix("\ufeff")` before the
`startswith("---")` test. The writer does not emit a BOM; `read_provenance` still opens files
as `utf-8` (a decoded BOM is U+FEFF, which `removeprefix` then finds).

Closed as [wave 39](../waves/39-the-prefix-made-a-translation-look-like-a-source.md).
