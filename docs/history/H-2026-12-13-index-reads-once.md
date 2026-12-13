---
id: H-2026-12-13-index-reads-once
title: One index build reads each unit's metadata and sidecar manifest once
status: closed
adrs: [ADR-0008, ADR-0012]
skills: [r-develop, r-review, r-python, r-security, r-privacy, r-ux-ui-design, r-api-design, r-observability, r-performance]
roadmap: [W-63]
proposals: []
---

# One index build reads each unit's metadata and sidecar manifest once

## Plan

`r-plan` was not invoked: row W-63 already named the change, and the owner asked to build it on 13 December 2026.

## Develop

`build_index` in `index/build.py` lists the unit folders once and reads each `unit_metadata.json` once, into one mapping. It passes that mapping to `conversation_members` in `analysis/attribution.py` and to `load_thread_messages` in `analysis/threads.py`, which walked the archive and parsed every file again. Both keep their old behaviour when a caller passes no mapping. `read_manifest` in `archive/provenance.py` parses each directory's `.sidecars.json` once inside the new context `manifests_read_once`, and `build_index` runs inside it; each caller still gets its own copy. Before, one build parsed each manifest about 5 times per unit (53,672 parses for 10,251 units). One change in output: a `unit_metadata.json` that cannot be read is now reported once per build instead of twice. Two tests in `tests/test_provenance.py` and one in `tests/test_index.py` cover the change; the test in `tests/test_index.py` failed on the old code. Language skill: r-python. `r-review` runs the gates.

## Review

The agent built the index of a `gate_archive` archive of 10,251 units with the old and the new code on 13 December 2026: all 24 tables outside the full-text search held the same rows, except `meta.built_at`. Three runs each: 18.9 s before, 17.8 s after on average, about 6 % less. security: no new listener and no new input. privacy: no new stored data. ux-ui-design: no screen changed. api-design: no route changed; `conversation_members` and `load_thread_messages` take an optional mapping. observability: one fewer duplicate warning. performance: the numbers are above. `make gates TOOLS=host` passed on 13 December 2026: editorconfig, format, lint, test (6143 passed, 31 skipped, 4 xfailed; 76 UI tests passed), integration, and coverage. No gate was skipped. No finding.

## Release

Not invoked yet.
