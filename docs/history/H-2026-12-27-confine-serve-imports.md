---
id: H-2026-12-27-confine-serve-imports
title: corpus serve imports only from one named folder and from public addresses
status: open
adrs: [ADR-2026-12-22-yzx]
skills: [corpus-pipeline, r-develop, r-python, r-node, r-record, r-review, r-security]
roadmap: [W-2026-12-27-qnz]
proposals: []
---

# corpus serve imports only from one named folder and from public addresses

## Plan

`r-plan` was not invoked: row [W-2026-12-27-qnz](../roadmap/W-2026-12-27-qnz.md) stated three choices, and on 2026-12-27 the owner chose "Confine imports". The folder is the one of `CORPUS_IMPORT_DIR`, which the image already uses, and no new key of the settings: one name for one thing ([ADR-0003](../adr/ADR-0003.md)). Declined for now by that choice: an `Origin` header that `/api/import` needs when no token is set.

## Develop

python, node: the language skills. On the host, `POST /api/import` reads documents and chats only below the folder of `CORPUS_IMPORT_DIR`, as the image does, and answers 503 for both kinds when the variable is not set; the answer names the variable. A source outside the folder, also through a link, answers 400. `GET /api/import` answers the folder on the host too. An import of a URL by serve uses `HostPolicy` with `public_only`: the typed host must resolve to public addresses only, the connection goes to the checked address, and a refusal comes before any fetch. The origin keeps its role for the login and for linked pages. `corpus import-url`, `import-files` and `import-chat` in a terminal do not change. The page Import names the folder on the host, and names `CORPUS_IMPORT_DIR` when the host reads no folder.

A person who runs `corpus serve` on the host without `make run IMPORT_DIR=...` now sees no card for documents and chats until the variable is set. `make run` sets it from `IMPORT_DIR`.

## Review

`make gates TOOLS=host` passed on 2026-12-27: editorconfig, format, lint, test, integration and coverage. The first run failed in 1 of 468 tests of the page: the note read `kinds` of an answer that had none, and it now reads them only when an import can run. security: the change removes a way to read files and local hosts through serve; an `Origin` rule without a token is not part of it. privacy: no new data is stored. api-design: `GET /api/import` answers `folder` on the host too, and `POST /api/import` answers 503 without a folder and 400 outside it, as the image did. ux-ui-design: the page Import names the folder, or the variable to set. observability: each refusal names what to do. performance: no measurement, one address lookup more for an import of a URL. Not run: the container image, a real fetch from the network.
