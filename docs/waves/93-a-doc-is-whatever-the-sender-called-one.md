# A .doc is whatever the sender called one

Wave 93: `convert` reads `.doc`, `.ics` and `.zip` attachments with the standard library alone
([feature 39](../features/39-reading-doc-ics-and-zip-attachments.md)). Part of the development
log split described in [`docs/waves/README.md`](README.md).

---

[Wave 89](89-the-model-read-its-own-translation.md) made `convert` count what no extractor reads.
On the owner's archive the count came back as:

```
No Extractor For Format  : 68 (.ics 38, .p7s 10, .doc 7, .ico 6, (no suffix) 3, .zip 2, .bin 1, .m4a 1)
```

The owner asked for `.ics`, `.doc`, and unpacking ZIPs. The work split along file ownership:

- the `.ics` converter and the ZIP converter were each built by an agent;
- the `.doc` reader was built in the main session;
- the agents' work was then read and probed by hand before anything was registered.

**The registry gained one method.** `for_suffix` dispatches by suffix without the
pipeline-output rule. Inside a ZIP, a `notes.md` is the sender's document, not this pipeline's
sidecar.

**A `.doc` took the most finding out.**

- **The format.** A Word 97–2003 file is a FAT file system holding streams, and its text is
  scattered across one of them by a piece table. `cfb.py` and `word97.py` read both with
  `struct`.
- **Real Word output.** The first check was Apache POI's 160 test documents, compared word by word
  with LibreOffice's export of each:
  - Word 6.0/95 text was mojibake, because its code page is stated only per font; the font
    table's charsets are now read.
  - A whole page set in a one-cell table came out as one line; a one-column table is now
    paragraphs.
  - Rechecking the explanation of one remaining mismatch found that an East Asian Word 95 file
    was not missing Chinese text, as first written down, but scrambled, so it is now refused by
    name.
- **Table rows.** A row end and an empty cell are the same character in the text, so the reader
  takes table rows from paragraph properties (`word97_paragraphs.py`).
- **Disguises.** Programs that "export to Word" write RTF, HTML or a single-file web page under
  the name, so `doc.py` reads the bytes, not the name, and gained an RTF reader (`rtf.py`) to
  hand them to.
- **Plain text.** A `.doc` that is plain text is read as text, but a test that meant to feed
  random bytes fed 4,096 copies of one byte. That showed every byte prints in Windows-1252, so
  text that is not UTF-8 must now also be mostly ASCII.

**The other two were mostly reviewed, not found.**

- **`.ics`.** The converter keeps Outlook's Windows zone names as written, and shows other times
  on the declared `time_zone`'s clock with the sender's beside them. Review added one thing:
  Google writes HTML into `DESCRIPTION`, which came through with its tags. It is now read as HTML,
  its own line breaks kept.
- **ZIP.** It reads each member through the registry into one sidecar. Its temporary paths are
  scrubbed from the reasons it lists, because a sidecar that differs on every run would look
  changed to `summarize --redo-changed-sources` every time.

## What changed

- **`convert`.**
  - `.doc` is read by `doc.py` over `cfb.py`, `word97.py`, `word97_paragraphs.py`, `rtf.py` and
    `textflow.py`.
  - `.ics` is read by `ics.py`.
  - `.zip` is read by `zipped.py`.
  - All three are registered in `build_default_registry`, so discovery, `--only` and the "No
    Extractor For Format" count follow.
- **`import-url`** fetches the documents a page links to by the registry's suffixes, so it now
  also fetches a linked `.doc` or `.ics`. Review found that it would have fetched linked ZIPs as
  well. They are excluded as linked HTML is: a ZIP on a web page is as often a software download,
  or a bundle of the documents linked beside it, as a document. Feature 37 says so.
- **Owner's run order.** A plain `convert` picks the three formats up in an archive converted
  before: they have no sidecar, so nothing else is re-extracted. The run order in
  [`DECISIONS.md`](../DECISIONS.md) says so.
- **Tests.**
  - New: `test_doc_converter.py`, `test_rtf_reader.py`, `test_ics_converter.py` and
    `test_zip_converter.py`.
  - Fixtures: `tests/fixtures/word97.py` assembles `.doc` files byte by byte.
    `tests/fixtures/files/` holds a letter LibreOffice wrote as `.doc` and RTF, pinned as exact
    text.
  - Changed: tests that used `.doc` and `.zip` as examples of unreadable formats now use `.xls`
    and `.7z`.
  - Breaking three behaviours one at a time (compressed text, table rows, link addresses) makes
    tests fail each time. The converter tests also pass under Python 3.10.
- **Docs.** README's extraction paragraph and the `stats` comment.

## What it deliberately left alone

- **A ZIP is not unpacked into its message's folder.** Members as files of their own would each
  have had a sidecar and a citation. But `convert` writes sidecars, not inputs, and `load_unit`
  reads only the folder's top level. A member is cited as a heading inside the ZIP's sidecar
  instead.
- **A member a ZIP could not read** is named in that ZIP's sidecar and on the console, not in
  `convert`'s totals or the "No Extractor For Format" line. Counting it there means the driver
  and the provenance record learning about members.
- **A ZIP's sidecar does not notice a new converter.** A ZIP converted before a format inside it
  gained a converter keeps its "Not read" line until `convert --force --only zip`.
- **Not LibreOffice, antiword or `olefile`.** Each would read more of the Word format. Each is
  also something to install, and LibreOffice can fetch linked content from the network while
  opening a file.
- **Word's own list numbering, Word 6.0/95 notes and tables, `.xls` and `.ppt`** (which share
  `cfb.py`), and `.rtf` registered as a suffix of its own: each is named on feature 39 for later.
- **No time-zone mapping or evaluation.** A Windows zone name is not mapped to an IANA one, and a
  calendar's `VTIMEZONE` rules are not evaluated. A repeating event's occurrences are not
  expanded: those would be dates nobody wrote.
- **The rest of the owner's count is still counted, not read:**
  - `.p7s` (an S/MIME signature) and `.ico` (an icon) are not documents, and since
    [wave 94](94-a-signature-is-not-a-gap.md) are counted on a line of their own;
  - `(no suffix)` and `.bin` are of unknown content;
  - `.m4a` is a voice message, which needs speech recognition.
