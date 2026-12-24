---
id: H-2026-12-24-demo-data
title: make demo-data writes an invented archive
status: closed
adrs: [ADR-0002, ADR-0006, ADR-0013]
skills: [r-plan, r-record, r-develop, r-python, r-review]
roadmap: []
proposals: []
---

# make demo-data writes an invented archive

## Plan

On 2026-12-24 the owner asked for a better test data setup for emailtodisk and OrgMe. OrgMe, reelbox, and emailtodisk share one invented test world. The other four subsystems start empty.

## Develop

python: the language skill. `tests/fixtures/demo_data.py` files mails, imports chats, converts attachments, and saves analyses written by hand. `make run DEMO=1` starts the archive..

## Review

`make gates TOOLS=host` passed. In Podman, `make demo-data` ran with a tool image without Tesseract. OrgMe showed the archive. security, privacy: invented people, no network, no model. performance: three seconds. ux-ui-design, api-design, observability: no screen, no route, one line. Not run: images, pod, Mac, a model on the open units.
