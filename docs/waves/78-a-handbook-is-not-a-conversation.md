# A handbook is not a conversation

Wave 78: `import-url` copies one `https://` page (and its document
links) as one unit; `--knowledge` skips obligation extraction.
INDEX_VERSION 9. Part of the development log split described in
[`docs/waves/README.md`](README.md).

---

The archive could acquire mail, a directory, and a chat export. A page
that lives at a URL still had to be saved by hand, and every unit was
summarised as correspondence: events, action items, a model call. A
handbook is not a letter.

## What changed

- **`corpus import-url URL`.** GET, HTTPS only. HTML plus convert-known
  document links on that page (not further HTML) become one `document`
  unit. A PDF at the URL is a one-file unit. `source_url` is recorded.
  Tests mock the fetch.
- **`--knowledge`** on `import-url` and `import-files` writes
  `register: knowledge`. Silence is correspondence.
- **`summarize` does not create a provider** for knowledge units. The
  stored analysis has empty events and action items; the gist is a
  bounded copy of the converted text. Prompts are untouched.
- **INDEX_VERSION 9.** `units.register`. Knowledge source text is in
  FTS. `query --register` and the workshop checkboxes filter it.

## What it deliberately left alone

- **Re-filing an existing unit as knowledge.** Acquisition writes the
  flag; a later command to flip it is not this wave.
- **Crawling, `http://`, login, JavaScript-rendered pages.**
- **A fourth UnitKind.** Register is the job; kind is still the source.
