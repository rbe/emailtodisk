---
name: pipeline-orientation
description: Commands, staleness, index/query/relate, and prompt measurement
type: project
---

Pipeline: `acquire → convert → summarize → render` (translate is opt-in).
Stages take one frozen `PipelineSettings`. Commands come from one
`cli.COMMANDS` registry.

Docs map: [docs/README.md](../../docs/README.md). Phase 3 of the 22 August
audit ([docs/DECISIONS.md](../../docs/DECISIONS.md)) started as
[wave 28](../../docs/waves/28-the-budget-did-not-count-the-background.md) (B1).
A5/A6 landed as
[wave 29](../../docs/waves/29-the-fingerprint-could-not-see-the-instruction-or-the-re-chunk.md).
A1/A2/A8 landed as
[wave 30](../../docs/waves/30-the-caveat-could-not-see-the-cut-or-the-reason.md).
Bug 52 / DECISIONS #4 landed as
[wave 31](../../docs/waves/31-the-history-named-a-machine-not-an-archive.md).
DECISIONS #8 landed as
[wave 32](../../docs/waves/32-the-older-absence-was-the-weaker-of-two-commands.md).
The wave 30 leftover (graded caveats on action items and participant markers)
landed as
[wave 33](../../docs/waves/33-the-caveat-stopped-at-the-event.md).
Feature 24 (`EXPLAIN.json` / `EXPLAIN.md` beside the unit) landed as
[wave 34](../../docs/waves/34-the-trace-lived-at-the-root-away-from-the-records.md).
[Feature 22](../../docs/features/22-off-channel-resolution.md)
(off-channel resolution notes) landed as
[wave 35](../../docs/waves/35-a-phone-call-is-not-a-quote.md).
§7.4's local-only gate re-attack landed as
[wave 36](../../docs/waves/36-the-gate-checked-the-name-not-the-hop.md).
The Ollama/oMLX parity inventory landed as
[wave 37](../../docs/waves/37-the-backends-differed-in-more-places-than-the-table.md).
`chunking.py` overlap landed as
[wave 38](../../docs/waves/38-the-next-chunk-started-with-more-than-it-could-hold.md);
`translator.py`'s re-attack (bugs 61–62) landed as
[wave 39](../../docs/waves/39-the-prefix-made-a-translation-look-like-a-source.md).
The last §7.4 cluster (OCR reader gap, NFC/NFD lookup, concurrency characterisation —
bugs 63–64) landed as
[wave 40](../../docs/waves/40-a-recorded-no-hid-the-page-that-said-otherwise.md).
Audit Phase 4 started as
[wave 41](../../docs/waves/41-the-password-was-filed-under-no-one.md)
(C9/C10 partial); Phase 4 continued as
[wave 42](../../docs/waves/42-the-unload-returned-before-the-stop.md)
(C4–C6, C8); C7 and L7 landed as
[wave 43](../../docs/waves/43-a-file-of-typos-looked-like-no-file.md);
I3 landed as
[wave 44](../../docs/waves/44-the-until-excluded-the-month-it-named.md);
A4 landed as
[wave 45](../../docs/waves/45-the-skip-died-on-a-typed-overlap.md);
ACQ-4 landed as
[wave 46](../../docs/waves/46-a-quoted-uidvalidity-superseded-the-mailbox.md);
the Phase 4 remainder (ACQ-5–8, L8, leftover `resolve()` callers) landed as
[wave 47](../../docs/waves/47-the-two-spellings-were-two-messages.md) (A9
remains a deliberate leave); feature 14b landed as
[wave 48](../../docs/waves/48-every-message-rewrote-the-map.md).
[Feature 29](../../docs/features/29-naming-what-this-became.md) (the coordinated
rename pass — `corpus`, `import-imap`, `unit_summary.md`) landed as
[wave 49](../../docs/waves/49-the-pipeline-was-named-for-the-mail-it-no-longer-is.md).
[Feature 35](../../docs/features/35-remote-models-on-explicit-request.md)
landed as
[wave 50](../../docs/waves/50-correspondence-leaves-the-machine-only-when-this-run-asks.md).
Citation-to-summary, `query --says-attached`, and `query --unresolved-people`
landed as
[wave 51](../../docs/waves/51-the-citation-landed-on-a-directory-listing.md)
(INDEX_VERSION 8; DECISIONS #19 settled).
`corpus nest-mail` (ACQ-1's operator move; chat stays at the archive root)
landed as
[wave 52](../../docs/waves/52-the-chat-sat-in-the-same-dated-folder.md).
Equal `<account>/<folder>/` trees (every IMAP stream, once a second account
exists) landed as
[wave 53](../../docs/waves/53-the-primary-skipped-the-folder-the-others-used.md).
Named IMAP folders only (INBOX is not assumed) landed as
[wave 54](../../docs/waves/54-inbox-arrived-without-being-named.md).
One settings field, `folders`, landed as
[wave 55](../../docs/waves/55-folder-and-folders-were-the-same-list.md).
IMAP mailbox names with umlauts (modified UTF-7 on the wire) landed as
[wave 56](../../docs/waves/56-select-encoded-the-folder-as-ascii.md).
SELECT uses the server's Unicode spelling of the mailbox landed as
[wave 57](../../docs/waves/57-the-server-spelled-o-as-two-characters.md).
`people --draft` and `summarize --only-repair` landed as
[wave 58](../../docs/waves/58-the-listing-was-not-a-people-file.md)
(DECISIONS #9). `query --save` / `--load` and `people --ignore-below` landed as
[wave 59](../../docs/waves/59-the-question-lived-in-the-shell-history.md).
Indexed stubs still count; a stale-index re-draft writes nothing, landed as
[wave 60](../../docs/waves/60-the-stubs-were-still-people-after-the-file-was-gone.md).
`corpus serve` (loopback people workshop) landed as
[wave 61](../../docs/waves/61-the-workshop-bound-only-this-machine.md).
A truncated generation now reports reasoning length and a bounded copy of the JSON, landed as
[wave 62](../../docs/waves/62-the-cap-named-a-count-not-the-text.md).
Review cards attach or mark distinct; the people list is everyone in people.json, landed as
[wave 63](../../docs/waves/63-keep-did-nothing-on-two-people.md).
A truncated generation names every completion-field length; `make quote-stall` writes the nested-quote unit, landed as
[wave 64](../../docs/waves/64-the-unread-keys-had-no-length.md).
Keep attaches every selected address from the same message to one person, landed as
[wave 65](../../docs/waves/65-one-message-had-several-mailboxes.md).
Merge into… is a searchable list of people, landed as
[wave 66](../../docs/waves/66-merge-into-was-a-combo-box.md).
The merge list stays open after a write, landed as
[wave 67](../../docs/waves/67-the-merge-list-closed-after-one-name.md).
Merge sits next to the name and the card stays until Next, landed as
[wave 68](../../docs/waves/68-the-merge-jumped-to-the-next-name.md).
The people list is an editor for notes, identities and status, landed as
[wave 69](../../docs/waves/69-the-list-could-not-undo-a-merge.md).
Query pages every hit and opens the unit, landed as
[wave 70](../../docs/waves/70-the-query-named-a-folder-not-a-fact.md).
A scan filed as a person goes on a redo list, landed as
[wave 71](../../docs/waves/71-the-card-named-a-scan-not-a-person.md).
A place, role or building is a queryable collective; the workshop is two panes, landed as
[wave 72](../../docs/waves/72-the-stub-named-a-kindergarten-not-a-person.md).
Query hits are a title and a blurb; the original opens in a modal, landed as
[wave 73](../../docs/waves/73-the-click-opened-a-tab-not-the-letter.md).
Merge sits under the card; kinds come from Python; the viewer grows, landed as
[wave 74](../../docs/waves/74-this-is-that-person-sat-beside-the-letters.md).
Merge stays on the person you were filing; identities can be taken off, landed as
[wave 75](../../docs/waves/75-merge-jumped-to-the-other-person.md).
A review or stub on List folds into the kept person, landed as
[wave 76](../../docs/waves/76-a-review-spelling-could-not-join-the-person.md).
List does not show event quotes, landed as
[wave 77](../../docs/waves/77-the-list-did-not-need-the-letter.md).
`import-url` and knowledge (INDEX_VERSION 9) landed as
[wave 78](../../docs/waves/78-a-handbook-is-not-a-conversation.md).
`--process` on import-* landed as
[wave 79](../../docs/waves/79-the-import-converted-the-archive-it-was-adding-to.md).
Query hits sit beside the form; Import is in the workshop, landed as
[wave 80](../../docs/waves/80-the-hits-sat-under-the-form.md).
Open decision: #11.
[Feature 34](../../docs/features/34-pdf-comment-anchoring.md) landed as
[wave 27](../../docs/waves/27-a-comment-needs-the-text-it-was-written-about.md).
Phase 2 product is
[waves 24](../../docs/waves/24-the-export-already-knew-who-spoke.md) and
[26](../../docs/waves/26-a-task-is-not-an-obligation.md). Phase 1
seams are [wave 23](../../docs/waves/23-the-suite-could-not-see-a-seam.md).
The package-layout pass is [wave 22](../../docs/waves/22-packages-at-the-top.md);
[docs/REFACTORING.md](../../docs/REFACTORING.md) is the map of what moved.
[docs/AUDIT-2026-08-22.md](../../docs/AUDIT-2026-08-22.md) is a dated snapshot;
Phase 0 data-loss Criticals were closed in waves 20–21, Phase 1 seams in
wave 23, Phase 2 in waves 24 and 26 — treat its present tense as audit-day state,
not live defects.

## Acquisition

Four commands write the same thing: a tree of *analysis units* (a folder of
related documents plus `unit_metadata.json` naming its `kind`). Everything
after that is identical whichever ran.

```bash
uv run corpus import-imap [--process]                            # IMAP  (alias: export)
uv run corpus import-files --from DIR [--knowledge] [--process]  # subdirectory = one unit  (alias: import)
uv run corpus import-chat --from PATH [--process]                # WhatsApp _chat.txt or Telegram export
uv run corpus import-chat --from PATH --refresh [--process]      # rewrite bursts in place
uv run corpus import-chat --backfill-fingerprints                # metadata-only; before --refresh on a pre-fingerprint archive
uv run corpus import-url URL [--knowledge] [--process]           # one https:// page + its document links; never a crawl
```

`--process` runs convert then summarize on **only the units this import
wrote**. `convert` / `summarize` without `--unit`, and `all` after IMAP,
still walk the archive (they skip completed work, but they still visit
every folder). Leftovers from an interrupted convert remain those
commands without `--process`.

## Tests

```bash
make test              # hermetic suite, ~15s (also: uv run pytest -q)
make testdata          # synthetic mailbox in .bench/mailbox/
make quote-stall       # one nested-quote unit in .bench/quote-stall/
make test-ocr          # real Tesseract; opt-in, not auto-detected
make test-model        # local model vs fact fixtures
make test-relations    # tier 3 vs a known answer relation
```

Model-backed and OCR tests are marked and skipped by default: they need a local
server or Tesseract and take minutes.

## Operating a long run

```bash
uv run corpus budget
uv run corpus control --pause / --resume / --stop
uv run corpus dedupe        # dry run: same message, different UIDs
uv run corpus reorganize --dry-run   # month folders → day folders; omit --dry-run to move
uv run corpus nest-mail --dry-run    # mail shallower than account/folder → that tree; chat stays
```

`budget` is also how you check that constrained decoding is actually on
([docs/backends.md](../../docs/backends.md)). On oMLX, `llm.enable_thinking`
silently drops the grammar.

`summarize --only-kind K` and `summarize --only-repair` are *restrictions*, not
a fifth staleness axis: they narrow what `--force` applies to. They **reuse**
rather than skip, so the timeline is not rewritten missing what they left
alone. `--only-repair` is missing analyses, duplicate records, and 100% drop
— not quiet units that extracted zero events. Combining the two flags is
refused.

Staleness axes besides `--force`: `--redo-before`, `--redo-changed-sources`,
`--redo-changed-prompt`, `--redo-changed-model`.
`summarize --explain N` reads the model's reasoning about the prompt (grammar
off — it explains the prompt, not a run).
`--remote PROVIDER` on `summarize` / `relate` / `translate` / `budget` / `all`
and on `import-* --process` sends correspondence off-machine for that run only.
Config and env cannot open the gate. Not a fallback.

## Index, query, relate

`index` builds a derived SQLite view of the archive (`.index.sqlite3`): units,
documents, events, actors, participants, reply edges, human off-channel notes,
FTS5. It reads and never
writes the mailbox (asserted). Disposable: delete it and rebuild. `INDEX_VERSION`
is 9. `units.register` is correspondence or knowledge.

`annotations.json` is human-authored per unit. `annotate` writes it (no model
calls); `index` reads it; `query --unanswered` excludes a matching
`(source_file, quote)` on the same unit and reports how many obligations were
closed that way instead of listing them. A stale index after `annotate` is
visible: rebuild with `index`.

People: an address is an anchor; a chat display name is an anchor inside its
conversation, fed from the export's speaker list (`unit_metadata.json`) not
from the model; a name otherwise resolves only on a unique exact match;
anything else stays an unresolved row that is counted, not dropped.
`people.json` at the archive root is the merge path — `corpus people --draft`
writes stubs from unresolved mentions; you revise, then `index`. Deleting the
file does not undo an index; rebuild first, then draft again. The one
thing a rebuild reads back. Feature 14a is why the read index shipped ahead of
the state store; 14b (wave 48) is the write-path half. Feature 17 is what the
person model refuses to do.

```bash
uv run corpus index
uv run corpus query --person "..." --kind payment --since 2021-01
uv run corpus annotate UNIT --quote "..." --note "..."
uv run corpus query --unanswered
uv run corpus query --says-attached       # claims_attachment=1 AND attachment_count=0
uv run corpus query --unresolved-people   # list unknown/ambiguous strings, grouped by count
uv run corpus people --draft              # write people.json stubs; revise, then index
uv run corpus people --counts             # mention buckets over those stubs (including after index)
uv run corpus people --ignore-below 5     # unedited low-count stubs → ignore
uv run corpus serve                       # loopback queue + list + QuerySpec + import + redo
uv run corpus query --kind payment --save payments
uv run corpus query --register knowledge --text "…"
uv run corpus query --load payments
uv run corpus summarize --only-repair --force   # missing / duplicates / 100% drop only
```

`query` answers feature 17's four example queries from that index and opens
**no socket**. `corpus serve` is the loopback UI over the same files; it is
refused on any non-loopback bind. Filters intersect. Unverified records are shown and marked, not
hidden — a search reports what is present. `query --unanswered` is an absence
claim, so it defaults to verified records (`--grade` lowers that; `--as-of`
marks overdue). A query through the person model prints how many mentions it
cannot reach.

`relate` is the one command that costs model calls without producing an
analysis: it asks whether a candidate record answers an obligation, stores the
verdict in `relations.json`, and is resumable because a decided pair is never
re-asked. Unsure is recorded as a no.

## Prompts

Files under `src/email_to_disk/prompts/`, not Python strings; `--prompt-dir`
overrides them without touching the repo.

A prompt or schema edit changes `prompt_id` and marks **every** stored analysis
stale. Batch those edits; measure, don't eyeball
([docs/DECISIONS.md](../../docs/DECISIONS.md), "Batched: a prompt change").

`prompt_id` covers five ingredients: the extraction JSON schema, the extraction
template before substitution, the context instruction over a sentinel body
([A5](../../docs/AUDIT-2026-08-22.md#a5) — landed as
[wave 29](../../docs/waves/29-the-fingerprint-could-not-see-the-instruction-or-the-re-chunk.md)),
the four chunking inputs and decoding switches
([A6](../../docs/AUDIT-2026-08-22.md#a6) — same wave), and the rendered system
prompt. Inverting the context rule, changing `num_ctx`, or flipping
`enable_thinking` now moves the hash. `--redo-changed-prompt` with `settings=`
surfaces the staleness; `--redo-changed-model` still compares only the model
name.

```bash
uv run python scripts/bench_prompt.py --label before-my-change   # local model, ~4 min
uv run python scripts/bench_prompt.py --label after-my-change
```

The bench reports the *distribution* of `kind`, and stamps prompt id, schema id,
and the settings that move a result. Two records under an identical stamp that
disagree are nondeterminism, not an effect. Take a baseline first.
