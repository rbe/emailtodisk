# Merge into was a combo box of hundreds

Wave 66: merging a workshop card picks from a searchable list, not a
`<select>`. Part of the development log split described in
[`docs/waves/README.md`](README.md).

---

[Wave 63](63-keep-did-nothing-on-two-people.md) put every `people.json` name
in a combo box. Five hundred stubs make that control unusable: you cannot
see aliases, you cannot search, and the native list is a scroll of identical
rows. The operator's job is still to name both strings. The widget has to
find the other string.

## What changed

- **Merge into…** opens a search field and a list of person rows (kept first,
  then stubs), with aliases visible. Filter matches name, alias and address.
- **Merge on the row** writes immediately. Enter merges when the filter has
  narrowed to one person.

## What it deliberately left alone

- **The merge verb is unchanged.** Source may be a stub or a review spelling;
  the target must already be a person row. Two mailboxes that already name
  two people still refuse (wave 65).
- **No fuzzy match.** The filter is a substring. A near-spelling that is a
  different person stays a different row.
- **Review, ignore and distinct stay out of the target list.** They are not
  person rows.
- **The picker closed when the card changed.** A merge loads the next
  spelling, so the filter had to be typed again. [Wave 67](67-the-merge-list-closed-after-one-name.md)
  keeps it open.
