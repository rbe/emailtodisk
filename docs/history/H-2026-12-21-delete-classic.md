---
id: H-2026-12-21-delete-classic
title: Delete the old browser UI at /classic
status: closed
adrs: [ADR-0009, ADR-0014, ADR-2026-12-13-r22]
skills: [r-develop, r-python, r-node, r-review]
roadmap: [W-25]
proposals: []
---

# Delete the old browser UI at /classic

## Plan

`r-plan` was not invoked: the owner chose the deletion on 21 December 2026, and W-25 names it as its last step. A React page replaces each view.

## Develop

The files under `serve/static/` are deleted, except the build output `app/`. The routes under `/classic` and `/static/` answer 404. The menu link and the tests of the old JavaScript are deleted. React tests now prove the rules that only those tests proved. The open measurement of W-25 is [W-2026-12-21-ywp](../roadmap/W-2026-12-21-ywp.md).

## Review

All six gates passed. The built page opened in a browser on an empty archive. security: fewer routes. privacy, performance: no data path changed. ux-ui-design: one menu link removed. api-design: `/api/` unchanged. observability: no message changed. No finding. The archive of the owner was not tested.

## Release

The merge of the branch `claude/project-thread-h1k67j` into `main` ships this slice.
