---
id: H-2026-12-13-people-queue-page
title: The queue of names becomes a React page
status: closed
adrs: [ADR-0008, ADR-0014, ADR-2026-12-13-r22]
skills: [r-develop, r-node, r-python, r-review]
roadmap: []
proposals: []
---

# The queue of names becomes a React page

## Plan

Sixth slice of [W-25](../roadmap/W-25.md) after [P-10](../proposals/P-10.md). The owner said on 13 December 2026 to continue the UI work until done. The Queue of `/classic` becomes the page `/queue`: one card for each name still to sort, with Keep, two different people, Ignore, collectives, Merge, and Re-analyze. It writes `people.json`, the redo list, and the index, and needs no model, so it is also a route of the UI package.

## Develop

A Sonnet agent wrote `ui/src/queue/`: card, chips, evidence, Keep, two different people, Ignore, collectives, Merge, keys, undo, Re-analyze, Ignore below, and Rebuild index. Jobs run only on a click. Counts are fields of the server.

## Review

`TOOLS=host make gates` passed: 6196 Python tests, 355 UI tests. Not run: the page in a browser.

## Release

The merge of the branch `queue-page` into `main` ships this slice.
