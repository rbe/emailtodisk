---
id: H-2026-12-07-query-expansions
title: One description per expansion of query --text
status: closed
adrs: [ADR-0008]
skills: [r-develop, r-review, r-python]
roadmap: [W-42]
proposals: []
---

# One description per expansion of query --text

## Plan

`r-plan` was not invoked. The owner wrote "Continue" on 7 December 2026 after the merge of W-41. That starts the medium refactors of the simplify review of 6 December 2026, in the order of the report. This is the first one: synonyms and word forms in `index/query.py`.

## Develop

`index/query.py` describes `--synonyms` and `--forms` each once, as an `_Expansion` in `_EXPANSIONS`. Search, shown passages, the units found only by an expansion, the counts, the text lines and the JSON keys run over that tuple. `UnitHit.found_only_by`, `QueryResult.expansions` and `_TextRows.expanded` replace the field pairs. The text and the JSON output keep their words and keys. Two tests read the count through `result.expansions`. Language skill: r-python. `r-review` runs the gates.

## Review

`make gates TOOLS=host` passed on 7 December 2026: editorconfig, format, lint, test (6052 passed, 31 skipped, 4 xfailed), integration, and coverage. No gate was skipped. python: the change follows r-python. No finding. Left alone: `PassageHit.by_synonym`, `by_form`, `synonyms` and `forms` in `index/passage_hits.py`, and `synonym_hits` and `form_hits`.

## Release

Not invoked yet.
