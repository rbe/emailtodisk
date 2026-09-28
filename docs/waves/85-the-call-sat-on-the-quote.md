# The call sat on the quote

Wave 85: the centered record can take an off-channel note. Part of the
development log split described in [`docs/waves/README.md`](README.md).

---

Timeline could show a note that `annotate` had already written. The
phone call still had to be typed in the shell, then the index rebuilt,
before the card would say it.

## What changed

- **Save note** on the centered record. It writes `annotations.json`
  against that record's quote: what happened, when, how, and who was
  there. The workshop rebuilds the index so the note appears on the card.
- The note stays a caption. It does not become an event.

## What it deliberately left alone

- **A note with no quote.** A record that cites nothing still cannot
  take one; `annotate` refuses an empty quote.
- **Person and kind filters on the spine.**
- **More than one hop.**
