---
id: H-2026-12-07-no-text-found
title: Count an attachment with no text apart, and do not read it again
status: closed
adrs: [ADR-0006]
skills: [r-develop, r-review, r-python, corpus-pipeline]
roadmap: [W-52]
proposals: []
---

# Count an attachment with no text apart, and do not read it again

## Plan

`r-plan` was not invoked. The owner agreed on 7 December 2026: "No Text Found" is its own statistics line, and a plain `convert` does not read such a file again. The owner's archive held 657 files without text and 13 recordings without speech.

## Develop

`archive/provenance.py` holds the five reasons (`NOTHING_FOUND_REASONS`). The manifest row stays `failed`. A plain `convert` and `--retry-failed` pass over such a file, and `--force` reads it again. `stats`, `--verbose` and the workshop Redo name the outcome. A file that cannot be read stays failed. [ADR-0006](../adr/ADR-0006.md), README and glossary were updated.

## Review

`make gates TOOLS=host` passed after `main` was merged in: 6046 passed, 31 skipped, 4 xfailed, and 76 UI tests. No gate was skipped. No finding.

## Release

Pull request 61 was merged on 7 December 2026 before the close. This change closes the row afterwards.
