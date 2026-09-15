# Every message rewrote the map

Wave 48: feature 14b — export state into SQLite, day-sharded unit folders, and
a `reorganize` command. Part of the development log split described in
[`docs/waves/README.md`](README.md).

---

The write-path half of [feature 14](../features/14-scale-sqlite-state-and-sharding.md)
was left last for a reason: `export_state.json` was the file being written once
per message, growing quadratically with every batch restart, and any schema
decision made before the identity and multi-account shape settled would have to
be remade with live data already in it. Feature 14a — the derived read index —
and features 9 and 10 all shipped first. By the time 14b started, the identity
was content-addressed, multiple accounts were separated into individual trees,
and the cost of a schema mistake was clear.

The quadratic behavior is the concrete starting point. `save_export_state`
serialises the *entire* state — every UID-to-path mapping — and `mail_exporter`
calls it after every single message. One transaction per message, one
`INSERT`, is the same durability for constant cost. That is the design.

**Before this wave:** state lived in `export_state.json`, rewritten completely
after each message; unit folders were named `YYYY-MM/…`; `find_convertible_attachments`
walked `base_path.rglob("*")` over the whole tree.

**After this wave:** state lives in `.acquisition.sqlite3`, written by one
`INSERT` per message in a single transaction with its identity (`record_success`);
new units land under `YYYY-MM-DD/`; `find_convertible_attachments` walks the
unit list, not the tree.

## What changed

**`.acquisition.sqlite3` is the export resume store.** Separate from
`.index.sqlite3` because the read index is a derived view wholesale-replaced on
rebuild; the acquisition store records what the IMAP server told this machine.
Load order: sqlite if present (even if a `export_state.json` also exists —
sqlite wins), else `export_state.json`, else empty. `save_export_state` never
writes JSON and never deletes a leftover JSON file. `clear_export_state` unlinks
both the SQLite file (with WAL and SHM) and any leftover JSON. An unreadable
sqlite warns and falls back to JSON rather than aborting. Message identity and
UID land in the same transaction (`record_success`), so a crash cannot keep
the UID and lose the identity.

**`AcquisitionStore`** lives in `src/email_to_disk/archive/acquisition.py`.
One store per IMAP stream (`tree_for`), matching the layout the old JSON had.
A rebuild reconstructs the store from `unit_metadata.json` in each unit folder.
The two tests that pin the transaction guarantee:
`test_a_message_and_its_identity_land_in_the_same_transaction` and
`test_recording_a_message_costs_the_same_whatever_is_already_stored`
(statement count equal at 1 and 500 stored rows, and < 15).

**Day-sharded unit folders.** New units go under `YYYY-MM-DD/`. `list_unit_dirs`
still walks the archive, so month-shaped and day-shaped folders coexist until a
`reorganize` is run. Older archives work without migration.

**`email-pipeline reorganize`** (new command in `cli.COMMANDS`) moves month
folders into their day counterparts, rewrites `relations.json` keys
(`<unit path>#<ordinal>` form, paths updated), rebuilds each stream's
acquisition store from `unit_metadata.json`, then rebuilds `.index.sqlite3` and
re-renders the timeline — no model calls. `--dry-run` prints what would move and
writes nothing. `--keep-layout` skips the folder moves and rebuilds sqlite only
(the path for "the database is gone but the folders are already right").
`src/email_to_disk/archive/reorganize.py` owns the command. Test:
`test_reorganize_moves_a_month_unit_into_its_day_folder` and
`test_relation_verdicts_follow_the_units_they_were_decided_about`.

**`find_convertible_attachments` now walks units, not the archive root.** A PDF
at the archive root is no longer found by the converter; it was never inside a
unit and was never a legitimate target.

**`server` in `unit_metadata.json`.** `write_export_metadata` now records
`server` (no schema version bump). `state_is_reusable` treats a blank
`state.server` as not-a-mismatch, so a rebuild of a pre-`server` archive does
not force a re-export. `uidvalidity_changed` still requires a non-empty
`state.server` to match, which is stricter on purpose — a pre-`server` archive
hit by a UIDVALIDITY change re-exports rather than superseding. `dedupe` covers
the aftermath.

**Tests added:** `tests/test_acquisition.py` (new), covering store construction,
single-transaction guarantee, cost stability, rebuild from disk, per-stream
isolation, and the `reorganize` path.

**DECISIONS #5 settled here.** `export_state.json` does not become
`acquisition_state.json`; it folds into `.acquisition.sqlite3`. The JSON name
survives as a read-only fallback (never written by this code), matching the
precedent `export_metadata.json` set when it became `unit_metadata.json`. See
[feature 14](../features/14-scale-sqlite-state-and-sharding.md).

**DECISIONS #3 unblocked.** The rename pass ([feature 29](../features/29-naming-what-this-became.md))
was waiting on the artifact name decision. `.acquisition.sqlite3` is that
decision. Feature 29 can now run.

## What it deliberately left alone

**Feature 29 (rename pass).** `corpus`, `import-imap`, `import-files`,
`unit_summary.md`, `acquisition_state.json` — the last of those is now
answered, but the rename pass is one coordinated commit with a docs sweep, and
this wave is not that commit. Unblocked; not done.

**DECISIONS #11 — input/output split inside unit folders.** `reorganize` exists
and did not do this. The index records `documents.role` for every file; the
split is mechanical whenever it is wanted. Still deliberate leave.

**`chat_state.json` stays JSON.** It is not derived; regenerating it would move
unit boundaries in history and orphan paid-for analyses. SQLite is for the
derived acquisition state, not for the user-authored one.

**Timeline shards stay month.** Unit folders are now day-shaped; timeline shards
are still `timeline/YYYY-MM.md`. The two are independent choices. A per-day
shard would be mostly empty files at this corpus size; the shard key is one
function and can change later to a re-render, not a migration. The split is on
purpose and not a confusion.

**`find_markdown_files` still rglobs.** The translator's discovery walks are a
separate concern from attachment discovery; only the named rglob problem (PDFs
found outside units) was fixed here.

**Concurrent writers of the acquisition store.** WAL journal mode is on, but two
simultaneous export processes writing the same archive are still last-writer-wins.
WAL does not make two writers safe; characterised and pinned, not fixed.

**`settings.py` dual flat/nested merge.** That is feature 29's job, or a third
dedicated pass. Not a third time.

**Feature 35 held. A9 remains a deliberate leave.** `docs/AUDIT-2026-08-22.md`
is a dated snapshot and is not rewritten.
