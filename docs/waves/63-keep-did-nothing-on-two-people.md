# Keep did nothing on a name that was two people

Wave 63: the people workshop can attach an ambiguous spelling to one mailbox
or record that they are two different people; the list is everyone in
`people.json`. Part of the development log split described in
[`docs/waves/README.md`](README.md).

---

[Wave 61](61-the-workshop-bound-only-this-machine.md) shipped a queue whose
first cards, on a real draft, are review rows: the same spelling on two
mailboxes, sorted to the front by mention count. Keep, Address and Merge were
disabled on those cards with no disabled styling, so Keep appeared to do
nothing. Merge refused any name that was in review. The chips were every
`participants.address` on the same unit — phones, locations, firm names —
and `[` / `]` need Option on a German Mac, which the handler treated as
`altKey` and ignored.

The operator's verbs on a review card are not Keep-as-stub. They are: this
spelling is one person (attach it to a mailbox, or merge it into a person
already in `people.json`), or these are two different people (leave the
string unresolved, do not offer it again).

## What changed

- **Review cards.** Keep with an address (a chip click fills the field)
  attaches the spelling to that mailbox. "This is that person" on each
  identity does the same. "These are two different people" writes `distinct`
  and drops the review row. Merge into a person already in `people.json` is
  allowed; Keep without an address still refuses, because that would make
  one stub out of two identities.
- **`distinct` in `people.json`.** `--draft --add` keeps it, like `ignore`,
  so Anna does not return to review.
- **Chips are emails.** Only addresses containing `@`. The field Address is
  always typeable.
- **Keyboard.** Arrow keys move the queue. Every action has a button
  (Previous / Next, Keep, Ignore, Distinct, Merge, Ignore below, Rebuild
  index). `[` / `]` remain as extras when they do not need Option.
- **List at `/list`.** Everyone the file knows: kept people, stubs, review,
  ignore, distinct. Search and edit aliases; restore an ignored name to the
  queue.
- **The queue cursor is not the sqlite flag.** `/api/people` sent
  `"index": true` when `.index.sqlite3` exists. The page used that field as
  the card position, so `queue_items[true]` was empty and hundreds of names
  looked like an empty queue. The flag is `has_index`; the card is
  `state.cursor`.

## What it deliberately left alone

- **Keep on a review row without an address.** That would still be the guess
  wave 58 refused. The new verbs name a mailbox or name two people.
- **No auto-reindex after every key.** Attach writes `people.json`; the next
  card's quotes still come from the current index until Rebuild index.
- **No fuzzy merge, no embeddings, no bind override.** Wave 61's socket
  rules stand. Unit pages remain unbuilt.
- **`index` does not read `distinct`.** The index still leaves an ambiguous
  mention unresolved. `distinct` is only so `--draft` does not re-offer a
  string the operator already split.
