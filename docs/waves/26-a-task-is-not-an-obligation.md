# A task is not an obligation

Wave 26: the rest of audit Phase 2. `ActionItem` stays a per-unit summary
projection, and `people.json` can override a demotion. Part of the development
log split described in [`docs/waves/README.md`](README.md).

---

The 22 August audit's remaining product items were a design decision and three
defects in the one file a rebuild reads back. This wave settles both. It does
not rewrite the audit snapshot.

## L5 — the graph does not mint tasks

The extraction prompt dual-writes an explicit command: a `request` event *and*
an `ActionItem`. The relation graph, `query --unanswered`, and absence walk
`Event` kinds only. Wiring `ActionItem` as a second endpoint would therefore
count one fact twice. Folding it into `Event` is a prompt and schema change
that stale-marks every `analysis.json`.

**Decided:** `ActionItem` is the task list in the per-unit summary
(`## Action Items`). It is not a relation endpoint. A task with no sibling
request is an extraction miss, not a second node type. Bug 42, which the audit
cited as facts crossing the boundary, is Event-*kind* confusion
(`deadline` absorbing `request`); it does not move records into `action_items`.

A test indexes a dual-written request and asserts one unanswered obligation; a
second indexes a task with no event and asserts none.

## I4 / I5 / I6 — the override reaches the name it exists to fix

`_insert_people` skipped every demoted name alias, including one
`people.json` had just written. Merging every address that shared the name
still worked (the name was then no longer shared); naming the string on one
person did not. Header evidence of the same spelling was recorded first and
dropped the manual duplicate.

A demoted name listed in `people.json` is now admitted as that person's alias
and leaves `shared_names`. Header copies on other identities stay unwritten, so
the override does not re-ambiguate the string.

The domain threshold counts **addresses**, not identities. A hand-written row
with no mailbox cannot push two firm addresses over a line that asked for
three.

`index` diffs unique keys with and without `people.json` and prints how many
previously unique names the edit made ambiguous, and how many demotions it
overrode. It still does not print a name or an address.

## What it deliberately left alone

- Folding `ActionItem` into `Event` (a prompt/schema batch).
- [L6](../AUDIT-2026-08-22.md) / `DECISIONS` #8 — four absence surfaces.
- **I2** — the empty person-query result still prints no denominator.
- **14b** and the [feature 29](../features/29-naming-what-this-became.md) rename.
- **[`docs/AUDIT-2026-08-22.md`](../AUDIT-2026-08-22.md)** stays a snapshot.
- No mailbox is pointed at. No network. No re-summarise.

Next is Phase 3 of the audit (instruments). [Feature 34](../features/34-pdf-comment-anchoring.md)
landed as [wave 27](27-a-comment-needs-the-text-it-was-written-about.md). Not a better
tier-2 heuristic, not the rename pass.
