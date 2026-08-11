# Wave 2b landed — extractor registry

The `extractors/` registry package, the sidecar-collision fix (`report.pdf` -> `report.pdf.md`), `conversion_history.json`, and the void-element `<meta>`/`<link>` bug in `html_text.py` caught by cross-checking two agents' reports against each other. Part of the development log split described in
[`docs/waves/README.md`](README.md); see that index for the full timeline.

---

### Wave 2b landed — extractor registry

`extractors/` package: `base.py` (`Extractor` ABC, `ExtractionResult` carrying
`used_ocr`/`page_count`/provenance), `registry.py`, `pdf.py`, `office.py`, `plain.py`,
`image.py`, `engine.py`, `driver.py`. `pdf_converter.py` is now a shim; the
`convert-pdfs` console script still works. PDF's two-attempt MarkItDown → Tesseract
logic preserved exactly.

- Sidecar collision fixed by appending: `report.pdf` → `report.pdf.md`,
  `report.docx` → `report.docx.md`. `existing_sidecar_for` checks the new name then
  the legacy `report.md`, so upgrading an archive never re-OCRs it; legacy files are
  never renamed or deleted.
- `conversion_history.json` (`ConversionRecord`/`ConversionHistory`, `schema_version`,
  per-record extractor + OCR flag), migrated transparently from
  `pdf_conversion_history.json`, old file kept as backup.
- `find_convertible_attachments()` excludes `.md`/`.json`/`.eml` wholesale plus the
  named pipeline outputs, so a sidecar can never become a sidecar of a sidecar.
- `markitdown[pdf]` → `markitdown[docx,pdf,pptx,xlsx]`.

**Bug caught by cross-checking the agent reports against each other.** 2b reported
that `html_text.html_to_text()` returns `""` for any document containing `<meta>` or
`<link>` — both are void elements but sat in `_SKIPPED_ELEMENTS`, so `_skip_depth`
went up on the start tag and nothing ever brought it down. Every real HTML email has
`<meta charset>`, so wave 3's HTML-body fallback was dead on arrival and 2b had added
a regex workaround in `plain.py` to route around it. Verified by hand, fixed at the
root (void elements can no longer enter the skip set), workaround removed, four
regression tests added using a realistic document. 285 → 289 tests.

The suite passed the whole time this was broken because every HTML test fixture
omitted `<meta>`.
