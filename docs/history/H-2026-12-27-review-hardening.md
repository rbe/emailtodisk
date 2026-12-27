---
id: H-2026-12-27-review-hardening
title: Fixes from the review of correctness, stability and security
status: open
adrs: [ADR-0003, ADR-0005, ADR-0006, ADR-0007, ADR-0008, ADR-0009, ADR-0020]
skills: [corpus-pipeline, r-develop, r-python, r-record, r-review, r-security]
roadmap: []
proposals: []
---

# Fixes from the review of correctness, stability and security

## Plan

`r-plan` was not invoked: on 2026-12-27 the owner asked for a review of the open items and the code, and for better correctness, stability and security. Four reviewers read `src/email_to_disk/` for security, correctness, stability and simplification. This slice holds only the fixes that are small and change no decision of the owner. Each other finding is a roadmap row: [W-2026-12-27-qnz](../roadmap/W-2026-12-27-qnz.md), [W-2026-12-27-eud](../roadmap/W-2026-12-27-eud.md), [W-2026-12-27-t4t](../roadmap/W-2026-12-27-t4t.md), [W-2026-12-27-xgw](../roadmap/W-2026-12-27-xgw.md), [W-2026-12-27-h58](../roadmap/W-2026-12-27-h58.md), [W-2026-12-27-jee](../roadmap/W-2026-12-27-jee.md), [W-2026-12-27-cw4](../roadmap/W-2026-12-27-cw4.md) and [W-2026-12-27-b36](../roadmap/W-2026-12-27-b36.md).

Declined: a second limit on the bytes read from an OpenDocument member, because `zipfile` unpacks no more than the size that the directory of the ZIP states. Declined: `people --force` with the default `None`, because its `dest` is `replace` and no setting reads it.

## Develop

python: the language skill.

Security. `import-url` stores no `Set-Cookie` header, which after a login is the session. A site-local IPv6 address (`fec0::/10`) is not public. An OpenDocument member above 256 MB is not unpacked. `openssl` writes the key of serve with the umask 077 into a folder of mode 700. serve closes a connection whose client is silent for 60 s. Markup in a style sheet of a stored page stays text. `POST /import` refuses the source `manifest.json`.

Stability. A new index deletes the journal that a stopped serve left beside the old one; SQLite played it back into the new file. The refresh of the index after a correction or a people change answers an error of SQLite with False, so serve rebuilds in `TMPDIR` (row [W-2026-12-14-sux](../roadmap/W-2026-12-14-sux.md)). `chat_state.json`, a translation, the metadata of a new unit, and the body and metadata of a chat unit are written with `atomic_write_text`. The IMAP connection has a time limit of 120 s for each read. An `analysis.json` that is not UTF-8, and an index file that is no database, are reported and not raised.

Correctness. A linked file whose body stalls or is cut is skipped, and the import goes on. A page with a charset that Python does not know is read as UTF-8. `corpus query --load NAME --include-hidden` takes the option. `summarize --redo-changed-prompt` and `--redo-changed-model` do not file each knowledge unit again.

Simplification. `indexed_mentions` replaces two copies of one function. The start line of serve names no page `/list`.

## Review

`make gates TOOLS=host` passed on 2026-12-27: editorconfig, format, lint, test, integration and coverage. security: the fixes narrow what serve and `import-url` accept or store; the wider reach of `/api/import` is the question row [W-2026-12-27-qnz](../roadmap/W-2026-12-27-qnz.md). privacy: no session cookie in a WARC file. performance: no measurement; no fix adds work to a loop. api-design: `POST /import` refuses one more source name with 400. observability: an unreadable index is said in one printed line. ux-ui-design: no page changed. Two findings of the reviewers were wrong and are in Plan as declined. Not run: the container image, a real IMAP server, a real browser.
