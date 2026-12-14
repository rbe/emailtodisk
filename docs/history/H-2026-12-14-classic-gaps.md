---
id: H-2026-12-14-classic-gaps
title: The React pages do what /classic still did alone
status: closed
adrs: [ADR-0014]
skills: [r-develop, r-node, r-review]
roadmap: []
proposals: []
---

# The React pages do what /classic still did alone

## Plan

Slice of [W-25](../roadmap/W-25.md). The owner asked on 14 December 2026 to fill the gaps to `/classic` and to keep it. A review of both found: the notice that `people.json` changed after the index, `?person=` on the query, the picks of the merge panel, the help of the timeline, the queue link of Groups, and the marks of an action item.

## Develop

`StaleIndex` reads `GET /api/index/state` on each page and in the UI package, and checks again after each write. The query reads `?person=`. The merge panel picks a row by a button and merges on Enter. The timeline has a help text. Groups links to `queue`. A test proves the marks of action items.

## Review

`make gates` passed. `/classic` stays.

## Release

The merge of the branch `claude/project-thread-w3j0p6` into `main` ships this slice.
