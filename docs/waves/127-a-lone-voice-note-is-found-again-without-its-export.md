# A lone voice note is found again without its export

Wave 127: the Telegram reconstruction of [feature 42](../features/42-voice-messages-and-every-sentence-findable.md)
§3, path 3, which [wave 126](126-a-voice-note-belongs-to-the-line-that-carried-it.md) left as a seam.
The owner chose decision 4a on 21 November 2026. Part of the development log split described in
[`docs/waves/README.md`](README.md).
Numbered 123 on its branch `feature-42-audio-converter`; renumbered when it was merged after main's waves 121–124 (21 November).

---

Telegram writes every voice note as `[t] Anna: <voice message>`, and the export folder
(`voice_messages/`) is copied flat, so once the export is deleted nothing in the unit says which
line carried which file. Decision 4a is to rebuild the link only where nothing contradicts it:
unknown beats a guess. Before this wave `import-chat --backfill-media-lines` counted every file of
a Telegram unit as awaiting its export.

## What changed

**`reconstructed_telegram_lines`** (`acquire/chat/media_lines.py`). It links a file only when all
of these hold:
- exactly one own line reads `<voice message>`, and no own line reads `<audio file>`;
- `documents` lists exactly one audio-suffixed file, the folder holds that file and no other
  audio file, and its name is Telegram's voice form `audio_N@DD-MM-YYYY_HH-MM-SS.ogg`
  (`_lone_audio_file`, `TELEGRAM_VOICE_FILE`).

The one link has `how: reconstructed`, and `source` and `message_id` empty: the export path and
the message id are what only the export states. A line reading `<voice message, not included in
the export>` carried no file and contradicts nothing.

**`stamp_contradicts`** is a seam that returns `False` and is not read by anything that decides a
link. The stamp in the file name is on a clock the code does not know: the body's minute is on the
declared zone's clock, and reading Telegram's stamp early could refuse every correct link. When the
owner confirms the clock on one real export, this compares the two.

**`carried_forward`** (`media_lines.py`, called from `importer.py` in both refresh branches). A
refresh whose export no longer holds the voice file computes no link for it, and writing that map
would drop the only link the unit had. A stored `reconstructed` link is kept when the computed map
neither names its file nor links its line, the unit still holds the file, and the line at its
ordinal in the body still reads `<voice message>` (or the not-included form) at the same minute by
the same speaker. The export's own link always wins. On the branch that rewrites the body, the
stored ordinal counts lines of the body just replaced, so the link is kept only when the rewrite
left every own line where it was: as many lines, each by the same speaker at the same minute
(`_same_lines`, given the old body as `before`). Any line added, removed or moved drops the link.

**The backfill's report** (`MediaLinesBackfillReport.reconstructed`, `_is_telegram`). Reconstructed
links are counted apart from `linked` (WhatsApp, `how: body`), and printed as `Reconstructed N
Telegram voice note(s) among them` (`Would reconstruct` on a dry run). The files still awaiting the
export are the Telegram files not reconstructed.

**The import report** (`ImportReport.media_carried`, `_count_links`). A carried link is neither
linked from the export nor unlinked, so `_count_links` counts it apart and the run prints
`Kept N reconstructed link(s) (media_lines): the export no longer names the file, the unit still
holds it, and its line still reads as a voice note at the same minute by the same speaker.`

Tests are in `tests/test_chat_media_lines.py` (14 test functions added).

## What the review found

Three readers went over the uncommitted change; they found five things. The main session fixed four,
each with a test seen failing first.

1. **A listed audio document the folder no longer holds was silently dropped,** so the one file that
   was left could be tied to another speaker's line. Reconstruction now refuses
   (`_lone_audio_file` requires the folder's audio files to equal the listed ones).
2. **An audio file lying in the folder but not listed in `documents` could become the link.** Only a
   listed file is linked now; an unlisted one refuses.
3. **A carried-forward link was counted as linked from the export,** which printed `-1
   reference(s) stay unlinked`. Carried links are counted apart (`media_carried`) and printed on
   their own line.
4. **`carried_forward` accepted a boolean ordinal** (`True` is an `int`). It now requires
   `type(ordinal) is int`.

The fifth is not fixed, and is stated under the next heading.

A fourth reader then tried the fixed code and reproduced one more, fixed the same way:

5. **A carried-forward link landed on another message when the burst's lines moved.** A refresh
   that rewrote the body put the link back by its stored ordinal. With the voice note's message
   deleted from the export, or a line before it deleted, the line now at that ordinal could be
   another voice note by the same speaker in the same minute, and the file was linked to it and
   printed as kept. The link is now carried across a rewrite only when no own line was added,
   removed or moved; two tests failed on the earlier code and pass now.

## What it deliberately left alone

- **A captioned Telegram voice note beside another speaker's line.** A voice note with a caption
  replaces the `<voice message>` placeholder with the caption. Beside another speaker's
  `<voice message>` line whose file the unit lacks, the unit holds one audio file and one
  `<voice message>` line, so the file would be linked to the wrong speaker. Only the stamp in the
  file name could refuse it, and `stamp_contradicts` is not read until the owner confirms on one
  real export which clock Telegram writes the stamp in. This is a known wrong link, not a theoretical
  one, until that is done.
- **The filename-stamp check itself,** for the reason above.
- **A reconstructed link after any other change to the burst.** A refresh that adds or removes a
  line in the burst drops the link even when the voice note's own line is still there: the old
  ordinal no longer says which line it was. The file is then counted as awaiting the export.
  A line removed and another added by the same speaker in the same minute, in the same refresh,
  would still pass `_same_lines`; that was judged too unlikely to build for.
- **More than one voice note in a burst.** With two `<voice message>` lines or two audio files,
  nothing says which is which, and the unit stays unlinked and counted. The export, through
  `--refresh`, is the way to link them.
- **A real export.** The fixtures model Telegram's naming; nothing was checked against a real one.
- **WhatsApp.** Its path (`how: body`) is unchanged.

`make test`: 5,062 passed, 31 skipped, 4 xfailed (the count includes wave 128).
