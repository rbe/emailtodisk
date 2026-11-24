# A record read from a transcript did not say so

Wave 132: module 7 of [feature 42](../features/42-voice-messages-and-every-sentence-findable.md),
"Saying where a sentence came from". Part of the development log split described in
[`docs/waves/README.md`](README.md).
Numbered 128 on its branch `feature-42-audio-converter`; renumbered when it was merged after main's waves 121–124 (23 November).

---

After [wave 128](128-a-transcript-belongs-to-whoever-spoke-the-line.md) and
[wave 131](131-a-search-for-what-anna-said-no-longer-finds-what-was-said-near-her.md) a voice
note's words were attributed and found, and the index knew they were a machine's hearing: a
passage carried `from_transcript` and `suspect`, and a record's document carried `transcribed`.
Nothing a person reads said so. `report` counted a record citing a transcript as *text layer*, the
same as one citing a PDF's own text, so its percentage of OCR records was against a denominator
that held speech. `unit_summary.md` and the timeline cited `note.ogg.md` as they cited any sidecar.
`query` and the workshop printed no mark, and an audio file opened in the workshop was fetched
and printed as text in a `<pre>`. This wave puts the origin where it is read, and lets the
workshop play the recording.

The module was built in the working tree by two agents and is **not committed**; the figures below
are theirs, not re-run by the docs pass, except where it says otherwise.

## What changed

**`report`** (`analysis/report.py`). `ReportData.records_from_transcript` counts a record whose
cited sidecar is a machine transcript of audio. The rule is attribution's `source_of` (a manifest
row that says `transcribed`, or a source with an audio suffix), so a sibling audio file with no
manifest row counts too. Transcript records no longer count as `records_from_text_layer`, and the
percentages' denominator is `records_from_ocr + records_from_transcript + records_from_text_layer`.
The text report prints a `-- from a transcript` line beside the OCR one, padded the same way, with
the percentage and "machine-heard speech, not the audio itself". A record citing a ZIP's sidecar
stays text layer (its row does not say `transcribed` and its source is not audio), but it is
counted apart as `records_from_zip_with_audio` when the row lists `transcribed_members`
(`attribution.heard_inside`), only among records that land in the text layer. The note under the
counts is printed only when that count is above 0: "(text layer includes N record(s) from ZIP
sidecars with audio inside: ZIP members are not split out)". The JSON gains
`verification.records_from_transcript` and `verification.records_from_zip_with_audio`.

**`render`** (`analysis/render.py`, `shards.py`, `pipeline.py`). A record citing a transcript has
its `source:` line end with an em-dash, "machine transcript of" and the audio file's name in a code
span (for `audio_1.ogg.md`, the name `audio_1.ogg`), in `unit_summary.md` and in the timeline
shards. `render` stays pure and reads no files: the folder is read by
`pipeline._derived_in`, which uses `source_of` and hands the renderers a mapping of cited file to
`"transcript"` (`DERIVED_TRANSCRIPT`; any other value marks nothing, except
`DERIVED_CONTAINS_TRANSCRIPT`, below). `render_email_summary` takes it as `derived`.

A third state came with the review (M7-3): a ZIP's sidecar whose row lists `transcribed_members`
and is not itself `transcribed` ("mixed": machine-heard members beside written text). `_derived_in`
maps it to `contains_transcript` (`attribution.heard_inside`, a sibling of `source_of`, which is
unchanged), and the `source:` line ends "— may be a machine transcript (audio inside `voices.zip`)"
where the audio-file name is the ZIP's own. `format_event` and `format_action_item` take it as
`audio_inside`, and `DerivedFiles.audio_inside` carries it for the timeline. The timeline holds records of many units, and two units can share a folder name
and a file name, so it takes a `DerivedFiles`, keyed by the analysis object as `WhoSaid` is; a unit
not added to it is rendered unmarked. `format_event` and `format_action_item` take the audio file's
name as `transcript_of`. The name shown is the cited sidecar's name without its `.md`; it is not
read from the manifest's `source_file`. It is set in a code span, as the `source:` line already
sets a hostile file name. `summarize` writes the mark into each `unit_summary.md` it writes, and
since the review (M7-2) its end-of-run timeline passes `derived` too: a local `keep(unit_dir,
analysis)` in `pipeline.py` fills a `DerivedFiles` at each place a unit is kept, so a `summarize`
that reuses every analysis no longer drops the mark a `render` wrote. It still passes no `said`:
`said:` lines come at the next `render` (wave 95's reason, which does not carry over to `derived`,
as `_derived_in` reads the manifest only and cuts no text). A unit whose folder cannot be read is
rendered unmarked (`_derived_in` never raises).

**`query` and the workshop** (`index/unit_view.py`, `index/timeline.py`, `index/query.py`,
`serve/static/corrections.js`, `query.js`, `app.css`).

- A unit's detail gives each file `transcribed` and each event and action item `from_transcript`,
  read from the folder by `source_of`, as `edited` is. The timeline sets `from_transcript` beside
  `from_edited_text`, from `documents.transcribed`.
- `query` marks a record `from a transcript` beside `from hand-corrected text`. A passage's line
  now ends with its marks: `· from hand-corrected text`, `· from a transcript`, and
  `· possibly not speech`, which appears only on a transcript passage the manifest flagged
  `suspect`. A passage from a mail body carries none.
- `reviewBadges` gains a "from a transcript" badge. A new `passageBadges` gives a passage in a
  query hit list its own three badges, since `reviewBadges` appears only in the unit view and the
  timeline. The hit list shows the first passage only, so only that one carries badges. The
  record lists of a query result (`renderRecordHits`, `matchedRecords`) now show `reviewBadges`
  too (M7-1), and `reviewBadges` reads the query JSON's key `from_hand_corrected_text` as well as
  the unit view's `from_edited_text`.
- The third state (M7-3) reads "may be from a transcript" in the same places: `may_be_transcript`
  in the unit view (files, events, action items), the timeline records, `EventHit` and
  `PassageHit` and so in the query JSON, and in the text output. It is shown only where
  `from_transcript` is not. The index keeps it in the existing `documents.transcribed` column as
  **2** (`schema.TRANSCRIBED_MIXED`), written by `build`; 1 stays "a transcript", and anything that
  reads the column must test `== 1` for that (`passage_rows` does). The passage's own label stays
  `attachment`, not `transcript`; only the mark is added. An index built before this change has no
  2s until `index` is rerun, so its ZIP records and passages stay unmarked until then (the unit
  view reads the folder and is marked at once).

**The player** (`index/unit_view.py`, `serve/http.py`, `static/query.js`).

- `_file_kind` returns `audio` for the ten suffixes of `AUDIO_TYPES`; a `.ogg.md` sidecar is still
  a `sidecar`. `unit_file` maps them explicitly (`.ogg`, `.oga` and `.opus` to `audio/ogg`, `.m4a`
  to `audio/mp4`, `.mp3`, `.wav`, `.aac`, `.flac`, `.amr`, `.caf` as the page listed), before it
  asks the platform's table, because that table lacks several of them on some machines.
- `/api/file` answers one `Range: bytes=a-b`, `a-` or `-n` with 206 and a `Content-Range`, reading
  the window by seek and not loading the file. An end past the file's is clamped; a start at or past
  the end, and `bytes=-0`, get 416 with `Content-Range: bytes */size` and an empty body, sent with
  the file's own content type (not JSON; M7-HTTP-3). A header it cannot read as one range
  (malformed, several ranges, `bytes=5-2`, `bytes=--3`) is no range: the whole file, 200. The
  grammar is ASCII digits, at most 18 per number, and only space or tab as whitespace, matched
  against the whole header (`fullmatch`): a longer number, an Arabic-Indic digit or a no-break
  space is no range (M7-HTTP-1, -2). Even `bytes=0-<19 digits>` is whole file, not clamped. `unit_file(root, path, range_header=None)` takes the raw header and parses it
  (`parse_byte_range`); the handler maps its answer to the status. Path confinement and the
  unit check run first and are unchanged, so a traversal path with a `Range` header is still a 400.
  The Content-Security-Policy and `Cache-Control: no-store` stay on every one of these answers.
- `Accept-Ranges: bytes` is sent on every file except HTML. HTML is excluded from ranges because its
  bytes are rewritten before they are sent, so a window over them would not mean what the client
  thinks.
- `showFile` renders `<audio controls preload="metadata">` from `/api/file`, with a download link
  beside it. If the element's `error` event fires, the player is removed and "This browser cannot
  play this audio." is put before the file name and link; the listener acts only if the player is
  still connected, and writes to the note element captured in the same render (M7-JS-1).

**`diag`** (`diag/machine.py`, `diag/bundle.py`). `speech_facts` gives a "Transcription" block
after the Machine block: the engine, whether `whisper-cli` and `ffmpeg` are found, `whisper-cli`'s
version, the model as its file name and size in bytes, and whether voice activity detection is
set. The version is a number only: `_whisper_version` runs `whisper-cli --version` with
`timeout=5` (`state.run_command` and the runner now take an optional `timeout`) and records the
first dotted number found on a line containing "version", never the line; a time-out, an OS error,
a non-zero exit or no match is "unknown". The VAD fact is "off" when no model is configured, "on"
only if that file exists, otherwise "model not found", with no name or path. It records no path,
so redaction is unchanged. Programs are looked up through the speech
layer's own `state.which` and `state.runner`, so tests fake them. `whisper-cli` and its version are
asked for only when the engine is `whisper.cpp`.

**`make check-deps`** already listed `whisper-cli` (module 2); the `make help` line now names the
full list (ffmpeg, whisper-cli, ollama, tesseract, poppler).

**Tests.** Four new files, 72 tests as collected by the docs pass (6, 9, 49 and 8; the fourth,
`tests/test_zip_transcript_marks.py`, is the review's: attribution, summary line, summary and shard
written by `render`, unit view and timeline, a ZIP without audio unmarked, query record and
passage, JS badges, the report note). The first three, as first written: `tests/test_render_derived.py`
(the `source:` line in a unit summary, no mark without a mapping, the timeline marking only the
units it was told about, `render_mailbox` writing both, a non-transcript PDF unmarked),
`tests/test_transcript_marks.py` (unit view, timeline, query output with and without a suspect
passage, the two badge functions under node) and `tests/test_serve_audio.py` (kinds, content types,
200, 206 and 416 cases, malformed headers, no `read_bytes` on a ranged request, a traversal with a
`Range` header). Three tests in `tests/test_report.py` (transcript counted apart, ZIP sidecar kept
as text layer, one denominator, a sibling audio file with no row) and three in `tests/test_diag.py`.
`tests/test_workshop_roles.py` lists the new timeline fields (`from_transcript` and, after the
review, `may_be_transcript`). The builders saw the report tests, the
marks tests and the audio and diag tests fail before the code, except the `<audio>` text check in
`test_serve_audio.py`, which was written after it, and the five render tests, which were not re-run
against the old code. The builders' `make test` line before the review was `5231 passed, 31
skipped, 4 xfailed in 133.66s`, exit 0; the fix agent reports `5252 passed, 31 skipped, 4 xfailed in
128.74s`, exit 0, after the fixes (neither re-run by the docs pass, which ran only
`tests/test_bugs_tally.py`).

## What the review found

Two reviewers read the uncommitted module, one on the marks (report, render, query, unit view,
timeline, workshop lists) and one on the server, the player and `diag`; a fix agent then answered
the findings. Reproductions are the reviewers' own probes (a scratchpad, not in the repository). The
figures are theirs and the fix agent's; the docs pass read the fixed code for each claim below and
ran no probe.

**The marks reviewer** reproduced the builders' main claims: `records_from_transcript` counts
exactly the records citing a transcript sidecar (a row saying `transcribed`, a sibling audio file
with no row or a failed one, a hand-corrected transcript, action items), nothing twice, the
denominator holds at zero; `render` stays pure (a monkeypatched `Path.read_text`/`is_file` saw no
calls) and with no `derived` its output is byte-identical to before; `from_transcript` and
"possibly not speech" are set where they should be, and a chat voice note and an audio file
attached to a mail are both marked. The full suite then gave 5231 passed, 31 skipped, 4 xfailed; on
a copy of f052b2b, 7 of the 8 `test_transcript_marks.py` tests and all 3 new report tests fail and
`test_render_derived.py` fails to collect.

**The server reviewer** ran each check against the working tree. Byte ranges `a-b`, `a-`, `-n`, an
end past the file, a suffix larger than the file, whitespace and upper-case `BYTES=` give 206 with
the right bytes, `Content-Length`, `Content-Range` and `Accept-Ranges`; the 416 cases carry
`bytes */size`; HEAD matches GET; the CSP, nosniff and no-store headers stay on every answer.
Traversal still gets 400 and a symlink out of the unit 404, with or without `Range`; HTML stays out
of ranges. A plain GET of pdf, html, htm, xhtml, svg, txt, json, png, bin and `message_body.txt`
was compared with f052b2b: status, body, content type and every header the same, except the new
`Accept-Ranges: bytes` (and a ranged request now gets 206 or 416 where it got 200). In headless
Chromium over 127.0.0.1 with a synthetic unit a WAV plays and reports 20 s, seeking to 15 s works
(the server log shows the follow-up `bytes=294912-`), a file name built to inject HTML into the
player and the link stays escaped, and a broken mp3 falls back to the "cannot play" note.
`test_serve_audio.py`, `test_diag.py`, `test_serve_hardening.py` and `test_serve.py`: 140 passed;
`test_serve_audio.py` against the f052b2b code: 25 failed, 16 passed.

Findings, each with what was done (the fix agent's account; code read by the docs pass):

- **M7-1 (defect). The workshop's query record lists showed a transcript's quote with no mark.**
  `renderRecordHits` and `matchedRecords` never called `reviewBadges`; only `passageWho` had a
  badge, so a query without `--text` (`--said-by`, say) showed no transcript mark, while the CLI
  did. "From hand-corrected text" was missing from the same lists, which is older. Reproduced under
  node with a copy of `static/` and a hit with `from_transcript: true`. **Fixed**: both lists call
  `reviewBadges` (`query.js`); `reviewBadges` also reads the query JSON's
  `from_hand_corrected_text`; the three functions are exported for a node test
  (`test_the_workshop_record_lists_carry_the_review_badges`, seen failing).
- **M7-2 (spec gap). `summarize`'s end-of-run timeline dropped the mark `render` had written.**
  Reproduced: after `render_mailbox`, a `process_mailbox_timeline` with the provider stubbed out
  ("0 analyzed, 1 reused") left no shard containing "machine transcript of". The docs had recorded
  this as a limitation; the reviewer questioned the reason, as `_derived_in` reads the manifest
  only. **Fixed**: the call passes `derived`; `said` stays out
  (`test_a_summarize_after_a_render_keeps_the_mark_in_the_timeline`, seen failing).
- **M7-3 (spec gap). Machine-heard speech inside a ZIP was unmarked everywhere but the report
  note.** `source_of` says not transcribed for a ZIP's sidecar, so the summary, timeline, unit view,
  query record and passage showed it as written text. Reproduced with a mail holding `voices.zip`,
  the sidecar `voices.zip.md` and a row with `transcribed_members`. **Fixed** as a third state,
  "may be" (see What changed): `heard_inside`, `contains_transcript`, `may_be_transcript`,
  `documents.transcribed = 2`. Eight tests in `tests/test_zip_transcript_marks.py`, which failed at
  collection (ImportError), so each was not seen failing alone.
- **M7-4 (nit). The ZIP note was printed in an archive with no ZIP.** Reproduced on a body-only
  unit. **Fixed**: counted as `records_from_zip_with_audio`, printed only above 0 (test in
  `test_report.py`; the existing ZIP fixture now carries a transcribed member).
- **M7-5 (nit). `passageWho` badges only `passages[0]`.** Read from the code, not run. **Left
  alone**: the builder had disclosed it, and the hit list shows the first passage only. A hit whose
  first passage is the mail body and a later one a transcript shows no badge.
- **M7-DIAG-1 (defect). `whisper-cli --version` had no time-out**, so a hanging binary blocked
  `diag` (a fake `sleep 30` was still running at 12 s). **Fixed**: `timeout=5` through
  `state.run_command` and the runner; a time-out gives "unknown" (test seen failing: `timeout` was
  `None`).
- **M7-DIAG-2 (defect). The version fact was a program's line, recorded as printed**, so a build
  path or user name reached the bundle (redaction shortens only `~`), and `error: unknown argument:
  --version` counted as the version when the program exited 0. Reproduced with fake binaries.
  **Fixed**: a dotted number only, and "unknown" on a non-zero exit, an OS error or no match. The
  fix agent did not see the version-number test fail before the change (a `-x` run stopped at the
  first).
- **M7-DIAG-3 (nit). VAD read "on" for a configured file that does not exist.** Reproduced.
  **Fixed**: "on" only if the file exists, else "model not found", with no file name (the brief
  said "name only"; one line in `_vad_fact` if the name is wanted). Not seen failing first, as
  above.
- **M7-JS-1 (defect). A late audio `error` put "cannot play" on the next, playable file.** The
  listener looked up the note when the error fired. Reproduced in headless Chromium by clicking
  `broken.mp3` then `voice.wav` in one task: 3 of 3 tries. **Fixed**: act only if the player is
  connected, and use the note captured in the same render (a node race test, seen failing). Not
  re-run in a browser.
- **M7-HTTP-1 (defect). A `Range` start of thousands of digits gave 500** (`int()` over Python's
  limit; no CSP or no-store headers on that answer); f052b2b gave 200. **Fixed**: at most 18
  digits, else no range.
- **M7-HTTP-2 (nit). Arabic-Indic digits and no-break spaces were accepted in `Range`.** **Fixed**:
  `re.ASCII`, space and tab only, `fullmatch`. The tab test passed from the start.
- **M7-HTTP-3 (nit). The 416 went out as `application/json` with an empty body.** **Fixed**: the
  file's own content type.
- **M7-HTTP-4 (nit). A range without an end reads its whole window into memory**, and `bytes=0-`
  is the first request a browser sends for media. Measured by the reviewer on a 200 MB `.ogg`
  (peak RSS rise): no range 200 MB, `bytes=0-` 200 MB, `bytes=104857600-` 100 MB, `bytes=0-1023`
  0 MB. No worse than the plain GET before. **Left alone**: no cap on the window was added. The
  claim above that a range is read "by seek and not loading the file" holds for a small window
  only.

**Not checked.** The marks reviewer: no browser, no CSS (the JS was checked under node with a
copied `static/`); no range or audio playback and no diag (outside its lens); nothing on a real
archive and nothing from the do-not-run list (`process_mailbox_timeline` ran in a temporary
directory with the provider stubbed); NFD/NFC differences between a cited name and the manifest
key; subfolder names in the unit view's `heard` set (only `_derived_in` was probed for them);
quoted copies where copy detection links a reply to its original; `test_render_derived.py` before
the code is collection-only. The server reviewer: not the full `make test`; Chromium only, not
Safari or Firefox, and not a codec that fails after its metadata has loaded; no real `whisper-cli`
(whether it accepts `--version` and what it exits with is unverified, the fakes exit 0); `If-Range`
and validators (a resumed download could splice two versions of a changed file); diag's "no
network" read from code only; an unreadable but stat-able file, or one that changes size between
the stat and the read; the first half of module 7 was outside its lens; no record checks. The fix
agent: no browser run, no real `whisper-cli`, no real archive, no do-not-run command.

**The fixes were then re-checked** by a third agent that re-ran each reviewer's reproduction
against the fixed tree: all eleven fixed findings no longer reproduce (M7-JS-1 in headless
Chromium, 3 of 3 tries clean; M7-DIAG-1 returns in 5.7 s with `unknown`), and the whole suite ran
`5252 passed, 31 skipped, 4 xfailed`, exit 0, for that agent and again for the main session. It
found two more nits, both **left alone**:

- **The version pattern is strict in both directions.** `version v1.7.5`, `version: 1.7.5.` and a
  bare `Version 1` give `unknown`; any dotted number on a line containing "version" is taken
  (`version 192.168.1.20`). No path can pass, only a fact can be lost or wrong. What a real
  `whisper-cli --version` prints is still unverified, so the pattern was not tuned against a guess.
- **A range number over 18 digits means "no range"**, so `bytes=0-` followed by thirty nines gets
  200 and the whole file where the standard would clamp the end and answer 206. The body is still
  correct.

That agent did not check an index built before this change (it holds no `transcribed = 2` rows
until `index` runs again), Safari or Firefox, or the look of the new badges.

## What it deliberately left alone

- **The model is not told a source is a transcript.** Saying so would mean changing the extraction
  prompt, which moves `prompt_id` and stale-marks every analysis in every archive. The mark is put
  on the record afterwards, from the folder, by the code that already knows.
- **No schema change.** `INDEX_VERSION` stays 16. Everything the index shows was already there from
  module 5 (`passages.from_transcript`, `passages.suspect`, `documents.transcribed`; the review
  added the value 2 to the last, no new column). The prompt and
  `src/email_to_disk/prompts/` are untouched.
- **Whether Safari plays Ogg Opus was not checked.** The player offers the recording to the
  browser and falls back to a download link where the element errors; which browsers decode which
  codec was not tested. The feature page gives the reason `/api/file` now answers byte ranges as
  Safari's media element requiring them; that was not tested here either.
- **Several ranges.** A request for more than one window gets the whole file, not a multipart
  answer.
- **The ZIP's members are not split out.** A record citing a ZIP's sidecar is text layer even if the
  archive held audio; the report says so when it happens, and the summary, timeline, unit view and
  query say "may be" (a third state, not a claim: the sidecar holds written members too). The
  passage keeps its label `attachment`.
- **`INDEX_VERSION` was not bumped for the `documents.transcribed = 2` value.** An older index
  shows no mark on a ZIP's records and passages until `index` is rerun.
- **`summarize` still writes no `said:` lines** in its end-of-run timeline.
- **M7-5 and M7-HTTP-4** (above).
- **The audio name comes from the cited sidecar's name.** The mark does not read the manifest's
  `source_file`; the report's count, the unit view and the index do, through `source_of`.
- **Trigram table (module 8)** and other engines (module 9) are not built. Module 9 waits for the
  owner to name an engine.
- **Stemming.** Unchanged; see wave 131.

**Not verified.** Nothing was seen in a browser: not the player, seeking, the codec-failure
fallback (and whether it also covers a codec the browser rejects only after the metadata has
loaded), nor the badges' CSS. The workshop JavaScript ran under node and a text check. No real
`whisper-cli` was asked for its version: the line parser was tested against a fake
`whisper.cpp version: 1.9.5`. `make check-deps` was not run. `unit_detail` reads the manifest once
per file through `source_of`; its speed on a unit with very many files was not measured. Nothing
was run on a real archive.
