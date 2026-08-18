# 9. A `Source` abstraction: where documents come from

One design idea proposed by the project owner, part of the set indexed in [`docs/features/README.md`](README.md) — read that first for how these ideas rank against each other and what they have in common.

---

**Four proposals, one feature.** Multiple mail accounts ([10](10-multiple-accounts-and-folders.md)),
a directory on disk as input ([11](11-directory-as-input-source.md)), `.txt`/`.md` as input
documents ([12](12-text-and-markdown-as-input.md)), and chat exports
([13](13-chat-exports-as-a-source.md)) are the same question wearing four hats: *where do
documents come from*. Built one at a time they become four special cases inside `storage.py`;
built once they are four implementations of one interface.

**What it is.** A `Source` yields **analysis units**. A unit is a group of related documents
plus its metadata — identity, timestamp, participants — and it is what the analysis stage runs
against, once.

| Source | one unit is |
|---|---|
| mailbox | an exported email folder |
| directory | a file, or a subdirectory |
| chat export | a time slice of the conversation |
| several accounts | several Sources |

This is a generalisation of a type that already exists rather than a new concept.
`storage.EmailContext` is already exactly an analysis unit: `subject`, `sent_at`, `sender`,
`recipients`, a `source_documents()` mapping of filename to text, and `header_participants()`.
`verify_analysis(analysis, sources)` consumes nothing but that filename-to-text mapping. What is
welded to IMAP is only how a unit gets *built*: `MailboxStorage.list_email_dirs()` enumerates
directories matching `*_*` under one tree, and `load_email_context()` populates the context from
`export_metadata.json` and `email.eml`. Split enumeration from analysis and the rest of the
pipeline does not care where a unit came from.

**The extraction half already exists.** The extractor registry already covers `.txt`, `.md`,
`.csv`, `.html`/`.htm`, PDF (with an OCR fallback), Office and images, and registering a format
is one `register(...)` call. Features [11](11-directory-as-input-source.md) and
[12](12-text-and-markdown-as-input.md) need almost no extraction work — they need enumeration
and metadata.

**Settled: every Source operates on a tree the pipeline owns.** [Feature 11](11-directory-as-input-source.md)
decided that a directory Source does not write into a folder it does not control: `import` copies
the input into an owned tree first, then processing proceeds identically — the same relationship
`export` already has to IMAP. That means no Source implementation has to special-case where its
derived output goes; sidecars and per-unit summaries land beside their unit in the owning tree.
(The merged timeline is the exception, because [10](10-multiple-accounts-and-folders.md) puts each
account in its own tree — where cross-account artifacts live is still open there.) This
makes the abstraction simpler, not more complex — enumeration is the only thing that varies by
Source, not write placement.

**Settled: the timeline is merged across accounts and across all data.** The direct consequence
is that message identity must become globally unique. `(source, account, uidvalidity, uid)` is
the minimum: two mail accounts collide on UID 4711 immediately, and `ExportState` today is keyed
on the UID string alone, guarded by a single `(server, folder, uidvalidity)` triple for the whole
file. See [feature 5](05-content-addressed-message-identity.md) — that composite key is a
*locator* (where this message was fetched from), while feature 5's content hash is an *identity*
(which message this is). Both are needed and they answer different questions: the locator is what
export state is keyed on and what makes an incremental re-run correct; the identity is what tells
you two locators point at the same message — the same mail filed in two folders, or the same
thread reaching two accounts — which is exactly the question a merged timeline asks on every row.

**Cost.** Substantial, and it is the only item in this set that is. It touches `storage.py`,
`analysis/pipeline.py`, and the state layer. Doing it before the features that depend on it is
the whole point; doing it after means doing each of them twice.

**Decided: a `Source` is thin.** It enumerates, segments, identifies and materialises units into
the pipeline-owned tree. It does not own extraction. The format registry keeps file→text for
every source, chat included.

The decisive argument is one already settled: **the copy-into-owned-tree decision ([feature
11](11-directory-as-input-source.md)) already forces this.** By the time extraction runs, the
source is gone — `import`/`export` have already copied or written the unit's documents into a
folder the pipeline owns, and every downstream stage, extraction included, sees nothing but that
folder of files. There is no live IMAP connection or chat export object left for an extractor to
call back into even if the boundary were drawn the other way; the tree is the only thing left to
extract from.

Two more reasons support the same conclusion:

- **The bounded context is *acquisition*, not extraction.** A PDF is a PDF regardless of whether
  it arrived by mail, by directory import, or as a chat attachment — format handling is a shared
  supporting subdomain, not a property of where the file came from.
- **Source-owned extraction produces a source × format matrix instead of source + format** — N
  implementations of "extract a PDF" that drift apart one bug fix at a time. This codebase has
  already paid that cost, three times over, in the shape of duplicated-logic bugs rather than
  hypothetical ones:
  - the `html_text` blanking bug ([bug 18](../bugs/export.md), and the earlier `<meta>`/`<link>`
    void-element instance of the same class in
    [wave 2b](../waves/07-wave2b-extractor-registry.md)) survived partly *because* a second code
    path worked around it instead of fixing the root: wave 2b's own account records "a regex
    workaround in `plain.py` to route around it," which is exactly what a second extraction path
    looks like once it exists;
  - sidecar naming guesses a file's role from its filename in more than one place —
    `is_pipeline_output`, `is_generated_markdown`, and `existing_sidecar_for`/`sidecar_path_for`
    are four separate functions in `storage.py`/`extractors/driver.py` answering the same "is
    this ours?" question, which is exactly how `is_generated_markdown` misclassified genuine
    legacy sidecars as translations ([bug 19](../bugs/extraction.md); see
    [feature 2](02-sidecar-provenance-tracking.md) for the structural fix);
  - the boolean env deny-list ([bug 34](../bugs/config-cli.md)) was the same unsafe parsing rule
    copy-pasted to three call sites in `settings.py` rather than written once.

  A Source-owned extraction boundary reintroduces this shape deliberately, once per Source.

**The chat case looks like a counterexample and is not.** Splitting a chat export into bursts
([feature 13](13-chat-exports-as-a-source.md)) is *segmentation*, not extraction — it decides
where a unit's boundaries are, not how to turn bytes into text. Once a burst is materialised as a
`.txt` file — required anyway, since `verify_analysis(analysis, sources)` checks every quote
against a filename-to-text mapping and an ephemeral in-memory slice can never appear in one —
extraction is the ordinary plain-text path already in the registry. `.eml` is the same shape:
parsing MIME into a body plus attachments is the Source's job (it is, after all, how the unit's
documents come to exist at all), but turning `report.pdf`, once extracted from that MIME
structure, into text is not — that's the registry's job regardless of which Source produced the
PDF.

**Where the owner's instinct is right.** A Source does know things a format cannot infer —
sender, timestamp, thread membership, conversation participants. That is real and stays real; it
is recorded as **metadata carried alongside the unit** (`EmailContext.header_participants()` is
the existing example), never as extraction. The two are orthogonal: a Source's job is to say who
sent this and when; the registry's job is to say what it says.

This preserves the seam the pipeline already has, where `export` writes files and `convert`
extracts them — a `Source`'s enumerate/segment/identify/materialise step generalises `export`,
and the registry generalises `convert`, unchanged.

**Still open:** what identifies a unit when there is no UID and no `Message-ID` — a content hash
is available everywhere and is the obvious answer, but it makes identity change whenever the file
does.

---

## What shipped, and the one thing this page did not name

**Partly delivered.** The unit record and the acquisition seam exist;
[11](11-directory-as-input-source.md) and [12](12-text-and-markdown-as-input.md) are built on them.
[10](10-multiple-accounts-and-folders.md) and [13](13-chat-exports-as-a-source.md) are not.

**The cost estimate was wrong, and this page's own decisions are why.** It says the work "touches
`storage.py`, `analysis/pipeline.py`, and the state layer". Follow the two things it settles —
every Source writes into a tree the pipeline owns, and a Source is thin — and the middle one drops
out entirely: **by the time analysis runs there is no Source left.** `list_unit_dirs` plus
`load_unit` already *is* the universal reader, and `verify_analysis` already consumes nothing but
filename→text. `analysis/pipeline.py` needed no change at all.

**What actually had to generalise is the thing this page does not name.** `EmailContext` was
already an analysis unit — the page says so — but `export_metadata.json` is mail-shaped in a way
nothing else could fill: `uid`, `uidvalidity`, `folder`, `message_id`, `date_synthesised`. That
record is now `unit_metadata.json` with a `kind`, and `export_metadata.json` is **read, never
written**: renaming files across an existing archive is a migration whose only product is a tidier
name, and the legacy read costs one `exists()` on a path already being stat-ed.

An absent `kind` reads as mail. That is a fact about this codebase's history — nothing but the mail
exporter could create a unit before the field existed — rather than a guess about the folder, which
is why it is a default and not an `UNKNOWN` member, unlike
[feature 25](25-provider-capabilities-and-inference-provenance.md)'s inference provenance where
unknown genuinely is unknown. A `kind` written by a *later* version does not make a folder
unreadable either: the mail fields are still the ones this version knows how to read, and refusing
the folder would answer "is this readable?" with "no" to protect against a question that has a safe
answer.

**The rename was the bulk of it, and it is what the abstraction mostly consists of:**
`EmailContext` → `AnalysisUnit`, `load_email_context` → `load_unit`, `list_email_dirs` →
`list_unit_dirs`, `MailboxStorage` → `ArchiveStorage`, `attachment_texts` → `documents`. Around 180
references, no behaviour change.

**Its still-open question is answered.** "What identifies a unit when there is no UID and no
`Message-ID` — a content hash is available everywhere and is the obvious answer, but it makes
identity change whenever the file does." It does, and that is correct rather than a drawback: an
edited document *is* something the archive has not seen, and silently keeping the stale copy under
the old identity would be the worse failure. `identity_for_documents` folds each file's byte digest
together with its name, so a rename is also a new unit — a folder is identified by what it holds
and by what those things are called.

**And the metadata half of the page's "where the owner's instinct is right" section grew a
consequence it did not foresee.** It says a Source knows things a format cannot infer — sender,
timestamp, participants — "recorded as metadata carried alongside the unit". True, and for a
directory there is no such metadata to carry: no envelope, so no participants. Schema 7's answer is
that the *documents* can name them, if the model quotes the text that does. See
[11](11-directory-as-input-source.md).

---

## The interface question, now answerable

The section above was written when the seam carried two acquisition implementations.
[Feature 13](13-chat-exports-as-a-source.md) added the third, which is the first point at which
"should there be a `Source` base class?" can be answered from evidence rather than guessed at in
advance — and the honest answer, having built all three, is **not yet**.

What the three genuinely share is thin:

| step | `export` | `import` | `import-chat` |
|---|---|---|---|
| enumerate | IMAP `SEARCH`, resumed from a UID cursor | one level under the import root | parse, then cut at silences |
| identify | `Message-ID`, else a content digest | digest of the files and their names | digest of the rendered segment |
| materialise | write `.eml`, body, attachments | copy the files in | write the segment as the unit's body |

Only *identify* and *materialise* have the same shape across all three, and both already run through
shared code — `identity.py` and the unit-metadata writer. **Enumeration, the part a base class
would exist to abstract, has nothing in common between them**: one is a resumable network cursor,
one is a directory walk, one is a segmentation policy over a parsed stream. A common signature over
those three would be a place to put a docstring.

The two things that would change the answer:

- **A fourth source that enumerates like an existing one.** Signal and other chat formats are
  parsers behind `import-chat`, not new sources, so they do not count. A second *mailbox protocol*
  would.
- **A caller that has to treat sources uniformly.** There is none today: acquisition is chosen by
  the user at the command line, and every stage after it reads the tree. If something ever has to
  loop over "all configured sources" — a scheduler, or a single `acquire` command — that is the
  caller the interface would exist for, and its needs should shape it.

Until then this stays three functions and one unit record, which is what the page's own **"a
`Source` is thin"** decision points at when followed all the way down.

## Delivered

- The unit record and the `kind` that distinguishes mail, documents and chat.
- `AnalysisUnit`, `ArchiveStorage`, `load_unit`, `list_unit_dirs` — the vocabulary, renamed.
- Three acquisition stages writing into the tree the pipeline owns.
- The globally unique identity the merged timeline needs, via
  [feature 5](05-content-addressed-message-identity.md)'s mechanism, plus the per-stream locator
  [feature 10](10-multiple-accounts-and-folders.md) forced — kept apart by directory rather than
  folded into one composite key.

**Still open:** the formal interface above, and nothing else.
