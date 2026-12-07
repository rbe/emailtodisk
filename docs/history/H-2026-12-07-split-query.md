---
id: H-2026-12-07-split-query
title: index/query.py split by job
status: closed
adrs: [ADR-0008]
skills: [r-develop, r-review, r-python]
roadmap: [W-48]
proposals: []
---

# index/query.py split by job

## Plan

`r-plan` was not invoked. The owner wrote "Continue" on 7 December 2026 after the merge of W-41. That starts the medium refactors of the simplify review of 6 December 2026, in the order of the report. Refactor 5 splits large modules and functions in four pull requests. This is the first: `index/query.py` had 4,213 lines and mixed search, text output, JSON output, the list of unresolved people, and argument handling.

## Develop

A Sonnet agent moved the code, and the orchestrator checked it. `index/query.py` keeps the search and its result types (2,880 lines). New modules: `query_spec.py` (`QuerySpec`, its field facts, `spec_from_args`, `date_refusal`, `combination_refusal`; 282 lines), `query_text.py` (`render_text`; 489), `query_json.py` (`render_json`; 285), `unresolved_people.py` (131) and `query_command.py` (`open_index`, `index_unavailable`, `run_query`; 239). Imports point one way: `query_spec`, then `query`, then the output modules, then `query_command`. No module re-exports a moved name, so the importers in `src/` and `tests/` import from the new home. `tests/test_query_date_refusal.py` patches `search` on `query_command`, where `run_query` looks it up. A comparison script found the source of all 148 top-level names of the old `query.py` identical in their new modules. The glossary row "query" points to `query_spec.py`. Language skill: r-python. `r-review` runs the gates.

## Review

See the pull request.

## Release

Not invoked yet.
