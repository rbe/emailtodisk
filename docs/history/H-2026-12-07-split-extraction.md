---
id: H-2026-12-07-split-extraction
title: run_extraction split into named steps
status: closed
adrs: []
skills: [r-develop, r-review, r-python]
roadmap: [W-51]
proposals: []
---

# run_extraction split into named steps

## Plan

`r-plan` was not invoked. The owner wrote "Continue" on 7 December 2026 after the merge of W-41. That starts the medium refactors of the simplify review of 6 December 2026. Refactor 5 splits large modules and functions in four pull requests. This is the fourth: `run_extraction` in `convert/driver.py` had about 400 lines.

## Develop

`run_extraction` in `convert/driver.py` now calls named steps and has about 65 lines of body, down from about 400. The helpers `_restrict_to_only_suffixes`, `_select_targets`, and `_start_history` narrow the formats, choose the files, and open the history. `_convert_all` runs the pool or the single thread and returns the outcomes and whether a stop cut the run short. `_extract_or_pass_over` decides for one file whether to convert it or pass over it, and `_acknowledge_stop` clears the stop request. `_record_outcomes` walks the outcomes and uses `_conversion_record`, `_sidecar_row_for_success_or_skip`, `_sidecar_row_for_failure`, and `_previous_row` to build the history records and manifest rows. `_count_outcomes` sets the three counts from the records, and `_print_follow_up_notices` prints the two closing notices. Every printed message, its order, and every early return stayed as before. The format and lint checks passed, the 111 tests of the callers passed, and the full suite gave 6038 passed, 31 skipped, 4 xfailed. No test was touched.

## Review

See the pull request.

## Release

Not invoked yet.
