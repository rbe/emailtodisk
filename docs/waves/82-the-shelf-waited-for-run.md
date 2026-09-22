# The shelf waited for Run

Wave 82: Query opens onto the archive; Documents, Records and Knowledge
are the same filters. Part of the development log split described in
[`docs/waves/README.md`](README.md).

---

The workshop could already ask the index. Empty fields meant "do not
filter", but they also meant "do not look": hits appeared only after
Run. Documents, typed records and knowledge were checkboxes behind a
disclosure, not a shelf.

## What changed

- **Query runs when the page opens.** Empty is the whole shelf, paged.
- **Documents / Records / Knowledge.** Documents is correspondence
  units. Knowledge is `register: knowledge`. Records flattens the
  events already on those units. Date, person and kind stay the
  QuerySpec they were.

## What it deliberately left alone

- **The QuerySpec itself.** No grain field, no INDEX_VERSION bump.
  Saved queries still store filters; Knowledge vs Documents is inferred
  from `registers` when one of those is loaded.
- **A month rail.** Since / Until remain the date axis. A calendar of
  year-months is a later slice.
- **Paging by event.** Records still page by unit, then flatten the
  events on that page.
