# A transcript belongs to whoever spoke the line

Wave 128: module 4 of [feature 42](../features/42-voice-messages-and-every-sentence-findable.md),
attribution. The owner chose decision 1a on 21 November 2026: a chat voice note is the speaker's own
words. Part of the development log split described in [`docs/waves/README.md`](README.md).
Numbered 124 on its branch `feature-42-audio-converter`; renumbered when it was merged after main's waves 121–124 (21 November).

---

[Wave 126](126-a-voice-note-belongs-to-the-line-that-carried-it.md) recorded which line carried each
chat file and nothing read it; [wave 127](127-a-lone-voice-note-is-found-again-without-its-export.md)
filled the Telegram gap. A transcript in a chat unit still went through the whole-file cutter, which
gave it letter cues and no speaker, so a record quoted from a voice note had no author. Now `index`
reads the map.

## What changed

**`archive/carrying_line.py`** (new). `carrying_line(metadata, file, spans)` returns the chat span
that carried a file and `how` the link was made, or `None`. It takes the span at the entry's
`ordinal` among the body's own chat spans and believes the link only when the span's prefix states
the same minute and the same speaker (for a forward, the forwarder). A map that is no list, an entry
that is no mapping, a field of the wrong type, a `how` no writer writes, a file two entries name:
each is no link, and nothing raises. `passer(envelope)` is the line's prefix name and minute.

**`voice` spans** (`archive/envelope.py`). `SpanKind.VOICE`, and `Span.voice_link` (the `how`, `""`
when no line carries it).

**`analysis/attribution.py`.**
- `source_of(unit_dir, name)` finds a sidecar's source file from the manifest's row, else from the
  sibling its name derives from (`audio_1.ogg.md` -> `audio_1.ogg`), and says whether it is a
  transcript (the row says so, or the source has an audio suffix). It never raises: an unreadable
  manifest is no row, and a failed row over a transcript still on disk falls back to the sibling.
- A transcript is one `voice` span. In a chat it takes the envelope of the line that carried it, or
  an unknown one when no line it agrees with did. For a forward the line's envelope is kept whole:
  the original author is the author, the forwarder the passer. A letter cue is not read ("Hallo
  Anna" is speech).
- A mail's or an imported file's recording takes only whom the model named in it
  (`letter_cues.named_envelope`), passed on by the mail's sender at the mail's time.
- Any other file a chat line carried (a photo's OCR, a PDF) is still a `document` span, and now has
  a passer: the line's speaker at its minute. Before, a chat attachment had none.
- The chat body is cut once, whether the body or only a file a line carried is cited.

**The index** (`index/build.py`, `index/record_roles.py`). `_actors_for` treats a `voice` span in a
chat unit like a `chat` span, so a record quoted from a voice note takes its speaker; a mail's
recording keeps `event.actors`. A `voice` record's source is `voice` in the coverage block, which
gains a line counting the chat voice notes some record cites, once each, by `how` (`export`, `body`,
`reconstructed`) or `unlinked`. `INDEX_VERSION` is unchanged: `span_kind` is text and `how` goes
only into the block.

**A voice note, or a recording sent as a file** (`carrying_line.is_voice_note`). Decision 1a is
about a voice note. A chat line can also carry a recording someone merely sent, and its words are
then not the sender's. The two are told apart by what the export states: a line reading
`<audio file>` carried a file; a file in Telegram's voice form (`audio_N@DD-MM-YYYY_HH-MM-SS.ogg`)
or with the suffix `.opus`, which WhatsApp records voice notes in, is a voice note; anything else
is a file. A recording sent as a file is a `document` span passed on by the line's speaker, with
no speaker from the line, and its records keep the model's actors.

Tests: `tests/test_voice_attribution.py` (14 test functions): a WhatsApp, a Telegram and a forwarded
voice note; no letter cues on a transcript; a photo gaining a passer; a mail's `.m4a` keeping the
model's actors; a link whose line disagrees refused; a voice note no map names unattributed; a
failed `--force` then `index` leaving the span linked; a broken source lookup never unattributing
the unit; the coverage count.

## What the review found

One reader tried to break the change and reproduced one defect; it was fixed with a test seen
failing first.

- **Every transcribed audio file a chat line carried was its sender's own words,** a Telegram
  `<audio file>` included. Anna sending a recording of a meeting became header evidence that Anna
  said it, and the model's actors were overwritten. `is_voice_note` (above) now decides, and a
  recording sent as a file is passed on, not said.

A suspected second one did not hold: a ZIP with an audio member has no transcript row of its own,
so it is never a `voice` span.

## What reads `media_lines` now

At index time, one reader: `carrying_line`, called from `unit_spans`. The writers are the import,
`--refresh` and the backfill (waves 126 and 127), and `carried_forward` reads a stored map to keep
a reconstructed link on a refresh.

## What it deliberately left alone

- **Only a cited file is cut.** `unit_spans` still cuts only the files some record cites, so a
  transcript no record cites has no span. Cutting every file is module 5 (passages).
- **Modules 5 to 8 are not built:** passages and `passages_fts`, the query over them, the marks and
  the player, and the trigram table. Module 9 waits for the owner to name an engine.
- **The doubt about the words** is not recorded on a record; the trust marker is module 7. "Verified"
  on a record from a transcript still means the transcript says it.
- **`Evidence` is unchanged:** the parties keep `headers`; the line's prefix is still the statement.
- **A forwarded WhatsApp voice note is its sender's.** WhatsApp's export does not say a message
  was forwarded, and a forwarded voice note is an `.opus` file like any other, so its transcript
  is given to whoever sent it on. Nothing in the export can refuse it.
- **The `.opus` rule is from WhatsApp's known naming, not from a real export.** A voice note in
  another container would be read as a file sent (passed on, speaker unknown), never the reverse.
- **A recording sent as a file has source `document`,** not `voice`, in the coverage block.
- **No real transcript, no real export.** The tests use a fake transcript beside modelled exports.
- **Wave 127's open wrong link** (a captioned voice note beside another speaker's `<voice message>`
  line) carries through: a `reconstructed` link is counted as such in the block.

`make test`: 5,062 passed, 31 skipped, 4 xfailed.
