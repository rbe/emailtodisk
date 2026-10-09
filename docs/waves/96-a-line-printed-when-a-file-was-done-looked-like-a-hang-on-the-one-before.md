# A line printed when a file was done looked like a hang on the one before

Wave 96: `convert` says which file it is still reading, and a ZIP's line says how many of its
files needed OCR. Part of the development log split described in
[`docs/waves/README.md`](README.md).

---

The owner watched `convert` stop at `Converted (OCR): Tiete.zip -> Tiete.zip.md` for a long time
and read it two ways, both wrong:

- **"A ZIP converted via OCR."** A ZIP is never OCR'd. Since
  [wave 93](93-a-doc-is-whatever-the-sender-called-one.md) each file inside goes to the converter
  for its type, and one scan among them set `used_ocr` on the whole result, which the line printed
  as a bare "OCR".
- **"It is waiting at this line."** `convert` prints a file's line when the file is *done*, and
  nothing when the next one starts. The wait was the next file, most likely another scan, while
  the screen still showed the line before it.

## What changed

- **A slow file says so** (`convert/sidecar.py`). A file still being read after
  `SLOW_NOTICE_SECONDS` (20) prints `Still reading: NAME (40 s so far)`, again at each further
  interval, and its own line then ends with how long it took: `… -> scan.pdf.md in 2 min 10 s`.
  The same for an `Unchanged` line and an error. A file read within the interval prints exactly
  the line it printed before. The watcher is one thread per file that only waits and prints,
  and is stopped before the file's result is returned; with several workers each file has its
  own, and `emit` keeps every line whole.
- **A ZIP's line counts its scans** (`convert/zipped.py`, `convert/base.py`). `ConversionResult`
  gains `detail`, a phrase the progress line shows in place of "OCR" or "Direct" and never
  written to a sidecar. The ZIP converter sets it when any file inside needed OCR:
  `Converted (OCR in 2 of 5 files): Tiete.zip -> Tiete.zip.md`. Files it could not read were
  already named on a line of their own.
- `tests/test_convert_progress.py`: a quick file's line unchanged; the notice, its stop, and the
  duration on a converted and a failed file; the ZIP count with and without a scan; the duration
  format. Removing the notice or the ZIP count fails a test.

## What it deliberately left alone

- **No line when a file starts.** Printing one for every file would double `convert`'s output for
  the many files read in a second; only a slow one is announced.
- **No per-page progress inside one OCR.** The notice says the file is still being read, not
  which page; the OCR loop is the converter's and was not changed.
- **`stats` and the conversion history.** `used_ocr` is still one flag per sidecar; `detail` is
  for the console only.
