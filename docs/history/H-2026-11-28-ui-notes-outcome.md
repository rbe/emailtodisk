---
id: H-2026-11-28-ui-notes-outcome
title: The page Notes lists each note and sets its outcome
status: closed
adrs: [ADR-0009, ADR-0014]
skills: [r-plan, r-develop, r-review, r-release, r-record, r-python, r-node, r-security, r-privacy, r-ux-ui-design, r-api-design, r-observability, r-performance, corpus-pipeline]
roadmap: [W-28]
proposals: [P-10]
---

# The page Notes lists each note and sets its outcome

## Plan

The owner chose on 28 November 2026: the server builds the index once, when the operator presses a button, and the page shows all notes with a filter. Declined: an index build after each outcome, because one build reads the whole archive.

## Develop

`index/notes_view.py`, `serve/notes.py`, routes `GET /api/notes` and `POST /api/notes/outcome`, the page Notes at `/notes`. The index names the notes, and `annotations.json` gives the outcome. [ADR-0009](../adr/ADR-0009.md) holds the rules. The agent wrote the page before its Vitest tests.

## Review

Six gates passed: 6,207 pytest and 61 Vitest tests. Diff coverage: Python 98%, page 97%. Check skills: no finding. `GET /api/notes` took 0.012 s on 116 generated units with 3 notes. Not run: host targets.

## Release

Ships with the merge of the pull request by the owner.
