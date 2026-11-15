# The map of files had drifted from the files

Wave 107: `docs/artifacts.md` says what the code writes, where, and who reads it. The 2 November
review's [N11](../AUDIT-2026-11-02.md#n11) closes. Part of the development log split described in
[`docs/waves/README.md`](README.md).

---

`artifacts.md` is the page an agent must read before adding, renaming or retiring a file, and the
review found it wrong in six ways. Each was checked again against the code of 14 November before
it was changed; all six still held:

- `.sidecars.json`'s `status` was documented as `"ok"` / `"failed"`. `archive/provenance.py`
  defines `converted`, `skipped` and `failed`, and an empty status on a row older than the field.
- `export_metadata.json` was "Read, never written". `ArchiveStorage.unit_metadata_path` returns it
  when it is a unit's only metadata file, and `archive/refile.py`, `archive/nest.py` and
  `acquire/imap.py`'s `backfill_threading_headers` write through that path, so they rewrite it in
  place. The comment on `LEGACY_UNIT_METADATA_FILENAME` in `archive/units.py` said the same as the
  page.
- `export_state.json` and `.superseded-uidvalidity-N/` were listed at the archive root. Both are
  made by the stream's `ArchiveStorage`, rooted at `settings.tree_for(account, folder)`, so they
  live in `<account>/<folder>/`. The other two holding folders (`dedupe --apply`, `--reparse`) are
  at the root.
- Writers and readers were missing: `refile --register correspondence` queues the unit in
  `reanalyze.json`; the workshop writes `annotations.json`, and `summarize` and `render` read it
  when they write `unit_summary.md`; `import-imap`, `convert` and `translate` wait on
  `.run-control.json` as `summarize` does.
- `message_body.txt` was described as derived from `email.eml`. For a chat unit it is the burst
  itself — the only copy in the archive.
- `config.json`, `.index.sqlite3.building` and the store's `-wal` / `-shm` had no rows.

## What changed

- **`docs/artifacts.md`**: the six rows above corrected; rows for `.acquisition.sqlite3-wal` /
  `-shm` and `.index.sqlite3.building`; a sentence under *At the archive root* naming the three
  entries that live in a stream's directory; and an *Outside the archive* table holding
  `config.json` and the `diag` bundle, which used to sit in the root table.
- **`archive/units.py`**: the comment on `LEGACY_UNIT_METADATA_FILENAME` says the old name is never
  created but is rewritten in place where it is a unit's only metadata. Comment only.
- **The record**: N11 moves to Closed on the review's banner; module 8 of `DECISIONS.md` → Next
  says so.

## What it deliberately left alone

- **Whether a rewrite should migrate `export_metadata.json` to the new name.** Keeping the old name
  is what the code does; changing it is a behaviour change with a decision behind it, not a doc fix.
- **The `diag` redaction list.** `diag/redact.py` keeps `config.json` and the other artifact names
  readable on purpose; the page does not claim otherwise.
- **The rest of module 8**: folding the dated registers into `docs/bugs/`.
