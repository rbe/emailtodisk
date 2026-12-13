---
id: H-2026-12-13-find-unit-dir
title: A write request finds its unit without listing every unit folder
status: closed
adrs: [ADR-0007, ADR-0009]
skills: [r-develop, r-review, r-python, r-security, r-privacy, r-ux-ui-design, r-api-design, r-observability, r-performance]
roadmap: [W-64]
proposals: []
---

# A write request finds its unit without listing every unit folder

## Plan

`r-plan` was not invoked: row W-64 already named the cheaper form, and the owner asked to build it on 13 December 2026.

## Develop

`find_unit_dir` in `archive/annotations.py` no longer lists every unit folder first. An archive-relative path is checked as one folder by the rule `iter_unit_dirs` walks by: no hidden part, only the last part carries `_`, and it is a folder. A bare folder name is looked up in `units.path` of the index by the new `index/unit_paths.py`. The folders are listed as before when the index is missing, has another version, lists no such unit, lists more than one, or lists a path that is no longer a unit folder. One case changed: if the index lists exactly one unit of a name and a second unit of that name was written after the build, the indexed one is returned instead of the refusal "names 2 units". Three tests in `tests/test_annotations.py` cover the path, the index lookup, and the fallbacks; the first two failed on the old code. Measured with `build/measure_find.py` on a `gate_archive` archive of 10,251 units on 13 December 2026: by folder name 547 ms to 7.3 ms per call, by path 480 ms to 0.06 ms per call. Language skill: r-python. `r-review` runs the gates.

## Review

security: no new listener and no new input; a path with a hidden part or `..` is refused before the disk is read, and the index is opened read-only. privacy: no new stored data. ux-ui-design: no screen changed. api-design: no route changed; the same refusals keep their texts. observability: no new output. performance: the numbers are in the Develop section. `make gates TOOLS=host` passed on 13 December 2026: editorconfig, format, lint, test (6143 passed, 31 skipped, 4 xfailed; 76 UI tests passed), integration, and coverage. No gate was skipped. No finding.

## Release

Not invoked yet.
