# 29. Naming what this became

Raised by the project owner after [feature 9](09-source-abstraction.md) landed: the pipeline is no
longer about email, and its vocabulary still is. One file per idea, indexed in
[`docs/features/README.md`](README.md).

---

**This is not cosmetics.** Every mail-shaped name is a small false statement about what the tool
does, and they accumulate: a WhatsApp conversation is summarised into `email_summary.md`, a folder
of scanned invoices is imported with `--dir`, described as "output mailbox directory". The owner
found each of these by using the thing, which is the only way this class of defect is ever found.

The rule this page applies throughout: **a rename must read the old name and write the new one**,
never require a migration command. The precedent is already set — `export_metadata.json` became
`unit_metadata.json` and the old name is still read and never written, so an archive from before
the change keeps working untouched.

## The application name

Proposed: `email-pipeline` → `fact-pipeline`.

**The direction is right and this particular word is wrong**, for a reason that goes to the heart
of the design. This pipeline does not produce facts. It produces *claims, each with the span of
text that supports it and a grade saying how well*. That distinction is not incidental — it is
most of the engineering:

- schema 2 **stores unverified records** rather than discarding them;
- schema 3 replaced `verified: bool` with a measured overlap and a grade derived from it;
- [feature 19](19-absence-queries.md) **refuses** to let an absence finding rest on a record whose
  quote was never confirmed, which on the fixture mailbox is the difference between 1 finding and
  41.

A tool called `fact-pipeline` asserts exactly what this one is built to withhold. Someone reading
`fact-pipeline report` will believe the output more than it deserves, and the whole verification
apparatus exists to stop that happening.

**Name it for the artifact, not for the process.** What it builds is a searchable, provenance-
carrying corpus out of correspondence and documents from several sources. Candidates, best first:

| name | reads as | against it |
|---|---|---|
| **`corpus`** | `corpus import-files ~/Scans`, `corpus index`, `corpus query` | slightly academic |
| `records` | `records import-imap`, `records query` | vaguer; "record" is also this project's word for one extracted item, so it would be overloaded |
| `archivist` | `archivist index` | implies an agent that acts on its own |
| `record-pipeline` | keeps the familiar shape | "pipeline" names the plumbing, not the deliverable |

**Recommendation: `corpus`**, or `record-pipeline` if the `-pipeline` shape is wanted. Either is
better than `fact-`.

**The Python package is a separate decision.** `email_to_disk` has the same mail-centric problem
and a much larger blast radius: every import, every test, every path in `docs/waves/` and
`docs/bugs/`. Renaming the *console entry point* is one line in `pyproject.toml` plus a docs pass;
renaming the package rewrites the project's own history of itself. Recommendation: rename the
command now if it is going to happen, leave the package until something else needs to touch every
file anyway.

## The command surface

Three commands acquire, and they are named as if they were three unrelated things:

```
export        IMAP
import        a directory of documents
import-chat   a WhatsApp or Telegram export
```

**`export` → `export-imap` is right, and does not go far enough.** "Export" is the *mail server's*
word for what happens; from this pipeline's side all three commands do the identical thing, which
[feature 11](11-directory-as-input-source.md) already named: copy from a source we do not own into
a tree we do. So the honest set is one family:

```
import-imap    was export
import-files   was import
import-chat    unchanged
```

If muscle memory matters, `export` stays as a hidden alias for one release. What should *not*
happen is `export-imap` alongside `import`, which keeps the asymmetry and just makes it explicit.

**`import` → `import-mail` would be actively wrong.** That command has nothing to do with mail: it
imports a directory of anything the extractor registry can read — PDFs, Office documents, images,
`.txt`, and (since [feature 12](12-text-and-markdown-as-input.md)) `.md`. A subdirectory is one
unit, a loose file is its own unit. `import-files` or `import-dir` says that; `import-mail` would
send a user looking for a mailbox.

## `--dir` says "mailbox" to someone importing a chat

`--dir`'s help is *"Override output mailbox directory"* on every command, including `import-chat`.
Two problems: the word "mailbox", and that the flag names *our* storage rather than the thing the
user is pointing at — which is what `--from` does, one flag away.

The cheap fix is the help text: **"The archive this pipeline owns: where units are written and
analysed"**, with no mention of mail. It is free and breaks nothing, and it is worth doing on its
own even if nothing else on this page happens.

The larger fix is the flag name — `--store-dir` or `--archive-dir` — which is a breaking change on
every command and should ride along with the command renames rather than arrive on its own. Note
that `ArchiveStorage` is already named correctly; it is only the user-facing text that lags.

## `email_summary.md`

Right problem, and **`summary.md` is the one replacement that cannot be used**: it is a *legacy*
name this pipeline itself used, and it is still listed in `ANALYSIS_OUTPUT_NAMES` precisely so the
analysis stage never reads its own old output back in as an input. Re-adopting it would collide
with the rule that exists to prevent "the summarizer summarised its own summary".

**Recommendation: `unit_summary.md`**, matching `unit_metadata.json`, with the same read-both/
write-new migration. Every unit already has a `kind`; nothing else about the summary is mail-shaped.

## One file per stage, named for the stage

The owner's last observation — that it is hard to tell which metadata file belongs to which task —
is the summary of all of the above. What exists now, and where it should land:

| stage | file | scope | verdict |
|---|---|---|---|
| acquisition | `unit_metadata.json` | per unit | correct already |
| acquisition | `export_state.json` | per archive | mail-shaped name for state that now covers three sources → `acquisition_state.json` |
| conversion | `.sidecars.json` | per folder | correct already |
| conversion | `conversion_history.json` | per archive | **retired** ([wave 31](../waves/31-the-history-named-a-machine-not-an-archive.md)). Unique fields (`page_count`, `error_message`) moved to `.sidecars.json`. |
| analysis | `analysis.json` | per unit | correct already |
| render | `email_summary.md` | per unit | → `unit_summary.md` |
| render | `MASTER_TIMELINE.md` | per archive | → month shards plus an index ([feature 14](14-scale-sqlite-state-and-sharding.md)) |
| index | `.index.sqlite3` | per archive | correct already |

Three of the eight are already right, which is the useful finding: the naming drifted where the
pipeline grew past mail, not everywhere.

## Decided

The owner settled four of these on reading the page: the tool becomes **`corpus`**, the **CLI entry
point** is renamed while the Python package keeps its name, `export` becomes **`import-imap`**, and
`import` becomes **`import-files`**. What remains open is tracked in
[`docs/DECISIONS.md`](../DECISIONS.md).

### Not recommended: rewriting git history

The repo has no remote, so rewriting history to erase the old names is *possible*. It should still
not be done, for three reasons:

1. **It invalidates the project's own citations.** [`docs/features/README.md`](README.md) and
   [`docs/bugs/`](../bugs/README.md) cite roughly two dozen commit SHAs — `75ef5fb`, `422ad17`,
   `b197c17`, `c9c0825`, `b3015db` and the rest — as the record of when each thing shipped. A
   rewrite turns every one of them into a dead reference.
2. **This history has already been surgically edited once.** The reflog was expired and the
   objects garbage-collected to purge a real message folder that a `git add -A` had swept in. A
   second full-tree rewrite over that same history is the operation most likely to move blobs
   around unexpectedly, in the one repository where that matters.
3. **The old name is true.** The tool *was* called `email-pipeline`, and it stopped being a mail
   pipeline for reasons this project documents at length. A history that shows it always had the
   right name is a worse record than one that shows it earning the name.

A rename is a commit. It does not need to be a lie.

## Sequencing

**Do the free half now, the breaking half in one pass.** The `--dir` help text costs nothing and
misleads today. Everything else — the application name, the command family, `unit_summary.md` —
is one coordinated commit with a docs sweep, because doing it piecemeal
means the documentation describes a surface that never existed at any single moment.

**Feature 14b has shipped ([wave 48](../waves/48-every-message-rewrote-the-map.md)).** The live
resume file is `.acquisition.sqlite3`; `export_state.json` survives only as a read-never-written
fallback (same pattern as `export_metadata.json`). The artifact name decision that was blocking
this page is now settled. `conversion_history.json` has been retired
([wave 31](../waves/31-the-history-named-a-machine-not-an-archive.md)) and needs no name.

The rename pass ran as [wave 49](../waves/49-the-pipeline-was-named-for-the-mail-it-no-longer-is.md).

## What shipped

[Wave 49](../waves/49-the-pipeline-was-named-for-the-mail-it-no-longer-is.md) is
the one coordinated commit the Sequencing section called for.

**Feature 14b** (wave 48) shipped first: `.acquisition.sqlite3` is the artifact
name that had been the open block. This page's Sequencing section named that
dependency and said the rename pass was waiting on it. Wave 48 settled the artifact
name question; this wave ran immediately after.

**`corpus`** is the console script. `email-pipeline` stays as a hidden alias for one
release, dispatching to the same `email_to_disk.cli:main` entry point. The parser is
built with `prog="corpus"`. Old shims (`email-to-disk`, `convert-pdfs`,
`summarize-timeline`, `translate-markdown`) are unchanged.

**`import-imap` / `import-files` / `import-chat`** is the acquisition family.
`export` and `import` are hidden aliases for one release. `import-chat` was already
right. `COMMANDS_BY_NAME` answers both spellings; `corpus --help` lists the real name
once. `args.command` reports whichever spelling was typed, so a script checking it
must accept both during the alias window.

**`--archive-dir`** is the primary flag. `--dir` stays as alias; `dest="dir"` is
unchanged so every `args.dir` caller needs no edit. Help says: *"The archive this
pipeline owns: where units are written and analysed"*.

**`unit_summary.md`** is the per-unit summary. `email_summary.md` stays in
`ANALYSIS_OUTPUT_NAMES` (read, never written), the same migration contract
`export_metadata.json` set when it became `unit_metadata.json`. A leftover in an
existing archive is ignored, not deleted.

**DECISIONS #1 closed here:** `unit_summary.md`, for the pairing with
`unit_metadata.json`. `summary.md` stays in `ANALYSIS_OUTPUT_NAMES` only — the
reasoning on this page stands: re-adopting it would collide with the rule that
prevents the summariser from reading its own output back as an input.

**Python identifiers unchanged:** `run_export`, `write_email_summary`,
`export_emails`, `EmailAnalysis`, `process_mailbox_timeline` — renaming these waits
on the next schema or prompt batch, which carries its own staleness cost. The Python
package `email_to_disk` and git history are untouched, for the reasons this page's
"Not recommended: rewriting git history" section argues.

**`settings.py` dual flat/nested merge** did *not* ride this wave; see the wave 49
"What it deliberately left alone" section.

## Python layout is a different pass

The *modules* had the same mail-shaped and mechanism-shaped problem this page names for
commands and artifacts. That work did **not** wait on 14b — it does not migrate a mailbox —
and it landed as [wave 22](../waves/22-packages-at-the-top.md), steered by
[`docs/REFACTORING.md`](../REFACTORING.md). `extractors/` is `convert/`; gathering lives in
`acquire/`; `EmailAnalysis` is still any unit (next schema/prompt batch). Artifact and CLI
names stay on this page.
