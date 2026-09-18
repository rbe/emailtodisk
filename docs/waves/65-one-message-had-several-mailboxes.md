# One message had several mailboxes

Wave 65: Keep can attach every selected address from the same message to one
person. Part of the development log split described in
[`docs/waves/README.md`](README.md).

---

[Wave 63](63-keep-did-nothing-on-two-people.md) made chips emails, and Keep
took one of them. A real card then showed several addresses on the same
unit — from, to, a second mailbox of the same human — and the field held
only the last click. Adding the others meant a second Keep that the queue
had already left.

The operator's claim is still one person. The addresses on one message are
evidence, not competing identities, until two of them already name different
rows in `people.json`.

## What changed

- **Chips toggle.** Click every address that belongs to this person. Selected
  chips stay marked. The Address field still accepts extras, comma-separated.
- **All on this message** selects every email on that unit. Evidence groups
  co-occurring addresses by message (`clusters` on the card).
- **Keep / attach write all of them** as aliases of one person. If two of the
  named mailboxes already belong to two different people.json rows, the
  write is refused rather than merged.

## What it deliberately left alone

- **Review without any address still refuses.** That would still invent one
  person from two identities. Distinct is unchanged.
- **A chip is still an email.** Phones and firm names stay out.
- **No auto-reindex.** The file changes; quotes on the next card still come
  from the current index.
- **Two mailboxes that already name two people stay two people.** The
  operator can merge those rows first. The workshop does not guess they are
  one human because they shared a CC line.
