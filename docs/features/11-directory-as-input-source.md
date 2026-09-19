# 11. Any directory on disk as an input source

One design idea proposed by the project owner, part of the set indexed in [`docs/features/README.md`](README.md) — read that first for how these ideas rank against each other and what they have in common.

**Decided.** The pipeline never writes into a folder it does not own; `import` copies input into
an owned tree first, and a subdirectory of the import root is one analysis unit. One question
remains open — see below.

---

**What it is.** Point `summarize` at a directory that never came from a mailbox and get the same
typed records, verification and timeline out. Under [feature 9](09-source-abstraction.md) this is
a `Source` whose units are files or subdirectories.

**Most of it already exists.** The extractor registry already handles PDF (with OCR fallback),
Office, images, `.csv`, `.html`/`.htm` and `.txt`; extraction, chunking, verification and
rendering are all indifferent to where the text came from. What is missing is *metadata*, and it
is missing because a loose file has no headers:

| `EmailContext` field | from a mailbox | from a directory |
|---|---|---|
| `subject` | `export_metadata.json` | the filename |
| `sent_at` | the `Date` header | file mtime, or a date parsed out of the name |
| `sender` / `recipients` | `email.eml`, read as ground truth | nothing — empty |
| `attachment_texts` | sidecars in the folder | the file's own sidecar |

`header_participants()` returning empty is not a degradation to paper over: participants are
currently *never* left to the model precisely because the headers are ground truth, and a
directory has no ground truth to offer. Either the `Participant` list is legitimately empty for
these units, or the model is asked for it — which is a different quality regime, and the
distinction should be visible on the record.

**Problem it solves.** The pipeline's value is "verifiable typed records over a pile of
documents". Requiring the pile to have arrived by IMAP is an accident of where the project
started.

**Cost.** Small once feature 9 exists: an enumerator, a metadata mapping, and an importer. Not
worth building before it — a second bespoke enumeration path inside `storage.py` is the thing
feature 9 exists to prevent.

**Decided: `import` copies into an owned tree; the pipeline never writes into a folder it does
not control.** Every write path today puts derived output *next to* its input:
`sidecar_path_for` appends `.md` in the attachment's own directory, and `write_email_summary`
writes into the message folder. Pointed at a mailbox the pipeline itself created, that is
correct. Pointed at the user's own document folder, it would mean scattering `.md` sidecars and
`email_summary.md` files through directories the pipeline does not own, with `MASTER_TIMELINE.md`
having nowhere obvious to land at all. The owner's answer: copy the documents into a folder the
pipeline owns first, then process normally — no in-place writes, no mirrored-output path mapping
to maintain.

The framing that makes this consistent rather than bolted-on: **`import` is to a directory what
`export` is to IMAP.** Both copy from a source the pipeline does not control into a tree it does;
after that, every downstream stage — extraction, analysis, rendering — is identical and needs no
special case for where a unit originally came from. This is also why it simplifies
[feature 9](09-source-abstraction.md)'s `Source` abstraction rather than complicating it: a
`Source` only has to answer "how do I enumerate", never "where do I write".

It also settles the `report.md.md` question in [feature 12](12-text-and-markdown-as-input.md):
once import has copied the input into an owned tree, writing a sidecar next to it is the same
in-place write the mailbox case already does, and provenance is recorded at import time rather
than inferred from the collision.

**Decided: a subdirectory is one analysis unit.** The rule has three parts:

- A subdirectory of the import root is **one unit**, however many files it holds. This is the
  case the mailbox already models — a message folder is a body plus its attachments — so a folder
  of scanned pages belonging to one document lands as one unit with several source files, which
  is what makes cross-file events in the same matter mergeable and quotable against the right
  file.
- A **loose file at the import root is its own unit**, so 400 invoices dropped in a folder become
  400 units rather than one. No configuration switch is needed to get either behaviour: the user
  expresses the intent by how they lay the input out, which is the thing they are already doing
  when they organise their own documents.
- A subdirectory holding an **unreasonable number of files needs a size guard**, not a silent
  reinterpretation. Someone will eventually point `import` at a folder of 5,000 loose files
  nested one level down, and turning that into a single unit would mean one analysis unit whose
  extracted text cannot fit any chunk budget and whose verification summary describes 5,000
  documents at once. The guard refuses (or requires an explicit override) rather than guessing
  that the user meant something else — the same fail-loud shape used elsewhere in the project.

Nested subdirectories below the first level are part of the unit their top-level ancestor
defines; the unit boundary is the *first* level under the import root, not every level.

**Still open.**

- **Re-import behavior.** Importing the same folder twice should not duplicate work. The
  candidate answer is a content hash computed at import time, checked against what is already in
  the owned tree, plus the original path recorded as provenance so derived output can still be
  traced back to where it came from. This overlaps directly with
  [feature 5](05-content-addressed-message-identity.md), which proposes the same content-hash
  identity for the mailbox case — the two should probably share one mechanism rather than invent
  two.

---

## What shipped

`email-pipeline import --from DIR`, plus `--dry-run` and `--max-files`. Every decision on this page
was implemented as written; the only open question it left is answered below.

**The unit rules are exactly as decided**, and the part worth restating is that no flag chooses
between them: a subdirectory is one unit however many files it holds, a loose file at the root is
its own unit, and nesting below the first level belongs to the top-level ancestor. The user
expresses the intent by how they lay the input out, which is what they were already doing when they
organised their documents. The size guard names the directory and the flag that would accept it,
rather than silently reinterpreting it.

**The open question is closed, with the mechanism this page predicted.** It asked for "a content
hash computed at import time… this overlaps directly with
[feature 5](05-content-addressed-message-identity.md) — the two should probably share one mechanism
rather than invent two." They do: `identity_for_documents` folds each file's byte digest together
with its *name*, so re-importing an unchanged folder is a read rather than a duplicate, editing a
document produces a unit the archive has not seen, and renaming one does too — a folder is
identified by what it holds and by what those things are called.

Byte digests here, not `digest_text`'s whitespace-normalised ones. That normalisation exists
because two deliveries of one mail differ in their envelope; an imported file has no envelope, and
a scan or a spreadsheet is not text at all.

**Two bugs this found, both about writing on top of something.**

- The unit folder id was a sequence number, and `create_unit_dir` calls `mkdir(exist_ok=True)`. So
  importing an edited version of the same folder within the same minute derived the same folder
  name and copied the new files **on top of the old ones** — one unit holding two versions of a
  document, with nothing to show it had happened. The id now comes from the identity, which cannot
  collide unless the content and the names are identical, and that case never reaches the copy.
- A file called `email_summary.md` or `analysis.json` in the user's own folder would be copied
  under its own name and then destroyed by the render stage. `unique_path` resolves a collision
  with a file that is already there; it cannot resolve one with a file we have not written yet.
  Reserved names are prefixed on copy.

**One narrowing this page did not anticipate.** Discovery could not reuse `is_pipeline_output`,
which claims the whole `.md` extension. That rule is correct inside a mailbox and exactly wrong in
somebody's documents folder — it would have skipped precisely the files
[feature 12](12-text-and-markdown-as-input.md) exists to accept. Import excludes dotfiles, anything
the source folder's own `.sidecars.json` claims, and — only when the source folder is recognisably
one of ours — the reserved names. So pointing `import` at a previous archive does not re-ingest its
sidecars, while a folder that merely happens to contain a file named like one of ours keeps it.

**Participants are no longer empty for these units.** This page argued that a directory has no
ground truth to offer and that the choice is therefore between an empty list and a different
quality regime. The owner rejected the framing, correctly: a folder holds documents that name their
own participants — an issuer block, a letterhead, a signature — and discarding those is a worse
answer than the documents already contain.

Schema 7 takes the third option the page did not consider. The model may name a participant **only
by quoting the text that names them**, enforced by the extraction schema rather than by the prompt,
and that quote is verified exactly like an event's. So it is not a softer regime — it is a
citation, and an unverifiable one fails the same way an unverifiable event does. Header
participants keep their existing status: ground truth, never asked of the model, no quote to check.
`ParticipantSource` records which of the two any participant is, with `unrecorded` as the third
state for everything written before the field existed.

**Measured, and it took two attempts.** The first version wrote the participants example into the
prompt as an eight-line block and added a rule restating what the schema already enforces. That
cost the corpus the `request` event again — `{deadline: 1, request: 1}` became `{deadline: 2}` —
and pushed the `statement` share back up from 11.8% to 16.7%. Collapsing the example to one line
and the rule to one clause, with the *schema unchanged*, recovered it and then some:

| | before schema 7 | verbose prompt | shipped |
|---|---|---|---|
| failing groups | `forwarded_message` | `explicit_request`, `forwarded_message` | **none** |
| `statement` share | 11.8% | 16.7% | **5.9%** |
| events | 17 | 18 | 17 |

`forwarded_message` had failed in **every** measurement taken this session, including the original
baseline, always missing its `payment`. Requiring participants to be quoted is what made it appear.
That is one run on one fixture and is not a mechanism, but the stamp differs, so it is an effect
rather than noise — and it is the first time all seven groups have passed at once.

**Then the quote was flattened, and that needed its own isolation run.** The owner's real run
forced `llm.enable_thinking` off (see [bug 49](../bugs/llm.md)), which moved a third stamped
variable, so the first comparison confounded schema shape, prompt wording and the thinking setting
at once. Holding thinking off and varying only the schema:

| thinking off | `other` | `statement` | failing |
|---|---|---|---|
| nested `source` | **0.0%** | **17.6%** | `explicit_request`, `genuine_other` |
| flat `quote` | 6.2% | 6.2% | `explicit_request`, `forwarded_message` |

Two failing groups either way, so the count does not decide it — the distribution does, and it is
the distribution [bug 39](../bugs/analysis.md) is about. With the nested schema the `other` kind
**disappears entirely**: `genuine_other` regressed to `statement`, which is the over-correction
[feature 23](23-fixtures-covering-every-fact.md) built that fixture to catch, and `statement` went
back to its pre-language-rule level. The flat quote holds both at 6.2%. Flat ships.

## What shipped: `--knowledge` ([wave 78](../waves/78-a-handbook-is-not-a-conversation.md))

`import-files --knowledge` writes `register: knowledge` on the units it
copies. The rest of that job — HTTPS pages, skipping the model — is
[feature 37](37-a-page-is-not-a-conversation.md).

## What shipped: `--process` ([wave 79](../waves/79-the-import-converted-the-archive-it-was-adding-to.md))

`import-files --process` (and the same flag on `import-imap`,
`import-chat`, `import-url`) converts and summarises only the units this
run wrote. `convert` without `--unit` still walks the archive.

## What shipped: Import in the workshop ([wave 80](../waves/80-the-hits-sat-under-the-form.md))

`corpus serve` `/import` runs the same four commands. Paths are typed.
Convert and summarize, when checked, still only touch the units this
run wrote.

