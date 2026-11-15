# The text the model read was not the text that was there

Wave 111: module 3 of the owner's 9 November queue, text integrity. Everything here changes what
the model reads or what the archive keeps, so it lands before module 9's re-run. It closes bugs
[90](../bugs/extraction.md), [91](../bugs/analysis.md), [100](../bugs/export.md) (the 22 August
audit's ACQ-3), [101](../bugs/export.md) (the 28 September review's RC19),
[103](../bugs/extraction.md) (RC17), [109](../bugs/analysis.md) (RV8),
[117](../bugs/index-and-chat.md) (RC18 with A5-chat) and [129](../bugs/index-and-chat.md) (RC22),
and two found on the way, [136](../bugs/extraction.md) and [137](../bugs/analysis.md). It was
built on a branch beside waves 104–110 and first written as "wave 104"; it took the next free
numbers when it was merged. Part of the development log split described in
[`docs/waves/README.md`](README.md).

---

Each defect here sat between a source and the reader of it, and each was silent:

- A text file that was not UTF-8 lost bytes or gained control characters. `_chat.txt` was read
  with `errors="ignore"`, so a cp1252 `€` simply vanished, and the converter's latin-1 fallback
  turned `„“` and `€` into C1 control characters. A UTF-16 `.txt` read as NUL-interleaved text.
- A WhatsApp system note with a colon in it ("Anna hat den Gruppennamen geändert zu: X") read as
  a message from "Anna hat den Gruppennamen geändert zu". A folder holding two exports imported
  the first and said nothing of the second.
- A line pasted into a chat message that looked like a message header (`[2024-03-01 10:00] Bob:
  …`) read back from the stored body as Bob's own message: `speaker_of_quote` named Bob, and a
  Telegram fingerprint computed from bodies matched no export (wave 99's known limit 9).
- Two mails with one Message-ID and one body that differed only by attachment, such as two
  invoices, were one message: the second export reused the first's folder and its `email.eml`
  replaced the first. `dedupe --apply` compared body and Message-ID only, so it could supersede
  a copy with different attachments.
- An OpenDocument footnote, endnote or comment was glued into its paragraph and printed again on
  its own, and a tracked deletion was read as body text.
- One fact read from two chunks with two different `precision` values survived as two records,
  which verification then made identical, so the unit stayed an `--only-repair` target forever.
- A verbatim quote from quoted history that wrapped across two `>` lines verified only as a near
  miss, because the verifier read the markers.

## What changed

- **One decoder** (`archive/text_decoding.py`, bug 103). A byte-order mark decides (UTF-32 checked
  before UTF-16, whose mark it begins with). UTF-16 without a mark is recognised by its NUL
  pattern. Otherwise strict UTF-8, and failing that UTF-8 where it is UTF-8, with only the bytes
  that are not read as cp1252; cp1252's five undefined bytes are written as a visible `\x81`. One
  stray byte therefore costs only itself, not every line around it. It never raises and always
  says what it did: `convert` puts it on the progress line (`read as cp1252 (fallback)`), and
  `import-chat` prints a warning with the file, the byte count and the first line. `convert`'s
  `.txt`, `.md` and `.html`, `.ics` (line by line) and every chat export read through it, and no
  second decoder is left. It imports nothing heavy, so a chat import loads no converter.
- **PDF annotation text** is read in PDFDocEncoding per ISO 32000-1 table D.2, not as latin-1, so
  its typographic block (`„ “ ” – — • ™`) and `€` are what they are. A PDF 2.0 UTF-8 string is
  read as UTF-8. The table is checked against pdfminer's in a test, and differs only where the
  specification leaves a byte undefined.
- **WhatsApp system notes** (bug 117, decided by the owner) are recognised by German and
  English phrase lists, `whatsapp.SYSTEM_NOTE_PHRASES`, matched only against the words before a
  line's first ": ", never against a message's text, so "Anna: Bob hat die Gruppe verlassen:
  schade" stays Anna's. A phrase is added there, with a case in
  `tests/test_chat_text_integrity.py`.
- **Two exports in one folder** (bug 117) are refused, every one named, with how to import one. When
  a folder holds several `.txt` files, only those holding a WhatsApp header count, so a text
  attachment beside an export is not a second export.
- **The escape** (bug 129, decided by the owner, `acquire/chat/body_lines.py`). When a body is
  written, a line of a message's text that begins with a bracketed minute, or that is exactly a
  context marker, gets one more backslash in front; a reader removes exactly one. It is
  reversible, visible and adds no invisible character, and a body that needed no escape is
  written byte for byte as before. `speaker_of_quote` takes no name from an escaped line, and the
  Telegram fingerprint from bodies now equals the export's.
- **Context markers** (bug 137). A burst's context block is found only by marker *lines*, through
  one locator, `context_block.context_bounds`, which both `split_context` (the model's prompt,
  `budget`) and `chat_spans` use. Before, a marker's words anywhere in a message moved the block
  the model may not extract from. A frozen copy of the old function in the tests shows every body
  the current writer produces splits exactly as before.
- **A mail's attachments** (bugs 100 and 101). `unit_metadata.json` gains `attachments_digest`, one
  digest over every attachment's declared name and decoded bytes, inline images included, in no
  particular order. `content_digest` and `message_identity` keep their meaning, because every
  export on disk stores them and redefining either would fork every re-export. A folder is reused
  only when both digests agree; for a folder exported before the field, the digest is read from
  its own `email.eml`, and a missing or unreadable one does not block the reuse. `dedupe` treats a
  group whose attachments differ, or could not be read, as a conflict and says why. The payload
  rule is `attachments.attachment_payload`, shared by the writer and the digest.
- **OpenDocument notes** (bug 90). A note or comment is a mark where it stands (`[^1]`, `[^e1]`,
  `[^c1]`) and its text appears once at the end under `## Footnotes`, `## Endnotes` and
  `## Comments`, as the `.doc` and RTF readers already did; a comment keeps its author.
  **Tracked deletions** (bug 136) are not read; inserted text stays.
- **Bug 109.** `precision` is no longer part of `event_key`: it is a claim about `date`, which is.
  The merged record keeps the precision its date supports, whichever chunk carried it, and never
  "the finer one".
- **Bug 91.** For a mail's `message_body.txt`, a quote the file does not hold verbatim is also
  looked for in each quoted block's marker-free text (`Span.plain`, from the cutter attribution
  uses), one block at a time and by the same rule. Only the verdict can come from there, so
  near-miss grading is unchanged, and a quote joining the reply to the quoted line below it still
  fails. `corpus correct --add` and every place that re-checks an added record use the same rule
  (`verify.quote_occurs_in_file`), so the operator and the verifier cannot disagree.

Four agents made the changes, one area each with disjoint files, and three were sent back for
more: the mail agent to close the gap its first version left for folders exported before the
field (they would still have been overwritten), the convert agent to fix the calendar, PDF and
tracked-change cases it had found, and the chat agent to make its decoder and the converter's one,
because the converter's whole-file fallback turned a UTF-8 file with one stray byte into mojibake,
and then to anchor the context markers it had found unanchored.
Each change was read by hand, the decoder probed with fresh inputs, and the full suite run on the
whole tree. Every fix is pinned by tests that fail on the old code; they are named in each bug
entry and in the test modules `test_chat_text_integrity.py`, `test_convert_text_decoding.py`,
`test_imap_attachment_identity.py`, `test_structured_merge.py`, `test_verify_added_quotes.py` and
`test_context_block.py`.

## What an archive needs

All of it is the owner's run, after module 9 ([`DECISIONS.md` → Next](../DECISIONS.md#next)):

- `convert --force --only pdf,odt,fodt,ics,txt,md,html,htm`: sidecars of OpenDocument files with
  notes, comments or tracked deletions, of text files and calendars that were not UTF-8 (or had a
  UTF-8 byte-order mark), and of PDF annotations change.
- `import-chat --refresh --reparse` for a WhatsApp chat whose first eight messages hold a system
  note with a colon, an export that was not UTF-8, or a chat holding an escaped line. Its
  fingerprint or a burst's body changes, so a plain refresh reports it as changed; the re-parse
  rewrites it. Until then `nest --exports` will not match such a chat.
- `reverify`, `render` and `index` apply bug 91 without the model; added records citing a wrapped
  quote stop dangling. A unit already stored with a bug-109 pair stays an `--only-repair` target
  until it is analysed again, which module 9's re-run does for every unit.
- Mail exported from now on records `attachments_digest`; nothing backfills it, and nothing needs
  to.

## What it deliberately left alone

- **Invoices already lost.** A second attachment that replaced a first `email.eml` before this wave
  cannot be recovered; the attachment files may survive beside it as `rechnung_2.pdf`.
- **One folder per identity.** The identity index points at the last folder of an identity, so if
  the first of two invoices is fetched again under a new UID it is compared with the second,
  refused, and given a third folder: an extra copy, never a loss, and `dedupe` reports it.
- **`reverify` does not collapse a stored bug-109 pair.** Bug 51 keeps stored duplicates as the
  `--only-repair` signal, and a stored pair cannot be told apart from a repetition that crowded
  out other facts.
- **iOS system notes** written under the group's or the contact's name still read as that name's
  messages. Recognising them changes the fingerprint of nearly every iOS export, so it was put to
  the owner, who decided on 15 November to recognise them. That, with [bug 116](../bugs/index-and-chat.md)
  (WhatsApp messages sorted by time, decided the same day), is the rest of module 3, in the same
  re-parse.
- **`plain.py` ignores an HTML `<meta charset>`**, and CSV is decoded by MarkItDown. The `.doc`,
  RTF and Word 97 readers mark an unreadable byte with U+FFFD, which is visible, and were left.
- **Not checked on real files.** No real Windows text file, phone export, LibreOffice document
  with change tracking or archive was used; by rule, every test is synthetic.
