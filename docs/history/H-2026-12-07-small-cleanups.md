---
id: H-2026-12-07-small-cleanups
title: Remove copies and unused code found by the simplify review
status: closed
adrs: [ADR-0004, ADR-0007, ADR-0008, ADR-0012]
skills: [r-develop, r-review, r-python]
roadmap: [W-41]
proposals: []
---

# Remove copies and unused code found by the simplify review

## Plan

`r-plan` was not invoked. The owner approved the group "small cleanups" of the simplify review of 6 December 2026 on 7 December 2026. Left out: the medium refactors, the design changes and the efficiency items of that review.

## Develop

`archive/units.py` holds `write_json_document`, `load_json_document` and `EML_FILENAME`; `archive/month_names.py` holds the month table. Each copy now calls them. Eight unused definitions are gone. `recorded_platform` is in `archive/chat_evidence.py`; `_review_value`, `_json_object` and the people loader of `serve/` stand once. `acquire/duplicates.py` uses `load_unit_metadata`, `relative_dir` and `digest_text`. Two behaviour changes: `people.json`, `disputes.json` and `queries.json` that are not UTF-8 read as unusable instead of raising, and `quote_dates` reads "Jän". `r-review` runs the gates.

## Review

`make gates TOOLS=host` passed on 7 December 2026: editorconfig, format, lint, test (6052 passed, 31 skipped, 4 xfailed), integration, and coverage. No gate was skipped. The two new tests failed on the old code. One test pins a line of `serve/http.py`; its line number moved from 440 to 434. python: the change follows r-python. security, privacy: no new listener, no new stored data. No finding.

## Release

Not invoked yet.
