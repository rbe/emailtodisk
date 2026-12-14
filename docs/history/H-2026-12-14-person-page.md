---
id: H-2026-12-14-person-page
title: A page for one person, with that person's timeline
status: closed
adrs: [ADR-0014]
skills: [r-develop, r-node, r-python, r-review]
roadmap: []
proposals: []
---

# A page for one person, with that person's timeline

## Plan

Eighth slice of [W-25](../roadmap/W-25.md): a page for one person and a timeline for that person. The page `/person?name=` shows the card of `GET /api/people/card` and the groups of the person, and below them the timeline with the person filter fixed. The Overview links to it instead of `/classic/query`.

## Develop

New `ui/src/person/` shows the card, the groups, and `TimelineView` with the person filter. `TimelinePage` became a wrapper of `TimelineView`. The Overview links each person and member to `person?name=`. `/person` is in `APP_PAGES` and is a route of the UI package without a sidebar item.

## Review

`make gates` and `make contract-check` passed. A name that `people.json` does not hold shows an info line and its timeline.

## Release

The merge of the branch `person-view` into `main` ships this slice.
