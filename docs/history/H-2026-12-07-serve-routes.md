---
id: H-2026-12-07-serve-routes
title: The workshop routes as one table
status: closed
adrs: [ADR-0009]
skills: [r-develop, r-review, r-python, r-api-design]
roadmap: [W-44]
proposals: []
---

# The workshop routes as one table

## Plan

`r-plan` was not invoked. The owner wrote "Continue" on 7 December 2026 after the merge of W-41. This is the fourth medium refactor of the simplify review of 6 December 2026: `_route` in `serve/http.py` was a 152-line `if` chain, and 10 routes repeated the 4 lines that read the JSON body.

## Develop

`_ROUTES` holds one `_Route` per route: method, exact paths or prefixes, handler, and whether it reads the JSON body. `_route` tries them in order, reads the body once for a route that needs it, and answers 404 when none matches. The order is the order of the old chain. A script sent 294 requests (3 methods, 33 paths, 3 bodies) to the old and the new `dispatch`: same status and body for each. One test pins a line of `serve/http.py`; it moved from 434 to 435. Language skill: r-python. `r-review` runs the gates.

## Review

`make gates TOOLS=host` passed on 7 December 2026: editorconfig, format, lint, test (6052 passed, 31 skipped, 4 xfailed), integration, and coverage. No gate was skipped. python: the change follows r-python. api-design: no route, body or status code changed. security: the gate, the size cap and the write lock run before `_route`, as before. No finding.

## Release

Not invoked yet.
