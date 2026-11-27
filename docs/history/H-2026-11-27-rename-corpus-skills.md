---
id: H-2026-11-27-rename-corpus-skills
title: The project skills are named after corpus, and the old audits are gone
status: closed
adrs: []
skills: [r-develop, r-review, r-release]
roadmap: [W-29, W-30, W-31]
proposals: []
---

# The project skills are named after corpus, and the old audits are gone

## Plan

`r-plan` was not invoked: the owner named the change on 27 November 2026. "Skill `emailtodisk-develop` is not a development skill, it is about the usage of `corpus` and its pipeline, tools. `bench-a-change` is a skill to measure changes in `corpus` using AI, rename to `corpus-measure` (or find a better name)."

## Develop

`emailtodisk-develop` is now `corpus-pipeline`, and `bench-a-change` is now `corpus-measure`. `CLAUDE.md`, both skills, and `reference.md` use the new names. The description of `corpus-pipeline` now says that it describes `corpus`, its pipeline, and its tools. `corpus-measure` no longer links the deleted skill `review`, and records a measurement in `docs/history/` instead of a wave entry. The history files and the dated audits keep the old names, because they record what was true on their day.

The owner also asked whether `docs/AUDIT-*.md`, `docs/artifacts.md`, `docs/backends.md`, and `docs/REFACTORING.md` are still needed. On 27 November 2026 the owner chose: delete the three audits and `REFACTORING.md`, keep `artifacts.md` and `backends.md`. [ADR-0004](../adr/ADR-0004.md) and [ADR-0011](../adr/ADR-0011.md) require those two, and the roadmap holds only open work.

The three open items of phase 3 of `REFACTORING.md` are now [W-29](../ROADMAP.md#w-29), [W-30](../ROADMAP.md#w-30), and [W-31](../ROADMAP.md#w-31). 19 comment lines in `src/` and `tests/`, 2 lines of `reference.md`, [W-16](../ROADMAP.md#w-16), [W-17](../ROADMAP.md#w-17), [ADR-0009](../adr/ADR-0009.md), [P-7](../proposals/P-7.md), [P-8](../proposals/P-8.md), and [P-10](../proposals/P-10.md) keep the label of a finding and lose the link to the deleted file. A script wrote the patch under `build/`; `git apply` applied it. `docs/README.md` names the commit `ea125e7` that still holds the four files. `CLAUDE.md` no longer has the rule about dated audits. Comments and docstrings only.

## Review

`check_docs.py` of `r-project-setup` reports no missing path, and `ids.py` of `r-record` reports no id error. `uv run pytest`: 5997 passed, 31 skipped, 4 xfailed. `uv run ruff format --check` passed. `uv run ruff check` reports 818 errors, the same number as on `main`. Not run: the `make` gates, because Podman was not installed on the cloud machine.

## Release

Ships with the merge of the pull request by the owner.
