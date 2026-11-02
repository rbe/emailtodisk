# Every file the pipeline reads or writes

One table, because the naming grew with the pipeline and it is no longer obvious which file belongs
to which stage. Raised by the project owner, who could not tell `conversion_history.json`,
`export_metadata.json` and `unit_metadata.json` apart — reasonably, since the names describe three
different things by three different conventions.

**Two questions this answers first**, because they are the ones that get asked:

**Why is the sidecar manifest a dotfile?** Because `archive.units.is_pipeline_output` returns True for any
name beginning with `.`, and extraction consults that before deciding what is an attachment. A
manifest called `sidecars.json` would sit in the folder extraction walks, and the stage would try to
convert its own bookkeeping. `.index.sqlite3` and `.run-control.json` are dotfiles for the same
reason. The rule is: **anything this pipeline writes into a folder it also scans is a dotfile unless
a human is meant to open it.**

**Why was `conversion_history.json` per archive?** Because the manifest was designed after the
history and learnt from it: per-folder, relative filenames, merged rather than rewritten. The
archive-wide history did none of those — it recorded absolute paths ([bug 52](bugs/extraction.md))
and was rebuilt wholesale every run. It is now retired ([wave 31](waves/31-the-history-named-a-machine-not-an-archive.md));
its unique fields (`page_count`, `error_message`) moved to `SidecarRecord` in `.sidecars.json`.

## Where a unit folder sits

A unit lives at `<source>/<stream>/<YYYY-MM-DD>/<unit>/`, and the first two levels say which import made
it ([wave 99](waves/99-a-chat-a-scanned-letter-and-a-web-page-shared-one-day-folder.md);
`archive/layout.py`, `ArchiveStorage.create_unit_dir(tree=...)`). A mail stream's directory also holds
its `.acquisition.sqlite3`. The first-level names `whatsapp`,
`telegram`, `chat`, `files` and `web` are reserved, and an IMAP account whose directory would be one is
refused at config load.

| tree | written by | what `<stream>` is | losing it costs |
|---|---|---|---|
| `<account>/<folder>/` | `import-imap` | the IMAP account's `label` (or its username) and the folder | mail: re-fetch from the server (`.acquisition.sqlite3` sits here too) |
| `whatsapp/<conversation>/` | `import-chat` (WhatsApp), `nest` | the conversation's name, as a slug that keeps its letters and never carries `_` | the chat: only the export it came from can rebuild it |
| `telegram/<chat>/` | `import-chat` (Telegram), `nest` | the same, for a Telegram export | as above |
| `chat/<conversation>/` | `nest` only | a conversation whose platform nothing settles yet; it claims no messenger, and `nest` moves it on once `--exports`, `--platform` or a re-import settles it | as above |
| `files/<directory>/` | `import-files`, `nest` | the name of the directory `--from` named, resolved first (an older unit: the name of its `source_path`'s parent; when that has no name, because `--from .` recorded a bare file name before `import-files` began to record absolute paths, `files/import/`) | the documents: the originals stay where they were imported from |
| `web/<host>/` | `import-url`, `nest` | the host of the URL asked for, lower-cased, no port; never the host a redirect ended on | the page: fetch it again |

A unit directory carries a `_` and a tree name never does, which is how `iter_unit_dirs` finds the units
and stops descending there. A dated folder at the archive root is what imports before wave 99 wrote;
`nest` moves those, and until it has nothing left to move every import and `reorganize` (without
`--dry-run`) refuse. A unit
`nest` can only name (no conversation recorded, no kind an import writes) stays in its dated folder and
does not block.

## Inside a unit folder

| file | stage | what it is | derived? |
|---|---|---|---|
| `email.eml` | acquisition | the message exactly as received, mail only. Every threading header can be recovered from it, which is why [feature 18](features/18-conversation-graph-from-threading-headers.md) needed no re-export. `index` also reads its `From`, `To` and `Cc` for who wrote and was written to ([feature 40](features/40-who-said-it-and-when.md)); without it the analysis's header participants stand in | no — this is the original |
| `message_body.txt` | acquisition | the body as plain text; the model's main input for a mail unit | from `email.eml` |
| `message_body.html` | acquisition | the HTML part when there was one. Its *presence* answers "was there HTML?" for a folder whose metadata is gone | from `email.eml` |
| *the attachments* | acquisition | as received, or as copied in by `import-files` | no |
| `<name>.<ext>.md` | conversion | a **sidecar**: text extracted from one attachment. Model input, not output. A PDF sidecar's comment section quotes the marked text ([feature 34](features/34-pdf-comment-anchoring.md)); recovering it is `convert --force --only pdf`. The owner may correct one by hand, in place ([feature 41](features/41-a-correction-a-re-run-cannot-erase.md) / [wave 97](waves/97-a-correction-lives-beside-the-analysis-it-corrects.md)): `convert`, `--force` and the workshop's Redo then keep it, and say so | yes — rebuild with `convert --force`, **unless edited by hand**: then it is the owner's reading of the original, and only `convert --discard-edits` replaces it |
| `.<name>.<ext>.md.edited-<YYYYMMDD-HHMMSS>` | conversion | a hand-edited sidecar that `convert --discard-edits` set aside before writing a fresh extraction (`-2`, `-3` … when the name is taken). Hidden, so no stage reads it as an input; put back by the run itself when the fresh extraction fails | no — the owner's corrections; the only copy once the fresh extraction has replaced them |
| `<name>_<Language>.md` | translation | a translation of a sidecar or summary. Never an input: its front matter (`generated_by: email-to-disk.translate`) is what the loader, the index and `report` recognise it by, whatever languages are configured now ([wave 89](waves/89-the-model-read-its-own-translation.md)) | yes |
| `unit_metadata.json` | acquisition | what this unit *is*: kind, subject, date, identity, the account or source path or `source_url` it came from, `register` (`correspondence` or `knowledge` — [feature 37](features/37-a-page-is-not-a-conversation.md) / [wave 78](waves/78-a-handbook-is-not-a-conversation.md); rewritten by `refile`, [wave 83](waves/83-the-page-sat-among-the-letters.md)), threading headers, and the documents acquisition brought in. For a chat segment the threading fields are the export's own reply edges ([feature 33](features/33-chat-replies-and-repeated-messages.md)): `message_id`/`in_reply_to` namespaced `chat:`, plus `reply_edges` keeping the message-level evidence. Chat units also carry `participants` (the export's speaker list — [wave 24](waves/24-the-export-already-knew-who-spoke.md) reads them as header participants) and `conversation_fingerprint`: a digest of the first eight `(minute, sender, text)` triples from the opening messages, the minute on the archive's clock, which is what `import-chat --refresh` checks before overwriting a unit. On an archive imported before fingerprints were added, `import-chat --backfill-fingerprints` reconstructs it from `message_body.txt`. **`date`** is ISO 8601 with an offset ([wave 87](waves/87-a-day-belonged-to-whoever-ran-the-import.md)): a mail keeps its own `Date` offset; a chat, an imported file and a fetched page are written in the archive's `time_zone`. A stamp written before wave 87 has no offset and is read in `time_zone`. Chat units also record `source_zone`, the zone the export's own clock was read in (`import-chat --zone`). `index` also reads a chat's `participants` (the conversation's members), `body_from_html` (the HTML-only count) and `date_synthesised` (a made-up date states no time) for [feature 40](features/40-who-said-it-and-when.md). **`platform`** (`whatsapp` or `telegram`) is written by `import-chat` on every chat unit it writes, and on an earlier burst of the same conversation that recorded none (matched by fingerprint, never by name, metadata only), and by `corpus nest` on every unit it moves into a platform's tree on evidence the unit did not already record, so the decision is on record ([wave 99](waves/99-a-chat-a-scanned-letter-and-a-web-page-shared-one-day-folder.md)). A chat under `chat/` records none until something settles it. **`source_path`** differs by import: `import-files` records the absolute path of the unit's own source, the loose file or the subdirectory inside the `--from` directory, resolved first (so `nest` reads the `files/` name from its parent; before wave 99 it was recorded as given, a bare name for `--from .`, which `nest` files under `files/import/`); `import-chat` records its `--from` as given, which `nest` uses to look for the export only when it is absolute and still there; `import-url` records no `source_path`, but `source_url` (the URL asked for, which names `web/<host>/`) and `source_url_final`. `nest` reads `kind`, `platform`, `message_id`, `reply_edges`, `in_reply_to`, `documents`, `source_path`, `source_url`, `conversation`, `conversation_fingerprint`, `segment`, `date`, `ended_at` and `source_zone` (and a chat's `message_body.txt`) to decide a unit's tree, and writes only `platform` | no — records facts only acquisition knew |
| `export_metadata.json` | acquisition | the former name of the above. **Read, never written** | — |
| `.sidecars.json` | conversion | which `.md` files this folder's conversions wrote, from what, with which extractor, whether OCR was used, the outcome (`status`: `"ok"` / `"failed"`), any `error_message`, and the `page_count` for PDF conversions. `sha256` is the digest of the bytes `convert` left in the sidecar, so a file whose bytes no longer match was edited by hand; a row without one (written before [wave 97](waves/97-a-correction-lives-beside-the-analysis-it-corrects.md)) gets the bytes found as its baseline on the next `convert`. `hand_edited` is set by `convert --mark-edited` for a file corrected before that | yes, but see [bug 53](bugs/extraction.md) — and losing it loses which sidecars were edited by hand, so the next `--force` would replace them |
| `analysis.json` | analysis | the typed records: events, participants, action items, verification, and the model/prompt/provider stamps | yes — rebuild costs local inference |
| `EXPLAIN.json` | analysis | `summarize --explain`'s structured trace record: prompt embedded, per-chunk thinking/answer/timing, `analysis_prompt_hash` for the stale check. In `ANALYSIS_OUTPUT_NAMES` so it is never read as a source document | yes — costs unconstrained inference to replace; `prompt_id` is on the record so a history scheme can be added without a format break |
| `EXPLAIN.md` | analysis | rendered from `EXPLAIN.json` in the same folder: grammar-off caveat, full prompt, per-chunk reasoning. Free to rebuild from the JSON — `render` does not do so yet | yes — rebuild from `EXPLAIN.json` when available |
| `unit_summary.md` | render | the per-unit summary a human reads. A matching off-channel note is captioned `*human / off-channel*` here; dangling notes get a trailing section ([feature 29](features/29-naming-what-this-became.md) / [wave 49](waves/49-the-pipeline-was-named-for-the-mail-it-no-longer-is.md)). Under each event and action item a `said:` line says who said it, to whom and when, each with how it was known ([feature 40](features/40-who-said-it-and-when.md) / [wave 95](waves/95-the-record-knew-who-sent-the-message-not-who-wrote-the-sentence.md)); `summarize` and `render` work it out from the unit's own files, so writing this file now reads `message_body.txt`, the sidecars, `email.eml` and `unit_metadata.json` as well as `analysis.json`. It shows the unit's `corrections.json` applied: a corrected record says *amended by review* and what it replaced, an added one *added by review*, and a hidden one is left out ([wave 97](waves/97-a-correction-lives-beside-the-analysis-it-corrects.md)) | yes — `render` rebuilds it with no model calls |
| `email_summary.md` | render | **former name** of `unit_summary.md`. Read, never written — the same read-old/write-new migration `export_metadata.json` got. A leftover in an existing archive is kept in `ANALYSIS_OUTPUT_NAMES` so it is never offered to the model as a source document | — |
| `annotations.json` | annotate | human-authored off-channel notes, keyed on `(source_file, quote)`. Not analysis output (`PIPELINE_OUTPUT_NAMES`, not `ANALYSIS_OUTPUT_NAMES`); a re-analyse must not destroy it. `annotate` writes it; `index` (v7) reads it; `query --unanswered` excludes a matching span | no — losing it loses those closures; `--unanswered` would list them again |
| `corrections.json` | correct | human corrections to the unit's records ([feature 41](features/41-a-correction-a-re-run-cannot-erase.md) / [wave 97](waves/97-a-correction-lives-beside-the-analysis-it-corrects.md)): amend a field, hide a record, add one the model missed, or say who said it. Keyed on `(record, source_file, quote)`, narrowed by `was`, the values replaced. Withdrawn entries stay, stamped `withdrawn_at`. Written by `corpus correct` and the workshop; read by everything that shows records (`render`, `summarize`'s timeline, `index`, the workshop, `report`) and by nothing that writes `analysis.json`. Like `annotations.json`, on `PIPELINE_OUTPUT_NAMES` | no — user-authored; losing it puts the model's mistakes back in every view at the next `render` and `index` |

## At the archive root

| file | stage | what it is | derived? |
|---|---|---|---|
| `MASTER_TIMELINE.md` | render | the timeline **index**: how many events each period holds, and a link to it. Short by construction | yes |
| `timeline/YYYY-MM.md` | render | one month's events, keyed on each **event's own date**, plus the messages sent that month. A shard that empties is removed. Each event carries the same `said:` line as in `unit_summary.md` when `render` wrote the shard; the timeline `summarize` writes at the end of a run does not, so the lines appear at the next `render` | yes |
| `timeline/undated.md` | render | events whose date the model could not produce or write readably — a file of their own rather than an invented position in the chronology | yes |
| `.acquisition.sqlite3` | acquisition | what has already been downloaded, per account and folder, so an export resumes instead of starting over. One per stream, at that stream's `<account>/<folder>/` ([wave 92](waves/92-every-stream-gets-its-own-directory-from-the-start.md)); `nest` (alias `nest-mail`) moves an older archive's store there with its mail. One row per message (`record_success`), written in a single transaction with the UID and the identity. Rebuilt from `unit_metadata.json` by `reorganize --keep-layout`. Separate from `.index.sqlite3` because the read index is wholesale-replaced on rebuild | yes — reconstructible from `unit_metadata.json` (tested); losing it costs the next export re-scanning UIDs already on disk, not data loss |
| `export_state.json` | acquisition | **read never written** — the former live resume file, superseded by `.acquisition.sqlite3` ([wave 48](waves/48-every-message-rewrote-the-map.md)). A leftover in an existing archive is read as a fallback if sqlite is absent; the new code never writes it | — |
| `chat_state.json` | acquisition | the silence threshold each imported conversation was segmented at, frozen on first import. Re-deriving it against a longer conversation would move boundaries in history and orphan analyses already paid for, so it is stored and reused. Each conversation entry also carries `conversation_fingerprint` beside the frozen threshold; `import-chat --backfill-fingerprints` fills that field when the entry already exists, and never creates a new entry. `import-chat --refresh --reparse` is the one path that replaces a stored fingerprint: it keeps the old one as `replaced_fingerprint` beside `reparsed_at` ([wave 88](waves/88-a-re-import-copied-the-history-it-meant-to-correct.md)). One entry per conversation, not per name: the first under a name keeps the key `<name>`, another conversation of that name is `<name>#<first 8 of its fingerprint>` with `conversation` naming it, and each records `platform`. A conversation cut at the name's threshold before entries were per conversation gets a copy of it, marked `threshold_from` ([wave 100](waves/100-two-chats-called-anna-were-one-conversation-to-the-importer.md)) | no — regenerating it would change where units begin |
| `conversion_history.json` | conversion | **retired** ([wave 31](waves/31-the-history-named-a-machine-not-an-archive.md)). No longer written. A leftover in an existing archive is ignored, not deleted; both names remain in `PIPELINE_OUTPUT_NAMES` so they are not treated as attachments. | — |
| `pdf_conversion_history.json` | conversion | **retired** — the former name of the above, also no longer written or read. | — |
| `EXPLAIN.md` | analysis | `summarize --explain`'s run index: the prompt embedded once in the header, per-unit reasoning sections following. Rendered from the in-memory traces of the current run (the per-unit `EXPLAIN.json` files are the durable record). A second `--explain` overwrites this file | yes |
| `.index.sqlite3` | index | the derived query index — units, documents, events, people, reply edges, human off-channel notes, human corrections, who said each record, FTS5 (`INDEX_VERSION` 12; `units.register` is correspondence or knowledge). Records live in `all_events`, `all_action_items` and `all_participants`; `events`, `action_items` and `participants` are views without the records a correction hid, and `corrections` holds each correction with its state, `documents.edited` each hand-edited sidecar ([wave 97](waves/97-a-correction-lives-beside-the-analysis-it-corrects.md)). Who said each record is two tables ([feature 40](features/40-who-said-it-and-when.md) / [wave 95](waves/95-the-record-knew-who-sent-the-message-not-who-wrote-the-sentence.md)): `statements`, one row per event or action item (where its quote lies, when it was said in the declared zone's wall clock, the UTC key and the stamp as stated, which unit a quoted record was read from, which record a hidden copy repeats), and `record_roles`, one row per speaker, addressee, passer-on, signer and person it is about, with how each was known. Both are cut at `index` time from `message_body.txt`, the sidecars, `email.eml` and `analysis.json`, and never stored in `analysis.json`. `units.date` is the archive's `time_zone` wall clock, `date_original` the stamp as recorded, `instant` the UTC key every send-time ordering uses, and `meta.time_zone` the zone it was filed in ([wave 87](waves/87-a-day-belonged-to-whoever-ran-the-import.md)) | yes, entirely |
| `.superseded-<label>/` | acquisition | unit folders moved out of the pipeline and kept, analyses included: after a UIDVALIDITY change (`uidvalidity-N`), by `dedupe --apply` (`duplicate-message-ids`), and by `import-chat --refresh --reparse` (`reparse-<conversation key>-<digest>`, [wave 88](waves/88-a-re-import-copied-the-history-it-meant-to-correct.md)). Hidden, so no stage reads them | no — the units as they were; moving one back returns it to the pipeline |
| `people.json` | index | identity merges, including overriding a demoted display name ([wave 26](waves/26-a-task-is-not-an-obligation.md)). Started by `corpus people --draft` ([wave 58](waves/58-the-listing-was-not-a-people-file.md)), then revised (`--counts`, `--ignore-below` — [wave 59](waves/59-the-question-lived-in-the-shell-history.md) / [wave 60](waves/60-the-stubs-were-still-people-after-the-file-was-gone.md); the people workshop at `corpus serve` — [wave 61](waves/61-the-workshop-bound-only-this-machine.md) / [wave 63](waves/63-keep-did-nothing-on-two-people.md); merge stays open across queue cards — [wave 67](waves/67-the-merge-list-closed-after-one-name.md); `distinct` is operator-confirmed "two people", kept like `ignore` so a re-draft does not re-offer; `topics` are place/role/organisation/building collectives, not people — [wave 72](waves/72-the-stub-named-a-kindergarten-not-a-person.md)). **The one file a rebuild reads back rather than regenerating** | no — user-authored |
| `queries.json` | query | named `QuerySpec` questions (`query --save` / `--load`, and the query screen on `corpus serve`). Index does not read it | no — user-authored |
| `reanalyze.json` | convert / summarize | operator list of unit folders to convert or summarise again ([wave 71](waves/71-the-card-named-a-scan-not-a-person.md)). `corpus serve` Redo writes it; Convert / Summarize on a row are `convert --unit` / `summarize --unit --force` for that path. Index does not read it. `nest` and `reorganize` rewrite the `path` of every entry whose unit they move, and nothing else in it, so a queued unit stays queued; an unreadable file is left as it is, with a warning ([wave 99](waves/99-a-chat-a-scanned-letter-and-a-web-page-shared-one-day-folder.md)) | no — user-authored |
| `relations.json` | relate | tier-3 verdicts: whether one record answers another, keyed on `<unit path>#<ordinal>` so a rebuild cannot invalidate them, plus each record's kind and quote so a re-summarise cannot silently re-attach a `yes` to a different obligation ([wave 24](waves/24-the-export-already-knew-who-spoke.md)). Read back by `index`, never regenerated. `nest` and `reorganize` rewrite the keys of the units they move, and do so in a `finally`, so an exception or Ctrl-C between two moves still repoints the keys of those that moved; a machine that loses power mid-move can leave them pointing at the old folders ([wave 99](waves/99-a-chat-a-scanned-letter-and-a-web-page-shared-one-day-folder.md) limit 1, [DECISIONS #37](DECISIONS.md)) | no — costs local inference |
| `.run-control.json` | control | pause/resume/stop, written by `control` and read between messages by a running `summarize` | transient |
| `.bench/diag/diag-<timestamp>.md` | diag | a redacted snapshot of machine, settings, archive counts and backend-log distributions ([feature 36](features/36-a-diagnostic-bundle-instead-of-a-paste.md)). Written outside the archive, under the gitignored `.bench/` root, because it is a thing to send rather than a thing the pipeline reads | yes — regenerate with `make diag`; each run is a new file, none are read back |

## What "derived" costs

The column matters because it says what losing a file means, and the answers are three orders of
magnitude apart:

- **Free to rebuild:** `MASTER_TIMELINE.md`, `unit_summary.md`, `.index.sqlite3`,
  `.acquisition.sqlite3` — `render`, `index`, or `reorganize --keep-layout`, seconds, no model calls.
- **Cheap:** sidecars and `.sidecars.json` — a `convert`, minutes, no model calls, and OCR is only
  redone where a sidecar is actually missing.
- **Expensive:** `analysis.json` — local inference over the corpus. Hours. This is why the four
  `--redo-*` staleness axes exist, and why the index was built as a *read* layer that can be thrown
  away without touching it.
- **Irreplaceable:** `email.eml`, the attachments, `unit_metadata.json`, `people.json`,
  `annotations.json`, `corrections.json`, a hand-edited sidecar and `chat_state.json`. Two are
  the original evidence and the rest record something no later run can reconstruct — a
  re-derived threshold would put unit boundaries somewhere else, a unit's identity is its body,
  and an off-channel note or a correction exists only because someone wrote it.

## The naming

Three artifact names were mail-shaped for a pipeline that now also ingests directories and
chats; all three are now settled:

- `export_state.json` folded into `.acquisition.sqlite3`
  ([wave 48](waves/48-every-message-rewrote-the-map.md) / DECISIONS #5). The JSON file survives
  as a read-never-written fallback.
- `conversion_history.json` was retired ([wave 31](waves/31-the-history-named-a-machine-not-an-archive.md)).
- `email_summary.md` became `unit_summary.md` (DECISIONS #1), with the old name kept in
  `ANALYSIS_OUTPUT_NAMES` as a read-never-written fallback
  ([wave 49](waves/49-the-pipeline-was-named-for-the-mail-it-no-longer-is.md)).
  The CLI and application names were also settled in the same wave: `corpus`, `import-imap`,
  `import-files`, `--archive-dir`. See [feature 29](features/29-naming-what-this-became.md).
