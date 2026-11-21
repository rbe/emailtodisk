# A voice message is heard on this machine

Wave 125: the audio converter of
[feature 42](../features/42-voice-messages-and-every-sentence-findable.md), its modules 1 and 2 in
one change. Part of the development log split described in [`docs/waves/README.md`](README.md).
Numbered 121 on its branch `feature-42-audio-converter`; renumbered when it was merged after main's waves 121–124 (21 November).

---

Before this wave an audio attachment was kept and never read. `convert` and `stats` counted every
`.opus`, `.ogg` and `.m4a` under "No Extractor For Format", so what someone said in a voice note
reached neither the model nor a query.

Now `convert` transcribes it, on this machine, and writes the words as a sidecar beside the file
(`note.ogg.md`). The sidecar is read by `summarize` like any other attachment's text
(`load_unit` needs no change), so records extracted from it are indexed and found by `query`.

The two modules were built together. Module 1's tests drive the converter and `run_extraction`,
which are module 2's, so splitting them would have meant a commit whose tests could not import.

## What changed

**The engine boundary, `convert/speech/`.**
- `base.py`: the `Transcriber` contract (`check`, `transcribe`, `provenance`), `Transcript`,
  `Segment`, and `transcript_text`, which writes the sidecar's text.
- `decode.py`: ffmpeg to 16 kHz mono WAV, with `-protocol_whitelist file`, a `file:` input and
  `-t` one second past the cap. The WAV lives in a system temporary directory for one call.
- `whisper_cpp.py`: the pinned `whisper-cli` argv from the feature page, `--version` once per run,
  the JSON read as bytes with replacement and `strict=False`. Any non-zero exit is a failure, and
  so is exit 0 without a `transcription` array.
- `phantoms.py`: eight `CERTAIN` subtitle credits and six `SUSPECT` phrases, typed by hand.
- `state.py`: what one run knows (the checks, the digests, the version, the once-per-run
  notices), the engine lock, and the `which` and `runner` seams tests replace.
- `__init__.py`: the engine registry. `register` refuses an engine whose `local` is not `True`.

**The converter, `convert/audio.py`.** `AudioConverter`, name `audio`, for `.opus .ogg .oga .m4a
.mp3 .wav .aac .amr .caf .flac`. Always registered. Its order is: the checks (no subprocess), the
engine lock, decode, transcribe.

**Settings.** `extraction.asr_engine` (`whisper.cpp`), `asr_model` (empty), `asr_lang` (`auto`),
`asr_vad_model` (empty), `asr_threads` (4), `asr_max_minutes` (60), with the flags `--asr-engine`,
`--asr-model` and `--asr-lang` on `convert` and `all`. No environment variable and no setting for
a program's path. The engine name is checked where `run_extraction` starts.

**The record.**
- `ConversionResult` gains `transcript`, `transcribed_members` and `console_message`.
- `SidecarRecord` gains the transcript fields of the feature page's table, `transcribed_members`
  and `last_error`. `TranscriptRecord` and `AUDIO_SUFFIXES` live in `archive/provenance.py`,
  because `archive` must not import `convert`.
- `render_manifest` writes the transcript keys only for a transcript, so every other row keeps
  its nine keys.
- A skip carries the previous row's transcript fields. `transcribed` is true for any audio file's
  sidecar, whoever wrote the row.
- **A failed attempt no longer replaces a successful row whose sidecar is still on disk.** The
  row is kept and `last_error` says why the attempt failed. This holds for every format, not only
  audio. `tests/test_sidecar_edits.py` pinned the old `failed` row for a restored hand-edited
  sidecar; it now asserts the kept row, its digest and `last_error`.
- `ConversionRecord.transcribed`, and `, N via transcription` on the stats line. A run counts
  what it heard itself, as it does for OCR; `stats` counts the archive's transcripts.

**What `convert` says.** `Converted (transcribed, de, 0:42): …`; the duration on `Unchanged:` too;
`⏳ Waiting for the transcriber: …` for a file that waits on the lock; the setup's reason in full
for the first audio file and `not transcribed, for the reason given above` after it; one
`🔇 N audio files not transcribed: <reason>` line before the summary; one line when transcripts
on disk name another engine or model.

**Elsewhere.**
- `import-url` does not follow a page's link to an audio file.
- `import-* --process` says how many audio files it transcribed.
- The workshop's Redo → Convert keeps a transcript that exists unless "Re-transcribe audio" is
  ticked, and its response counts the ones it kept (`kept_transcripts`). A ZIP whose row names
  transcribed members is kept whole, so its other members are not re-read by that Redo either.
- `convert/engine.py` builds the shared MarkItDown engine without MarkItDown's own
  `AudioConverter`, and refuses to build one it cannot inspect.
- `make test-asr ASR_MODEL=…`, the `asr` marker, `--run-asr` and `--asr-model`; `make check-deps`
  names whisper.cpp.
- `tests/conftest.py` pins the program lookup to "nothing installed" for every test that is not
  marked `asr`, so a machine with whisper.cpp runs the same suite.

**Decisions 5, 6 and 7** of the feature page were built as recommended. The owner had not decided
otherwise, which the page says is how module 2 proceeds. They are recorded there as **Decided**
and struck from DECISIONS #35.

## Where the build differs from the feature page

- **The run-scoped state is its own module,** `speech/state.py`, re-exported from
  `speech/__init__.py`. The engines need it and `__init__` imports the engines.
- **`Transcriber.provenance`** is a third method. The page gave the contract two, and did not say
  where the engine's version and digests come from.
- **A VAD model that is set but is not a file is a failure:**
  `the VAD model is not a file (extraction.asr_vad_model)`. The page's table covered only an
  unset one.
- **A file ffmpeg cannot read** fails with `ffmpeg could not decode this file as audio`. ffmpeg's
  own message is not passed on: it names the temporary path, so it would differ on every run and
  move a ZIP sidecar's bytes.
- **The summary line says "audio files",** not "voice messages". A mail's `.m4a` is counted too.
- **`Untertitelung des ZDF für funk, 2017`** is the entry `Untertitelung des ZDF`. A credit
  matches when it is followed only by a year, `für` or `funk`.
- **The version is asked at the first transcription,** not inside the checks. It is still once
  per run and only when the model and the program were found.
- **`run_extraction` gained `keep_transcripts`,** which is how Redo keeps them.
- **There is no standalone parser in `convert/driver.py`** any more, so the flags are added in
  one place, `cli._add_extraction_options`.

## What was checked, and what was not

- `make test`: 4,985 passed, 31 skipped, 4 xfailed. Before the change: 4,880 passed, 30 skipped.
- The new tests were written after the code. So each guard was removed in turn and its test seen
  to fail: the protocol whitelist, the `file:` input, `-l`, the exit code, `reset_checks`, the
  kept row, the MarkItDown guard, the page-link exclusion, `keep_transcripts`, the local-only
  refusal and the URL refusal.
- The real ffmpeg in the build container (not the owner's) decoded a synthetic 3 s Opus tone with
  the pinned argv, from a path containing spaces.
- **No real transcription was run when this was built.** whisper.cpp was not installed there. The
  argv and the JSON shape were the feature page's reading of `cli.cpp`, exercised only against a
  fake `whisper-cli`.
- **One was run on 21 November 2026,** in the build container: Linux, CPU only, whisper.cpp
  built from source (`whisper.cpp version: 1.9.6-dev`), ffmpeg 6.1.1, `ggml-base.bin` and
  `ggml-small.bin`, with and without `ggml-silero-v6.2.0.bin`, on a sentence spoken by
  `espeak-ng`.
  - Every pinned flag is accepted, `--version` is read, the JSON is parsed, the language comes
    back as `de`, the row's fields are filled, and two runs give the same text.
  - **`make test-asr` could not start:** pytest took the model path after `--asr-model` for a
    test path and never loaded the option. The target now passes `--asr-model=PATH`.
  - **`make test-asr` then fails on one word.** The sentence is "Die Rechnung für den
    Kindergarten kommt am Montag."; `small` hears "Die Technik für den Kindergarten kommt am
    Montag." and `base` "Die Echen und für …". The test asserts "rechnung". Whether that is the
    synthetic voice or the small models is not known: the suggested model was not tried, and
    macOS's `say -v Anna`, which the test prefers, is not available there. The assertion is left
    as written.
  - **With the suggested model it passes.** Later the same day `ggml-large-v3-turbo.bin` was
    tried on the same machine and the same espeak-ng voice: `make test-asr` passed (1 passed, 60
    seconds on CPU). So the wrong word was the small models', not the test's or the voice's.
- Still not checked: the Homebrew build and Metal on the Mac, determinism there, accuracy on real
  voice notes, speed. These are the feature page's *Measuring it*, steps 1 to 3.

## What an independent review found, and what was done

A second reader went over the diff before it was called finished. Each finding got a test that
was seen to fail first.

- **Redo re-transcribed a ZIP's voice notes.** `keep_transcripts` looked at audio file names
  only. It now also keeps a ZIP whose row has `transcribed_members`; the skip's reason is
  `Transcript kept`, and `driver.kept_transcripts(history)` is what the workshop counts.
- **`extraction.asr_model: "~nobody/model.bin"` crashed the run,** and a NUL in the name did
  too: `expanduser` and `is_file` raise. Both now mean "not a file", and the converter's checks
  run inside its `try`.
- **The 🔇 line promised a retry that never comes** for a file that has a sidecar: a kept
  transcript, or a ZIP. It now says `--retry-failed` for a file with no sidecar yet and
  `--force --only zip` or `--force --only SUFFIX` for the others. The feature page's sentence is the proposal's and
  stays as written.
- **The catch-all reason held the exception's text,** which can name the temporary directory.
  It is `transcription failed (OSError)` now: the type, which does not vary.
- **`replaced_bytes` counted a U+FFFD the engine wrote itself.** Only what the decoding replaced
  is counted.
- **A skipped transcript was counted as "via transcription" by the run** that skipped it.
- The README said a recording holding "nothing else" than flagged phrases is refused. It is
  refused only when every segment is a credit the list is certain of.
- The test that WAV bytes named `.pdf` never reach MarkItDown's audio converter had no control.
  It now shows a stock MarkItDown does reach it.

A second pass, three readers and a separate attempt to refute each finding, confirmed ten more.
All ten were fixed, again each with a test seen failing first.

- **`--force` without the engine erased a ZIP's transcripts.** One readable member makes a ZIP a
  success, so the re-read wrote "not read" over the words and a row without their provenance.
  `convert_file` now takes `accept`, which sees a successful extraction before the write; the
  driver refuses one that no longer transcribes a member the row names. The sidecar and the row
  stay and `last_error` says so, as for a single audio file.
- **A voice note beside another file's legacy sidecar was never heard.** `memo.md` (the old name
  of `memo.txt`'s sidecar) was taken for `memo.ogg`'s transcript. Audio has no legacy name:
  `existing_sidecar_for` no longer offers one for it.
- **An unknown `asr_engine` made the whole stage a silent no-op,** and `all`, `--process` and
  Redo went on. `run_extraction` now raises `speech.UnknownEngine`; `convert`, `all` and
  `--process` print it and exit 1 before anything is summarized, and Redo answers 400.
- **Redo said "Convert finished." when the re-transcription it was asked for had failed.** The
  response now carries `failed` and names the first failure and its reason.
- **An ffconcat script named `.ogg` made ffmpeg decode the file beside it,** so one attachment's
  transcript held another's speech. No network was involved, but the attribution was wrong.
  `-format_whitelist` now names the audio containers and nothing that reads other files.
  Checked with the container's ffmpeg 6.1.1 against Opus, Vorbis, M4A, MP3, WAV, AAC, CAF, FLAC,
  and WebM, Wave64, AIFF, MP4, Matroska and ADTS under another suffix; AMR could not be made
  here (no encoder) and is on the list by its demuxer names only.
- `read_result` turned a non-string `text` or `language` into words (`null` became "None").
  Only a string is taken.
- `replaced_bytes` counts replacement characters, one per invalid sequence, not bytes. The name
  stays (it is in the schema); the comment says what it counts.
- `import-* --process` counted a ZIP as one recording whatever it held
  (`ConversionRecord.heard_files`).
- `UPDATING_ARCHIVE.md` did not say that a ZIP converted earlier needs `--force --only zip`
  for its voice messages; the 🔇 line names that command too.

A third pass, over those fixes only, confirmed three regressions and one gap.

- **The legacy-name fix was half a fix.** `archive/units.py` still paired `memo.md` with
  `memo.ogg`, so once `memo.ogg.md` existed, `memo.md` (another file's only text) read as a
  superseded sidecar and left the unit's documents. The name rules there now leave audio out of
  the legacy pairing too.
- **`import … --process` from the workshop died with the unknown-engine exit** and the browser
  got no answer. `process_new_units` raises `UnknownEngine` now; the CLI exits 1 and the
  workshop answers 400, saying the import itself was written.
- **AAC in LOAS framing was refused** by the new whitelist. `loas` is on it.

## What it deliberately left alone

- **Modules 3 to 9.** A chat voice note's transcript has no speaker yet: it is attributed like
  any other attachment. Search still finds records, not sentences. `report`, the unit summary and
  the workshop do not yet mark a record as coming from a transcript, and the workshop has no
  audio player.
- **Units already analysed.** A unit that gains a transcript is re-analysed only by
  `summarize --redo-changed-sources`, which the owner runs
  ([UPDATING_ARCHIVE.md](../../UPDATING_ARCHIVE.md)).
- **The slow-file notice.** A file waiting on the engine lock can still be reported as
  `Still reading` after 20 seconds, below its `Waiting` line.
- **`diag`.** It does not report the engine yet (module 7).
- **A hosted engine.** None is built, and the registry refuses one.
