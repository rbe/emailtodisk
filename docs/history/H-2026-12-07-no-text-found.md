---
id: H-2026-12-07-no-text-found
title: Count an attachment with no text apart, and do not read it again
status: started
adrs: [ADR-0006]
skills: [r-develop, r-review, r-python, corpus-pipeline]
roadmap: [W-52]
proposals: []
---

# Count an attachment with no text apart, and do not read it again

## Plan

`r-plan` was not invoked. The owner agreed on 7 December 2026 to the proposal: "no text found" is its own line in the statistics, like "Not A Document", and a plain `convert` does not read such a file again. The owner's `corpus stats --verbose` showed 657 files with "OCR executed but no readable text was detected" and 13 with "no speech detected". Scope: the reasons that say a readable file holds no text or no speech. A file that cannot be read stays failed, such as the 3 images with "OCR Error: cannot identify image file".

## Develop

`archive/provenance.py` holds the five reasons that say a file holds no text or no speech (`NOTHING_FOUND_REASONS`) and the status `nothing_found`. The image, PDF, plain text and audio converters give those constants. The manifest row stays `failed`, now with `used_ocr`. `run_extraction` passes over a file whose row has such a reason unless `--force` is set, and `--retry-failed` leaves it out. `ConversionHistory.nothing_found`, `ArchiveStorage.load_history` and `print_stats_summary` count it on the line "No Text Found", by suffix and by extractor, and `--verbose` lists each file. The Redo of the workshop says "No text found in". The console line of a fresh attempt keeps its "❌" form. The 3 images with "OCR Error: cannot identify image file" stay failed. New tests in `tests/test_nothing_found.py` import names that the old code lacks, so they fail on it. Three tests changed their expected counts: an empty `.txt` and a video with no sound track are no longer failures. [ADR-0006](../adr/ADR-0006.md), the README and the glossary name the outcome. Language skill: r-python. `r-review` runs the gates.

## Review

The branch is built on the branch of W-51 (pull request 60), which splits `run_extraction` into named steps, so the two changes do not collide in `convert/driver.py`. `make gates TOOLS=host` passed on 7 December 2026: editorconfig, format, lint, test (6046 passed, 31 skipped, 4 xfailed), integration, and coverage. No gate was skipped. One test changed its expected line number: `serve/http.py` gained an import, so its one bare `build_index` call moved down by one line, to line 420 after the merge of `main`. python: the change follows r-python. security: no listener, no secret, no new command. privacy: the verbose list names files inside the archive, as the failed list does. performance: a plain run reads one manifest per attachment without a sidecar, and runs no OCR and no transcriber on a file with no text. observability: the statistics and the Redo name the outcome and its reason. No finding.

## Release

Not invoked yet.
