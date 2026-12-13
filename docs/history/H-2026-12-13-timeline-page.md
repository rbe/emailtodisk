---
id: H-2026-12-13-timeline-page
title: The timeline becomes a React page
status: closed
adrs: [ADR-0014, ADR-2026-12-13-r22]
skills: [r-plan, r-develop, r-node, r-python, r-review]
roadmap: []
proposals: []
---

# The timeline becomes a React page

## Plan

First slice of [W-25](../roadmap/W-25.md) after [P-10](../proposals/P-10.md). The owner chose on 13 December 2026 the timeline as `/classic` has it; person filters and groups stay in [W-25](../roadmap/W-25.md).

## Develop

A Sonnet agent wrote `ui/src/timeline/`: months, centred record, edges, notes, and Correct and Hide through `/api/correct`. `/timeline` is in `APP_PAGES`, and the UI package has the route `timeline`. `/classic/query?unit=` opens a unit. A hidden record leaves the timeline, so Restore stays on the unit view.

## Review

`TOOLS=host make gates` passed: 6190 Python tests, 102 UI tests. `vite build` passed. Not run: the page in a browser. Open: the owner reads the German texts.

## Release

The merge of the branch `claude/project-thread-w3j0p6` into `main` ships this slice.
