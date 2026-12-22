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

The part of [W-39](../roadmap/W-39.md) of `rbe/finanzdesk` for emailtodisk. The owner chose on 22 December 2026: any AI provider once the switch in OrgMe is on; tools that read, write notes, and make corrections; no dialog before a change.

Boundary: `serve/assistant_tools.py` lists the tools, `serve/assistant_reads.py` reads through `index/`, and `serve/assistant_changes.py` shortens the answers of the existing changes. OrgMe calls the routes and owns the switch.

security: the token and the host check of `corpus serve` hold for each new route; a path outside the archive is refused. privacy: mail text goes to the provider that the owner chose in OrgMe. api-design: 20 tools, `GET` for reads, `POST` for changes. observability: a refusal answers `{ "error" }`. performance: at most 18,000 characters for each answer. ux-ui-design: no screen.

## Develop

python: the language skill for the Python files. `GET /tools` lists 20 tools, and `/api/assistant` answers them. Version 0.8.0. The check of `rbe/orgme-contract` `v0.9.0`, which reads rule 17, passed on `shared/openapi.json`. The pin of `ui/` stays at `v0.7.0`, because the type check of `ui/` refuses line 212 of `contract.ts` of `v0.9.0`. The tool code of OrgMe called a running `corpus serve` over HTTPS with the token, on a made-up archive: 9 calls answered as expected.

## Review

`r-security-check` and `r-reviewer` found 14 faults, and all are fixed: `read_unit` could exceed the limit and drop its records, an undo ran twice, an address made a second person, a start place of many digits answered 500, and a note took values that are no text. privacy: the owner chose the provider, no log line holds archive text. ux-ui-design: no screen. observability: each refusal says why. The image build, a real archive, and a real model did not run here.

## Release

The owner merges the pull request and tests on the Mac.
