# Wave 3 landed — export correctness

UID-based incremental IMAP export, HTML-only message bodies, and a batch of export-layer correctness fixes (multipart double-counting, bogus charsets, attachment name collisions, path traversal, naive-datetime mixing), independently verified against 160 passing tests. Part of the development log split described in
[`docs/waves/README.md`](README.md); see that index for the full timeline.

---

### Wave 3 landed — export correctness

Verified independently: 160 tests pass, `mail.uid("SEARCH"/"FETCH")` used throughout,
no `search(None, ...)` sequence-number path left, `Organized_Mailbox/` still empty.

- `export_state.json` at the mailbox root: `schema_version`, `server`, `folder`,
  `uidvalidity`, `highest_uid_seen`, `uid -> relative folder` map, `failed_uids`.
  Written atomically after every message, so Ctrl-C costs at most one message.
- Re-runs search `UID <highest+1>:*` and filter client-side — the `n:*` idiom always
  returns the highest existing UID even when it is below `n`, which would otherwise
  re-import the last message on every single run.
- UIDVALIDITY mismatch discards state and re-exports with a warning.
- `failed_uids` sit below the cursor and are unioned back in for retry.
- HTML-only mail now yields a body: stdlib `HTMLParser` converter in `html_text.py`,
  original markup preserved as `message_body.html`.
- Fixed: `multipart/alternative` double-counting, `LookupError` on bogus charset
  labels, same-name attachments overwriting each other, `../..` traversal in
  attachment names, extension lost to filename truncation.
- Datetimes normalised to naive local everywhere (`parsedate_to_datetime` returns
  aware or naive depending on the header's zone; mixing them raises `TypeError`).
- New per-folder `export_metadata.json` records uid, uidvalidity, subject,
  attachment list, whether the body came from HTML, and `date_synthesised`.
- `use_ssl` / `port` now wired; no new settings field was needed.

Noted for wave 2c: `load_email_context` still reconstructs date/subject by splitting
the folder name on `_`, so any subject containing `_` corrupts it. `export_metadata.json`
is now the authoritative source and should be read instead.
