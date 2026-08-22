# Bugs — Extraction

Findings scoped to the attachment-to-Markdown conversion stage — the `convert/` registry, sidecar naming and discovery in `archive/storage.py`, and `conversion_history.json`. Part of the bug tracker split described in
[`docs/bugs/README.md`](README.md) — see that index for the full status/severity summary
across all areas and for the cross-area "Recurring patterns", "Suspected but unproven",
and "Cleared" sections. Bug numbers are preserved from the original audits and are not
renumbered here; within a status/severity group they appear in numeric order.

**In this file:** Open: 1 · Fixed: 6 · **Total: 7**

---

## Open

### Medium

#### 52. `conversion_history.json` records absolute paths, so moving the archive invalidates it

**Severity:** Medium · **Status:** Open · **Location:** `src/email_to_disk/convert/driver.py` (the `ConversionRecord(...)` construction), `src/email_to_disk/archive/storage.py` (`ConversionRecord`) — raised by the owner

`ConversionRecord.source_path` and `.sidecar_path` are written as `str(path)`, and `path` comes
from `find_convertible_attachments`, which walks `base_path.rglob("*")` with an absolute
`base_path`. So every record in `conversion_history.json` names a location on the machine that
produced it:

```json
{"source_path": "/Users/someone/Mailbox_v3/2021-08/2021-08-04_.../Rechnung.pdf"}
```

**Why it matters here specifically.** The archive is *designed* to be movable — `SourceRef`'s
docstring says outright that a source reference is "a filename inside the email folder, never an
absolute path - the mailbox has to stay movable", and
[feature 14](../features/14-scale-sqlite-state-and-sharding.md) makes reconstruct-from-the-tree a
hard requirement. One file quietly opts out of that. Copy the mailbox to another machine, rename
the parent folder, or mount it at a different point, and every history record still points at the
old location: not an error, just silently about nothing.

**Two fixes, and they are separable.**

1. **Store paths relative to the file that records them.** Mechanical, and it makes the record
   mean the same thing wherever the tree is opened.
2. **Stop having one global history at all.** `conversion_history.json` is written once at the
   archive root, and `convert_attachments` calls `history.records.clear()` and rebuilds a record
   for every attachment on every run — so it describes only the latest run and is an O(attachments)
   rewrite each time ([feature 14](../features/14-scale-sqlite-state-and-sharding.md) records
   both). Meanwhile `.sidecars.json` ([feature 2](../features/02-sidecar-provenance-tracking.md))
   is already a **per-folder, merged, append-safe** record of exactly the same event, holding the
   extractor and the OCR flag, keyed by a filename that is relative by construction.

   So the durable answer is probably not "shard the history" but "retire it": the per-folder
   manifest is the record, and whatever `conversion_history.json` still uniquely provides
   (`page_count`, `error_message`, run-level counts for `stats`) moves onto the manifest or into
   the derived index. That is a design decision, not a patch, which is why this entry proposes it
   rather than doing it.

**Not a defect: `unit_metadata.json`'s `source_path`.** It is absolute on purpose — it points
*outside* the tree at a folder on the user's own disk that this pipeline does not own and never
writes to. A relative path there would be relative to nothing.

---

## Fixed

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

Current source (`storage.py:250`, rule 3 of `is_generated_markdown`) now requires the derived-from candidate to itself demonstrably be a sidecar, via `_sidecar_sources` (`:317`) and `_is_superseded_legacy_sidecar` (`:332`), rather than merely sharing an underscore-split prefix. All three original repro cases now keep every file:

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

Current source (`email_tools.py:71-85`) keeps the dot-stripping — it is what stops a hidden file or
a `..` traversal component — and then repairs the one case where it costs a suffix: if the original
started with a dot, the stripped result contains no dot of its own, and the whole thing matches
`_EXTENSION_PATTERN` (`:11`), the name is given the stem `EXTENSION_ONLY_STEM = "attachment"`
(`:20`) instead of losing its extension. Verified by calling `EmailTools.sanitize_filename`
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
normally. `is_broken_symlink` (`storage.py:300-302`) is the predicate; `_is_convertible_entry`
(`:305-316`) is what `find_convertible_attachments` now filters on (`:986`) in place of the bare
`p.is_file()`. `_stable_path` (`:319`, used from that walk) is the detail that makes the resulting
message useful: `resolve()` on a dangling link reports the *target*, a name that exists nowhere,
so a broken link is reported under its own path. `convert/driver.py:64-76` then produces the
failed `ConversionRecord`, naming the target via `os.readlink` rather than letting the extractor
report an unhandled read error.

```
invoice.pdf -> symlink to a file that doesn't exist, alongside a real normal.pdf
find_convertible_attachments() -> ['invoice.pdf', 'normal.pdf']   (was: ['normal.pdf'], total_found 1)
```

Probe: `probe-extract/probe5_symlink.py`.
