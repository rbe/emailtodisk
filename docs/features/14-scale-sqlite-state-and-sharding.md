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
