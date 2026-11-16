# A refusal was counted as an answer

Wave 114: module 5 of the owner's 9 November queue, the review's Phase 2 (follow-through). Nothing
here calls the model; an archive gets it from `index`. It closes bugs
[114](../bugs/index-and-chat.md) (the 28 September review's RQ2), [115](../bugs/index-and-chat.md)
(RQ3), [118](../bugs/index-and-chat.md) (RQ4), [121](../bugs/index-and-chat.md) (RQ8),
[124](../bugs/index-and-chat.md) (RW5), [131](../bugs/index-and-chat.md) (RQ11) and
[132](../bugs/index-and-chat.md) (the 22 August audit's L6). Part of the development log split
described in [`docs/waves/README.md`](README.md).

---

`query --unanswered` answers the question the typed records exist for, and it was answering it
too generously. An obligation counted as answered when:

- the requester's own follow-up came after it in the thread;
- the answer was a refusal, which closed it like any other answer;
- tier 2 found a later mail sharing a person with it, which on mail is every mail, because the
  archive's owner is on all of them. The obligation then vanished from the list, and the summary
  printed only a count;
- an off-channel note was attached to it, whatever the note said ("they refused" closed it as
  surely as "done").

Tier 2's window opened at a deadline's due date, so the answer that met it early was missed and a
late one accepted. The notes under the list counted candidate edges as obligations, over the
whole archive whatever the filters. `index`'s summary counted obligations of every grade by a
rule of its own. Separately, a person merged in `people.json` across three addresses on one
domain could lose their name to the domain's organisation.

## Decided

On 9 November: an answer is `responded | fulfilled | refused`, and a refusal closes an obligation
and is reported as refused, never as answered. A note closes one only when it states its outcome.
Unadjudicated candidates stop closing obligations. On 16 November, all as recommended:

- **Where an outcome comes from**, the first source that has one: the owner's note; `relate`'s
  verdict on the pair, which now says how the record answered; after module 9, a `decision`
  record's own yes or no (joined to the prompt batch in
  [`DECISIONS.md`](../DECISIONS.md#batched-a-prompt-change-next)); otherwise the kind, a payment
  fulfils and anything else responded. `relate` is not asked about reply edges, because module 9
  covers them at no extra inference; until then a refusal inside a reply shows as responded.
- **Notes written before** stop closing their obligations, and `annotate --outcome` sets an
  outcome on a stored note.
- **The owner** is every IMAP account username that is an address, plus an optional
  `owner_addresses` list in `config.json`.

Two defaults were taken without asking, both cheap to reverse: two records count as the same
speaker only when both resolve to the same person, so an unknown speaker never blocks a pair; and
`relate` is shown the filed date (wave 113), a contradicted one marked, as `DECISIONS.md`
recommended.

## What changed

- **What closes an obligation** is one rule in `index/relations.py`: a reply edge, a verdict
  `relate` confirmed (`CLOSING_DERIVATIONS`), or a note that states its outcome
  (`closed_by_relation_sql`, `closed_by_note_sql`). `query --unanswered` and `index`'s summary
  both read it, and a test pins that their counts agree (bug 132).
- **A candidate closes nothing** (bug 115). Its obligation stays on the list, marked *possibly
  answered*, with the candidate beside it and how it was found.
- **Outcomes** (bug 114). Every relation row has `outcome` (`relation_outcome`). A note's outcome
  outranks a relation's, and among relations a refusal outranks an answer. A refused obligation
  is in its own **Refused** section with what refused it: the reply, `relate`'s judgement, or the
  note. `relate`'s answer gains a required `outcome` (`responded`, `fulfilled`, `refused` or
  `none`), stored with a yes in `relations.json`; its prompt says a refusal answers and is
  labelled refused, and keeps "unsure is a no".
- **The speaker rule** (bug 114). Neither tier pairs a record with one said by the same resolved
  person; `index` counts the pairs it did not make.
- **The owner** (bug 115) is dropped from tier 2's shared people (`PipelineSettings.
  archive_owner_addresses`, resolved through the address aliases); `index` prints an `owner:`
  line saying whom it dropped, or that it knew no address.
- **The window** (bug 118) opens at the obligation's unit date, when it was stated. A unit with no
  date gets no window, and is counted.
- **The notes under the list** (bug 121) count obligations, once each, inside the query's own
  scope, and say only what the answer shows.
- **Off-channel notes** (bug 124). A note has `outcome` and `outcome_at`; `annotations.json` is
  schema 2. `annotate --outcome` gives one to a new note or sets it on a stored one; the
  workshop's form and each stored note offer the same choice. A note with no outcome stays beside
  its still-listed obligation, marked *outcome not stated*. Its date must be `YYYY`, `YYYY-MM` or
  `YYYY-MM-DD`, checked by the CLI and by the server.
- **The summary** (bug 132) prints the all-grade total, then at `query --unanswered`'s floor what
  closed each obligation, how many are unanswered and how many of those are possibly answered.
- **The workshop's timeline** labels an edge by how it is known (*in a reply*, *confirmed by
  relate*, *candidate, not adjudicated*) and shows a refusal as refused.
- **Bug 131.** Both of `people.py`'s demotion rules need two identities to share a name before a
  name is treated as an organisation's.

`INDEX_VERSION` is 14 (`relations.outcome`, `annotations.outcome`).

Three agents built it, with disjoint files: the relations and `relate`, `query --unanswered`, and
the notes with the people fix. Each change was read by hand. The timeline's edge labels were
fixed in review: they called a confirmed verdict "guessed" and showed a refusal as a fulfilment.
The full suite ran on the whole tree. On a scratch copy of the synthetic mailbox:

- `annotate` refused the date `03.08.2024`;
- a note with no outcome left its obligations listed, *outcome not stated*;
- `annotate --outcome refused` on that stored note moved them to **Refused**;
- `index`'s summary said what closed them, and that no owner address was known.

Every fix is pinned by tests that fail on the old code, named in each bug entry.

## What an archive needs

`index` (version 14). Before it, list in `owner_addresses` any address the owner sends from that is
not an IMAP username. Expect "answered" to fall: candidates no longer close, and every note written
before this wave closes nothing until `annotate --outcome` (or the workshop) says how it ended. The
owner's archive run in [`DECISIONS.md` → Next](../DECISIONS.md#next) says so. `relate` re-asks
nothing; its old verdicts take their outcome from the kind, and some match no candidate any more
because the owner and speaker rules removed it.

## What it deliberately left alone

- **`relate`'s change was not measured.** Its prompt and its required `outcome` were changed with
  no local model to bench them, and one more field can cost recall. Module 9 measures it, with its
  relation fixtures and the reply-edge calibration (`DECISIONS.md`, module 9).
- **A refusal inside a reply edge** shows as responded until module 9's `decision` field, unless a
  note says otherwise.
- **The summary does not split refusals out.** It says *closed by*, never *answered*;
  `query --unanswered` reports the refusals.
- **Which of several notes wins** is the latest written (`created_at`). Setting an outcome later on
  an older note does not make it the latest: the index does not carry `outcome_at`.
- **An outcome cannot be cleared from the CLI**, only in the workshop.
- **Payments received** ([bug 119](../bugs/index-and-chat.md), RQ6) are still obligations until
  module 9, as decided.
- **Not checked on real data or in a browser.** The workshop's form was tested under node and
  through the server's dispatcher.
