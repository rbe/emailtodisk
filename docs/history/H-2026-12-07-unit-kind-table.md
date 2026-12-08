---
id: H-2026-12-07-unit-kind-table
title: One table of traits per unit kind
status: closed
adrs: [ADR-0005, ADR-0003]
skills: [r-develop, r-review, r-python]
roadmap: [W-54]
proposals: [P-11]
---

# One table of traits per unit kind

## Plan

[P-11](../proposals/P-11.md) planned the row; the owner asked on 7 December 2026 to build W-54 to [W-58](../ROADMAP.md#w-58). Built on the branch of W-53.

## Develop

`archive/unit_kinds.py` holds `KindTraits` and `KIND_TRAITS`, one row for each `UnitKind`: `quotes_history`, `html_body`, `speaks`, `whole_files`, `body_is_own_source`. `FILE_KINDS` is computed from it and left `archive/units.py`. `traits_of` replaces 11 comparisons in `index/passage_rows.py`, `index/record_roles.py`, `index/passage_copies.py`, `index/raw_inputs.py`, `analysis/quoted_readings.py`, `archive/nest_sources.py` and `archive/leftovers.py`. 22 comparisons stay: filters of one kind and dispatch to the reader of a kind. `_source` and `source_label` stay apart, because they fill two index columns. Language skill: r-python.

## Review

`make gates TOOLS=host` passed on 7 December 2026: editorconfig, format, lint, test (6054 passed, 31 skipped, 4 xfailed), integration, and coverage. No gate was skipped. No existing test changed; `tests/test_unit_kinds.py` is new. python: follows r-python. security, privacy, observability, ux-ui: no change. performance: one dictionary lookup per comparison. api-design: not HTTP; `archive.unit_kinds` exports `KindTraits`, `KIND_TRAITS`, `FILE_KINDS`, `traits_of`. No finding.

## Release

Not invoked yet.
