# 14. Prepare for a large dataset: SQLite state, day sharding, and a `reorganize` command

One design idea proposed by the project owner, part of the set indexed in [`docs/features/README.md`](README.md) — read that first for how these ideas rank against each other and what they have in common.

---

**Not urgent, and that is part of the design.** The current corpus is a few hundred messages —
the most recent `summarize` run covered 419 analysed messages and produced 1025 events. Nothing
is breaking, nothing is slow, and there is no measurement here saying otherwise. This is a "before 10k messages" item, not a "now" item.

**Settled: state in the database, content in files.** Stdlib `sqlite3`, so no new dependency and
no threat to the local-only guarantee. Derived artifacts — `analysis.json`, sidecars,
`email_summary.md` — stay plain files, because greppable, diffable and readable is most of what
makes this pipeline auditable.

**What actually degrades, in order.**

- **`export_state.json` is the worst offender.** `save_export_state` serialises the *entire*
  state — every UID-to-path mapping — and `mail_exporter` calls it after every single message, by
  design, so a Ctrl-C costs at most the message in flight. Correct behaviour, quadratic bytes
  written: message N rewrites N mappings, so a 50k-message export writes on the order of a
  billion mappings' worth of JSON to do 50k messages' worth of work. An `INSERT` per message is
  the same durability for constant cost.
- **`rglob` over the whole tree degrades before the JSON does.** `find_convertible_attachments`
  walks `base_path.rglob("*")`, and for every entry calls `.resolve()` twice — once in
  `_is_hidden`, once in the comprehension. `list_email_dirs` walks `rglob("*_*")` the same way.
  Both run on every `convert` and every `summarize`, and both are full-tree scans whose cost has
  nothing to do with how much is new.
- **`conversion_history.json`** is rewritten once per run rather than per batch — but
  `convert_attachments` clears `history.records` and rebuilds a record for *every* attachment on
  every run, so the file is a full O(attachments) rewrite each time and the "history" only ever
  describes the latest run.
- **`MASTER_TIMELINE.md` as one file** stops being openable in the tens of thousands of events.
  It is written once, after the loop, over every analysis in the corpus.
- **Month sharding.** `create_email_dir` puts messages in `%Y-%m` folders. Per-day
  (`%Y-%m-%d`) keeps directory sizes flat at high volume.

**`reorganize`.** A command that migrates an existing mailbox to whatever layout is chosen —
re-shard the folders, build the database from what is on disk, rebuild the timeline index. It is
also the honest test of the derived-database decision below, because a `reorganize` that can
rebuild the DB from the tree is what makes "derived" true rather than aspirational.

**Sequencing: after [feature 9](09-source-abstraction.md), not before.** Feature 9 changes *what
state has to record* — an account, a source kind, a unit identity that is not a UID (see
[feature 10](10-multiple-accounts-and-folders.md) on the composite key, and
[feature 5](05-content-addressed-message-identity.md) on identity itself). Designing a schema
against today's single-account, single-folder `ExportState` and then reworking it for multiple
sources is doing the work twice, and the second time with data already in it.

**Cost.** Moderate, and almost entirely in migration rather than in the new code. Note that
[bug 14](../bugs/analysis.md) (three of four JSON writers are not atomic) and the unproven
concurrent-write clobber noted in [`docs/bugs/README.md`](../bugs/README.md) both dissolve into a
transaction here — that is a real secondary benefit, not the justification.

**Decided: the database is derived, not authoritative.** Copy the tree to another machine, run
`reorganize`, and everything is reconstructible — which is the property that makes the current
all-files design so easy to trust, and it fits [feature 12](12-text-and-markdown-as-input.md)'s
preference for provenance that travels with the file. This is not just a preference; it is
verified feasible against the current on-disk format: `export_metadata.json` already records
uid, uidvalidity, subject and the attachment list per message folder
(`mail_exporter.py:write_export_metadata`), which is exactly what export state needs — so export
state can genuinely be rebuilt by scanning the tree, not merely asserted to be.

Two things follow directly. First, losing or deleting the database is an inconvenience, not data
loss — the files on disk remain the source of truth, unconditionally. Second, a `rebuild`/
`reindex` path (folded into the `reorganize` command discussed above) is therefore a **hard
requirement**, not a nice-to-have: "derived" is a claim that has to stay true by construction, and
a command that can't reconstruct the database from the tree would quietly turn the claim false.

**Decided: timeline sharding is per-period files plus an index**, not one file with a size
ceiling. This follows the same shape as day-sharded export folders above — flat files that stay
individually small and greppable, plus a small index that knows which file covers which period,
rather than one file that has to be rewritten in full on every run and eventually stops being
openable. It also has a home to answer: see the open question [feature 10](10-multiple-accounts-and-folders.md)
raises about where a merged, cross-account artifact lives once output trees are per-account — the
index is the thing that needs that location, not a single `MASTER_TIMELINE.md`.

**Decided: the timeline stays pre-rendered.** Once state is in SQLite the timeline could be
*queried* at read time rather than written to files at all. It will not be. Per-period files plus
an index remain the primary artifact; querying is an **additional view** to be added later if a
real need appears, not a replacement.

The reason is the decision immediately above. The database is derived and the files are the
source of truth. Making the primary deliverable a view over a rebuildable cache inverts that:
the artifact a reader opens, greps, diffs across runs, or copies to another machine would exist
only as long as the cache does, and "losing the database is an inconvenience, not data loss"
would stop being true of the one output the pipeline exists to produce. A derived store is the
right place to answer *questions*; it is the wrong place to keep the *deliverable*.

**Forward reference: a query and navigation UI is coming — see
[feature 17](17-query-and-navigation-ui.md).** It does not reopen the decision above: a UI is a
second reader of the same derived database, not a competing source of truth. But its schema
implications should inform this design **now**, while the schema is still being drawn rather than
after it has data in it. Feature 17 needs relational tables for documents, units, people,
mentions, events and event-participants, plus an FTS index over quotes and descriptions, and it
needs a `person` entity that is distinct from the strings that mention one. Designing the state
store knowing that is coming is much cheaper than retrofitting it, and costs nothing if the UI is
never built — those are the same tables a `reorganize` rebuild has to populate anyway.

---

## What shipped: 14a, the read index — and why this page is two features

The page above is written as *scale* work: state store, sharding, `reorganize`. Building it in
that order was wrong, and the reason surfaced the moment
[feature 17](17-query-and-navigation-ui.md) was sequenced against it. **This page is two features
that share a database and nothing else:**

- **14a, the derived read index.** A SQLite view *of* the archive, built by reading it. Nothing on
  the write path changes, nothing in the mailbox moves, and the whole thing is disposable.
- **14b, the write-path migration.** `ExportState` into SQLite, day-sharded folders,
  `reorganize`. Timeline *shards* shipped separately (below); they are derived and were not a
  write-path migration. 14b is the half that migrates a live archive of real correspondence.

Everything feature 17 needs is in 14a. Everything that carries risk is in 14b. Doing 14b first
means drawing the schema against a corpus that then has to be migrated when the schema turns out
to be wrong — and it will, because the person model is the part nobody has got right on the first
attempt. Doing 14a first means a schema mistake costs `email-pipeline index` again, in seconds.

**Shipped: `email-pipeline index`** (`src/email_to_disk/index/`). Tables for units, documents,
events, event actors, participants, action items and reply edges, plus an FTS5 index over
subjects, gists, descriptions and quotes. Stdlib `sqlite3`, so no new dependency and nothing
resident in memory competing with a 12B model for a 16 GB machine.

Four decisions worth carrying:

- **Read-only is enforced, not intended.** The ordinary read path (`store.load_quietly`) upgrades
  an older `analysis.json` in place as a side effect. That is correct for a stage that then writes
  to the same folder and wrong for one whose whole contract is that it only reads, so the index
  reads with `upgrade_in_place=False` and a test asserts the mailbox is byte-identical afterwards.
- **A missing join is a finding.** `events.document_id` is nullable, and null means the model
  cited a file that is not in the unit. The cited name is stored regardless, so the failure stays
  queryable instead of the row being dropped.
- **Unknown stays a third state.** `units.inference_local` is NULL when nothing was recorded,
  never 0 — schema 6 draws that line deliberately, and an index that collapsed it would answer
  "did any of this leave the machine" with a False derived from silence. Same for a sidecar's
  `used_ocr` when no manifest exists.
- **Rebuild wholesale, replace atomically.** Built into a temporary file and moved into place, so
  an interrupted build cannot leave a half-populated database behind the name everything queries.
  Incremental update was not built and is not wanted: the archive is the source of truth, a full
  rebuild is seconds, and an incremental path is a second way to be wrong.

## Answered here, by columns rather than by moving anything

**"Should imported documents and chats live outside the tree that holds exported mail, so several
import sources stay separable?"** They already are separable, and nothing needs to move.
`import`/`import-chat` **copy** into a pipeline-owned unit folder and never write back to the
source directory ([feature 11](11-directory-as-input-source.md) decided that), and every
acquisition stage already records where a unit came from — `account` for mail, `source_path` for a
directory or a chat export. 14a turns those into `units.source_kind` and `units.source_id`, so
"only this account" or "only this import root" is a `WHERE` clause over an archive already on
disk, with no re-export and no migration.

What that does **not** answer is the owner's actual objection: derived artifacts
(`analysis.json`, `email_summary.md`, translations) are written *inside* the unit folders, beside
the documents the user brought in. Separating inputs from outputs on disk is a real layout
question and is deliberately deferred — but `documents.role` (`input` | `sidecar` | `generated`)
is the record that would make the split mechanical rather than another filename heuristic, which
is the same argument [feature 2](02-sidecar-provenance-tracking.md) makes one stage earlier.

## Built: timeline shards

`MASTER_TIMELINE.md` became too large to open, which is this page's prediction arriving. The shape
was decided above; three details were settled while building it (`analysis/shards.py`):

- **Month, not day or week.** Shards line up with the `%Y-%m` folders the archive already uses,
  and at ~1000 events across several years a per-day shard is mostly empty files. Day becomes
  right when one month stops being openable, and the shard key is one function, so changing it
  later is a re-render rather than a migration.
- **Keyed on the *event* date, not the message date.** The timeline is event-ordered, and a
  message sent in August routinely carries an event dated March. Keying on the containing folder
  would file that event under August and quietly break the chronology the timeline exists for —
  so one message contributes to several shards.
- **Undated events keep their own shard.** `render` already separates events with no date from
  events whose date could not be read, and prints the unreadable one anyway. That survives
  sharding rather than being tidied away.

Cheapest and safest part of this page: shards are derived, `render` rebuilds them with no model
calls, so adopting them was "re-render".

Three more decisions came out of building it:

- **`MASTER_TIMELINE.md` keeps its name and becomes the index.** A new root filename would have to
  be registered in `ANALYSIS_OUTPUT_NAMES`, excluded by the translator, and changed in the README
  and a dozen doc pages — a rename with no reader-visible benefit. It is still the file you open
  first; it now links rather than repeats.
- **A shard that empties is removed.** A re-render after messages were removed must not leave a
  stale month behind still claiming events that are gone: a derived artifact that outlives its
  source is a lie with a timestamp. Only files matching `YYYY-MM.md` or `undated.md` are removed, so
  anything a user drops in the directory survives.
- **A shard's two counts say what each is keyed on** — *events dated 2021-03* and *messages sent
  2021-03*. They are selected by different dates, and the whole-corpus document's "Messages
  analyzed / Events" pairing would read as though one produced the other. A month with a message but
  no events still gets a shard, because a message the model found nothing in is exactly what a
  reader should see.

The single-document renderer is kept and unchanged, because a small corpus wants one file and every
test of how an entry is rendered runs through it. A shard is that same renderer over a subset, so a
shard cannot drift from the document it was split out of.

## What shipped: 14b — [wave 48](../waves/48-every-message-rewrote-the-map.md)

The write-path migration shipped after features 9, 10, and 14a, exactly as sequenced above.

**`.acquisition.sqlite3` is the export resume store.** Not `.index.sqlite3` —
the read index is a derived view rebuilt wholesale; the acquisition store records what the IMAP
server told this machine and must survive a rebuild without loss. The sqlite file is a dotfile so
`is_pipeline_output` excludes it from attachment discovery.

Load order: sqlite if present (wins even against a leftover `export_state.json`), else
`export_state.json`, else empty. `save_export_state` never writes JSON and never deletes leftover
JSON. `clear_export_state` unlinks both (with WAL and SHM). An unreadable sqlite warns and falls
back to JSON. `AcquisitionStore` lives in `src/email_to_disk/archive/acquisition.py`.

**One transaction per message.** `record_success` commits the UID and the identity together, so a
crash between them cannot leave a UID without a path. The statement count is capped at < 15 and
is equal whether 1 or 500 rows are already stored — constant cost, not quadratic.

**One store per IMAP stream** (`tree_for`), matching the layout the old JSON had. A rebuild
reconstructs the store from `unit_metadata.json` in each unit folder.

**New units go under `YYYY-MM-DD/`.** `list_unit_dirs` still walks the archive, so month-shaped
and day-shaped folders coexist without migration.

**`email-pipeline reorganize`** moves month folders to day folders, rewrites `relations.json`
keys (`<unit path>#<ordinal>` updated), rebuilds each stream's acquisition store from
`unit_metadata.json`, then rebuilds `.index.sqlite3` and re-renders the timeline — no model
calls. `--dry-run` prints what would move and writes nothing. `--keep-layout` skips the folder
moves and rebuilds sqlite only (the path for "the database is gone but the folders are already
day-shaped"). `src/email_to_disk/archive/reorganize.py` owns the command. Since
[wave 99](../waves/99-a-chat-a-scanned-letter-and-a-web-page-shared-one-day-folder.md) it rewrites
the `path` of `reanalyze.json` entries as well as the `relations.json` keys, and, without
`--dry-run`, refuses until `corpus nest` has nothing left to move.

**`find_convertible_attachments` walks units, not `base_path.rglob("*")`.** A PDF at the archive
root is no longer found; it was never inside a unit and was never a legitimate target.

**`server` in `unit_metadata.json`.** `write_export_metadata` now records `server` (no schema
version bump). `state_is_reusable` treats a blank `state.server` as not-a-mismatch (a rebuilt
pre-`server` archive does not force a re-export). `uidvalidity_changed` still requires a
non-empty `state.server` to match — stricter on purpose; a pre-`server` archive hit by a
UIDVALIDITY change re-exports rather than superseding. `dedupe` covers the aftermath.

**Decided: `export_state.json` folds into `.acquisition.sqlite3`** (DECISIONS #5). The JSON
name survives as a read-only fallback, matching the precedent `export_metadata.json` set. It is
never written by this code.

**DECISIONS #11 (input/output split inside unit folders) was not done here.** `reorganize`
exists and did not do it. The index already records `documents.role` for every file; the split
is mechanical whenever it is wanted. **Decided** by the owner on 9 November, as recommended:
leave it.

`failed_uids` cannot be reconstructed after a rebuild (empty set after rebuild). Concurrent
writers are still last-writer-wins; WAL journal mode does not make two export processes safe.
