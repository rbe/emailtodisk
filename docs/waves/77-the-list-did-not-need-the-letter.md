# The list did not need the letter

Wave 77: the List editor no longer shows event quotes. Correspondence
stays on the queue card and in Query. Part of the development log split
described in [`docs/waves/README.md`](README.md).

---

Opening a person on List fetched `/api/people/card` and printed up to
three newest event quotes under the merge panel, without date, path or
a way to open the unit. They read as a random snippet. Merge on List
is a `people.json` decision (identities, notes, status). Identifying
someone from correspondence is Query: pick the person, page hits, open
the letter.

## What changed

- **No quotes on List.** `#editor-quotes` is gone. Opening a person
  no longer loads the card endpoint.
- **Queue quotes stay.** The unknown spelling still shows quotes and
  address clusters on the card.

## What it deliberately left alone

- **Query is still the search.** This wave does not add a "messages
  with this person" pane on List. A later jump into Query would be
  that surface, not three unlabeled sentences under Merge.
- **`card_evidence` is unchanged.** The queue card still uses it.
