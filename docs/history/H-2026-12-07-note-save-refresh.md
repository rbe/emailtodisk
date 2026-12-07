---
id: H-2026-12-07-note-save-refresh
title: A note saved in the browser rewrites its unit's note rows, not the whole index
status: closed
adrs: [ADR-0009]
skills: [r-develop, r-review, r-python, r-performance]
roadmap: [W-60]
proposals: []
---

# A note saved in the browser rewrites its unit's note rows, not the whole index

## Plan

The second efficiency item the owner chose on 7 December 2026 ("Startup and note save"). `POST /api/annotate` wrote `annotations.json` and then rebuilt the whole index inside the request. On a generated archive of 2,250 units (`tests.fixtures.gate_archive`), `corpus index` took 7.9 s. Corrections (`POST /api/correct`) also rebuild, but a correction changes records, roles, passages and relations, so it keeps the full rebuild. A note is a table of its own: nothing the build derives reads it, and a note closes an obligation through `relations.closed_by_note_sql` at query time.

## Develop

`index/build.py`: the reviewed analysis of one unit is now `reviewed_analysis` (the loop of `build_index` calls it), and `refresh_unit_notes` deletes the unit's rows of `annotations` and writes them again with `_insert_annotations`, in one SQLite transaction on the live index. It returns False and writes nothing when there is no index, the index has another `INDEX_VERSION`, or it holds no row for the unit. `serve/http.py` `_refresh_notes` then rebuilds the whole index. [ADR-0009](../adr/ADR-0009.md) states the new rule. `tests/test_m9_review_actors_and_rebuilds.py` pins a line of `serve/http.py`; the import grew, so the pin moved from 420 to 424. Language skill: r-python.

## Review

Measured with `build/time_note.py` on a copy of the 2,250-unit archive, 3 saves each through `dispatch`: before 3.6 to 4.2 s per save, after 0.09 to 0.11 s. Most of what remains is `find_unit_dir` (85 to 100 ms, measured earlier the same day). `tests/test_note_refresh.py` adds 4 tests: the rows after a save equal the rows of a full build, no index builds one, a unit the index does not hold rebuilds, and an index of another version is not written. `make gates TOOLS=host` passed on 7 December 2026: see the pull request. performance: measured as above. security: the handler holds `_WRITE_LOCK` as before. privacy, observability, ux-ui: no change. api-design: the response of `POST /api/annotate` is unchanged.

## Release

Not invoked yet.
