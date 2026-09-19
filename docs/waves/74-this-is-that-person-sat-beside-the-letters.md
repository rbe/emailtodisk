# This is that person sat beside the letters

Wave 74: the queue card carries Keep, identities, and merge; kinds
come from Python; the viewer grows with the letter. Part of the
development log split described in [`docs/waves/README.md`](README.md).

---

After the two-pane layout, the left column was the person and the
right column was the mail: quotes, address chips, and the identity
list with **This is that person**. Merge opened in that right column
too. The operator saw the letters, missed the button, and asked how
a selected address becomes a person. The query form repeated
`EventKind` and `UnitKind` in HTML, and spelled the mail checkbox
`email` while Python stores `mail`. `app.js` was one file. The
viewer dialog was a small sheet.

## What changed

- **Merge under the card.** `#merge-panel` sits in `.pane-list` after
  the person article. Quotes and chips stay on the right.
- **Identities on the card.** Review rows list each mailbox with
  **This is that person** on the card, not beside the letters. Keep
  is the association for selected chips; the identity button is the
  shortcut for one mailbox already in the file. The card names what
  Keep will write (`Keep will attach: …`). Green chips carry a tick.
- **Typed address is a draft.** **Add** puts it on the selection.
  **Keep**, or Enter in the field, writes `people.json`. The caption
  says so.
- **`GET /api/lookups`.** Event kinds, source kinds (`mail`, not
  `email`), topic buttons, and list-editor statuses are the Python
  lists (`EventKind`, `UnitKind`, `TOPIC_KINDS`, `PERSON_STATUSES`).
  The HTML no longer duplicates them.
- **ES modules.** `app.js` boots. `util.js`, `lookups.js`,
  `people.js`, `query.js`, and `redo.js` are the pieces. Still
  stdlib HTTP, still static files, no bundler.
- **The dialog grows.** `width`/`height: fit-content`, capped at
  `90vw` / `90vh`. When the unit has a text body, that is the Message
  tab; HTML sits with the other files on Contents so a tiny wrapper
  does not leave an empty frame.

## What it deliberately left alone

- **No React, no FastAPI.** Feature 17 already chose a JSON API and
  a loopback static workshop. The split is modules and one lookup
  payload, not a second stack. A hosted frontend belongs with the
  project this UI will merge into.
- **Keep and attach are still the same verbs.** An ambiguous name
  still needs an address. A stub can still Keep with none. The new
  copy explains when the typed field is saved; it does not add a
  third write path.
- **`/api/file` and the query JSON are unchanged.** The modal is
  larger; the bytes and the hit payload are the same as wave 73.
