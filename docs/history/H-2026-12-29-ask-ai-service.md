---
id: H-2026-12-29-ask-ai-service
title: corpus asks the AI service of OrgMe for each model call
status: closed
adrs: [ADR-0001, ADR-0011, ADR-0013, ADR-0019]
skills: [r-record, r-develop, r-python, r-shell, r-review]
roadmap: []
proposals: []
---

# corpus asks the AI service of OrgMe for each model call

## Plan

Slice 4 of the plan "A shared service for settings and AI" of `rbe/finanzdesk`. The owner started it on 2026-12-29.

## Develop

python, shell: the language skills. `corpus` has no provider, model, address, or key. The gate reads `external`. `--remote` takes no value. `make run`, `make corpus`, and the launcher start the service in the pod. Version 0.11.0.

## Review

`make gates TOOLS=host` passed. Two review agents named 10 findings; all are fixed. security: one https opener on loopback. privacy: a cloud AI needs the switch and `--remote`. api-design: no route changed. performance: one short status request for each question. ux-ui-design: no page changed. observability: `budget` names the model. regression: none, this change fixes no fault. Not run: the real image, a Mac, a real model, a real cloud AI.

## Release

The owner merges after `rbe/orgme-ai` 0.4.0.
