---
id: H-2026-12-28-given-transcript-replaces
title: A transcript that arrives later replaces what the engine heard
status: open
adrs: [ADR-0006, ADR-2026-12-18-65v]
skills: [corpus-pipeline, r-develop, r-python, r-record, r-review]
roadmap: [W-2026-12-27-h58]
proposals: []
---

# A transcript that arrives later replaces what the engine heard

## Plan

`r-plan` was not invoked: row [W-2026-12-27-h58](../roadmap/W-2026-12-27-h58.md) stated two choices, and on 2026-12-28 the owner chose that the given transcript replaces the transcript of the engine, unless a person edited that one.

## Develop

python: the language skill. A new test first showed the fault: a video is sent, `convert` transcribes it, the same video is sent again with its transcript, and the next `convert` skipped the recording, so the unit still held what the engine heard. `_given_transcript_changed` of `convert/driver.py` now answers yes for a sidecar that an engine wrote and that no person edited. `convert` then writes the given transcript, and the manifest row names no engine. `--force --keep-transcripts` lets a given transcript through and still passes over each other recording that has a sidecar. A second test proves that a text of the engine that a person edited stays.

The stored analysis of such a unit is older than its new text. `corpus summarize --redo-changed-sources` analyses it again.

## Review

`make gates TOOLS=host` passed on 2026-12-28: editorconfig, format, lint, test, integration and coverage. security: no listener, no input and no command changes. privacy: no new data is stored; the text of the engine is replaced, not kept beside. performance: one read of the manifest row that the function read before. api-design, ux-ui-design: no route and no page changed. observability: `convert` counts the recording as converted. Not run: a real speech engine and a real hand-over from reelbox; the engine of the tests is a stand-in.
