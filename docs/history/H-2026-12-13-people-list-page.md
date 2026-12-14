---
id: H-2026-12-13-people-list-page
title: The list of people becomes a React page
status: closed
adrs: [ADR-0008, ADR-0014, ADR-2026-12-13-r22]
skills: [r-develop, r-node, r-python, r-review]
roadmap: []
proposals: []
---

# The list of people becomes a React page

## Plan

Fifth slice of [W-25](../roadmap/W-25.md) after [P-10](../proposals/P-10.md). The owner said on 13 December 2026 to continue the UI work until done. The List of `/classic` becomes the page `/people`: the directory of `people.json` and the editor of one person. It writes only `people.json`, so it is also a route of the UI package.

## Develop

A Sonnet agent wrote `ui/src/people/`: directory, search, editor, identities, merge panel, and undo. Counts are the fields of the server; classic counted rows in the browser. Statuses come from `/api/lookups`. The hooks take the Queue actions too.

## Review

`TOOLS=host make gates` passed: 6195 Python tests, 290 UI tests. Not run: the page in a browser.

## Release

The merge of the branch `claude/project-thread-w3j0p6` into `main` ships this slice.
