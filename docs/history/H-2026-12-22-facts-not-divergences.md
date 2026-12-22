---
id: H-2026-12-22-facts-not-divergences
title: Allowed cases are facts, not divergences
status: closed
adrs: [ADR-0014]
skills: [r-develop, r-github-pipeline, r-review, r-record]
roadmap: []
proposals: []
---

# Allowed cases are facts, not divergences

## Plan

`r-plan` was not invoked: the owner chose this on a decision card on 2026-12-22. A case that the shared rules allow is a fact of the project.

## Develop

`docs/pipeline-rules.md` states the artifact `deps` under "This repository". The host targets stay the one divergence. [ADR-0014](../adr/ADR-0014.md) states the folder `ui/` and Vitest as rules, and its section "Divergence" is gone. No test: no behaviour changed.

## Review

`make gates` passed.

## Release

One pull request on `claude/project-thread-4ocdh8`.
