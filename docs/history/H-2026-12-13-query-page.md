---
id: H-2026-12-13-query-page
title: The query becomes a React page
status: closed
adrs: [ADR-0014, ADR-2026-12-13-r22]
skills: [r-plan, r-develop, r-node, r-python, r-review]
roadmap: []
proposals: []
---

# The query becomes a React page

## Plan

Second slice of [W-25](../roadmap/W-25.md) after [P-10](../proposals/P-10.md). The owner chose on 13 December 2026 the query (search) page. This slice ports the form, the three grains, the results, the pager, and saved queries. A hit opens the unit on `/classic/query?unit=`; the unit viewer stays in [W-25](../roadmap/W-25.md).

## Develop

A Sonnet agent wrote `ui/src/query/`: form, grains, hits, statements, refused, coverage, pager, and saved queries. Lists come from `/api/lookups`. `/query` is in `APP_PAGES`; the UI package has the route `query`. The page computes no percentage.

## Review

`TOOLS=host make gates` passed: 6191 Python tests, 175 UI tests. Not run: the page in a browser. Open: the `?person=` link of the overview still opens `/classic/query`.

## Release

The merge of the branch `claude/project-thread-w3j0p6` into `main` ships this slice.
