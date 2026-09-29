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
| Show the relative path while OCR runs | **Done.** `<unit>/<file>` |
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

## Next

The work queue after [wave 86](waves/86-a-one-letter-change-was-still-a-verified-quote.md)
(Phase 0 of [the 28 September review](AUDIT-2026-09-28.md)), in order. Details live on the linked
pages, and this list only says what comes next. Open: #11, #32, #33; raised: #31.

1. **Owner decisions.** #32 (the time frame) blocks Phase 1. #31 (feature 38's three choices) is
   not blocking yet.
2. **The owner's archive after wave 86.** Only the owner runs these; an agent never points the
   pipeline at real data.
   - `reverify`, then `render` and `index`.
   - `convert --force --only pdf`, then `summarize --redo-changed-sources`.
   - `import-chat --refresh` only where [bug 86](bugs/index-and-chat.md) does not bite.
   - Report how the unverified count moved: it is the first real-data measurement of the stricter
     verifier.
3. **[Bug 86](bugs/index-and-chat.md) / #33.** An explicit re-parse path for `--refresh`, then
   [RC6](AUDIT-2026-09-28.md#rc6)'s burst identity. Until then, wave 86's chat fixes do not reach
   every conversation already imported.
4. **Phase-0-sized Highs no phase owns:**
   - [RV3](AUDIT-2026-09-28.md#rv3): a translation becomes an analysis source. Read the
     translator's front matter.
   - [RC8](AUDIT-2026-09-28.md#rc8): count unconverted attachments, and keep nameless parts.
   - [RC9](AUDIT-2026-09-28.md#rc9): "Nachname, Vorname" loses its address.
   - [RW4](AUDIT-2026-09-28.md#rw4): serialise the workshop's writers.
5. **Review Phase 1: attribution** ([§6](AUDIT-2026-09-28.md#6-recommended-sequencing)), after #32:
   - record-level `speaker`, `said_at` and `quoted_from`;
   - mail quoted history as a context block ([RV4](AUDIT-2026-09-28.md#rv4));
   - `query --said-by` and `--said-since/--said-until`, with speaker, quote and ordinal in every
     hit ([RQ1](AUDIT-2026-09-28.md#rq1)).
6. **Review Phase 2: follow-through.**
   - Fix [RQ2](AUDIT-2026-09-28.md#rq2), [RQ3](AUDIT-2026-09-28.md#rq3),
     [RQ4](AUDIT-2026-09-28.md#rq4), [RQ6](AUDIT-2026-09-28.md#rq6),
     [RQ8](AUDIT-2026-09-28.md#rq8) and [RW5](AUDIT-2026-09-28.md#rw5).
   - Unadjudicated candidates stop closing obligations.
   - An answer is `responded | fulfilled | refused`.
7. **[Feature 38](features/38-the-same-person-saying-the-opposite-later.md)**, after Phase 1, in
   its own order of work. The sibling view follows it.
8. **The next prompt batch** (below), when an archive re-run is scheduled. Bench it first
   (`bench-a-change`).
9. **Review Phase 4: asking and handing over.**
   - A person timeline and an evidence export.
   - Natural-language questions, answered as a visible `QuerySpec`.
   - FTS prefix matching ([RQ12](AUDIT-2026-09-28.md#rq12)), and the honesty notes in the UI
     ([RW6](AUDIT-2026-09-28.md#rw6)).
   - The missing sources: Signal/SMS, `.msg`, mbox, audio.
10. **Fold both dated registers into [`docs/bugs/`](bugs/README.md)**, so that "Open" there means
    what it says. This is a docs-agent job.

## Open

| # | decision | options | recommendation | blocked by |
|---|---|---|---|---|
| 11 | Separate derived artifacts from inputs on disk | split unit folders into inputs/outputs · leave, and rely on `documents.role` | **Leave for now.** The index records the role of every file; the split is mechanical whenever it is wanted. `reorganize` (wave 48) exists and did not do this — deliberate. | — |
| 32 | The time frame ([audit L4](AUDIT-2026-08-22.md#l4), [review RP2](AUDIT-2026-09-28.md#rp2)). **Settled by the owner (28 Sept):** keep each message's original offset. **Open:** which calendar a day belongs to | **(a)** sort by the instant; file days, folder names and date filters in **one declared zone** (a setting, default Europe/Berlin, overridable per chat import for a phone abroad), and read offset-less sources (WhatsApp, file dates) in it; show the original time where it differs ("13.03. 00:30, sent 23:30 +00:00") · **(b)** file each message by its own offset | **(a).** Under (b), day headings run backwards whenever one sender's clock is UTC (common for mail systems), and chat carries no offset to file by, so a zone has to be assumed there anyway. Existing folders are not renamed either way: re-export finds a message's folder by identity | the owner's choice between (a) and (b) |
| 33 | Chat re-import identity ([bug 86](bugs/index-and-chat.md), [review RC6](AUDIT-2026-09-28.md#rc6)) | **(a)** an explicit `--refresh --reparse` that shows both digests and the per-segment changes, replaces the stored digest and removes segments past the new count; key a burst on its first message rather than "Segment i of N" · **(b)** fingerprint the export's raw opening lines, migrating every stored digest · **(c)** accept a partial match of the opening messages | **(a).** It keeps the guard's refusal of a genuinely different conversation and makes a correction explicit. (b) cannot be reconstructed for pre-fingerprint archives; (c) is fuzzy | — |

## Batched: a prompt change (next)

The next prompt batch has not started. Join any prompt or schema edit that changes `prompt_id`
to a single table here — one archive re-run, not several.

| item | what it changes |
|---|---|
| [Review RV2](AUDIT-2026-09-28.md#rv2) — the prompt's example contradicts the schema | `structured_system.md`'s `<output_format>` shows a flat `quote`, no `actors`, no `confidence` and `due_date`, and says "Output ONLY the keys shown", while the grammar requires `actors`, `confidence` and `source{file,quote}`. Make the example the schema's shape. The parser already accepts the flat shape ([wave 86](waves/86-a-one-letter-change-was-still-a-verified-quote.md)), so this is about what an unconstrained model is told, not about parsing |
| Define `actors` | Nothing the model reads says what belongs in `actors`: the speaker, the person acted on, or anyone named. Say it, and keep it apart from the record-level speaker that attribution derives without the model ([review](AUDIT-2026-09-28.md) Phase 1) |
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
| 31 | [Reversals](features/38-the-same-person-saying-the-opposite-later.md): negation markers as data, grade floor, where reported speech is listed | **Markers as data** (de, en; they rank candidates, never decide). **Floor `verified`**, as for `--unanswered`. **Reported speech in its own labelled section** of the same output. Not blocking: the feature waits on attribution first |

## How to read the recommendations

They are recommendations, not decisions — the project owner decides. Where a recommendation argues
*against* something proposed, the argument is in the linked page rather than compressed into the
table, because the reasoning is the part worth keeping.
