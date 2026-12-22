---
id: H-2026-12-22-container-summaries
title: The container summarizes with the model server of the machine that runs it
status: started
adrs: [ADR-0001, ADR-0013, ADR-0019, ADR-2026-12-22-yzx]
skills: [r-develop, r-review, r-record, r-python, r-node, r-shell]
roadmap: [W-18]
proposals: []
---

# The container summarizes with the model server of the machine that runs it

## Plan

`r-plan` was not invoked. The owner chose on 22 December 2026 that the summaries follow the import in a second pull request.

## Develop

`llm/podman_host.py` decides that `host.containers.internal` is this machine. The import on the page summarizes in the container. `test-model` and `test-relations` run in Podman. Version 0.8.0.

## Review

Not invoked yet.

## Release

Not invoked yet.
