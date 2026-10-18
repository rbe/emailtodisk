# The same file was named four ways

Wave 98: every line a command prints names a file inside the archive by its path from
`--archive-dir`, and an OCR result is printed under one header that names the file once. Part of
the development log split described in [`docs/waves/README.md`](README.md).

---

The owner watched `convert` read one scanned photo and saw its long path twice, in two shapes
(18 October):

```
 🔍 Running OCR on image: <unit>/video.jpg...
❌ Error converting [<absolute path>/video.jpg]: OCR executed but no readable text was detected
```

Around it, the same attachment was named differently from one line to the next. Commands named
a file four ways:

- **Absolute**: `Error converting [...]`, the verbose `stats` lists, a loader's warning, the text
  of an `AnalysisReadError`. An absolute path puts the owner's home directory into every log that
  is pasted (see [feature 36](../features/36-a-diagnostic-bundle-instead-of-a-paste.md)).
- **Archive-relative**: what the archive *stores* (the records, since
  [bug 52](../bugs/extraction.md)) and a few lines that used `relative_dir`, which is relative to
  the directory its handle was opened on, so to the stream for an IMAP export.
- **`<unit>/<file>`** (or `<day>/<unit>`): the OCR header and `Processed UID n:`. Which message a
  scan belongs to was visible, which account and folder it was in was not.
- **The bare filename**: `Converted (OCR): video.jpg -> video.jpg.md`, `Still reading: scan.pdf`
  and a stream's warnings.

`summarize` also cut the name it printed at sixty characters, and a stream's warnings were
relative to the stream, so `2024-02-01/<unit>` where the archive says `work/INBOX/2024-02-01/<unit>`.

The owner's goal: "always show paths, filenames relative to … our `--archive-dir`". And, for OCR,
exactly two shapes, the header once and the result under it:

```
🔍 Running OCR on image: <archive-relative path>...
   ❌ OCR executed but no readable text was detected
```

```
🔍 Running OCR on image: <archive-relative path>...
   👍 Converted (OCR) to <file>.md
```

## What changed

- **One rule** (`archive/display.py`). `shown_path(path, archive_root)`: inside the archive, the
  path relative to its root, with `/` and never shortened; the root itself is `.`; a path outside
  it is returned as given. It is tried without resolving first, so a broken symlink in a unit is
  named as the entry sitting there and not its missing target, then resolved, so an archive
  reached through a symlinked directory still matches. This is for what a person reads. What a
  record stores is still `ArchiveStorage.relative_to_root`, whose fallback differs on purpose:
  a record must never hold an absolute path, and a line on screen should still say where an
  outside file is.
- **`convert` names every file by it** (`convert/base.py`, `sidecar.py`, `driver.py`, `pdf.py`,
  `image.py`). `display_path(path, settings)` is `shown_path` against `settings.output_dir`.
  The progress lines (`Converted`, `Unchanged`, `Error converting`, `Still reading`), the
  hand-edit lines of [wave 97](97-a-correction-lives-beside-the-analysis-it-corrects.md), the
  large-document note, the PDF warnings and the failed manifest write all use it. The sidecar a
  line points at (after `->` or `to`) stays a bare name: it sits beside its source.
- **An OCR header, and the result under it.** `announce_ocr` prints
  `🔍 Running OCR on {what}: <path>...` with no leading space, and the file's result is a
  continuation indented three spaces under it: `   👍 Converted (OCR) to <file>.md`,
  `   👍 Unchanged: <file>.md (re-extracted, same text)`, `   ❌ <reason>` or
  `   ❌ Could not write <file>.md: <reason>`. A continuation names the sidecar and not the source,
  which the header just named. A slow file's `Still reading:` notice sits between them and ends
  the continuation with `in 2 min 10 s`, as before.
- **Whether a header was printed is recorded for that path, not read from `used_ocr`.**
  `recording_ocr_headers()` collects the paths `announce_ocr` named while one extractor ran, and
  `_extract` returns whether *this* file is among them. `used_ocr` cannot say it, in both
  directions:
  - a ZIP sets `used_ocr` when one member was scanned, but the header named the *member*, so the
    ZIP's own line stands alone (`Converted (OCR in 2 of 5 files): <path> -> <zip>.md`);
  - a PDF with a text layer and some text-less pages ([wave 86](86-a-one-letter-change-was-still-a-verified-quote.md))
    prints a header for those pages, and `used_ocr` is false when OCR then reads none of them.
- **With several workers a failure names its file** (`extraction.workers > 1`). Another file's
  lines can come between a header and its result, and a failure is the one continuation that
  would otherwise name nothing: `   ❌ video.jpg: <reason>`. With one worker it stays the owner's
  two lines exactly.
- **A ZIP's members are named through the ZIP** (`convert/zipped.py`). A member is read from a
  temporary copy outside the archive, which `shown_path` cannot place. While it is read, the ZIP
  names the copy (`base.shown_as`, kept per worker thread) as `<the ZIP's archive path>/<member>`,
  through every ZIP of a nest: `…/Unterlagen.zip/inner.zip/Scan.pdf`. The "not read" line names the
  ZIP the same way.
- **`convert --verbose` and `stats --verbose`** print `FAILED / UNCONVERTED ATTACHMENTS:` (it was
  `…ATTACHMENT FULL PATHS:`), and that list, the hand-edited list and the list of attachments no
  extractor reads print the archive-relative record. A record is joined to the root before it is
  shown, so one an older version wrote as an absolute path inside the archive reads the same, and
  one outside it is shown in full.
- **Every other command's lines** (`archive/storage.py` and the callers).
  - `ArchiveStorage.archive_root` is `base_path`, unless a handle for one stream inside the archive
    (`<archive>/<account>/<folder>`) is given `settings.output_dir`. IMAP export and `reorganize`
    give it, so a stream's lines say `work/INBOX/…` and not a path from the stream.
  - `summarize` (`Analyzing:`, `Filing knowledge:`, `Leaving … untouched`, `Error processing`,
    `skipping …`) and `--explain` name the unit's path from the archive, untruncated.
  - `import-imap` prints `Processed UID n: <path>` and names the folder in `Failed UID`'s outcome
    and in the same-identity warning; `import-files`, `import-chat` and `import-url` print
    `Imported … -> <path>`; `translate`, `nest-mail`, `reorganize`, `index`, `query`, `relate`,
    `people --draft`, `diag` and `control` name what they read or wrote the same way.
  - The loaders that print or raise about a file (`store.load*`, `review`, `annotations`,
    `corrections`, `units`, `mime`, `report`, `ArchiveStorage.load_unit_metadata`) take an optional
    `archive_root`. Without one they print as they did, which is why a caller that has none still
    works.
  - `AnalysisReadError` (an `AnalysisStoreError`) no longer repeats the absolute path through the
    `OSError`'s own text: it names the file once (from the archive, where the caller passes
    `archive_root`) and then the reason.
  - The `nest-mail` refusal names its trees from the archive root. The workshop returns that same
    text as its 409 (`serve/importing.py`).
- **Tests.** `tests/test_shown_path.py` pins the helper (relative, relative root, the root, a
  symlinked archive, a broken symlink, outside). `tests/test_console_paths.py` pins the per-command
  lines; 11 of its 13 fail against the commit before, and the other two pin lines that were
  already right. `tests/test_convert_progress.py` pins both of the owner's shapes, the several-
  workers failure, a ZIP and a nested ZIP, a mixed PDF, and the slow notice between header and
  result. The full suite at the last of the three commits: 3421 passed, 20 skipped.

## What it deliberately left alone

- **The line that names the archive itself, import sources, config and Keychain paths.** Each is
  either the archive itself, which would print as `.`, or lies outside it, where the rule would
  return it as given. `Importing from '<source>' into '<archive>'` still prints both in full.
- **Everything stored.** Records and manifests were archive-relative already
  ([bug 52](../bugs/extraction.md)), and the `EXPLAIN` trace keeps its unit-relative labels on
  purpose: the screen names the file in the archive, the trace names it in the unit. A stored name
  does not take on a display rule.
- **The workshop's own warnings.** Its loader calls pass no `archive_root`, so they print as
  before: a file as given, or its name and folder.
- **Real Tesseract.** It never ran in this change. The OCR path is faked in the tests, as it is
  everywhere in the suite; `make test-ocr` is opt-in and was not run.
- **A mixed PDF whose OCR reads nothing.** It prints `   👍 Converted (Direct) to brief.pdf.md`
  under an OCR header. The sidecar does hold the text layer, so the line is true, and a test pins
  it. It was not made to say the OCR found nothing.
- **A line when a file starts.** Only OCR is announced, as in
  [wave 96](96-a-line-printed-when-a-file-was-done-looked-like-a-hang-on-the-one-before.md).
