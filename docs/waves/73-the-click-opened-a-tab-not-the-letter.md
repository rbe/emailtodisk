# The click opened a tab, not the letter

Wave 73: query hits are a title and a blurb; the original message opens
in a modal, not a new tab. Part of the development log split described
in [`docs/waves/README.md`](README.md).

---

The query list repeated the unit: path, people, every matching record,
thread mates, and an Open unit button. Opening a file used
`target="_blank"`, so each PDF or image was another browser tab. The
viewer itself preferred `unit_summary.md`, so the original body never
appeared, and the heading fell back to the archive folder name.

## What changed

- **Compact hits.** Mail is subject, date, and gist (or the first
  record's description). Chat is subject, conversation, or the people
  on the message. Document is subject or "Document". The folder path,
  records, and thread mates stay on the JSON for the command; the list
  does not print them.
- **Native `<dialog>`.** Clicking a hit calls `showModal()`. Close,
  Escape, and a click on the backdrop dismiss it. The query column is
  full width; the unit no longer sits in the right pane.
- **Original, contents, analysis.** `unit_detail` returns `body`
  (`message_body.txt`) and `summary` (`unit_summary.md`) separately.
  `excerpt` is the body when there is one. Each file has a `kind`
  (`body`, `html`, `eml`, `image`, `pdf`, `sidecar`, `text`, `file`).
  The modal shows the original text and HTML in the page, images and
  PDFs through `/api/file` in an `<img>` or `<iframe>`, and extracted
  sidecars as text. Nothing uses `target="_blank"`. The heading is
  subject and date, not the folder. The path remains a caption on the
  analysis tab for Redo.
- **Gist on the hit.** Query JSON includes `units.gist` (already a
  column; INDEX_VERSION stays 8) so the list can show a blurb without
  opening the unit.

## What it deliberately left alone

- **No React, no FastAPI.** Same stdlib server, same JSON, three static
  files. The modal is the workshop viewer, not the unit pages feature
  17 still lists as unbuilt.
- **`/api/file` is unchanged.** Inline bytes, archive-relative, no
  `..`, must sit inside a unit. The client stopped linking out; the
  handler did not grow a second mode.
- **Query JSON still carries records, participants, and thread mates.**
  The terminal command and any later client still get the full hit.
  Only the workshop list got quieter.
- **Generated bookkeeping stays off the Contents tab.** Body, HTML and
  `.eml` are the message; other `role=generated` files are omitted, as
  in wave 72.
