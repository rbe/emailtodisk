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
| Rename the CLI entry point | **Yes** — the console script only. The `email_to_disk` package keeps its name for now; renaming it rewrites every path in `docs/waves/` and `docs/bugs/`, which is the project's record of itself |
| `export` → | **`import-imap`**. All three acquisition commands do the same thing — copy from a source we do not own into a tree we do — so they read as one family |
| `import` → | **`import-files`**. Not `import-mail`: it imports a directory of anything the extractor registry can read |
| Timeline sharding | **Built.** Month shards under `timeline/`, keyed on the *event* date, undated events in their own file, and `MASTER_TIMELINE.md` kept as the index above them — a new root filename would have been a rename with no reader-visible benefit. See [feature 14](features/14-scale-sqlite-state-and-sharding.md) |
| Chase the OCR provenance collapse | **Done** — it was [bug 53](bugs/extraction.md), fixed |

## Open

| # | decision | options | recommendation | blocked by |
|---|---|---|---|---|
| 1 | `email_summary.md` → what | `summary.md` · `unit_summary.md` | **`unit_summary.md`**, for the pairing with `unit_metadata.json`. `summary.md` is *usable* — nothing is shipped, and it stays in `ANALYSIS_OUTPUT_NAMES` either way so the summarizer still cannot read it back as input — but an archive would then hold `summary.md` files from two different eras with no way to tell them apart | — |
| 2 | Rewrite git history to erase the old names | rewrite · rename forward | **Rename forward.** Three reasons: `docs/features/README.md` and `docs/bugs/` cite roughly two dozen commit SHAs, and a rewrite invalidates every one; the reflog has already been expired once to purge real mail from `.git/objects`, and a filter pass over that history is exactly the operation you do not want to run twice; and the history is *true* — the tool was called `email-pipeline` then, and this project keeps a wave log precisely so that what things used to be stays legible | — |
| 3 | When to do the rename pass | now · after 14b | **After 14b.** Renaming `export_state.json` before deciding whether that file survives as SQLite state is work done twice | 14b |
| 4 | `conversion_history.json` | retire · make paths relative | **Retire.** `.sidecars.json` already records the same event, per folder, relative by construction, merged rather than rewritten. What the history uniquely holds (`page_count`, `error_message`, run counts for `stats`) moves onto the manifest or into the index | [bug 52](bugs/extraction.md) |
| 5 | `export_state.json` → | `acquisition_state.json` · fold into SQLite (14b) · leave | **Fold into 14b** and name it then. It is the file 14 was written about | 14b |
| 6 | Time of day on dates | [feature 30](features/30-time-of-day-on-records.md) | **Do it**, and do it before the archive grows: chat units are minute-stamped and a day-only date destroys ordering *within* a day, which is most of what a chat is. Schema 8 + a prompt change, so it invalidates stored analyses | a prompt benchmark run |
| 7 | What to build after phase D | tier 3 (model adjudication) · E: 14b write path · stop | **Neither yet.** Tiers 1 and 2 are built; tier 3 needs the model, so it batches with the other pending prompt work. E is still not urgent | a quiet GPU |
| 8 | Two absence surfaces | fold `threads --absence` into `query` · leave both | **Now worth folding.** `query --unanswered` answers at the *record* level what `threads --absence` answers at the message level, so the older one is the weaker of two overlapping commands | — |
| 9 | `people.json` editing | hand-edit · add a `people merge` command | **Hand-edit** until you have merged a real archive and know what is tedious about it | — |
| 10 | Run `index` automatically after `summarize` | yes · no | **No.** An expensive command should not grow a second side effect, and a stale index is visible (`query` says so) rather than silent | — |
| 11 | Separate derived artifacts from inputs on disk | split unit folders into inputs/outputs · leave, and rely on `documents.role` | **Leave for now.** The index already records the role of every file, so the split is mechanical whenever it is wanted; doing it means moving a live archive | 14b / `reorganize` |

## Raised, not yet scheduled

| # | item | recommendation |
|---|---|---|
| 12 | [Linked citations in the timeline](features/31-linked-citations-in-the-timeline.md) | **Do it soon** — small, no schema change, and it finishes the audit trail the rest of the pipeline exists to build |
| 13 | [OpenDocument extraction](features/32-opendocument-extraction.md) | **Do it** when an `.odt` actually appears in the archive. Stdlib only, so it costs nothing structurally |
| 14 | [Telegram reply edges](features/33-chat-replies-and-repeated-messages.md) | **Capture them** — they are a stated fact, not inference, and they join the graph feature 18 already built. Explicitly **do not** reconstruct WhatsApp's |
| 15 | Demote a display name shared by many addresses | **Do it with phase B's next pass.** One name in the owner's archive is claimed by 26 addresses and turns every mention of it ambiguous; a name that common is an organisation, not a person. See [feature 17](features/17-query-and-navigation-ui.md) |
| 16 | Show the relative path, not the bare filename, while OCR runs | **Do it** — a one-line change in the extractor's progress output. A filename alone does not say which message a slow scan belongs to |

## How to read the recommendations

They are recommendations, not decisions — the project owner decides. Where a recommendation argues
*against* something proposed, the argument is in the linked page rather than compressed into the
table, because the reasoning is the part worth keeping.
