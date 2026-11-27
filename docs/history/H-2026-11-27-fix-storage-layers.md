---
id: H-2026-11-27-fix-storage-layers
title: archive/storage.py loads no layer above it
status: closed
adrs: [ADR-0003]
skills: [r-develop, r-review, r-release, r-python, emailtodisk-develop, r-security, r-privacy, r-ux-ui-design, r-api-design, r-observability, r-performance]
roadmap: [W-3]
proposals: []
---

# archive/storage.py loads no layer above it

## Plan

`r-plan` was not invoked: W-3 is a defect with a known expected behaviour. Only `convert.registry` was still imported; no `analysis` import was left.

## Develop

`suffixes` is now a required argument of the four `find_*` and `get_unconverted_or_failed_attachments` methods and of `load_history`. `cli.run_stats` passes `default_registry().suffixes()`; `convert/driver.py` passed them already. Tests pass `SUFFIXES`. One sentence in [ADR-0003](../adr/ADR-0003.md); the banner of `docs/AUDIT-2026-08-22.md` closes L9.

## Review

Six gates passed. The new AST test failed before the change. No behaviour changed. Check skills: no finding. Not run: host targets.

## Release

Ships with the merge of the pull request by the owner.
