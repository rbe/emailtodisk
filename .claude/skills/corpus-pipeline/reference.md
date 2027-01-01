# Pipeline reference

What an agent needs to know about the pipeline's behaviour that the code does
not say at a glance. **Usage** — every command, flag and example — is
[`README.md`](../../../README.md#commands), the operator's copy; this page does
not repeat it. Read the section for the area you are changing, from
[`corpus-pipeline`](SKILL.md).

Pipeline: `acquire → convert → summarize → render` (translate is opt-in).

## Acquisition

Four commands — `import-imap` (alias `export`), `import-files` (alias
`import`), `import-chat`, `import-url` — write the same thing: a tree of
*analysis units* (a folder of related documents plus `unit_metadata.json`
naming its `kind`). Everything after that is identical whichever ran.
`import-chat --refresh --reparse` applies a parser fix by moving stale bursts
aside; `--backfill-fingerprints` is metadata-only and precedes `--refresh` on a
pre-fingerprint archive. `import-url` fetches one https:// page and its
document links; it never crawls. Its login (`--cookies`, `--user`, `--header`;
secrets from `IMPORT_URL_PASSWORD` / `IMPORT_URL_HEADER_VALUE` or a no-echo
prompt) goes to the typed origin only, as unredirected headers, and is never
stored or printed (`acquire/url_login.py`). All three importers name a file with
`attachments.clear_of_pipeline_names`: a reserved or sidecar-shaped name,
compared without case, becomes `imported_<name>`.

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

## Diagnostics

`make diag` writes a redacted bundle describing a run — send that rather than
a pasted log (old feature 36).
`scripts/probe FILE` runs a throwaway script from the repo root whatever your
current directory is, which is the only reason a scratch probe fails to import
`email_to_disk` or `tests`. An engine of `convert/speech/` shows its own facts in the bundle through
the optional `Transcriber.facts(settings, which, run)` (label and value pairs, none by default; a
value never holds a path or the program's own text, and `diag` sets the 5 s time-out by wrapping
`state.runner`); `diag/machine.py` names no engine. whisper.cpp keeps the version pattern
(`VERSION_NUMBER`, `version_number()`) in `whisper_cpp.py`, and the same number is what
`engine_version` stores in a transcript's `.sidecars.json` row.
The audio converter reads `HEARD_SUFFIXES` in `archive/provenance.py`: `AUDIO_SUFFIXES` plus
`VIDEO_SUFFIXES` (`.mp4`, `.mov`, `.m4v`, `.webm`, `.mkv`, `.avi`, sound track only). `is_heard_name` asks "is its sidecar a
transcript"; `is_audio_name` asks "is it an audio file", which only the chat media-line linking
(`media_lines.py`) needs, because a video there is never the voice file of a line.

## Operating a long run

`budget` preflights a run; `control --pause / --resume / --stop` steers one in
flight. `dedupe`, `reorganize` and `nest` (alias `nest-mail`) are dry runs
until told otherwise: `reorganize` moves month folders to day folders, `nest`
moves older units into their tree, settling old chats from the original
exports by fingerprint (`--exports DIR`) or by `--platform "NAME=…"`. Both write
`.move-journal.json` before the first rename and remove it after a clean finish
(`archive/move_journal.py`); a run that finds one finishes the key rewrite from
the disk first, and imports and `relate` refuse while it exists.

Each import files under its own tree (`archive/layout.py`): `<account>/<folder>/` for mail,
`whatsapp/<conversation>/`, `telegram/<chat>/`, `signal/<chat>/`, `messages/<chat>/`, `files/<--from dir's name>/`, `web/<host asked for>/`,
and `chat/<conversation>/` for a chat whose platform nothing settles. Those seven first-level names are
reserved (an IMAP account that would take one is refused at config load), and no tree name carries a
`_` — `iter_unit_dirs` stops at the first name that does, which is how it finds a unit. While `nest`
has anything to move, the guard (`refuse_until_nested`) refuses every import, dry runs included, with
exit 1 (the workshop answers 409). `reorganize` has its own check and refuses only without `--dry-run`
(its dry run prints the plan and exits 0); `import-chat --backfill-fingerprints` is not refused. A
platform is never guessed from a conversation's name. old wave 99.

The AI service of `rbe/orgme-ai` names the model and asks it (`llm/ai_service.py`,
`llm/service_provider.py`); `corpus` has no setting for either. `llm.enable_thinking`
works the same on Ollama and on oMLX: the model reasons, then
answers under the grammar. `check_health` asks one small question when it is on and
refuses the run if the server does not do both (`llm/thinking.py`,
[docs/backends.md](../../../docs/backends.md)).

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
`--remote` on `summarize` / `relate` / `translate` / `budget` / `all`
and on `import-* --process` sends correspondence off-machine for that run only.
Config and env cannot open the gate, and the switch of the AI service alone does not
either. Not a fallback.

## Index, query, relate

`index` builds a derived SQLite view of the archive (`.index.sqlite3`): units,
documents, events, actors, participants, reply edges, human off-channel notes,
who said each record, FTS5. It reads and never
writes the mailbox (asserted). Disposable: delete it and rebuild. `INDEX_VERSION`
is in `index/schema.py`, and `query` refuses an index of another version. **Rebuild it with
`index.build.build_index_for(settings, storage=None, *, destination=None)`, never a bare
`build_index`:** it is what `index`, `nest`, `reorganize`, `refile` and the workshop run,
and it passes the zone, translation languages, `owner_addresses` and the current
prompt ids (`current_prompt_ids`, one for each kind of model), so no rebuild files the archive differently. A bare call loses tier 2's owner
people and the owner's side of a payment. The one bare call left is the workshop's, where there are no
settings. A record's `date` is
shown as written; `date_filed` (ISO, and not contradicted by its own quote, or
NULL) is what every date filter, sort, overdue mark and the timeline compare. `units.register` is
correspondence or knowledge. `units.date` is the
declared zone's wall clock, and `units.instant` (UTC) is what orders by send time.
`serve` takes one process-wide lock for every writing POST.

Who said each record is old feature 40,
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

Every sentence of every source file is a *passage* (old feature 42):
`passages` and `passage_roles`, cut at `index` time and never stored in `analysis.json`, found by
`query --text` through two contentless FTS5 tables keyed by `passages.id`. `passages_fts`
(unicode61, `ß` folded to `ss`) is the first pass: ANDed prefixes within one row. `passages_trigram`
(`index/trigram.py`, `INDEX_VERSION` 17) is the second: a bare word lying inside a longer one, for
passages the first pass did not find, with every other term still holding by `passages_fts`
(`TextMatch.inside_passages`). A word is eligible by `trigram.eligible` on its *folded* length
(`folded_length`, the shorter of the two foldings, at least 3) and not a stop word: a trigram MATCH
of fewer than three characters matches every row, so `words()` and `match_expression` never emit
one, and `others()` keeps such a word as a whole-word term in the word table. A function word
(`index/stop_words.py`, `is_stop_word`, the table `[stop_words]` of the language files, folded with `match_fold`, so
`für` also stops `fur`) is treated the same way, so it still has to hold as a word. A word is in
the list only if it is a function word *and* a reader would not type it to find a compound that
holds it (`waren`, `wohl`, `soll`, `laut` stay out: "when in doubt, leave a word out"; its test has
a deny-list). `trigram.stopped(query)` names the ones skipped, each folded word once as first typed,
and `query._text_rows` turns them into one note, not said on the records-only path or without the
trigram table. `trigram.asks(query)` says whether the query holds a bare word of three folded
characters at all, stop word or not: `TextMatch.wants_trigram` uses it (so the "No trigram
tokenizer" note still says so for a text of only stop words), while `inside_passages()` also needs a
word that is not a stop word. The list acts at query time, so changing it needs no `INDEX_VERSION`
bump or rebuild. Highlights follow the same split:
`shown_passages(inside=True)` passes `inside_terms=trigram.words(query)` to `snippet`, so only those
terms are marked inside words. `--passages N` is the total under a unit (first-pass rows, then
inside rows while room remains); the counts are complete. `text_query._cleaned` drops category Cs
(lone surrogates) with Cc and Cf. It is made only where SQLite has the
`trigram` tokenizer (probed, like `has_fts5`), with `remove_diacritics 1` where accepted and Python's
`match_fold` where not; `trigram.mode` reads which from the table's own definition. Only `MATCH` is
used on it. In the output a second-pass passage is `PassageHit.inside_word`: JSON
`inside_a_longer_word` per passage and `matched_passages_inside_a_longer_word` for the count, which
`matched_passages` does not include. The shapes are pinned in `tests/test_query_inside_words.py`.

`annotations.json` is human-authored per unit. `annotate` writes it (no model
calls); `index` reads it. A note closes the obligation with its
`(source_file, quote)` on the same unit only when it states an `outcome`
(`responded`, `fulfilled`, `refused`; `annotate --outcome`); one without is
shown beside the still-listed obligation. What closes an obligation is one rule
in `index/relations.py` (`CLOSING_DERIVATIONS`, `closed_by_relation_sql`,
`closed_by_note_sql`), read by `query --unanswered` and by `index`'s summary
alike: a reply edge, a verdict `relate` confirmed, or such a note. A tier-2
candidate closes nothing; it is shown as *possibly answered*. A refusal closes
and is reported apart, never as answered. A stale index after `annotate` is
visible: rebuild with `index`.

`corrections.json` is its sibling for records (old feature 41):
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

`query` answers feature 17's four example queries from that index and opens
**no socket**. `corpus serve` is the loopback UI over the same files; it is
refused on any non-loopback bind, and a refused bind exits 1. Each request
passes `preflight` (Host/Origin gate, then the size cap) before its body is
read; a write with neither Origin nor Referer is accepted on purpose (the
owner's scripts, DECISIONS module 6). Every page shows when `people.json`
changed after the index was built (`GET /api/index/state`, from the index's
meta `people_digest`) and offers Rebuild (`POST /api/index`). Every people
write answers with an `undo` snapshot that `/api/people/restore` applies
exactly or refuses (409). Query dates follow `query.date_refusal`
(`YYYY`, `YYYY-MM`, `YYYY-MM-DD`) on the page, the server and the CLI. Query opens onto the shelf: Documents,
Records and Knowledge are the same filters (correspondence units, typed
events, knowledge units). `corpus refile UNIT --register knowledge` files a
unit that was imported as a letter; the workshop unit has the same control.
Timeline (`/timeline`) centers on one event by its filed date; other months
are counts. A year-only record is a `YYYY · month unknown` group at the
start of its year, and an undated, non-ISO or contradicted one is in the
undated block, which the default view never opens. The centered record shows its note and one-hop relations,
and "Add the note" writes `annotations.json` against that quote. No form has a save
button: a change of a stored record (a group, a person, a chronology) is stored at
once, and a button that makes a record names it.
Filters intersect. Unverified records are shown and marked, not
hidden — a search reports what is present. `query --unanswered` is an absence
claim, so it defaults to verified records (`--grade` lowers that; `--as-of`
marks overdue). A query through the person model prints how many mentions it
cannot reach.

`--person`, `--from` and `--to` select units. `--said-by` (speaker or signer),
`--said-to` and `--about` select records through `record_roles`. `--group NAME`
selects the records where a member of that group of `people.json` holds a role
of `--group-role` (all three when none is given). And
`--said-since` / `--said-until` compare `statements.said_at` by its day in the
declared zone. Each role filter prints how many records in scope it could not
judge. A record read from quoted history whose original is in the archive is a
copy: hidden by default, `--unanswered` included, and shown by
`--with-quoted-copies`. `query` lists events; action items have role rows but
no query surface.

`render` writes the lines `said by:`, `said to:` and `said at:` under each record of the timeline
shards, and in `unit_summary.md` once for the records that share them, worked out from the unit's own files by the same
`unit_spans` and `attribute` (no index, no person model: names are as stated).
`summarize` writes them into each summary, but its end-of-run timeline lacks them;
`render` adds them. The same goes for `derived`
(old wave 132): `render` stays
pure and is handed a mapping of cited file to `transcript` (`DERIVED_TRANSCRIPT`; the folder is read
by `pipeline._derived_in` with `attribution.source_of`, never by `render`), and a `DerivedFiles`,
keyed by analysis object as `WhoSaid` is, for the timeline; a record citing one ends its `source:`
line "machine transcript of" the audio. `summarize`'s end-of-run timeline passes `derived` too (a
`DerivedFiles`, filled by the local `keep(unit_dir, analysis)`), not `said`. A ZIP sidecar whose row
lists `transcribed_members` is a third state: `attribution.heard_inside` (`source_of` is
unchanged), `DERIVED_CONTAINS_TRANSCRIPT`, `may_be_transcript` in the unit view, timeline and query
JSON, and `documents.transcribed = 2` (`TRANSCRIBED_MIXED`): test `== 1` for "is a transcript".
`report` counts the same rule as `records_from_transcript`, and the ZIP case as
`records_from_zip_with_audio` (the note prints only above 0). `/api/file` answers a single
`Range: bytes=` with 206 or 416 (`unit_file(..., range_header)`, `parse_byte_range`: ASCII digits,
at most 18, else no range; the 416 carries the file's content type), and `_file_kind` knows `audio` (`AUDIO_TYPES`). The workshop shows the same
from the index: Query takes Said
by / Said to / About (names separated by `;`), Said since / until and "show
quoted copies"; timeline cards and a unit's events carry the line; React
escapes every value, since every name in it came from a stranger's file. The
timeline still orders by event date, and the workshop shows no action items.

**What a record states about itself (module 9, wave 117).** An `Event` carries
`payment_direction` (`sender_receives`, `sender_pays`, `unstated`: what the message's sender does
with the money; `to_sender`/`from_sender` until wave 122, which a stored record reads as `unstated`),
`payment_state` (`due`, `paid`, `unstated`) and `decision_outcome` (`accepted`, `refused`,
`unstated`). `Event.__post_init__` makes each `unstated` off its kind, so a correction that
changes the kind drops them; a file stored before them reads as `unstated` with no migration, which
is why `SCHEMA_VERSION` did not move. `index/stated.py` reads them into `all_events` and works
out `owner_side` (`payer`/`payee`, shown as "you owe" / "owed to you"). A `payment` that states
itself paid is closed by itself (derivation `reported-paid`, outcome `fulfilled`, `closed_by_itself_sql`),
and a refusing `decision` is `relation_outcome`'s third source (note, `relate`'s verdict, this
field, then the kind). A new field the model fills joins `TOKENS_PER_EVENT` in `analysis/schema.py`
(`113 + TOKENS_PER_EVENT_OUTCOMES`, 137), which `budget` reads.

**Records the model did not write (wave 123).** `Event.added_from` is `""` for the model's record
and `action_item` for a `request` that `structured.requests_for_action_items` added, after the
merge, for an action item no event's quote covers (an event of any kind on the sentence stops it).
`parse_extraction` clears the field on every model record. In `index/relations.py`,
`REPLY_REPORTING_KINDS` lets an `other` or `statement` in a reply pair with a `request` as a
`heuristic` candidate (`possibly answered`, put to `relate`) when nothing in the reply answers it
by kind; it closes nothing on its own. `RelationStats.reported_in_reply` counts them.

What the model is asked about is decided in one place: `pipeline.model_input(ctx, analyzer, originals)`
(structured analyzer only). It moves a reply's quoted block whose original is in the archive into
the reference-only context block (`quoted_readings.archived_quotes_as_context`, `QuotedOriginals`),
using the same ancestor walk as `index`'s quoted-copy link, `index.record_roles.thread_ancestors`
(public so the two cannot disagree). `_analyze_one`, `explain` and the instruments
(`tests/fixtures/corpus.as_summarize_asks`) all go through it: a new caller that hands the
analyzer `ctx` directly measures something `summarize` does not send. `message_body.txt` is not
changed and verification reads the unit as loaded. `actors` are read as `about` (evidence `actors`) only for an
analysis made by the current prompt; `index` says how many older units that leaves.

`relate` is the one command that costs model calls without producing an
analysis: it asks whether a candidate record answers an obligation, stores the
verdict in `relations.json`, and is resumable because a decided pair is never
re-asked. Unsure is recorded as a no.

## Prompts

Files under `src/email_to_disk/prompts/`, not Python strings; `--prompt-dir`
(`summarize`, `relate`, `translate`, `all`, `budget`) overrides them without
touching the repo. `event_kinds.md` holds one `kind: definition` line for each
event kind, and `schema.py` reads the packaged one into `EVENT_KIND_DEFINITIONS`.
`earlier_context.md` is the wrapper of a carried block with its rule.

A prompt or schema edit changes `prompt_id` and marks **every** stored analysis
stale. Batch those edits; measure, don't eyeball
(the old `docs/DECISIONS.md`, "Batched: a prompt change").
Bench first, with [`corpus-measure`](../corpus-measure/SKILL.md).

`prompt_id` covers five ingredients: the extraction JSON schema, the extraction
template before substitution, the context instruction over a sentinel body
(old audit finding A5 — landed as
old wave 29),
the four chunking inputs and decoding switches
(old audit finding A6 — same wave), and the rendered system
prompt. Inverting the context rule, changing `num_ctx`, or flipping
`enable_thinking` now moves the hash. `--redo-changed-prompt` with `settings=`
surfaces the staleness; `--redo-changed-model` still compares only the model
name.

The bench reports the *distribution* of `kind`, and stamps prompt id, schema id,
and the settings that move a result; its commands and how to read a diff are in
[`corpus-measure`](../corpus-measure/SKILL.md).
