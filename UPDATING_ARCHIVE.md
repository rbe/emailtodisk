# Updating an existing archive

The steps an archive made by older code needs, so that it reads the way the current code would have
written it. Every step is a command you run yourself: an agent never points the pipeline at a real
archive. Each module of the work queue ([`docs/DECISIONS.md` → Next](docs/DECISIONS.md#next)) that
changes what an archive needs adds its step here in the same change.

**Covers:** modules 1–9, [wave 102](docs/waves/102-an-import-took-whatever-its-source-pointed-at.md)
to [wave 117](docs/waves/117-the-example-contradicted-the-schema-and-a-paid-payment-stayed-owed.md),
and the earlier waves these steps already named.

## When to run it

Once, after module 9's measurement is recorded
([wave 117](docs/waves/117-the-example-contradicted-the-schema-and-a-paid-payment-stayed-owed.md#the-measurement)),
because a prompt change after it would repeat step 7. Module 9 changed the prompt, so step 7 now
re-runs `summarize` over the whole archive; module 3 already made the chat re-parse necessary.
Running the steps earlier and again later repeats both.

If you need the archive current sooner, run every step except step 7 now. Step 7 is the only one
that costs inference, and it is the one a later prompt change repeats. `nest` (step 2) can always
come first: every import refuses until it has run.

## Before you start

- Run the steps in order. Each one reads what the one before it wrote.
- Add `--archive-dir PATH` to every command if your archive is not the one `config.json` names.
- Every step is free (no model, no network) except step 7.

## 0. Back up, and use the current code

```bash
rsync -a /path/to/archive/ /path/to/archive-backup-YYYY-MM-DD/
```

```bash
git pull
```

```bash
make setup
```

**Scripts and aliases of your own.** Since
[wave 116](docs/waves/116-what-each-module-left-was-still-on-the-list.md), `corpus` is the only
command. `email-pipeline`, `email-to-disk`, `convert-pdfs`, `summarize-timeline` and
`translate-markdown` are gone; anything on your machine that still calls one (a shell alias, a
cron job, a script) needs the `corpus` command instead (`corpus import-imap`, `corpus convert`,
`corpus summarize`, `corpus translate`). `summarize-timeline --keep-unverified` has no `corpus`
flag: `analysis.drop_unverified` in `config.json` sets it.

**`IMAP_PASS` with several accounts.** With more than one IMAP account configured, `IMAP_PASS` is
now ignored unless `IMAP_USER` names the account it belongs to; the run says so. Set `IMAP_USER`,
or keep each password in the Keychain (`uv run corpus secrets --set`).

## 1. Settings in `config.json`

Set these before the steps that read them.

- **`time_zone`.** Set it only if the archive's day should not be Berlin's. The index files send times
  in it.
- **`label`** on an IMAP account. Set it only if the account's directory should not be its address.
  It cannot be `whatsapp`, `telegram`, `chat`, `files` or `web`.
- **`owner_addresses`.** List every address you send from that is not an IMAP account's username.
  It is a top-level key, beside `output_dir`, not inside `imap`:
  `{ "owner_addresses": ["ich@example.test"], "imap": { ... } }`. Inside `imap` it is ignored, with
  the warning `config.json has unknown keys (ignored): imap.owner_addresses`. Obligations use it to tell your replies from everyone else's
  ([wave 114](docs/waves/114-a-refusal-was-counted-as-an-answer.md)). `index`'s `owner:` line in
  step 8 says whom it dropped.

## 2. Nest

Since [wave 92](docs/waves/92-every-stream-gets-its-own-directory-from-the-start.md), every IMAP stream
lives at `<account>/<folder>/`. Since
[wave 99](docs/waves/99-a-chat-a-scanned-letter-and-a-web-page-shared-one-day-folder.md), chat,
files and web units live at `whatsapp/`, `telegram/`, `files/` and `web/`. Every import and
`reorganize` refuse until `nest` has nothing left to move. It says "Nothing to nest" when the archive
already is nested. Read the dry run first: it says why each conversation goes where it does, and a
tree it names rather than moves comes with the `config.json` change that settles it.

```bash
uv run corpus nest --dry-run
```

```bash
uv run corpus nest
```

`nest-mail` is an alias for `nest`.

**If the machine stops during `nest`** (a power cut, not Ctrl-C), run `nest` again. It finds
`.move-journal.json` at the archive root, repoints `relations.json` and `reanalyze.json` to where
the folders now are, says "Finished the rewrite an interrupted nest left …", and carries on. Until
it has, imports and `relate` refuse. Never delete the journal by hand.

**Chats.** Give `nest` your original WhatsApp and Telegram exports:

- unzipped, side by side in one folder;
- at most four folders below it;
- Telegram as its HTML export.

They are matched by content, never by name. The run now counts what it did not read: a folder
deeper than four levels, and a Telegram JSON export (`result.json`). Export such a chat again as
HTML, or point `--exports` nearer the exports.

```bash
uv run corpus nest --exports /path/to/exports --dry-run
```

```bash
uv run corpus nest --exports /path/to/exports
```

If a WhatsApp file's dates never show their order, run it again with `--date-order dmy`, then with
`--date-order mdy`. For a chat you know that nothing else settles, name its platform:

```bash
uv run corpus nest --platform "NAME=whatsapp"
```

Where two conversations share a name, use `"NAME#<id>=telegram"`. A conversation nothing settles
waits in `chat/<conversation>/`. Re-importing its export (`import-chat --from …`) records the
platform, and the next `nest` moves it. See the README's "WhatsApp and Telegram exports under one
folder".

## 3. Reverify, then count

`reverify` re-checks every quote against its source with the stricter verifier, and since
[wave 113](docs/waves/113-a-date-its-own-quote-contradicted-was-filed-anyway.md) every event's date
against its quote. It also re-measures the verdicts the 2→3 migration carried over, and a run that
loads one says so. Run it before anything is re-analysed: it is the first real-data measurement of
the verifier.

```bash
uv run corpus reverify
```

```bash
uv run corpus report
```

Note two things:

- how the unverified count moved;
- under *Dates* in `report`, "contradicted by its own quote" and "never checked".

The contradicted count is the first measurement of how often the model misreads a date.

## 4. Protect sidecars you corrected by hand before wave 97

Do this only for a sidecar (`*.pdf.md` and similar) you edited before
[wave 97](docs/waves/97-a-correction-lives-beside-the-analysis-it-corrects.md). `convert` has no
digest for such a sidecar, so the `--force` in step 5 would replace it. From wave 97 on, `convert`
records a digest and keeps an edited sidecar by itself.

```bash
uv run corpus convert --mark-edited PATH/TO/sidecar.md
```

## 5. Re-convert the kinds whose reading changed

```bash
uv run corpus convert --force --only pdf,odt,fodt,ics,txt,md,html,htm
```

```bash
uv run corpus convert
```

The kinds after `pdf` are
[wave 111](docs/waves/111-the-text-the-model-read-was-not-the-text-that-was-there.md)'s. An
OpenDocument file's notes, comments and tracked deletions are now read, and so is a text file or
calendar that is not UTF-8.

Since [wave 93](docs/waves/93-a-doc-is-whatever-the-sender-called-one.md), `.doc`, `.ics` and `.zip`
are read. They have no sidecar yet, so the plain `convert` converts those and nothing else.
`convert` and `stats` count the attachments no extractor reads.

## 6. Refresh each chat

Run this once per chat export:

```bash
uv run corpus import-chat --from /path/to/_chat.txt --refresh
```

It may be refused as "a different conversation" because the parser changed. Module 3 makes that
likely for these:

- nearly every iOS WhatsApp export (its system notes were filed under a name);
- a WhatsApp export whose lines were out of time order, or whose first messages hold a system note;
- an export that was not UTF-8;
- a chat holding a pasted `[date time] Name:` line, or a context-marker line, inside a message.

When it is refused, preview the re-parse, read the plan, then run it
([bug 86](docs/bugs/index-and-chat.md)):

```bash
uv run corpus import-chat --from /path/to/_chat.txt --refresh --reparse --dry-run
```

```bash
uv run corpus import-chat --from /path/to/_chat.txt --refresh --reparse
```

- **Exported on a phone abroad:** add `--zone Area/City`.
- **Two WhatsApp exports in one folder:** this is refused. Move each into a folder named after its
  conversation. Passing a `.txt` as `--from` also works, but names the conversation after the folder
  it sits in.
- **A chat still under `chat/` or at the archive root:** its platform is recorded and the refresh
  stops, asking for `nest`. Run `nest`, then the refresh again.

## 7. Re-analyse what changed: costs inference

**The full re-run.** Do this after module 9's measurement is recorded, and not earlier: it is the
one step that spends inference over the whole archive, and a prompt change after it repeats it.

[Wave 117](docs/waves/117-the-example-contradicted-the-schema-and-a-paid-payment-stayed-owed.md)
changed the extraction prompt, so every stored analysis is stale for `--redo-changed-prompt`. That
one flag is the whole command: `--redo-changed-prompt` and `--redo-changed-sources` are
independent tests, either one sets an analysis aside, and the combination adds nothing here
because every analysis already counts as stale by its prompt. The `tee` keeps the log, which
step 10 reads.

```bash
uv run corpus summarize --redo-changed-prompt 2>&1 | tee summarize-m9.log
```

It is resumable: an analysis the run has already redone carries the new prompt, so running the
same command again skips it. It re-reads every unit as it is now, which covers what wave 102
onward changed about the text:

- a unit whose PDF sidecar or chat body changed, or that gained a sidecar;
- every burst the chat import wrote new;
- every message whose only content was an attachment that is now readable;
- a `NOTES.MD` read for the first time since
  [wave 113](docs/waves/113-a-date-its-own-quote-contradicted-was-filed-anyway.md);
- an imported `.md` that is not UTF-8, read correctly since
  [wave 116](docs/waves/116-what-each-module-left-was-still-on-the-list.md) (bug 138). Any command
  that loads such a unit says so once ("… is not UTF-8; read as cp1252").

Since [wave 90](docs/waves/90-a-translation-made-its-unit-look-changed.md), a translation no longer
counts as a changed source.

**Response sizes, for [bug 99](docs/bugs/config-cli.md).** Each model call prints one
`chunk i/n · N tokens · … tok/s · …s` line. When the run is done, this prints one line of
counts, no text:

```bash
grep -oE '· [0-9]+ tokens' summarize-m9.log | grep -oE '[0-9]+' | sort -n | awk '{a[NR]=$1} END {i=int(NR*0.95); if (i<NR*0.95) i++; print NR" calls, max "a[NR]", p95 "a[i]}'
```

Send that line back to the session. It is the real distribution the defaults of `num_predict` and
`response_reserve_tokens` are chosen from; the bench's figures on short synthetic mail are only a
floor.

**The built-in defaults are now 8192 for both**
([wave 143](docs/waves/143-the-default-answer-was-smaller-than-the-longest-real-one.md), bug 99),
chosen from that distribution (largest answer seen about 6,995 tokens). Both values are part of an
analysis's prompt fingerprint, together with `num_ctx`. An archive whose `config.json` sets
`llm.num_predict` and `analysis.response_reserve_tokens` explicitly, as the owner's does at 6144,
keeps its fingerprints and nothing is marked changed. An archive that relies on the built-in
defaults sees every analysis count as changed under `--redo-changed-prompt`, and so does one that
edits either value in its own config. Do not change them mid-run for that reason; if a message
fails with `finish_reason='length'`, raise both together and retry only that message.

## 8. Render, then rebuild the index

```bash
uv run corpus render
```

```bash
uv run corpus index
```

**What `render` writes:**

- a `said:` line under each record of every `unit_summary.md` and timeline shard;
- an event whose quote contradicts its date moves to `timeline/undated.md`.

**What `index` changes.** The index rebuilds at version 19; `query` refuses an older one. Version 19
([wave 141](docs/waves/141-another-form-of-a-word-is-listed-apart-and-names-its-lemma.md), *After wave
141* below) changes nothing stored (it separates an index built on this branch before the merge with
main from one built after). Version 18
([wave 139](docs/waves/139-a-chat-line-is-said-at-the-second-the-export-stated.md), *After wave 139*
below) changes no table: it writes a chat line's second where the unit stores one. Version 17
adds the trigram table ([wave 133](docs/waves/133-a-word-inside-a-compound-was-never-found.md),
*After wave 133* below). Version 16 adds the passages ([wave 129](docs/waves/129-a-sentence-in-a-source-file-is-found-where-it-was-written.md),
*After wave 129* below). Version 15
([wave 117](docs/waves/117-the-example-contradicted-the-schema-and-a-paid-payment-stayed-owed.md))
reads what a payment or a decision states about itself. Run it after step 7: before that, every
analysis reads those fields as unstated. It now:

- closes a payment the message reports as paid, by itself, as fulfilled: it is no longer listed as
  unanswered;
- says **you owe** or **owed to you** on a payment still due, where your `owner_addresses` place
  you on one side;
- reads a `decision` that refuses as a refusal;
- reads each event's `actors` as whom a record is about. If it prints "N unit(s) were analysed by
  an older prompt: their actors are not read as whom a record is about until `summarize
  --redo-changed-prompt`", step 7 is not finished: run it again, then `index`.

It also does everything earlier modules added:

- files a record by a date that is ISO and not contradicted;
- files send times in `time_zone`;
- reads "Nachname, Vorname" senders as one person;
- drops the units a re-parse moved aside;
- says who said each record, to whom, about whom and when
  ([wave 95](docs/waves/95-the-record-knew-who-sent-the-message-not-who-wrote-the-sentence.md));
- records `people.json`'s digest, so the workshop can say when the index is stale
  ([wave 115](docs/waves/115-the-workshop-said-less-than-the-command-line.md)). Until this `index`
  has run, the workshop shows no stale banner.

**Read the coverage block it prints.** It is the first measurement of
[feature 40](docs/features/40-who-said-it-and-when.md). Its HTML-only line is the number that
feature's decision 6 waits on. The `owner:` line names the addresses it treats as yours; if one
is missing, add it to `owner_addresses` (step 1) and run `index` again.

## 9. Give your old notes an outcome

Since [wave 114](docs/waves/114-a-refusal-was-counted-as-an-answer.md):

- **"Answered" counts fewer obligations.** A later message that only might answer one no longer
  closes it. It is listed as *possibly answered*.
- **Old notes close nothing yet.** A note written before wave 114 closes nothing until it says how
  the matter ended.

List them:

```bash
uv run corpus query --unanswered
```

For each obligation listed with a note, set the outcome (`responded`, `fulfilled` or `refused`).
The `--quote` is the note's quote as stored:

```bash
uv run corpus annotate UNIT --quote "…" --outcome fulfilled
```

The workshop's per-note choice does the same. Rebuild the index afterwards:

```bash
uv run corpus index
```

## 10. Look at what the run found

What imports before wave 102 left. `report` lists it at the end, under "Left by imports before
wave 102", and changes nothing: attachment copies earlier `--full` re-exports added, chat files
copied from outside their export, and file units a re-import would add a second time. Deleting a
copy is your call; `convert` and `summarize` read it until you do.

```bash
uv run corpus report
```

Contradicted dates:

```bash
uv run corpus query --date-check contradicted
```

**How often the model says `other` ([bug 39](docs/bugs/analysis.md)).** Only after step 7 has
finished, because `report` does not split its counts by prompt. `report`'s "Event kinds" block
gives the archive-wide shares (already run above). The figures bug 39 compares with, `other`
10.3% and `statement` 47%, were mail only, and the archive is now about 70% chat, so also ask per
source kind (counts only):

```bash
ARCHIVE="$HOME/path/to/your/archive"    # the folder config.json's output_dir names
sqlite3 -readonly "$ARCHIVE/.index.sqlite3" "SELECT u.source_kind, e.kind, count(*) FROM events e JOIN units u ON u.id = e.unit_id GROUP BY 1, 2 ORDER BY 1, 3 DESC;"
```

Only counts come back, never a quote. Send the `report` block and these rows back to the session
with the number of units and of events they cover. The full re-run is a census, not a sample, so
that count is the sample size bug 39 asks for. (Bug 39 was measured this way and closed by the
owner's decision on 26 November, [wave 146](docs/waves/146-other-is-allowed-to-be-common.md); the
figures are on its page.)

Duplicate groups. Without `--apply` it only reports; it also names groups whose attachments differ:

```bash
uv run corpus dedupe
```

**Saved queries.** A saved query whose dates are not `YYYY`, `YYYY-MM` or `YYYY-MM-DD`, or whose
`--as-of` carries a time, is refused when loaded
([wave 115](docs/waves/115-the-workshop-said-less-than-the-command-line.md)). Save it again with a
date in that form. To list them:

```bash
uv run corpus query --list
```

## After wave 126: record which line carried each chat file

Chat units imported earlier have no `media_lines`
([wave 126](docs/waves/126-a-voice-note-belongs-to-the-line-that-carried-it.md)). Writing it costs
nothing and changes no body, analysis or inference; `index` reads it from wave 128 on (below).
Run it per chat:

1. **A chat whose export you still have** (WhatsApp or Telegram): step 6 already does it. A
   `--refresh` writes the map on its metadata-only path, and `media_lines: []` on a unit with no
   media. Two different files that shared a name in one burst are copied as `NAME_2`, and a unit
   that gained a file is converted and analysed again for it.
2. **A WhatsApp chat whose export is gone:** preview, then write.

   ```bash
   uv run corpus import-chat --backfill-media-lines --dry-run
   ```

   ```bash
   uv run corpus import-chat --backfill-media-lines
   ```

   A unit that already has a map is left alone; a file two lines name stays unlinked.
3. **A Telegram chat whose export is gone:** the same command now reconstructs a link where nothing
   contradicts it ([wave 127](docs/waves/127-a-lone-voice-note-is-found-again-without-its-export.md)):
   the burst's one `<voice message>` line and its one listed audio file. It prints how many it
   reconstructed; every other Telegram file is counted as awaiting the export. Keep the export if
   you want those attributed. The stamp in the file name must have the line's own minute, read on
   the declared zone's clock, with no tolerance, and no other speaker may have a line in that
   minute ([wave 135](docs/waves/135-a-voice-file-is-no-longer-linked-to-a-line-from-another-minute.md)).
   Otherwise the file stays unlinked and is counted as awaiting the export. Two costs: a reply by
   another speaker in the same minute as a voice note costs that note's link, and an export made on
   another zone's clock than the archive's `time_zone` gets no reconstructed link (whose clock a
   real export uses is unverified). A unit that already holds a map is left alone by this command,
   so a wrong link made earlier stays; `import-chat --refresh --from EXPORT` restates it from the
   export, and a refresh whose export lost the file drops a stored reconstructed link that fails
   these tests. That command is on the do-not-run list for agents: you run it yourself, per chat,
   and only if you still have the export.
4. **After wave 136: give the units their seconds.** A chat unit imported earlier has no
   `line_seconds` ([wave 136](docs/waves/136-a-line-is-told-from-its-neighbour-by-the-second-where-the-export-gave-one.md)),
   so the reconstruction in step 3 still decides by the minute for it. `--backfill-media-lines`
   cannot add the seconds, because the stored body has none. Only a refresh from the export does,
   per chat:

   ```bash
   uv run corpus import-chat --refresh --from ./export
   ```

   It adds `line_seconds` to the metadata without touching the body, re-analysing anything or spending
   inference, and restates or drops reconstructed links by the second; a second refresh changes
   nothing. WhatsApp exports that show only minutes (Android) give no seconds. `import-chat` is on the
   do-not-run list for agents, so this is yours to run, and only where you still have the export.
   Since [wave 139](docs/waves/139-a-chat-line-is-said-at-the-second-the-export-stated.md) `index`
   reads the seconds too, so run the index rebuild below after this step (*After wave 139*).

Then rebuild the index, so it reads the map
([wave 128](docs/waves/128-a-transcript-belongs-to-whoever-spoke-the-line.md)):

```bash
uv run corpus index
```

A transcript of a chat voice note now has the speaker of its line, and a photo or PDF a chat line
carried has a passer. This needs a transcript to exist (see *After wave 125*) and a record that
cites it, so a record changes only after `convert` and `summarize --redo-changed-sources` have
read the voice notes. The index is rebuilt in full on every run and its version is unchanged: no
other step is needed.

## After wave 129: rebuild the index for the passages

Every sentence of every source file is now cut into passages at `index` time, and `query --text`
finds them ([wave 129](docs/waves/129-a-sentence-in-a-source-file-is-found-where-it-was-written.md)).
The index is at version 16, so every index you have (version 15) is refused until rebuilt; the
workshop says "The index is out of date … Rebuild it". It needs no `convert`, `summarize` or
re-import:

```bash
uv run corpus index
```

The workshop's Rebuild button does the same. Then read the coverage block it prints: its
`searchable text` line now counts records and passages, and the lines under it give passages by
source, who is known to have said them, quoted copies hidden, passages from OCR or a transcript,
voice notes by link, and files not cut or cut short. Nothing in it names a person.

What changes in a search:

- `query --text` also matches the text of source files, not only what a record says about them. A
  saved query's `text` in `queries.json` is unchanged in format and now matches more.
- `ß` and `ss` are the same: "Strasse" finds "Straße".
- A quoted copy of a mail that is itself in the archive is not searched, so a sentence is found
  where it was first written. `--with-quoted-copies` searches it too.
- A knowledge unit's files are read to 2,000,000 characters each, not 80,000.

Prefix matching and the new syntax came with
[wave 131](docs/waves/131-a-search-for-what-anna-said-no-longer-finds-what-was-said-near-her.md),
below. The time and size of this build on a large archive are unmeasured: if `index` is much slower
than before, or `.index.sqlite3` much larger, say so.

## After wave 131: saved questions with a text read differently

`query --text` now reads bare words as prefixes, ANDed within one row, and, with a person or a
said-at bound, row by row
([wave 131](docs/waves/131-a-search-for-what-anna-said-no-longer-finds-what-was-said-near-her.md)).
The index is unchanged (still version 16), so **no rebuild is needed** and nothing in
`queries.json` is rewritten. What changes is what a saved question finds when it is loaded
(`query --load NAME`, or the workshop's query screen). `--passages` and `--by-relevance` are
settings of one run and are never saved.

- A saved `text` alone finds **more**: each word is now a prefix, ANDed within one row, over every
  source text, so "Zahlung" finds "Zahlungen" and two words need not be a phrase.
- A saved `text` together with `said_by`, `said_to`, `said_since` or `said_until` can find
  **fewer** units, because the words were in someone else's record or passage, and **more**,
  because the person's own words in a passage now count. The row that holds the words must itself
  satisfy the person and the date.
- A unit whose only hit is a quoted copy of a message that is in the archive is no longer selected
  unless `--with-quoted-copies` is given.

To compare, run an old question before and after, and read the notes `query` prints. A question
that must stay an exact phrase needs its words in quotes: `"Kosten der Schule"`.

## After wave 132: say which records came from a transcript

`report`, `unit_summary.md`, the timeline, `query` and the workshop now say where a sentence came
from ([wave 132](docs/waves/132-a-record-read-from-a-transcript-did-not-say-so.md)). The index is
unchanged (still version 16), nothing is re-analysed and nothing calls a model, so **no `convert`
or `summarize` is needed**, and a rebuilt `index` only for the ZIP mark below. Two things need one
command:

```bash
uv run corpus render
```

- `render` rewrites every `unit_summary.md` and timeline shard from the stored analyses, so a record
  citing a transcript ends its `source:` line "machine transcript of" the audio file. An existing
  summary does not gain the mark until `render` has run (a new `summarize` writes it for the units
  it analyses, and its end-of-run timeline carries it too; only the `said:` lines wait for
  `render`). A ZIP sidecar with machine-heard members reads "may be a machine transcript" there.
- `query` and the workshop mark such a ZIP's records and passages "may be from a transcript" only
  from an index that holds `documents.transcribed = 2`; an index built before this change does not,
  so run `uv run corpus index` (the version stays 16, so it does not force one) if you want that
  mark in `query` now. The unit view reads the folder and needs nothing.
- `query` and the workshop read the marks from the index and the files you already have; `report`
  counts from the stored analyses. Run `report` again to see the new line. Its percentages now
  have a denominator of OCR, transcript and text-layer records: records citing a transcript no
  longer count as text layer, so in an archive with transcripts the text-layer count falls by
  that number and the transcript line shows it; the three shares add up as before.

The workshop's player needs nothing: it plays an audio file from the folder.

## After module 9: optional

`relate` re-asks nothing on its own. Module 9's measurement (the bench's `--relate fixtures` and
the reply-edge calibration, in
[wave 117](docs/waves/117-the-example-contradicted-the-schema-and-a-paid-payment-stayed-owed.md#the-measurement))
says whether the adjudicator still recognises a known answer. Only if it does is a run over the
*possibly answered* obligations worth its inference. It needs no step here until then.

## After wave 125: optional, transcribe voice messages

Audio attachments were counted under "No Extractor For Format" and are now offered to the
transcriber ([wave 125](docs/waves/125-a-voice-message-is-heard-on-this-machine.md)). Until you
set a model, each one is counted as failed instead, with the reason. Nothing else changes.

To transcribe them, on this machine:

1. `brew install whisper.cpp ffmpeg`.
2. Download a speech model, and the VAD model if you want silence filtered (README,
   *Transcribing audio*).
3. Set `extraction.asr_model` and `extraction.asr_vad_model` in `config.json`.
4. Convert. A plain run touches only what has no sidecar:

   ```bash
   uv run corpus convert
   ```

   A voice message **inside a ZIP** that was converted earlier is not reached by that run: the
   ZIP has its sidecar already, which lists the recording under "Not read". Those ZIPs are
   re-read with the line below. It re-reads every ZIP; a sidecar you corrected by hand is kept.

   ```bash
   uv run corpus convert --force --only zip
   ```

5. Re-analyse the units that gained a transcript. This costs inference:

   ```bash
   uv run corpus summarize --redo-changed-sources
   ```

6. `render`, then `index`, as in step 8.

Before step 4 on the whole archive, `make test-asr ASR_MODEL=<the model file>` transcribes one
synthesised sentence with your install. It has been run once, on Linux with two small models and
a synthetic voice, where everything worked except that one word of the sentence was misheard
([wave 125](docs/waves/125-a-voice-message-is-heard-on-this-machine.md)); it has not been run on
a Mac.

## What none of this repairs

- **An invoice whose `email.eml` an earlier export overwrote.** Its attachment files may still sit
  beside it, as `rechnung_2.pdf` for example.
- **`scan_N` copies left by earlier re-exports.** `convert` and `summarize` still read them.
  `report` names them (step 10); deleting them stays your call.
- **A unit a re-import would fork.** Re-importing its source adds a second unit beside it:
  - a file unit whose folder held a hidden directory or two files of one name (`report` names
    them, or says it cannot tell without the source folder);
  - since wave 116, an `import-url` page that linked two documents of one name
    ([bug 139](docs/bugs/export.md)).
- **A document already stored under a sidecar's name** (`brief.txt.md` beside `brief.txt`). New
  imports store such a file as `imported_<name>`; an existing one still stops `convert` from
  writing its namesake's text, and `convert` says so. Rename it by hand if you want the namesake
  converted. A mail folder exported before attachments were recorded can still take such a file
  as the text.
- **A chat imported from a relative `--from`.** Its recorded path gives `nest` no export to read.
  `--exports` or `--platform` settles it, or a re-import with the full path.
- **Your existing `relate` verdicts.** They stay "unrecorded" for where they were computed
  ([wave 103](docs/waves/103-a-verdict-and-a-translation-did-not-say-where-they-were-made.md)).
- **A unit stored with two records of one fact.** It stays a repair target until step 7's
  full re-run re-analyses it.
- **Parts with no name that an earlier export dropped.** They come back only with a re-export
  (`import-imap --full`). That is your call, not a step here.

## After wave 133: rebuild the index for words inside longer words

`query --text` now also looks for a bare word of three letters or more inside longer words, so
`Zahlung` finds "Mietzahlung", listed apart as "inside a longer word"
([wave 133](docs/waves/133-a-word-inside-a-compound-was-never-found.md)). The index is at version
17, so `query` and the workshop refuse the index you have (version 16) until it is rebuilt; the
workshop says "The index is out of date … Rebuild it". The bump is what forces the rebuild: the new
table is filled at `index` time, from the files, and nothing is re-analysed, so **no `convert`,
`summarize` or `render` is needed**, and no model is called:

```bash
uv run corpus index
```

The workshop's Rebuild button does the same. A rebuild also gives you the ZIP mark of
[wave 132](docs/waves/132-a-record-read-from-a-transcript-did-not-say-so.md) (`documents.transcribed
= 2`), so the `index` step in that section is covered by this one.

What changes:

- `.index.sqlite3` grows by about 13% (6.1 MB on a 49 MB gate index) and `index` takes about 3% longer;
  both are measured on a generated archive, so if either is much larger on yours, say so.
- A saved question's `text` is unchanged in format and can now find **more** units: each result a
  word inside a compound adds is marked "inside a longer word". It never finds fewer than before.
  Common function words (`der`, `und`) were noisy there ("fordert"); the stop list of
  [wave 134](docs/waves/134-a-common-word-no-longer-searches-inside-other-words.md) now skips them,
  at query time, so it needs no step from you: no rebuild beyond the one above.
  A word counts for this only if it has three characters or more after folding (accents and case
  removed); a shorter one is matched whole and never widens the search. `--passages N` is the total
  shown under a unit, the "inside a longer word" ones last, while the counts stay complete.
- An SQLite without the trigram tokenizer builds the index without the table and says once that
  words inside longer words were not searched; `query` still works as it did.

## After wave 139: rebuild the index for the second of a chat line

`query` and the workshop now carry the second a chat line was sent at, where the unit stores one
(`line_seconds`, [wave 136](docs/waves/136-a-line-is-told-from-its-neighbour-by-the-second-where-the-export-gave-one.md);
[wave 139](docs/waves/139-a-chat-line-is-said-at-the-second-the-export-stated.md)). The index is at
version 18 from this wave (19 from wave 141, *After wave 141* below), so `query` and the workshop
refuse the index you have (version 17 or lower) until it is rebuilt;
nothing is re-analysed and no model is called, so **no `convert`, `summarize` or `render` is
needed**:

```bash
uv run corpus index
```

The workshop's Rebuild button does the same.

**An index at version 18 needs the rebuild too: see *After wave 141* below.**

In run order:

1. **Seconds first, where you want them.** A chat unit imported before wave 136 has no
   `line_seconds`, and `--backfill-media-lines` cannot add them. Only a refresh from the export does,
   per chat, which you run yourself and only where you still have the export (item 4 of
   *After wave 126* above is the same command):

   ```bash
   uv run corpus import-chat --refresh --from ./export
   ```

   Telegram and WhatsApp iOS exports state seconds; WhatsApp Android and the twelve-hour forms do not,
   and keep the minute.
2. **Then the rebuild**, the command above. Running it before the refresh is safe: it is refused-and-
   rebuilt like any bump, and gives every line its minute; run it again after the refresh to get the
   seconds.

What changes:

- A chat line with a stored second has `said_at` to the second (`said_at_precision` `second`): in
  `query` text and JSON, in its passages, in the records quoted from it and in a voice note linked to
  it. A line with none stays at its minute. `render` re-run also shows the second in a `said:` line
  (a unit with `line_seconds` only); run it only if you want that, it needs no model.
- `--said-since` and `--said-until` take a time such as `2024-03-12T14:41:30` (`T` or a space; seconds
  and minutes optional), and a time that states only its minute or day is kept by any bound that
  falls inside that minute or day. A bound that is a day or a month behaves as before. A bound finer
  than a time's precision, and a space-separated since-bound, now keep what the old string comparison
  dropped; saved questions with such a bound can find more records, never fewer.
- An archive with no `line_seconds` reads the same after the rebuild, apart from `meta.built_at` and
  `meta.index_version`; its size and build time are measured unchanged on the gate archive. With seconds
  the index grows slightly (81,920 bytes with a second on every line of a 54.8 MB index, in a
  fabricated test; the build 6.7% slower).

## After wave 141: rebuild the index once more (version 19)

[Wave 141](docs/waves/141-another-form-of-a-word-is-listed-apart-and-names-its-lemma.md) raised the
index from version 18 to 19. **Version 19 stores nothing new.** Its only job is to tell two indexes
apart that both said 18: one built on the branch `feature-42-audio-converter` before it took in main's
waves 122 and 123, and one built after. Those two waves changed what `index` stores (the payment
direction's values `sender_receives` and `sender_pays`, and the reply that reports a request done as a
candidate for `relate`) without a version of their own, so the earlier index read as current and was
not. With 19 the program asks for the rebuild itself: `query` and the workshop refuse an index at
version 18 or lower with "Rebuild it:  corpus index".

If `query` says the index is out of date, run it; nothing is re-analysed and no model is called, so
**no `convert`, `summarize` or `render` is needed**:

```bash
uv run corpus index
```

The workshop's Rebuild button does the same. If you already rebuilt at version 19, there is nothing to
do.

**The new `query --forms` needs no step.** It reads a file you supply, named by `search.word_forms` in
`config.json` (one `lemma<TAB>form` pair per line; the project ships none and fetches none), at query
time. Nothing stored depends on it, so setting, changing or removing it never makes the index stale.
