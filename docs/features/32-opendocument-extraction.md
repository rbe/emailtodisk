# 32. Read OpenDocument (`.odt`, `.ods`, `.odp`) without a new dependency

Raised by the project owner. One file per idea, indexed in
[`docs/features/README.md`](README.md).

---

**The gap.** The extractor registry covers PDF, the Microsoft Office formats via MarkItDown, images
via Tesseract, HTML, `.txt` and `.md`. An `.odt` attachment is not convertible, so it is invisible
to analysis — and unlike a failed conversion, it is invisible *quietly*: there is no extractor
registered, so it is not even a failure to report.

**Why this is cheap.** An OpenDocument file is a **ZIP archive containing `content.xml`**. Both are
in the standard library: `zipfile` and `xml.etree.ElementTree`. No new package, no C extension, and
nothing that could reach the network — which is the bar this project sets and the reason
[`docs/bugs/README.md`](../bugs/README.md) records an HTML parsing library being *rejected* for a
ten-line fix.

The text lives under `office:body`, with paragraphs as `text:p`, headings as `text:h` (carrying
`text:outline-level`), lists as `text:list`, and tables as `table:table`. Mapping those to Markdown
is the same shape as `html_text.py` already does for HTML, and the same lesson applies: the
implicit-close and nesting rules are where a hand-rolled parser gets it wrong, so the fixtures
matter more than the parser.

## Scope

- **`.odt` first.** It is the format correspondence actually arrives in. `.ods` maps to tables and
  `.odp` to slides; both are worth having but neither is the motivating case.
- **`.fodt` (flat XML, no ZIP)** falls out almost free once the XML mapping exists.
- **Page count.** `ConversionRecord.page_count` is populated for PDFs and consumed by `report`.
  OpenDocument records a page count in `meta.xml` (`meta:document-statistic`), but it is written by
  the *last application to save the file* and is absent otherwise — so it is a value to read when
  present and leave `None` when not, never to estimate from character count.
- **Embedded images.** An `.odt` can contain scans in `Pictures/`. Out of scope for the first pass:
  extracting them means deciding whether to OCR them, which is a policy question, not a parsing one.

## Not to be done by MarkItDown

Worth stating because it is the obvious shortcut: MarkItDown is already a dependency and might grow
`.odt` support. Relying on that would make a *silent* capability depend on an upstream release, and
the failure mode is the one above — an unconvertible attachment that reports nothing. A registered
extractor that fails loudly is better than an unregistered format that fails invisibly.
