# The chat sat in the same dated folder

Wave 52: `corpus nest-mail` moves only IMAP mail under the account slug
`tree_for` requires, leaving WhatsApp, Telegram and imported documents at the
archive root. Part of the development log described in
[`docs/waves/README.md`](README.md).

---

[Wave 20](20-the-repair-paths-were-the-destructive-ones.md) closed ACQ-1 by
refusing: adding a second IMAP account or folder would relocate the primary
stream, orphan the UID map, and leave every message on disk twice. The refuse
told the operator to move `.acquisition.sqlite3` and the dated mail folders by
hand.

That instruction is not usable on an archive that also holds chat. Mail,
WhatsApp and Telegram units share `YYYY-MM-DD/` (or `YYYY-MM/`) folders at
`output_dir`. An operator cannot tell which folder came from IMAP.

## What changed

`corpus nest-mail` (`src/email_to_disk/archive/nest_mail.py`) classifies each
unit at the single-stream root and moves only mail into
`tree_for(primary, first folder)` — the same path the refuse prints.

A recorded `kind` of `chat` or `document` stays, even if `email.eml` is present.
Otherwise `email.eml`, a recorded `kind` of `mail`, or a missing kind plus a
`uid` is mail. Anything else is left and listed, never guessed. Date folders
that still hold chat remain at the root; an emptied date folder is removed.

`.acquisition.sqlite3` (and `-wal`/`-shm`) and a leftover `export_state.json`
move with the mail. The sqlite is **moved, not rebuilt**, so `failed_uids` and
`highest_uid_seen` survive. Relative paths inside the store stay valid because
the unit's path relative to the stream root does not change. `chat_state.json`,
`people.json` and `relations.json` stay at the archive root; relation keys are
rewritten in place. Two acquisition stores (root and destination) refuse before
any unit moves.

`--dry-run` prints the plan and writes nothing. After a real move that changed
unit paths, the query index and timeline are rebuilt (no model, no IMAP).
`import-imap` still refuses until this has run; the error now names the command
instead of asking for a hand move.

```bash
uv run corpus nest-mail --dry-run
uv run corpus nest-mail
uv run corpus import-imap
```

## What it deliberately left alone

**`import-imap` does not migrate.** A silent nest on export would be the ACQ-1
fork with extra steps. The refuse stays; this command is the operator path.

**No `--account` filter on `import-imap`.** Nesting the primary stream is the
layout question. Skipping the primary connection on a later run is still a
config workaround (blank `imap.server` on the primary, `server` set on the extra
account).

**Mail is not split by `metadata["folder"]`.** Everything at the single-stream
root that is mail belongs to the primary's original folder. Extra folders on
that account get their own tree going forward; history stays in one stream.

**Chat and `import-files` units are not nested.** They have no IMAP stream and
no `.acquisition.sqlite3`. They stay under `output_dir` so
`list_unit_dirs` still finds them.

**`docs/AUDIT-2026-08-22.md` is not rewritten.** ACQ-1 remains a snapshot of
the refuse. The operator command is this wave.

Open decisions #9 and #11 unchanged.

[Wave 53](53-the-primary-skipped-the-folder-the-others-used.md) later nested a
folder slug under the account as well, so a one-folder primary and a
two-folder extra account share the same tree shape.
