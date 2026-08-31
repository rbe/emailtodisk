# Packages at the top

Wave 22: the package-layout pass steered by [`docs/REFACTORING.md`](../REFACTORING.md).
Part of the development log split described in [`docs/waves/README.md`](README.md).

---

The pipeline sentence was already `acquire → convert → summarize → render`. The
Python tree was not. `extractors/` named a mechanism and collided with record
extraction; `mail_exporter.py`, `storage.py` and `analysis/schema.py` were the
three gravity wells; twenty leftover modules sat next to five packages. The
owner's rule was *less mapping, and a directory that is all one kind of child.*

This pass moved Python. It did not migrate a mailbox, bump a schema, or rename
a command.

## What it did

**Phase 0 — honesty, no moves.** A missing subcommand is argparse `required=True`
(audit C1); there is no interactive menu to restore. `relations.json` is written
with `atomic_write_text`. Analyses stamp `timestamps.now()`; `utc_timestamp` is
gone.

**Phase 1 — the convert stage is named convert.** `extractors/` became `convert/`.
Format plugins are `Converter` / `ConversionResult` / `to_markdown()`. On-disk
keys (`extractor`, `STATUS_EXTRACTED`) did not change. There is no
`email_to_disk.extractors` shim.

**Phase 2 — packages at the top, then split.** After the moves, `ls src/email_to_disk/`
is the architecture diagram: `cli.py`, `settings.py`, `secrets.py`, `acquire/`,
`convert/`, `analysis/`, `index/`, `llm/`, `archive/`, `prompts/`. The old
re-export modules (`pdf_converter.py`, `timeline_summarizer.py`, `config.py`)
are gone; `convert-pdfs` and `summarize-timeline` point at `convert.driver:main`
and `analysis.pipeline:main`.

Leftovers went with the stage they serve: `duplicates.py` → `acquire/`;
`threads.py`, `translator.py`, `context_block.py` → `analysis/`; `budget.py` →
`llm/`; `control.py` → `archive/`. `secrets.py` stays next to `cli.py`.

The gravity wells split along seams they already had:

| well | became |
|---|---|
| `mail_exporter.py` | `acquire/imap.py`, `mime.py`, `attachments.py`; `mail_exporter.py` is the facade |
| `convert/driver.py` | `sidecar.py` (one file) and `driver.py` (the batch) |
| `storage.py` | `archive/export_state.py`, `units.py`, `conversion.py`; `ArchiveStorage` stays and re-exports |
| `analysis/schema.py` | types in `schema.py`; JSON Schema blobs in `extraction_schema.py`; serde next to `store.py` |

Homonyms renamed locally, no schema version: MIME `ExtractionResult` → `MimeBody`;
LLM `ExtractionResult` → `ChunkRecords`; chat `Conversation` → `ChatConversation`;
analysis `Conversation` → `AnalysedConversation`. Convert's `ConversionResult` was
the third of the old three, renamed in phase 1.

`archive/` still does not import `convert/` at module level. The lazy suffix-set
import in `find_convertible_attachments` is the same cycle breaker it was.

Hermetic suite after the pass: 1540 passed, 17 skipped.

## What it deliberately left alone

- `EmailAnalysis` as a type and stored-JSON name (next schema/prompt batch).
- `settings.py` dual flat/nested merge (14b / feature 29).
- `validate_against_schema` on the load path.
- Retiring `conversion_history.json` ([bug 52](../bugs/extraction.md)).
- CLI and artifact names ([feature 29](../features/29-naming-what-this-became.md)).
- Prompt files and `prompt_id` / `EXTRACTION_JSON_SCHEMA` bytes — the dict moved
  modules; its JSON did not change.
- Wave history and the 22 August audit snapshot.

Product work from that audit (L16/L3/L2) waited on this pass and landed as
[wave 23](23-the-suite-could-not-see-a-seam.md). Phase 2 (L1/I7, I1) landed as
[wave 24](24-the-export-already-knew-who-spoke.md); L5 and I4/I5/I6 as
[wave 26](26-a-task-is-not-an-obligation.md).
