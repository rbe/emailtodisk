---
id: H-2026-11-28-shrink-corpus-pipeline
title: corpus-pipeline keeps only the reference, and its rules are ADRs
status: closed
adrs: [ADR-0017]
skills: [r-record, r-develop, r-review]
roadmap: [W-33]
proposals: []
---

# corpus-pipeline keeps only the reference, and its rules are ADRs

## Plan

`r-plan` was not invoked. The owner approved the verdicts of the script and skill review on 28 November 2026.

## Develop

The rules of `corpus-pipeline` are gone. 9 rules repeated [ADR-0001](../adr/ADR-0001.md), [ADR-0002](../adr/ADR-0002.md), [ADR-0004](../adr/ADR-0004.md), [ADR-0005](../adr/ADR-0005.md), [ADR-0007](../adr/ADR-0007.md), [ADR-0010](../adr/ADR-0010.md), and [ADR-0012](../adr/ADR-0012.md). 3 rules repeated RalfSkills hooks and the Agents section. The other rules are [ADR-0017](../adr/ADR-0017.md). The skill keeps its steps and `reference.md`. `scripts/fix-omlx-xgrammar.sh` had no caller and is deleted. `apm.yml` now takes RalfSkills v0.12.0. `scripts/pytest_contract.py` is deleted, and the Makefile runs `pytest_cover.py` of `r-project-report` in its place.

## Review

`TOOLS=host make gates` passed in the cloud session. Ruff found no error. pytest passed 6269 tests, skipped 31, and marked 4 as expected failures. Vitest passed 45 tests.

## Release

Ships with the merge of the pull request by the owner.
