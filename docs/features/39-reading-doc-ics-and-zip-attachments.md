# 39. Read `.doc`, `.ics` and `.zip` attachments without a new dependency

Raised by the project owner on 5 October 2026 and built in the same pass, so the proposal and
what shipped are one page, like [19](19-absence-queries.md) and [36](36-a-diagnostic-bundle-instead-of-a-paste.md).
Part of the set indexed in [`docs/features/README.md`](README.md).

---

**The gap.** [Wave 89](../waves/89-the-model-read-its-own-translation.md) made `convert` count what
no extractor reads, so that an unread attachment stops being invisible. On the owner's archive the
count read:

```
No Extractor For Format  : 68 (.ics 38, .p7s 10, .doc 7, .ico 6, (no suffix) 3, .zip 2, .bin 1, .m4a 1)
```

The owner asked for three of them: `.ics`, `.doc`, and unpacking ZIPs. Thirty-eight meeting
invitations, seven letters and two archives were in the archive and in no analysis.

**The bar is the one [feature 32](32-opendocument-extraction.md) set:** no new package, no C
extension, nothing that could reach the network. Each format turned out to be reachable with the
standard library, and the reasons the obvious shortcuts were not taken are the substance of this
page.

## `.doc`

A Word 97–2003 file is a small FAT file system ([MS-CFB]) holding named streams, and its text is
reached through a **piece table** of 8-bit or UTF-16 runs that fast save scatters across the
stream ([MS-DOC]). Both are `struct` work.

- **Not LibreOffice, not antiword.** Both read more of the format. Both are a program the owner
  installs, and they behave differently per machine. LibreOffice can also load linked images and
  data from the network while it opens a document, which a local-only pipeline cannot allow for
  attachments from strangers. `olefile` would replace about a hundred lines of the container
  reader and is a dependency for them.
- **A table row exists only in paragraph properties.** In the text, every cell ends in `0x07`
  and so does every row. So `Miete 0x07 0x07 offen` is an empty cell, and the text alone cannot
  tell it from a row end. The row-end paragraph carries `sprmPFTtp` in its paragraph properties
  (FKP pages), so those are read. Tables come out as Markdown tables, as the OpenDocument
  reader's do. A one-column table is page layout, not data, and comes out as paragraphs.
- **A `.doc` is whatever the sender called one.** Programs that "export to Word" write RTF, an
  HTML page, or Word's single-file web page. A `.docx` sometimes travels renamed, and plain text
  is sometimes saved under the name. So the converter reads the bytes, never the name, and hands
  each to the reader that already exists for it. An RTF reader (`rtf.py`) is new, because RTF
  has none here.

## `.ics`

iCalendar is lines of text, and `zoneinfo` knows the zones; a calendar package would be a
dependency for a parser this size.

- **Times are on the archive's clock.** A time is shown in the declared `time_zone`, with the
  sender's own wall clock beside it where it differs, the rule `time_frame.shown` applies to a
  mail's `Date`.
- **Windows zone names are kept as written.** Outlook writes `W. Europe Standard Time`, which is
  no zone this machine knows. That time is kept as written, labelled. A Windows-to-IANA table
  would be a guess wherever it is wrong. Evaluating the file's own `VTIMEZONE` rules would need a
  recurrence engine.
- **A repeating event is described, not expanded.** Expanding it would write dates nobody wrote,
  and the extraction stage reads every date as a candidate event.

## `.zip`

- **One sidecar, nothing unpacked.** `convert` writes sidecars and only sidecars. Acquisition
  owns a folder's inputs, and `load_unit` reads only the folder's top-level Markdown. So the ZIP
  stays one attachment, with one sidecar holding each member's text under its own heading.
  Unpacking members into the folder would have given each its own sidecar and its own citation.
  It would also have made `convert` an acquisition stage.
- **Members go through this registry.** Each one is read by the converter for its suffix, so a
  scan inside a ZIP gets the OCR fallback an attached scan gets. MarkItDown's own ZIP converter
  was not used. It reads every member into memory with no limit, uses MarkItDown's converters
  (no OCR fallback, no OpenDocument), and drops a member it cannot read without a word.
- **A ZIP is the classic decompression bomb.** So there are limits on the files opened, one
  member's size, the whole attachment's bytes, the compression ratio and the nesting depth. Sizes
  are checked as declared and again while streaming.

---

## What shipped

[Wave 93](../waves/93-a-doc-is-whatever-the-sender-called-one.md). Three converters, each registered
in one line, so discovery, `convert --only doc|ics|zip` and the "No Extractor For Format" count
follow without a second list.

| Converter | Modules | Reads |
|---|---|---|
| `doc` | `doc`, `cfb`, `word97`, `word97_paragraphs`, `rtf`, `textflow` | Word 97–2003: body, tables, footnotes, endnotes and comments (as Markdown footnotes, attached where they were referenced), headers and footers, text boxes, field results, link addresses. Word 6.0/95: the body, in its font table's code page. Under the name `.doc`: RTF, HTML, MHTML, a renamed `.docx`, plain text. |
| `calendar` | `ics` | Events, tasks and notes. A heading per `METHOD`. When, where, organizer, attendees with their answers, status, recurrence rule, changed occurrence, link, description (HTML read as HTML) and comment. Alarms are not read. |
| `zip` | `zipped` | Every member, through the registry, nested ZIPs to depth 3. A "Not read" list with each reason. Folder entries, `__MACOSX/`, dotfiles, `Thumbs.db` and `desktop.ini` are counted and skipped. |

How it was checked, beyond the tests:

- **The Word reader against real Word output.** The converter ran over the 160 `.doc` files in
  Apache POI's test data, and each result was compared with LibreOffice's text export of the
  same file, word by word. No crash or hang:
  - 101 agree at 95% or better in both directions. Ten more are empty in both: a drawing, an
    equation, `empty.doc`.
  - 32 hold all of LibreOffice's text and more, because its export leaves out notes, comments,
    text boxes and headers.
  - 9 are refused by name: three password-protected, four fuzzer cases, a Word 2.0 file, and an
    East Asian Word 95 file.
  - 2 fuzzer cases that LibreOffice could not open are read.
  - 6 differ, each for a reason named:
    - in three, LibreOffice glues a note's number to the word before it (`text1i`);
    - in one, its export keeps 222 soft hyphens that split words, which this reader joins;
    - one is a fuzzer case where it prints form-field instructions;
    - one loses list numbers, which Word generates from list properties rather than storing.

  The East Asian file is refused because of this check. It first came out scrambled: it stores
  some characters in two bytes, so a character position is not a byte offset. The POI files
  were used in a scratch directory and are not in the repository.
- **Damage.** 1,500 mutated files went through the Word reader: each was read or refused, none
  raised. The tests repeat this for `.doc`, RTF, `.ics` and `.zip`.
- **A real producer.** `tests/fixtures/files/letter.doc` and `letter.rtf` were written by
  LibreOffice from a hand-written OpenDocument letter. Both are pinned as exact text, and the two
  readers agree on it.

Decided along the way:

- **Word 6.0/95's code page.** It is stated only per font, so the font table's charsets are read.
  A declared non-Western code page is used only when the text, read as Windows-1252, does not
  read as Western. Word lists East Asian fonts in documents written entirely in English, and POI's
  Word 95 sample is one.
- **An attendee whose line states no answer gets no status.** RFC 5545 defaults it to "no reply
  yet", which would say something the file did not.
- **A ZIP's sidecar names no temporary path.** A failure reason that did would make the sidecar
  differ on every run. An unchanged sidecar keeping its mtime is the signal
  `summarize --redo-changed-sources` runs on.

Left for later, each named where it applies:

- `.xls` and `.ppt`, which share `cfb.py` but need their own readers.
- `.rtf` registered as a suffix of its own; the reader exists.
- Word 6.0/95 notes and tables.
- Word's generated list numbers, which RTF's `\listtext` keeps and the binary format does not.
- A member a ZIP could not read counts only in that ZIP's sidecar, not in `convert`'s totals.
- What the rest of the owner's count holds:
  - `.p7s` is an S/MIME signature, `.ico` an icon; neither is a document. Since
    [wave 94](../waves/94-a-signature-is-not-a-gap.md) both are counted as "Not A Document",
    apart from the formats that lack a reader.
  - A voice message needs speech recognition.
