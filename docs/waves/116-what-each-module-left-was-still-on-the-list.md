# What each module left was still on the list

Wave 116: module 7 of the owner's 9 November queue, the small items earlier waves left behind.
Nothing here calls the model; one change ([bug 138](../bugs/extraction.md)) changes what the
model reads. It closes bugs [111](../bugs/config-cli.md) (the 22 August audit's C10) and
[138](../bugs/extraction.md), the `mail_exporter` half of [112](../bugs/config-cli.md) (L9), and
[139](../bugs/export.md) and [140](../bugs/index-and-chat.md), found on the way; it builds
[DECISIONS #37](../DECISIONS.md), the move journal. Part of the development log split described
in [`docs/waves/README.md`](README.md).

---

Waves 99, 102 and 113 each finished with a list of what they had left on purpose, and module 7
was those lists:

- **Moves.** A machine that lost power during `nest` or `reorganize` could leave the 100 `relate`
  verdicts in the owner's `relations.json` keyed to folders that had moved. Redoing them costs
  local inference.
- **The three importers disagreed** on what makes a name reserved: mail compared without case,
  `import-files` and `import-url` exactly. `import-url` also keyed its documents by the copied
  name, `import-files` by the source name.
- **An attachment shaped like a sidecar** (`scan.pdf.md` beside `scan.pdf`) was suspected, from
  reading, of being taken as the PDF's text.
- **What earlier imports left was invisible:** the `scan_N` copies re-exports added, chat files
  from outside their export, and units a re-import would fork.
- **`import-url` had no login.** Feature 37 left it alone; the owner reversed that on 13 November.
- **Small leftovers:**
  - `IMAP_PASS` still answered every account when `IMAP_USER` was unset (C10).
  - `threads` and `duplicates` loaded the IMAP module (L9).
  - Five console scripts had been "kept for one release" since wave 49.
  - An imported `.md` that was not UTF-8 lost its umlauts in silence (bug 138).
  - The index kept its own copy of the rule for what a stage reads.
  - `NOTES.md` and `NOTES.MD` could overwrite each other's translation.
  - `import-chat` stored a relative `--from` that `nest` could not use, and its dry run
    overcounted.
  - `nest --exports` skipped a deep folder or a Telegram JSON export without a word.

## Decided

- **13 November:** #37 (a), a journal of the moves; report what imports before wave 102 left, and
  change nothing; give `import-url` a login.
- **17 November**, by the owner:
  - **The login takes all three forms:** a browser's cookie file, Basic, and a header.
  - **A secret comes from an environment variable if set**, otherwise from a prompt that does not
    echo. It never comes from `config.json`, the URL or the command line.
  - **Bug 138 is fixed (option a)**, not only reported. It lands before module 9, whose full
    re-run covers the changed text.
- **9 November:** C10, an `IMAP_PASS` that `IMAP_USER` does not pin is ignored when there is more
  than one account; the legacy scripts go.

Three choices were made in review without asking:

- **Imports and `relate` refuse while a journal waits.** After a crash whose renames all finished,
  `relate` would otherwise re-ask pairs whose verdicts sit under the old paths.
- **The leftovers report is a section of `report`, not a new command.** It is the command that
  already describes the archive.
- **A "cannot tell" list names ten units in the text;** `--json` carries them all.

## What changed

- **The move journal** (`archive/move_journal.py`, #37).
  - **Before the first rename**, `nest` (sources and mail) and `reorganize` write
    `.move-journal.json` at the archive root: every old → new path, and the platform `nest`
    records. The write is durable: temporary file, fsync (`F_FULLFSYNC` on macOS), rename, fsync
    of the directory.
  - **The file is removed only after a clean finish**, once the renames and the rewritten
    `relations.json` and `reanalyze.json` are durable too. A run stopped by an exception still
    rewrites in its `finally`, but now leaves the journal for the next run to check.
  - **A run that finds a journal finishes it first, from the disk, not the plan.**
    - Old folder gone and new one present: the keys are pointed at the new folder.
    - Old folder present and new one absent: the keys are pointed back.
    - Anything else is left alone.
    - It then records the platform, prunes emptied folders and says what it did. Doing it twice
      changes nothing.
  - **A dry run reports a pending journal and leaves it.** An unreadable journal makes `nest` and
    `reorganize` refuse and name the hand repair.
  - **Imports and `relate` refuse while one exists** (`move_journal.pending_refusal`). The import
    refusal is a `RelocationRefused`, so the workshop's import answers 409 as for any other.
  - Only `relations.json` and `reanalyze.json` hold unit paths at the root. `people.json`,
    `queries.json` and `chat_state.json` hold none, and the index and timeline are rebuilt.
- **`import-url` login** (`acquire/url_login.py`, `import_url.py`, `cli.py`).
  - **Three options, combinable:**
    - `--cookies FILE`: `MozillaCookieJar`, session cookies kept, the file never written. A bad
      file is refused without quoting it.
    - `--user NAME`: Basic, with the password from `IMPORT_URL_PASSWORD`.
    - `--header NAME`: the value from `IMPORT_URL_HEADER_VALUE`.
  - **Missing secrets.** With no variable set, `getpass` asks. With no terminal, the run refuses.
  - **Header names that are refused:**
    - a name with a colon;
    - `Host`, `Content-Length` and the other framing headers;
    - `Proxy-*`;
    - `Cookie` together with `--cookies`, and `Authorization` together with `--user`.
  - **The credential reaches the typed origin only.** It goes as headers urllib does not copy to a
    redirect, and it is put back on a redirect only when the hop before carried it and this hop
    stays on the origin. A redirect from another site back onto the typed one carries nothing.
  - A 401 or 403 on a logged-in request says the login was not accepted. Nothing is stored, and
    nothing is printed but which kinds were sent and to which origin.
- **The importers agree** (`acquire/attachments.clear_of_pipeline_names`).
  - All three compare a reserved name without case.
  - A sidecar-shaped name (a `.md` whose inner suffix `convert` reads) is stored as
    `imported_<name>`.
  - A mail re-export reuses a part an earlier export already wrote under its own name, so no
    unrecorded copy is left beside it.
  - `import-url` keys `document_digests` as `import-files` does, by the name the identity is
    computed from. A name two documents share is keyed by its URL ([bug 139](../bugs/export.md)).
  - A page whose names are all different keeps its identity exactly; a literal value is pinned.
- **The sidecar-shaped name, reproduced.** It did not behave as `DECISIONS.md` said.
  - All three importers recorded the file as a document, so `convert` refused to write the real
    file's text onto it ("Cannot convert brief.txt: its sidecar would be brief.txt.md …"). The
    namesake was never converted.
  - Only a mail folder exported before attachments were recorded took the file as the text.
  - The rule fixes both cases for new imports.
- **What earlier imports left** (`archive/leftovers.py`, a section of `report` and its `--json`).
  - **Copies a `--full` re-export added.** A mail unit's `stem_N.ext` is named when its bytes equal
    `stem.ext` or an earlier `_k`. A file is hashed only when the sizes match.
  - **Chat files copied from outside their export.**
    - WhatsApp: the stored body's `<attached: …>` is checked with the importer's own test, now one
      function, `chat.importer.reference_outside`.
    - Telegram: the reference never reaches the body, so the report says it cannot tell.
  - **File units a re-import would fork:** two files stored under one name, or a source folder that
    still exists and now yields other names. With the source gone, the report says it cannot tell.
  - Nothing is written. A clean archive prints no section.
- **Small items:**
  - **C10** (`secrets.py`): with more than one account and `IMAP_USER` unset, `IMAP_PASS` is
    ignored. The run says so once, without the secret.
  - **L9:**
    - `threads` and `duplicates` import from `acquire/mime.py`, which now also holds
      `attachments_digest` and `folder_attachments_digest`.
    - `cli.py` imports `import-imap`'s exporter when it runs.
    - Importing either module, or the command line, loads no `imaplib`. A subprocess test pins it.
  - **The legacy scripts are gone.** `pyproject.toml` lists `corpus` only. The `main()` functions
    of `analysis/pipeline.py`, `analysis/translator.py` and `convert/driver.py` went with them.
  - **Bug 138:** `analysable_inputs` reads an input `.md` through `text_decoding`, and says once
    per file and run what it did.
  - **One input rule, two parts:**
    - `storage.is_markdown_input` is the rule `_document_role` and `analysable_inputs` now share.
    - `archive/units.recorded_input_names` is the one list of declared inputs, read by the stages,
      `index/build.py` and `index/unit_view.py` ([bug 140](../bugs/index-and-chat.md): the index
      had counted `documents` only).
  - **`translate`** refuses to write over an output whose record names another source still in
    the folder, with or without `--force`.
  - **`import-chat`** stores `--from` resolved. Its dry run says "N unit(s) would be created, M
    segment(s) already in the archive".
  - **`nest --exports`** counts the folders below its depth limit and the Telegram JSON exports it
    does not read, and names them.

Four agents built it, on disjoint files: the importers and the login; the journal and the chat
import; the settings, scripts and input rules; and the report. Two agents edited a file outside
their list that no one else held (`url_login.py` new; `chat_exports.py`, `nest_report.py`), and
said so. One agent stashed its own four files for a second to watch its tests fail against the
old code.

**What I checked by hand:**

- The full suite on the whole tree, after the agents and again after review.
- The login's attach-and-redirect code, read line by line.
- The journal's replay, read.
- Bug 138's reproduction, re-run: it reads "Größe: 12 €, fällig am 3. März" and says cp1252.
- `.venv/bin` holds `corpus` and none of the old names.
- `import email_to_disk.cli` loads no `imaplib`.
- `report` on a scratch copy of the synthetic mailbox with a planted `scan_2.pdf` names it and
  leaves out a `rechnung_2.pdf` with different bytes.

**What review changed:**

- One list of declared inputs, with the strict expected failure that pinned the disagreement
  turned into a passing test.
- The command line's lazy export.
- `report` passing the archive root.
- The shared outside-export test.
- The ten-name cap.
- The journal refusal for imports and `relate`.
- Four test docstrings that still said login and the journal were missing.

## What an archive needs

Nothing to run for this wave alone. [`UPDATING_ARCHIVE.md`](../../UPDATING_ARCHIVE.md) has the
new notes:

- scripts that call an old command name;
- `IMAP_PASS` with several accounts;
- running `nest` again after a power cut;
- the report's leftovers section;
- the non-UTF-8 `.md` that module 9's re-run covers;
- the units this wave makes fork on re-import.

## What it deliberately left alone

- **No real power cut, and no real case-folding disk.** The crash was simulated: an exception
  after k of n renames, and the `finally` stopped too. `fsync` durability, and a move that changes
  only a name's case on APFS or HFS+, were not tested. The owner's APFS/HFS+ run in
  [`DECISIONS.md` → Next](../DECISIONS.md#next) covers both.
- **`nest_mail`'s acquisition-store moves are not journalled.** That store is not keyed by unit
  path.
- **The workshop's Import has no login.** `serve/importing.py` calls `import-url` without one.
- **`unit_metadata.json` does not record that a login was used.** That is a question for the owner,
  not settled here.
- **`--backfill-threading-headers` outlived its script.** It runs only as
  `python -m email_to_disk.acquire.mail_exporter --backfill-threading-headers`. Giving it a
  `corpus` flag or dropping it is for the owner.
- **`summarize-timeline --keep-unverified` has no `corpus` flag.** `analysis.drop_unverified` in
  `config.json` sets it.
- **A UTF-8 `.md` that opens with a byte-order mark** now loses the mark, silently.
- **`storage` still imports `analysis` and `convert` inside functions** (the rest of bug 112). It
  is not queued: there is no behaviour to repair.
- **An existing unit that already holds a sidecar-shaped document** still stops its namesake's
  conversion. `convert` says so, and renaming it is the owner's call.
