---
id: H-2026-11-27-fix-old-board-names
title: No line outside docs/ names a deleted board file
status: closed
adrs: [ADR-0001, ADR-0004, ADR-0012]
skills: [r-develop, r-review, r-release, r-python, r-shell, emailtodisk-develop, r-security, r-privacy, r-ux-ui-design, r-api-design, r-observability, r-performance]
roadmap: [W-21]
proposals: []
---

# No line outside docs/ names a deleted board file

## Plan

`r-plan` was not invoked: W-21 is a defect with a known expected behaviour, each line names an ADR, a roadmap row, or no file.

## Develop

156 lines in 83 files of `README.md`, `src/`, `scripts/`, and `tests/` changed. A Markdown link to an old feature, wave, or bug keeps its text and loses its target. A bare path becomes "old feature N", "old wave N", or "the old bug list". Old decisions 32 and 37 become [ADR-0012](../adr/ADR-0012.md), 11 becomes [ADR-0004](../adr/ADR-0004.md), 26 becomes [ADR-0001](../adr/ADR-0001.md), and each other one "old decision N". A script wrote a patch under `build/`; `git apply` applied it. Comments and docstrings only.

## Review

Six gates passed. A search for `features/`, `waves/`, `bugs/`, and `DECISIONS` in those four places finds nothing. Check skills: no finding. Not run: host targets.

## Release

Ships with the merge of the pull request by the owner.
