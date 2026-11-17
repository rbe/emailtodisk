# Updating an existing archive

The steps an archive made by older code needs, so that it reads the way the current code would have
written it. Every step is a command you run yourself: an agent never points the pipeline at a real
archive. Each module of the work queue ([`docs/DECISIONS.md` → Next](docs/DECISIONS.md#next)) that
changes what an archive needs adds its step here in the same change.

**Covers:** modules 1–6, [wave 102](docs/waves/102-an-import-took-whatever-its-source-pointed-at.md)
to [wave 115](docs/waves/115-the-workshop-said-less-than-the-command-line.md), and the earlier waves
these steps already named.

## When to run it

Once, after module 9 (the prompt batch). Module 9 changes the prompt, so it re-runs `summarize` over
the whole archive; module 3 already made the chat re-parse necessary. Running the steps now and
again after module 9 repeats both.

If you need the archive current sooner, run every step except step 7 now. Step 7 is the only one
that costs inference, and module 9 repeats it. `nest` (step 2) can always come first: every import
refuses until it has run.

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

## 1. Settings in `config.json`

Set these before the steps that read them.

- **`time_zone`.** Set it only if the archive's day should not be Berlin's. The index files send times
  in it.
- **`label`** on an IMAP account. Set it only if the account's directory should not be its address.
  It cannot be `whatsapp`, `telegram`, `chat`, `files` or `web`.
- **`owner_addresses`.** List every address you send from that is not an IMAP account's username.
  Obligations use it to tell your replies from everyone else's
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

**Chats.** Give `nest` your original WhatsApp and Telegram exports:

- unzipped, side by side in one folder;
- at most four folders below it;
- Telegram as its HTML export.

They are matched by content, never by name.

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

After module 9, or skip it now: module 9 repeats it for the whole archive.

```bash
uv run corpus summarize --redo-changed-sources
```

It re-analyses these units:

- a unit whose PDF sidecar or chat body changed, or that gained a sidecar;
- every burst the chat import wrote new;
- every message whose only content was an attachment that is now readable.

Since [wave 90](docs/waves/90-a-translation-made-its-unit-look-changed.md), a translation no longer
counts as a changed source.

**Not checked:** whether this picks up a `NOTES.MD` that is read for the first time since
[wave 113](docs/waves/113-a-date-its-own-quote-contradicted-was-filed-anyway.md). Module 9's full
re-run does.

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

**What `index` changes.** The index rebuilds at version 14; `query` refuses an older one. It now:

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

Contradicted dates:

```bash
uv run corpus query --date-check contradicted
```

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

## After module 9: optional

`relate` re-asks nothing on its own. Once module 9 has measured it, a run over the *possibly
answered* obligations is worth its inference. It needs no step here until then.

## What none of this repairs

- **An invoice whose `email.eml` an earlier export overwrote.** Its attachment files may still sit
  beside it, as `rechnung_2.pdf` for example.
- **`scan_N` copies left by earlier re-exports.** `convert` and `summarize` still read them. Module 7
  adds a report that names them; deleting them stays your call.
- **Your existing `relate` verdicts.** They stay "unrecorded" for where they were computed
  ([wave 103](docs/waves/103-a-verdict-and-a-translation-did-not-say-where-they-were-made.md)).
- **A unit stored with two records of one fact.** It stays a repair target until module 9
  re-analyses it.
- **Parts with no name that an earlier export dropped.** They come back only with a re-export
  (`import-imap --full`). That is your call, not a step here.
