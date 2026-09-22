# The record sat in the middle

Wave 84: Timeline centers on one event and collapses the other months.
Part of the development log split described in
[`docs/waves/README.md`](README.md).

---

Query's Records grain pages units, then flattens whatever events sit on
that page. The chronology the shards already use is the event's own
date. A letter in January can carry a deadline in March, and a month
rail on the unit page would file that deadline under January.

## What changed

- **`/timeline`.** The latest month opens. Selecting a record centers
  a window of earlier and later records, ordered by event date. Other
  months are counts; opening one lists that month.
- **Notes and one hop.** The centered record shows off-channel notes
  already filed against its quote, and relations already stored
  (`reply-edge` or a guess). The other end of an edge can be centered.

## What it deliberately left alone

- **Writing a note from the card.** `annotate` still writes
  `annotations.json`. The card reads it.
- **More than one hop, and a map of every edge.** The drawing is the
  neighborhood of the selected record.
- **Person and kind filters on this view.** Query still owns those.
- **The Records grain.** It still pages units.
