---
id: H-2026-12-07-time-display
title: One rule for a time shown to a reader
status: closed
adrs: [ADR-0012]
skills: [r-develop, r-review, r-python]
roadmap: [W-47]
proposals: []
---

# One rule for a time shown to a reader

## Plan

`r-plan` was not invoked. The owner wrote "Continue" on 7 December 2026 after the merge of W-41. That starts the medium refactors of the simplify review of 6 December 2026, in the order of the report. This is the seventh one: three functions each wrote the declared zone's clock and "(sent … offset)".

## Develop

`time_frame.shown` in `archive/time_frame.py` takes a `precision` argument: "second" (the default), "minute" or "day". A day is the day in the declared zone, without the source's clock. `_clock` in `analysis/render.py` and `said_at_shown` in `index/query.py` call it, and their own format tables `_CLOCKS` and `_PRECISION_FORMATS` are gone. `said_at_shown` keeps its own rule for a day: the stored day, not converted. A comparison script ran old and new code on 17 stamps, 4 zones and 5 precisions (5780 `said_at_shown` cases): all results were the same. Two new tests in `tests/test_time_frame.py` fail on the old code. Language skill: r-python. `r-review` runs the gates.

## Review

See the pull request.

## Release

Not invoked yet.
