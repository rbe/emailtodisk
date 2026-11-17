# Package layout and the decomposition pass

This was the steering document for one refactor. The pass landed as
[wave 22](waves/22-packages-at-the-top.md). What remains here is the map of
what moved, which names to use, and what this pass deliberately did not touch.

Read it before adding a module at the package root of `email_to_disk/`, and
before treating `extractors/` or a leftover `.py` at that root as current.

**Raised** 22 August 2026, from a code-structure review (Guido, Meyer, Uncle Bob, Clean Code)
and the owner's rule: *less mapping, and a directory that is all one kind of child.*

---

## Status

**Phase 2 done.** Packages at the top; gravity wells split; homonyms renamed.
On-disk keys and schema version unchanged. Recorded as
[wave 22](waves/22-packages-at-the-top.md). Product leftovers from the 22 August
audit: Phase 1 seams landed as [wave 23](waves/23-the-suite-could-not-see-a-seam.md);
Phase 2 (L1/I7, I1) landed as [wave 24](waves/24-the-export-already-knew-who-spoke.md);
L5 and I4/I5/I6 as [wave 26](waves/26-a-task-is-not-an-obligation.md).

| | |
|---|---|
| Blocked by | — |
| Does *not* wait on | [Feature 14b](features/14-scale-sqlite-state-and-sharding.md) — this pass moves Python, not archive files. 14b has now shipped as [wave 48](waves/48-every-message-rewrote-the-map.md) |
| Sister pass | [Feature 29](features/29-naming-what-this-became.md) — CLI names, `corpus`, `unit_summary.md`. **Done** as [wave 49](waves/49-the-pipeline-was-named-for-the-mail-it-no-longer-is.md). The pass waited on 14b (wave 48) for the artifact name decision; both have now shipped. |

---

## Decided

The owner settled these on reading the review:

1. **Packages at the top of `email_to_disk/`, modules one level down.** A directory listing must
   be all one kind of child. Mixing twenty leftover `.py` files with five subsystem packages is
   what makes the root hard to read — not the existence of modules.
2. **The convert stage is named `convert` everywhere it is a stage** — package, command, pipeline
   sentence. Not `extractors/` with a comment that means convert.
3. **The same pass decomposes the gravity wells.** Moving `mail_exporter.py` as a 1,426-line
   file into `acquire/` is a rename, not a refactor. Split along the seams the files already have.
4. **No framework.** No Pydantic, Click, Typer, asyncio, plugin entry points, logging framework,
   or Uncle-Bob `UseCase` classes. `cli.Command` already is the use-case object.

The Python package stays `email_to_disk` until something else rewrites every path in `waves/` and
`bugs/` ([feature 29](features/29-naming-what-this-became.md)). The console script rename to
`corpus` is that page's job, not this one.

---

## What "understandable" means here

A human lists a folder and asks "what are the parts?" That only works if every child is the same
kind of thing, and if the name on the folder is the name on the command.

**Less mapping.** If the CLI says `convert`, the package is `convert/`. A comment that translates
`extractors/` into "the convert stage" is the name admitting it failed. Meyer: one name per
abstraction; synonyms are a specification defect. Clean Code: names that need a translation
comment are wrong.

**Not flattening.** Seventy `.py` files in one directory is harder than five packages plus a thin
kernel. **Not one-file packages** (`identity/identity.py`). A package exists when several modules
share a reason to sit together.

---

## convert, not extractors

The pipeline sentence is already `acquire → convert → summarize → render`. The command is already
`convert`. `extractors/` names a *mechanism* (a registry of format plugins) and collides with the
other extract: typed records in `analysis.json`.

Wave 2b named the package after the registry because that was the move then
(`pdf_converter` → many format handlers). The stage is larger now. The stage name won.

| Surface | Name | Why |
|---|---|---|
| Stage package | `convert/` | Matches the command and the pipeline sentence |
| CLI command | `convert` | Already this; do not rename it to `extract` |
| Format plugin (inside `convert/`) | one module per format (`pdf.py`, `office.py`, …) | Drop the word *extract* from this layer so analysis keeps it. `PdfExtractor.extract()` becomes `to_markdown()` (or `convert()`) in the same pass |
| Format registry | stays, moves under `convert/` | Meyer's single choice: one place that knows the suffixes. Do not scatter it |

The same rule, applied once, for the rest of the tree:

| Kind | Name | Why this is not a synonym |
|---|---|---|
| Gathering package | `acquire/` | The stage. The owner accepted this word for "copy from a source we do not own" |
| Gathering commands | `import-imap`, `import-files`, `import-chat` | Specializations of acquire. Already decided in [feature 29](features/29-naming-what-this-became.md); this pass does not have to ship the CLI rename, but new modules use these names in comments and docs |
| Analysis package | `analysis/` | Umbrella for summarize, render, verify, store — more than one command |
| Analysis commands | `summarize`, `render`, `reverify`, `report` | Two-plus operations, one package. Not the extractors bug |
| Index package | `index/` | Same shape: `index`, `query`, `relate` live together |
| LLM package | `llm/` | Not a command. The local-only gate stays here |

---

## Target listing

After this pass, `ls src/email_to_disk/` should be the architecture diagram.

```
email_to_disk/
    __init__.py          empty, or version only
    cli.py               the program — the one module allowed beside settings
    settings.py          frozen PipelineSettings; everything takes this
    secrets.py           Keychain; stays next to cli.py
    acquire/             IMAP, directory import, chat
    convert/             today's extractors/, renamed and split
    analysis/            schema, verify, store, pipeline, render, shards
    index/               SQLite view, people, query, relate
    llm/                 providers, factory (privacy gate), chunking
    archive/             storage split, identity, timestamps, provenance, body_outcome
    prompts/             Markdown, not Python
    serve/               the loopback workshop (added after this pass, wave 61)
    diag/                the redacted diagnostic bundle (added after this pass, feature 36)
```

`cli.py`, `settings.py`, and `secrets.py` are the kernel, not a third kind of leftover. Everything else is a
package. `prompts/` is data and already honest. `serve/` and `diag/` were added later on the same
rule: a package at the top, never a module at the root.

**Shims.** None at the package root, and `corpus` is the only console script since
[wave 116](waves/116-what-each-module-left-was-still-on-the-list.md). There is no
`load_configuration`; `PipelineSettings.resolve()` is the only settings path. Do not add re-export
modules at the package root. One facade remains inside a package: `acquire/mail_exporter.py`
re-exports `acquire/imap.py`, `mime.py` and `attachments.py` for `serve/importing.py` and
`cli.py`'s `import-imap`, which imports it only when it runs. A caller that reads mail already on
disk imports from `acquire/mime.py`, which loads no IMAP module (`threads`, `duplicates`;
[audit L9](AUDIT-2026-08-22.md#l9), pinned by `tests/test_m7c_layering.py`).

**Not in this pass (feature 29):** `email_summary.md` → `unit_summary.md`,
console script `email-pipeline` → `corpus`, command `export` → `import-imap`.
Those are user-facing names — and they have now landed as
[wave 49](waves/49-the-pipeline-was-named-for-the-mail-it-no-longer-is.md).
This pass did not migrate a mailbox, and wave 49 is the pass that did.

---

## What the review measured

`src/email_to_disk/`, 22 August 2026: **70** modules, **22,282** lines. **38%** still at the
package root. **22** files over 400 lines. Five files hold **27%** of the tree:

| File | Lines | What is mixed |
|---|---:|---|
| `mail_exporter.py` | 1,426 | IMAP, MIME, HTML body, attachments, identity, export state, `main` |
| `analysis/schema.py` | 1,319 | Dataclasses, JSON Schema blobs, serde, mini-validator, token helpers |
| `storage.py` | 1,260 | Export state, unit load, convertible walk, conversion history, timeline writes |
| `cli.py` | 1,014 | Runners and argparse — acceptable glue. Phase 0: no subcommand is an argparse error, not a missing `interactive_menu` |
| `settings.py` | 919 | Frozen types plus dual flat/nested config merge. **Still open** — migration layering is the cost of not rewriting archives; wave 49 (feature 29) was the CLI rename, not this. A third dedicated pass, if ever. |

The packages that already exist (`analysis/`, `extractors/`, `chat/`, `llm/`, `index/`) show
where later waves went. Mail export, storage, CLI, and settings never moved.

The small modules are the standard this tree set for itself: `timestamps.py` (51),
`body_outcome.py` (98), `identity.py` (166), `llm/factory.py` (75), `analysis/links.py` (71).
Splits should look like those, not like a new style.

### Homonyms to kill in the same pass

Three types named `ExtractionResult` (MIME body facts in `mail_exporter.py`, sidecar Markdown
was the third — now `ConversionResult` in `convert/base.py`; LLM chunk records in
`analyzers/structured.py` still share the MIME name). Two types named
`Conversation` (`chat/messages.py` vs `analysis/conversations.py`). Two clocks were
`timestamps.now()` (naive local seconds) vs `analyzers.base.utc_timestamp()` (UTC);
phase 0 killed the second. Analyses now stamp with `timestamps.now()`, same as every
other pipeline artifact. Existing `generated_at` values that carry an offset still
compare correctly (`_sources_changed_since_analysis` already normalised them).

A name that means three things means nothing. Rename locally; no schema bump.

---

## Four voices (what they agree on)

They disagree about ceremony. They agree about this tree.

**Guido.** Python's unit of design is the module. A 1,400-line file is a package that has not
admitted it yet. Frozen dataclasses, argparse, registries that earn their keep, prompts as files,
filesystem as source of truth: keep. Do not add a validation library to feel modern.

**Meyer.** One name per abstraction. The format registry is the Single Choice Principle and must
survive the rename. `analysis_from_dict` coerce-and-default is a contract with a hole — the
schema exists, load does not enforce it (worth a later pass, not this one).
`load_quietly` that prints is a command pretending to be a query.

**Uncle Bob.** Screaming architecture: `ls` reads acquire, convert, analysis, index — what the
system *does* — not extractors, ollama, sqlite. Dependencies point inward: `identity` and
`body_outcome` must not import IMAP or Tesseract. Today's lazy `storage` → extractors import is
the inner layer knowing the outer; after the split, `archive/` asks `convert/` for suffixes, or
`convert/` asks `archive/` for paths, not both. Do **not** add a `UseCase` folder.
`Command` in `cli.py` already is that.

**Clean Code.** A comment mapping `extractors` → convert is a failed name. `ArchiveStorage` and
`mail_exporter.py` have more than one reason to change. The small modules are the size to split
toward.

Honest limit: this is a CLI over a directory, not a hexagonal web app. The dependency rule and
the names are the useful parts. The folder costume is not.

---

## How to do the pass

Three phases, in order. Do not start phase 2 until phase 1's suite is green. File ownership
below is for parallel agents with **disjoint trees** — the project's usual rule.

### Phase 0 — honesty, no moves — **done**

Small enough to land first, and they bite today. Own the listed files only.

| Cut | Files | Note |
|---|---|---|
| ~~Define or delete the no-command path~~ | `cli.py` | **Deleted.** A missing subcommand is `argparse` `required=True` (exit 2 + help). No menu to restore: the registry already generates the subparsers, and the README had already stopped advertising one. Closes audit C1 |
| ~~`atomic_write_text` for `relations.json`~~ | `index/adjudicate.py` | **Done.** Same helper analyses already use |
| ~~One clock: `timestamps.now()`~~ | `timestamps.py`, `analysis/analyzers/base.py`, callers | **Done.** `utc_timestamp` is gone. New analyses stamp local seconds, like every other artifact |

### Phase 1 — rename `extractors/` → `convert/`

~~Mechanical. Package moved, types renamed (`Converter` / `ConversionResult` /
`to_markdown()`), callers pointed at `email_to_disk.convert`. Analysis
`ExtractionResult` (records) and MIME `ExtractionResult` (mail body) were left
alone (renamed in phase 2). No `extractors/` shim.~~

### Phase 2 — packages at the top, then split

**Moves first, then splits**, so git history follows the file and the split is a second commit
per gravity well.

| Agent owns | Move | Then split |
|---|---|---|
| acquire | ~~`mail_exporter.py`, `importer.py`, `chat/` → `acquire/`~~ **Done.** Also `duplicates.py` | `mail_exporter.py` along IMAP session / MIME body / attachment write. Chat stays a subpackage |
| convert | ~~already `convert/` from phase 1~~ | ~~`driver.py` split: `sidecar.py` (single-file write + guards), `driver.py` (batch orchestration, history, CLI)~~ **Done.** |
| archive | ~~`storage.py`, `identity.py`, `timestamps.py`, `body_outcome.py`, `provenance.py`, `html_text.py`, `email_tools.py` → `archive/`~~ **Done.** Also `control.py` | ~~`export_state.py` / `units.py` / `conversion.py`; `ArchiveStorage` stays in `storage.py` and re-exports. Timeline writes left on the class.~~ **Done.** |
| analysis | ~~no move of the package~~ `threads.py`, `translator.py`, `context_block.py` landed here | ~~`schema.py` types only; JSON Schema blobs in `extraction_schema.py`; serde in `serde.py`.~~ **Done.** |
| names | ~~MIME `ExtractionResult` → `MimeBody`; LLM `ExtractionResult` → `ChunkRecords`; chat `Conversation` → `ChatConversation`; analysis `Conversation` → `AnalysedConversation`.~~ **Done.** Local renames, no schema version |

`cli.py` and `settings.py` stay at the root. Leftovers moved with the stage they serve:

| module | went to | why |
|---|---|---|
| `duplicates.py` | `acquire/` | operates on exported mail |
| `threads.py` | `analysis/` | the graph `conversations.py` joins to facts |
| `translator.py` | `analysis/` | opt-in presentation stage |
| `context_block.py` | `analysis/` | the extraction contract; chat writes what analysis splits |
| `budget.py` | `llm/` | schema / context / token / timeout agreement |
| `control.py` | `archive/` | the mailbox control file |
| `secrets.py` | stays next to `cli.py` | Keychain; do not invent a one-file `secrets/` package |
| `pdf_converter.py`, `timeline_summarizer.py`, `config.py` | deleted | they were re-export shims; console scripts point at the real modules |

**Import graph.** After the split, `archive/` must not import `convert/` at module level. The
existing lazy import in `storage.find_convertible_attachments` is the cycle to break: either
pass the suffix set in from the convert driver, or keep one lazy import with the same comment
it has today. Do not introduce a third cycle.

**Tests.** Hermetic suite must stay the default entry (`make test`). Do not point anything at a
real mailbox. Do not weaken the local-only gate. Verify by running the suite *and* grepping that
`email_to_disk.extractors` is not a live package.

### Phase 3 — not this pass

- `EmailAnalysis` → a unit-shaped name: next **schema/prompt batch**, because it changes stored
  JSON and `prompt_id` / staleness. Do not sneak it in here.
- `settings.py` dual flat/nested merge: did **not** ride wave 49 (feature 29 CLI rename). Still open; a third dedicated pass if ever. Not a CLI name, not a third time.
- `validate_against_schema` on the load path: worth doing, separate from layout.
- Retiring `conversion_history.json`: **done** as [wave 31](waves/31-the-history-named-a-machine-not-an-archive.md) / [bug 52](bugs/extraction.md).
- Incremental index, `people merge`, auto-`index` after summarize: already decided no.

---

## What not to do

- Do not flatten the tree.
- Do not wrap every leftover module in a one-file package.
- Do not rewrite git history to erase old names ([feature 29](features/29-naming-what-this-became.md)).
- Do not split unit folders into inputs/outputs ([DECISIONS](DECISIONS.md) #11).
- Do not auto-run `index` after `summarize` ([DECISIONS](DECISIONS.md) #10).
- Do not "also quickly" rename `email_summary.md` in the same PR. (Done as wave 49; the lesson holds: do not stuff the next non-name change into the same commit.)

---

## See also

- [Feature 29](features/29-naming-what-this-became.md) — application name, CLI family, artifact
  names. This document is the Python-layout half of the same vocabulary problem.
- [DECISIONS.md](DECISIONS.md) — open queue; A5/A6 landed as [wave 29](waves/29-the-fingerprint-could-not-see-the-instruction-or-the-re-chunk.md); A1/A2/A8 landed as [wave 30](waves/30-the-caveat-could-not-see-the-cut-or-the-reason.md); §7.4's local-only gate re-attack landed as [wave 36](waves/36-the-gate-checked-the-name-not-the-hop.md); the Ollama/oMLX parity inventory landed as [wave 37](waves/37-the-backends-differed-in-more-places-than-the-table.md); `chunking.py` overlap landed as [wave 38](waves/38-the-next-chunk-started-with-more-than-it-could-hold.md); `translator.py`'s re-attack (bugs 61–62) landed as [wave 39](waves/39-the-prefix-made-a-translation-look-like-a-source.md); the last §7.4 cluster (bugs 63–64) landed as [wave 40](waves/40-a-recorded-no-hid-the-page-that-said-otherwise.md); audit Phase 4 started as [wave 41](waves/41-the-password-was-filed-under-no-one.md) (C9/C10 partial); Phase 4 continued as [wave 42](waves/42-the-unload-returned-before-the-stop.md) (C4–C6, C8); C7 and L7 landed as [wave 43](waves/43-a-file-of-typos-looked-like-no-file.md); I3 landed as [wave 44](waves/44-the-until-excluded-the-month-it-named.md); A4 landed as [wave 45](waves/45-the-skip-died-on-a-typed-overlap.md); ACQ-4 landed as [wave 46](waves/46-a-quoted-uidvalidity-superseded-the-mailbox.md); the Phase 4 remainder landed as [wave 47](waves/47-the-two-spellings-were-two-messages.md); feature 14b landed as [wave 48](waves/48-every-message-rewrote-the-map.md); there is no queued next product slice. Phase 3 started as [wave 28](waves/28-the-budget-did-not-count-the-background.md). [Feature 34](features/34-pdf-comment-anchoring.md) landed as [wave 27](waves/27-a-comment-needs-the-text-it-was-written-about.md).
- [waves/README.md](waves/README.md) — why the tree looks like this; this pass is [wave 22](waves/22-packages-at-the-top.md). Wave 2b named `extractors/`.
- [artifacts.md](artifacts.md) — files on disk, not modules. Unchanged by this pass.
- [AUDIT-2026-08-22.md](AUDIT-2026-08-22.md) — C1 (`interactive_menu`) was phase 0 of this pass
  and is closed in code. Do not fold it into `docs/bugs/` from this page; the audit is a snapshot.
