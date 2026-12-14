---
id: H-2026-12-14-evidence-export
title: The export of evidence as a Markdown chronology
status: closed
adrs: [ADR-2026-12-14-z4w]
skills: [r-develop, r-node, r-python, r-security, r-privacy, r-api-design, r-review]
roadmap: []
proposals: []
---

# The export of evidence as a Markdown chronology

## Plan

Tenth slice of [W-25](../roadmap/W-25.md): the export of evidence, with the format that the owner chose in [P-10](../proposals/P-10.md). The agent chose the place of the file, the routes, and an own renderer of a Markdown subset, and recorded them in [ADR-2026-12-14-z4w](../adr/ADR-2026-12-14-z4w.md).

## Develop

`index/chronology.py` writes the draft, and `serve/chronologies.py` answers four routes under `/api/chronolog`. The React page `/chronology` edits a file beside a preview and exports one HTML file. `ui/src/chronology/markdown.tsx` renders the subset. A saved text has at most 500000 bytes, below the body cap of the server.

## Review

`make gates` and `make contract-check` passed. The exported file holds no `http`, `<script`, or `<link`.

## Release

The merge of the branch `evidence-export` into `main` ships this slice.
