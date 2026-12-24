# Fixture files written by another program

Everything else under `tests/fixtures/` is generated in Python at test time. These are
not, because their point is that this project did not write them: they check a reader
against a real producer's output, not against our own idea of the format.

| File | What it is |
|---|---|
| `letter.fodt` | The source: a flat OpenDocument letter with a heading, a footnote, an endnote, a comment, a header and footer, a page-number field, a hyperlink, a line break, a tab, and a table with an empty cell and a cell of two paragraphs. Hand-written. |
| `letter.doc` | `letter.fodt` saved by LibreOffice 24.2 as Word 97-2003. |
| `letter.rtf` | `letter.fodt` saved by LibreOffice 24.2 as RTF. |

`demo-voice.opus` and `demo-kitchen.jpg` belong to `make demo-data`. A program made both: the
voice is espeak-ng (`-v de`), the picture is drawn with ffmpeg. No person was recorded.

To regenerate the letters, with LibreOffice Writer installed:

```sh
soffice --headless --convert-to 'doc:MS Word 97' letter.fodt
soffice --headless --convert-to 'rtf:Rich Text Format' letter.fodt
```

A regenerated file need not be byte-identical, so the expected text in
`tests/test_doc_converter.py` is what to check it against.
