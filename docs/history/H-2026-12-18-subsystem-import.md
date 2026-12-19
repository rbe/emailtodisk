---
id: H-2026-12-18-subsystem-import
title: Import of a record from another OrgMe subsystem
status: closed
adrs: [ADR-2026-12-18-65v]
skills: [r-develop, r-review, r-record, r-python, r-security, r-privacy, r-api-design, r-observability, r-performance]
roadmap: []
proposals: []
---

# Import of a record from another OrgMe subsystem

## Plan

`r-plan` was not invoked: on 2026-12-18 the owner chose that OrgMe hands reelbox downloads to emailtodisk on a button, through rule 16 of rbe/orgme-contract.

## Develop

[ADR-2026-12-18-65v](../adr/ADR-2026-12-18-65v.md) is new: `POST /import`, `PUT /import/{id}/files/{name}` streamed to disk, `POST /import/{id}/done` files one unit. Version 0.5.0.

`ui/` pins commit 0b39016, the merge of rbe/orgme-contract#44 on its main branch. A later change moves the pin to tag `v0.7.0`.

Main named the roadmap row [W-2026-12-14-sux](../roadmap/W-2026-12-14-sux.md) in two tests of `tests/test_index.py`, and `make test-ids` refused that. They now name [ADR-0008](../adr/ADR-0008.md).

## Review

`make gates TOOLS=host` passed: 6271 pytest, 450 Vitest, contract check with rule 16. security: token, plain names, no symlink, Content-Length. privacy: no model, no network.

## Release
