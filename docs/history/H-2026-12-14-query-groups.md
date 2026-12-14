---
id: H-2026-12-14-query-groups
title: The query filters by group
status: closed
adrs: [ADR-0014, ADR-0016]
skills: [r-develop, r-node, r-python, r-api-design, r-review]
roadmap: []
proposals: []
---

# The query filters by group

## Plan

Ninth slice of [W-25](../roadmap/W-25.md): groups in the query. A query names one group of `people.json`; a record matches when a member of the group holds one of the roles the reader ticks, with the rule of the timeline filter (`index/role_people.py`). The other filters of the query still apply.

## Develop

`QuerySpec` has the fields `group` and `group_roles`, so saved queries keep them. New `index/group_members.py` holds the group lookup for the query and the timeline. `corpus query` takes `--group` and `--group-role`. The React query page has a group select and three role boxes, and reads `?group=`.

## Review

`make gates` and `make contract-check` passed. [ADR-0016](../adr/ADR-0016.md), the groups guide, the README, and the pipeline reference name the filter.

## Release

The merge of the branch `query-groups` into `main` ships this slice.
