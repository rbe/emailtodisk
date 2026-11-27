---
id: H-2026-11-27-fix-ignore-below-groups
title: corpus people --ignore-below removes the moved person from each group
status: closed
adrs: [ADR-0016]
skills: [r-develop, r-review, r-release, r-python, corpus-pipeline, r-security, r-privacy, r-ux-ui-design, r-api-design, r-observability, r-performance]
roadmap: [W-32]
proposals: [P-10]
---

# corpus people --ignore-below removes the moved person from each group

## Plan

`r-plan` was not invoked: W-32 is a defect with a known expected behaviour. The owner chose to fix it as a defect row on 27 November 2026. Defect: `corpus people --ignore-below N` moved a person out of `people` in `people.json` and left the person in each group. The browser path calls `follow_people` of `index/people_groups.py`; the command-line path did not.

## Develop

`run_people` of `index/people_draft.py` passes the document before and after `ignore_below` to `follow_people`, then writes the file. `people_groups` imports `people_draft`, so the import of `follow_people` stands inside `run_people`. One sentence in [ADR-0016](../adr/ADR-0016.md). The last fact of [P-10](../proposals/P-10.md), which named this limit, is deleted. The row W-32 was opened and closed in this change.

## Review

Six gates passed. The new test in `tests/test_people_draft.py` failed before the change. Check skills: privacy, the change removes a name from a list and writes no new data. Not run: host targets.

## Release

Ships with the merge of the pull request by the owner.
