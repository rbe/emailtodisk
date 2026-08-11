# Bugs — Extraction

Findings scoped to the attachment-to-Markdown conversion stage — the `extractors/` registry, sidecar naming and discovery in `storage.py`, and `conversion_history.json`. Part of the bug tracker split described in
[`docs/bugs/README.md`](README.md) — see that index for the full status/severity summary
across all areas and for the cross-area "Recurring patterns", "Suspected but unproven",
and "Cleared" sections. Bug numbers are preserved from the original audits and are not
renumbered here; within a status/severity group they appear in numeric order.

**In this file:** Open: 3 · Fixed: 1 · **Total: 4**

---

## Open

### High

#### 3. `OfficeExtractor`'s container check accepts any valid ZIP, not just a real OOXML document

**Severity:** High · **Location:** `src/email_to_disk/extractors/office.py:26-47`

The module's own docstring says the `zipfile.is_zipfile(path)` guard exists to stop MarkItDown's lenient plain-zip fallback from "happily succeeding" on garbage. But `is_zipfile` only checks "is this a zip," not "is this Office" — no check for `[Content_Types].xml` or `word/document.xml`. Any well-formed non-Office ZIP passes the guard, gets converted, and is recorded as a normal success (`ok=True`, extractor `"office"`, no error) whose content is a listing of the zip's internal filenames, not the document.

```
fake.docx = a ZIP containing only readme.txt
status: converted ok: True extractor: office
text: 'Content from the zip file `.../not_really_office.docx`:\n\n## File: readme.txt\n\n...'
```

**Re-verified:** unchanged — still a bare `zipfile.is_zipfile(path)` check, no `[Content_Types].xml`/part inspection. Not a file either fix agent touched.

**Fix:** after the zip check, verify the container actually looks like OOXML (`[Content_Types].xml` plus the expected part), or inspect MarkItDown's returned converter and reject the generic zip-listing fallback explicitly. Probe: `probe-extract/probe10_valid_zip_not_office.py`.

### Medium

#### 9. Attachment names that are only an extension, or only dots, lose their suffix and are never converted

**Severity:** Medium · **Location:** `src/email_to_disk/email_tools.py:67` (`sanitize_filename`)

`clean.lstrip(". ").rstrip(" .")` strips the leading dot that makes a name an extension, so `.pdf` becomes the extensionless `pdf` and `.....` becomes `Untitled`. `find_convertible_attachments` dispatches on `Path.suffix`, so the file is silently never handed to an extractor.

```
'.pdf'    -> 'pdf'       (extensionless; never dispatched to a converter)
'..pdf'   -> 'pdf'
'.....'   -> 'Untitled'
```

**Re-verified today**, reproduces identically; no re-attach-extension logic was added.

**Fix:** after stripping leading dots, if the result has no suffix but the original matched an extension pattern, re-attach it (`.pdf` → `attachment.pdf`); fall back to `mimetypes.guess_extension`. Probe: `probe-export/p6.py`, `p7.py`.

#### 11. Broken symlinked attachments are completely invisible — not converted, not counted, not reported as failed

**Severity:** Medium · **Location:** `src/email_to_disk/storage.py:647` (`find_convertible_attachments`, bare `p.is_file()` filter)

`Path.is_file()` follows a symlink and returns `False` for a broken one, so the entry is dropped before any extractor sees it — not in `all_files`, never in `total_found`, never recorded as `"failed"`, unlike every other failure path in this codebase (corrupt file, zero-byte file, unknown suffix all get an explicit failed `ConversionRecord`).

```
invoice.pdf -> symlink to a file that doesn't exist
find_convertible_attachments found: ['normal.pdf']   (invoice.pdf simply absent; total_found: 1)
```

**Re-verified today**, reproduces identically; still a bare `p.is_file()` filter with no `is_symlink()`/`exists()` branch.

**Fix:** check `p.is_symlink() and not p.exists()` explicitly and emit a failed `ConversionRecord` instead of silently dropping the entry. Probe: `probe-extract/probe5_symlink.py`.

## Fixed

### Critical

#### 19. `is_generated_markdown` misclassifies genuine legacy sidecars as translations and drops their text

**Severity:** Critical (was) · **Status:** Fixed, verified in current source

Rule 3 used to strip the last `_segment` from a sidecar's stem and, if the remainder named an existing sibling `.md`, call it a translation — which fired on ordinary legacy-named attachments (`Angebot_final.pdf`/`.md`) whose names merely differed by an underscore suffix, including names the exporter's own collision-suffix (`unique_path`) produces.

Current source (`storage.py:193-243`, rule 3) now requires the derived-from candidate to itself demonstrably be a sidecar, via `_sidecar_sources` (`:246-258`) and `_is_superseded_legacy_sidecar` (`:261-270`), rather than merely sharing an underscore-split prefix. All three original repro cases now keep every file:

```
Rechnung.pdf + Rechnung_2.pdf (exporter's own collision suffix): analysed = ['Rechnung.md', 'Rechnung_2.md']   (was: only Rechnung.md)
Angebot.pdf + Angebot_final.pdf (legacy sidecars):                analysed = ['Angebot.md', 'Angebot_final.md']  (was: Angebot_final.md dropped)
Vertrag_German.md (legacy name + language suffix):                analysed = ['Vertrag_German.md']               (was: dropped entirely)
```

Probe: `probe-export/p11.py` (adapted).
