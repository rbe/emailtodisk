# A voice note belongs to the line that carried it

Wave 126: module 3 of [feature 42](../features/42-voice-messages-and-every-sentence-findable.md),
the map from each chat file to the line that carried it, built without the Telegram reconstruction
because decision 4 is open. Part of the development log split described in
[`docs/waves/README.md`](README.md).
Numbered 122 on its branch `feature-42-audio-converter`; renumbered when it was merged after main's waves 121–124 (21 November).

---

Telegram writes every voice note as `[t] Anna: <voice message>`. The words of a transcript are
someone's only once the archive knows which line carried the file, and that cannot be found again
from the text. Before this wave `import-chat` copied the file and forgot the line.

Now an import records it. `unit_metadata.json` gains `media_lines`: one entry per file with the
unit file name, the export path it came from, the message id, the line's ordinal among the body's
own chat lines, its minute, its speaker (for a forward, the forwarder) and `how` it was learned.
The map is metadata only: nothing reads it yet, no body or fingerprint moves, and writing it
re-analyses nothing.

## What changed

**The map, `acquire/chat/media_lines.py`** (new, because `importer.py` was already 2,178 lines).
- `own_lines` finds each line's ordinal on the body on disk, so import and a later reader agree
  by construction. Carried context is not counted.
- `link_messages` builds the map. A file two lines could have carried is linked to neither.
- `Destinations` decides which unit file each export path is. `place` is the collision walk;
  `kept` handles a file the unit already has and the export no longer does.
- `whatsapp_lines` reads the body's markers in all three forms.
- `run_media_lines_backfill` and `MediaLinesBackfillReport` run and count the backfill.
- `reconstructed_telegram_lines` is a named seam that returns `[]`; see below.

**Both import paths and `--refresh`** (`acquire/chat/importer.py`).
- `media_lines_for(part, body, destinations, *, by_id, zone)` is the pure function the spec named.
- `_copy_media` returns `destinations`, applies a stored map first and then the collision walk.
  Two different files sharing a basename in one burst are now two files (`NAME`, `NAME_2`); before,
  the second was lost. A file copied under `NAME_2` is counted in `report.media_suffixed` and
  printed.
- An unchanged export on `--refresh` stamps an older unit with its map for free, as a metadata-only
  write. A refresh writes `media_lines: []` on a unit with no media, so every older chat unit is
  rewritten once, metadata only, on its next refresh.
- `_write_metadata` takes the map as `media_map` (not `media_lines`, which would shadow the
  module); `None` keeps the stored map, as `documents` is kept. A backfilled map survives a refresh
  that no longer finds the file in the export.
- When the export no longer holds a file the unit has, `_copy_media` keeps it in `documents` and
  linked. Before, a body-rewriting refresh dropped it.
- `_line(..., escape=False)` so a body written before the RC22 escape can still be found.
- The report gains `media_linked`, `media_unlinked` and `media_suffixed`, each with a printed line.

**`import-chat --backfill-media-lines`** (`cli.py`, `importer.main`). For a WhatsApp unit that
has no map it reads the stored body (`<angehängt:>`, `<attached:>`, `(Datei angehängt)`,
`(file attached)`) and writes `media_lines` with `how: body`. Metadata only: no export, no body
rewrite, no model. `--dry-run` writes nothing. A unit that already has a map is left alone, and a
unit where no link is found is written nothing so it stays eligible. It is refused with
`--refresh`, `--reparse`, `--process`, `--from` and `--backfill-fingerprints`
(`refuse_media_lines_backfill`).

**Telegram, only what an export can state.** The backfill does not read a Telegram body: it counts
that unit's files as awaiting the export and names `import-chat --refresh`. Refresh with the
export present is the one way a Telegram map is written.

**Fixtures and tests.** A WhatsApp voice note; Telegram's `message102` renamed
`voice_messages/audio_1@12-03-2024_14-41-00.ogg`; a forwarded voice note, an `<audio file>` line
and a deletable voice note. `tests/test_chat_media_lines.py` (25 tests) and `PINNED` entries in
`tests/test_chat_text_integrity.py`, computed before the change, prove the map moves no body and
no fingerprint.

**Where the build differs from the page.** The spec's `_unique_capped_path` is
`attachments._destination`; its order is factored out as `collision_candidates`, and the chat walk
compares files with `filecmp`. Each export path gets its own copy even when two paths hold
identical bytes (`NAME_2`), so each line keeps its own link; mail's walk would reuse one. Two
refresh tests edit through a reply marker and add eight opening lines, because an edit inside the
first eight messages changes the fingerprint and `--refresh` refuses it.

## What the review found

Two readers went over the uncommitted change and each finding was put to a third to refute.
Three stood; two were fixed, each with a test seen failing first, and one is kept on purpose.

- **A stored `media_lines` that is not a list stopped the whole refresh** with a `TypeError`.
  It is now treated as no map, and the refresh rebuilds it.
- **A file whose bytes changed in the export dropped out of `documents`.** The new bytes came in
  under a new name and the old file, still on disk with whatever was made from it, was no longer
  claimed as the unit's input. A body-rewriting refresh now keeps every stored document the unit
  still holds.
- **Two export paths with identical bytes are two files,** where the page says to reuse the
  first candidate with the same bytes. Kept, and now pinned by a test: one shared copy would be
  one file named by two lines, and then neither line could be linked.

`make test`: 5,012 passed, 31 skipped, 4 xfailed.

## What it deliberately left alone

- **Telegram without the export (path 3, `how: reconstructed`).** Decision 4
  ([DECISIONS #35](../DECISIONS.md)) was open while this was built. `reconstructed_telegram_lines`
  is the seam: it returns `[]`, and those files are counted as unlinked, awaiting the export.
  The owner chose 4a on 21 November 2026, after the build; the next wave fills the seam.
- **The filename-stamp check** (the clock in `audio_1@12-03-2024_14-41-00.ogg`), which waits on
  the owner confirming the clock.
- **Modules 4 and later:** `voice` spans, the index-time lookup, coverage by `how`. Nothing reads
  `media_lines` yet.
- **A real export.** The fixtures' `media_audio_file` and forwarded-voice markup is modelled, not
  checked against one.
