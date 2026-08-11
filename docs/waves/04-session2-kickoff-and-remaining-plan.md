# Session 2 kickoff and the remaining-wave plan

A new session opens by re-verifying the starting state (84 tests passing) and lays out the remaining waves — 0b, 3, 2b, 2c — sequenced by file ownership so 2b and 2c, which both touch `storage.py`, never race each other. Part of the development log split described in
[`docs/waves/README.md`](README.md); see that index for the full timeline.

---

## Session 2 — completing development

Starting state verified: 84 tests pass. Wave 1 (settings/secrets/CLI registry) and
wave 2a (llm/ package: factory, local-only gate, retry, chunking) are landed.
Wave 0 (fixtures) is HALF-DONE — only `../tests/fixtures/documents.py` exists; no
`mailbox.py`, no `__init__.py`, no `conftest.py`, no `make testdata`.

Remaining plan, sequenced by file ownership (2b and 2c both own `storage.py`,
so they cannot race):

| wave | scope | owns |
|---|---|---|
| 0b | finish synthetic fixtures + `make testdata` | `../tests/fixtures`, `conftest.py`, Makefile |
| 3  | UID-based incremental IMAP, HTML-only bodies, charset/collision/traversal fixes, ssl+port wiring | `mail_exporter.py`, `email_tools.py`, `html_text.py`, narrow `storage.py` additions |
| 2b | extractor registry (PDF/DOCX/XLSX/HTML/TXT/image), `.md` sidecar collision fix, generic conversion history | `pdf_converter.py` → `extractors/`, `storage.py` |
| 2c | typed fact extraction, `analysis.json` (versioned artifact), quote verification, deterministic timeline rendering | `analysis.py`, `analyzers/`, `timeline_summarizer.py`, `storage.py` |

0b and 3 run in parallel (disjoint files); 2b then 2c in sequence after.

Open question resolved by stated default: `analysis.json` is a **versioned
artifact**, not a cache — `schema_version` field plus a migration path, because
re-extracting a large mailbox is hours of local inference.
