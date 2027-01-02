# EmailToDisk

A general-purpose pipeline that exports an IMAP mailbox to disk,
extracts the text of every attachment, and turns the result into verifiable typed
records and a chronological timeline.

**Local by default.** Inference runs on the local model that the AI service of OrgMe
([rbe/orgme-ai](https://github.com/rbe/orgme-ai)) names, and the
provider layer refuses by construction to ask a model that is not on this machine —
the service says which one is — unless this run passed `--remote`.
That flag is not a default and will not stick; a config.json value cannot open
the gate. Every `analysis.json`, relation verdict and translation records where it was
computed, so `report` can answer which of the archive left the machine. The text goes to
the AI service at an address of this machine and nowhere else: env proxies are ignored, no
redirect is followed, and only the certificate of the service is trusted.

## Pipeline

```
import-imap  →  convert  →  summarize  →  render        (translate is opt-in)
```

| stage | what it does | output |
|---|---|---|
| `import-imap` | UID-based incremental IMAP download | `<account>/<folder>/YYYY-MM-DD/<date>_<time>_<subject>_<uid>/` with `email.eml`, `message_body.txt`, `message_body.html`, `unit_metadata.json`, attachments. Every stream gets its own `<account>/<folder>/` from its first export. Older archives keep mail at the root, under `<folder>/` or under `<account>/` until `nest` is run, and use `YYYY-MM/` until `reorganize` is run. The other imports file under `whatsapp/`, `telegram/`, `signal/`, `messages/`, `files/` and `web/` (see below) |
| `convert` | registry-driven text extraction | `<attachment>.<ext>.md` sidecars, `.sidecars.json` per-folder manifest |
| `summarize` | typed fact extraction via a local LLM | `analysis.json` per unit |
| `render` | pure, deterministic rendering — **no LLM calls** | `unit_summary.md`, `timeline/YYYY-MM.md`, `MASTER_TIMELINE.md` |
| `translate` | translate Markdown to another language | `*_<Language>.md` |

(`export_metadata.json` is the former name of `unit_metadata.json`; `email_summary.md` is the
former name of `unit_summary.md`. Both are still read and never written, so an older archive keeps
working. `export` / `import` / `--dir` are aliases kept for one release.)

More commands make **no model calls at all**: `report`,
`reverify`, `threads`, `index`, `query`, `annotate`, `correct`, `refile` and `reorganize`. They
are free to run repeatedly. `reorganize` moves folders — `--dry-run` first.
What costs network, disk or local inference is `import-imap`, `import-url`, `convert`,
`summarize`, `relate`, `translate` and `all`, plus any import with `--process`;
`import-files` and `import-chat` copy their source into the archive; and `budget` makes one
short model call (`--no-measure` skips it). (`export` is an alias of `import-imap` and costs the
same.)

## Quick start

```bash
make setup
```

Create `config.json`. `uv run corpus config` (or `make config`, which
calls it) writes one out with **every** setting at its default, rendered from the
settings defaults themselves so it cannot drift from them — and with no `PASSWORD`
field, because a slot for a secret is what invites one to be typed in plaintext.
The minimum you need to edit:

```json
{
  "IMAP_SERVER": "imap.example.com",
  "USERNAME": "you@example.com",
  "FOLDER": "INBOX",
  "OUTPUT_DIR": "./Mailbox_vN",
  "TARGET_LANGUAGE": "German",
  "llm": {
    "num_ctx": "16k"
  }
}
```

The model is not named here. You choose it in the AI settings (*Container image*, "Summaries in the
container").

INBOX is exported only when you name it in `imap.folders` (legacy `FOLDER` /
`imap.folder` still count as names in that list).
Omitting the key does not assume it. Write the name as the mail client shows
it — umlauts are fine; the IMAP wire form is handled, not configured.
NFC and NFD spellings of the same umlaut are the same mailbox.

Token counts accept the usual shorthand — `"16k"` is 16384, `"256k"` is 262144 —
or a plain integer. The same applies to `--num-ctx 32k` and
`EMAIL_TO_DISK_LLM_NUM_CTX`.

**Which day a message belongs to** is decided by one zone: `time_zone`, a
top-level key in `config.json`, `"Europe/Berlin"` unless you set another IANA name.
It is never the zone of the machine that runs the import, so an archive files the
same way on every laptop. Messages are ordered by the moment they were sent. A mail
keeps its own `Date` offset, and where that differs, the original is shown beside the
archive's time: `2024-03-14 00:30:00 (sent 2024-03-13 23:30:00 +00:00)`. A time
that states no offset, such as a WhatsApp line or a file's date, is read in
`time_zone`. Folders already on disk are not renamed.

Store the password in the macOS Keychain — never in the config file:

```bash
uv run corpus secrets --set
```

Then run the pipeline:

```bash
make corpus ARGS="all"
```

An archive made by an older version needs a few steps to read the way this one writes:
[`UPDATING_ARCHIVE.md`](UPDATING_ARCHIVE.md).

## Commands

```
all           import-imap -> convert -> summarize (translate excluded: it doubles LLM cost)
import-imap   download mail via IMAP                              [expensive]
import-files  take a directory of documents as units
import-chat   take an export of WhatsApp, Telegram, Signal, or Messages (SMS) as units
import-url    copy one https:// page, its images, documents and linked pages as one WARC unit  [expensive]
convert       extract attachments to Markdown (PDF/Office/ODF/.doc/.ics/ZIP/images) [expensive]
summarize     analyze units into analysis.json and build the timeline  [expensive]
translate     translate Markdown exports                          [expensive]

render        rebuild summaries and the timeline from analysis.json and each unit's files (who said what)
report        coverage, verification and event mix over stored analyses
reverify      re-check stored records against their sources, and repair them
threads       reconstruct conversations from the threading headers
index         build the derived SQLite index over the archive
query         ask that index about people, facts, dates, text and who said what (--save / --load)
people        draft or revise people.json (counts, ignore-below; then index)
serve         loopback people queue, list, query, import, redo and corrections (127.0.0.1 only)
annotate      note an off-channel resolution against a quoted span (no LLM; writes annotations.json)
correct       correct, hide or add a record; list or withdraw corrections (no LLM; writes corrections.json)
refile        file an existing unit as knowledge or correspondence (no LLM; then index)
upgrade       rewrite unit_metadata.json and analysis.json of older units to the current form (no LLM; then index)
relate        ask the model whether a record answers an obligation   [expensive]
stats         attachment extraction statistics
budget        do the schema, context, token cap, timeout and machine agree?
diag          write a redacted bundle describing this machine, run and archive
control       pause, resume or stop a long run from another terminal
dedupe        report messages exported twice under different UIDs
reorganize    migrate month-sharded folders to day-sharded, rebuild sqlite and the timeline
nest          one-time move of older mail, chat, files and web units into their own
              trees (alias nest-mail); every import refuses until it has run
config        write a config.json with every setting at its default
secrets       manage the Keychain-stored IMAP password
```

(`export` / `import` / `--dir` are aliases for `import-imap` / `import-files` / `--archive-dir`,
kept for one release so an existing shell history keeps working.)

The first four are the acquisition stage, and they are interchangeable: each
writes the same thing — a tree of *analysis units*, a folder of related documents
plus a `unit_metadata.json` naming its `kind`. Everything after them is identical
whichever one ran.

An import copies only what lies inside the source it was given. `import-files` passes over hidden
files and folders (`.git/`, `.venv/`) and never follows a symlink: it says how many links it left
out, and what a link points at comes in only when copied into the folder. `import-chat` copies an
attachment a chat line names only when it lies inside the export, and counts the ones that point
outside it (an absolute path, a `..`, a link out). An attachment named like a file the pipeline
writes (`analysis.json`, `unit_metadata.json`, in any case), or like a converted text
(`scan.pdf.md`), is stored as `imported_<name>`. `import-url`
fetches the address you typed as asked, a machine on your own network included, but a link on
that page or a redirect that leaves its host is followed only to a public address; the run names
each link it refused. A `user:password@` in the URL is dropped, never sent or stored.

`import-url` is an explicit GET (HTTPS only), never a crawl. It stores the page and what it links
as ONE uncompressed WARC file in the unit folder (`index.warc`), one record per fetched part, in
this order: the page, its images (`<img src>` and `srcset`, any public host), its document links
(any public host), and the HTML pages it links on the typed host, one level deep (links on those
pages are not followed, and neither are their images). A URL that is not HTML is a WARC of one
response. Two options bound a run: `--max-files N` (default 200, the page included) and
`--max-bytes N` (a plain integer, default 524288000, the sum of all bodies). When a limit stops the
run, it prints how many links of each group it did not fetch. `--max-attachments` is gone. The
unit's `documents` lists the WARC, and `warc_parts` counts its pages, images and documents. `--dry-run`
prints each part with its size and URL and writes nothing. Units imported before as separate files
stay as they are.

A page that writes its text with scripts is empty in the server HTML. When Chromium through
Playwright is installed, `import-url` also renders the page in a headless browser and stores the
HTML after the scripts ran as a `resource` record right after the page's response; `convert` reads
that text. What the browser loads on top is stored as further responses and counts in `--max-files`
and `--max-bytes`. `unit_metadata.json` says `"rendered": true` or `false`, and `warc_parts.loaded`
counts those responses. Playwright is optional. To render pages:

```bash
uv sync --extra browser
uv run playwright install chromium
```

Without it, the run stores the server HTML and prints one line that says so. `--no-browser` skips
the render even when it is installed, and `--dry-run` does not render. The browser resolves no host
name itself (`--host-resolver-rules=MAP * ~NOTFOUND`) and has a closed port as its proxy, so every
request of the page goes through the same host rules as a link: a request off the typed site is
fetched only from a public address, a private or local address is refused, a request that is not
`https://` is dropped, service workers are blocked and web sockets are closed. The run prints how
many responses the browser loaded, how many were refused and how many failed.

For a page behind a login, give it one or more of:

- `--cookies FILE`: a `cookies.txt` your browser exported after you logged in. Works for form
  logins, single sign-on and two-factor logins; read, never written.
- `--user NAME`: HTTP Basic login. The password comes from `IMPORT_URL_PASSWORD` if it is set,
  otherwise from a prompt that does not echo.
- `--header NAME`: one header, for example `Authorization` for an API token. Its value comes from
  `IMPORT_URL_HEADER_VALUE` if set, otherwise from a prompt; never from the command line.

The login goes to the site you typed only, on the page, its own links and a redirect that stays
there; a link or redirect to another site gets nothing. It is never stored or printed, and never
read from `config.json` or the URL. A 401 or 403 says the login was not accepted. The unit records
only which kinds of login the run sent, as `"login": ["cookies"]` in its `unit_metadata.json`
(`[]` without one): never a value, a user name or a header's name.

```bash
uv run corpus import-url https://intranet.example/reports/ --cookies ~/Downloads/cookies.txt
```

`corpus report` also lists what imports before
wave 102 left, and changes
nothing: attachment copies an earlier `--full` re-export added (`scan_2.pdf` with the same bytes
as `scan.pdf`; `convert` and `summarize` still read them, deleting is your call), chat files
copied from outside their export, and file units a re-import would add a second time. Where it
cannot decide without the original source, it says so; `report --json` carries every name under
`leftovers`.
`--knowledge` on `import-url` and `import-files` files the unit so `summarize`
skips obligation extraction and does not call the model. Rebuild the index
after. `query --register knowledge` filters those units.
`corpus refile UNIT --register knowledge` files a unit that was imported
without that flag (the workshop unit has **File as knowledge** /
**File as correspondence**). Knowledge rewrites `analysis.json` without a
model so invented events go away; correspondence is queued on Redo.

`--process` on `import-imap`, `import-files`, `import-chat` and `import-url`
runs convert then summarize on **only the units this import wrote**. Without
it, `convert` / `summarize` (and `all` after IMAP) still walk the archive —
they skip completed work, but they still visit every folder. Combine with
`--knowledge` so summarize does not call the model. `--process` with
`--dry-run` is refused. Then `index` if you query.

The six marked `[expensive]` hit IMAP, the network, the filesystem or a model, and
`all` chains three of them. `import-* --process` is expensive in the same way.
The rest make **no LLM calls**, except `budget`, which makes one short call to measure the
machine (`--no-measure` skips it). `render`,
`report`, `reverify`, `threads`, `index`, `query`, `people`, `annotate`, `correct`, `refile` and `upgrade` read what is
already on disk. Of those, `render` rewrites summaries and the timeline, `index`
writes a database of its own (never the mailbox), `people --draft` writes `people.json`
stubs to revise, `serve` writes `people.json` / `queries.json` / `reanalyze.json`
from the workshop (Import, and Convert / Summarize on Redo, cost the same as those commands;
File as knowledge rewrites `unit_metadata.json` and rebuilds the index; Correct, Hide and
Restore write `corrections.json` and rebuild the index),
`query --save` writes `queries.json`, `annotate` writes
`annotations.json` into the unit, `correct` writes `corrections.json` into the unit, and
`refile` writes `register` on that unit, and `upgrade` writes `kind: webpage` on each
page that an older `import-url` recorded as `document` and removes the empty fields from
each older `analysis.json`. `reorganize` and `nest` also make no LLM
calls, but they move unit folders and rebuild derived state — `--dry-run` first.
Every import files its units under a tree of its own, `<source>/<stream>/<YYYY-MM-DD>/<unit>/`,
so the path of a unit says where it came from:

| import | files under |
|---|---|
| `import-imap` | `<account>/<folder>/`, named after the account's `label`, or its username when there is none |
| `import-chat`, WhatsApp | `whatsapp/<conversation>/` |
| `import-chat`, Telegram | `telegram/<chat>/` |
| `import-chat`, Signal | `signal/<chat>/`, one for each chat of the export |
| `import-chat`, Messages of a Mac | `messages/<chat>/`, one for each number, address, or group |
| `import-files --from DIR` | `files/<DIR's name>/` |
| `import-url URL` | `web/<the URL's host>/` (the host you asked for, not the one a redirect ended on) |
| a chat whose platform nothing settles | `chat/<conversation>/`, filed there by `nest` only |

A conversation, directory or host name keeps its letters, digits, `.` and `-` (`Müller` stays
`Müller`, `example.com` stays `example.com`); a `_`, a space or other punctuation becomes `-`, and a
name longer than 60 characters is cut. The seven first-level
names `whatsapp`, `telegram`, `signal`, `messages`, `chat`, `files` and `web` are reserved: an IMAP account whose
directory would be one of them is refused when `config.json` loads, and `label` is the remedy.
Adding or dropping an account or a folder moves nothing. Set `label` before the first export if
you would rather not have your address in every path.

**An archive written before this has units where no tree says what they are**, in dated folders at
the root (and mail at the root, under `<folder>/` or under `<account>/`). `nest` is the one-time
migration (`nest-mail` is its alias):

```bash
uv run corpus nest --dry-run                    # what would move, and why; writes nothing
uv run corpus nest                              # moves it, then rebuilds the index and the timeline
uv run corpus nest --exports ~/Exports          # settle chats from the original exports (see below)
uv run corpus nest --platform "Anna=telegram"   # or "Anna#6399ab02=whatsapp" when two chats share the name
```

It moves mail plus `.acquisition.sqlite3` into `<account>/<folder>/` (from the archive root, from
`<folder>/`, from `<account>/` without a folder level, or from the directory an account had before a
label was added), imported documents into `web/<host>/` when they record the URL they were fetched
from and otherwise into `files/<the directory they were imported from>/` (`files/import/` for a
document imported with `--from .` before `import-files` recorded absolute paths, whose recorded path
has no directory name), and chats into their platform's tree. It rewrites the keys of `relations.json` and `reanalyze.json` to follow the units it
moves. A unit it cannot place with certainty is named, not moved, with what to change.

**Every import refuses until `nest` has nothing left to move**, a dry run included, and so does
`reorganize` (whose `--dry-run` still prints its plan, then says `nest` comes first, and exits 0).
Filing a new burst or page into a tree while its older siblings sit at the root would leave one
source in two places. (`import-chat --backfill-fingerprints` imports nothing and is not refused.)
An import exits 1 and the workshop's Import answers 409 with the same text (the list of trees is
shortened here at `...`; when only chats under `chat/` are waiting, the first line reads `ERROR: corpus
nest has chats to move out of chat/ into their platform's tree.`):

```
ERROR: this archive has not been nested into one tree per source yet.
  Chat, files and web units still sit in dated folders at the archive root; each belongs in its own tree:
    chat/Anna/: 2 unit(s)
    ...
    files/Scans/: 1 unit(s)
    telegram/Tom/: 1 unit(s)
    whatsapp/Emil/: 1 unit(s)
  Every import files into its own tree now; importing before these move would leave one source in two places.
  Refusing to import. Run 'corpus nest --dry-run' to see what would move, then 'corpus nest', then re-run the import.
```

**Which messenger a chat came from** is never guessed from its name, because there can be an Anna on
each. `nest` settles it in four stages, and records `platform` in the units it moves:

1. What the stored units say: a recorded `platform`, Telegram's message ids and stated replies, a
   media file name or a body marker only one app writes. Every piece of evidence must agree.
2. `--exports DIR`: the original exports you still have, unzipped, matched to a conversation by how
   it opens (its fingerprint), never by its name. Nothing under DIR is written and a ZIP is not
   opened. A WhatsApp export whose dates never show day or month first is skipped, and named, until
   you pass `--date-order dmy` or `mdy`.
3. A chat nothing settles, or whose evidence disagrees, goes to `chat/<conversation>/` and claims no
   messenger. No chat is left at the root, except a unit that records no conversation at all: it
   has no conversation directory to go to, so `nest` names it on every run and leaves it where it is.
4. It moves on once settled: `--platform "NAME=whatsapp"` (or `telegram`; `"NAME#<id>=…"` picks one
   of two conversations that share NAME, using the id `nest` printed), or a re-import. `import-chat
   --from <export>` records the platform on every earlier burst of that conversation (metadata only,
   matched by fingerprint). If any of them sit under `chat/` or at the root it writes no new burst and
   says to run `corpus nest` to move them; run it, then import again. An import that finds a burst
   recording the other messenger is refused.

**WhatsApp and Telegram exports under one folder.** Pass the folder that holds them all; they may
sit side by side, in any arrangement of subfolders. Each export is recognised by what it holds, not
by the name of its folder, and matched to its conversation by fingerprint:

```
~/Exports/
  WhatsApp/Anna/_chat.txt             a WhatsApp export: a *_chat.txt, or else the folder's *.txt
                                      (a folder holding two exports is refused; pass one file)
  WhatsApp/Dora/_chat.txt
  Telegram/Anna/messages.html         a Telegram export: a folder holding messages*.html
  Telegram/Familie/messages.html
```

```bash
uv run corpus nest --exports ~/Exports --dry-run   # read the "matched" and "Skipped" lines
uv run corpus nest --exports ~/Exports
```

- **Unzipped.** A ZIP is counted ("N ZIP file(s) under it were not opened") and never opened.
- **Telegram as HTML.** Telegram Desktop's HTML export is read; its JSON export (`result.json`) is
  not. It is counted and named ("N Telegram JSON export(s) are not read"): export the chat again as
  HTML.
- **At most four folders below `--exports`.** `~/Exports/a/b/c/Anna/messages.html` is read;
  `~/Exports/a/b/c/d/Anna/_chat.txt` is not, and the run counts what it did not enter ("N folder(s)
  below the depth limit were not entered"). Point `--exports` at a folder nearer the exports.
- **At most 50,000 entries, media included.** Past that the walk stops and says so; point
  `--exports` at a narrower folder. One folder per run, and runs add up: each `nest` settles what it
  can find and leaves the rest where it is, so you can run it once per folder.
- **`--date-order` is one order for the whole run.** A WhatsApp export whose slash dates never show
  day or month first (no day above 12) is skipped without it, and named. With it, every WhatsApp
  export of the run is read in that order, and one whose dates show the other order
  (`25/03/2024` under `--date-order mdy`) is skipped and named instead. So run `nest` without it
  first, then with `--date-order dmy`, then with `mdy`, each with the same `--exports`: read in the
  wrong order an export's fingerprint matches nothing, so no run moves a chat on a misread date, and
  together they settle every export whatever its phone's order.
- Hidden entries and symlinks are passed over, nothing under the folder is written, and the archive
  is never read as an export even if it lies below it.

An export that matches nothing is counted ("N export(s) matched no conversation waiting for its
platform"): its conversation is settled already, or was never imported. What is still in `chat/`
after that is yours to name with `--platform`.

A power cut during `nest` or `reorganize` is finished by running the same command again. Before
its first move each writes `.move-journal.json` at the archive root, and the next run reads it,
repoints the keys of `relations.json` and `reanalyze.json` to where the folders now are, and says
so ("Finished the rewrite an interrupted nest left …"). Until then imports and `relate` refuse. Do
not delete the journal by hand: it is what knows which keys moved
(wave 116).
Two chats of one name on both messengers are two conversations to `import-chat` since
wave 100.

`import-imap` fetches in UID order, the order the server stored the mail in
that folder, because resuming depends on it. Each message is filed under its
own `Date`, so the log and the day folders can list the same mail in a
different order: a mail dated 9 June can be UID 1 when it reached the folder
first. The UID is the last part of each unit folder's name.

`--remote` on `summarize`, `relate`, `translate`, `budget`, `all`,
and on `import-*` when `--process` will call summarize,
sends correspondence off this machine **for that run only**. It needs two things of yours: the switch
"emailtodisk darf die Cloud-KI nutzen" in the AI settings, and this flag on the command. With the switch on and
no flag, the run stops before it sends anything. It is not stored
and is not a fallback if the local model fails. Scope it (`--archive-dir`, `--only-kind`,
`--only-repair`) rather than pointing it at the whole archive. The pages of `corpus serve` have no such
flag, so Import with summarizing and Redo work with the local AI only.

```bash
make corpus ARGS="summarize --remote --archive-dir ./hard-scans"
make corpus ARGS="relate --remote --limit 50"
```

While a unit is analysed, each model call prints one line when it returns:
`chunk 2/5 · 812 tokens · 19.8 tok/s · 41.2s`. The rate appears only when the
backend reported its generation time, and the line never carries text from a
message. The model does not think first unless `llm.enable_thinking` is `true` in
`config.json`; the switch works the same on Ollama and on oMLX
([`docs/backends.md`](docs/backends.md)). To see what the model actually
returned, add `--show-output` to `summarize`, `all` or `import-* --process`:
after each call it prints the response text, unclipped, and any reasoning the
backend sent separately. That is text from your correspondence on the terminal,
so it is for this run only. `config.json` cannot turn it on, and an import
refuses it without `--process` or with `--knowledge`.

```bash
make corpus ARGS="summarize --force --unit 2024-01-15_0930_a_1001 --show-output"
make corpus ARGS="summarize --explain 1 --unit 2024-01-15_0930_a_1001"   # the model's reasoning about this unit
```

### When a run misbehaves

```bash
make diag                        # or: uv run corpus diag
make diag ARGS="--log path/to/server.log"
```

`diag` writes `.bench/diag/diag-<timestamp>.md`: the machine and its power state,
the five numbers `budget` checks, how much of the archive is analysed, the transcription
engine's facts (the engine names its own; for whisper.cpp whether `whisper-cli` and ffmpeg are found, `whisper-cli`'s version number
(asked with a 5 s time-out, otherwise "unknown"), the speech model's file name and size, voice
activity detection as on, off or model not found; no paths) and — the
part worth having — the local model server's log reduced rather than reproduced.

It finds `~/.omlx/logs/server.log` and `~/.ollama/logs/server.log` on its own;
`--log` reaches a rotated file or a redirect. The two backends log nothing alike,
so each is read on its own terms: Ollama's `tg`/`pp`/`n_past` are per-batch
**samples**, reported as distributions, and a slow run shows up as `tg` falling
while `n_past` climbs toward the context window. oMLX's cache timings are
**cumulative counters** carrying their own operation count, reported per
operation — read as a range they would suggest a ten-second operation where the
truth is seven milliseconds.

It calls no model and runs no stage, so it is safe mid-run. It collapses `$HOME`
and replaces addresses, account numbers and unit names — but redaction is a
filter, not a promise: **read the file before you send it.**

Adding a command means one entry in `cli.COMMANDS` — the argparse subparsers are generated from
that single registry.

```bash
# Re-convert only the PDFs after an extractor improvement, instead of re-running
# OCR over every scan in the archive. A re-extraction that produces byte-identical
# text leaves the sidecar untouched, so only genuinely changed documents move.
# Recovering the sentence a PDF comment was written about is this path too.
uv run corpus convert --force --only pdf

# Concurrency, for a scan-heavy archive only. Measured here: 1.8x faster over
# 8 scanned PDFs at 4 workers, but ~25% SLOWER over text-layer attachments,
# because OCR waits on Tesseract while a text layer is Python competing for the
# GIL. Check the "via OCR" count in `stats` before raising it. Default is 1.
uv run corpus convert --force --only pdf --workers 4

# Audio attachments (voice messages: .opus .ogg .oga .m4a .mp3 .wav .aac .amr .caf
# .flac) and the sound track of a video (.mp4 .mov .m4v .webm
# .mkv .avi; the picture is not read)
# are transcribed on this machine by whisper.cpp, once a model is set - see
# "Transcribing audio" under Requirements. The transcript is note.ogg.md: the words,
# no timestamps. Without a model or the engine each one is a counted failure whose
# reason names what is missing; --retry-failed picks them up afterwards. One inside
# a ZIP needs --force --only zip instead, and one whose earlier transcript was kept
# needs --force --only SUFFIX.
uv run corpus convert --only opus,ogg,m4a
# Another model or engine later: existing transcripts stay until asked for again.
# A transcript you corrected by hand is kept even then (see --discard-edits).
uv run corpus convert --force --only opus,ogg,m4a --asr-model ~/models/ggml-medium.bin

# What no extractor reads (.heic, .xls, winmail.dat, ...) is kept
# and counted by suffix under "No Extractor For Format"; --verbose lists each file.
# An S/MIME signature (.p7s), an icon (.ico) or a Telegram animated sticker (.tgs)
# is no document and is counted on its own line, "Not A Document". A file that was
# read and holds no text or speech (a photo, a blank scan, a silent recording, a
# video with no sound track) is counted under "No Text Found". A plain convert and
# --retry-failed do not read it again; --force (with --only SUFFIX) does.
# Inside a ZIP, its sidecar lists what was not read.
uv run corpus stats --verbose

# ...then re-analyse only the messages whose extracted text actually changed,
# reusing every other stored analysis. The cheap half of the pair above. A source
# is a file the analysis reads; a translation written since does not count.
make corpus ARGS="summarize --redo-changed-sources"

# Re-analyse only the units whose stored analysis already holds a given kind,
# reusing every other analysis untouched. A restriction, not a staleness axis:
# it narrows what --force applies to, so a prompt change aimed at one kind
# costs those units instead of the archive. Blind spot worth knowing: it can
# show a kind turning into something else, never something else turning into it.
make corpus ARGS="summarize --force --only-kind statement"

# One folder only — the same restriction the Redo screen uses. Combine with
# --force to rewrite a sidecar or analysis that is already there. A missing
# folder is a refusal; the rest of the archive is not walked.
uv run corpus convert --force --unit 2024-01-15_0930_a_1001
make corpus ARGS="summarize --force --unit 2024-01-15_0930_a_1001"

# Re-analyse only the quality tail: missing analysis.json, repeated records
# (bug 51), or a 100% verification drop. Missing analyses run without --force;
# the other two need it. Quiet units with zero events are left alone.
make corpus ARGS="summarize --only-repair --force"

# Resume an interrupted --force run: re-analyse only what predates the cutoff.
# Keyed on the analysis's own generated_at, not file mtime.
make corpus ARGS="summarize --force --redo-before 2026-08-11T17:00"

# Re-check every stored record against its source and repair a date's precision.
# No model call, so an existing archive is fixed in seconds.
uv run corpus reverify

# Write a config.json holding every setting at its default (refuses to
# overwrite an existing one without --force).
uv run corpus config
```

**Conversations.** `threads` reads the `Message-ID` / `In-Reply-To` / `References`
headers captured at export time and rebuilds the reply graph — deterministically,
with no inference. It groups threads in a way that survives a subject being
edited, prefixed or translated, reports reply latency, and lists messages nobody
replied to. Real mail is not a clean tree, so a reply whose parent was never
exported is marked *dangling* rather than promoted to a thread root, a message
that cites its own Message-ID is a root rather than a dangling gap, a Message-ID
claimed by two folders names the one that won, and every
edge records which header it came from.

A **Telegram** chat segment is an ordinary node in that same graph. The export
states which message a reply answers, so `import-chat` records it as a fact and
`threads` joins it exactly as it joins a mail header — no inference, and no
change to the module. **WhatsApp** `_chat.txt` flattens a quoted reply into an
ordinary line, so there is nothing to read and nothing is reconstructed. An
archive imported before this has no such edges; `import-chat --refresh` rewrites
the affected bursts in place. A plain re-import never makes a second copy of a
burst: a burst is found by the minute it begins, and one whose messages now read
differently is counted and left for `--refresh`. An archive
imported before fingerprints were introduced should first run
`import-chat --backfill-fingerprints` (metadata only) so each unit can prove which
conversation it is; `--refresh` will also reconstruct that from the body when the
field is still empty, and still refuses a different conversation under the same
name.

**Two chats with one name stay two conversations.** A conversation is named after
its export folder, so a WhatsApp chat "Anna" and a Telegram chat "Anna" (or two
exports unzipped into folders of one name) share a name. Each keeps its own
frozen threshold, and a re-import, `--refresh` included, works on its own units
and says nothing of the other's. Units that record neither a fingerprint nor a
platform cannot be told apart this way, and are still counted against each other.
A `--refresh` of an export never imported is still refused while another
conversation holds its name: import it once without `--refresh`.

**Signal gives all chats in one export.** In Signal, open Settings, Chats, "Export chat
history", and choose the export with media. Signal writes one folder with `main.jsonl` and the
folder `files/`. Put that folder on the machine that runs the import, and import it on the page
Import, or with:

```bash
make corpus ARGS="import-chat --from /path/to/signal-export --dry-run"   # what it would write
make corpus ARGS="import-chat --from /path/to/signal-export"
```

- Each chat becomes a conversation of its own under `signal/`. The notes to yourself are the chat
  `Note to Self`. Two chats with one name become `Anna` and `Anna (2)`.
- Import a newer export at any time: only messages that the archive does not hold are added. A
  stored message is never rewritten. So a message that somebody edited or deleted later, or that
  disappeared, stays as the first import found it, and a contact with a new name stays in the same
  chat. `--refresh` changes nothing here, and `--reparse` is refused.
- Choose the export with media the first time. A photo that the first export did not hold is a line
  `<photo, not included in the export>`, and a later export does not add the file to it.
- The text is the last version of a message, and the time is the time of the first version. A quoted
  reply joins the graph of `threads`.
- A call, a sticker, a poll, a shared contact, a payment, and a deleted message are lines that say
  what they are. Reactions are not imported. Notices of the app, such as a changed timer, are
  counted and not imported.
- The export is not encrypted. Delete it, or keep it in a safe place, after the import.

**SMS and iMessage come from the app Messages of a Mac.** If your iPhone sends its SMS to the
Mac (Text Message Forwarding in the settings of Messages, or Messages in iCloud), the folder
of that app holds them. The import reads a copy of it:

1. If Messages is in iCloud, photos and files can be missing on the Mac. Open the chats whose files
   you need, so that the app loads them. Then quit the app.
2. In Finder, press Shift-Command-G, type `~/Library`, and copy the folder `Messages` in it into the
   folder that you import from.
3. In the app Contacts, select all contacts, and choose File, Export, Export vCard. Save the file
   in the copied folder. Without it, each person has only a phone number as name, and a later import does
   not change a name.
4. Import the copied folder on the page Import, or with:

```bash
make corpus ARGS="import-chat --from /path/to/Messages --dry-run"   # what it would write
make corpus ARGS="import-chat --from /path/to/Messages"
```

Each number, address, or group becomes a conversation under `messages/`. SMS and iMessage with one
number are one conversation. A later copy adds only new messages, as for Signal: a stored message is
never rewritten. A file that the copy does not hold is a line that says so, and a later import does not add
it. The dry run says how many files are missing. Reactions are not imported. Delete the copy after the import, because it holds all your messages.

**Who said it, in a chat.** A forwarded message (`[time] Bob (forwarded from Carol): …`)
is Carol's text, passed on by Bob at that minute. When Carol wrote it, and to whom, are
not stated, so both stay unknown. A voice note, photo or file never borrows the text of
the message before it. When a record's quote belongs to exactly one speaker's message,
continuation lines included, that speaker is its actor, and for a forward it is Carol.
When two speakers wrote the same words, or a person and a system note did, the model's
actor is kept rather than guessed over.

**WhatsApp dates are read once per file.** A dotted or dashed date is day first. For
slash dates the file itself decides: any day above 12 settles the order, and a
file that shows both orders is refused. A file that never shows its order
(`1/3/24` could be either) is refused until you pass it:

```bash
uv run corpus import-chat --from ./export --date-order dmy   # or mdy
```

**Which line carried each file.** An import records, per chat unit, the line that carried each
file (`media_lines` in `unit_metadata.json`), and `index` gives a transcript of a voice note, or an
attachment, to the person who spoke that line.
A unit imported before this gets it on its next `--refresh` with the export. For a WhatsApp unit
whose export is gone, `import-chat --backfill-media-lines` reads it from the stored body instead:
metadata only, no export, no body rewrite, no model. `--dry-run` shows the count and writes nothing.
A Telegram unit's body says only `<voice message>`, so its voice note is linked from the body
(`how: reconstructed`) only where nothing contradicts it: the burst has exactly one such line and
the unit holds exactly one audio file, listed in its documents, named the way Telegram names a
voice note. The report says how many were reconstructed; every other Telegram file is counted as
awaiting the export, and `--refresh` with the export links it. A later `--refresh` whose export no
longer holds the file keeps a reconstructed link and prints `Kept N reconstructed link(s)`, unless
the refresh added, removed or moved a line of that burst: then the link is dropped. A recording
sent as a file (Telegram's `<audio file>`, or anything that is not a voice note by name) is passed
on by the line's speaker, not said by them. The
stamp in the file name (the local time of sending, read on the declared zone's clock) must have
the line's own minute, with no tolerance, and no other speaker may have a line in that minute, or
the file stays unlinked and is counted as awaiting the export
(wave 135).
A `--refresh` drops a stored reconstructed link that now fails either test. Two costs: a reply by
another speaker in the same minute as a voice note costs that note's link, and an export made on
another zone's clock than `time_zone` has every reconstructed link refused; the file is found
again with `import-chat --refresh --from EXPORT`. Whose clock a real export writes is unverified. A file two lines could have
carried stays unlinked.
Where the export gives the second (Telegram always, WhatsApp's iOS form), an import stores each
line's second as `line_seconds` in `unit_metadata.json`, and the reconstruction then decides by the
second (wave 136):
the file name's stamp must equal the line's second, and another line refuses only if its own stored
second is that very second, so a reply in the same minute no longer costs the link (a line that is
only a photo, video, animation or sticker placeholder never refuses; a `(system)` line always can). A
line with no stored second, or a unit with none, is judged by the minute rule above, unchanged;
`--backfill-media-lines` cannot add one, `import-chat --refresh --from EXPORT` does. A stamp one
second off the line's refuses the link. The body still shows the minute only.
The flag is refused with `--refresh`, `--reparse`, `--process`, `--from` and
`--backfill-fingerprints`.

A line inside a message that merely starts with a date (a pasted list of
appointments) is no longer taken for a new message: a header needs `[date, time]`
or `date, time - `.

**A chat imported before these fixes** is corrected with `import-chat --refresh`.
When a fix changed one of the conversation's first eight messages, the refresh is
refused as "a different conversation", because that is what the digest it checks
cannot tell apart. Say which it is with a re-parse, after reading its plan:

```bash
uv run corpus import-chat --from ./export --refresh --reparse --dry-run   # the plan
uv run corpus import-chat --from ./export --refresh --reparse
```

The plan prints both digests and what happens to each burst: unchanged, rewritten in
place, new, or moved aside. Units this parse no longer has, such as a burst the old
parser made of a pasted date line, go into a hidden `.superseded-reparse-…` folder
with their analyses. Nothing is deleted. A re-parse still refuses an export nobody
from the imported conversation speaks in.

A refresh keeps each rewritten burst's analysis, so follow it with
`summarize --redo-changed-sources`. That re-analyses the bursts whose body moved and
analyses any the import wrote new. Then run `render` and `index`, which drop the units
moved aside.

**Times in a chat.** WhatsApp writes no offset, so its times are read on the
archive's clock: `time_zone` in `config.json`, `Europe/Berlin` unless you set another.
For an export made on a phone in another zone, say so for that import:

```bash
uv run corpus import-chat --from ./export --zone America/New_York
```

It is read in New York and written, filed and shown in `time_zone`, like everything
else. `--zone` is not remembered, because it belongs to the export, not the chat.
Telegram states each message's offset, and that offset is used. Signal and Messages
state each time as an instant, so `--zone` changes nothing for them.

```bash
uv run corpus threads              # add --json for the machine-readable form
uv run corpus annotate UNIT --quote "..." --note "Resolved by phone." --on 2024-06-03 --outcome fulfilled
uv run corpus annotate UNIT --quote "..." --outcome refused   # an outcome for a note already written
uv run corpus refile UNIT --register knowledge
uv run corpus index                # so --unanswered sees the note
uv run corpus query --unanswered   # obligations nothing later answers
uv run corpus query --unanswered --grade near_miss --as-of 2024-06-01
uv run corpus query --says-attached          # claimed attachment, nothing recorded
uv run corpus query --unresolved-people      # mention strings that couldn't be resolved, ranked
uv run corpus people --draft                 # write people.json stubs; revise, then index
uv run corpus people --counts                # mention buckets over those stubs (including after index)
uv run corpus people --ignore-below 5        # move unedited low-count stubs to ignore
uv run corpus serve                          # loopback: overview, queue, people, query, timeline, import, redo
uv run corpus query --kind payment --save payments
uv run corpus query --load payments
uv run corpus query --list
```

In the workshop, every page says when `people.json` changed after the index was built (an edit
there, or with `corpus people`) and offers **Rebuild**, so a batch of edits costs one rebuild. Every
people action can be undone with **Undo** (or **U** in the queue) until the next one; it puts the
entry back exactly, and holding a key down repeats nothing. Query's dates take `YYYY`, `YYYY-MM` or
`YYYY-MM-DD`, as `corpus query` does, and anything else is refused rather than read as text. Under
*unanswered* the form has **Grade** and **As of**, and the page prints the same statements as the
command line: people coverage, the uncertain and overdue counts, *possibly answered*, and refusals.

Inside OrgMe, the editor of a person has the part **Person in OrgMe**. It suggests the person of
OrgMe with the same name, and **Link to …** makes the link. You can choose another person or remove
the link. `people.json` keeps only the id of that person, in the key `orgme_person`.

The page **Import** runs the same four imports as the command line, one at a time, as a job in the
server. It shows the step and a progress bar, also after a reload, and **Stop the import** ends it
after the item in work. The same import run again takes what is missing; `corpus convert` and
`corpus summarize` finish the units that the stopped import wrote. Notes, corrections, people and
queries stay open meanwhile. Redo, refile and a second import are refused until it has ended. In the
container image it reads one folder that you name ([Container image](#container-image),
[ADR-2026-12-22-yzx](docs/adr/ADR-2026-12-22-yzx.md)).

**Correcting what the model got wrong.** A record is corrected beside `analysis.json`, in the
unit's `corrections.json`, never in it: every re-summarise rewrites `analysis.json`, and a
correction it erased would be worse than none. `render`, `index`, the workshop and `report` show
the corrections; nothing that writes `analysis.json` reads them. A record is named by what it
cites, the file and the quote:

```bash
uv run corpus correct UNIT --file report.pdf.md --quote "zahlbar bis 15.03.2026" \
    --set date=2026-03-15 --reason "OCR read 03 as 05"
uv run corpus correct UNIT --file message_body.txt --quote "..." --hide --reason "not a request"
uv run corpus correct UNIT --file message_body.txt --quote "..." --set said_by="Clara Klein"
uv run corpus correct UNIT --file message_body.txt --quote "..." --set payment_state=paid
uv run corpus correct UNIT --record gist --set gist="What the message is actually about."
uv run corpus correct UNIT --add --file report.pdf.md --quote "..." \
    --set kind=deadline --set description="..." --set date=2026-04-01
uv run corpus correct UNIT --list          # each correction and what became of it
uv run corpus correct UNIT --withdraw 2    # stays in the file, stamped; stops applying
uv run corpus render && uv run corpus index
uv run corpus query --include-hidden ...   # hidden records are left out by default
uv run corpus query --corrections          # applied, agrees, changed, ambiguous, dangling
```

When two records cite one sentence, `--pick N` chooses. A correction stays applied when a
re-analysis moves its record (`index` lists it to re-check), and is reported when nothing matches
any more. A correction never makes an unsupported record verified, and an added record's quote
must be in the file word for word. The workshop (`corpus serve`) has Correct, Hide and Restore on
each record card.

**Converted text** is corrected in your editor, in the sidecar itself (`report.pdf.md`).
`convert` records a digest of what it wrote and keeps a sidecar whose bytes no longer match, even
under `--force` and the workshop's Redo, and says so. Then `summarize --unit UNIT
--redo-changed-sources` re-analyses the unit from your text. A received text (`message_body.txt`,
a chat, an attachment) is never edited: correct its records instead.

```bash
uv run corpus convert --mark-edited Inbox/2026-03-01_.../report.pdf.md   # edited before digests existed
uv run corpus convert --discard-edits     # replace edited sidecars; yours is kept as a hidden copy
```

`query --unanswered` answers the question the typed records exist for: **which
obligations had nothing come after them.** A deadline, request, commitment or
payment that no later record answers is a row, not a judgement call. Two rules
keep it honest — a finding may not rest on a record whose quote could not be
confirmed (`--grade` defaults to `verified`; lowering it trades precision for
recall), and a thread the archive knows is incomplete produces findings marked
*uncertain* and counted separately rather than dropped or asserted. `--as-of DATE`
additionally marks the ones already past their own date. An answer is
*responded*, *fulfilled* or *refused*, and a refusal is reported in its own
**Refused** section with what refused it, never counted as answered. An
off-channel note (`annotate`, then `index`) closes a matching obligation only
when it says how it ended (`--outcome responded|fulfilled|refused`; its `--on` is
`YYYY`, `YYYY-MM` or `YYYY-MM-DD`). A note without one is shown beside the
obligation, which stays listed, marked *outcome not stated*. `threads` itself stays a
header scan: who replied to whom, with no join to the extracted facts.

**Payments and decisions state which way they went.** A payment records whether the money goes
to or from the message's sender, and whether it is still due or already paid; a decision records
whether it accepts or refuses. Any of them may be *unstated*. A payment a message reports as
already paid closes itself, as fulfilled, and is not listed as unanswered. A payment still due is
marked **you owe** or **owed to you** when your addresses (`owner_addresses`, below) say which side
you are, and unmarked when they cannot. A decision that refuses is reported as a refusal. In
`unit_summary.md` and the timeline the event line says it in brackets, for instance
`(paid, to sender)` or `(refused)`. An archive analysed before this reads every one as unstated
until `summarize --redo-changed-prompt` has run again; `index` says how many units that is.

**The timeline is sharded.** `MASTER_TIMELINE.md` is an index — how many events
each month holds and a link to it — and the events themselves live in
`timeline/YYYY-MM.md`. Shards are keyed on each **event's own date**, not on the
message's, because a message sent in August routinely carries an event dated
March and filing it under August breaks the chronology the timeline exists for.
One message therefore appears in as many months as its events fall in; its own
entry in *Messages* appears once, under the month it was sent. Events with no
readable date get `timeline/undated.md` rather than an invented position, and so
does an event whose own quote states a different date ("am 12.07.2024" dated
`2024-12-07`): it keeps its record and its verdict, and its date is shown marked
`⚠️ contradicts its quote`. Verification checks each event's date against the
dates its quote states (digit dates and German and English month names; a slash
date is never read), and flags only a contradiction. `report` counts them, and the
dates stored before the check, which `corpus reverify` checks with no model call.

All of it is derived: `render` rebuilds every shard with no model calls, and a
shard that no longer has content is removed rather than left behind claiming
events that are gone.

**Citations are links.** In `timeline/YYYY-MM.md` and `unit_summary.md`, a `message:` line
links to `unit_summary.md` inside the unit folder, and `source:` links to the cited document.
Two units sharing a folder name get no link rather than a guessed one.

**Asking the archive questions.** `index` builds `.index.sqlite3` from the tree —
units, documents, events, actors, participants, reply edges, off-channel notes,
who said each record, and FTS5 over
subjects, gists, descriptions and quotes. It is *derived*: delete it and rebuild,
and a schema mistake costs seconds rather than a re-run of local inference. It
only ever reads the mailbox, which is asserted by a test rather than intended.

```bash
uv run corpus index
uv run corpus query --from anna@example.test --text "Rechnung 4711"
uv run corpus query --person "Andrea Müller" --kind payment --since 2021-01 --until 2021-12
uv run corpus query --to bob@example.test --source-kind chat
uv run corpus query --said-by anna@example.test --kind commitment --said-since 2018-06-01
uv run corpus query --group "Seite Vater" --group-role said_by --kind commitment
```

**Searching for words.** `--text` looks in every passage of every source file (a message body, an
attachment, an imported file, a page, a transcript), in each record's description and quote, and in
an analysed unit's subject and gist. It is lexical, not semantic: a hit can be shown and checked.

```bash
uv run corpus query --text Zahlung                         # also finds "Zahlungen"
uv run corpus query --text "Kosten Schule"                 # finds "Kosten der Schule"
uv run corpus query --text '"Kosten der Schule"'           # exactly these words in this order
uv run corpus query --text 1.840,00                        # a number is a phrase of its parts
uv run corpus query --said-by anna@example.test --text Miete --said-since 2021-01
uv run corpus query --text Kündigung --passages 5 --by-relevance
```

- Bare words are ANDed, and each is a **prefix**, inside one row: one passage, or one record's
  description or quote, never half in one place and half in another. A word under three letters is
  matched whole, so `zu` is not every word starting with "zu". `ß` and `ss` are the same.
- A bare word that is three characters or more **once folded** (case, accents and `ß` removed; a
  letter with a combining mark that has no single-character form counts as one) is also looked for
  **inside longer words**, in passages: `Zahlung` finds "Mietzahlung". A bare word that folds to
  fewer than three characters is matched as a whole word, as a short word is, and never widens the
  search. Those passages are listed apart under each unit, after the others,
  headed "inside a longer word:", counted separately in the summary line ("+ N inside a longer
  word"), and marked `inside_a_longer_word` in `--json`, with the count
  `matched_passages_inside_a_longer_word`. A unit found only this way is a match. The same
  `--said-by`, `--said-to`, `--said-since` and `--said-until` rules apply to them. Expect noise
  from other short words, which the second pass finds inside accent-folded words (`ü` is `u`);
  a longer word is the remedy. Common function words, German and English (`der`, `und`, `ich`,
  `the`, `and`; the list is the table `[stop_words]` of `de.toml` and `en.toml` in
  `src/email_to_disk/archive/languages/`), get **no** second pass:
  `der` finds "der", never "fordert". Such a word still has to hold as a word, in the same
  passage, and `query` says which words it did not search inside longer words ("Not searched
  inside longer words, as common function words: der, und (each still has to hold as a word)").
  The note names each such word once and is not said when only records are searched. The list
  (408 forms) is not configurable, and it is not complete: `laut` is left out, as is `fuer` for
  `für`. Only passages are
  searched this way, not a record's description or quote, nor a subject or gist; a short word or a
  phrase in the same query must still hold as a whole word in the same passage, and only the words
  that were searched inside words are highlighted inside words (the short word or phrase is
  highlighted as in the first pass). "Schule" is not found in "Schulkosten" (the
  joining form drops the "e"). `index` builds the table for this (about 13% more disk); an SQLite
  without the trigram tokenizer says so once and searches without it.
- **A word list tells a compound part from a coincidence.** Letters alone cannot: `ende` is inside
  "übersendet" as much as `frist` is inside "Kündigungsfrist". Set `search.word_list` in
  `config.json` to a file of German words and the second pass is sorted into three lists, never
  mixed: the passages where the word is a whole word or a prefix (unchanged); "inside a compound,
  as a part (by the word list)"; and "inside a longer word, by letters only". The last two add up to
  what "inside a longer word" was. A longer word counts as a compound when the list can account for
  all of it: pieces that are list words (of four letters or more, or of three when they are no
  function word), a noun without its final "e" or a verb without "en" (`Lieferplan`, `Wohnzimmer`),
  a linking `s`, `es`, `n`, `en`, `e` or `er`, a prefix such as `ab` or `zu` before a typed word of
  six letters or more (`Nebenkostenabrechnung` for `rechnung`; `Aufwand` is not a part of `wand`),
  an inflection ending (Kündigungsfrist*en*), "ae", "oe",
  "ue" for an umlaut, and the typed word as one piece (`tag` in "Freitag" counts, deliberately). Some
  look-alikes are refused by rule: a participle (`Reisende` is no part of `ende`), a suffix that is
  also a word when it closes the word (`-bar`, `-haft`, `-los`, `-schaft`, so `Milchbar` and
  `sichtbar` are both letters-only), and a few more; five words are refused by hand (`Legende`,
  `Dividende`, `Spende`, `Etage`, `insgesamt`). The by-letters-only passages are **counted and the
  words named**, not dropped: "Inside longer words by letters only, 2553 passage(s): übersendet 2553,
  senden 2, …" (with "and at least N more word(s)" when more than a thousand words were counted);
  add `--letters-only` to list them under each unit, after the compound parts. A unit that matched
  only that way stays in the answer and says so: "found only inside a longer word, by letters:
  übersendet". `--passages N` still caps all the lists together. A word the list does not hold (a
  name, a new compound) stays in the by-letters-only list, so a missing word is a missing label,
  never a missing hit. The rule cannot always tell a compound from a look-alike (it confirms
  `Arbeitsamt` for `samt` and `Sektor` for `tor`, and refuses `Sonntag` for `tag` and `Ausland` for
  `land`); a wrong refusal is the cheaper error.
  `--json` keeps `matched_passages_inside_a_longer_word` as the total and adds
  `matched_passages_inside_a_longer_word_as_a_part`, `…_by_letters_only`,
  `inside_by_letters_only_words`, `inside_by_letters_only_more_words` (and `…_capped`), `word_list`
  (path, SHA-256, word count), `found_only_by_letters` on each unit and `inside_kind` on each
  passage; `--letters-only` is a setting of this run and is not saved by `--save`.
  - **Without a list** (none set, a missing, empty or unusable file, an index whose SQLite cannot
    read its vocabulary) `query` prints what it printed before plus one note naming the reason, only
    when something was found inside a longer word, and every such passage is listed by letters only.
    A value containing `://` is refused without being opened: the list is a local file, never an
    address. Only a regular file of at most 8 MiB, valid UTF-8 (a BOM and `\r\n`, `\r` or `\n` line
    ends are fine), is read; any other bytes, Latin-1 included, give the note "is not UTF-8 text"; a
    directory, a pipe or a device is not opened.
  - **`--synonyms` lists other words that mean the same, apart.** With `--text` and a word list in the
    OpenThesaurus format (one set of synonyms per line, terms divided by `;`), `query --synonyms`
    also searches each typed word's synonyms from that file and shows the passages holding one in a
    list of its own, after the others: "by a synonym, Faktura for rechnung", the synonym highlighted,
    and under a unit found only that way "found only by a synonym: Faktura for rechnung". A synonym
    is found as a whole word or at the start of a longer word (`Date` also finds "Dateinamen"), not
    inside longer words. A passage already in an earlier list is **counted, not repeated**
    ("N more passage(s) holding a synonym are already listed above"): on a normal index `Rechnung`
    already finds "Abrechnung" as a compound part, so the synonym list adds words that share no
    letters with it (`Faktura`, `Kalkulation`). `--passages` caps all lists together. Units found only
    by a synonym come after the units the typed word found, and count in the unit totals.
    The list says what it cannot do, in notes: **no sense is chosen**, so a word in several sets
    gets the synonyms of all of them ("is in 10 synonym sets, and no sense is chosen"); a stop word,
    a phrase, a term with a digit or a word of fewer than three letters gets none, each with its
    reason; multi-word and hyphenated terms are left out and counted; at most 25 synonyms per typed
    word are searched, in the file's order, and a cut says "the bound of 25 synonyms per word left out
    N" and names them; **a synonym with an accent or umlaut is left out and named only when
    searching it would find another word**: the index folds accents, so it is left out when the list
    also holds a term that folds the same ("Zählung (searched as zahlung; the list also spells
    Zahlung)") or when this archive holds a word of another spelling under that fold ("this archive
    holds Kalkulationsblatt" for Kalkül); the archive is read through the passages that hold the word,
    at most 2,000 per word and 20,000 per run, and a word not read to the end is left out with "its
    spelling in this archive was not checked to the end", never guessed. Other accented synonyms are
    searched as any other. A typed word with an accent gets a warning under the same rules
    ("zählung is searched as zahlung ... the list also spells Zahlung, so a hit may be that word"),
    never a removal; two typed words that are each other's synonyms are named. Synonyms are found in passages only,
    not in a record's description, subject or gist. A list without sets (one word per line) or none
    at all gives one note and no synonym. The synonyms come only from the local file: no network, no
    model, and without the flag the output is what it was. The flag is a setting of this run and is
    not saved by `--save`; the workshop does not take it. `--json` adds, only with the flag,
    `matched_passages_by_synonym`, `matched_passages_by_synonym_listed_above`, a `synonyms` object
    (`searched`, `word_list`, `bound`, per word the reason, set count, synonyms used with passage
    counts, those left out, `ambiguous` with `ambiguous_why`, `searched_as`, `same_fold_as`,
    `same_fold_where`, plus `passage_copies_hidden` and the pairs),
    `found_only_by_synonym` on each unit and `synonyms` on each synonym passage. A synonym that is
    no synonym of the sense you meant is still listed, with its name: read the heading.
  - **`--forms` lists other forms of the same word, apart.** With `--text` and a word forms file
    (`search.word_forms`, below), `query --forms` also searches the other forms of each typed word
    (`zahlen` finds a passage holding only "zahlte" and one holding only "gezahlt") and its lemma
    (typed `gezahlt` finds "zahlen" and "zahlte"). The file has one `lemma<TAB>form` pair per line,
    further columns ignored (the UniMorph shape `lemma form features`; a BOM and CRLF are fine; a
    line without a tab, with an empty field or with a space or hyphen in a field is skipped, and
    the skips are counted in a note only if nothing usable remains). The typed word is folded as
    the index folds it and looked up both as a lemma and as a form; every form of every lemma it
    belongs to is searched **as a whole word**, never inside a longer one ("bezahlte" does not hold
    "zahlte"). Those passages are a list of their own, after the others: "by another form: zahlte
    (zahlen)" ("by another form: zahlen (the lemma)" for a lemma), the form highlighted, and under
    a unit found only that way "found only by another form: zahlte (zahlen)". They are **never in
    the first list and never counted as a hit for the typed word**; a passage already in the list of
    words found inside longer words is counted there, not repeated. **A form with several lemmas expands to all of them** and each
    is named ("leitet (leiten, geleiten)"); no lemma is chosen. A form that starts with the typed
    word, or a function word, is not searched again; at most 40 forms per typed word are searched,
    in the file's order, and a cut says "the bound of 40 forms per word left out N". **A form is
    left out and named only when its spelling really collides**, as for synonyms: the index folds
    umlauts, so a form with an accent is left out when the file also spells a term with that fold
    ("zählte (searched as zahlte; the file also spells zahlte)"), and any form with an accent or a
    twin in the file, or none, is left out when this archive holds another spelling under that fold ("trägt
    (searched as tragt; this archive holds tragt)"; the archive is read only for a form another spelling
    could fold onto, that is one with an accent or holding a, o, u or ss, since the file may not know the
    twin; a form like "gingen" is searched without a scan and spends no reading budget); a typed word with
    an accent, or with `ß`, is that spelling only (`zählte` is a form of `zählen`; `Straße` is not given the
    family of the lemma `Strass`, whose form is `Strasse`) and a note says it is searched as its fold when the file or the archive holds another spelling of that fold, or the scan could not finish (a word typed with `ß` takes forms only from the lines that write its own lemma spelling, not from lines stated only under the `ss` twin, also when the word has an umlaut or accent, as `grüßen` does, and a capital `ẞ` counts as `ß`); a plain typed word stands for its fold, and a lemma reached only through that fold is named as
    such ("the index's fold of zahlen also reaches the lemma zählen"), never as one the word is listed
    under (ß and ss are treated like the diacritic fold here: `strasse` is not said to be a lemma of
    `Straße`, nor a form of a lemma the file lists only under its ß twin). Each form is named by the spelling its own line writes, with the lemma spelling written on that
    line, so `Zahlen` (the noun) and `zahlen` (the verb) are named apart and looked up as one. The index also
    folds case, so a form the file also spells with another case (`stand`, a form of `stehen`, beside the
    noun `Stand`) is left out and named ("stand (searched as stand; the file also spells Stand)"): it would
    find the noun. A unit found by both a synonym and another form says "found only by a synonym and by
    another form" once. A form whose spelling in the archive could not be read
    to the end (held in more than 2000 passages, or the run's reading budget of 20000 passages spent) is
    left out in a group of its own with that reason, never guessed. It
    works beside `--synonyms` and `--letters-only` without either changing the other's list (a
    passage holding a synonym and a form is in both lists; the summary says how many are in both and
    the honesty counts count it once). The flag is per run, not saved by
    `--save`, and not taken by the workshop. `--json` adds, only with the flag,
    `matched_passages_by_form`, `matched_passages_by_form_listed_above`,
    `matched_passages_in_synonym_and_form_lists` (with `--synonyms` too, and only when it is not zero), a `forms` object
    (`searched`, `word_forms` with path, digest, pairs and lemmas, `bound`, per word the lemmas,
    `lemmas_by_fold`, the forms used with passage counts, those left out by the bound, `ambiguous` with
    `ambiguous_why`, `unchecked` with `unchecked_why`, `in_archive` (the number of other forms of the file
    the archive holds, whether they were searched or left out: a collision, an unchecked form) and `searched`
    (how many of them were searched), and for an accented typed word `searched_as`,
    `same_fold_as` and `same_fold_where`, plus `passage_copies_hidden` and the pairs), `found_only_by_form` on each unit and `forms` on each
    form passage. Derivation (Zahlung from zahlen) is not done.
  - **Where to get a list.** The project ships none and fetches none. The OpenThesaurus download
    (openthesaurus.de, "about/download") is the format it was written for, and a plain text file with
    one word per line works as well. **Its licence is yours to read for your use**: the file's own
    notice is the LGPL 2.1 and its `LICENSE.txt` offers the LGPL 2.1 or CC BY-SA 4.0; this project
    gives no legal reading of either.
  - **Limits.** Nothing leaves the machine and no index change is needed: the list is read when
    `query` runs, so a command-line `query` with a list pays the load (a fraction of a second for the
    OpenThesaurus file) on every run. The workshop (`corpus serve`) uses the same configured list.
    Searching an inflected word (`zahlungen`) is not confirmed, because the typed word itself must be
    in the list. Whether this separates well on your archive has not been measured: the project's
    only numbers are from a template-generated one and three hand-labelled pair fixtures (precision
    0.98, 0.91 and 0.92, recall 0.91, 0.85 and 0.90), and an independent check of the cold-load time
    found a median 0.307 s added, just over the feature page's proposed 0.3 s. Named limits: rare
    short list words are accepted as pieces (`Sektor`), a word with two readings (`Arbeitsamt` for
    `samt`) is accepted, and
    suffix words (`Weinbar`) and short compounds after a prefix (`Ausland`) are letters only.
- `"Quoted words"` are an exact phrase, with no prefix. A token with a digit or punctuation
  (`1.840,00`, `4711/23`) is a phrase of its parts. `AND`, `OR`, `NOT` and `NEAR` are ordinary words
  here, not operators. Stemming is not done: "Haus" does not find "Häuser".
- With `--said-by`, `--said-to`, `--said-since` or `--said-until`, the row that holds the words
  must itself satisfy them: `--said-by anna --text Miete` is Anna saying Miete, not Miete in a unit
  Anna also spoke in. A passage is judged by its own speaker, addressees and time; a unit's subject
  or gist has none, so it selects nothing then. A chat line that names no addressee counts as said
  to the rest of its conversation. A PDF someone forwarded is not that person's words.
- `--about` asks about records only, and `--kind`, `--since`, `--until`, `--date-check`,
  `--verified-only` and `--unanswered` too: a passage hit does not satisfy them alone, and a note
  says so. With one of those **and** a person or said-at filter, one record must satisfy everything:
  passages are not searched, and a note says so. So a passage of Anna's holding the word, next to a
  record of hers that does not hold it, is not found then. `--since` and `--until` are the date a
  record is about; `--said-since` and `--said-until` are when it was said, for a passage as well.
  A passage holding the text with no known said time cannot match those two; it is counted in a
  note, not dropped silently.
- The words are read in NFC, and control and invisible format characters (a soft hyphen, a
  zero-width space) and lone surrogates (what an invalid byte in the argument becomes) in them are
  dropped. A term of any length is accepted.
- Without FTS5 the words are matched inside words too, so that run may find more than one with
  FTS5, never less.
- Under each unit, up to `--passages N` matching passages are shown **in total** (default 3, `0`
  none), in file order, each with who said it and a snippet around the hit; those inside a longer
  word come after the others while room remains, so a unit with N first-pass passages shows none
  of them (the counts in the summary line and in `--json` stay complete). `--by-relevance` lists
  units by their best passage instead of newest first; a unit matched only through a record, or
  only inside a longer word, follows, newest first. Both are settings of this run and are not saved by `--save`. Without `--text`,
  `--by-relevance` is ignored and says so.
- A quoted copy of a message that is itself in the archive is left out, and counted, for records
  and passages alike; `--with-quoted-copies` lists it.
- A saved question's `text` is read by these rules when it is loaded (see
  [`UPDATING_ARCHIVE.md`](UPDATING_ARCHIVE.md)).

**Who said it, to whom, about whom, and when.** `--person`, `--from` and `--to` select whole
*units*, so `--person Anna --kind commitment` also lists the owner's own commitment on a message
to Anna. `--said-by`, `--said-to` and `--about` select *records*. `index` cuts every file a
record cites into stretches with one writer, one set of addressees and one time (a mail's own
text, each block of quoted history under its own author, a forwarded message, a chat message, a
letter read by its salutation, closing and date line, a web page read by its metadata) and files
the record under the stretch its quote lies in. No model is called and nothing is re-analysed.

- A reply's quoted history is its original author's, never the replier's. When that original
  message is in the archive, the quoted copy is hidden and counted; `--with-quoted-copies` shows it.
- An attachment that several messages carry with the same bytes, such as one invoice sent twice, is
  one source. `index` keeps the record of the earliest message and hides the same statement of the
  same kind in each later message as a copy (`index` version 20). `--with-quoted-copies` shows it.
  Two different files that share a sentence stay two records.
- `--said-since` and `--said-until` filter on when the record was said, in `time_zone`: by its
  day, or to the second where the source stated one (a chat line whose export gives seconds, after
  `import-chat --refresh --from EXPORT`; `index` version 18,
  wave 139). A bound may be a
  year, a month, a day or a time (`2024-03-12T14:41:30`, `T` or a space, seconds and minutes
  optional). A time that states only its minute or day is kept by any bound that falls in that
  minute or day, so a bound finer than a time's precision never drops it. `query` prints the second
  where it is known. A record nothing dates cannot match, and is counted.
- Every role filter says how many records in scope it could not judge, and why. Every hit says
  how each party was known: `headers`, `forwarded`, `quoted-header`, `letter`, `page`,
  `named-in-text`, `conversation` or `unknown`.
- `index` prints a coverage block: how many records it located and how, how many speakers and
  addressees are known and by what, how many `about` people it found, how many quoted copies it
  hid, and how many records of mail with no plain-text part lie in quoted history. Counts only, no
  name. It also counts the passages (every sentence of every source file, found by `--text`):
  by kind of file, how many have a known speaker, how many quoted copies are hidden, how many
  come from OCR or a transcript, and how many files could not be cut.
- An index built before this is refused by `query` until `corpus index` rebuilds it: `query`
  refuses any index of another `INDEX_VERSION` ([`docs/artifacts.md`](docs/artifacts.md) gives
  the current one).

**`render` and the workshop say it too.** A record in `unit_summary.md` and in the timeline shards
is one bullet with one labelled line for each fact. `said by:` gives the author, `signed by:` the
signer of an "i.A." letter, `said to:` the addressees, and `said at:` when, each with how it was
known; `passed on by:` and `read from:` (quoted history, a forwarded message) follow where they
apply, and an author nobody can name is `unknown` with the reason. A web page is said to "the
public". In `unit_summary.md` the section "Who said it" states once what two or more records
share, and only a record that differs has its own lines.
Names are as the source states them: `render` has no person model, so it resolves none. It works
the lines out from the unit's own files with the functions `index` uses, so it needs no index and
no model, and a unit whose files cannot be read or cut is rendered without them and counted.
`summarize` writes them into each `unit_summary.md` as it goes, but its end-of-run timeline
does not carry them: `render`, the last step of the run order, gives the shards theirs.

`corpus serve` shows the same from the index. Query has **Said by**, **Said to** and **About**
(several names, separated by `;`), **Said since** and **Said until**, and **show quoted copies**. The date fields **Records dated since** and **Records dated until** bound the date a record is about. With a text, each hit shows its first matching passage with its file and who said it.
Each record carries one line saying who said it, to whom, about whom and when, each with how it
was known, and the role denominators and the number of hidden quoted copies sit above the hits.
The timeline's record cards and an open unit's events carry the line too. A quoted copy stays on
the timeline, marked "quoted copy of …", so month counts and centering do not move. The timeline
still orders by the date a record is about, not by when it was said, and the workshop does not
show action items.

`query` **opens no socket**. Most of what people ask a corpus is a structured join,
not a search, so a command answers it without a server. `corpus serve` is the
loopback UI over the same index and the same files; it refuses any non-loopback
bind. Files it shows carry a Content-Security-Policy, and HTML is served without
its `<link>` and `<meta http-equiv>` tags, so previewing a mail loads nothing
remote and tells no sender it was opened; an HTML or SVG attachment opened in its own
tab runs no script. A message cut at 8,000 characters says so and links to the
full text. Query opens onto the shelf — Documents, Records and Knowledge are the
same filters, not a second catalogue. Timeline centers on one record by
event date; other months are counts. The centered record can take an
off-channel note against its quote. Filters intersect, so each term narrows.

Person queries go through a resolution layer that is built out of refusals. An
address is an anchor; in a chat, a display name is an anchor inside its conversation
— the export stated who spoke, the same way a header does. A name resolves only
on a *unique* exact match; nothing is matched fuzzily, so "Mueller" is never
silently taken to mean "A. Mueller". A name two people answer to returns both and
says so. Everything else stays an unresolved mention — a visible, counted row —
and every person query prints how much of the corpus it could not reach, because
an incomplete answer that does not admit it is worse than none. `people.json`
at the archive root is the merge path — `corpus people --draft` writes stubs from
unresolved mentions; you revise aliases, then `index`. Deleting the file does
not undo that index. `corpus serve` is a loopback people queue over that file.
The one thing a rebuild reads back instead of regenerating.

Unverified records are shown and marked (`~`) rather than hidden. That is a
search reporting what is present. `query --unanswered` is the opposite kind of
claim — what is *missing*, where an unconfirmed quote can invent a silence — so
it defaults to verified records only. `--verified-only` is the presence-search
flag; it narrows records, and keeps a unit that holds none (a knowledge unit, a
text hit), labelled `no records`. `--grade` lowers the unanswered floor. A
partial date is overdue only once its period is over: `2024-07` from 1 August.

`--since`/`--until` compare a record's own date when it is ISO and its quote does
not contradict it; a note counts the records that therefore count as undated. A
unit with no record at all is found by its send date and labelled so.
`--date-check confirmed|contradicted|absent|unchecked` selects records by that
check. In the workshop's timeline a year-only record is a `2024 · month unknown`
group, and a month cut at 80 records gives the `corpus query` that lists the rest.

`query --says-attached` reports units where the body or subject claims an
attachment (`im Anhang`, `attached`, and similar) but acquisition recorded an
empty list. Units from chat and `import-files` have no recorded list and are
counted in a separate denominator note, not in the finding.

`query --unresolved-people` lists the mention strings whose resolution is unknown
or ambiguous, grouped by string and ordered by count. `corpus people --draft`
writes those unknowns as stubs in `people.json` (ambiguous names go to `review`,
not into people). `people --counts` shows mention buckets, including stubs this
index already resolved; `--ignore-below N` moves unedited low-count stubs to
`ignore`. Deleting `people.json` does not reset the index — rebuild, then draft
again. `corpus serve` is the loopback workshop over the same file, and a QuerySpec
form over `queries.json`. `/list` is everyone in the file, and an editor: notes,
identities you can take off, status, and merge into this person. Merge sits next to the
name; a stub or review on List folds into the kept person. The List editor does not
show correspondence — that is Query. After a write the queue
continues on the next card. Query pages every hit, opens the unit, and picks a person from
the same searchable list rather than a typed spelling. A card that is scrambled
OCR, not a person, goes on Redo (`reanalyze.json`): Convert and Summarize run
on that folder only (`convert --unit` / `summarize --unit --force`). Place,
Role, Organisation and Building move a spelling into `topics` so
`query --person Kindergarten` lists the messages that mention it and the
people on those messages. The workshop is a sidebar and two columns: merge
opens below the person card. Query hits are a title and a blurb; the original
message, attachments and analysis open in a modal that grows with the
letter, up to 90% of the viewport. Kinds, sources, topic buttons and
statuses come from `GET /api/lookups`, not a second list in the page.
The queue's
first cards are often ambiguous names:
Keep with an address attaches that spelling to one mailbox; "these are two
different people" writes `distinct` so a later `--draft --add` does not
re-offer. `query --save NAME` keeps the
current filters in `queries.json`; `--load NAME` asks them again. Rebuild with
`index` after editing people.json.

**Dates carry a time when the text names one.** `DatePrecision` runs
`minute | day | month | year | unknown`, and a time is recorded only when the
text states one — a day named without a time never becomes 00:00. Chat is why:
a burst is minutes long, and rounding every fact in it to a date made an
afternoon's messages simultaneous.

**Which records answered which.** `index` links every obligation — a request,
commitment, deadline or payment — to what came after it, in two tiers that cost
nothing: a reply edge from the threading headers or a chat export, and, only for what that leaves
undecided, a structural heuristic (a shared resolved person, complementary
kinds, a bounded window opening when the obligation was written). The second
tier *generates candidates and does not decide them*: a candidate closes
nothing, and `query --unanswered` lists its obligation as *possibly answered*
with the candidate beside it. A reply that only reports something done
("haben wir Ihnen heute zugesandt", an `other` or a `statement`) is also a
candidate for the request it replies to, never an answer by itself. Neither tier
pairs a record with one its own speaker said. On mail every message shares one person, the archive's owner, so
tier 2 does not count the owner as a shared person: every IMAP account username
that is an address, plus any listed in `config.json`:

```json
{ "owner_addresses": ["ich@example.test", "alt@example.test"] }
```

`index` prints an `owner:` line saying whom it dropped, or that it knew no one.

`relate` is the third tier and the only part that costs model calls: it asks the
local model whether a candidate really answers its obligation.

```bash
make corpus ARGS="relate --limit 50"   # resumable; decided pairs are never re-asked
uv run corpus index               # applies the verdicts
uv run corpus query --unanswered
```

Unsure is a no — anything that is not an explicit yes is recorded as a
rejection, so a malformed answer cannot close an obligation. A yes says how the
record answered: responded, fulfilled or refused. A verdict stored before that
field takes it from the kind (a payment fulfils, anything else responded).

Worth knowing before spending inference on it: on the owner's archive `relate`
confirmed **none** of 260 candidate pairs, and a fixture with a known correct
verdict shows the adjudicator *does* say yes when an answer is genuinely there.
So the candidates, not the judge, are what need work — see
feature 17. A rejected
candidate is kept as a row rather than deleted, and the obligation it had closed
goes back on the `--unanswered` list, because "we asked and the answer was no"
is worth more than the absence of a row. Verdicts live in `relations.json` and
are read back by every later `index` rather than regenerated. Keys are
`<unit path>#<ordinal>` plus each record's kind and quote, so a re-summarise
cannot silently close a different obligation.

## Design notes

**Incremental export.** Fetching is by UID, not sequence number, so folder names
stay meaningful across runs and a re-run downloads only what is new. State lives in
`.acquisition.sqlite3` (guarded by `UIDVALIDITY`) — one `INSERT` per message in a
single transaction, so a crash between the UID and its identity cannot produce half a
record. A leftover `export_state.json` from an older archive is still read as a
fallback, never written.

**An export cannot change the mailbox.** Each folder is opened read-only
(`EXAMINE`), messages are fetched with `BODY.PEEK[]`, and the session ends with
`LOGOUT`, never `CLOSE`, which on a read-write mailbox permanently deletes every
message flagged `\Deleted`. A message that cannot be written (a file name the disk
refuses, a header the parser cannot read) prints one `Failed UID …` line, is
recorded as failed and retried on the next run, and the export carries on.
Attachment names are capped at 255 bytes, keeping their extension.

**Extraction is a registry.** PDF (MarkItDown with a Tesseract OCR fallback for
scanned documents, and for scanned pages bound into a PDF that otherwise has a
text layer — those are appended under `<!-- Page N (OCR) -->`, and a page OCR could
not read is marked in the sidecar rather than dropped; an amount that a PDF underlines
with underscore characters is read as `1.299,50`, not `1_._2_9_9_,_5_0_`), Word, Excel, PowerPoint,
OpenDocument, HTML, CSV, plain text, and images. An archive converted earlier picks up those
pages and amounts with `convert --force --only pdf`, then `summarize --redo-changed-sources`.
Adding a format is one `register(...)` call. Sidecars *append* `.md`
(`report.pdf` → `report.pdf.md`) so two attachments sharing a stem cannot collide,
and pipeline outputs are excluded from discovery by construction.

Three more are read with the standard library alone, nothing to install
(wave 93):

- **`.doc`**: Word 97–2003 with its tables, footnotes, comments, headers and link
  addresses, and the body of Word 6.0/95. A `.doc` is read by what it contains, so
  the RTF, HTML page or renamed `.docx` many programs send under that name is read
  too. A password-protected one is refused by name.
- **`.ics`**: invitations, replies and cancellations, with who, where and when. Times
  are shown on the archive's `time_zone` clock, with the sender's own clock beside them
  where it differs; Outlook's Windows zone names are kept as written.
- **`.zip`**: each file inside goes to the converter for its type (a PDF inside gets the
  same OCR fallback), and their text becomes **one** sidecar for the ZIP. Nothing is
  unpacked into the message folder. A file inside that cannot be read is listed in the
  sidecar under "Not read" and named on the console; bounded against ZIP bombs. Its
  console line says how many files inside needed OCR: `Converted (OCR in 2 of 5 files)`.
- **`.warc`**: a web page kept as one WARC file (needs the `warcio` package, installed with
  the project). The page comes first, read as it looked after its scripts ran when the WARC
  holds that copy, then the pages and documents it links, as **one** sidecar. Images stay
  in the WARC and are counted, not read. A part that cannot be read is listed under "Not read".

**A path on screen is a path from `--archive-dir`.** Every command names a file or a
unit by where it sits in the archive, e.g.
`work/INBOX/2018-12-12/2018-12-12_0110_Welcome_38/video.jpg`: `/`-separated, never
absolute (your home directory stays out of a pasted log), never shortened, and for an
IMAP stream relative to the archive rather than to the stream. A path outside the
archive (an import source, `config.json`) is printed as given. What is stored in the
archive was already relative and is unchanged.

`convert` prints a file's line when the file is done:

```
 Converted (Direct): work/INBOX/2018-12-12/2018-12-12_0110_Welcome_38/notiz.txt -> notiz.txt.md
```

OCR is announced before it starts, naming the file once, and the file's result is a
continuation under that header:

```
🔍 Running OCR on image: work/INBOX/2018-12-12/2018-12-12_0110_Welcome_38/video.jpg...
   👍 Converted (OCR) to video.jpg.md
```

When nothing could be read, the second line is
`   ❌ OCR executed but no readable text was detected`. With `--workers` above 1 another
file's lines can come between the two, so a failure under a header also names its file
(`   ❌ video.jpg: …`). A file inside a ZIP is named through the ZIP
(`…/Unterlagen.zip/Scan.pdf`). One still being read after 20 seconds says so
(`Still reading: work/INBOX/…/scan.pdf (40 s so far)`), and its line then ends with how
long it took, so a long OCR is never mistaken for a hang on the file printed before it.
`convert --verbose` and `stats --verbose` list what failed under
`FAILED / UNCONVERTED ATTACHMENTS:`, by the same paths.

A file that makes a program hang costs that file and not the run. `convert` ends Tesseract and
Poppler after 5 minutes on one page, ffmpeg after 5 minutes plus 6 seconds for each minute of
`asr_max_minutes`, and whisper-cli after 10 minutes plus five times the length of the recording.
The file is then counted as failed, with that reason. In a PDF that also has a text layer, the page is
marked as not read instead, and after three such pages the rest is not tried. The files in a ZIP are
treated as such pages are, each kind of file by itself. Any other error of one
file is counted in the same way, and the run goes on. Ctrl-C ends the run and keeps the record of
every finished file; the same command continues. `import-files`, `import-chat`, `summarize`,
`render` and `reverify` also go on after an item that fails, name it, and count it in their last lines.
`summarize` ends early only when the archive cannot store three analyses in a row.

An archive converted before these existed picks them up with a plain `convert` (they
have no sidecar yet, so nothing else is re-extracted), then `summarize
--redo-changed-sources`.

**Concurrency is per-stage, and only where it pays.** `convert --workers N`
converts attachments in parallel; nothing else does. Measured on 8 scanned PDFs:
27.1s → 14.7s at 4 workers. Measured on 19 text-layer attachments: 8.3s → 10.3s,
i.e. *slower*. OCR waits inside Tesseract and Poppler as subprocesses, so threads
overlap; a text-layer extraction is MarkItDown running Python, where extra
threads only contend for the GIL. Hence the default of 1 and the advice to check
the "via OCR" count in `stats` first. Analysis is excluded on purpose: a local
model serialises generation anyway, and a second slot's KV cache buys swapping
rather than throughput on a 16 GB machine.

**Output is bounded, in the schema and in tokens.** The extraction schema caps
its arrays (`maxItems`), and `llm.num_predict` caps the token budget under that.
Both exist because constrained decoding bounds the *shape* of a response but not
its length: a model that starts repeating itself will otherwise generate until
the token budget truncates the JSON, discarding the chunk after paying for it in
full. A response that stops at the budget is refused outright rather than
retried under a looser format, because the prompt and model are unchanged and a
retry runs away the same way. The refusal names how many characters of JSON
and of reasoning came back, and prints a bounded copy of each, so a budget
spent in a side channel is visible without a second generation.

**Analysis emits typed records, not prose.** The model returns `Event`,
`ActionItem`, and `Participant` records under a JSON Schema that constrains the local model's
sampling, so "the model wrote prose instead of JSON" stops being a failure mode.
Every record carries a verbatim quote from a named source file; after generation,
code checks the quote actually occurs there and flags the ones that don't. A quote
verifies only verbatim and on word boundaries, after folding case, whitespace, PDF
hyphenation and typographic quotes and dashes. One that differs from the source by a
single character — OCR noise, or "eine" for "keine" — is kept, graded near-miss and
captioned "check the original", never verified. In a mail's quoted history the `>` markers
are not part of the sentence: a quote is also looked for in each quoted block without them,
one block at a time, so a sentence that wraps across two quoted lines verifies and one joining
the reply to the quoted line below it does not. `corpus reverify`, then `render` and
`index`, applies a verifier change to an archive with no model calls. That is a
cheap mechanical hallucination filter, and it is the reason to prefer this over
free-text summarization when a small local model is doing the reading. The drop rate
is reported per email *and stored in the file* — a high rate means the model or the
prompt is wrong.

Failing records are **kept on disk** with `verified: false` and a reason, and hidden
at render time rather than deleted. Local inference is expensive, so the artifact
keeps everything the model produced and presentation decides what to show — which
makes the call reversible for free:

```bash
uv run corpus render --include-unverified
```

Extraction always happens in the **source** language, because quotes have to stay
verbatim to be checkable. Translation is a separate pass.

Large documents are chunked on natural boundaries within a budget derived from the
model's context window, then map-reduced with a merge that dedupes *records* —
which is a real operation, unlike merging prose summaries.

`num_ctx` is therefore a quality setting, not just a speed one: every chunk
boundary is a place where a fact spanning it can be lost or double-counted. A
120k-character document needs about 5 chunks at `8k`, 3 at `16k`, and exactly one
at `32k` — where the merge step disappears entirely. Raise it as far as your RAM
allows.

**Your own prompts.** Each instruction to the model is a text file in
[`src/email_to_disk/prompts/`](src/email_to_disk/prompts/):

| File | Used for |
| --- | --- |
| `structured_system.md`, `structured_extraction.md` | the rules of `summarize`, and the frame around each document |
| `event_kinds.md` | what each event kind means, one `kind: definition` line for each |
| `shared_language_rule.md` | the rule to keep the source language |
| `earlier_context.md` | the frame around an earlier message that is only background |
| `relation_adjudication.md` | the question of `relate` |
| `translation_*.md` | `translate` |

To try a variant, copy the files you want to change into a folder and name it. A
file that is not in the folder stays the packaged one:

```bash
mkdir my-prompts
cp src/email_to_disk/prompts/event_kinds.md my-prompts/   # edit the copy
make corpus ARGS="summarize --prompt-dir my-prompts --explain 1 --unit 2024-01-15_0930_a_1001"
```

`relate` and `translate` take `--prompt-dir` too, and `analysis.prompt_dir` in
`config.json` sets it for every run outside the container. In the container only the option works.
`--explain` shows one unit and changes no stored
analysis. A changed `summarize` prompt makes every stored analysis stale; the changed
units run again with `--redo-changed-prompt`.

**`analysis.json` is a versioned artifact, not a cache.** It carries a
`schema_version` (currently 7) and a migration table, because re-extracting a large
mailbox is hours of local inference. Older files migrate automatically; a schema 1 file's
verification counts are marked `legacy` because that version discarded failing
records, so its counts describe only the survivors. Rendering is a deterministic function of those
files and of the unit's own files (for who said each record), so the
timeline can be regenerated, re-sorted, or filtered by event kind at any time
without touching the model:

```bash
uv run corpus render --kinds payment deadline
```

## Configuration

Layered, later wins: **built-in defaults → `config.json` → environment → CLI flags**.
Every CLI flag defaults to `None` and unset flags are dropped before merging, so
passing no flag never silently overrides `config.json`. A key `config.json` or
an `EMAIL_TO_DISK_*` variable the resolver does not know is **warned and
ignored** — a file or environment of typos no longer looks like no setting,
and the run still starts. `IMAP_*` typos outside that prefix are not scanned.

Environment: `IMAP_SERVER`, `IMAP_USER`, `IMAP_FOLDER`, `IMAP_OUTPUT_DIR`,
`TARGET_LANGUAGE`, plus `EMAIL_TO_DISK_*` for newer settings
(`EMAIL_TO_DISK_LLM_NUM_CTX`, `EMAIL_TO_DISK_LLM_TIMEOUT`, `EMAIL_TO_DISK_OCR_LANG`,
`EMAIL_TO_DISK_ANALYSIS_MIN_CONFIDENCE`, …).

The model is no setting of `corpus`. The AI service of OrgMe holds the provider, the model, the address,
and the key. `provider`, `model`, and `host` in the `llm` section, and the variables
`EMAIL_TO_DISK_LLM_PROVIDER`, `_MODEL`, `_HOST`, and `_API_KEY`, are warned about and ignored.

The IMAP password is never a settings field, never printed, and never written to
any file the pipeline produces. It is read lazily at connect time from the Keychain,
falling back to `IMAP_PASS` and then an interactive prompt. A plaintext password
left in `config.json` triggers a one-time offer to move it into the Keychain — the
migration reads `PASSWORD` (legacy flat key), `imap.password`, and each
`imap.accounts[].password`. The Keychain account is `USERNAME` if present, otherwise
`imap.username`; a password with no resolvable account name is left in place with a
warning rather than stored under an empty key. `IMAP_PASS` is pinned to `IMAP_USER`
when that variable is set, so a second account's lookup does not silently return the
first account's secret. With `IMAP_USER` unset, `IMAP_PASS` answers the one account
when only one is configured (single-account scripts need no change); with more than
one it is ignored, and the run says so once.

## Requirements

Python ≥ 3.12 (the fixed versions of Pillow and soupsieve need it), [uv](https://docs.astral.sh/uv/), and for the full feature set:

```bash
brew install ollama tesseract tesseract-lang poppler
ollama pull gemma4:12b
```

`make check-deps` verifies these, and ffmpeg and `whisper-cli` for audio (see *Transcribing
audio*). Choose the model in the AI settings (*Container image*, "Summaries in the container"). Before
a batch starts, `corpus` asks that model one small question, so a server that does not run, or a model
that is not there, fails at the start and not on message 200.

### Running the model on oMLX

Optional, Apple silicon only. [oMLX](https://github.com/jundot/omlx) is a model server for MLX.
The pipeline needs its xgrammar component: without it, oMLX accepts the JSON schema of a request
and does not apply it ([docs/backends.md](docs/backends.md)).

```bash
make install-omlx
```

If oMLX is not installed through Homebrew, the target runs these two commands:

```bash
brew tap jundot/omlx https://github.com/jundot/omlx
brew install jundot/omlx/omlx --with-grammar
```

If oMLX is installed already, the target installs nothing. In both cases it then tests that
xgrammar compiles a grammar, and it fails when the test fails. The formula repairs two
packaging defects of the xgrammar wheel in its `post_install` step. If the test fails, run
`brew postinstall omlx`. If oMLX was installed without `--with-grammar`, run
`brew reinstall jundot/omlx/omlx --with-grammar`.

Start the server with `omlx serve` (port 8000), and enter the address `http://localhost:8000/v1` and
the model in the AI settings (*Container image*, "Summaries in the container"). Before you set
`enable_thinking` to `true` in `config.json`, choose the Reasoning Parser of the model in the admin
page of oMLX ([docs/backends.md](docs/backends.md)).

### Transcribing audio

Optional. Voice messages, other audio attachments, and the sound track of a video
(`.mp4`, `.mov`, `.m4v`, `.webm`, `.mkv`, `.avi`) are transcribed by
[whisper.cpp](https://github.com/ggml-org/whisper.cpp), on this machine. Nothing is sent
anywhere, and the pipeline never downloads a model: that step is yours. A recording that
another OrgMe subsystem sent with its transcript, such as a video of reelbox, is not transcribed
again: its text is that transcript.

The container image holds whisper.cpp and ffmpeg, so there you need only Make and Podman: see
*Audio in the container* under [Container image](#container-image). Without the container, install both
programs:

```bash
brew install whisper.cpp ffmpeg
```

Then download a speech model file yourself and name it in `config.json`. The setting is a path
to a local file, or `hf:ORG/NAME/FILE` for a file in your local Hugging Face cache (below); a URL
is refused.

```json
"extraction": {
  "asr_model": "~/models/ggml-large-v3-turbo.bin",
  "asr_vad_model": "~/models/ggml-silero-v6.2.0.bin",
  "asr_lang": "auto"
}
```

- `asr_model`: the model file. Empty by default, and then nothing is transcribed.
  `ggml-large-v3-turbo.bin` (about 1.5 GiB, from whisper.cpp's model list) is the suggestion;
  its accuracy on German voice notes has not been measured here.
- Both model settings (and `--asr-model`) also take `hf:ORG/NAME/FILE`, for example
  `hf:ggerganov/whisper.cpp/ggml-large-v3-turbo.bin` or
  `hf:ggml-org/whisper-vad/ggml-silero-v6.2.0.bin`: the file `FILE` of the repository `ORG/NAME`
  as the Hugging Face cache on this machine holds it at revision `main`. No snapshot id is
  written down, so a newer download is picked up by the name. The cache is found from
  `HF_HUB_CACHE`, else `HUGGINGFACE_HUB_CACHE`, else `$HF_HOME/hub`, else
  `$XDG_CACHE_HOME/huggingface/hub`, else `~/.cache/huggingface/hub` (a leading `~` is expanded,
  `$VAR` inside the value is not, and a blank variable counts as unset). **Nothing is downloaded**:
  a file that is not in the cache is a counted failure whose reason names the command to run
  yourself, `make speech-model SPEECH_MODELS=hf:ORG/NAME/FILE`. If `refs/main` is missing, or its snapshot lacks the file,
  that fails too (the hub library would look for a folder literally named `main`; this does not);
  no other snapshot is tried. `FILE` may name a file in a subfolder; `..`, absolute and backslash
  parts, control characters, and `--` in `ORG` or `NAME` are refused. A value that begins with
  `hf:` is always read as a hub reference, with surrounding spaces ignored, so a plain file
  literally named `hf:model.bin` must be written with a directory (`./hf:model.bin`).
- `asr_vad_model`: optional voice-activity model (`ggml-silero-v6.2.0.bin`). Without it, silence
  can come back as words such as "Untertitel im Auftrag des ZDF". `convert` says so once per
  run, flags the phrases it recognises in `.sidecars.json` (`suspect`), and refuses a recording
  in which every segment is one of the subtitle credits it is certain of. A recording that
  holds only weaker phrases ("Vielen Dank.") is transcribed and flagged, not refused.
- `asr_lang`: `auto`, or a code such as `de` to pin the language. Nothing is ever translated.
- `asr_engine` (`whisper.cpp`, the only engine so far), `asr_threads` (4), and
  `asr_max_minutes` (60): a longer recording is refused, not transcribed.
- Per run: `--asr-model PATH` (or `hf:ORG/NAME/FILE`), `--asr-lang CODE`, `--asr-engine NAME`.

The word list for `query --text` is a setting of its own, a path to a local file you supply
(the `query --text` notes under Commands say what it does):

```json
"search": { "word_list": "~/lists/openthesaurus.txt" }
```

It is empty by default, has no command-line option or environment variable, and a value containing
`://` is refused.

`query --forms` reads the forms of a word from a second file you supply, a setting of its own:

```json
"search": { "word_forms": "~/lists/unimorph-deu.tsv" }
```

One `lemma<TAB>form` pair per line (UniMorph German is 19 MB; the cap is 64 MiB, a larger file is
refused with a note naming the cap). The project ships none and fetches none; what licence the file
carries is yours to read. Empty by default, no command-line option or environment variable, and a
value containing `://` is refused.

The container mounts neither file, so a path such as `~/lists/openthesaurus.txt` is not found there
(*Container image*). The query then runs without the list, and a note says so.

The programs are found on `PATH`; no setting names one. A transcript is a machine's hearing, as
OCR is a machine's reading: a record "verified" against it says what the transcript says. Which
engine and model heard a recording is stored in the folder's `.sidecars.json`. After the first
transcription run, `summarize --redo-changed-sources` re-analyses the units that gained a
transcript.

`query --text` now also finds the text of source files, a transcript's sentences among them
(rebuild the index first: `corpus index`). Words match as prefixes (see *Searching for words*
above). A record read from a transcript is marked `from a transcript` in the text output, and a
passage's line ends `· from a transcript`, plus `· possibly not speech` where it holds a segment
the manifest flagged; the JSON carries `from_transcript` and `suspect`, and the workshop shows
the same as badges. `unit_summary.md` and the timeline shards end such a record's `source:` line
with "machine transcript of" the audio file's name. A ZIP's sidecar that holds machine-heard members
is marked "may be a machine transcript" there and "may be from a transcript" in `query` and the
workshop (`may_be_transcript` in the JSON). `report`
counts records from a transcript on a line of their own, apart from OCR and the text layer (a
ZIP's sidecar stays text layer: its members are not split out, and a note says how many such
records the text layer holds, only when there are any). The workshop plays an audio file
with a player and a download link, where the browser can decode it; whether a given browser plays
a given codec (Ogg Opus in Safari, for one) was not checked. `ß` and `ss` are the same. A quoted copy of a mail that is itself in the archive is left out unless you give
`--with-quoted-copies`.

### Transcribing the voice messages of an archive you already have

Step by step, for an archive whose WhatsApp or Telegram chats were imported before the transcriber
existed. Run the steps in order; add `--archive-dir PATH` to every `corpus` command if your archive
is not the one `config.json` names. Steps 1 to 6 and 8 call no model for analysis and no network;
**step 7 costs inference**. [UPDATING_ARCHIVE.md](UPDATING_ARCHIVE.md) holds every other step an
older archive may need; this is the path for the audio alone.

**1. Back up, and use the current code.**

```bash
rsync -a /path/to/archive/ /path/to/archive-backup-YYYY-MM-DD/
```

```bash
git pull
```

```bash
make setup
```

**2. Install the engine and download a model.** The pipeline never downloads one.

```bash
brew install whisper.cpp ffmpeg
```

Download the speech model file, and the voice-activity model if you want silence filtered
(*Transcribing audio* above says what each does). These are the addresses whisper.cpp's own
download scripts (`models/download-ggml-model.sh`, `models/download-vad-model.sh`) fetch from; both
answered on 25 November 2026, with 1,624,555,275 and 885,098 bytes:

```bash
mkdir -p ~/models
```

```bash
curl -L --fail -o ~/models/ggml-large-v3-turbo.bin https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3-turbo.bin
```

```bash
curl -L --fail -o ~/models/ggml-silero-v6.2.0.bin https://huggingface.co/ggml-org/whisper-vad/resolve/main/ggml-silero-v6.2.0.bin
```

`ls -l ~/models` should show those two sizes; a file of a few hundred bytes is an error page, not a
model.

*Or, with the Hugging Face tool instead of `curl`*: the `hf` command comes with the
`huggingface_hub` package (`uvx --from huggingface_hub hf download ...` runs it without installing
anything). It keeps the files in its own cache, which the pipeline reads and never fills:

```bash
uvx --from huggingface_hub hf download ggerganov/whisper.cpp ggml-large-v3-turbo.bin
```

```bash
uvx --from huggingface_hub hf download ggml-org/whisper-vad ggml-silero-v6.2.0.bin
```

These two commands were **not run to completion where this was written**: on 25 November 2026 the
network there refused the Hub's storage host, and only `hf download --help` (version 2.4.0) was
run. Check that the command ends without an error before you go on.

**3. Name the model in `config.json`.**

```json
"extraction": {
  "asr_model": "~/models/ggml-large-v3-turbo.bin",
  "asr_vad_model": "~/models/ggml-silero-v6.2.0.bin",
  "asr_lang": "auto"
}
```

If you used `hf download` in step 2, name the files by repository and file instead, with no
snapshot id:

```json
"extraction": {
  "asr_model": "hf:ggerganov/whisper.cpp/ggml-large-v3-turbo.bin",
  "asr_vad_model": "hf:ggml-org/whisper-vad/ggml-silero-v6.2.0.bin",
  "asr_lang": "auto"
}
```

A reference the cache cannot answer is counted as failed with a reason that says so and names the
`make speech-model` command; the pipeline does not fetch it.

**4. Check the install on one synthesised sentence.**

```bash
make test-asr ASR_MODEL=~/models/ggml-large-v3-turbo.bin
```

Read the last line. `1 passed` means the engine heard the sentence, twice the same. **`1 skipped`
means nothing was transcribed**, and the line above it says why: `no model file at PATH`,
`whisper-cli is not installed`, `ffmpeg is not installed`, or `no speech synthesiser (say or
espeak-ng)`. Mend that and run it again before going on; a skipped check has checked nothing.

**5. Refresh each chat from its export**, once per export folder, if you still have it:

```bash
uv run corpus import-chat --from /path/to/export-folder --refresh
```

This records which chat line carried each file (`media_lines`), which is what later gives a
transcript its speaker and its time, and adds the second a line was sent at where the export states
one (Telegram and WhatsApp on iOS do; WhatsApp on Android states the minute). It re-analyses
nothing. A run over a chat that needs nothing else ends like this:

```
Finished. Imported 0, refreshed 0 body/bodies and 692 metadata-only, skipped 0 already present, copied 0 media file(s).
  Recorded the line that carried 870 file(s) (media_lines); 5 reference(s) stay unlinked: not in the export, refused, or named by two lines.
```

`refreshed 0 body/bodies` means no unit's text moved, so nothing here needs `summarize`. A
reference counted as unlinked gets no speaker and no line; where its file is in the archive, step 6
still transcribes it. If
the run is refused as "a different conversation", see step 6 of
[UPDATING_ARCHIVE.md](UPDATING_ARCHIVE.md).

For a chat whose export is gone, link what the stored bodies alone allow. Preview, then write:

```bash
uv run corpus import-chat --backfill-media-lines --dry-run
```

```bash
uv run corpus import-chat --backfill-media-lines
```

`Would link 0 file(s) in 0 unit(s)` with every unit counted as "already had a map" means step 5 has
done all there is to do, and the second command can be left out.

**6. Transcribe.** On this machine, no network. Try one unit first (the folder name of a chat unit
that holds a voice message), read its transcript, then run the archive:

```bash
uv run corpus convert --unit FOLDER-NAME
```

```bash
uv run corpus convert
```

A plain run touches only files that have no sidecar yet, so it can be stopped and started again. The
transcript is written next to the recording as `NAME.opus.md`: the words, no timestamps. A recording
longer than `asr_max_minutes` (60) is refused and counted as failed, with the reason; `-v` lists
each failed file by its path. A voice message **inside a ZIP** converted earlier is not reached by
the plain run and needs:

```bash
uv run corpus convert --force --only zip
```

**7. Re-analyse the units that gained a transcript.** This calls the model, once per such unit:

```bash
make corpus ARGS="summarize --redo-changed-sources"
```

**8. Render, then rebuild the index.**

```bash
uv run corpus render
```

```bash
uv run corpus index
```

**9. Look at the result.**

```bash
uv run corpus query --text WORD
```

A passage heard in a voice message ends `· from a transcript`, with the speaker and the time of
the chat line that carried the file where step 5 linked it. `uv run corpus report` counts records
from a transcript on a line of their own.

What this was checked on: a synthetic voice and generated archives, on Linux. Nobody has run these
steps on a real export or on a Mac, and the suggested model's accuracy on German voice messages is
not measured. A transcript is a machine's hearing; read the ones that matter.

## Container image

The image `ghcr.io/rbe/emailtodisk` runs `corpus serve`: the browser page and the timeline over an
archive. It holds the package, the built React page, Tesseract with German and English, and Poppler,
so it also imports and converts. It holds ffmpeg and whisper.cpp, so it transcribes audio with a speech
model of this machine. It summarizes with the model that the AI service of OrgMe names
([ADR-0019](docs/adr/ADR-0019.md)).

```bash
make image            # build localhost/emailtodisk:local from the Containerfile and the tested build/dist output
make image-ci         # build, and run the smoke check against an empty archive
make install          # write the launcher ~/.local/bin/emailtodisk (PREFIX=... changes the folder)
emailtodisk           # run the image: serve at https://127.0.0.1:8447
emailtodisk query --text WORD   # any other corpus command runs in the image the same way
make uninstall        # remove the launcher
make run              # build the image and start it at https://127.0.0.1:8447 with an empty archive
make run ARCHIVE_DIR=/path/to/archive   # the same, over your archive
make stop             # remove what make run started
make sign-in          # print a new sign-in link of the login service
```

**Sign-in.** With the image of the login service [rbe/orgme-login](https://github.com/rbe/orgme-login)
on your machine, `make run` starts that service too and prints its sign-in link. Only a signed-in
browser may then open `https://127.0.0.1:8447`. The menu shows "Abmelden" or "Sign out", and
`corpus serve` follows within one minute. This works only on the port 8447: with another `HOST_PORT`,
`make run` has no sign-in. The launcher, `make corpus`, and `corpus serve` on the host have none
either. `make stop` leaves the login service running, because other apps use it too.

A script cannot sign in. Give it a token: `ORGME_TOKEN_FILE` names a file with mode `600` by its
absolute path, and the script sends `Authorization: Bearer <token>`. Without the
login service, `make run` says that it does not use the file, because a browser cannot send a token
([ADR-0019](docs/adr/ADR-0019.md)).

<a id="demo-data"></a>**A test without your own mail.** `make demo-data` writes an invented archive to
`build/demo`, with dates around today: mails with attachments, a WhatsApp chat, a Telegram group, one
handbook page, and analyses for most of them. Four units have no analysis, so a model run has work to
do. `make run DEMO=1` then starts that archive in place of yours:

```bash
make demo-data
make run DEMO=1
```

The page Import then reads `build/demo/to-import/emailtodisk`: a WhatsApp chat with a voice message
and a photo, and three documents, one of them a scan. The settings are in
`build/demo/emailtodisk-config.json`, with the speech models of `make speech-model`. Another
`make demo-data` deletes every change. It refuses a folder that has files and no marker file
`.demo-data`, so it never writes into an archive of yours. In a checkout of `rbe/orgme`, the same
command writes this archive together with the demo data of OrgMe.

**Import with only Make and Podman.** Name your archive and the folder to import from, and open
`https://127.0.0.1:8447/import`:

```bash
make run ARCHIVE_DIR=~/EmailToDisk IMPORT_DIR=~/Documents/Letters
```

The container reads only that folder and the folders in it, and it cannot change them. To import from
another folder, run the command again. `corpus serve` on the host has the same limit: it reads documents
and chats only below the folder of `CORPUS_IMPORT_DIR`, and none without it. The page Import fetches a
web page only from a public address; for a page of your own network, run `import-url` in the terminal.
The same works in the terminal, without `IMPORT_DIR`:

```bash
make corpus ARGS="import-files --from ~/Documents/Letters --archive-dir ~/EmailToDisk"
make corpus ARGS="convert --archive-dir ~/EmailToDisk"
make corpus ARGS="index --archive-dir ~/EmailToDisk"
make corpus ARGS="import-imap --archive-dir ~/EmailToDisk"   # asks for the password; your real mailbox
```

Each command reads `config.json` of the folder where you run it, and `output_dir` in it names the
archive when no `--archive-dir` does. The container has no Keychain. Of your files it sees only
the archive, `config.json`, the Hugging Face cache, the import folder, and the path of `--from`, of
`nest --exports`, of `import-url --cookies`, or of `--prompt-dir`. Another path of this machine does not work there, in an
option such as `--asr-model` or in a setting such as `search.word_list`. `corpus config` does not work
either: use `make config`.

**Audio in the container.** Download the speech models once. The command loads about 1.6 GB from
`huggingface.co` into the Hugging Face cache of this machine, `~/.cache/huggingface/hub`:

```bash
make speech-model
```

Then name them in `config.json` (`make config` writes that file when it is missing):

```json
"extraction": {
  "asr_model": "hf:ggerganov/whisper.cpp/ggml-large-v3-turbo.bin",
  "asr_vad_model": "hf:ggml-org/whisper-vad/ggml-silero-v6.2.0.bin",
  "asr_lang": "auto"
}
```

Start the container again after that. It mounts the cache read-only and downloads nothing itself. The
page Import and `make corpus ARGS="convert --archive-dir ~/EmailToDisk"` then transcribe voice messages
and the sound of videos. For audio that failed before, add `--retry-failed`. A path such as
`~/models/model.bin` does not work in the container, only an `hf:` name does. When `HF_HOME` or
`HF_HUB_CACHE` names a folder on another disk, the Podman machine must share that disk.

whisper.cpp runs on the processor, because a container on a Mac cannot use its graphics chip. On 4
cores of an x86 cloud machine, 44 seconds of synthetic German speech took 55 seconds. A Mac was not
measured. `make build` compiles whisper.cpp the first time, which took about 4 minutes there.

**Summaries in the container.** The model comes from the AI service of OrgMe,
[rbe/orgme-ai](https://github.com/rbe/orgme-ai). `make run`, `make corpus`, and the launcher start it
beside `corpus`, in one pod, for each command that asks a model. Do this once:

1. In the checkout of `rbe/orgme-ai`, run `make build` and `make image`.
2. There, run `make run`, open https://127.0.0.1:8451, and choose the local AI. OrgMe shows the same
   settings under Einstellungen. They are in `~/.config/orgme-ai`, so each app uses them.

Start Ollama or oMLX before a run. Without the image of the AI service `corpus` runs and has no model,
and it says so. The page Import converts and summarizes the new units. In the terminal:

```bash
make corpus ARGS="summarize --archive-dir ~/EmailToDisk"
```

`make run` needs the output of `make build`. Its archive is `build/run-archive`, which is empty,
unless the command line names `ARCHIVE_DIR`. It does not read `IMAP_OUTPUT_DIR` from your shell.

The launcher mounts the archive at `/archive`. The archive is the folder of `--archive-dir DIR` (or
`--dir DIR`) when you pass one, for example `emailtodisk serve --archive-dir ~/EmailToDisk`. The
launcher then passes `--archive-dir /archive` to the image. Without that argument, the archive is
`IMAP_OUTPUT_DIR` when that variable is set, else `output_dir` of `config.json`, else
`Organized_Mailbox/`, both in the folder where you run the launcher. Without `--port`, `corpus serve` listens on port 8447 on the host. In the image it
listens on `PORT`, which the launcher sets to 8443, else on 8443. The launcher creates the
folder when it is missing. The launcher runs `localhost/emailtodisk:local` when `make image` built it
on this machine, else `ghcr.io/rbe/emailtodisk:latest`. `EMAILTODISK_IMAGE` names another image.

`corpus serve` binds loopback only ([ADR-0009](docs/adr/ADR-0009.md)). The one exception is the
image, which sets `CORPUS_SERVE_CONTAINER=1` and so lets serve listen on `0.0.0.0` inside the
container ([ADR-0019](docs/adr/ADR-0019.md)). Every other address stays refused, with or without
that variable. The launcher publishes port 8443 of the container only on `127.0.0.1:8447` of the
host, so the page opens from this machine and from no other. serve accepts a write when its Origin,
or the Origin of its Referer, is `https` and names the host and port of its `Host` header. That
`Host` header must name loopback. Rootless Podman is the supported way to run the launcher.

`corpus serve` speaks HTTPS only ([ADR-0020](docs/adr/ADR-0020.md)). It reads `cert.pem` and
`key.pem` from `--tls-dir`, else from `CORPUS_SERVE_TLS_DIR`, else from
`~/.local/state/emailtodisk/tls` (`$XDG_STATE_HOME/emailtodisk/tls` when that variable is set).
When both files are missing or the certificate has expired, serve writes a new self-signed pair with
`openssl`. The browser warns once about the self-signed certificate. When only one of the two files
exists, serve does not start.

Publishing is manual: a person starts the job `publish-container` of the workflow `CI` with
`workflow_dispatch`.

## Development

The Makefile is the interface. `make help` lists each target. A target runs in a Podman image
unless its help text starts with "Host:". A host target needs `uv` and a tool of this machine
([ADR-0013](docs/adr/ADR-0013.md)).

```bash
make setup            # build the tool image localhost/emailtodisk-tools and install the packages of ui/
make build            # build the React page, the wheel and requirements.txt in build/dist, then the image (run it after each git pull)
make image            # build the product image of `corpus serve` from build/dist ([Container image](#container-image))
make host-setup       # Host: create the virtual environment for the host targets (uv sync)
make testdata         # build a synthetic mailbox in .bench/mailbox/
make demo-data        # write an invented archive to build/demo ([below](#demo-data)); then: make run DEMO=1
make quote-stall      # one nested-quote unit in .bench/quote-stall/ (not the testdata corpus)
make test             # hermetic suite (pytest -q); no network, no model, no OCR
make editorconfig format lint integration coverage   # the other five gates
make test-ocr         # real Tesseract in the image
make corpus ARGS="query --text WORD"   # the CLI corpus with these arguments, in the image
make test-asr ASR_MODEL=~/models/ggml-large-v3-turbo.bin
                      # real whisper.cpp over speech synthesised here (say or espeak-ng)
make test-model       # fact fixtures against a local model
make test-relations   # known answer-relation fixture against a local model
make bench ARGS="--label NAME"   # measure the prompts with the local model; BASE=COMMIT measures older code
make speech-model     # download the speech models from huggingface.co (1.6 GB)
make install-omlx     # Host: install oMLX with xgrammar through Homebrew when missing, then test xgrammar
```

Tests run against a deterministic, seeded synthetic mailbox generated in code
(`tests/fixtures/`) covering HTML-only messages, RFC 2047 encoded subjects,
non-UTF-8 charsets, missing dates, filename collisions, scanned vs. text-layer PDFs,
and a 100k+ character document. No test contacts the network, IMAP, Ollama, or the
Keychain.

Never point the pipeline at a real mailbox during development — that is what
`.bench/mailbox/` is for. Prompt-benchmark records live beside it under `.bench/`
(`*.json` and `corpus-*`); `make testdata` wipes only `mailbox/`. `make quote-stall`
writes a one-unit nested-quote mailbox to `.bench/quote-stall/` and does not
touch `mailbox/`.
