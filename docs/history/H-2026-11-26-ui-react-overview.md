---
id: H-2026-11-26-ui-react-overview
title: React base and the page Overview
status: closed
adrs: [ADR-0009, ADR-0013, ADR-0014]
skills: [r-plan, r-develop, r-review, r-release, r-python, r-node, r-shell, r-security, r-privacy, r-ux-ui-design, r-api-design, r-observability, r-performance, emailtodisk-develop]
roadmap: [W-11]
proposals: [P-6]
---

# React base and the page Overview

## Plan

The owner chose on 26 November 2026: view by view, old UI at `/classic`, German and English, no built files in Git, `make test` runs both parts. The server counts, the page shows.

## Develop

`GET /api/overview`, `index/overview.py`, the React page in `ui/`, `/classic`, Node commands in the Makefile, skill `r-node`. [ADR-0014](../adr/ADR-0014.md) is new. Rest of the rework: [W-23](../ROADMAP.md#w-23), [W-24](../ROADMAP.md#w-24), [W-25](../ROADMAP.md#w-25), [P-9](../proposals/P-9.md).

## Review

Six gates passed: 6,143 pytest and 22 Vitest tests. Diff coverage: Python 100%, page 98%. Check skills: no finding. Not run: host targets, `make setup`. `GET /api/overview` took 0.01 s on 696 generated units.

## Release

Ships with the merge of the pull request by the owner.
