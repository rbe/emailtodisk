---
id: H-2026-11-26-ui-groups-of-people
title: Groups of people on the page Groups and the page Overview
status: closed
adrs: [ADR-0009, ADR-0014, ADR-0015]
skills: [r-plan, r-develop, r-review, r-release, r-python, r-node, r-security, r-privacy, r-ux-ui-design, r-api-design, r-observability, r-performance, emailtodisk-develop]
roadmap: [W-23]
proposals: [P-9]
---

# Groups of people on the page Groups and the page Overview

## Plan

The owner chose on 26 November 2026: key `groups` in `people.json`, controls on a React page of their own, several groups for one person, only people of `people.json`. [ADR-0015](../adr/ADR-0015.md) holds the rules.

## Develop

`index/people_groups.py`, routes under `/api/groups`, groups in `GET /api/overview`, the page Groups at `/groups`, the section Groups of the Overview. The digest of `index/freshness.py` leaves out `groups`. `corpus people --draft` keeps `groups`. Rest: [W-24](../ROADMAP.md#w-24), [W-25](../ROADMAP.md#w-25), [P-10](../proposals/P-10.md).

## Review

Six gates passed: 6,183 pytest and 45 Vitest tests. Diff coverage: Python 100%, page 98%. Check skills: no finding. Not run: host targets, `make setup`. `GET /api/overview` took 0.004 s on 116 generated units with two groups.

## Release

Ships with the merge of the pull request by the owner.
