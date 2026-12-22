---
id: H-2026-12-22-container-import
title: The container image imports and converts, with only Make and Podman on the host
status: started
adrs: [ADR-0001, ADR-0013, ADR-0019, ADR-2026-12-13-r22, ADR-2026-12-22-yzx]
skills: [r-develop, r-review, r-record, r-python, r-node, r-shell]
roadmap: []
proposals: []
---

# The container image imports and converts, with only Make and Podman on the host

## Plan

`r-plan` was not invoked. The owner wants no `uv` on the host and chose on 22 December 2026 that the container imports, on the page and by command. The summaries follow with [W-18](../roadmap/W-18.md).

## Develop

The image holds Tesseract and Poppler. `make run` takes `IMPORT_DIR`, and `make corpus` runs in the image. The page Import shows what the server can import. Version 0.7.0.

## Review

Not invoked yet.

## Release

Not invoked yet.
