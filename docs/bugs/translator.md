# Bugs — Translator

Findings scoped to the `translate` stage — `translator.py`, the one stage that predates the rest
of the project's safety conventions (see [modernise `translator.py`](../features/01-modernise-translator.md)).
Part of the bug tracker split described in
[`docs/bugs/README.md`](README.md) — see that index for the full status/severity summary
across all areas and for the cross-area "Recurring patterns", "Suspected but unproven",
and "Cleared" sections. Bug numbers are preserved from the original audits and are not
renumbered here; within a status/severity group they appear in numeric order.

**In this file:** Open: 3 · **Total: 3**

---

## Open

### Critical

#### 1. `translator.py` has no exclusion filter — a plain run can overwrite extracted attachment text with its own translation

**Severity:** Critical · **Location:** `src/email_to_disk/translator.py:28-104`, contrasted with `storage.is_pipeline_output` / `is_generated_markdown`

Every other stage excludes the pipeline's own output from being re-read as input. `translate_markdown_exports`'s default traversal (`MailboxStorage.find_markdown_files`) is a bare `rglob("*.md")` with no exclusions at all — it has never heard of `is_pipeline_output`. A plain `email-pipeline translate` with no `--patterns`/`--exclude-patterns` picks up `email_summary.md`, `MASTER_TIMELINE.md`, and every attachment sidecar (`report.pdf.md` — the actual OCR/MarkItDown output). With `--inplace` the translation is written back over the same file, permanently replacing the extracted English text with the model's German output; re-running extraction won't fix it because the sidecar "already exists."

```
find_markdown_files() with no patterns/excludes picks up:
 - 2024-01/2024-01-01_1000_Invoice_123/email_summary.md
 - 2024-01/2024-01-01_1000_Invoice_123/report.pdf.md   <- OCR output, not a translation input
 - MASTER_TIMELINE.md

after translate --inplace: report.pdf.md == '[TRANSLATED-GARBLED-OUTPUT]'
```

**Re-verified:** `translator.py` is unchanged — no import of `is_generated_markdown`/`is_pipeline_output`, no chunking import, no discovery filter. Neither fix agent touched this file.

**Fix:** make `find_markdown_files`'s default traversal (or the translator itself) exclude `is_pipeline_output`/`is_generated_markdown` names by default, and refuse `--inplace` on an attachment sidecar unless explicitly opted in. Probe: `probe-extract/probe3_translator.py`.

#### 2. Translator retranslates its own prior output, destroying it — reachable via plain `--force`, no `--inplace` needed

**Severity:** Critical · **Location:** `src/email_to_disk/translator.py:72-83`

`output_file` is computed as `md_file` itself whenever the stem already ends `_{to_lang}` (defensive, avoids `_German_German.md`). But combined with `--force` disabling the "already exists → skip" check, a routine re-run with `--force` re-processes every previously-translated `*_German.md` file too — feeding already-German content back through the model with `from_lang="English"` and overwriting it in place.

```
already_translated = "report.pdf_German.md" containing the original German translation
settings: force=True, inplace=False
[1/1] Translating: report.pdf_German.md -> report.pdf_German.md
File content after run: '[RE-TRANSLATED GARBAGE - ORIGINAL GERMAN LOST]'
```

**Re-verified:** unchanged, same reasoning as bug 1 — `translator.py` was not touched by either fix agent.

**Fix:** skip any file matching a translation-output pattern from the input set unconditionally, regardless of `--force`; `--force` should only control whether a *new* output overwrites an existing one, never whether an output is fed back in as input. Probe: `probe-extract/probe4_self_translate.py`.

### High

#### 4. `translator.py` never chunks — a large document silently exceeds `num_ctx` with no error and no warning

**Severity:** High · **Location:** `src/email_to_disk/translator.py:9-25`, contrasted with `llm/chunking.py` (used by both analyzers, never by the translator)

`translate_markdown_content` builds one prompt from the entire file and makes a single `generate()` call, with no length check. The analysis stage explicitly imports `llm.chunking` for exactly this reason; the translator has no chunking path at all. Ollama truncates an over-budget prompt without error — normal HTTP 200, `translated_count` increments as a full success.

```
document: 243,764 chars (~60,941 tokens est.)
default configured num_ctx: 16,384 tokens
exceeds context window: True — grep confirms llm.chunking is never imported by translator.py
```

There is also no `tests/test_translator.py` — zero coverage for this module.

**Re-verified:** unchanged, same as bugs 1 and 2.

**Fix:** route through `llm.chunking` the same way the analyzers do, translating chunk-by-chunk with overlap and reassembling. See [idea 1: modernise `translator.py`](../features/01-modernise-translator.md). Probe: `probe-extract/probe9_no_chunking.py`.
