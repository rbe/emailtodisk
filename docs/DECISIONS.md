# Open decisions

**What this file is:** the things that are *not* settled, with the options and a recommendation for
each. It is a forward register, not a log.

**What it is not:** a copy of the decisions already made. Those live in the page that made them —
`docs/features/*.md` carries a **Decided:** paragraph wherever a design question was closed, and
[`docs/waves/`](waves/README.md) records what actually happened afterwards. Duplicating a settled
decision here would create two versions of it, and one of them would go stale. Hence not "with the
waves": the waves are history, this is the queue.

When a row below is decided, it moves into the relevant feature page (or a new one) and leaves
here; its number gets a line in the lookup below.

---

## Where a settled number lives

Code, tests and pages cite these numbers ("DECISIONS #32"). The decision is on the linked page;
this table only resolves the number.

| # | settled on |
|---|---|
| 1, 3 | [wave 49](waves/49-the-pipeline-was-named-for-the-mail-it-no-longer-is.md) — `unit_summary.md`; the rename pass ([feature 29](features/29-naming-what-this-became.md)) |
| 4 | [wave 31](waves/31-the-history-named-a-machine-not-an-archive.md) / [bug 52](bugs/extraction.md) — `conversion_history.json` retired |
| 5 | [wave 48](waves/48-every-message-rewrote-the-map.md) — `export_state.json` folds into `.acquisition.sqlite3` |
| 8 | [wave 32](waves/32-the-older-absence-was-the-weaker-of-two-commands.md) — one absence surface, `query --unanswered` |
| 9 | [wave 58](waves/58-the-listing-was-not-a-people-file.md) — `people.json`: draft, then revise |
| 11 | [feature 14](features/14-scale-sqlite-state-and-sharding.md) — derived and input files stay side by side |
| 19 | [wave 51](waves/51-the-citation-landed-on-a-directory-listing.md) — `message:` links the summary |
| 26 | [wave 50](waves/50-correspondence-leaves-the-machine-only-when-this-run-asks.md) — remote models on explicit request |
| 32 | [wave 87](waves/87-a-day-belonged-to-whoever-ran-the-import.md) — one declared time zone |
| 33 | [wave 88](waves/88-a-re-import-copied-the-history-it-meant-to-correct.md) — chat re-import identity |
| 34 | [feature 41](features/41-a-correction-a-re-run-cannot-erase.md#what-shipped) — corrections |
| 35 | [feature 42](features/42-voice-messages-and-every-sentence-findable.md#decisions-for-the-owner) — voice messages and search over every source text; each of the seven has its **Decided:** paragraph there |
| 36 | [wave 100](waves/100-two-chats-called-anna-were-one-conversation-to-the-importer.md) — chat state by conversation |
| 37 | [wave 116](waves/116-what-each-module-left-was-still-on-the-list.md) — a move journal for `nest` and `reorganize` |

## Next

The work queue after [wave 101](waves/101-the-instructions-disagreed-about-what-an-agent-may-run.md),
set by the owner on 9 November: fix every known defect, so that what is left is a list of features.
Modules 1–8 need no model and can run in any session. Module 9 is the prompt batch: built in
[wave 117](waves/117-the-example-contradicted-the-schema-and-a-paid-payment-stayed-owed.md),
measured with a local model on the owner's machine. The owner's archive run comes after that
measurement, once, because modules 3 and 9 each make part of that run happen again. A choice the owner made on 9 November is written into
the module it governs, and moves to the wave that builds it. Details live on the linked pages; this
list only says what comes next, in order.
Open: [feature 43's smaller calls](#open) (the named leftovers only; 8, 9 and 11 were confirmed as built on 23 November, 1 to 4, 6, 7 and 10 are not needed since the owner decided on 24 November not to build `query --expand`, and on 24 November he also confirmed 5, chose the word-forms file and confirmed the two `--forms` defaults, all recorded on the feature page); raised: #31. #35 (feature 42's seven) was settled on 21 November and is recorded on
[the feature's page](features/42-voice-messages-and-every-sentence-findable.md#decisions-for-the-owner).
#11 was settled on 9 November and is recorded on
[feature 14](features/14-scale-sqlite-state-and-sharding.md); #37 on 13 November, and was built
in [wave 116](waves/116-what-each-module-left-was-still-on-the-list.md). #34 (feature 41's seven) was settled on 17 October, all as recommended,
and is recorded on [the feature's page](features/41-a-correction-a-re-run-cannot-erase.md#what-shipped)
([wave 97](waves/97-a-correction-lives-beside-the-analysis-it-corrects.md)). #36 (chat state by
conversation, not by name) was settled by building it, as recommended with one change to the key, and
is recorded on [wave 100](waves/100-two-chats-called-anna-were-one-conversation-to-the-importer.md).

1. **Import safety:** done,
   [wave 102](waves/102-an-import-took-whatever-its-source-pointed-at.md). What it left is in
   module 7.
2. **[Bug 94](bugs/llm.md):** done,
   [wave 103](waves/103-a-verdict-and-a-translation-did-not-say-where-they-were-made.md).
3. **Text integrity, before anything is re-run.** Each of these changes what the model reads, so it
   lands before module 9.
   Done: [wave 111](waves/111-the-text-the-model-read-was-not-the-text-that-was-there.md) (bugs
   90, 91, 100, 101, 103, 109, 117 and 129, and 136 and 137 found on the way) and
   [wave 112](waves/112-a-system-note-had-a-name-and-a-late-message-stayed-late.md) (bug 116, and
   iOS system notes, both decided on 15 November). What the archive needs is in
   [`UPDATING_ARCHIVE.md`](../UPDATING_ARCHIVE.md).
4. **Verification and dates:** done,
   [wave 113](waves/113-a-date-its-own-quote-contradicted-was-filed-anyway.md) (bugs 104, 107,
   108, 110, 113, 120, 130 and 133; bug 107's three choices decided on 15 November). What the
   archive needs is in [`UPDATING_ARCHIVE.md`](../UPDATING_ARCHIVE.md); [bug 138](bugs/extraction.md),
   found on the way, is in module 7.
5. **Relations: review Phase 2:** done,
   [wave 114](waves/114-a-refusal-was-counted-as-an-answer.md) (bugs 114, 115, 118, 121, 124, 131
   and 132), with the owner's decisions of 9 and 16 November written there. Its two parts that waited
   for module 9, [RQ6](AUDIT-2026-09-28.md#rq6) and a `decision`'s own yes or no as the third source
   of an outcome, are built in
   [wave 117](waves/117-the-example-contradicted-the-schema-and-a-paid-payment-stayed-owed.md).
6. **The workshop:** done,
   [wave 115](waves/115-the-workshop-said-less-than-the-command-line.md) (bugs 123, 125–128, 134
   and 135), with the owner's decisions of 16 November written there. One standing decision:
   [RW11](AUDIT-2026-09-28.md#rw11)'s gate stays open for a write carrying neither Origin nor
   Referer, because the owner calls the workshop's API from scripts; the comment at the gate in
   `serve/http.py` points here.
7. **Small items:** done,
   [wave 116](waves/116-what-each-module-left-was-still-on-the-list.md) (bugs 111 and 138, the
   `mail_exporter` half of 112, and 139 and 140 found on the way; N12 and N14 earlier, in waves
   108 and 109), with the owner's decisions of 9, 13 and 17 November written there. What it left:
   - Only the owner can run `nest` and `reorganize` once on a real APFS, HFS+ and case-folding
     volume. The spelling logic, and now the move journal, were tested against simulated file
     systems; on HFS+ the NFC decision is never made, so a dense day folder of umlaut names keeps
     round 2's quadratic cost there. Time it before deciding whether that needs a fix.
   - Splitting one conversation directory that holds two conversations is by hand, and so is
     rejoining blank segments of same-named conversations that do not overlap. Build a tool only
     if the owner's archive has one.
   - `--backfill-threading-headers`, recording a login's kind, and `correct` for module 9's
     fields: decided 18 November and built in
     [wave 118](waves/118-the-leftovers-had-answers.md).
   - `storage`'s function-local imports of `analysis` and `convert` (the rest of
     [bug 112](bugs/config-cli.md)) are not queued: a layering fault with no behaviour to repair.
8. **The record.** N7 is done,
   [wave 104](waves/104-the-procedure-was-in-six-places-and-loaded-in-none.md), and the
   duplicated indexes with `features/README.md`'s contradictions,
   [wave 105](waves/105-the-indexes-kept-their-own-copies-of-the-log.md).
   The rest of N13 is
   [wave 106](waves/106-the-pages-still-named-what-the-code-had-left.md).
   N11 is [wave 107](waves/107-the-map-of-files-had-drifted-from-the-files.md). The dated
   registers are folded into [`docs/bugs/`](bugs/README.md) as bugs 100–135,
   [wave 110](waves/110-the-tracker-said-open-and-meant-filed-here.md). Done. The findings in the
   modules above keep their register ids; each register's banner maps them to their bugs.
9. **The prompt batch:** built,
   [wave 117](waves/117-the-example-contradicted-the-schema-and-a-paid-payment-stayed-owed.md)
   (bugs 105 fixed; 106 and 119 built; RQ2's third source), **measured once on 21 November**,
   [wave 122](waves/122-the-model-read-the-direction-backwards.md): 7 failing groups to 3, bug 106
   fixed, both decisions and every payment state right, `relate` unchanged (recall 6/6, every
   outcome right), archive reply edges 28/100 to 24/100 (p ≈ 0.63). Direction was reversed on two
   payments; the values are renamed. Re-run at `8d6e18a`: all four payment fixtures pass.
   [Wave 123](waves/123-a-request-lived-only-as-a-to-do.md) fixed what the re-run found, by the
   owner's decision of 21 November: a request written only as an action item gets its `request`
   event ([bug 142](bugs/analysis.md)), and a reply reporting it done is put to `relate`
   ([bug 143](bugs/index-and-chat.md)). Run at `a5ce611`: bench 21 of 21, fact tests 22 of 22.
   The relation tests failed on their fixture
   ([wave 124](waves/124-the-fixture-answered-its-own-request.md)); at `627bffb` all three
   passed. **Measurement done, 21 November.** What remains comes from the archive run, which the
   owner started the same day:
   - [bug 119](bugs/index-and-chat.md): no received payment listed as unanswered;
   - [bug 99](bugs/config-cli.md): the built-in `num_predict` and `response_reserve_tokens` fail
     two of `budget`'s own checks; choose the defaults from the archive run's measured response
     sizes and `timeout covers num_predict`, not by editing the numbers, and not from the bench's
     synthetic mail;
   - then [bug 39](bugs/analysis.md) is re-measured, from the archive run.

### The owner's archive run: once, after module 9's measurement

The steps, each with its command, are [`UPDATING_ARCHIVE.md`](../UPDATING_ARCHIVE.md). Only the
owner runs them. They come after module 9's measurement is recorded, because modules 3 and 9 each
make part of the run happen again, and a prompt change after the measurement would repeat it. A module that changes what an existing archive needs adds its step there in the same
change.

### After that: features

What is left once the above is done is the feature list.

- **[Feature 38](features/38-the-same-person-saying-the-opposite-later.md)** (#31), on the
  attribution [wave 95](waves/95-the-record-knew-who-sent-the-message-not-who-wrote-the-sentence.md)
  built, in its own order of work. The sibling view follows it.
- **[Feature 42](features/42-voice-messages-and-every-sentence-findable.md)**: voice messages,
  and search over every source text. Prefix matching, `ß → ss` and the passages are its modules
  5–6. The passages are the message bodies [RQ12](AUDIT-2026-09-28.md#rq12) found missing, so both
  parts of RQ12 close there except stemming. Compounds are module 8, the trigram table. Audio is
  modules 1–4, with its marks and player in module 7. Modules 1 to 8 are built
  ([wave 125](waves/125-a-voice-message-is-heard-on-this-machine.md),
  [126](waves/126-a-voice-note-belongs-to-the-line-that-carried-it.md),
  [127](waves/127-a-lone-voice-note-is-found-again-without-its-export.md),
  [128](waves/128-a-transcript-belongs-to-whoever-spoke-the-line.md),
  [129](waves/129-a-sentence-in-a-source-file-is-found-where-it-was-written.md),
  [131](waves/131-a-search-for-what-anna-said-no-longer-finds-what-was-said-near-her.md),
  [132](waves/132-a-record-read-from-a-transcript-did-not-say-so.md),
  [133](waves/133-a-word-inside-a-compound-was-never-found.md)); module 5
  put the passages in the index, module 6 reads `query --text` as ANDed prefixes within one row
  and, with a person or a said-at bound, row by row, module 7 says where a sentence came from
  and plays audio in the workshop (committed as `f052b2b` and `eabdb1e`), and module 8 (committed
  as `433d93e`) also looks for a word inside longer words, at `INDEX_VERSION` 17.
  The second list was noisy for common words; the owner decided on 22 November 2026 on a stop list,
  built in [wave 134](waves/134-a-common-word-no-longer-searches-inside-other-words.md). A German
  dictionary for the noise left among content words (`ende`, `tag`) is proposed as
  [feature 43](features/43-a-word-list-tells-a-compound-part-from-a-coincidence.md), whose module 1
  is built ([wave 137](waves/137-a-word-list-can-say-a-compound-part-and-a-coincidence-apart.md)):
  with a word list the owner supplies, the second list is split into compound parts and letters-only
  coincidences (reviewed and fixed in the same wave; the workshop uses the configured list), and
  module 4, `query --synonyms`, is built too ([wave 138](waves/138-a-synonym-is-listed-apart-and-names-the-word-it-stands-for.md)).
  It was built under the page's recommendations for decisions 8, 9 and 11, which the
  owner confirmed as built on 23 November 2026; module 6 (`query --expand`) is not built, by his
  decision of 24 November 2026, and module 7 with it.
  Module 5's
  build-time gate trips on its own archive too (1.4 times the earlier build, but 28 to 30 s per
  10,000 units against a bound of 10, which was already broken before module 5).
  [Wave 130](waves/130-a-rebuild-compared-every-obligation-with-every-unit.md) removed the
  largest costs without a cache (tier 2 of `derive_relations` among them): a rebuild is now 1.09
  times the build before module 5, and 21 s per 10,000 units, where it was 20 s before. The owner accepted that
  build time on 21 November; the per-unit cache is not built. Module 8 measured 22.4 s per 10,000
  units against 21.8 s on the same machine at the previous commit. Module 9 (another engine) is
  closed by the owner's decision of 22 November 2026: whisper.cpp only, further engines as
  extensibility (the check, with its obstacles, is on the feature page). Feature 42 no longer
  waits on a decision; stemming is its one open part.
- **Review Phase 4: asking and handing over.** A person timeline and an evidence export.
  Natural-language questions, answered as a visible `QuerySpec`. The missing sources: Signal/SMS,
  `.msg`, mbox. `convert` already counts the attachments of these kinds it cannot read
  ([wave 89](waves/89-the-model-read-its-own-translation.md)).
- **The partly delivered features** 4, 7, 9 and 17. [The feature index](features/README.md) says
  what each still lacks.

## Open

- **[Feature 43](features/43-a-word-list-tells-a-compound-part-from-a-coincidence.md#decisions-for-the-owner)**
  (modules 1, 4 and 5 built; 2 exists only as reviewers' fixtures, 3 is the record, 6 is not
  built, by the owner's decision of 24 November 2026, "`--expand` nicht bauen", and 7 is not built with it): the decisions are
  numbered on the page, not here. 1 to 4, 6, 7 and 10 governed module 6 only and are recorded there as
  not needed; decision 5 (tests stay hermetic and offline) was confirmed on 24 November 2026 and is
  recorded there. The owner was also asked that day whether the feature counts as finished and
  answered "Nein, offen lassen": it stays PARTLY BUILT. The
  softening of the local-only rule that module 6 needed stays unapplied (section 4 of the page).
  Module 1
  ([wave 137](waves/137-a-word-list-can-say-a-compound-part-and-a-coincidence-apart.md)) was built
  under the recommendations for 8, 9 and 11, which the owner confirmed as built on 23 November 2026
  ("Ja, so lassen"); they are settled and recorded on the feature page, not here. Three
  independent reviews of that build fixed what the rule could fix (the third was the last rule
  round; the remaining false and missed parts are named limits in the wave); two things are left for
  the owner: the cold-load time of a list-sorted `query` is, by the third review's measurement, a
  median 0.307 s added, narrowly over the page's proposed 0.3 s and within its noise (the page's
  remedy is the list in the index, `INDEX_VERSION` 20, since [wave 139](waves/139-a-chat-line-is-said-at-the-second-the-export-stated.md) took 18 and [wave 141](waves/141-another-form-of-a-word-is-listed-apart-and-names-its-lemma.md) took 19), and whether a unit found only by letters-only passages should stay in the
  answer (it does, with a line naming the words). The page's precision and recall thresholds
  (0.95, 0.90) are the architect's proposal, not the owner's; measured on three fixtures, each one
  agent's labels, precision is 0.980, 0.912 and 0.922 and recall 0.914, 0.853 and 0.900. Module 4
  (wave 138) leaves two further things to the owner: whether a unit found only by a synonym should
  count in `matched_units` and `matched_records` (it does, labelled, after the units the word itself
  found), and whether a synonym that holds the typed word should be listed again (the page's
  acceptance example, Abrechnung for Rechnung, is a compound part and is counted as listed above).
  The accented-synonym rule was narrowed on the owner's decision of 23 November 2026
  ([wave 140](waves/140-a-synonym-is-left-out-only-when-its-spelling-really-collides.md)).
  Module 5, `query --forms` ([wave 141](waves/141-another-form-of-a-word-is-listed-apart-and-names-its-lemma.md)),
  is built as a reader of a `lemma<TAB>form` file the operator supplies. The owner chose the German
  UniMorph file on 24 November 2026 and confirmed the two defaults (a form with several lemmas expands
  to all, the umlaut collision follows wave 140's narrow rule); both are recorded on the feature page.
  Still open from the proposal there: its questions 2 to 4 (lists derived from the excluded host,
  DEMorphy's contradictory licence, whether kaikki.org may be allowed). It also leaves
  what the verify-agent could not measure (real mail: precision and the cost of the case-twin rule;
  it measured the real UniMorph file and a generated archive) and three low findings of its last check, fixed (wave 141, N1 to N3). Modules 6 and 7 are not
  built and are not queued: the owner decided on 24 November 2026 against `query --expand`, and
  module 7 depended on it (a cross-language search would need a new proposal).

The two before it are settled: #11 on [feature 14](features/14-scale-sqlite-state-and-sharding.md),
#37 by [wave 116](waves/116-what-each-module-left-was-still-on-the-list.md). A new open
question gets a row here with `# | decision | options | recommendation | blocked by`.

## Batched: a prompt change (next)

The next prompt batch after module 9's has not started. Join any prompt or schema edit that changes `prompt_id`
to a single table here — one archive re-run, not several.

| item | what it changes |
|---|---|
| (none) | |

The previous batches landed and are recorded on their pages: features 30 and 13's overlap gap,
bug 54 and A5/A6; and module 9's
([wave 117](waves/117-the-example-contradicted-the-schema-and-a-paid-payment-stayed-owed.md): RV2, RV4's
model half, `actors` as "about", the document roles, RQ6 and RQ2's third source), built and awaiting
the owner's measurement. **Every prompt or schema edit changes `prompt_id` and marks every stored
analysis stale**, so a new one joins the table above rather than landing on its own, and one made
after module 9's measurement repeats the archive run.

## Raised, not yet scheduled

These wait on a decision the owner has not made, or on a measurement.

| # | item | recommendation |
|---|---|---|
| 17 | Should a chat display name anchor an identity? | **Yes, scoped to the conversation — and the reader exists.** [Wave 24](waves/24-the-export-already-knew-who-spoke.md) feeds `unit_metadata.json["participants"]` into the person model with `provenance=headers`. The 46% should be re-measured after `index`. Across conversations a display name still names nothing; `people.json` is the merge path |
| 30 | Was tightening tier 2 still right? | **Partly.** The chat cut is structural — "a shared resolved person" is true of every pair inside a conversation by construction — and survives regardless. The `appointment` cut rests only on the argument that a scheduled meeting is a thing arranged rather than a discharge; its supporting measurement is withdrawn, it is labelled a judgement in the code, and it is cheap to reverse |
| 31 | [Reversals](features/38-the-same-person-saying-the-opposite-later.md): negation markers as data, grade floor, where reported speech is listed | **Markers as data** (de, en; they rank candidates, never decide). **Floor `verified`**, as for `--unanswered`. **Reported speech in its own labelled section** of the same output. Not blocking: the attribution it waited on is built ([wave 95](waves/95-the-record-knew-who-sent-the-message-not-who-wrote-the-sentence.md)) |

## How to read the recommendations

They are recommendations, not decisions — the project owner decides. Where a recommendation argues
*against* something proposed, the argument is in the linked page rather than compressed into the
table, because the reasoning is the part worth keeping.
