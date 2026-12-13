---
id: H-2026-12-13-orgme-subsystem
title: corpus serve becomes the OrgMe subsystem emailtodisk
status: closed
adrs: [ADR-2026-12-13-r22]
skills: [r-plan, r-security, r-privacy, r-ux-ui-design, r-api-design, r-observability, r-performance]
roadmap: [W-65]
proposals: []
---

# corpus serve becomes the OrgMe subsystem emailtodisk

## Plan

The owner chose on 13 December 2026: implement health, token file, contract file, and UI package; port 8447 (rbe/orgme-contract version 4); imports stay on the Mac. [W-68](../roadmap/W-68.md) holds import jobs, and [W-25](../roadmap/W-25.md) the React pages of `/classic`.

## Develop

`serve/subsystem.py`: `GET /health` with contract 4, the token of `ORGME_TOKEN_FILE`, the folder of `ORGME_SUBSYSTEM_DIR`. `serve/tls.py` writes the certificate pair. `shared/openapi.json` has 51 operations and `make contract-check`. The root `package.json` exports `./ui`. Tests name [ADR-2026-12-13-r22](../adr/ADR-2026-12-13-r22.md).

## Review

`TOOLS=host make gates` passed on the merge with main (d5b3be5): 6188 Python tests, 80 UI tests. Not run: `make build`, and the pages in a browser. Open: contrast of the group colours.

## Release

The merge of the branch `claude/project-thread-w3j0p6` into `main` ships this slice.
