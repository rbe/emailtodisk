# Open decisions

**What this file is:** the things that are *not* settled, with the options and a recommendation for
each. It is a forward register, not a log.

**What it is not:** a copy of the decisions already made. Those live in the page that made them —
`docs/features/*.md` carries a **Decided:** paragraph wherever a design question was closed, and
[`docs/waves/`](waves/README.md) records what actually happened afterwards. Duplicating a settled
decision here would create two versions of it, and one of them would go stale. Hence not "with the
waves": the waves are history, this is the queue.

When a row below is decided, it moves into the relevant feature page (or a new one) and leaves
here.

---

## Settled since this file was written

| decision | outcome |
|---|---|
| Application name | **`corpus`**. Not `fact-pipeline`: this pipeline produces claims carrying a quote and a grade, and schema 2, schema 3 and [feature 19](features/19-absence-queries.md) are all machinery for *not* calling them facts. See [feature 29](features/29-naming-what-this-became.md) |
| Rename the CLI entry point | **Yes** — the console script only. The `email_to_disk` package keeps its name for now; renaming it rewrites every path in `docs/waves/` and `docs/bugs/`, which is the project's record of itself. **Done** ([wave 49](waves/49-the-pipeline-was-named-for-the-mail-it-no-longer-is.md)) |
| `export` → | **`import-imap`**. All three acquisition commands do the same thing — copy from a source we do not own into a tree we do — so they read as one family. **Done** ([wave 49](waves/49-the-pipeline-was-named-for-the-mail-it-no-longer-is.md)) |
| `import` → | **`import-files`**. Not `import-mail`: it imports a directory of anything the extractor registry can read. **Done** ([wave 49](waves/49-the-pipeline-was-named-for-the-mail-it-no-longer-is.md)) |
| Rewrite git history to erase the old names | **Rename forward.** Feature pages and `docs/bugs/` cite commit SHAs a rewrite would invalidate; the reflog has already been expired once to purge real mail; and the history is *true* — the tool was called `email-pipeline` then |
| Timeline sharding | **Built.** Month shards under `timeline/`, keyed on the *event* date, undated events in their own file, and `MASTER_TIMELINE.md` kept as the index above them. See [feature 14](features/14-scale-sqlite-state-and-sharding.md) |
| Chase the OCR provenance collapse | **Done** — it was [bug 53](bugs/extraction.md), fixed |
| Time of day on dates | **Built.** See [feature 30](features/30-time-of-day-on-records.md) |
| What to build after phase D | **Tier 3 built** as `relate`. 14b shipped as [wave 48](waves/48-every-message-rewrote-the-map.md). Layout was [wave 22](waves/22-packages-at-the-top.md); audit Phase 1 seams are [wave 23](waves/23-the-suite-could-not-see-a-seam.md); Phase 2 product (L1/I7, I1, L5, I4/I5/I6) landed as [waves 24](waves/24-the-export-already-knew-who-spoke.md) and [26](waves/26-a-task-is-not-an-obligation.md) |
| Telegram reply edges | **Built.** [Feature 33](features/33-chat-replies-and-repeated-messages.md) / [wave 19](waves/19-the-edge-the-export-already-knew.md). `--refresh` and the fingerprint backfill are [waves 20–21](waves/README.md) |
| Linked citations in the timeline | **Done.** [Feature 31](features/31-linked-citations-in-the-timeline.md) |
| Link the *message* to its summary rather than its folder (#19) | **Done.** `message:` points at `unit_summary.md`. [Feature 31](features/31-linked-citations-in-the-timeline.md) / [wave 51](waves/51-the-citation-landed-on-a-directory-listing.md) |
| OpenDocument extraction | **Done.** [Feature 32](features/32-opendocument-extraction.md) |
| Demote a display name shared by many addresses | **Done.** Ambiguous mentions fell; remainder is small enough for `people.json`. See [feature 17](features/17-query-and-navigation-ui.md) |
| Show the relative path while OCR runs | **Done, then widened to every command.** A file is named by its path from `--archive-dir`, never absolute, bare or `<unit>/<file>`; OCR prints a header once and the result under it. [Wave 98](waves/98-the-same-file-was-named-four-ways.md) |
| A wave entry for the read-index episode | **Written** — [wave 17](waves/17-a-read-layer-and-the-numbers-it-made-askable.md) |
| One root for generated test data | **Done.** Gitignored `.bench/`, with `mailbox/` from `make testdata` and prompt-benchmark records beside it |
| Every pipeline timestamp to the second | **Done.** One helper, `timespec="seconds"`. Explicitly not extracted event dates |
| Incremental indexing | **No.** Full rebuild over this archive is ~1.2 seconds |
| Rename `tests/` to `test/` | **No.** pytest convention; `scripts/bench_prompt.py` imports `tests.fixtures` |
| Auto-run `index` after `summarize` | **No.** An expensive command should not grow a second side effect; a stale index is visible |
| Is `SHARED_NAME_THRESHOLD` a setting? | **Leave it a constant** until a second archive disagrees with it |
| Why tier 3 confirms nothing | **Settled.** The adjudicator says yes on a known-correct fixture; the real archive's rejections are about the candidates, not the judge |
| How to read a benchmark diff | **Compare arms taken in the same session.** A one-event difference against an older record is noise until a same-session pair confirms it |
| Tighten tier 2 / the 240 pre-fix verdicts / `--refresh` of pre-33 chat | **Done or withdrawn.** See [feature 17](features/17-query-and-navigation-ui.md) and [feature 33](features/33-chat-replies-and-repeated-messages.md); the 240 verdicts were renamed aside, not deleted |
| Python package layout | **Follow [`REFACTORING.md`](REFACTORING.md).** **Done** as [wave 22](waves/22-packages-at-the-top.md). Independent of 14b |
| Should `ActionItem` be a relation endpoint? | **No.** It is the per-unit summary list. Dual-write would double obligations if both were endpoints. See [feature 17](features/17-query-and-navigation-ui.md) / [wave 26](waves/26-a-task-is-not-an-obligation.md) |
| `people.json` vs a demotion | **Override wins.** Domain demotion counts addresses. `index` reports unique names the edit cost, without printing them. [wave 26](waves/26-a-task-is-not-an-obligation.md) |
| `people.json` editing (#9) | **Draft, then revise.** `corpus people --draft` writes stubs from unresolved mentions; ambiguous names go to `review` and are not merged. [Wave 58](waves/58-the-listing-was-not-a-people-file.md) / [feature 17](features/17-query-and-navigation-ui.md) |
| PDF comment anchoring | **Done.** Markup annotations quote the marked text. A sticky note and a scan do not guess a span. [wave 27](waves/27-a-comment-needs-the-text-it-was-written-about.md) |
| A5/A6 — context instruction and chunking settings in `prompt_id` | **Done.** Five ingredients: schema, extraction template, context instruction, chunking inputs and decoding switches, rendered prompt. [wave 29](waves/29-the-fingerprint-could-not-see-the-instruction-or-the-re-chunk.md) |
| A1/A2/A8 — `near_miss_threshold` wired through render path; `_grade_caveat` reads `verification_reason` | **Done.** The cut now reaches `_write_rendered`, `format_event`, and the full timeline path. A verbatim low-confidence quote shows `"— ⚠️ low confidence"` rather than "paraphrased". `grade_for` unchanged. [wave 30](waves/30-the-caveat-could-not-see-the-cut-or-the-reason.md) |
| `conversion_history.json` (#4) | **Retired.** `.sidecars.json` records the same event per folder, relative by construction, merged rather than rewritten. Unique fields (`page_count`, `error_message`) moved to `SidecarRecord`. Leftover files ignored, not deleted. [Wave 31](waves/31-the-history-named-a-machine-not-an-archive.md) / [bug 52](bugs/extraction.md) |
| `export_state.json` → (#5) | **Folds into `.acquisition.sqlite3`.** One `INSERT` per message, same durability as JSON, constant cost. `export_state.json` is read as a fallback, never written. [Wave 48](waves/48-every-message-rewrote-the-map.md) / [feature 14](features/14-scale-sqlite-state-and-sharding.md) |
| When to do the rename pass (#3) | **Done** — wave 49. The artifact name was `.acquisition.sqlite3` (settled by wave 48); the rename pass ([feature 29](features/29-naming-what-this-became.md)) ran as [wave 49](waves/49-the-pipeline-was-named-for-the-mail-it-no-longer-is.md). |
| `email_summary.md` → what (#1) | **`unit_summary.md`** — for the pairing with `unit_metadata.json`. `summary.md` stays in `ANALYSIS_OUTPUT_NAMES` only; re-adopting it would collide with the rule that prevents the summariser from reading its own output back in. Old name stays read-never-written, same contract as `export_metadata.json`. **Done** ([wave 49](waves/49-the-pipeline-was-named-for-the-mail-it-no-longer-is.md)) |
| Two absence surfaces (#8) | **Folded.** `query --unanswered` is the surface and carries `--grade` / `--as-of`. `threads --absence` is gone. [Wave 32](waves/32-the-older-absence-was-the-weaker-of-two-commands.md) / [feature 19](features/19-absence-queries.md) |
| `to_analyze/` location (audit L7) | **Removed.** Not moved outside the repository: the directory is gone. The gitignore line for the historical name stays so a recreate cannot be committed. [Wave 43](waves/43-a-file-of-typos-looked-like-no-file.md) / [bug 72](bugs/config-cli.md) |
| The time frame (#32, [audit L4](AUDIT-2026-08-22.md#l4), [review RP2](AUDIT-2026-09-28.md#rp2)) | **(a)**, the owner's choice (29 Sept), on top of their 28 Sept ruling to keep each message's own offset. **Built:** moments order by the instant; days and folder names file in one declared `time_zone` (default Europe/Berlin), and offset-less sources are read in it; `import-chat --zone` covers a phone abroad; a reader sees the original time where it differs. Existing folders were not renamed. [Wave 87](waves/87-a-day-belonged-to-whoever-ran-the-import.md) |
| Chat re-import identity (#33, [bug 86](bugs/index-and-chat.md), [review RC6](AUDIT-2026-09-28.md#rc6)) | **(a)**, the recommendation, built when the owner asked for the Next queue to be worked (29 Sept); its item 3 was this option. `--refresh --reparse` prints both digests and each burst's fate, rewrites in place, moves the rest aside with their analyses and replaces the digest; a burst is keyed on where it begins, not on "Segment i of N". [Wave 88](waves/88-a-re-import-copied-the-history-it-meant-to-correct.md) |
| Where each import files its units | **Built, the owner's layout.** `<source>/<stream>/<YYYY-MM-DD>/<unit>/` for every kind: `whatsapp/<conversation>/`, `telegram/<chat>/`, `files/<directory imported from>/`, `web/<host asked for>/`, mail as before. A fifth tree, `chat/<conversation>/`, holds a chat whose platform nothing settles, because the owner used both messengers and assuming one would misfile the other's chats. A name never settles a platform; `nest` decides from stored evidence, `--exports` by fingerprint, then `--platform`, then a re-import. Every import refuses until `nest` has run. [Wave 99](waves/99-a-chat-a-scanned-letter-and-a-web-page-shared-one-day-folder.md) |
| Separate derived artifacts from inputs on disk (#11) | **Leave**, the owner (9 November), as recommended. The index records the role of every file (`documents.role`), and the split is mechanical whenever it is wanted. `reorganize` (wave 48) did not do it, deliberately |
| A move journal for `nest` and `reorganize` (#37) | **(a), build it**, the recommendation: the owner's `relations.json` holds 100 relations (13 November; on 9 November it had been reported missing, which was the wrong place or name). A power loss mid-`nest` would leave their keys naming folders that moved, and they cost local inference to redo. Write a journal of old → new before the first rename and remove it after `relations.json` and `reanalyze.json` are rewritten, so a run that finds one finishes the rewrite first. A journal is a new artifact and needs its row in [`artifacts.md`](artifacts.md). Queued in Next, module 7, before the owner's `nest` |

## Next

The work queue after [wave 101](waves/101-the-instructions-disagreed-about-what-an-agent-may-run.md),
set by the owner on 9 November: fix every known defect, so that what is left is a list of features.
Modules 1–8 need no model and can run in any session. Module 9 is the prompt batch, measured with a
local model on the owner's machine. The owner's archive run comes after it, once, because modules 3
and 9 each make part of that run happen again. A choice the owner made on 9 November is written into
the module it governs, and moves to the wave that builds it. Details live on the linked pages; this
list only says what comes next, in order.
Open: none; raised: #31, #35. #11 and #37 were settled on 9 November (above). #34 (feature 41's seven) was settled on 17 October, all as recommended,
and is recorded on [the feature's page](features/41-a-correction-a-re-run-cannot-erase.md#what-shipped)
([wave 97](waves/97-a-correction-lives-beside-the-analysis-it-corrects.md)). #36 (chat state by
conversation, not by name) was settled by building it, as recommended with one change to the key, and
is recorded on [wave 100](waves/100-two-chats-called-anna-were-one-conversation-to-the-importer.md).

1. **Import safety:** done,
   [wave 102](waves/102-an-import-took-whatever-its-source-pointed-at.md). What it left is in
   module 7.
2. **[Bug 94](bugs/llm.md):** done,
   [wave 103](waves/103-a-verdict-and-a-translation-did-not-say-where-they-were-made.md).
3. **Text integrity:** done,
   [wave 104](waves/104-the-text-the-model-read-was-not-the-text-that-was-there.md) (RC17, RC18
   with A5-chat, RC22 with wave 99's Telegram date line, ACQ-3, RC19, RV8, bugs 90 and 91, and
   bugs 99 and 100 found on the way). What the archive needs is in the archive run below. Left for the
   owner: an iOS WhatsApp export writes some system notes under the group's or the contact's
   name (`[…] Projektgruppe: ‎Anna hat die Gruppe erstellt`, and the end-to-end encryption note
   in a one-to-one chat), so they still read as that name's messages. Recognising them would
   change the fingerprint of nearly every iOS export, whose first line is usually that note, and
   so needs the same `--refresh --reparse` as the rest of this module.
4. **Verification and dates.** These need `reverify` and `index`, no model.
   - [RV5](AUDIT-2026-09-28.md#rv5), decided: the event stays, and its date is flagged unverified.
   - [RQ9](AUDIT-2026-09-28.md#rq9)'s open parts, decided: a unit with no dated record is found by
     its send date, with a note saying so, and `--verified-only` keeps hits that have no records,
     labelled as such.
   - [RV7](AUDIT-2026-09-28.md#rv7), [RV10](AUDIT-2026-09-28.md#rv10),
     [RQ7](AUDIT-2026-09-28.md#rq7), [RQ10](AUDIT-2026-09-28.md#rq10),
     [I2](AUDIT-2026-08-22.md#i2).
   - `report` and `load_unit` disagree about a document named `NOTES.MD` and about an undecodable
     body ([EXT-3](AUDIT-2026-08-22.md#ext-3)'s leftovers).
5. **Relations: review Phase 2.**
   - [RQ2](AUDIT-2026-09-28.md#rq2) and [RW5](AUDIT-2026-09-28.md#rw5), decided: an answer is
     `responded | fulfilled | refused`. A refusal closes the obligation and is reported as refused,
     never as answered. A note closes one only when it states its outcome.
   - [RQ3](AUDIT-2026-09-28.md#rq3), [RQ4](AUDIT-2026-09-28.md#rq4),
     [RQ8](AUDIT-2026-09-28.md#rq8), [RQ11](AUDIT-2026-09-28.md#rq11). Unadjudicated candidates
     stop closing obligations.
   - `index`'s summary counts obligations of every grade, `query --unanswered` does not
     ([L6](AUDIT-2026-08-22.md#l6)'s leftover).
   - [RQ6](AUDIT-2026-09-28.md#rq6) is decided (a) and lands with module 9. Every payment stays an
     obligation; nothing changes here before then.
6. **The workshop:** the open parts of [RW6](AUDIT-2026-09-28.md#rw6) to
   [RW11](AUDIT-2026-09-28.md#rw11), and [RC16](AUDIT-2026-09-28.md#rc16).
7. **Small items.**
   - [N12](AUDIT-2026-11-02.md#n12): `budget` misreports the hosted provider.
   - [C10](AUDIT-2026-08-22.md#c10), decided: an `IMAP_PASS` that `IMAP_USER` does not pin is
     ignored when more than one account is configured.
   - [L9](AUDIT-2026-08-22.md#l9)'s leftover: `threads` and `duplicates` import through
     `mail_exporter`, which loads the IMAP module.
   - The legacy console scripts go, decided: `email-pipeline`, `email-to-disk`, `convert-pdfs`,
     `summarize-timeline` and `translate-markdown`.
   - [N14](AUDIT-2026-11-02.md#n14): the test that fails about once in a dozen runs.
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
   - [Wave 99](waves/99-a-chat-a-scanned-letter-and-a-web-page-shared-one-day-folder.md)'s known
     limits:
     - A move journal for `nest` and `reorganize` (#37, decided (a) on 13 November): the owner's
       `relations.json` holds 100 relations, and a power loss mid-move would leave their keys
       naming folders that moved.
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
8. **The record.** [N7](AUDIT-2026-11-02.md#n7), [N11](AUDIT-2026-11-02.md#n11),
   [N13](AUDIT-2026-11-02.md#n13), and the contradictions in
   [`features/README.md`](features/README.md). Fold the dated registers into
   [`docs/bugs/`](bugs/README.md), so that "Open" there means what it says (a docs-agent job).
9. **The next prompt batch** ([below](#batched-a-prompt-change-next)), benched first
   (`bench-a-change`) on a machine with a local model. Then [bug 39](bugs/analysis.md) is
   re-measured.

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
     measurement of the stricter verifier, so it is taken before anything is re-analysed.
   - If you corrected any sidecar by hand before
     [wave 97](waves/97-a-correction-lives-beside-the-analysis-it-corrects.md), run
     `convert --mark-edited PATH` for each one **first**. A sidecar `convert` has no digest for is
     not known to be edited, and the `--force` below would replace it. From wave 97 on, `convert`
     records a digest and keeps an edited sidecar by itself.
   - `convert --force --only pdf,odt,fodt,ics,txt,md,html,htm`, then a plain `convert`. The kinds
     after `pdf` are [wave 104](waves/104-the-text-the-model-read-was-not-the-text-that-was-there.md)'s:
     an OpenDocument file's notes, comments and tracked deletions, and a text file or calendar
     that is not UTF-8, read differently now. `convert` and `stats` now count the
     attachments no extractor reads (RC8). Since
     [wave 93](waves/93-a-doc-is-whatever-the-sender-called-one.md), `.doc`, `.ics` and `.zip`
     are read. They have no sidecar yet, so the plain run converts those and nothing else.
   - `import-chat --refresh` for each chat. Where it is refused as "a different conversation"
     because the parser changed, run `--refresh --reparse --dry-run`, read the plan, then
     `--refresh --reparse` ([bug 86](bugs/index-and-chat.md)). Wave 104 makes that likely for a
     WhatsApp chat whose first messages hold a system note with a colon, an export that was not
     UTF-8, and a chat with a pasted `[date time] Name:` line; a folder holding two WhatsApp
     exports is now refused. Move each export into a folder named after its conversation; passing a
     `.txt` as `--from` also works, but names the conversation after the folder it sits in. A chat exported from a phone
     abroad takes `--zone`. A chat still under `chat/` or at the root gets its platform recorded
     and the refresh stops, asking for `nest`: run `nest`, then the refresh again.
   - `summarize --redo-changed-sources`, once, after both. It re-analyses the units whose PDF
     sidecar or chat body moved or that gained a sidecar, and analyses every burst the import
     wrote new, and every message whose only content was an attachment just made readable. Since
     [wave 90](waves/90-a-translation-made-its-unit-look-changed.md), a translation no longer
     counts as a changed source.
   - `render` and `index`, last. `render` writes a `said:` line under each record of every
     `unit_summary.md` and timeline shard. The index rebuilds at version 12. It files send times in
     `time_zone`, reads "Nachname, Vorname" senders as one person (RC9), drops the units a
     re-parse moved aside, and says who said each record, to whom, about whom and when
     ([wave 95](waves/95-the-record-knew-who-sent-the-message-not-who-wrote-the-sentence.md)).
     Read the coverage block it prints: it is the first measurement of
     [feature 40](features/40-who-said-it-and-when.md), and its HTML-only line is the number that
     feature's decision 6 waits on.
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

None. The last two, #11 and #37, were settled on 9 November and are in the table above. A new open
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
| [Feature 38](features/38-the-same-person-saying-the-opposite-later.md) tier b — `reported_speaker` | The person whose words a record reports ("Frau A. gab an, dass …"), so reported speech is never paired as that person's own statement. Only if the reversal fixtures confirm its value |

## Batched: a prompt change (complete)

This batch landed. It is kept here so the next schema or prompt edit is not started as four
separate archive re-runs: **every one of them changes `prompt_id` and therefore marks every stored
analysis stale**. A new item that touches the prompt or the extraction schema joins the *next*
batch above, not this spent one.

| item | what it changes |
|---|---|
| ~~[Feature 30](features/30-time-of-day-on-records.md)~~ | **Done.** Its wording turned out to be the whole feature — every fixture passes for the first time |
| ~~[Feature 13](features/13-chat-exports-as-a-source.md)'s overlap gap~~ | **Done**, byte-identical on the mail corpus. Found [bug 55](bugs/analysis.md) on the way out |
| ~~The `statement` subtype question~~ | **Dropped by the owner.** It regressed `other` on the fixture corpus when tried, and feature 30's prompt work then took `other` from 6.2% to 4.8% with every fixture passing — so the mechanism [bug 39](bugs/analysis.md) was about is no longer visibly misfiring. Revisit only if a measurement says otherwise |
| ~~Relations tier 3~~ | **Built** as `relate`, and it needed no prompt change to the extraction path — it has a prompt of its own, so it never belonged in this batch |
| ~~[Bug 54](bugs/analysis.md) — `maxLength`~~ | **Done**, and measured as no behaviour change |
| ~~[A5](AUDIT-2026-08-22.md#a5)/[A6](AUDIT-2026-08-22.md#a6)~~ | **Done** ([wave 29](waves/29-the-fingerprint-could-not-see-the-instruction-or-the-re-chunk.md)). Context instruction and chunking inputs/decoding switches folded into `prompt_id`. Fingerprint-only; no wording change. Every stored analysis stale |

**`--only-kind` is built.** A `summarize` restriction flag - re-analyse only units whose stored
analysis already holds a given kind, reuse the rest - is what makes the archive half of the
measurement affordable. It must apply *before* `--force` and mean "re-analyse only these, reuse the
rest", or the timeline is rewritten missing everything it skipped. Its blind spot is worth writing
on the page: filtering by prior kind can show `statement → X` and can never show `X → statement`,
which is exactly the collateral damage the fixtures catch. The two instruments are complements.

## Raised, not yet scheduled

These wait on a decision the owner has not made, or on a measurement. Feature 35 has shipped as [wave 50](waves/50-correspondence-leaves-the-machine-only-when-this-run-asks.md). Wave 51 ([wave 51](waves/51-the-citation-landed-on-a-directory-listing.md)) shipped citation-to-summary, `query --says-attached`, and `query --unresolved-people` (INDEX_VERSION 8; DECISIONS #19 settled). Wave 52 ([wave 52](waves/52-the-chat-sat-in-the-same-dated-folder.md)) shipped `corpus nest-mail` (ACQ-1's operator move). Wave 53 ([wave 53](waves/53-the-primary-skipped-the-folder-the-others-used.md)) nested a folder slug under every account once a second IMAP account exists. Wave 54 ([wave 54](waves/54-inbox-arrived-without-being-named.md)) exports only named IMAP folders; INBOX is not assumed. Wave 55 ([wave 55](waves/55-folder-and-folders-were-the-same-list.md)) collapsed `folder` and `folders` into one list. Wave 56 ([wave 56](waves/56-select-encoded-the-folder-as-ascii.md)) sends non-ASCII IMAP mailbox names as modified UTF-7. Wave 57 ([wave 57](waves/57-the-server-spelled-o-as-two-characters.md)) SELECTs the server's Unicode spelling of the same mailbox. They are not the next wave.

| # | item | recommendation |
|---|---|---|
| 17 | Should a chat display name anchor an identity? | **Yes, scoped to the conversation — and the reader exists.** [Wave 24](waves/24-the-export-already-knew-who-spoke.md) feeds `unit_metadata.json["participants"]` into the person model with `provenance=headers`. The 46% should be re-measured after `index`. Across conversations a display name still names nothing; `people.json` is the merge path |
| 26 | [Remote models on request](features/35-remote-models-on-explicit-request.md) | **Done** as [wave 50](waves/50-correspondence-leaves-the-machine-only-when-this-run-asks.md). Five refusals; `--remote` is the only opener |
| 30 | Was tightening tier 2 still right? | **Partly.** The chat cut is structural — "a shared resolved person" is true of every pair inside a conversation by construction — and survives regardless. The `appointment` cut rests only on the argument that a scheduled meeting is a thing arranged rather than a discharge; its supporting measurement is withdrawn, it is labelled a judgement in the code, and it is cheap to reverse |
| 31 | [Reversals](features/38-the-same-person-saying-the-opposite-later.md): negation markers as data, grade floor, where reported speech is listed | **Markers as data** (de, en; they rank candidates, never decide). **Floor `verified`**, as for `--unanswered`. **Reported speech in its own labelled section** of the same output. Not blocking: the attribution it waited on is built ([wave 95](waves/95-the-record-knew-who-sent-the-message-not-who-wrote-the-sentence.md)) |
| 35 | [Voice messages and search over every source text](features/42-voice-messages-and-every-sentence-findable.md#decisions-for-the-owner): seven choices | **1a** a chat voice note is the speaker's own words (`voice` span). **2a** a trigram table for words inside compounds ("Zahlung" in "Mietzahlung"), after measuring. **3a** `--said-by` with `--text` means that person said the text. **4a** reconstruct only the Telegram links nothing contradicts when the export is gone. **5a** audio inside ZIPs yes, audio links in `import-url` no. **6a** the converter always registered, a missing engine a counted failure. **7a** `ggml-large-v3-turbo` as the README's model, pending the owner's measurement. Each blocks only the module that names it, except 5–7, which module 2 builds on as recommended unless the owner has decided otherwise |

## How to read the recommendations

They are recommendations, not decisions — the project owner decides. Where a recommendation argues
*against* something proposed, the argument is in the linked page rather than compressed into the
table, because the reasoning is the part worth keeping.
