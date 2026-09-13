# A recorded no hid the page that said otherwise

Wave 40: last of §7.4. Closes the OCR-reader gap, the NFC/NFD lookup hole, and pins
the two-process merge as a known leftover. Part of the development log split described
in [`docs/waves/README.md`](README.md).

---

Wave 39 left three §7.4 items: OCR provenance in the reader, filename Unicode normalisation,
and two-process `.sidecars.json` concurrency. This wave addressed all three. Two were holes;
one is a characterised leftover.

## Three questions, two holes, one leftover

**Bug 53 (wave 17) repaired the writer.** A skip now derives `used_ocr` from
`sidecar_shows_ocr` rather than the dataclass default. What remained is the reader: even a
*correctly* written `used_ocr: false` in an old archive — written before the fix — suppressed
the evidence in the sidecar's own text.

**Bug 63 (High).** `_ocr_derived_sources` in `report.py` treated presence in the manifest as
reason to skip the marker scan. A lying `used_ocr: false` (any archive converted before the
wave-17 fix) returned `set()` even when the sidecar contained `<!-- Page 1 (OCR) -->` on
every page. The fix is a union: a manifest row that says True counts; markers in the sidecar
text count regardless of what the row says; a row that says False with no markers is still not
OCR. `record.source.file` is NFC-compared on lookup. A re-run of `convert` is no longer
required before `report` can tell the truth about an old archive.

Pinned by `test_a_recorded_false_does_not_hide_the_markers_in_the_sidecar`.

**Bug 64 (Medium).** On APFS, writing NFC `Café.pdf` makes the NFD spelling resolve to the
same inode — `exists()` returns True, `open()` succeeds. The existing `unique_path` collision
suffix already did not overwrite when called with an NFD name. The hole was lookup: the
manifest key was NFD while `iterdir` returns NFC, so the two strings compared unequal and the
manifest row appeared absent. The fix is `normalise_filename` → NFC, applied at the end of
`sanitize_filename` (before the length check), the start of `unique_path`, `read_manifest`
keys, `merged_manifest` incoming keys, and `recorded_sidecar` lookup. Nothing already on disk
is renamed. This is not a casefold: `Rechnung` and `rechnung` remain distinct, and APFS
`exists()` still produces the `_2` suffix for a genuine collision.

**Concurrency — inventoried, not locked.** In-process: `driver.py` collects worker results and
calls `_write_manifests` once per directory after the pool. Existing tests pin
alignment/determinism. Two concurrent `convert` *processes* from one snapshot do exhibit a
last-writer-wins hole: `merged_manifest` is read-modify-write without a file lock, so one new
row drops the other's. This is the same class as the suspected `export_state.json` race in
[`docs/bugs/README.md`](../bugs/README.md). No `flock` was added. The characterisation test
`test_two_writers_from_one_snapshot_keep_only_the_later_row` pins the leftover so a future
reader need not rediscover it.

## What changed

- `report._ocr_derived_sources` unions marker-scan results with the manifest record, so a
  lying `used_ocr: false` no longer suppresses the OCR evidence in the sidecar text.
- `normalise_filename` applies NFC at every filename boundary in `email_tools.py` and
  `provenance.py`, closing the NFC/NFD lookup discrepancy on APFS.
- Two new fixed bugs: [63](../bugs/extraction.md) and [64](../bugs/extraction.md).
- Characterisation test pins the two-process merge race.
- 1761 passed, 20 skipped.

## What it deliberately left alone

- **The two-process manifest merge race.** No `flock` added. A lock would guard an
  in-process write that was already serialised; the race only arises with two separate
  `convert` processes from one snapshot, which is not a supported workflow. The pinned
  test is the record.
- **Casefolding of filenames.** `Rechnung` and `rechnung` remain distinct identifiers.
  APFS's case-insensitive layer still appends `_2`; NFC normalisation closes the
  visually-identical-but-byte-different case without touching distinct names.
- **`used_ocr` as `bool` on `SidecarRecord`.** The field is not widened to `Optional`.
  The writer derives an honest bool at write time; the reader no longer trusts it alone.
- **Feature 35 (remote models).** Held; it amends a hard rule; the owner's call.
- **14b / feature 29.** Still unbuilt; still last.
- **`docs/AUDIT-2026-08-22.md`.** Dated snapshot; not rewritten.

After this wave §7.4 has no remaining unknown items.
