# Bugs — Extraction

Findings scoped to the attachment-to-Markdown conversion stage — the `convert/` registry, sidecar naming and discovery in `archive/storage.py`, and `conversion_history.json`. Part of the bug tracker split described in
[`docs/bugs/README.md`](README.md) — see that index for the full status/severity summary
across all areas and for the cross-area "Recurring patterns", "Suspected but unproven",
and "Cleared" sections. Bug numbers are preserved from the original audits and are not
renumbered here; within a status/severity group they appear in numeric order.

**In this file:** Fixed: 14 · **Total: 14**

---

## Fixed

### Low

#### 138. An imported Markdown document that is not UTF-8 loses its other bytes without a word

**Severity:** Low · **Status:** Fixed ([wave 116](../waves/116-what-each-module-left-was-still-on-the-list.md)) · **Location:** `src/email_to_disk/archive/storage.py` — `analysable_inputs`, the `md_file.read_text(encoding="utf-8", errors="ignore")` line — found while checking [bug 104](extraction.md) ([wave 113](../waves/113-a-date-its-own-quote-contradicted-was-filed-anyway.md))

**Mechanism.** A `.md` that `import-files` brought in is an input in its own right: `convert`
writes no sidecar for Markdown, so the stages read the file itself, as UTF-8 with every byte that
is not UTF-8 dropped. [Wave 111](../waves/111-the-text-the-model-read-was-not-the-text-that-was-there.md)'s
decoder (`archive/text_decoding.py`), which reads a non-UTF-8 `.txt` or chat export and says so,
is not used here.

**Reproduction.** A unit holding only `Notizen.md` with the cp1252 bytes of "Größe: 12 €, fällig am
3. März" gives `analysable_inputs` the text "Gre: 12 , fllig am 3. Mrz": the amount's currency and
the month name are gone, and nothing is printed.

**Not a regression.** The line has read this way since Markdown became an input
([feature 12](../features/12-text-and-markdown-as-input.md)); wave 113 moved it into
`analysable_inputs` unchanged. The body beside it reads the same way on purpose: the pipeline
writes `message_body.txt` itself, always as UTF-8.

**Fix options.** (a) Read an input `.md` through `text_decoding`, and print what it did, as
`convert` does. It changes the text the model reads, so it lands before module 9's re-run, and an
archive needs `summarize --redo-changed-sources` for the units it changes, which nothing detects
today. (b) Leave the read and make `report` name the files that are not UTF-8. **Decided 17 November: (a)**, in module 7 of [`DECISIONS.md` → Next](../DECISIONS.md#next).

**Acceptance.** The reproduction above reads "Größe: 12 €, fällig am 3. März", and the run says
the file was read as cp1252.

**Fixed** as (a): `analysable_inputs` reads an input `.md` through `text_decoding` and says once
per file and run what it did: `Note: <unit>/Notizen.md is not UTF-8; read as cp1252 (fallback);
5 byte(s) were not UTF-8, the first on line 1.` The reproduction now reads exactly the sentence
above (re-run by hand on 17 November). A UTF-8 `.md` that opens with a byte-order mark loses the
mark, silently. The model now reads different text for such a unit, and nothing marks it changed:
module 9's full re-run covers it ([`UPDATING_ARCHIVE.md`](../../UPDATING_ARCHIVE.md)).

### Medium

#### 104. `report` and `load_unit` disagree about whether a folder holds analysable text

**Severity:** Medium · **Status:** Fixed ([wave 113](../waves/113-a-date-its-own-quote-contradicted-was-filed-anyway.md)) · **Location:** `src/email_to_disk/analysis/report.py` — `has_analysable_text`; `src/email_to_disk/archive/storage.py` — `analysable_inputs`, `ArchiveStorage.load_unit` — filed from the [22 August audit](../AUDIT-2026-08-22.md#ext-3) (EXT-3)

The audit found that `has_analysable_text` left out the acquisition record that `load_unit`
consults, so `report` and the stages could count a folder differently. `report` was taught to read
the record ([wave 89](../waves/89-the-model-read-its-own-translation.md), the 28 September
review's RV3), and [bug 97](export.md), found while checking it, is fixed. The two still disagreed
about a document named `NOTES.MD`, which `report` counted and `load_unit` did not read, and about
a body with no UTF-8 in it, which `report` counted as text and `load_unit` read as empty.

**Fix.** One definition: `storage.analysable_inputs(unit_dir, translation_languages, metadata)`
yields every input a stage reads, lazily. `load_unit` collects all of it, and
`has_analysable_text` asks only whether there is a first one, so they cannot disagree again. A
`.md` is Markdown in any case (`storage.is_markdown_name`), and `find_markdown_files`, which
`translate` walks, uses the same rule, so a `NOTES.MD` is analysed and translated; a directory
named `*.md` is skipped. A name shaped like a translation in capitals (`Bericht_German.MD`) is a
document, because this pipeline only writes a lowercase `.md`. Pinned in
`tests/test_analysable_inputs.py` (`test_report_and_load_unit_agree`) and
`tests/test_markdown_case.py`, which fail on the old code.

**Left.** `index/build.py`'s `_document_role` keeps its own copy of the input rule, and
`NOTES.md` beside `NOTES.MD` on a case-sensitive file system both translate to
`NOTES_German.md`; see wave 113's "deliberately left alone".

#### 90. The OpenDocument converter glues a note into the paragraph that anchors it, then repeats it

**Severity:** Medium · **Status:** Fixed ([wave 111](../waves/111-the-text-the-model-read-was-not-the-text-that-was-there.md)) · **Location:** `src/email_to_disk/convert/opendocument.py` — `_inline_text` (lines 56-76) and `_render` (lines 133-157) — found while building [feature 40](../features/40-who-said-it-and-when.md)'s letter cues against the `letter.fodt` fixture, and filed rather than fixed there ([wave 95](../waves/95-the-record-knew-who-sent-the-message-not-who-wrote-the-sentence.md))

**Mechanism.** Two functions each do the right thing for a paragraph and the wrong thing for a note:

- `_inline_text` collects a paragraph's text by recursing into every child that is not a line break, a tab or a space run: `else: parts.append(_inline_text(child))`. A `text:note` (a footnote or endnote) is such a child, so its citation mark and its whole body become part of the paragraph that anchors it. So is an `office:annotation` (a comment): its author's name and its text.
- `_render` walks `body.iter()` and renders every `text:p` that is not inside a list or a table. The paragraph inside `text:note-body`, and the one inside `office:annotation`, is such a `text:p`, so it is rendered again as a paragraph of its own.

**Evidence.** On the repository's own fixture, `OpenDocumentConverter().to_markdown(Path("tests/fixtures/files/letter.fodt"), None).text` returns, among its blocks:

```
hiermit kündigen wir zum 30.06.2018 – fristgerecht1Gemäß § 573c BGB.. Die „Kaution“ von 1.500 € wird verrechnet.

Gemäß § 573c BGB.
...
Siehe die Hinweise.A. PrüferBitte prüfen.

Bitte prüfen.

Mit freundlichen GrüßeniEndnote: Kopie an die Hausverwaltung.

Endnote: Kopie an die Hausverwaltung.
```

The footnote, the comment and the endnote are each glued to their anchor and each printed a second time. The `.doc` reader renders the same letter, saved by LibreOffice, as `Mit freundlichen Grüßen[^e1]` with the text under an `## Endnotes` heading (`LETTER` in `tests/test_doc_converter.py`), so one letter reads two ways depending on the format it was saved in.

**Effect.** The model reads each note twice, and the first time inside a sentence it is not part of. The letter's closing is not recognised: `archive.letter_cues._closing("Mit freundlichen GrüßeniEndnote: Kopie an die Hausverwaltung.")` returns `None`, because a closing formula may not run into a letter. So a name under it is not read as the author. Checked with `letter_cues` on both shapes, with an `Anna Schmidt` line added under the closing: the OpenDocument rendering reads `author=None`, the `.doc` rendering reads `Anna Schmidt`.

**Not a regression.** `_inline_text` and `_render` are unchanged since [feature 32](../features/32-opendocument-extraction.md) introduced them. `git log -S"_inline_text" -- src` finds only `5c18e81`, `git log -S"note-body" -- src` finds nothing (the converter has never named a note), and the diff of the file between `5c18e81` and now is the `Extractor` to `Converter` rename and nothing else. The fixture that shows it arrived with [wave 93](../waves/93-a-doc-is-whatever-the-sender-called-one.md).

**What it contradicts.** No rule: [feature 32](../features/32-opendocument-extraction.md) records none for notes, and no test pins the glued output. What it departs from is the `.doc` and RTF readers ([feature 39](../features/39-reading-doc-ics-and-zip-attachments.md): "footnotes, endnotes and comments (as Markdown footnotes, attached where they were referenced)"), which are the precedent in the tree.

**Fix, as options.**

- **Render notes as the `.doc` reader does**: a `[^n]` mark at the anchor, and the note's text under `## Footnotes`, `## Endnotes` and `## Comments` at the end, with `text:note` and `office:annotation` skipped by `_inline_text` and by the paragraph walk in `_render`. Precedent: `convert/word97.py` and `convert/rtf.py` (`_NOTE_HEADINGS`). This is the recommended one: the note text reaches the model once, where it was written about.
- **Skip both subtrees.** Smaller, and it drops the note text, which is why it is the second choice: [feature 34](../features/34-pdf-comment-anchoring.md) exists because a comment without the sentence it is about is worth little, and the reverse is true of a note the model never sees.
- Must not change: headings, lists, tables and the page count (`tests/test_opendocument.py`), and the expected text of the `.doc` reader (`tests/test_doc_converter.py`).

**Acceptance check.** A test over `tests/fixtures/files/letter.fodt` that asserts `"Endnote: Kopie an die Hausverwaltung."`, `"Gemäß § 573c BGB."` and `"Bitte prüfen."` each occur exactly once in the output, that neither `GrüßeniEndnote` nor `fristgerecht1Gemäß` occurs, and that `letter_cues` reads the closing. `tests/test_letter_cues.py::test_a_letter_written_in_libreoffice_reads_as_its_salutation` pins `author=None` for all three renderings of that letter, which has no name under its closing, and stays green. Run `uv run pytest -q tests/test_opendocument.py tests/test_letter_cues.py tests/test_doc_converter.py`.

**Pages to update when it is fixed.** This entry and the counts in [`README.md`](README.md); a wave. [Feature 32](../features/32-opendocument-extraction.md)'s *What shipped* only if the note rendering is a decision it should record. An archive already holding `.odt` sidecars keeps the glued text until `convert --force --only odt`, then `summarize --redo-changed-sources`, as bug 50's fix needed.

**Guardrail.** Reproduce with the fixture and `make test`. Do not run `convert` over a real archive for this.

**Fixed** (13 November 2026), by the recommended option. `_inline_text` leaves a `text:note` or an `office:annotation` as a mark (`[^1]` for a footnote, `[^e1]` for an endnote, `[^c1]` for a comment) and does not recurse into it; an empty note leaves no mark. `_render` skips every heading, paragraph, list and table inside a note or comment, and writes each note's text once at the end under `## Footnotes`, `## Endnotes` and `## Comments`. A comment keeps its author, as the RTF reader's does (`[^c1]: A. Prüfer: Bitte prüfen.`), so `letter.fodt` now ends as the `.doc` rendering of that letter does. The parent map is built once per document rather than once per paragraph. Pinned in `tests/test_opendocument.py` by `test_each_note_in_the_libreoffice_letter_is_read_once_and_apart_from_the_body` (the acceptance check), `test_the_letters_closing_is_read_so_a_name_under_it_is_its_author`, `test_a_note_is_marked_where_it_stands_in_a_heading_a_list_and_a_table` and `test_a_note_of_several_paragraphs_is_one_entry_and_an_empty_one_leaves_no_mark`. The archive re-run is as above: `convert --force --only odt`, then `summarize --redo-changed-sources`, both the owner's.

#### 103. Encoding fallbacks corrupt text without saying so

**Severity:** Medium · **Status:** Fixed ([wave 111](../waves/111-the-text-the-model-read-was-not-the-text-that-was-there.md)) · **Location:** `src/email_to_disk/convert/base.py` (the text reader's fallback); `src/email_to_disk/acquire/chat/importer.py` (`_chat.txt` read with `errors="ignore"`) — filed from the [28 September review](../AUDIT-2026-09-28.md#rc17) (RC17)

A cp1252 `€` and `„“` come out as control characters; a UTF-16 `.txt` is read as text with a NUL
between every character; and a WhatsApp `_chat.txt` is read with `errors="ignore"`, so bytes that
do not decode are dropped. Each is text the model then reads, and nothing records that it was
damaged.

**Fixed** (13 November 2026). One decoder, `archive/text_decoding.decode_text`, reads every text file `convert` reads (`.txt`, `.md`, `.html`; `.ics` line by line) and every chat export. A byte-order mark decides (UTF-32 before UTF-16, whose mark it begins with); UTF-16 without one is recognised by its NUL pattern; otherwise strict UTF-8, and failing that UTF-8 where it is UTF-8 with only the bytes that are not read as cp1252, and cp1252's five undefined bytes written as a visible `\x81`. One stray byte costs only itself, never the lines around it. It never raises and says what it did: `convert` on the progress line (`read as cp1252 (fallback)`), `import-chat` as a warning naming the file, the byte count and the first line. PDF annotation strings are read as PDFDocEncoding (ISO 32000-1 table D.2, checked in a test against pdfminer's table) rather than latin-1. Pinned in `tests/test_convert_text_decoding.py` and `tests/test_chat_text_integrity.py`. Sidecars of such files change on the owner's next `convert --force`; a chat export that was not UTF-8 needs `import-chat --refresh --reparse`.

#### 136. Text a tracked change deleted is read as body text in an OpenDocument file

**Severity:** Medium · **Status:** Fixed ([wave 111](../waves/111-the-text-the-model-read-was-not-the-text-that-was-there.md)) · **Location:** `src/email_to_disk/convert/opendocument.py` — `_render` — found while fixing bug 90, the same mechanism in another container

**Mechanism.** A document saved with change tracking keeps the text a deletion removed under `text:tracked-changes/…/text:deletion`, as `text:p` elements, and the change's comment under `office:change-info`. `_render` walked every `text:p` outside a list or a table, so it read both as paragraphs of the document.

**Evidence.** A synthetic `.fodt` with one tracked deletion of "DELETED SENTENCE." and a body paragraph "Kept text." converted to `DELETED SENTENCE\n\nKept text.`.

**Effect.** The model read, as part of the document, a sentence its author had deleted, with nothing to tell it apart.

**Not a regression.** `_render`'s walk is unchanged since [feature 32](../features/32-opendocument-extraction.md), as bug 90 records.

**Fixed** (13 November 2026). `_render` skips `text:tracked-changes` as it skips notes (`_NOT_BODY`). An insertion lives in the body between empty `text:change-start` and `text:change-end` marks and stays. Pinned by `tests/test_opendocument.py::test_text_a_tracked_change_deleted_is_not_read_and_inserted_text_is`. Not checked against a document LibreOffice itself saved with change tracking; the test's XML follows the structure the ODF specification gives.

### High

#### 53. A backfill `convert` stamped every OCR'd sidecar as text-layer, and hid the evidence

**Severity:** High · **Status:** Fixed · **Location:** `src/email_to_disk/convert/driver.py`, `src/email_to_disk/analysis/report.py` — found by chasing a `records_from_ocr` count that fell from 34 to 0 between two `report` runs on the owner's archive

Recording *skipped* conversions in the sidecar manifest is a deliberate feature: it lets one
`convert` backfill an existing archive without re-extracting a single document
([feature 2](../features/02-sidecar-provenance-tracking.md)). But a skip runs no extractor, so the
`ExtractionResult` it carries is `ExtractionResult.skipped(...)` — whose `used_ocr` is the
dataclass default, `False`. That default means **"not measured"**, and the driver wrote it into
the manifest as though it meant "measured, and it was not OCR".

**The second half is what makes it destructive.** `_ocr_derived_sources` in `report.py` asks the
manifest first and then scans only the sidecars the manifest does *not* mention — on the sound
principle that a recorded value beats a heuristic. So a fabricated `used_ocr: false` did not merely
add a wrong row: it **suppressed the `<!-- Page N (OCR) -->` markers in the sidecar's own text**,
which were sitting there saying the opposite.

**Measured on the owner's 2021-08 folder**: 11 sidecars, all recorded `used_ocr: false`, and **7 of
them carry OCR markers**. 49 of 84 stored records rest on those sidecars. `report` had been
answering "how many of these facts come from OCR?" with a confident zero.

This is the project's recurring shape — an unknown written down as a negative — in the one place it
had just been engineered out. Feature 25 got the same question right for `inference_local` (None is
not False); the sidecar manifest got it wrong for `used_ocr` in the same pass.

**The fix.** A skip now derives `used_ocr` from the sidecar's own markers via
`provenance.sidecar_shows_ocr`, which is the only honest source available when no extractor ran —
and is exactly what the suppressed fallback was reading. The regex moves to `provenance.py`, so the
extractor and the reporter share one definition instead of two. A conversion that actually ran is
unaffected and still records what the extractor knew.

**It repairs itself.** Because the value is now derived on the skip path, an ordinary
`email-pipeline convert` over an affected archive rewrites the manifests correctly — no `--force`,
no re-OCR, no model calls. Regression test: convert a scanned PDF, delete the manifest to simulate
an archive converted before manifests existed, convert again, and assert the skip records `True`.
It fails without the fix.

The reader half of the same lie — `report` trusting a recorded False and skipping
the markers — is [bug 63](#63-a-recorded-false-still-hid-the-ocr-markers-in-report).


#### 63. A recorded False still hid the OCR markers in `report`

**Severity:** High · **Status:** Fixed · **Location:** `src/email_to_disk/analysis/report.py` — sequel to bug 53; found when re-reading `_ocr_derived_sources` after the wave-17 writer fix

Bug 53 repaired the *writer*: a skip now derives `used_ocr` from
`sidecar_shows_ocr`. The reader remained broken. `_ocr_derived_sources` treated *presence* in
the manifest as reason to skip the marker scan — on the sound principle that a recorded value
beats a heuristic. A lying `used_ocr: false` (any archive converted before the wave-17 fix)
therefore returned `set()` even when the sidecar contained `<!-- Page 1 (OCR) -->` on every
page. The bug is the writer half's mirror: bug 53 was an unknown written as a negative in the
write path; bug 63 is that same negative being trusted unconditionally in the read path.

**The fix is a union.** A manifest row that records True counts without scanning. Markers in
the sidecar text count regardless of what the row says — a False with markers is still OCR.
A False with no markers is still not OCR. `record.source.file` is NFC-compared on lookup so
APFS NFC/NFD ambiguity does not create a second absence. An unrepaired archive no longer needs
`convert` to re-run before `report` can tell the truth.

Pinned by `test_a_recorded_false_does_not_hide_the_markers_in_the_sidecar`. See
[wave 40](../waves/40-a-recorded-no-hid-the-page-that-said-otherwise.md).

#### 50. A page scanned sideways is OCR'd into fluent nonsense, and nothing downstream can tell

**Severity:** High · **Status:** Fixed · **Location:** `src/email_to_disk/convert/image.py`, `src/email_to_disk/convert/pdf.py` — found by the owner in a sidecar produced during the 423-message run

Both OCR paths called `pytesseract.image_to_string(image, lang=...)` with Tesseract's default
page-segmentation mode, which performs **no orientation detection**. A page fed through a scanner
rotated 90 degrees therefore produced confident, fluent nonsense:

```
"Bijoe} Ziseyy sıq Is! YNZ 00'052) UOA Benag Jap :g
```

Reproduced exactly on a synthetic page rendered upright and turned 90 degrees.

**Why it is worse than a bad conversion.** Nothing downstream can distinguish this from a badly
printed fax. It is not empty, so [feature 4](../features/04-extraction-coverage-reporting.md)'s
extraction outcomes call it recovered text; it reaches the model as the document's contents; and
any event the model manufactures from it carries a quote that *verifies*, because the quote really
is in the sidecar. The verification pass checks that a claim matches its source, not that the
source means anything.

**Two mechanisms were needed, and the second is what makes the first safe.**

`ImageOps.exif_transpose` applies the orientation a file declares — viewers honour that tag and PIL
does not, which is how a photographed document can look upright everywhere except here.

For pixels that are genuinely sideways, Tesseract's OSD proposes an angle. **Its own confidence
cannot be used to decide whether to act on it:** measured, a *correct* detection on a sparse page
scored 3.77 while an *incorrect* detection on a downscaled page scored 4.91, so no threshold
separates them. What does separate them is the OCR itself — mean per-word confidence measured 95.0
upright against 40.2 rotated on a dense page, and 95.2 against 40.4 on a sparse one, a gap that
holds regardless of how much text the page carries. So the rotation is applied, both readings are
measured, and the turned one is kept **only if it is better by a margin**.

That asymmetry is deliberate and is the same one that shapes `identity.py`: turning an upright page
manufactures garbage where there was none, while failing to turn a sideways one only leaves garbage
that was already there. A wrong proposal now costs time and changes nothing.

**Cost.** One detection pass per OCR'd page, about 50% on top of the OCR — and only on pages that
reach OCR at all, never on a PDF with a text layer. A page that already reads well skips both the
detection and the second OCR. `extraction.ocr_auto_rotate` turns it off.

**Not fixed retroactively.** Sidecars already written from rotated pages hold the nonsense and are
byte-identical to what `convert` would produce for them, so nothing re-converts them on its own.
Re-run `convert --force` (optionally `--only png,jpg,pdf`) to redo them, then `summarize
--redo-changed-sources` to re-analyse the messages whose text changed.

### Critical

#### 19. `is_generated_markdown` misclassifies genuine legacy sidecars as translations and drops their text

**Severity:** Critical (was) · **Status:** Fixed, verified in current source

Rule 3 used to strip the last `_segment` from a sidecar's stem and, if the remainder named an existing sibling `.md`, call it a translation — which fired on ordinary legacy-named attachments (`Angebot_final.pdf`/`.md`) whose names merely differed by an underscore suffix, including names the exporter's own collision-suffix (`unique_path`) produces.

Current source (`archive/units.py`, rule 3 of `is_generated_markdown`) now requires the derived-from candidate to itself demonstrably be a sidecar, via `_sidecar_sources` and `_is_superseded_legacy_sidecar`, rather than merely sharing an underscore-split prefix. All three original repro cases now keep every file:

```
Rechnung.pdf + Rechnung_2.pdf (exporter's own collision suffix): analysed = ['Rechnung.md', 'Rechnung_2.md']   (was: only Rechnung.md)
Angebot.pdf + Angebot_final.pdf (legacy sidecars):                analysed = ['Angebot.md', 'Angebot_final.md']  (was: Angebot_final.md dropped)
Vertrag_German.md (legacy name + language suffix):                analysed = ['Vertrag_German.md']               (was: dropped entirely)
```

These rules are now also the translator's fallback rather than a second, divergent
implementation — `translator._looks_like_translation` delegates here (see
[bug 1](translator.md)). Probe: `probe-export/p11.py` (adapted).

### High

#### 3. `OfficeExtractor`'s container check accepts any valid ZIP, not just a real OOXML document

**Severity:** High (was) · **Status:** Fixed, verified in current source

The module's own docstring said the `zipfile.is_zipfile(path)` guard existed to stop MarkItDown's
lenient plain-zip fallback from "happily succeeding" on garbage, but `is_zipfile` only answers "is
this a zip." Any well-formed non-Office ZIP passed the guard, was converted, and was recorded as a
normal success (`ok=True`, extractor `"office"`, no error) whose content was a listing of the
zip's internal filenames.

Current source adds `_looks_like_ooxml` (`convert/office.py:34-55`), which opens the archive
and requires two things of its part list: `[Content_Types].xml` (`:52`), which every part-based
OOXML container must carry, and the main part for the suffix the file claims —
`word/document.xml`, `xl/workbook.xml` or `ppt/presentation.xml`, from `_MAIN_PART_BY_SUFFIX`
(`:27-31`) — checked at `:54-55`. A suffix not in that map falls back to the `[Content_Types].xml`
test alone rather than failing closed on a format the map has not heard of.

The placement matters as much as the check: `to_markdown` (`:62-68`) refuses **before** MarkItDown is
called at all, so the lenient converter chain is never reached and cannot produce its zip-listing
"success". A rejected file gets an ordinary failed record with a message that names all three
possibilities it cannot distinguish between:

```
Not a readable Office document (invalid, truncated, or not a genuine OOXML container for this file type)
```

Probe: `probe-extract/probe10_valid_zip_not_office.py`.

### Medium

#### 9. Attachment names that are only an extension, or only dots, lose their suffix and are never converted

**Severity:** Medium (was) · **Status:** Fixed, verified in current source

`clean.lstrip(". ").rstrip(" .")` stripped the leading dot that makes a name an extension, so
`.pdf` became the extensionless `pdf`; `find_convertible_attachments` dispatches on `Path.suffix`,
so the file was silently never handed to an extractor.

Current source (`archive/email_tools.py`) keeps the dot-stripping — it is what stops a hidden file or
a `..` traversal component — and then repairs the one case where it costs a suffix: if the original
started with a dot, the stripped result contains no dot of its own, and the whole thing matches
`_EXTENSION_PATTERN`, the name is given the stem `EXTENSION_ONLY_STEM = "attachment"`
instead of losing its extension. Verified by calling `EmailTools.sanitize_filename`
directly:

```
'.pdf'    -> 'attachment.pdf'    (was: 'pdf', extensionless, never dispatched)
'..pdf'   -> 'attachment.pdf'
'.docx'   -> 'attachment.docx'
'.tar.gz' -> 'tar.gz'            (unchanged: the strip cost it nothing)
'.....'   -> 'Untitled'          (unchanged, and correct: there is no suffix to preserve)
```

The `.....` case still yields `Untitled` and that is the right answer — a name made only of dots
names no extension, so there is nothing for the repair above to re-attach. The entry originally
listed it alongside the others; only the extension-only half was a defect. Probe:
`probe-export/p6.py`, `p7.py`.

#### 11. Broken symlinked attachments are completely invisible — not converted, not counted, not reported as failed

**Severity:** Medium (was) · **Status:** Fixed, verified in current source

`Path.is_file()` follows a symlink and returns `False` for a broken one, so the entry was dropped
before any extractor saw it — not in `all_files`, never in `total_found`, never recorded as
`"failed"`, unlike every other failure path in this codebase.

Current source admits the entry into discovery instead of filtering it out, then lets it fail
normally. `is_broken_symlink` (`archive/conversion.py`) is the predicate; `_is_convertible_entry`
is what `find_convertible_attachments` now filters on in place of the bare
`p.is_file()`. `_stable_path` (used from that walk) is the detail that makes the resulting
message useful: `resolve()` on a dangling link reports the *target*, a name that exists nowhere,
so a broken link is reported under its own path. `convert/driver.py:64-76` then produces the
failed `ConversionRecord`, naming the target via `os.readlink` rather than letting the extractor
report an unhandled read error.

```
invoice.pdf -> symlink to a file that doesn't exist, alongside a real normal.pdf
find_convertible_attachments() -> ['invoice.pdf', 'normal.pdf']   (was: ['normal.pdf'], total_found 1)
```

Probe: `probe-extract/probe5_symlink.py`.

#### 52. `conversion_history.json` records absolute paths, so moving the archive invalidates it

**Severity:** Medium · **Status:** Fixed — retired in [wave 31](../waves/31-the-history-named-a-machine-not-an-archive.md) (DECISIONS #4)

`ConversionRecord.source_path` and `.sidecar_path` were written as `str(path)` from an absolute
walk base, so every record named a location on the machine that produced it — silently about
nothing after any move or rename.

**The fix is retirement, not repair.** `save_history` / legacy migration /
`ConversionRecord.from_dict` / `schema_version` are removed from `storage.py`. The write path
is gone. `ArchiveStorage.load_history` reconstructs the same picture from attachments + manifests
via `relative_to_root`, so paths are archive-relative by construction and a planted leftover file
cannot inject stale absolute paths.

**The fields the history uniquely held** (`page_count`, `error_message`) moved onto
`SidecarRecord` in `.sidecars.json`. Failed attempts are now recorded under the intended sidecar
name; `written_sidecars()` is the classifier — a `"failed"` row is not a claim, and the sidecar
file must exist to count. `read_manifest` stays raw so `stats` can see failures.

**Leftover files are not deleted.** Both names (`conversion_history.json`,
`pdf_conversion_history.json`) remain in `PIPELINE_OUTPUT_NAMES` so a leftover in an existing
archive is not treated as an attachment to convert. `MANIFEST_VERSION` is not bumped — existing
manifests are valid without migration.

**Not a defect: `unit_metadata.json`'s `source_path`.** It is absolute on purpose — it points
*outside* the tree at a folder the pipeline does not own and never writes to.

#### 64. Two Unicode spellings of one filename looked up as two different manifest keys

**Severity:** Medium · **Status:** Fixed · **Location:** `src/email_to_disk/archive/email_tools.py`, `src/email_to_disk/archive/provenance.py` — found by probing APFS NFC/NFD behaviour

On APFS, writing NFC `Café.pdf` makes the NFD spelling resolve to the same inode — `exists()`
returns True, `open()` succeeds. `unique_path` already did not overwrite when called with an
NFD name (it saw the file as present and produced a `_2` suffix). The hole was lookup:
the manifest key was NFD while `iterdir` returns NFC, so the two strings compared unequal and
the manifest row appeared absent. A sidecar whose attachment was written under one form
therefore reported as unrecorded when the other form was used, defeating the provenance
record's purpose on affected names.

**The fix is `normalise_filename` → NFC**, applied at six boundaries in `email_tools.py` and
`provenance.py`: end of `sanitize_filename` (before the length check), start of `unique_path`,
`read_manifest` keys, `merged_manifest` incoming keys, `recorded_sidecar` lookup, and the
NFC comparison in `_ocr_derived_sources` (bug 63's fix). Nothing already on disk is renamed.

**Not a casefold.** `Rechnung` and `rechnung` remain distinct. APFS case-insensitivity still
appends `_2` for a genuine collision; NFC normalisation closes only the visually-identical
byte-different case. German names and all other names that differ by more than Unicode
decomposition are unaffected.

Pinned by tests covering round-trip manifest lookup under both NFC and NFD input. See
[wave 40](../waves/40-a-recorded-no-hid-the-page-that-said-otherwise.md).
