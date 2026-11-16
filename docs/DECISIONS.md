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
| 36 | [wave 100](waves/100-two-chats-called-anna-were-one-conversation-to-the-importer.md) — chat state by conversation |
| 37 | [Next](#next), module 7 — a move journal for `nest` and `reorganize` |

## Next

The work queue after [wave 101](waves/101-the-instructions-disagreed-about-what-an-agent-may-run.md),
set by the owner on 9 November: fix every known defect, so that what is left is a list of features.
Modules 1–8 need no model and can run in any session. Module 9 is the prompt batch, measured with a
local model on the owner's machine. The owner's archive run comes after it, once, because modules 3
and 9 each make part of that run happen again. A choice the owner made on 9 November is written into
the module it governs, and moves to the wave that builds it. Details live on the linked pages; this
list only says what comes next, in order.
Open: none; raised: #31, #35. #11 was settled on 9 November and is recorded on
[feature 14](features/14-scale-sqlite-state-and-sharding.md); #37 on 13 November, and is module 7
below. #34 (feature 41's seven) was settled on 17 October, all as recommended,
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
   iOS system notes, both decided on 15 November). What the archive needs is in the archive run
   below.
4. **Verification and dates:** done,
   [wave 113](waves/113-a-date-its-own-quote-contradicted-was-filed-anyway.md) (bugs 104, 107,
   108, 110, 113, 120, 130 and 133; bug 107's three choices decided on 15 November). What the
   archive needs is in the archive run below; [bug 138](bugs/extraction.md), found on the way, is
   in module 7.
5. **Relations: review Phase 2:** done,
   [wave 114](waves/114-a-refusal-was-counted-as-an-answer.md) (bugs 114, 115, 118, 121, 124, 131
   and 132), with the owner's decisions of 9 and 16 November written there. Two parts wait for
   module 9: [RQ6](AUDIT-2026-09-28.md#rq6), decided (a), every payment stays an obligation; and a
   `decision`'s own yes or no as the third source of an outcome
   ([below](#batched-a-prompt-change-next)).
6. **The workshop:** the open parts of [RW6](AUDIT-2026-09-28.md#rw6) to
   [RW11](AUDIT-2026-09-28.md#rw11), and [RC16](AUDIT-2026-09-28.md#rc16). Decided 16 November:
   - [RW7](AUDIT-2026-09-28.md#rw7): a stale index is shown, not rebuilt behind the owner's back.
     Every page says when `people.json` changed after the index was built, with a Rebuild
     button, so a batch of edits costs one rebuild. Detected from `people.json` itself, so an
     edit made with `corpus people` is caught too.
   - [RW9](AUDIT-2026-09-28.md#rw9): Undo, no dialogs. Every destructive people action offers an
     Undo that puts the entry back exactly as it was, from a snapshot; key repeat is ignored.
   - [RW11](AUDIT-2026-09-28.md#rw11)'s open gate stays open: the owner calls the workshop's API
     from scripts, so a write carrying neither Origin nor Referer is still accepted, and the gap
     is recorded as accepted. The workshop listens on loopback only.
7. **Small items.**
   - [N12](AUDIT-2026-11-02.md#n12): done,
     [wave 108](waves/108-the-hosted-provider-inherited-a-verdict-about-a-request-it-never-makes.md).
   - [C10](AUDIT-2026-08-22.md#c10), decided: an `IMAP_PASS` that `IMAP_USER` does not pin is
     ignored when more than one account is configured.
   - [L9](AUDIT-2026-08-22.md#l9)'s leftover: `threads` and `duplicates` import through
     `mail_exporter`, which loads the IMAP module.
   - The legacy console scripts go, decided: `email-pipeline`, `email-to-disk`, `convert-pdfs`,
     `summarize-timeline` and `translate-markdown`.
   - [N14](AUDIT-2026-11-02.md#n14): done,
     [wave 109](waves/109-a-stop-sent-to-a-paused-run-could-read-as-a-resume.md).
   - Left by [wave 102](waves/102-an-import-took-whatever-its-source-pointed-at.md): mail compares
     a reserved attachment name without case, `import-files` and `import-url` exactly; and
     `import-url` keys `document_digests` by the copied name, `import-files` by the source name.
     Make the importers agree. An attachment named like a sidecar (`scan.pdf.md` beside
     `scan.pdf`) would, reading `convert/driver.py`, be taken as the PDF's text: reproduce it, then
     give `.md` attachments a rule.
   - Decided 13 November: report what imports before wave 102 left, without changing it. Name the
     `scan_N` copies earlier re-exports left (still read by `convert` and `summarize`), the chat
     units holding a file from outside their export, and the units a re-import would fork (a
     folder that held a hidden directory or two files of one name). A command with no model and no
     network; deleting stays the owner's call.
   - Decided 13 November: `import-url` gets a login option, reversing feature 37's "leaves login
     alone". How it logs in (Basic authorization, a browser's cookie file, or a header) and where
     the secret comes from (prompt or environment, never a config default, never the URL) are
     for the owner when this module starts. Whatever is chosen, the credential goes to the typed
     origin only and is never stored, printed or followed across a redirect to another origin.
   - Left by [wave 113](waves/113-a-date-its-own-quote-contradicted-was-filed-anyway.md):
     - [Bug 138](bugs/extraction.md): an imported `.md` that is not UTF-8 loses its other bytes
       in silence. Choose between reading it through `text_decoding` (changes what the model
       reads, so before module 9) and only reporting it.
     - `index/build.py`'s `_document_role` keeps its own copy of the rule `analysable_inputs`
       now owns. Make it call the shared one, or pin that the two agree.
     - On a case-sensitive file system, `NOTES.md` and `NOTES.MD` in one folder both translate to
       `NOTES_German.md`, and `translate --force` lets each overwrite the other. Refuse an
       existing output whose record names a different source.
   - [Wave 99](waves/99-a-chat-a-scanned-letter-and-a-web-page-shared-one-day-folder.md)'s known
     limits:
     - A move journal for `nest` and `reorganize` (#37, decided (a) on 13 November): the owner's
       `relations.json` holds 100 relations, and a power loss mid-move would leave their keys
       naming folders that moved; they cost local inference to redo. Write a journal of old → new
       before the first rename and remove it after `relations.json` and `reanalyze.json` are
       rewritten, so a run that finds one finishes the rewrite first. The journal is a new
       artifact and needs its row in [`artifacts.md`](artifacts.md).
     - `import-chat` records `--from` as given, so a relative path leaves a `source_path` `nest`
       cannot use to find the export (not a refusal: the path is stored and unusable). Resolve it
       before recording, as `import-files` does.
     - `import-chat --dry-run`'s `N unit(s) would be created` counts every segment, those already
       present too (an overstated number, not a refusal). Count only what would be filed.
     - `nest --exports` passes over an export more than four folders below DIR, and a Telegram JSON
       export, without a line. Name both in the report ("N folder(s) below the depth limit were not
       entered", "N Telegram JSON export(s) are not read"), so a conversation left in `chat/` says
       why.
     - Run `nest` and `reorganize` once on a real APFS, HFS+ and case-folding volume. Only the
       owner can; the spelling logic was tested against simulated file systems, and on HFS+ the NFC
       decision is never made, so a dense day folder of umlaut names keeps round 2's quadratic cost
       there. Time it before deciding whether that needs a fix.
     - Splitting one conversation directory that holds two conversations is by hand, and so is
       rejoining blank segments of same-named conversations that do not overlap. Build a tool only
       if the owner's archive has one.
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
9. **The next prompt batch** ([below](#batched-a-prompt-change-next)), benched first
   (`bench-a-change`) on a machine with a local model. Then [bug 39](bugs/analysis.md) is
   re-measured. In the same session, measure `relate` too: wave 114 gave its answer a required
   `outcome` and changed its prompt (a refusal answers; the filed date is shown) without a local
   model to bench it, and one more required field can cost the adjudicator recall. Run its
   relation fixtures and the reply-edge calibration (decision 29) before and after. In the same
   session, [bug 99](bugs/config-cli.md): the built-in `num_predict`
   and `response_reserve_tokens` fail two of `budget`'s own checks; choose the defaults from the
   measured response sizes and `timeout covers num_predict`, not by editing the numbers.

### The owner's archive run: once, after module 9

Only the owner runs these; an agent never points the pipeline at real data. Run them after module 9
unless the archive is needed sooner: module 3 makes the chat re-parse happen again, and module 9 the
whole `summarize`. `nest` is the exception. Every import refuses until it has run, so it can come
first. In this order: each step reads what the one before it wrote.
   - If the archive's day should not be Berlin's, set `time_zone` in `config.json` first.
   - `nest --dry-run`, read the plan, then `nest` (`nest-mail` is its alias). Since
     [wave 92](waves/92-every-stream-gets-its-own-directory-from-the-start.md), every IMAP stream
     lives at `<account>/<folder>/`; since
     [wave 99](waves/99-a-chat-a-scanned-letter-and-a-web-page-shared-one-day-folder.md) chat,
     files and web units live at `whatsapp/`, `telegram/`, `files/` and `web/` too, and **every**
     import and `reorganize` refuse until `nest` has nothing left to move. It says "Nothing to
     nest" when the archive already is. A tree it names rather than moves comes with the
     `config.json` change that settles it. Set `label` first if the account's directory should
     not be its address (and it cannot be `whatsapp`, `telegram`, `chat`, `files` or `web`).
   - For the chats, give `nest` what settles them, in this order of strength: `--exports DIR`
     over the original WhatsApp and Telegram exports you still have (unzipped, side by side in one
     folder, at most four folders below it, Telegram as its HTML export; matched by fingerprint,
     never by name; run it without `--date-order`, then with `dmy`, then with `mdy`, for WhatsApp
     files whose dates never show their order; see the README's "WhatsApp and Telegram exports
     under one folder"), then `nest` again with `--platform "NAME=whatsapp"` (or `"NAME#<id>=telegram"`
     where two conversations share a name) for the ones you know. What nothing settles waits in
     `chat/<conversation>/`; re-importing its export (`import-chat --from …`) records the
     platform, and the next `nest` moves it. Read the dry run first: it says why each
     conversation is where it is.
   - `reverify`, and report how the unverified count moved. It is the first real-data
     measurement of the stricter verifier, so it is taken before anything is re-analysed. Since
     [wave 113](waves/113-a-date-its-own-quote-contradicted-was-filed-anyway.md) it also checks
     every event's date against its quote and re-measures the verdicts the 2→3 migration carried
     over (a run that loads one says so). `report` then counts the contradicted dates; report
     that number too, because it is the first measurement of how often the model misreads a date.
   - If you corrected any sidecar by hand before
     [wave 97](waves/97-a-correction-lives-beside-the-analysis-it-corrects.md), run
     `convert --mark-edited PATH` for each one **first**. A sidecar `convert` has no digest for is
     not known to be edited, and the `--force` below would replace it. From wave 97 on, `convert`
     records a digest and keeps an edited sidecar by itself.
   - `convert --force --only pdf,odt,fodt,ics,txt,md,html,htm`, then a plain `convert`. The kinds
     after `pdf` are [wave 111](waves/111-the-text-the-model-read-was-not-the-text-that-was-there.md)'s:
     an OpenDocument file's notes, comments and tracked deletions, and a text file or calendar
     that is not UTF-8, read differently now. `convert` and `stats` now count the
     attachments no extractor reads (RC8). Since
     [wave 93](waves/93-a-doc-is-whatever-the-sender-called-one.md), `.doc`, `.ics` and `.zip`
     are read. They have no sidecar yet, so the plain run converts those and nothing else.
   - `import-chat --refresh` for each chat. Where it is refused as "a different conversation"
     because the parser changed, run `--refresh --reparse --dry-run`, read the plan, then
     `--refresh --reparse` ([bug 86](bugs/index-and-chat.md)). Module 3 makes that likely for
     nearly every iOS WhatsApp export (its notes filed under a name), for a WhatsApp export whose
     lines were out of time order or whose first messages hold a system note, for an export that
     was not UTF-8, and for a chat holding a pasted `[date time] Name:` line or a context-marker
     line in a message. A
     folder holding two WhatsApp exports is refused: move each into a folder named after its
     conversation (passing a `.txt` as `--from` also works, but names the conversation after the
     folder it sits in). A chat exported from a phone
     abroad takes `--zone`. A chat still under `chat/` or at the root gets its platform recorded
     and the refresh stops, asking for `nest`: run `nest`, then the refresh again.
   - `summarize --redo-changed-sources`, once, after both. It re-analyses the units whose PDF
     sidecar or chat body moved or that gained a sidecar, and analyses every burst the import
     wrote new, and every message whose only content was an attachment just made readable. Since
     [wave 90](waves/90-a-translation-made-its-unit-look-changed.md), a translation no longer
     counts as a changed source.
   - `render` and `index`, last. `render` writes a `said:` line under each record of every
     `unit_summary.md` and timeline shard, and moves an event whose quote contradicts its date to
     `timeline/undated.md`. The index rebuilds at version 14 (`query` refuses an older one). It
     files a record by a date that is ISO and not contradicted (wave 113), and send times in
     `time_zone`, reads "Nachname, Vorname" senders as one person (RC9), drops the units a
     re-parse moved aside, and says who said each record, to whom, about whom and when
     ([wave 95](waves/95-the-record-knew-who-sent-the-message-not-who-wrote-the-sentence.md)).
     Read the coverage block it prints: it is the first measurement of
     [feature 40](features/40-who-said-it-and-when.md), and its HTML-only line is the number that
     feature's decision 6 waits on.
   - Obligations ([wave 114](waves/114-a-refusal-was-counted-as-an-answer.md)). Before `index`,
     add to `config.json`'s `owner_addresses` any address you send from that is not an IMAP
     account's username; `index`'s `owner:` line says whom it drops. Expect "answered" to fall:
     a tier-2 candidate no longer closes anything, and is listed as *possibly answered*. Every
     note written before wave 114 now closes nothing until it says how it ended:
     `query --unanswered` lists each such obligation with the note, and
     `annotate UNIT --quote "…" --outcome responded|fulfilled|refused` (or the workshop's
     per-note choice) sets it; `index` again afterwards. `relate` re-asks nothing; it is worth a
     run on the possibly answered after module 9, which also measures it.
   - Parts with no name that an earlier export dropped come back only with a re-export
     (`import-imap --full`). That is the owner's call, not a step here.
### After that: features

What is left once the above is done is the feature list.

- **[Feature 38](features/38-the-same-person-saying-the-opposite-later.md)** (#31), on the
  attribution [wave 95](waves/95-the-record-knew-who-sent-the-message-not-who-wrote-the-sentence.md)
  built, in its own order of work. The sibling view follows it.
- **[Feature 42](features/42-voice-messages-and-every-sentence-findable.md)** (#35): voice messages,
  and search over every source text. Prefix matching, `ß → ss` and the passages are its modules
  5–6. The passages are the message bodies [RQ12](AUDIT-2026-09-28.md#rq12) found missing, so both
  parts of RQ12 close there except stemming. Compounds are its decision 2. Audio is modules 1–4,
  with its marks, player and `check-deps` in module 7, to be built in its own session.
- **Review Phase 4: asking and handing over.** A person timeline and an evidence export.
  Natural-language questions, answered as a visible `QuerySpec`. The missing sources: Signal/SMS,
  `.msg`, mbox. `convert` already counts the attachments of these kinds it cannot read
  ([wave 89](waves/89-the-model-read-its-own-translation.md)).
- **The partly delivered features** 4, 7, 9 and 17. [The feature index](features/README.md) says
  what each still lacks.

## Open

None. The last two are settled: #11 on [feature 14](features/14-scale-sqlite-state-and-sharding.md),
#37 as module 7 of Next. A new open
question gets a row here with `# | decision | options | recommendation | blocked by`.

## Batched: a prompt change (next)

The next prompt batch has not started. Join any prompt or schema edit that changes `prompt_id`
to a single table here — one archive re-run, not several.

| item | what it changes |
|---|---|
| [Review RV4](AUDIT-2026-09-28.md#rv4), the model's half — quoted history as a context block | The index half is built ([wave 95](waves/95-the-record-knew-who-sent-the-message-not-who-wrote-the-sentence.md)): a record read from quoted history is attributed to its own author, and a copy whose original is in the archive is hidden. What is not built is what the model reads: a reply's quoted history is still inside the extraction region. Make quoted history whose original is in the archive a context block the model is told not to extract from, as a chat's previous burst is ([wave 28](waves/28-the-budget-did-not-count-the-background.md)), and leave the only copy extractable ([feature 40](features/40-who-said-it-and-when.md), decision 2) |
| [Review RV2](AUDIT-2026-09-28.md#rv2) — the prompt's example contradicts the schema | `structured_system.md`'s `<output_format>` shows a flat `quote`, no `actors`, no `confidence` and `due_date`, and says "Output ONLY the keys shown", while the grammar requires `actors`, `confidence` and `source{file,quote}`. Make the example the schema's shape, with `actors` as defined in the next row. The parser already accepts the flat shape ([wave 86](waves/86-a-one-letter-change-was-still-a-verified-quote.md)), so this is about what an unconstrained model is told, not about parsing |
| Define `actors` as "about" | Nothing the model reads says what belongs in `actors`: the speaker, the person acted on, or anyone named. Say it is **the people the record is about**, never who said it: who said it is derived without the model (feature 40). Then `index` adds `actors` as a third source of `about`, with its own evidence value (decision 5 of feature 40). That index change is not built; it waits on this row |
| The document roles, stated plainly | The prompt lists `sender`, `recipient` and `mentioned` for a document's participants and defines none. Say: **sender is whom the document is from, recipient is to whom it is addressed, mentioned is whom it is about**. Feature 40 reads the verified sender and recipient as a document's author and addressee, after the letter's own closing and salutation (decision 3), so a model that files a person a letter merely mentions as its sender writes the wrong author, shown as `named-in-text` evidence and as `disputed` where the letter's closing says otherwise |
| [Review RQ6](AUDIT-2026-09-28.md#rq6) — which way a payment went | `payment` covers amounts "owed, paid or falling due", and every payment is an obligation, so "fee received" is listed as unanswered. **Decided (a), 9 November:** the model records which way the payment went, and every payment stays an obligation. The index then reads that field in `--unanswered`; that half lands with this batch, and nothing changes before it |
| A `decision` says yes or no — [RQ2](AUDIT-2026-09-28.md#rq2)'s third source | Decided 16 November (module 5): a `decision` record states whether it accepts or refuses what it decides on, so a refusal inside a reply edge is reported as `refused` without asking `relate`. Module 5 builds the outcome and its precedence (note, then `relate`'s verdict, then this field, then the kind); the index reads this field once the batch lands. Benched with the rest: one more field to fill can cost recall |
| [Feature 38](features/38-the-same-person-saying-the-opposite-later.md) tier b — `reported_speaker` | The person whose words a record reports ("Frau A. gab an, dass …"), so reported speech is never paired as that person's own statement. Only if the reversal fixtures confirm its value |

The previous batch (features 30 and 13's overlap gap, bug 54, A5/A6) landed and is recorded on
those pages. **Every prompt or schema edit changes `prompt_id` and marks every stored analysis
stale**, so a new one joins the table above rather than landing on its own.

## Raised, not yet scheduled

These wait on a decision the owner has not made, or on a measurement.

| # | item | recommendation |
|---|---|---|
| 17 | Should a chat display name anchor an identity? | **Yes, scoped to the conversation — and the reader exists.** [Wave 24](waves/24-the-export-already-knew-who-spoke.md) feeds `unit_metadata.json["participants"]` into the person model with `provenance=headers`. The 46% should be re-measured after `index`. Across conversations a display name still names nothing; `people.json` is the merge path |
| 30 | Was tightening tier 2 still right? | **Partly.** The chat cut is structural — "a shared resolved person" is true of every pair inside a conversation by construction — and survives regardless. The `appointment` cut rests only on the argument that a scheduled meeting is a thing arranged rather than a discharge; its supporting measurement is withdrawn, it is labelled a judgement in the code, and it is cheap to reverse |
| 31 | [Reversals](features/38-the-same-person-saying-the-opposite-later.md): negation markers as data, grade floor, where reported speech is listed | **Markers as data** (de, en; they rank candidates, never decide). **Floor `verified`**, as for `--unanswered`. **Reported speech in its own labelled section** of the same output. Not blocking: the attribution it waited on is built ([wave 95](waves/95-the-record-knew-who-sent-the-message-not-who-wrote-the-sentence.md)) |
| 35 | [Voice messages and search over every source text](features/42-voice-messages-and-every-sentence-findable.md#decisions-for-the-owner): seven choices | **1a** a chat voice note is the speaker's own words (`voice` span). **2a** a trigram table for words inside compounds ("Zahlung" in "Mietzahlung"), after measuring. **3a** `--said-by` with `--text` means that person said the text. **4a** reconstruct only the Telegram links nothing contradicts when the export is gone. **5a** audio inside ZIPs yes, audio links in `import-url` no. **6a** the converter always registered, a missing engine a counted failure. **7a** `ggml-large-v3-turbo` as the README's model, pending the owner's measurement. Each blocks only the module that names it, except 5–7, which module 2 builds on as recommended unless the owner has decided otherwise |

## How to read the recommendations

They are recommendations, not decisions — the project owner decides. Where a recommendation argues
*against* something proposed, the argument is in the linked page rather than compressed into the
table, because the reasoning is the part worth keeping.
