# A chat, a scanned letter and a web page shared one day folder

Wave 99: each import files under a tree of its own (`whatsapp/`, `telegram/`, `files/`, `web/`, and `chat/` for a conversation whose messenger nothing settles), `corpus nest` moves what older imports left at the root and settles each old chat's platform from evidence, and every import refuses until it has run. Part of the development log split described in [`docs/waves/README.md`](README.md).

---

The archive's mail had been filed by where it came from since
[wave 92](92-every-stream-gets-its-own-directory-from-the-start.md): `<account>/<folder>/<day>/<unit>/`.
Nothing else was. `import-chat`, `import-files` and `import-url` wrote `<YYYY-MM-DD>/<unit>/` at the
archive root, so on one day a WhatsApp burst, a scanned letter and a fetched page sat in the same
folder, and nothing in any of their paths said which import had made it, which conversation it
belonged to, or which directory or host it came from. [Wave 52](52-the-chat-sat-in-the-same-dated-folder.md)
had taken the mail out of that folder; everything else was left in it.

The owner chose the same shape for every kind of source, `<source>/<stream>/<YYYY-MM-DD>/<unit>/`, and
then named the part that made it hard: they have used both WhatsApp and Telegram, most old chat units
record neither a platform nor message ids, and the exports they came from are gone from the paths the
units recorded. A tree per platform cannot be filled by guessing from the conversation's name, because a
name collides across messengers (there can be an Anna on each), and a wrong guess puts a chat where a
reader will believe it came from the other app. Leaving the old chats at the root would keep them out
of the layout for good.

## What changed

Five commits, `6dee4bb` (the layout and `nest`), `bf71ef5` (`chat/`), `8bf4e30` (settling on re-import),
`ab1fec7` (the four stages) and `564f9ce` (three review rounds). The printing rule they lean on, and the
`layout.py` contract, came one step earlier in [wave 98](98-the-same-file-was-named-four-ways.md).

### The layout (`archive/layout.py`, `ArchiveStorage.create_unit_dir(tree=...)`)

| import | files under |
|---|---|
| `import-imap` | `<account>/<folder>/` (unchanged) |
| `import-chat`, WhatsApp | `whatsapp/<conversation>/` |
| `import-chat`, Telegram | `telegram/<chat>/` |
| a chat whose platform nothing settles (only `corpus nest` files here) | `chat/<conversation>/` |
| `import-files --from DIR` | `files/<DIR's name>/` |
| `import-url URL` | `web/<the host of the URL asked for>/` |

- **A tree name is a slug that keeps its letters.** `source_slug` keeps letters and digits of any
  script, `.` and `-`; everything else, `_` included, becomes `-`; runs collapse; leading and trailing
  dots go; NFC; 60 characters. `Müller` stays `Müller`. An account's slug (`M-ller`) is older and
  changing it would have moved every archive, so it is not touched.
- **No `_` above a unit.** `iter_unit_dirs` recognises a unit folder by the underscore in its name and
  stops descending there, so a conversation called `Anna_Müller` filed as given would have hidden every
  unit below it. A source or stream name never carries one.
- **`web/` is the host that was asked for**, lower-cased and without a port, not the host a redirect
  ended on: a site that hands its files out from a CDN host would otherwise be split across two trees.
  `source_url` and `source_url_final` are both recorded, as before.
- **`files/` is the name of the directory `--from` named**, resolved first (`--from .` has no name until
  it is). `import-files` records `source_path` as the absolute path of the *unit's own source*: the loose
  file, or the subdirectory that became the unit, inside that directory. It is not the `--from` directory
  itself, which is why `nest` reads the `files/` name from the `source_path`'s parent. **This is a change
  of what is stored:** `--from` used to be taken as given (`expanduser` only), so `--from .` recorded a
  bare file name (`a.txt`) and a relative path stayed relative. A unit imported that way has a
  `source_path` whose parent has no name; `nest` files it under `files/import/`, the fallback for a unit
  with no usable source directory, and says `imported with no source directory recorded` although a
  `source_path` is recorded (`nest_sources._document_tree`; `layout.files_tree("")` is `files/import`).
- **`import-chat` records `platform`** (`whatsapp` or `telegram`) in `unit_metadata.json`, a **key it
  did not write before** (nothing on `origin/main` writes it), beside the `source_path` it already
  recorded, which is the `--from` path as given. A relative `--from` therefore leaves a relative
  `source_path`, which `nest` does not use to look for an export (see the limits).
- **Reserved names.** `whatsapp`, `telegram`, `chat`, `files` and `web` are first-level names that belong
  to an import kind. An IMAP account whose directory would be one of them is refused at config load, with
  `label` as the remedy; the comparison ignores case, because `Web/` and `web/` are one directory on a
  case-insensitive file system. It is refused and not renamed: the slug is the account's name on disk,
  and a name the operator did not choose would move the stream the day they changed it.

### `corpus nest` (alias `nest-mail`)

`nest` is the one migration. It makes two plans and runs them as one command:

- **The mail plan** is wave 52/53/92's, unchanged.
- **The source plan** (`archive/nest_sources.py`, `nest_chat.py`, `nest_plan.py`, `nest_report.py`) moves
  chat, document and web units out of the dated folders at the root. A document goes to `web/<host>/`
  when it records the `source_url` it was fetched from, otherwise to `files/<the directory it was
  imported from>/`. A unit that records no `kind` an import writes, or no conversation, is named and left
  where it is: it has no tree to go to.
- It rewrites the keys of **both** `relations.json` and `reanalyze.json` for every unit it moved, and
  `reorganize` does the same. `relations.json` was already followed by `nest-mail` and `reorganize`;
  `reanalyze.json` never was. Both commands left it naming folders that no longer existed, so a unit the
  operator had queued to be redone fell out of the queue without a word. No bug in
  [`docs/bugs/`](../bugs/README.md) tracked it, so none is closed; this page is its record. Only an
  entry's `path` changes (`index.reanalyze.rewrite_unit_paths`); its reason and any other key stay as
  written. An unreadable `reanalyze.json` is left exactly as it is, with a warning.
- The index and the timeline are rebuilt once, after both plans.
- `--dry-run` writes nothing and prints what it would do; it lists the source moves one by one up to 20
  and then says `... and N more unit(s)`. `--exports DIR`, `--date-order dmy|mdy` and
  `--platform NAME=whatsapp|telegram` are the evidence and the override, below.

### The guard

Every import (`import-imap`, `import-files`, `import-chat`, `import-url`, a dry run included) and the
workshop's Import refuse while `nest` has anything to move. The command line exits 1; the workshop
answers 409 with the same text. `reorganize` refuses for the same reason (its own check,
`reorganize._refuse_until_nested`, applies only without `--dry-run`): `reorganize --dry-run` still
prints its plan, ends with `nest must run first: ...` and exits 0. `import-chat --backfill-fingerprints`
is not an import of anything and is not refused (`docs/backends.md` runs it on an archive that has not
been nested). The guard reads only the root's period folders, `chat/` and their units, never the whole
archive, because every import runs it first, and it is checked before the import reads its source. On
the demo archive (see the evidence at the end), `import-files` and `import-chat --dry-run` both print
this and exit 1:

```
ERROR: this archive has not been nested into one tree per source yet.
  Chat, files and web units still sit in dated folders at the archive root; each belongs in its own tree:
    chat/Anna/: 2 unit(s)
    chat/Dora/: 1 unit(s)
    chat/Lena/: 2 unit(s)
    chat/Mixed/: 1 unit(s)
    chat/Quiet/: 1 unit(s)
    chat/Rita/: 1 unit(s)
    files/Scans/: 1 unit(s)
    telegram/Tom/: 1 unit(s)
    whatsapp/Emil/: 1 unit(s)
  Every import files into its own tree now; importing before these move would leave one source in two places.
  Refusing to import. Run 'corpus nest --dry-run' to see what would move, then 'corpus nest', then re-run the import.
```

The list names the trees the units are waiting for, which is why `chat/Anna/` appears: it is where a
chat nothing settles would go (the guard does not read the `--exports` that could place it elsewhere).

A unit `nest` only *names* never blocks (it would never lift), and neither does a conversation `chat/`
keeps. A conversation under `chat/` that now records a platform does block, because `nest` would move it.
When only such moves out of `chat/` are pending, the guard has a second header and list (seen after the
Rita re-import below, from `import-files`, exit 1):

```
ERROR: corpus nest has chats to move out of chat/ into their platform's tree.
  Chats under chat/ now record their platform; each belongs in that platform's tree:
    whatsapp/Rita/: 1 unit(s)
  Every import files into its own tree now; importing before these move would leave one source in two places.
  Refusing to import. Run 'corpus nest --dry-run' to see what would move, then 'corpus nest', then re-run the import.
```

### `chat/` and the four stages of settling a chat's platform

`chat/<conversation>/` claims nothing about the messenger. A conversation sits there until something
settles it. `nest` decides in four stages, and only a platform every piece of evidence agrees on is
recorded:

1. **Evidence the stored units hold** (`archive/chat_evidence.py`): the `platform` an import recorded;
   `message_id` (Telegram states one for every message, WhatsApp none; a unit with no `message_id` key at
   all predates the field and says nothing, because that includes Telegram units); a stated reply
   (`reply_edges`, `in_reply_to` or the `(reply to ...)` marker in the body; only Telegram exports state
   one); a media name only one app gives a file; a marker only one parser leaves after the
   `[YYYY-MM-DD HH:MM] Name:` prefix; and the export still at the absolute `source_path` a unit recorded,
   but only when its fingerprint is the conversation's, since a working folder reused for many imports
   holds whichever export came last. Each pattern names where it comes from, and one that could not be
   tied to an app's own output was left out, since a wrong pattern moves a chat on a guess and a missing
   one only leaves it under `chat/`. A media name names the app that made the *file*, not the chat that
   carried it, so it corroborates or contradicts and never decides alone.
2. **`--exports DIR`** (`chat_exports.py`): the original exports the operator still has, unzipped. Each
   is matched to a conversation by **fingerprint, never by name**, and the parser that recognised it names
   the platform. Read-only: no symlink is followed, hidden entries are skipped, nothing under DIR is written,
   a ZIP is counted and not opened, and the archive itself is never read as an export. The walk enters
   at most four directories below DIR and says nothing of an export deeper than that; it stops after
   50,000 entries and says so. A Telegram export is the HTML one (a folder holding `messages*.html`);
   a JSON export (`result.json`) is not read, without a line. WhatsApp and Telegram exports may sit
   side by side anywhere in that walk. A WhatsApp export whose slash dates never show their order is
   skipped and named; `--date-order` supplies it, as `import-chat` takes it, for the whole run, and an
   export whose slash dates show the other order (`25/03/2024` under `mdy`) is then skipped and named
   in turn. Read in the wrong order an export's fingerprint matches nothing, so runs without the flag,
   with `dmy` and with `mdy` together settle a folder of exports from phones set to either, and none
   moves a chat on a misread date: on the demo archive the `dmy` run left `Dora` in `chat/` and the
   `mdy` run moved it to `whatsapp/Dora/`.
3. **Unsettled, or the evidence disagrees: `chat/<conversation>/`**, recording nothing. After `nest` no
   chat is left at the root except a unit that records no conversation.
4. **Settled later**, by `--platform "NAME=whatsapp|telegram"` (`"NAME#<id>=..."` picks one of two
   conversations sharing a name; the id is the first eight characters of the fingerprint, which `nest`
   prints), or automatically once a re-import of that chat records the platform. Every unit `nest` moves
   on evidence it did not already hold gets `platform` written into its `unit_metadata.json`, so the
   decision is on record. `--platform` wins over the evidence, and says when it overrode it.

On the demo archive, `nest --dry-run --exports exports` reads as follows. Each `...` stands for lines cut
from the middle of a list (the other `telegram/`, `whatsapp/` and `chat/` entries), and nothing else is
cut: the closing block, the remedies `nest` prints whenever `chat/` holds a conversation, is complete.

```
No mail to nest. Every IMAP stream already lives in the <account>/<folder>/ directory the current configuration puts it in.
Read 2 export(s) under exports (1 Telegram, 1 WhatsApp); 2 matched a conversation by its fingerprint, none by its name.
  Each was read on the clock of Europe/Berlin, the archive's time zone.
  matched: Telegram/Anna (Telegram) is Anna#50eca3a1
  matched: WhatsApp/Anna/_chat.txt (WhatsApp) is Anna#6399ab02
  Skipped Dora/_chat.txt: its dates cannot be read: no date in it has a day above 12, so it cannot say whether '3/5/2024, 9:00 AM - Dora: Termin?' is day/month or month/day. Pass --date-order dmy (day 3 of month 5) or --date-order mdy (month 3, day 5), whichever the exporting phone used.
  1 ZIP file(s) under it were not opened: nest reads unzipped exports only.
Would move 5 chat, file and web unit(s) into their trees:
  files/Scans/  1 unit(s)
    imported from a directory named Scans
    2024-03-14/2024-03-14_1200_Letter_doc1 -> files/Scans/2024-03-14/2024-03-14_1200_Letter_doc1
  telegram/Anna/  1 unit(s)
    Telegram, by an export under --exports
    2024-03-02/2024-03-02_0900_Anna_0001_c09b21ca2 -> telegram/Anna/2024-03-02/2024-03-02_0900_Anna_0001_c09b21ca2
  ...
Would record "platform" in 4 unit(s)' unit_metadata.json, so the decision is on record:
  ...
chat/ would hold 6 conversation(s) whose platform nothing settles; 6 unit(s) would move in from the archive root:
  ...
Named, not moved (1 unit(s); they stay where they are):
  2024-03-13/2024-03-13_0900_Chat_1
    Chat that records no conversation, so there is no conversation directory to file it under.
chat/ holds conversations whose platform is not settled. To settle one:
  corpus nest --exports DIR                     reads the original exports under DIR and matches them by fingerprint, never by name
  corpus nest --platform "NAME=whatsapp"        or =telegram; "NAME#<id>=..." picks one of two conversations sharing NAME
  corpus import-chat --refresh --from <export>  records the platform from the export; the next nest moves it when none of its other evidence disagrees
  Evidence already disagrees for these; importing records one more claim and settles nothing, so only --platform moves them:
    corpus nest --platform "Mixed#f00dfeed=..."
```

and the two `Anna`s, which share a name across the messengers, land in `whatsapp/Anna/` and
`telegram/Anna/`, each by its own export.

### A re-import settles its earlier bursts, and never splits the conversation (`acquire/chat/settling.py`)

An export imported again is the surest evidence of its platform: the parser that read it names it. So
`import-chat` records `platform` on every earlier burst of the same conversation that records none, chosen
by fingerprint and never by name, in `unit_metadata.json` only (written atomically now), with or without
`--refresh`. If any of those bursts sit under `chat/` or at the root, a new burst would go to
`whatsapp/<conversation>/` and leave the old ones where they were, one conversation in two places, so the
import writes no new burst and stops with `RelocationRefused`, the refusal every import gives while `nest`
has work. On the demo, `import-chat --from kept/Rita` prints this and exits 1:

```
'Rita': 2 message(s), 1 segment(s) at a 3.0h silence threshold (derived from this conversation).
  New bursts are filed under whatsapp/Rita/.

1 earlier burst(s) of 'Rita' now record platform whatsapp; run 'corpus nest' to move them to whatsapp/Rita/, then re-run this import.
    chat/Rita/2024-03-09/2024-03-09_0900_Rita_0001_c01d85341
  Recorded platform whatsapp on 1 burst(s) that recorded none: unit_metadata.json only, bodies and analyses untouched.
  No new burst was written: it would be filed under whatsapp/Rita/ while these are not, one conversation in two places.
```

The next plain `nest` then moves `chat/Rita/` into `whatsapp/Rita/` ("WhatsApp, by the platform it
records"). A burst that records the *other* platform is refused, as the existing `--refresh` refusal
already refused a different conversation. When stored bursts of the evidence disagree, the refusal names
the `nest --platform` choice that would move them, since a plain `nest` would keep them under `chat/` for
good.

### Three review rounds (`564f9ce`)

The layout, `nest` and the settling were reviewed three times, by checkers who were not the authors.
What they found and what changed:

**nest planning**

- Same-named conversations that record no fingerprint are held apart and never merged; a fingerprinted
  group and its blank bursts are rejoined where their bodies overlap.
- `--exports` skips unit directories, message bodies and the archive itself, and matches an export at a
  unit's `source_path` by fingerprint, not by shape. A body's lines parse as a WhatsApp export whose
  fingerprint is the conversation's own, so reading one would have confirmed any chat as WhatsApp.
- Media-only evidence corroborates and never decides; a disputed hint names the `NAME#<id>` form of
  `--platform`.
- **An interrupted nest still rewrites `relations.json` and `reanalyze.json` for what it moved**
  (`finally`), and `reorganize` repairs the same way. A Ctrl-C between two renames used to leave both
  files naming the folder that had moved.
- Moves are recorded in their **on-disk spelling**, for case-insensitive and normalising file systems.
  Each directory is listed once per run. A per-normal-form decision keeps umlaut names cheap on a file
  system that stores a normal form as given; a name HFS+ keeps as given never decides (its undecomposed
  ranges, and the decompositions newer than the Unicode 3.2 tables it froze, such as Balinese `ᬆ`); and
  a failed move forgets every cached listing. Where the file system decomposes a name (HFS+), the NFC decision cannot
  be made, so every NFC umlaut name re-lists its destination folder, which `_OnDiskSpelling`'s docstring
  calls "quadratic in a dense day folder but correct": round 2's 24-27 s behaviour stays there (limit 7).

**the guard and `import-chat`**

- For the groups it reads (a unit at the root, or a unit under `chat/` that records a platform) the guard
  reads bodies and the export at a recorded `source_path` as `nest` does, so the two never disagree about
  what is pending: a 144-case matrix (`tests/test_nest_round2_guard_matrix.py`) pins that the guard waits
  for exactly the moves `nest` makes there. For a group wholly under `chat/` that records no platform the
  guard reads each unit's `unit_metadata.json` (that is how it learns there is no platform) and nothing
  more: not the bodies, not the export at `source_path` (limit 4).
- A `message_body.txt`, `unit_metadata.json`, `relations.json`, `reanalyze.json` or legacy
  `export_state.json` that is not UTF-8 is read as unusable, as one that is not JSON already was, instead
  of raising out of every import, or out of `nest` after its moves: a bad `relations.json` used to stop
  the `reanalyze.json` rewrite in the same `finally`, and is now left as it is while `reanalyze.json` is
  rewritten.
- A body line shaped like a message whose stamp is no date (`[2024-02-30 10:00] Bob: aus dem Log`, a line
  someone pasted into a message and the renderer wrote verbatim) is read back as text. It used to raise;
  read as damage instead, it would have refused every later import of that conversation, `--reparse`
  included, over a unit the importer wrote correctly.
- `--refresh` stamps the bursts it pairs and then refuses for `nest` when any sit under `chat/` or at the
  root, before any new burst; its dry run previews the same plan as the real run, refusal included.
- The advice to run `--backfill-fingerprints` appears only where that command would succeed.

**What an operator sees that was different**

- `import-chat --refresh --dry-run`, where the `--refresh` check refuses the export as a different
  conversation from the one stored, prints the refusal and then
  `Dry run: the import would be refused as above.` It used to preview a plain import. This is the
  `--refresh` check refusing, not the import guard, and it exits 0, as the real `--refresh` refusal does.
  (When `nest` has work, the import guard above answers first, exit 1, as it does for any import.)
- A dry run that stops for `nest` no longer lists unproven bursts or remedies it will not print; the
  "it would then be in two places" line appears only when a burst would really be filed.
- `ImportReport.unmatched` and `.duplicates` are filled in a dry run.
- `import-chat` stops, naming the unit, when a stored burst of the conversation is not UTF-8:
  `Not imported: <unit>/message_body.txt cannot be read back (...)`. Before, it raised a traceback; read
  as empty, the burst would have matched nothing and the import would have filed a second copy.
  It writes nothing and **exits 0**: unlike the guard, this is a printed stop and not a refusal that
  exits 1 (a script that checks the exit code does not see it).
- A `unit_metadata.json` that is not UTF-8 is warned about (`Warning: failed to parse ...`) and skipped
  (`load_unit_metadata` catches `ValueError`), not a crash in every import.

### Measured

The third round's checker timed the moves on synthetic data, ten rounds with the order of the two trees
alternated, and took medians. "Before" is the tree as `ab1fec7` left it. "After" is the fix **as it stood
when that checker timed it**, a working copy made before `564f9ce` was committed: it lacks the HFS+
exclusion (`_KEPT_BY_HFS` and its extra form check) that `564f9ce` added after the same checker reported
the HFS+ regression. The figures are therefore the pre-commit tree's, not `564f9ce`'s. A reviewer of this
page re-ran the same script (6 alternating rounds, medians) and reported the committed `564f9ce` at
0.40 s against 0.36 s for the measured tree on the one-day-folder case and 2.74 s against 2.70 s on the
spread one, with identical directory-listing counts (3 and 5): the quadratic is gone at `564f9ce` too.
The table is not re-measured. The commit that adds this page widens the HFS+ check (below) and puts an
ASCII short-circuit and a per-character cache in front of it; against `564f9ce`, 6 alternating rounds,
medians: one day folder 0.41 s before and 0.39 s after, 30 day folders 0.74 s and 0.62 s.

| | before (`ab1fec7`) | after (pre-commit tree) |
|---|---|---|
| 5,000 umlaut-named units into one day folder | 0.39 s | 0.56 s |
| 9,000 umlaut-named units into 30 day folders | 0.73 s | 0.94 s |
| 15,000 umlaut-named units out of 3,000 period folders into one tree | 3.32 s | 3.86 s |
| the same 15,000 moves, ASCII-named | 3.47 s | 3.77 s |

The one-day-folder case is what the round-2 version took 24-27 s on, which was the review's find: a name
that reads differently in NFC and NFD made each move re-list its destination folder, which is quadratic.
The 9-42 % that remains is the cost of reading each directory's on-disk spelling once (about 0.5 s of CPU
per 15,000 moves, by profile). A first comparison with the old tree always running first showed 1.6-1.7x
on the last two rows; the checker traced that to run order and write-back, not to the code, which is why
the order was alternated.

### Tests

`tests/test_layout.py` (slugs, reserved names), `test_import_trees.py` and `test_settings.py` (where each
import files, the refused account), `test_nest_sources.py`, `test_nest_chat_tree.py`,
`test_nest_chat_evidence.py`, `test_nest_exports.py` and `test_nest_platform.py` (the stages),
`test_nest_guard_importers.py`, `test_nest_round2_guard_matrix.py` and `test_serve_import_refusal.py` (the
guard, the 409), `test_chat_platform_settling.py` with the `test_chat_review_*` / `test_chat_round*` files
(re-import settling), `test_nest_moves_interrupted.py`, `test_nest_moves_spelling.py` and the
`test_reorganize_*` files (interruption and spelling), `test_reanalyze.py` and
`test_unreadable_archive_files.py`. The reviewers' regression tests were shown to fail without their
fix, in scratch copies and never in the shared tree. The full suite at the commit that adds this page:
3799 passed, 20 skipped.

Checked end to end through the CLI on a synthetic archive in the state older imports left (twelve units
at the root: two `Anna`s, one per messenger, with exports under `--exports`; a WhatsApp export whose
dates never show their order; chats the units alone settle; chats nothing settles; a disagreeing chat; a
unit with no conversation; a document). A refused `import-files` and `import-chat` exit 1 with the text
above; `nest --dry-run --exports` lists and writes nothing; `nest --exports --date-order mdy` moves six
units and leaves five in `chat/`; a re-import of one of those records its platform and refuses for `nest`;
`nest --platform` settles the rest; a further `nest` says `Nothing to nest that can be moved; what is
named or under chat/ below stays where it is.`; then `import-files` lands in `files/Letters/`.

## Known limits

Each was checked against the code or a run on synthetic data, by the session that wrote this page or by a
reviewer of it. Limit 2 was reproduced on both `origin/main` and this branch, limit 6 likewise; limit 1
was read from the code and not killed mid-run; limit 7 was checked only against simulated file systems.
Limits 3, 4 and 5 refuse, hold a unit apart or leave it where it is, and write nothing wrong. 2 refuses
in the safe direction. The others are not of that kind, and each says what it leaves behind: 1 leaves
records naming folders that no longer exist, 6 prints a count that is too high, 7 is an assumption that,
where it fails, records a spelling that is not the one on disk, 8 stores a path `nest` cannot use, and 9
reads one message too many back from a body, which leaves a chat in `chat/` rather than moving it.

1. **A `nest` killed by power loss can leave keys of moved units unrewritten.** The `finally` block that
   rewrites `relations.json` and `reanalyze.json` covers an exception and Ctrl-C, not a machine that
   stops: the keys of units already moved can stay pointing at the old paths. The relations then name
   folders that do not exist, and a queued unit falls out of the queue; nothing says so. A move journal
   is the follow-up ([DECISIONS #37](../DECISIONS.md)).
2. **Two conversations that share a *name* across WhatsApp and Telegram share name-keyed chat state.**
   `chat_state.json` (the frozen threshold and the stored fingerprint) and `import-chat`'s stored-burst
   lookup are keyed by the conversation's name. `--refresh` of either is refused ("holds a different
   conversation"), and a plain import says the other's unit "matches no burst" and suggests `--reparse`,
   which is then refused too. The same on `origin/main`, reproduced by running both. It is the safe
   direction; the follow-up is to key the state and the lookup by fingerprint or platform
   ([DECISIONS #36](../DECISIONS.md)). `refresh_agrees`' `setdefault` false refusal is one case of it.
   *Since [wave 100](100-two-chats-called-anna-were-one-conversation-to-the-importer.md): decided as
   #36 (a), with the first conversation under a name keeping its `<name>` entry, and fixed with
   [bug 93](../bugs/index-and-chat.md). Both import, `--refresh` of each goes through, and neither
   re-import mentions the other.*
3. **Blank segments rejoin a fingerprinted group by overlap.** Blank segments of same-named
   conversations that do not overlap stay apart: held, never merged.
4. **The import guard reads under `chat/` only groups that record a platform.** For a `chat/` group
   without one it reads the metadata and no body and no export, so one that `nest` would now move (an
   export that reappeared at its recorded `source_path`, or state made by hand; `nest` does not leave
   such a group behind itself) is
   reported by `nest`, not by the guard. That is the safe direction: no import is refused for it, so
   none is refused for good. Reading every conversation under `chat/` on every import would be the
   alternative, and the guard's reads are bounded on purpose.
5. **Splitting one conversation directory that holds two conversations is by hand.** For units that
   record no fingerprint and claim one segment twice, `nest` claims nothing for either and does not cut
   them: they are held together in `chat/<conversation>/` (a unit at the root moves there and is listed
   under "chat/ would hold"; it is not among the units only "Named, not moved"). Separating them by hand,
   or `import-chat --refresh --from <export>` for each export, is the remedy it prints.
6. **`Dry run: N unit(s) would be created` in `import-chat` counts every segment**, including those
   already present: on the demo after `nest`, `import-chat --from kept/Lena1/Lena/_chat.txt --dry-run`
   printed `Dry run: 1 unit(s) would be created` and the real run `Imported 0, skipped 1 already
   present`. The same on `origin/main`.
7. **The spelling decision assumes the file system treats a normal form uniformly.** `reorganize`'s
   per-normal-form decision does (HFS+'s undecomposed ranges, and decompositions newer than its Unicode
   3.2 tables, are excluded). It was tested against
   simulated file systems and not run on a real APFS, HFS+ or case-folding volume. On HFS+ itself the
   NFC decision is never made, so a dense day folder of umlaut names keeps the quadratic cost of round 2
   there (see the review rounds); the code's own docstring calls it correct but slow, and no figure for
   it exists.
8. **`nest` finds an export at a unit's `source_path` only when that path is absolute and still there.**
   `import-chat` records `--from` as given, so a chat imported from a relative path leaves a
   `source_path` `nest` cannot use; `--exports DIR` is the way to find it.
9. **In a Telegram message, a pasted line whose stamp *is* a date reads back as a message of its own.**
   `[2024-03-01 10:00] Bob: ...` inside a message is written to the body verbatim and parses back as a
   message, so a fingerprint computed from bodies (for a unit that stored none) differs from the
   export's: on a synthetic Telegram export, `b05be44381db` stored against `f4d56e2e5d36` from the
   bodies. `--exports` then does not match it, and unless its own evidence settles it, it stays in
   `chat/` for `--platform`. A WhatsApp export splits such a line already when it is imported, so its
   bodies read back the same. The body parser is the same on `origin/main`; escaping such lines would
   change the body format, which is its own change.
   *Since [wave 104](104-the-text-the-model-read-was-not-the-text-that-was-there.md) such a line is
   escaped when the body is written, and the fingerprint from the bodies equals the export's; a
   unit written before keeps its old value until `import-chat --refresh --reparse`.*

## What it deliberately left alone

- **No guess from a name.** A conversation's name never settles a platform, not even when only one
  conversation bears it. The cost is that a chat with no stored evidence waits in `chat/` for
  `--exports`, `--platform` or a re-import, which is the point of having `chat/`.
- **No tree is chosen for a unit nothing places.** A unit with no conversation, or no kind an import
  writes, stays in its dated folder and is named on every `nest`. It does not block imports.
- **The account slug rule.** An IMAP account's directory still replaces letters it does not keep.
  Source names keep theirs; the older rule would have moved every mail archive.
- **Existing mail trees and unit names.** Nothing inside a tree is renamed; the move is of the whole
  unit folder, and `.acquisition.sqlite3` goes with its mail as in wave 52. A burst filed under
  `whatsapp/<an older name>/` is not moved by `nest`: a refusal over it would never lift.
- **ZIPs under `--exports`.** Counted and named, never opened.
- **What the other fields of a unit mean.** Two things an import stores did change, and are described
  under the layout: `import-chat` writes a new `platform` key, and `import-files` now records an absolute
  `source_path` (resolved before planning; it used to be recorded as given). The `source_url` and
  `source_url_final` of `import-url` and everything else in `unit_metadata.json` are as they were, and
  `nest` writes only `platform` into a unit it moves.
- **The chat-state keying and the move journal.** Limits 1 and 2 are queued, not built; each needs its
  own measurement against a real archive, which only the owner runs.
  *Since [wave 100](100-two-chats-called-anna-were-one-conversation-to-the-importer.md): limit 2 is
  built, on synthetic exports; whether the owner's archive holds such a pair is still unmeasured.*
- **Wave 98's printing rule.** Every line `nest` and the guard print names a path from the archive root
  through `shown_path`, as [wave 98](98-the-same-file-was-named-four-ways.md) set out; this wave adds
  no display rule of its own.
- **A real archive.** `nest` was never pointed at one. The owner's order is in
  [`DECISIONS.md` → Next](../DECISIONS.md#next): `nest --dry-run`, read the plan, `nest`.
