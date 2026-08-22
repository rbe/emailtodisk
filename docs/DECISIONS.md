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
| 6 | ~~Time of day on dates~~ | — | **Built.** See [feature 30](features/30-time-of-day-on-records.md) | — |
| 7 | What to build after phase D | tier 3 (model adjudication) · E: 14b write path · stop | **Neither yet.** Tiers 1 and 2 are built; tier 3 needs the model, so it batches with the other pending prompt work. E is still not urgent | a quiet GPU |
| 8 | Two absence surfaces | fold `threads --absence` into `query` · leave both | **Now worth folding.** `query --unanswered` answers at the *record* level what `threads --absence` answers at the message level, so the older one is the weaker of two overlapping commands | — |
| 9 | `people.json` editing | hand-edit · add a `people merge` command | **Hand-edit** until you have merged a real archive and know what is tedious about it | — |
| 10 | Run `index` automatically after `summarize` | yes · no | **No.** An expensive command should not grow a second side effect, and a stale index is visible (`query` says so) rather than silent | — |
| 11 | Separate derived artifacts from inputs on disk | split unit folders into inputs/outputs · leave, and rely on `documents.role` | **Leave for now.** The index already records the role of every file, so the split is mechanical whenever it is wanted; doing it means moving a live archive | 14b / `reorganize` |
| 36 | Python package layout | follow [`REFACTORING.md`](REFACTORING.md) | **The page is the decision, and the pass is the next wave.** Packages at the top of `email_to_disk/`; the convert stage is `convert/` (package, command, pipeline sentence), not `extractors/`; the same pass splits the gravity wells. Independent of 14b (no archive files) | — |

## Batched: the next prompt change

Four items each require editing the prompt or the extraction schema, and **every one of them
changes `prompt_id` and therefore marks every stored analysis stale**. Done separately that is four
benchmark runs and four archive re-runs; batched it is one of each. They should land together.

| item | what it changes |
|---|---|
| ~~[Feature 30](features/30-time-of-day-on-records.md)~~ | **Done.** Its wording turned out to be the whole feature — every fixture passes for the first time |
| ~~[Feature 13](features/13-chat-exports-as-a-source.md)'s overlap gap~~ | **Done**, byte-identical on the mail corpus. Found [bug 55](bugs/analysis.md) on the way out |
| ~~The `statement` subtype question~~ | **Dropped by the owner.** It regressed `other` on the fixture corpus when tried, and feature 30's prompt work then took `other` from 6.2% to 4.8% with every fixture passing — so the mechanism [bug 39](bugs/analysis.md) was about is no longer visibly misfiring. Revisit only if a measurement says otherwise |
| ~~Relations tier 3~~ | **Built** as `relate`, and it needed no prompt change to the extraction path — it has a prompt of its own, so it never belonged in this batch |
| ~~[Bug 54](bugs/analysis.md) — `maxLength`~~ | **Done**, and measured as no behaviour change |

**`--only-kind` is built.** A `summarize` restriction flag - re-analyse only units whose stored
analysis already holds a given kind, reuse the rest - is what makes the archive half of the
measurement affordable. It must apply *before* `--force` and mean "re-analyse only these, reuse the
rest", or the timeline is rewritten missing everything it skipped. Its blind spot is worth writing
on the page: filtering by prior kind can show `statement → X` and can never show `X → statement`,
which is exactly the collateral damage the fixtures catch. The two instruments are complements.

## Raised, not yet scheduled

| # | item | recommendation |
|---|---|---|
| 12 | [Linked citations in the timeline](features/31-linked-citations-in-the-timeline.md) | **Done.** Resolved at render time, so an existing archive gains links on the next `render` |
| 13 | [OpenDocument extraction](features/32-opendocument-extraction.md) | **Done.** `.odt`/`.ods`/`.odp` plus the flat variants, stdlib only |
| 14 | [Telegram reply edges](features/33-chat-replies-and-repeated-messages.md) | **Now the top relation item.** They are a stated fact, not inference, and chat is two thirds of the corpus with no reply edges at all — which is why every chat obligation can only be closed by a guess. Explicitly **do not** reconstruct WhatsApp's |
| 15 | Demote a display name shared by many addresses | **Done.** Ambiguous mentions fell from 3,597 to 1,005 and 2,464 moved to `shared` — a verdict a reader can act on. What remains ambiguous is small enough to settle by hand in `people.json`. See [feature 17](features/17-query-and-navigation-ui.md) |
| 16 | Show the relative path, not the bare filename, while OCR runs | **Done.** `<unit>/<file>` — enough to identify the message without putting an absolute path into a pasted log |
| 17 | Should a chat display name anchor an identity? | **Probably yes, scoped to the conversation.** 962 of 1,384 units are chat, and a chat participant has no address at all — so the address anchor reaches none of them, and every chat identity rests on a name matching by luck. Within one exported conversation a display name *is* the identity; across conversations it is not. A conversation-scoped anchor is not fuzzy matching, and it is the largest remaining lever on the 46% |
| 18 | Is `SHARED_NAME_THRESHOLD` a setting? | **Leave it a constant** until a second archive disagrees with it. A threshold in `config.json` invites tuning until the numbers look good, which is how a measurement becomes a preference |
| 19 | Link the *message* to its summary rather than its folder | **Worth doing** with the `unit_summary.md` rename — a human wants the rendered summary, not a directory listing. See [feature 31](features/31-linked-citations-in-the-timeline.md) |
| 20 | A wave entry for this episode | **Written** — [wave 17](waves/17-a-read-layer-and-the-numbers-it-made-askable.md) |
| 21 | Incremental indexing | **No, and here is the baseline:** the full index over 1,384 units, 3,778 events and 10,010 mentions rebuilds in **1.2 seconds**. Revisit only if that number changes by two orders of magnitude |

| 22 | One root for generated test data | **Done.** One gitignored root, `.bench/`, with distinct subdirectories: `{label}.json` and `corpus-{label}/` from `bench_prompt.py`, and `mailbox/` from `make testdata`. The testdata target wipes only `mailbox/`, never the records |
| 23 | Rename `tests/` to `test/` | **No.** `tests/` is pytest's convention, `scripts/bench_prompt.py` imports `tests.fixtures`, and the directory is referenced across `docs/`. The change buys consistency with a convention nobody uses |
| 24 | ~~Every pipeline timestamp to the second~~ **(done)** | **Yes, and it is a real inconsistency**, not a preference: eight places write `isoformat()` (microseconds), two write `timespec="seconds"`, `control.py` uses `strftime`, and `storage.py:486` renders a display timestamp that **drops seconds entirely**. One helper, `timespec="seconds"` everywhere. **Explicitly not** extracted event dates — inventing `00:00:00` for a day the text names without a time is the fabrication [feature 30](features/30-time-of-day-on-records.md) refuses |
| 25 | [PDF comment anchoring](features/34-pdf-comment-anchoring.md) | **Do it next.** No new dependency, and recovering the anchor for an existing archive is `convert --force --only pdf` — no model calls. With relations parked, this is the largest unbuilt thing that needs no inference |
| 26 | [Remote models on request](features/35-remote-models-on-explicit-request.md) | **The owner's call, and made.** Build it as five refusals rather than a flag; `CLAUDE.md`'s hard rule gets replaced *with* the implementation, not before, and the proposed wording is on the page |

| 27 | How to read a benchmark diff | **Compare arms taken in the same session.** Measured: two runs *two days apart* under an identical stamp disagreed on one fixture; two runs minutes apart in the same server process agreed exactly. So something outside the stamp moves between sessions — a reloaded model, a KV cache, a runtime upgrade — and the stamp cannot see it. Treat a one-event difference against an older record as noise until a same-session pair confirms it. An earlier note asserted determinism outright; `scripts/bench_prompt.py` caught that, which is what the stamp is for |

| 28 | ~~Tighten tier 2 before adjudicating the rest~~ **(done, and half of it withdrawn — see 30)** | **Yes, and it is free.** 160 candidates asked, **160 rejected**. 65% of all candidates end in an `appointment`, and `commitment → appointment` alone is 1,333 of 3,793; inside a chat the "shared resolved person" predicate is trivially true for every pair, which is where two thirds of them come from. Both are edits to `ANSWERING_KINDS` and the chat case, testable with no model calls. Asking about the remaining 3,633 first would cost ~6 hours to confirm what 160 already showed |

| 29 | Why tier 3 confirms nothing | **Settled.** A fixture with a known correct verdict (`answered_request`) proves the adjudicator confirms a real answer relation — after fixing a prompt bug it exposed: the gap was measured from the obligation's *event* date, so a deadline rendered as "-6 days later" and the model rejected it citing the date. With that fixed the fixture passes and the real archive is **still 0 of 20**, which settles the fork: the adjudicator says yes when an answer is there, so the 260 rejections are about the candidates, not the judge |
| 31 | ~~The 240 stored verdicts predate the prompt fix~~ **(decided: cleared)** | **Deleted, and kept recoverable.** The file was renamed to `relations.json.superseded-2026-08-21` at the archive root rather than removed, so the old verdicts can still be diffed against the re-decided ones; `relate` now starts from nothing. The original recommendation: 13 of the 240 have a `deadline` obligation and are the ones the bug could have flipped; the rest were unaffected. Verdicts now carry a `prompt` stamp so this is answerable next time, but the existing ones cannot be told apart from the inside |
| 32 | ~~[Chat units imported before feature 33 have no reply edges](features/33-chat-replies-and-repeated-messages.md)~~ **(done: 36 bursts refreshed)** | **Done, and it yielded less than the argument for it predicted:** 59 stated edges over 6,873 messages, **3** of them crossing a burst boundary. Tier 1 gains ~nothing; the 56 internal edges are an extraction-quality change on 36 units instead. Not a defect — a 14.5h threshold puts both ends of a reply in one burst, and the unit is the graph's granularity. The original recommendation: A chat unit's identity is its rendered body, so a plain re-import makes second copies of every burst holding a reply; `--refresh` matches on `(conversation, segment)` instead, rewrites in place, and leaves the analyses to `summarize --redo-changed-sources`. WhatsApp exports need nothing — their bodies do not change, because there was never an edge to mark. What this costs is re-summarising the refreshed bursts; what it buys is the only non-guessed answer relation chat can have |
| 33 | ~~Re-summarise the 36 refreshed bursts?~~ **(done — and the claim under it was wrong)** | **Done: 40 analysed, 38 redone.** The recommendation called this "the only clean measurement available" because *"nothing about those units moved except the reply markers"*. **That was false** — those units were also prompt-stale from wave 18's batch, so the run applied the markers and four prompt/schema changes together, and the deltas are not attributable to either. The original text: Run `index` **before** it to take the baseline, since the 3 new graph edges are already on disk and would otherwise be conflated with the extraction change. It does leave a mixed archive — those 36 will be prompt-current and the rest will not — which is an argument for scheduling the full `--redo-changed-prompt` run, not against this one |
| 34 | ~~The refresh has to be run again~~ **(done: 3 edges, 5 obligations)** | **Done, and it cost nothing:** 0 bodies rewritten, 656 metadata-only, all 692 bursts now carry a unit id. 3 chat edges in the graph, 0 dangling, and obligations answered by a stated edge went 163 → 168 while the guess count stayed at 386 — so the five came out of the unanswered pile. The original recommendation: [Bug 57](bugs/index-and-chat.md) meant the first refresh gave `message_id` only to bursts whose body changed, so all three cross-segment edges dangled and the graph gained zero. The fix writes metadata for the untouched bursts too — `unit_metadata.json` is not a source `--redo-changed-sources` reads, so **no re-summarising follows**. Run `import-chat --refresh` then `index`, and the corrected report will say what actually landed |
| 30 | Was tightening tier 2 still right? | **Partly.** The chat cut is structural — "a shared resolved person" is true of every pair inside a conversation by construction — and survives regardless. The `appointment` cut rests only on the argument that a scheduled meeting is a thing arranged rather than a discharge; its supporting measurement is withdrawn, it is labelled a judgement in the code, and it is cheap to reverse |

## How to read the recommendations

They are recommendations, not decisions — the project owner decides. Where a recommendation argues
*against* something proposed, the argument is in the linked page rather than compressed into the
table, because the reasoning is the part worth keeping.
