---
id: H-2026-12-07-conversations-dead-code
title: Remove the absence queries that only tests called
status: closed
adrs: [ADR-0007]
skills: [r-develop, r-review, r-python]
roadmap: [W-45]
proposals: []
---

# Remove the absence queries that only tests called

## Plan

`r-plan` was not invoked. The owner wrote "Continue" on 7 December 2026 after the merge of W-41. This is the sixth medium refactor of the simplify review of 6 December 2026: of the 381 lines of `analysis/conversations.py`, only `gap_reason` and `period_over` had a caller in `src/`.

## Develop

`gap_reason` and its two reasons moved to `index/thread_gaps.py`; `period_over` moved to `index/dates.py`. `index/build.py` and `index/query.py` import them there. `analysis/conversations.py` and `tests/test_conversations.py` are deleted. `tests/test_thread_gaps.py` keeps the order of the two reasons and the 11 period cases, plus 3 unreadable dates. `tests/test_time_frame_analysis.py` lost two assertions on the order of `build_conversations`; `tests/test_review.py` lost its reader row. The live absence query is `query._obligations_in_scope`, unchanged. Language skill: r-python. `r-review` runs the gates.

## Review

`make gates TOOLS=host` passed on 7 December 2026: editorconfig, format, lint, test (6029 passed, 31 skipped, 4 xfailed), integration, and coverage. No gate was skipped. The suite has 23 fewer tests than on main: 38 left with `tests/test_conversations.py`, 15 came with `tests/test_thread_gaps.py`. python: the change follows r-python. No finding.

## Release

Not invoked yet.
