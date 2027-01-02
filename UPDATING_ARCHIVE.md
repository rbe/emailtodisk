# Updating an existing archive

This file is one checklist. It brings an archive that older code wrote to the state that the current code writes. Only the owner runs these steps. An agent never points the pipeline at a real archive ([ADR-0002](docs/adr/ADR-0002.md)).

A change that alters what an existing archive needs adds its step to this checklist in the same change, as ADR-0002 says. It changes the step in place. It does not add a section "After wave N".

## How to use the checklist

- Run the steps in order. Each step reads what the step before it wrote.
- Run each command in the checkout. `make argos` runs `argos` in the Podman image, and `ARGS` holds the command and its options. The machine needs only Make, Git, and Podman.
- Add `--archive-dir PATH` inside `ARGS` if your archive is not the one that `output_dir` in `config.json` names: `make argos ARGS="report --archive-dir ~/Argos"`.
- If an option holds a value with quotes, put `ARGS` in single quotes: `make argos ARGS='nest --platform "NAME=whatsapp"'`. Write each `$` in the value as `\$$`.
- Only step 7 costs inference. Each other step calls no model and uses no network.
- You can run a free step again at any time. It does again only what is not done yet.
- Step 7 is resumable. If you run it again, it skips each analysis that is already current.

| Step | What it does | Costs inference |
| --- | --- | --- |
| [0](#0-back-up-and-use-the-current-code) | Back up, update the code | no |
| [1](#1-settings-in-configjson) | Settings in `config.json` | no |
| [2](#2-nest) | Move each stream into its own folder | no |
| [3](#3-reverify-then-count) | Check each quote and date again | no |
| [4](#4-protect-sidecars-that-you-corrected-by-hand) | Protect sidecars that you edited | no |
| [5](#5-convert-and-transcribe) | Read documents again, transcribe audio | no |
| [6](#6-refresh-each-chat) | Read each chat export again | no |
| [7](#7-re-analyse-what-changed-costs-inference) | Re-analyse what changed | **yes** |
| [8](#8-render-then-rebuild-the-index) | Write the Markdown, rebuild the index | no |
| [9](#9-give-your-old-notes-an-outcome) | Give each old note an outcome | no |
| [10](#10-look-at-what-the-run-found) | Read the reports | no |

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

```bash
make build
```

`make build` also builds the image that `make argos` runs. Without it, `make argos` runs the old code.

`argos` is the only command. The old commands `corpus`, `email-pipeline`, `email-to-disk`, `convert-pdfs`, `summarize-timeline`, and `translate-markdown` are gone. If a shell alias, a cron job, or a script of yours calls one of them, change it to `argos`. The flag `summarize-timeline --keep-unverified` is now `analysis.drop_unverified` in `config.json`.

**From 0.17.0 or older to 0.18.0.** The program was EmailToDisk, its command was `corpus`, and it is Argos now.

- Before `git pull`, stop and remove the former pod and launcher in the checkout: `make stop`, then `make uninstall`. After the update, these targets know only the new name, and the former pod keeps port 8447.
- The former versions do not read an archive correctly after Argos wrote to it. Delete the former launcher and image.
- Rename your variables: `EMAIL_TO_DISK_*` is `ARGOS_*`, `CORPUS_IMPORT_DIR` is `ARGOS_IMPORT_DIR`, and `CORPUS_SERVE_TLS_DIR` is `ARGOS_SERVE_TLS_DIR`. A former name has no effect.
- If you use OrgMe, move the data before you start a new image: [Move the data to the new names](https://github.com/rbe/orgme#move-the-data-to-the-new-names). A program that starts first makes an empty folder under the new name, and the move then stops. Change each stored path of the archive too.
- Update the images of rbe/orgme-login and rbe/orgme-ai first. An older login service stops `make run`, and an older AI service gives Argos no model.
- On the host, the password of the mailbox is in the Keychain under the service `email-to-disk`. Argos asks for it once and stores it under `argos`. Delete the former entry in the Keychain.
- On the host, `argos serve` writes a new certificate in `~/.local/state/argos/tls`. To keep the former one, move the folder `~/.local/state/emailtodisk/tls` there.

If you configure more than one IMAP account, the program ignores `IMAP_PASS` unless `IMAP_USER` names its account. Set `IMAP_USER`. The image cannot read the Keychain, so `make argos` asks for the password.

## 1. Settings in `config.json`

- **`time_zone`:** set it only if the day of the archive is not the day in Berlin.
- **`label`** on an IMAP account: set it only if the folder of the account must not be its address. It cannot be `whatsapp`, `telegram`, `signal`, `messages`, `chat`, `files`, or `web`.
- **`owner_addresses`:** list each address that you send from and that is not the user name of an IMAP account. It is a top-level key, beside `output_dir`, not inside `imap`: `{ "owner_addresses": ["ich@example.test"], "imap": { ... } }`. The obligations use it to tell your replies from the replies of other people.
- **`extraction.asr_model`** and **`extraction.asr_vad_model`:** set them only if you want voice messages transcribed (step 5). The image holds whisper.cpp. `make speech-model` downloads the models. Name them as `hf:ORG/NAME/FILE`, as *Audio in the container* in the README shows.

## 2. Nest

Each IMAP stream is at `<account>/<folder>/`. Chats, files, and web pages are at `whatsapp/`, `telegram/`, `signal/`, `messages/`, `files/`, and `web/`. Each import and `reorganize` refuse to run until `nest` has nothing left to move. If the archive is already nested, `nest` says "Nothing to nest".

```bash
make argos ARGS="nest --dry-run"
```

```bash
make argos ARGS="nest"
```

Read the dry run first. It says why each conversation goes to its folder.

For chats, give `nest` your original WhatsApp and Telegram exports: unzipped, side by side in one folder, at most four folders deep, and Telegram as its HTML export. `nest` matches them by content, never by name.

```bash
make argos ARGS="nest --exports /path/to/exports --dry-run"
```

```bash
make argos ARGS="nest --exports /path/to/exports"
```

- If the dates of a WhatsApp file do not show their order, run it again with `--date-order dmy`, then with `--date-order mdy`.
- If nothing settles the platform of a chat, name it: `--platform "NAME=whatsapp"`. If two conversations share a name, use `"NAME#<id>=telegram"`.
- If the machine stops during `nest`, such as in a power cut, run `nest` again. It finishes the move from `.move-journal.json`. Never delete that file by hand.

Then let `upgrade` rewrite the JSON files of older units. Each web page from an older `import-url` gets the kind `webpage` in `unit_metadata.json`. Each `analysis.json` loses its empty fields, such as payment fields on a statement. No fact changes, and no model runs. Read the dry run first.

```bash
make argos ARGS="upgrade --dry-run"
```

```bash
make argos ARGS="upgrade"
```

## 3. Reverify, then count

`reverify` checks each quote against its source again, and each date of an event against its quote.

```bash
make argos ARGS="reverify"
```

```bash
make argos ARGS="report"
```

In the output of `report`, read how the unverified count changed, and under *Dates* the lines "contradicted by its own quote" and "never checked".

## 4. Protect sidecars that you corrected by hand

Do this step only for a sidecar (`*.pdf.md` and similar) that you edited by hand and that `convert` does not yet know as edited. Without this step, the `--force` of step 5 replaces it. `convert` keeps each sidecar that you edited after it began to record a digest.

```bash
make argos ARGS="convert --mark-edited PATH/TO/sidecar.md"
```

Give the path relative to the archive folder. The image does not see the absolute path of your machine.

## 5. Convert, and transcribe

```bash
make argos ARGS="convert --force --only pdf,odt,fodt,ics,txt,md,html,htm,zip"
```

```bash
make argos ARGS="convert"
```

The first command reads again each kind whose reading changed. It also reads each ZIP again, so that a voice message inside a ZIP is transcribed. The second command converts each file that has no sidecar yet. If `extraction.asr_model` is set (step 1), this includes each voice message and the sound track of each video (`.mp4`, `.mov`).

Before you transcribe the whole archive, try one unit: `make argos ARGS="convert --unit FOLDER-NAME"`.

## 6. Refresh each chat

Run this once for each chat export that you still have:

```bash
make argos ARGS="import-chat --from /path/to/export-folder --refresh"
```

The refresh records which line carried each file of the chat, and the second of each line where the export states it. It changes no body. A unit that gains a file is converted and analysed again.

If the refresh is refused as "a different conversation", preview the re-parse, read the plan, then run it:

```bash
make argos ARGS="import-chat --from /path/to/export-folder --refresh --reparse --dry-run"
```

```bash
make argos ARGS="import-chat --from /path/to/export-folder --refresh --reparse"
```

- If the phone was abroad when you exported, add `--zone Area/City`.
- If one folder holds two WhatsApp exports, the refresh is refused. Move each into a folder named after its conversation.

For a chat whose export is gone, link what the stored bodies allow. Preview, then write:

```bash
make argos ARGS="import-chat --backfill-media-lines --dry-run"
```

```bash
make argos ARGS="import-chat --backfill-media-lines"
```

## 7. Re-analyse what changed: costs inference

Start your model server (Ollama or oMLX) first. The AI service of OrgMe names the model (README.md, Container image).

```bash
make argos ARGS="summarize --redo-changed-prompt --redo-changed-sources" 2>&1 | tee summarize.log
```

The command re-analyses each unit whose prompt changed, and each unit whose extracted text changed in steps 5 and 6. It keeps every other analysis. If nothing changed, it calls no model. It is resumable.

On the machine of the owner, a run over the whole archive takes about 16 hours.

The built-in `llm.num_predict` and `analysis.response_reserve_tokens` are both 8192. Both values are part of the prompt fingerprint of an analysis. Do not change them during a run. If one message fails with `finish_reason='length'`, raise both values together and run again for that message only.

## 8. Render, then rebuild the index

```bash
make argos ARGS="render"
```

```bash
make argos ARGS="index"
```

Run this after step 7. `render` writes each `unit_summary.md` and the timeline from the stored analyses. `index` rebuilds `.index.sqlite3` at version 21. `query` and the browser page refuse an older index with "Rebuild it:  argos index". That is `make argos ARGS="index"`.

Version 21 knows the kind `webpage`, which `upgrade` writes in step 2. Since version 20 the index lists a payment from one attachment once. If several messages carry the same file with the same bytes, `index` keeps the record of the earliest message. It hides the record of each later message as a copy. `query --with-quoted-copies` shows the copies again. The coverage block of `index` counts them in the line `attachment`. If your index has an older version, run `index` again, even when step 7 changed nothing.

Read the coverage block that `index` prints. The line `owner:` names the addresses that it treats as yours. If one is missing, add it to `owner_addresses` (step 1) and run `index` again.

If `index` prints "N unit(s) were analysed by an older prompt", step 7 is not finished. Run step 7 again, then `index`.

## 9. Give your old notes an outcome

A note closes an obligation only when it states how the matter ended: `responded`, `fulfilled`, or `refused`. A note without an outcome closes nothing.

In the browser:

```bash
make argos ARGS="serve"
```

Open the page Notes at `https://127.0.0.1:8447/notes`. It lists each note without an outcome, with the quote and the records that cite the quote. Choose the outcome of each note. The page saves each choice at once in `annotations.json`. When you are done, press "Build the index", so that the timeline and the query show the outcomes.

The page Timeline at `/timeline` also has a choice for the outcome of each note of the selected record.

On the command line, list the obligations, then set the outcome of each note. The `--quote` is the quote of the note as stored:

```bash
make argos ARGS="query --unanswered"
```

```bash
make argos ARGS='annotate UNIT --quote "…" --outcome fulfilled'
```

Then rebuild the index:

```bash
make argos ARGS="index"
```

## 10. Look at what the run found

```bash
make argos ARGS="report"
```

At its end, `report` lists what old imports left: attachment copies, chat files copied from outside their export, and file units that a re-import would add a second time. `report` deletes nothing. You decide what to delete. `convert` and `summarize` read each copy until you delete it.

```bash
make argos ARGS="query --date-check contradicted"
```

```bash
make argos ARGS="dedupe"
```

Without `--apply`, `dedupe` only reports.

```bash
make argos ARGS="query --list"
```

The program refuses a saved question whose dates are not `YYYY`, `YYYY-MM`, or `YYYY-MM-DD`, or whose `--as-of` has a time. Save it again with a date in that form. A saved `text` is read by the current search rules: each word is a prefix, a word can be found inside a longer word, and "ß" equals "ss". So a saved question can find more than before. With a person or a date bound, it can also find fewer, because the words must be in the row of that person and that date.

## Not a step

- **`relate` over the obligations that are *possibly answered*** costs inference. It asks nothing again by itself. Run it only if you want a model to judge those obligations.
- **What this checklist does not repair:**
  - An invoice whose `email.eml` an earlier export overwrote. Its attachments can still be beside it, such as `rechnung_2.pdf`.
  - `scan_N` copies from earlier re-exports. `report` names them (step 10).
  - A unit that a re-import would fork: a file unit whose folder held a hidden folder or two files of one name, and an `import-url` page that linked two documents of one name.
  - A document stored under the name of a sidecar, such as `brief.txt.md` beside `brief.txt`. Rename it by hand if you want its namesake converted.
  - A chat imported from a relative `--from`. Use `nest --exports` or `--platform`, or import it again with the full path.
  - Your existing `relate` verdicts. They stay "unrecorded" for where they were computed.
  - Parts with no name that an earlier export dropped. Only a re-export (`import-imap --full`) brings them back.
