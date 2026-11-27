---
id: H-2026-11-27-fix-attachment-copies
title: A payment from one attachment is listed once
status: closed
adrs: [ADR-0008]
skills: [r-develop, r-review, r-release, r-python, r-node, emailtodisk-develop, r-security, r-privacy, r-ux-ui-design, r-api-design, r-observability, r-performance]
roadmap: [W-1]
proposals: []
---

# A payment from one attachment is listed once

## Plan

`r-plan` was not invoked: W-1 is a defect, and the owner chose the fix on 26 November 2026 (a digest of the attachment bytes, a higher `INDEX_VERSION`, a rebuild step). Declined, by the owner: a merge by equal quote text, because 27 of 33 repeated quotes were different payments.

## Develop

`index/attachment_copies.py` stores `documents.content_digest` (SHA-256) for each cited file and sets `statements.duplicate_of` on a later reading of the same statement of the same kind. `INDEX_VERSION` 20. Labels in `query` and `who.js`, one sentence in [ADR-0008](../adr/ADR-0008.md), step 8 of `UPDATING_ARCHIVE.md`.

## Review

Six gates passed: 5,990 pytest and 45 Vitest tests. Diff coverage 100%. Check skills: no finding. Not run: host targets, a timing on a real archive.

## Release

Ships with the merge of the pull request by the owner.
