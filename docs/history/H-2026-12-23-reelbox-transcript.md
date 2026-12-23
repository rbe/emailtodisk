---
id: H-2026-12-23-reelbox-transcript
title: A record of reelbox keeps its transcript, its origin, and its one unit
status: closed
adrs: [ADR-0006, ADR-2026-12-18-65v]
skills: [r-plan, r-record, r-develop, r-python, r-node, r-review]
roadmap: []
proposals: []
---

# A record of reelbox keeps its transcript, its origin, and its one unit

## Plan

On 2026-12-23 the owner chose a better hand-over over one shared transcriber.

## Develop

python, node: the language skills. `convert` takes the given transcript and runs no engine. The unit records address, author, and day of the post. A second send joins the unit (`acquire/held_record.py`). `convert` also reads the sound of `.m4v`, `.webm`, `.mkv`, and `.avi`. Version 0.10.0.

## Review

`make gates TOOLS=host` passed. `r-reviewer` named 13 findings; the join now needs the same media, keeps edited transcripts, and survives a stop. security: `url` is checked as `http` or `https`. privacy: the author stays in the archive. api-design: optional fields. performance: one scan of the source folder for each send. ux-ui-design: one link. observability: no log. Not run: image.

## Release

The owner merges the pull request. The tag `v0.10.0` follows the merge.
