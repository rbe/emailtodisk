---
id: H-2026-11-27-fix-attachment-extension
title: An attachment with no file name gets the same extension on each machine
status: closed
adrs: [ADR-0005]
skills: [r-develop, r-review, r-release, r-python, emailtodisk-develop, r-security, r-privacy, r-ux-ui-design, r-api-design, r-observability, r-performance]
roadmap: [W-19]
proposals: []
---

# An attachment with no file name gets the same extension on each machine

## Plan

`r-plan` was not invoked: W-19 is a defect with a known expected behaviour, `attachment_1.ics` on each machine.

## Develop

`acquire/attachments.py` has `extension_for`: a table of 21 content types, then the built-in table of `mimetypes` without the machine's files, then `.bin`. One sentence in [ADR-0005](../adr/ADR-0005.md). The Containerfile comment now says why `media-types` stays.

## Review

Six gates passed. The new test failed before the change (`attachment_1.bin`). Check skills: no finding. Not run: host targets, an export from a real mailbox.

## Release

Ships with the merge of the pull request by the owner.
