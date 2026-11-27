---
id: H-2026-11-27-rename-corpus-skills
title: The project skills are named after corpus
status: closed
adrs: []
skills: [r-develop, r-review, r-release]
roadmap: []
proposals: []
---

# The project skills are named after corpus

## Plan

`r-plan` was not invoked: the owner named the change on 27 November 2026. "Skill `emailtodisk-develop` is not a development skill, it is about the usage of `corpus` and its pipeline, tools. `bench-a-change` is a skill to measure changes in `corpus` using AI, rename to `corpus-measure` (or find a better name)."

## Develop

`emailtodisk-develop` is now `corpus-pipeline`, and `bench-a-change` is now `corpus-measure`. `CLAUDE.md`, both skills, and `reference.md` use the new names. The description of `corpus-pipeline` now says that it describes `corpus`, its pipeline, and its tools. `corpus-measure` no longer links the deleted skill `review`, and records a measurement in `docs/history/` instead of a wave entry. The history files and the dated audits keep the old names, because they record what was true on their day.

## Review

`check_docs.py` of `r-project-setup` reports no missing path. A search for the old names outside `docs/history/` finds only `docs/AUDIT-2026-11-02.md`. No code changed, so no test ran.

## Release

Ships with the merge of the pull request by the owner.
