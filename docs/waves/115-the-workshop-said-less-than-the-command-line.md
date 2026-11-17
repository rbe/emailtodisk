# The workshop said less than the command line

Wave 115: module 6 of the owner's 9 November queue, the workshop (`corpus serve`). Nothing here
calls the model; an archive needs one `index`. It closes bugs
[123](../bugs/index-and-chat.md) (the 28 September review's RC16), [125](../bugs/index-and-chat.md)
(RW7), [126](../bugs/index-and-chat.md) (RW8), [127](../bugs/index-and-chat.md) (RW9),
[128](../bugs/index-and-chat.md) (RW10), [134](../bugs/index-and-chat.md) (RW6) and
[135](../bugs/index-and-chat.md) (RW11, one item kept by decision). Part of the development log
split described in [`docs/waves/README.md`](README.md).

---

The workshop was a second way to ask the questions `corpus query` asks, and it answered less
carefully:

- **The Query page.** It left out the lines that make an incomplete answer admit it: people
  coverage, the uncertain and overdue counts, the grade. It read `05.03.2024` as a date filter
  and returned everything. It could not send a grade or an as-of date, and dropped both when it
  loaded a saved query.
- **The server and `corpus query`.** They accepted any text as a date and compared it as text.
- **The people queue.**
  - A slow answer could land on the wrong card.
  - A held key fired its action again and again.
  - Ignoring a kept person and keeping them again left a bare stub.
  - Nothing offered to undo any of it.
- **A people edit.** After one, queries ran on the old index, and nothing said so.
- **`annotations.json`.** A field added by hand vanished at the next note.
- **The HTTP layer.** It read a body before checking where it came from and how big it was. It
  could have its `Content-Disposition` split by a filename. It dropped the connection on a
  malformed value, answered `HEAD` with 404, exited 0 when it could not bind, and let any page
  frame it.

## Decided

On 16 November, by the owner:

- **A stale index is shown, not rebuilt behind the owner's back.** Every page carries a banner and
  a Rebuild button, so a batch of edits costs one rebuild.
- **Undo, no dialogs.** Undo puts the entry back exactly as it was, from a snapshot.
- **The gate stays open for scripts.** A write carrying neither Origin nor Referer is still
  accepted, because the owner calls the API from scripts; the workshop listens on loopback only.

One default was taken in review without asking: the Query page gains **Grade** and **As of** fields
for *unanswered*, empty and at `verified` by default, as on the command line.

## What changed

- **Statements** (bug 134). The Query page prints `render_text`'s statements word for word
  (`query.js` `statementLines`):
  - the people line, on an empty answer too;
  - `Nothing matched at grade …`;
  - the overdue and uncertain counts;
  - under *unanswered*, wave 114's *possibly answered*, *outcome not stated* and **Refused**.

  A test renders one answer through both and compares the lines. `render_json` gains
  `uses_mentions`. Grade and As of are sent as the CLI sends them, and restored from a saved query.
- **Dates** (bug 128). One rule: `YYYY`, `YYYY-MM` or `YYYY-MM-DD`, naming a real period. Every
  path enforces it (`query.date_refusal`):
  - the page refuses in the field and sends nothing;
  - the server answers 400 for a query, a save or a loaded saved query;
  - `corpus query` exits 1.

  `--as-of` follows it too, so a time on it is now refused.
- **A stale index** (bug 125, `index/freshness.py`).
  - `index` records the digest of `people.json` it read (meta `people_digest`).
  - `GET /api/index/state` compares it with the file now, so an edit from `corpus people` counts.
  - The shell shows the banner. It checks after every write and when the tab returns.
  - Rebuild is `POST /api/index`, under the write lock.
  - An index built before the key shows no banner rather than a false one.
- **The people queue** (bugs 126 and 127).
  - A card's answer lands only on the card it was asked for (a ticket, the name shown and the
    server's name must all agree).
  - Every people write answers with an undo snapshot (`index/people_undo.py`), and **Undo** (**U**)
    posts it to `/api/people/restore`. That puts the entries back exactly, or refuses with 409 and
    writes nothing if they changed since.
  - Only the last write can be undone, until the next.
  - A held key repeats nothing, and a key pressed during a write is dropped.
- **`annotations.json`** (bug 123). A write changes only the fields it changes. Each note keeps its
  own keys, the file keeps its top-level keys, and an entry that does not read as a note is kept,
  with a warning on load.
- **HTTP** (bug 135):
  - `preflight` runs the Host/Origin gate and the size cap before the body is read; a chunked body
    is 411;
  - pipeline-written text is served with `charset=utf-8`;
  - `content_disposition` strips control characters and adds `filename*`;
  - a malformed value answers 400 naming the key, a handler failure 500 with nothing from the
    request;
  - `HEAD` answers as `GET` without a body;
  - a refused or non-loopback bind exits 1 with its reason;
  - HTML pages refuse to be framed.

Three agents built it, with disjoint files: the server and the shell, the people queue, and the
Query page with `annotations.py`. Two were stopped by a usage limit and resumed. One follow-up was
routed in review: the server and CLI sides of bug 128, and the Grade and As of fields.

The people-queue agent made three small additions to the server's file; they were read beside the
server agent's work and both are intact. The full suite ran on the whole tree. A live
`corpus serve` on a scratch copy of the synthetic mailbox answered `HEAD` with headers and no body,
`charset=utf-8` and `frame-ancestors 'none'`. Against that server:

- `05.03.2024` was refused with the expected form;
- `"limit": "zehn"` was refused naming the key;
- a foreign Origin got 403;
- an edit to `people.json` turned `people_changed` true, and a rebuild with neither header made it
  false again;
- a second server on the same port exited 1 with the reason.

## What an archive needs

`index` once, so the digest exists; until then the banner stays hidden. A saved query whose dates
are not in the form above is refused when loaded and needs saving again. The owner's archive run in
[`DECISIONS.md` → Next](../DECISIONS.md#next) says so.

## What it deliberately left alone

- **The header-less write.** It is accepted by the owner's decision. The comment at the gate points
  to it, and tests pin both that and the refusal of a foreign Origin or Referer.
- **The bucket menu does not recover a record.** Moving an ignored name back to kept from the List
  editor makes a fresh row from the bare name, as the ignore, review and distinct buckets hold
  spellings, not records. Undo is what brings a record back.
- **Undo lives in the page.** The server holds nothing between requests, and a stale or hand-made
  snapshot changes nothing because the server checks it. It gives `restore` the same power over
  entries as `save`, on loopback.
- **Not seen in a browser.** The banner, the Undo bar, the form fields and the framing refusal were
  tested under node, through the dispatcher and on a live socket, never rendered.
