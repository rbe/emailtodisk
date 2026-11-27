---
id: H-2026-11-27-close-stem-change-forms
title: A word form whose stem changes is found
status: closed
adrs: [ADR-0008]
skills: [r-develop, r-review, r-release, r-python, emailtodisk-develop, r-security, r-privacy, r-ux-ui-design, r-api-design, r-observability, r-performance]
roadmap: [W-2]
proposals: []
---

# A word form whose stem changes is found

## Plan

`r-plan` was not invoked: W-2 is a defect row. The behaviour it asks for was already built by `query --forms` (old feature 43, module 5); the row was written before that.

## Develop

No code changed. A test shows that `--text Haus` finds "Häuser" with no file, because the index folds "ä" to "a", and that "gezahlt" for "zahlen" is found only with `--forms` and `search.word_forms`. One sentence in [ADR-0008](../adr/ADR-0008.md). Declined: a bundled German dictionary, as [ADR-0008](../adr/ADR-0008.md) already says.

## Review

Six gates passed. Check skills: no finding. Not run: host targets.

## Release

Ships with the merge of the pull request by the owner.
