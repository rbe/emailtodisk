---
id: H-2026-12-13-partial-reindex
title: A correction or a people change in the browser updates the index in place
status: closed
adrs: [ADR-0008, ADR-0009]
skills: [r-plan, r-develop, r-review, r-python, r-security, r-privacy, r-ux-ui-design, r-api-design, r-observability, r-performance]
roadmap: [W-62]
proposals: []
---

# A correction or a people change in the browser updates the index in place

## Plan

Row W-62 asked how a correction or a people change can update the index without a whole build. The agent read in the code that a correction changes the records of one unit, and that a people change (`people.json`) changes no unit row but how names resolve in every unit. On 13 December 2026 the owner chose from three options: rewrite in the request (chosen), rebuild in the background, or mark the index stale. Boundary: the new module `index/refresh.py` owns the update in place. `index/build.py` exports the steps it reuses: `UnitBuild`, `index_unit`, and `derive_across_units`. `serve/http.py` calls the refresh and rebuilds the whole index when the refresh returns False. No screen changes. security: no new route and no new input. privacy: no new stored data. ux-ui-design: the correction note of `serve/corrections.py` says "The index is updated." api-design: `POST /api/correct` and the people routes keep their bodies and status codes. observability: no new message. performance: measured below.

## Develop

`build_index` now runs the body of its unit loop as `index_unit` and its steps across units as `derive_across_units`; a full build writes the same rows as before. `refresh_unit_records` deletes the rows of one unit, keeps its id, clears what the steps across units derived, writes the unit again with `index_unit`, and runs `derive_across_units`. It keeps the unit's passages and their full-text rows, because a contentless full-text row cannot be deleted without its text. `write_unit` in `index/passage_rows.py` compares the new passages with the kept ones and raises `PassagesChanged` when one differs; the refresh then writes nothing and the server rebuilds. `refresh_people` clears and derives only the rows across units. `resolve_people` in `index/people.py` reads participants and actors in unit order, so a person gets the same id in a refresh as in a full build. Five tests in `tests/test_index_refresh.py` cover this; they import `index.refresh`, so they fail on the old code. The line pin in `tests/test_m9_review_actors_and_rebuilds.py` moved to 436. Language skill: r-python. `r-review` runs the gates.

## Review

On a `gate_archive` archive of 488 units, the agent compared the index after each refresh with a whole build of the same archive on 13 December 2026: event hide, event amend, gist amend, action item amend and hide, withdraw, and one `people.json` merge of two addresses (people 29 to 28). Every table outside the full-text search held the same rows. A whole build with `main` and with this branch wrote the same rows in all 20 tables, except `meta.archive` and `meta.built_at`. On 10,251 units: whole build 34.0 s, correction refresh 1.29 s (mail unit) and 1.72 s (chat unit), people refresh 1.21 s. The machine was slower that day than the 19.9 s measured earlier. A participant correction could not be tested on that archive: the correction rules refuse header participants, and the test archive has no extracted participants. On 19 December 2026 a sixth test in `tests/test_index_refresh.py` hides a participant found in a document: the refresh removes the person, and the index equals a full build. `make gates TOOLS=host` passed on 13 December 2026 after the merge of `main` at `8df76f7`: editorconfig, format, lint, test (6158 passed, 31 skipped, 4 xfailed; 76 UI tests passed), integration, and coverage. No gate was skipped. No finding.

## Release

Not invoked yet.
