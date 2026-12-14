---
id: H-2026-12-14-timeline-filters
title: The timeline filters by person and by group
status: closed
adrs: [ADR-0014, ADR-0016]
skills: [r-develop, r-node, r-python, r-api-design, r-review]
roadmap: []
proposals: []
---

# The timeline filters by person and by group

## Plan

Seventh slice of [W-25](../roadmap/W-25.md) after [P-10](../proposals/P-10.md): person filters and groups on the timeline. The owner said on 13 December 2026 to continue until done. The agent chose: a filter names people or one group; a record matches when one of them holds a role the reader ticks (said by, said to, about), with the role names of the query. `POST /api/timeline` takes the filter as optional fields.

## Develop

New `index/role_people.py` resolves people and one group to event ids with the query's role filters. `timeline_window` filters its rows. The React timeline has a filter bar and reads `?person=` and `?group=`. [ADR-0016](../adr/ADR-0016.md) and the groups guide name the group filter.

## Review

`make gates` and `make contract-check` passed. Quoted copies stay visible, as on the unfiltered timeline.

## Release

The merge of the branch `person-page` into `main` ships this slice.
