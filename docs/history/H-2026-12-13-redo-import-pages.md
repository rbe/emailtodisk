---
id: H-2026-12-13-redo-import-pages
title: Redo and Import become React pages
status: closed
adrs: [ADR-0014, ADR-2026-12-13-r22]
skills: [r-develop, r-node, r-python, r-review]
roadmap: []
proposals: []
---

# Redo and Import become React pages

## Plan

Fourth slice of [W-25](../roadmap/W-25.md) after [P-10](../proposals/P-10.md). The owner said on 13 December 2026 to continue the UI work until done. Import stays on the origin of `corpus serve` (owner, 13 December 2026). Redo stays there too, because Convert and Summarize need the local model and OCR, which the image in the OrgMe pod lacks.

## Develop

A Sonnet agent wrote `ui/src/redo/` and `ui/src/import/`. Convert, Summarize, Rebuild index, and each import run only on a click. `/redo` and `/import` are in `APP_PAGES` and in the app, not in the UI package; a test proves it. Re-analyze on the unit page links to `/redo`.

## Review

`TOOLS=host make gates` passed: 6194 Python tests, 256 UI tests. Not run: the pages in a browser.

## Release

The merge of the branch `claude/project-thread-w3j0p6` into `main` ships this slice.
