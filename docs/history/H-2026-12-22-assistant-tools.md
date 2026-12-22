---
id: H-2026-12-22-assistant-tools
title: The OrgMe assistant reads the archive and changes notes, corrections, people, and groups
status: started
adrs: [ADR-0001, ADR-2026-12-22-z3g]
skills: [r-plan, r-develop, r-review, r-record, r-python, r-security, r-privacy, r-api-design, r-observability, r-performance, r-ux-ui-design]
roadmap: []
proposals: []
---

# The OrgMe assistant reads the archive and changes notes, corrections, people, and groups

## Plan

The emailtodisk part of [W-39](../roadmap/W-39.md) of `rbe/finanzdesk`. On 22 December 2026 the owner chose any AI provider once the switch in OrgMe is on, tools that read, write notes, and correct, and no dialog before a change.

## Develop

python: the language skill. `GET /tools` lists 20 tools, and `/api/assistant` answers them. Version 0.8.0. The check of `rbe/orgme-contract` `v0.9.0` passed; `ui/` keeps the pin `v0.7.0`, because its type check refuses `contract.ts` of `v0.9.0`.

## Review

`make gates TOOLS=host` passed. `r-security-check` and `r-reviewer` found 14 faults, and all are fixed. privacy, api-design, observability, performance: checked. ux-ui-design: no screen. The code of OrgMe called a running `corpus serve`. The image build, a real archive, and a real model did not run.

## Release

The owner merges the pull request and tests on the Mac.
