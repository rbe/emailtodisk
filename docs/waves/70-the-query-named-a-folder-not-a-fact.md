# The query named a folder, not a fact

Wave 70: a query page shows every hit, the records on it, and the unit
it came from. Person is a picker, not a typed spelling. Part of the
development log split described in [`docs/waves/README.md`](README.md).

---

The QuerySpec form listed date, source kind and path. The JSON already
carried `records`. There was no offset, so a 26th hit did not exist.
Person was a text field, so a typo was a different question.

## What changed

- **Paging** via `offset` / `limit` (25 per page).
- **Each hit** lists event kinds and descriptions, participants, and
  thread mates. **Open unit** loads gist, events and a bounded excerpt.
- **Kind** is the eight `EventKind` boxes. **Person** is the same
  searchable list as Merge into….

## What it deliberately left alone

- **`--unresolved-people` is not paged.** It is a grouped listing, not
  a unit list.
- **No embeddings.** Lexical and structured filters remain the query.
