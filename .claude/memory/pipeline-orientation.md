---
name: pipeline-orientation
description: Commands, tests, staleness, index/query/relate, and prompt measurement
type: project
---

Pipeline: `acquire → convert → summarize → render` (translate is opt-in).
Stages take one frozen `PipelineSettings`. Commands come from one
`cli.COMMANDS` registry.

Docs map: [docs/README.md](../../docs/README.md). The chronological log is
[docs/waves/README.md](../../docs/waves/README.md) — read the entry for the
area you are about to change. Open decisions and the ordered work queue
(**Next**): [docs/DECISIONS.md](../../docs/DECISIONS.md). The 22 August audit
and the 28 September review are dated snapshots
([docs/AUDIT-2026-08-22.md](../../docs/AUDIT-2026-08-22.md),
[docs/AUDIT-2026-09-28.md](../../docs/AUDIT-2026-09-28.md)); treat their
present tense as snapshot-day state and read their status banners. Package layout:
[docs/REFACTORING.md](../../docs/REFACTORING.md).

## Acquisition

Four commands write the same thing: a tree of *analysis units* (a folder of
related documents plus `unit_metadata.json` naming its `kind`). Everything
after that is identical whichever ran.

```bash
uv run corpus import-imap [--process]                            # IMAP  (alias: export)
uv run corpus import-files --from DIR [--knowledge] [--process]  # subdirectory = one unit  (alias: import)
uv run corpus import-chat --from PATH [--process]                # WhatsApp _chat.txt or Telegram export
uv run corpus import-chat --from PATH --date-order dmy|mdy       # a WhatsApp file whose slash dates never show their order
uv run corpus import-chat --from PATH --refresh [--process]      # rewrite bursts in place
uv run corpus import-chat --from PATH --refresh --reparse [--dry-run]  # a parser fix: prints the plan, moves stale bursts aside
uv run corpus import-chat --from PATH --zone America/New_York    # an export made on a phone in another zone
uv run corpus import-chat --backfill-fingerprints                # metadata-only; before --refresh on a pre-fingerprint archive
uv run corpus import-url URL [--knowledge] [--process]           # one https:// page + its document links; never a crawl
```

Time: moments order by the instant, and days (folder names, `units.date`,
month shards) belong to one declared `time_zone` setting, default
Europe/Berlin, never the machine's zone. Rules and helpers live in
`archive/time_frame.py`. A mail keeps its own offset in `unit_metadata.json`;
an `Event.date` is never converted; `timestamps.now()` stays machine-local.
The suite does not pin `TZ`, so a test that depends on the machine's zone is
a bug.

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

`make diag` writes a redacted bundle describing a run — send that rather than
a pasted log ([feature 36](../../docs/features/36-a-diagnostic-bundle-instead-of-a-paste.md)).
`scripts/probe FILE` runs a throwaway script from the repo root whatever your
current directory is, which is the only reason a scratch probe fails to import
`email_to_disk` or `tests`.

## Operating a long run

```bash
uv run corpus budget
uv run corpus control --pause / --resume / --stop
uv run corpus dedupe        # dry run: same message, different UIDs
uv run corpus reorganize --dry-run   # month folders → day folders; omit --dry-run to move
uv run corpus nest --dry-run         # one-time (alias nest-mail): older units → their tree; every import refuses until it has run
uv run corpus nest --dry-run --exports DIR [--date-order dmy|mdy]   # settle old chats from original exports, by fingerprint
uv run corpus nest --platform "NAME=whatsapp|telegram"              # or "NAME#<id>=…"; what nothing settles waits in chat/
```

Each import files under its own tree (`archive/layout.py`): `<account>/<folder>/` for mail,
`whatsapp/<conversation>/`, `telegram/<chat>/`, `files/<--from dir's name>/`, `web/<host asked for>/`,
and `chat/<conversation>/` for a chat whose platform nothing settles. Those five first-level names are
reserved (an IMAP account that would take one is refused at config load), and no tree name carries a
`_` — `iter_unit_dirs` stops at the first name that does, which is how it finds a unit. While `nest`
has anything to move, the guard (`refuse_until_nested`) refuses every import, dry runs included, with
exit 1 (the workshop answers 409). `reorganize` has its own check and refuses only without `--dry-run`
(its dry run prints the plan and exits 0); `import-chat --backfill-fingerprints` is not refused. A
platform is never guessed from a conversation's name. [Wave 99](../../docs/waves/99-a-chat-a-scanned-letter-and-a-web-page-shared-one-day-folder.md).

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
off — it explains the prompt, not a run); `--unit` picks which units.
Each model call prints a content-free `chunk i/n` line. `--show-output`
prints the model's words for that run only — never config, never a file.
`--remote PROVIDER` on `summarize` / `relate` / `translate` / `budget` / `all`
and on `import-* --process` sends correspondence off-machine for that run only.
Config and env cannot open the gate. Not a fallback.

## Index, query, relate

`index` builds a derived SQLite view of the archive (`.index.sqlite3`): units,
documents, events, actors, participants, reply edges, human off-channel notes,
who said each record, FTS5. It reads and never
writes the mailbox (asserted). Disposable: delete it and rebuild. `INDEX_VERSION`
is 12, and `query` refuses an index of another version. `units.register` is
correspondence or knowledge. `units.date` is the
declared zone's wall clock, and `units.instant` (UTC) is what orders by send time.
`serve` takes one process-wide lock for every writing POST.

Who said each record is [feature 40](../../docs/features/40-who-said-it-and-when.md),
derived at `index` time from the files and never stored in `analysis.json`: every
cited file is cut into spans with one envelope (author, addressees, passed on by,
when, each with its evidence) by `archive/{quoted_history,chat_spans,letter_cues,page_cues}.py`,
and `analysis/attribution.py` finds the span a quote lies in. Two tables:
`statements` (one row per record: where its quote lies, `said_at`, the quoted
original and the record a hidden copy repeats) and `record_roles` (one row per
party: speaker, addressee, passed_on_by, signer, about). `PersonResolver`
(`index/people.py`) resolves them by the rule mentions use, without making them
mentions. `index` prints a coverage block, the owner's first measurement. A
quote from someone else's text is attributed to its own author or to nobody.

`annotations.json` is human-authored per unit. `annotate` writes it (no model
calls); `index` reads it; `query --unanswered` excludes a matching
`(source_file, quote)` on the same unit and reports how many obligations were
closed that way instead of listing them. A stale index after `annotate` is
visible: rebuild with `index`.

`corrections.json` is its sibling for records ([feature 41](../../docs/features/41-a-correction-a-re-run-cannot-erase.md)):
`corpus correct` and the workshop write it, `analysis/review.py` applies it.
**What writes `analysis.json` reads it raw; what shows records reads it
reviewed** — `tests/test_review.py` lists every reader, and `store.save`
refuses an analysis carrying a review mark. A new reader of `analysis.json`
picks a side there. In the index, records live in `all_events` /
`all_action_items` / `all_participants`; the usual names are views without
hidden records, so a new query leaves them out by default. A sidecar whose
bytes no longer match its `.sidecars.json` digest was edited by hand, and
`convert` keeps it even under `--force`.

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
uv run corpus query --said-by anna@example.test --said-since 2018-06-01   # records, not units
uv run corpus annotate UNIT --quote "..." --note "..."
uv run corpus correct UNIT --file F --quote "..." --set date=2026-03-15   # or --hide, --add, --list, --withdraw N
uv run corpus query --corrections         # each correction's state; --include-hidden shows hidden records
uv run corpus refile UNIT --register knowledge   # or --register correspondence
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
refused on any non-loopback bind. Query opens onto the shelf: Documents,
Records and Knowledge are the same filters (correspondence units, typed
events, knowledge units). `corpus refile UNIT --register knowledge` files a
unit that was imported as a letter; the workshop unit has the same control.
Timeline (`/timeline`) centers on one event by event date; other months
are counts. The centered record shows its note and one-hop relations,
and Save note writes `annotations.json` against that quote.
Filters intersect. Unverified records are shown and marked, not
hidden — a search reports what is present. `query --unanswered` is an absence
claim, so it defaults to verified records (`--grade` lowers that; `--as-of`
marks overdue). A query through the person model prints how many mentions it
cannot reach.

`--person`, `--from` and `--to` select units. `--said-by` (speaker or signer),
`--said-to` and `--about` select records through `record_roles`, and
`--said-since` / `--said-until` compare `statements.said_at` by its day in the
declared zone. Each role filter prints how many records in scope it could not
judge. A record read from quoted history whose original is in the archive is a
copy: hidden by default, `--unanswered` included, and shown by
`--with-quoted-copies`. `query` lists events; action items have role rows but
no query surface.

`render` writes a `said:` line under each record of `unit_summary.md` and of
the timeline shards, worked out from the unit's own files by the same
`unit_spans` and `attribute` (no index, no person model: names are as stated).
`summarize` writes it into each summary, but its end-of-run timeline lacks it;
`render` adds it. The workshop shows the same from the index: Query takes Said
by / Said to / About (names separated by `;`), Said since / until and "show
quoted copies"; timeline cards and a unit's events carry the line; `who.js`
escapes every value, since every name in it came from a stranger's file. The
timeline still orders by event date, and the workshop shows no action items.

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
Bench first, with [`bench-a-change`](../skills/bench-a-change/SKILL.md).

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
