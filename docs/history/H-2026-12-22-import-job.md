---
id: H-2026-12-22-import-job
title: The import of corpus serve as a job with progress
status: started
adrs: [ADR-2026-12-22-yzx]
skills: [r-plan, r-develop, r-review, r-record, r-python, r-node, r-security, r-privacy, r-ux-ui-design, r-api-design, r-observability, r-performance]
roadmap: [W-68]
proposals: []
---

# The import of corpus serve as a job with progress

## Plan

Imports stay on the Mac (owner, 13 December 2026), so the job runs in `corpus serve` there and the image refuses it. The boundary: `serve/import_jobs.py` owns the state, and the pipeline reports through `RunWatch`.

## Develop

[ADR-2026-12-22-yzx](../adr/ADR-2026-12-22-yzx.md) is new. The page Import shows the step, the bar, and a Stop button. Version 0.6.0.

## Review

`make gates TOOLS=host`: see the stamp of the branch. Eight review findings are fixed, such as a stop from the terminal that let `summarize` run, and a page that lost the import after one failed answer. security: token, Origin, and size cap hold. privacy: no message of an unexpected error leaves the job. api: rule 4 holds. ux: German and English, status region. Not run: the image build, because the session has no Podman; a real mailbox and the local model.

## Release

Not invoked yet.
