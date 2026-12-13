---
id: H-2026-12-13-unit-page
title: The unit viewer becomes a React page
status: closed
adrs: [ADR-0014, ADR-2026-12-13-r22]
skills: [r-plan, r-develop, r-node, r-python, r-review]
roadmap: []
proposals: []
---

# The unit viewer becomes a React page

## Plan

Third slice of [W-25](../roadmap/W-25.md) after [P-10](../proposals/P-10.md). The owner chose on 13 December 2026 the unit viewer. It becomes the page `/unit?path=`, not a dialog, so that a hit of the query and a record of the timeline can link to it, also inside OrgMe.

## Develop

A Sonnet agent wrote `ui/src/unit/`: header, tabs Message, Contents and Analysis, file stage, review controls, refile, and Re-analyze on a click only. `unitHref` gives the relative link `unit?path=`; query and timeline use it. `/unit` is in `APP_PAGES`; the UI package has the route `unit`.

## Review

`TOOLS=host make gates` passed: 6192 Python tests, 221 UI tests. Not run: the page in a browser.

## Release

The merge of the branch `claude/project-thread-w3j0p6` into `main` ships this slice.
