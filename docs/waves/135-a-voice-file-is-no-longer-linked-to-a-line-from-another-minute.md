# A voice file is no longer linked to a line from another minute

Wave 135: the filename-stamp check that [wave 127](127-a-lone-voice-note-is-found-again-without-its-export.md)
left as a seam (`stamp_contradicts`), now read, and a second refusal beside it. Part of the development
log split described in [`docs/waves/README.md`](README.md).
Numbered 131 on its branch `feature-42-audio-converter`; renumbered when it was merged after main's waves 121–124 (23 November).

---

## What was true before

`stamp_contradicts` returned `False` and nothing read it, because the clock of the stamp in
`audio_N@DD-MM-YYYY_HH-MM-SS.ogg` was unknown. A captioned Telegram voice note beside another
speaker's `<voice message>` line whose file the unit lacks was linked to that other speaker's line
(`how: reconstructed`): the known wrong link wave 127 named, which only the stamp could refuse.

## The owner's confirmation and ranking

On 22 November 2026 the owner was asked which clock the stamp is on (local time or UTC, send time
or export time) and answered: "Es ist die Ortszeit des Sendens", the local time of sending. The
answer does not say whose local time: the sender's, the exporter's or the archive's declared zone.
The code reads it as the declared `time_zone`'s wall clock, the clock the line's minute is on
(`importer._line` writes `_wall(sent_at, zone)` with `%H:%M`). Whether a real export writes the
stamp on that clock is **not verified**.

The owner ranked the two ways to be wrong: a voice note linked to the wrong speaker is the worst
outcome; a refused correct link is second worst, because a refused file stays unlinked, is counted
(`MediaLinesBackfillReport.awaiting_export`) and is found again from the export.

## What changed

Four rules, all in `acquire/chat/media_lines.py`. The first version of this wave allowed a minute
of tolerance and read nothing else; the review below showed that did not close the wrong link, and
the rules here are the ones the code has after the fixes.

- **The stamp must have the line's minute. No tolerance.** `stamp_contradicts(file, minute)`
  parses the stamp, drops its seconds and contradicts when date, hour or minute differ from the
  line's. The line is the send time floored to the minute (`importer._line`) and the stamp is that
  same time to the second, so an honest stamp has exactly the line's minute and there is nothing to
  absorb. A stamp one minute off, or a day off, contradicts. Both sides are naive wall-clock values:
  the machine's zone, offsets and a DST change do not enter. The name must be wholly in Telegram's
  voice form (`fullmatch`): a path prefix, junk before `audio_` or a trailing newline contradicts
  nothing, and a name whose stamp is no date (31 February) or a line minute that is no date also
  contradicts nothing, so the link is decided as it was.
- **A line of another speaker in the same minute refuses the link.**
  `reconstruction_refused(file, minute, speaker, body)` adds this to the stamp check, and only when
  the stamp is readable and names the line's minute. Any own line of another speaker counts, of any
  kind: a captioned voice note reads as an ordinary text line, so such a line could be the one that
  carried the file, and a minute-only line cannot tell two speakers apart inside the minute. A
  line of the same speaker is no candidate. `reconstructed_telegram_lines` returns `[]` when it
  refuses.
- **A refresh drops a stored reconstructed link that now contradicts.** `carried_forward` calls
  `reconstruction_refused` for each stored `how: reconstructed` link it would keep and drops the
  ones refused, so a link made before this wave, or under a body that has since gained another
  speaker's line in that minute, is not carried. A dropped link counts for nothing in
  `media_carried`. A link the export stated (`how: export`) is never touched by the stamp.
- **The refusal is counted and printed where every Telegram refusal is.** The file is counted in
  `awaiting_export`, and the line printed for it now says why the body may have tied the file to
  one line and was still refused: the body alone does not settle which line carried each file
  (its lines read only `<voice message>` and the like), or the file name's time or another
  speaker's line in the same minute argues against the one line; the line is found again with
  `import-chat --refresh --from EXPORT`. It is still one print.

## What the review found

An adversarial review of the first version (a one-minute tolerance, nothing else) ran its probes
in a scratchpad outside the repository (`review-stamp/`); every figure below is the reviewer's own
run. A fix agent then answered them test-first where the finding was a defect. This docs pass read
the code after the fixes for each claim and ran only `tests/test_bugs_tally.py`; the fix agent's
`make test` ended `5368 passed, 31 skipped, 4 xfailed`, exit 0. The reviewer's own run of the tree
before the fixes: `5347 passed, 31 skipped, 4 xfailed`.

- **F1. Wave 127's wrong speaker was still linked whenever the other speaker's `<voice message>`
  line was within about two minutes of the captioned voice note.** Important, reproduced. A real
  import: Anna's captioned voice note at 14:41:20 with stamp 14-41-20, Bob's voice note a few
  seconds later whose file the export lost; the map was stripped and `run_media_lines_backfill`
  run. At a delay of 10 s and of 40 s the file was linked to Bob (at HEAD, before the wave, all
  four delays linked to him); at 100 s and 160 s it was refused. The existing test used a gap of
  two minutes (14:41 against 14:43) and so missed the usual case: a reply that close is common.
  **Fixed:** the same-minute rule above, and the stamp no longer tolerates a minute, so a gap of
  one minute is refused by the stamp and a gap inside the minute by the second speaker's line. Test
  cases at gaps of 0, 1, 2 and 5 minutes, and three kinds of other-speaker line. The fix agent
  saw the 0 and 1 minute cases fail first.
- **F2. An export made with its clock in another zone has every correct reconstructed link
  refused.** Important, reproduced, **not fixed**. If the stamp is on the exporter's clock and the
  exporter was not on the declared zone, stamp and line differ by whole hours. The unit does not
  store the export's offset (titles keep their stated offset, DECISIONS #32, but the stamp has
  none), so the reconstruction cannot correct for it. Reviewer's runs on 241 lone voice notes:
  titles and stamps on the Tokyo clock with Berlin declared, 0 of 241 linked, all counted
  awaiting the export (HEAD: 241 of 241); with London as the export zone, 0 against 241. The
  fix agent added a test that a stamp exactly one hour off is refused and counted, as a recorded
  cost. This is the second-worst outcome by the owner's ranking and was accepted: see "What it
  still does not solve".
- **F3. The docs said the wave 127 wrong link was gone for good.** Important, reproduced: README.md,
  UPDATING_ARCHIVE.md, feature 42 and the first text of this wave's timeline entry said a
  captioned voice note beside another speaker's `<voice message>` line "is no longer linked to
  it", and this page dropped wave 127's warning, while F1 showed the link still made. **Fixed in
  this pass:** each statement now says what the code does, including what it still gets wrong.
- **F4. The stamp was read from names outside the voice form.** Nit, reproduced. `_STAMP` was used
  with `search()` and a `$` anchor, so a path prefix, junk before `audio_`, `../` or a trailing
  newline was read, and `stamp_contradicts('fooaudio_1@12-03-2024_09-41-00.ogg', '2024-03-12 14:41')`
  returned True. No production caller was affected: `reconstructed_telegram_lines` checks
  `TELEGRAM_VOICE_FILE.fullmatch` first. 26 hostile names (100,000 characters, Arabic-Indic and
  fullwidth digits, NUL, month 13, hour 24, year 9999) and 5 bad line minutes crashed nothing.
  **Fixed:** `fullmatch`, no `$`; tests for the path, `../` and trailing-newline names.
- **F5. A stamp refusal printed a reason that was not the real one.** Nit, reproduced. The shared
  line said the body alone "does not tie each to one line", but for a stamp refusal the body had
  tied the file to one line and the stamp refused it. **Fixed:** the line now names both causes
  (above). Only the backfill test pins it.

What the review confirmed held, on matching clocks: over 241 generated lone voice notes (seconds 0,
30 and 59, midnight, new year, the leap day, every Europe/Berlin and America/New_York DST change in
2001-2030 including both readings of the repeated hour), HEAD and the tree each linked 241 of 241,
each matching the export-made link on file, ordinal, minute and speaker, byte-identical under three
machine zones. That run was of the first version; the no-tolerance rule asks of the stamp exactly
what those fixtures give it, and no probe was re-run on the fixed tree: the unit tests cover it.

The shift measurements (reviewer's runs, 241 notes, stamp moved from the send time, under the first
version's one-minute tolerance): 59 s and 60 s later, and 60 s earlier, all kept; 61 s later 158
kept; 119 s later 129 kept; 61 s earlier 112 kept; 120 s and 300 s later, none kept (all counted
awaiting). So the first window was between one and two minutes and depended on the second within the
minute, which is the reason the tolerance is gone: the stamp and the line are the same instant, one
floored and one not.

### Not checked

From the reviewer's not_checked:

- No real Telegram export was read.
- Not verified: which clock the file stamp uses (exporter, sender or declared zone), and whether the
  stamp is the message date or can lag it, which decides whether a real gap of a minute or more
  happens. The reviewer's reading of how Telegram Desktop names files is from memory, not a source
  checked.
- `make testdata` and an end-to-end run were not made: the free commands do not cover a chat
  import, and `import-chat` is on the do-not-run list. The importer was exercised only through
  `run_chat_import` and `run_media_lines_backfill` in tmp dirs, as the existing tests do.
- The first version's `carried_forward` keeping a contradicted stored link was confirmed by reading
  the code and a pinned test, not by a probe; that behaviour is now replaced (above).
- The index was confirmed untouched only by the diff (`src/` changes in `media_lines.py` only) and
  `INDEX_VERSION`; no index was built.

### The fixes were re-checked

A further verify agent re-ran the reviewer's probes against the fixed tree; the figures are its own
runs.

- **No correct lone link is lost on matching clocks:** 241 of 241 links, each equal to the export's
  own link, under machine zones UTC, America/Los_Angeles and Asia/Tokyo, for declared zones
  Europe/Berlin and America/New_York; the maps are byte-identical across machine zones.
- **Wave 127's wrong link, through a real import in a temporary directory:** at gaps of 0, 10, 20,
  39, 40, 60, 100, 120, 160 and 300 seconds no link is made and the file is counted.
- **A random search of 3,000 generated one-unit exports:** 0 links to the wrong speaker (the commit
  before this change made 261 in the same 3,000, all refused now), 509 correct links, 2,443
  refused. No link is correct now that was not correct before.
- **The cost, measured:** of 827 units where a correct link was possible, 318 are now refused. In
  178 another speaker's text line shares the minute, which could be a captioned voice note, so the
  refusal is needed. In 140 the only other line in the minute could not have carried a voice file
  (a system note, a `<photo>` line, another speaker's voice line the export says it left out).
  Those 140 are **avoidable and not yet avoided**; the next change narrows the rule.
- **Shifted stamps:** 121 of 121 linked within the minute; 18 of 18 refused at 60, 61 and 120
  seconds either way.
- **A refresh** drops a stored reconstructed link that contradicts and keeps a link the export
  stated.
- **Still there, older than this change:** when the carrier is captioned and the same speaker has a
  `<voice message>` line in that minute whose file the export lost, the file is linked to the wrong
  line of the right speaker (48 of the 3,000; 186 before). The line has no second to tell the two
  apart.

The suite ran `5368 passed, 31 skipped, 4 xfailed`, exit 0, for that agent and again for the main
session. The owner then asked for links to the second wherever the second exists; that is the next
change, and it is what can tell two lines of one minute apart.

## What it still does not solve

- **An export made on another zone's clock loses every reconstructed link.** The owner's answer
  "Ortszeit des Sendens" was read as the declared zone's clock. Whose local clock a real export uses
  is unverified. If it is the exporter's and the exporter was elsewhere, each correct link is refused
  and its file waits for the export (F2). A stamp exactly one hour off, from a DST difference, is
  refused the same way.
- **A reply by another speaker in the same minute as a voice note costs that note's link.** The
  second-speaker rule cannot tell a caption from a reply, so a correct link is refused when anyone
  else has a line in the minute. This includes a `(system)` note, which cannot carry a file: it is
  read as another speaker because the prefix reads its speaker as `(system)`. Excluding it is a
  one-line change that the owner has not been asked about.
- **A stamp that is no date still links as before.** A stamp such as 31 February is unreadable, so
  neither rule runs and the file is linked as it was before this wave.
- **No real export was read.** The rules rest on the owner's answer and the fixtures' naming.

## What it deliberately left alone

- **A link the export stated is never dropped by the stamp.** A stated link is the export's own
  evidence; the stamp refuses a guess, not a statement.
- **A link already stored is not re-derived by `--backfill-media-lines`** (a unit with a map is
  left alone). A wrong link made before this wave stays until a refresh that reaches
  `carried_forward`, or `import-chat --refresh --from EXPORT`, which restates it from the export.
  Both are commands for the owner to run.
- **Tolerance, any amount.** Considered in the first version and removed: it let wave 127's wrong
  link through exactly where a reply is likeliest. The cost is F2.
- No change to the index: it reads the stored map through `archive/carrying_line.py` and a changed
  map is not a changed row layout (`INDEX_VERSION` 17 stays). No prompt, schema or model change.

Tests are in `tests/test_chat_media_lines.py`.
