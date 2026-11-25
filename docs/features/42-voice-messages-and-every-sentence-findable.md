# 42. A voice message is read on this machine, and every sentence the archive holds can be found

One design idea proposed by the project owner, part of the set indexed in
[`docs/features/README.md`](README.md) — read that first for how these ideas rank against each
other.

**Status: BUILT, with module 9 closed by decision.** On 22 November 2026 the owner decided that the
feature is complete with whisper.cpp as its one engine; further engines are a matter of
extensibility only (see [Decided](#decisions-for-the-owner) under *Engines on demand* and
*What shipped*). Stemming is not built. Modules 1 and 2, the audio converter, shipped in
[wave 125](../waves/125-a-voice-message-is-heard-on-this-machine.md) (21 November 2026); module 3,
the file-to-line map, in [wave 126](../waves/126-a-voice-note-belongs-to-the-line-that-carried-it.md)
and, with the Telegram reconstruction, in
[wave 127](../waves/127-a-lone-voice-note-is-found-again-without-its-export.md); module 4,
attribution, in [wave 128](../waves/128-a-transcript-belongs-to-whoever-spoke-the-line.md); module 5,
passages in the index, in
[wave 129](../waves/129-a-sentence-in-a-source-file-is-found-where-it-was-written.md); module 6,
asking for text, in
[wave 131](../waves/131-a-search-for-what-anna-said-no-longer-finds-what-was-said-near-her.md)
(committed as `f052b2b`); module 7, the marks and the player, in
[wave 132](../waves/132-a-record-read-from-a-transcript-did-not-say-so.md) (committed as
`eabdb1e`); module 8, words inside compounds, in
[wave 133](../waves/133-a-word-inside-a-compound-was-never-found.md) (committed as `433d93e`),
with the stop list for its second pass, decided on 22 November, in
[wave 134](../waves/134-a-common-word-no-longer-searches-inside-other-words.md) (committed as
`111b940`). The filename-stamp check left open in module 3 was built afterwards, after the
owner's answer of 22 November, in
[wave 135](../waves/135-a-voice-file-is-no-longer-linked-to-a-line-from-another-minute.md). With
it the feature has no part left waiting on the owner. The owner then asked for the second wherever
an export gives one, built in
[wave 136](../waves/136-a-line-is-told-from-its-neighbour-by-the-second-where-the-export-gave-one.md):
the line's second is stored as `line_seconds` and decides the reconstruction. Its known limits, none
of them undecided: an export made on another zone's clock than the archive's gets no reconstructed
Telegram link; a reply in the same minute as a voice note still costs that note's link in a unit with
no stored second, and, where seconds are stored, a line sent in the very same second does
([wave 135](../waves/135-a-voice-file-is-no-longer-linked-to-a-line-from-another-minute.md),
"What it still does not solve"); the second is not in the index (`said_at` is the minute); stemming is not built; module 9 is closed by decision; no real
transcription or export was run where it was built ([What shipped](#what-shipped)). Module 9, other engines, is not built and is closed
by the owner's decision: whisper.cpp only, with the engine boundary checked for extensibility. Three choices were the owner's and are recorded under [Decided](#decided); all seven
numbered decisions are settled under [Decisions for the owner](#decisions-for-the-owner).

Code references are `path:line` at commit `0dbf826` (wave 97), relative to
`src/email_to_disk/` unless they start with `tests/`, `docs/`, `Makefile` or `pyproject.toml`.
Line numbers drift; the names do not. Two adversarial reviews checked this page against the code
and the engines' sources before it was committed. Their probes are cited where a claim rests on
one.

---

## What was asked for

> Discuss adding an audio message converter. How to extract text of it and import it so we can
> query?

and, after the discussion:

> D1: macOS, use whisper.cpp; prepare to implement other solutions and choose them on demand.
> D4: yes, and I want to improve searches to other types you mentioned.
> D5: stay local, no data goes outside unless user explicitly allows it.

So there are three deliverables, in this order of dependency:

1. **Transcription.** A voice message (or any audio attachment) becomes text on this machine.
   whisper.cpp is the first engine, and the engine is a plug-in chosen per run.
2. **Attribution.** A chat voice note's words belong to the person who sent that line, at that
   minute, in the [feature 40](40-who-said-it-and-when.md) sense.
3. **Search over source text.** Today `query --text` finds only what the model extracted. After
   this feature it also finds any sentence in a mail body, a chat body, a converted attachment
   (PDF, OCR, Office, `.doc`, ZIP), a transcript or a knowledge page. Each hit says which file it
   is in and, where the files state it, who said it and when.

## Decided

**Decided** (20 October 2026), in the owner's words above. The D-numbers are the discussion's own
and are not the numbered decisions further down.

- **D1, engine.** whisper.cpp on macOS (Apple Silicon, Metal) is the default engine. The
  transcriber is a plug-in boundary, so other local engines (faster-whisper, mlx-whisper,
  Parakeet, Apple's speech framework) can be added later and chosen on demand: a setting plus a
  per-run flag.
- **D4, search.** Transcript text is searchable, and so is the source text of every other kind
  of file the discussion named: bodies and converted attachments of correspondence, not only of
  knowledge units.
- **D5, locality.** Everything runs locally. Nothing leaves the machine unless the user
  explicitly allows it, per run.
  - This feature builds **no** hosted engine.
  - CLAUDE.md's "No cloud OCR … ever" covers transcription, which is OCR's twin in the convert
    stage. A hosted engine would therefore first need the owner to amend that rule.
  - It would then come through the `--remote` per-run gate
    ([feature 35](35-remote-models-on-explicit-request.md)), never from config, and each
    transcript would record where it was computed.
  - Until then, the engine registry refuses an engine that is not local
    ([§2](#2-engines-on-demand)).

### Standing design (recommended, not the owner's decision)

The discussion made three more recommendations. The owner's reply did not change them, so they
stand as the design. They are not decisions the owner took.

- **D2, sidecar, not inline.** A transcript is a sidecar (`audio_1.ogg.md`), linked to its chat
  line at index time. It is never written into the chat body. The body is what a chat unit's
  identity digests (`acquire/chat/importer.py:665-666`), and a better model later must not change
  identities or disturb `--refresh`.
- **D3, a transcript is marked as a machine's reading,** like OCR. "Verified" on a record from a
  transcript means "the transcript says this", not "this was said".
- **D6, language** is auto-detected and recorded, can be pinned per archive or per run, and is
  never translated by the engine.

## What already exists

- **A converter is one class and one line.** `Converter` has a `name`, `suffixes` and
  `to_markdown(path, settings) -> ConversionResult`, which must never raise
  (`convert/base.py:7-13,130-149`). Registering it in `build_default_registry`
  (`convert/registry.py:146-159`) is enough for discovery (`archive/storage.py:495-522`). The ZIP
  reader reads members through the same registry.
- **Audio is already in the archive, unread.** Chat imports copy voice notes flat into the unit
  under their basename (`acquire/chat/importer.py:695-709`). `convert` and `stats` count them under
  "No Extractor For Format" (`tests/test_unreadable_attachments.py:131` uses
  `Sprachnachricht.opus`). The owner's archive showed one `.m4a`
  ([feature 39](39-reading-doc-ics-and-zip-attachments.md)).
- **Provenance lives beside a sidecar, never in it.** `.sidecars.json` holds one `SidecarRecord`
  per sidecar: `source_file, extractor, used_ocr, generated_at, status, error_message,
  page_count, sha256, hand_edited` (`archive/provenance.py:131-139`). The module's own rationale
  (`:22-30`): a sidecar's bytes are the model's input and the verification text, and rewriting
  them moves the mtime that `--redo-changed-sources` reads. Readers tolerate extra keys, and adding
  one does not bump the manifest version (`:145-149`).
- **A hand-corrected sidecar survives `--force`** ([feature 41](41-a-correction-a-re-run-cannot-erase.md)).
  So correcting a mis-heard transcript by hand is already supported once a transcript exists.
- **What the model and the verifier read is `load_unit`.** That is `message_body.txt` plus every
  top-level `*.md` that is not generated or a recorded translation (`archive/storage.py:398-421`).
  A sidecar `audio_1.ogg.md` beside `audio_1.ogg` is read automatically (rule 2 of
  `is_generated_markdown`, `archive/units.py:409-410,480-486`). No loader change is needed for
  the model to read a transcript.
- **Attribution cuts files into spans with an envelope** (feature 40).
  - A `Span` carries `file`, `start`, `end` (offsets into the text as `load_unit` read it),
    `kind`, `envelope`, `text`, `plain`, `depth` and `reference_only`
    (`archive/envelope.py:140-173`).
  - The `Envelope` carries `authors`, `addressees`, `passed_on_by`, `passed_on_at`, `signed_by`,
    `said_at`, `public` and `disputed` (`:127-134`).
  - There are three cutters (`analysis/attribution.py:379-417`): `mail_spans` (own text, quoted
    history, forwards), `chat_spans` (one span per message), and `_whole_file` (one span per
    other file). `_whole_file`'s envelope is `document_envelope`'s letter cues or
    `page_envelope`.
  - But `unit_spans` cuts **only files some record cites**, and needs an analysis
    (`attribution.py:364,375-387`).
- **A chat attachment has no envelope of its own.** Any non-body file goes through `_whole_file`
  with a sender only for mail units (`analysis/attribution.py:383-385`). A transcript in a chat
  unit would therefore get letter cues and no speaker.
  - **WhatsApp** keeps the attachment marker in the line text, so the body names the file
    (`acquire/chat/whatsapp.py:220-222`).
  - **Telegram** writes `<voice message>`, and the file name never reaches the body
    (`acquire/chat/telegram.py:149-157`, `importer.py:465-479`).
  - **No map from file to line is stored.** `documents` is a flat list (`importer.py:768-800`).
- **Search is records only, for correspondence.** The one FTS5 table (`index/schema.py:415-422`;
  no `tokenize=`, so unicode61) holds:
  - each visible event's description and quote, and each analysed unit's subject and gist
    (`index/build.py:459-473,516-518`);
  - raw text only for knowledge units: one row per file, field `source`, capped at 80,000
    characters, with no file name and no offsets (`build.py:100-104,765-804`).

  Action items, unanalysed units, and the bodies and attachments of correspondence are not in
  it. `query --text` wraps the input in one literal phrase (`index/query.py:595-597`) and returns
  unit ids only. It shows no snippet, no field, and no ranking (`:600-608`).
- **Measured on this container's SQLite 3.45.1** with the same table:
  - "Zahlung" misses "Zahlungen";
  - "Kosten Schule" misses "Kosten der Schule";
  - "Strasse" misses "Straße";
  - "Mueller" misses "Müller", although "Muller" matches;
  - no prefix reaches a compound's second part ("Zahlung" in "Mietzahlung").

  The first two are [RQ12](../AUDIT-2026-09-28.md#rq12). The review did not list the other three
  (ß, ue for ü, and compounds).

## Design

### 1. Transcription: a converter like any other

```
audio_1.ogg ──ffmpeg──▶ 16 kHz mono WAV (system temp, removed after)
            ──engine──▶ segments + language
            ──writer──▶ audio_1.ogg.md (plain paragraphs) + a .sidecars.json row (provenance)
```

**Modules.**
- `convert/audio.py`: `AudioConverter(Converter)`, `name = "audio"`, suffixes
  `.opus .ogg .oga .m4a .mp3 .wav .aac .amr .caf .flac`.
  - None collides with an existing claim (`convert/registry.py:87-106` would raise).
  - `ZipConverter` looks members up at call time (`convert/zipped.py:299`). Once audio is
    registered it is transcribed inside a ZIP too, whatever the registration order (decision 5).
- `convert/speech/` is the engine boundary, and the only thing tests replace:
  - `base.py`:
    - `Transcriber`: `name`, `local = True`, `check(settings, which) -> list[str]` (reasons when
      unusable, empty when usable), and `transcribe(wav, *, language, settings, run) -> Transcript`.
    - `Transcript`: `segments` (text, start ms, end ms) and `language`.
    - `TranscriptRecord`: a frozen dataclass of the provenance fields in the table below, plus
      `member: str` (empty except inside a ZIP).
  - `decode.py`: the ffmpeg step.
  - `whisper_cpp.py`: the first engine.
  - `phantoms.py`: the phrase lists described below.
  - `__init__.py`: the registry of engines, `reset_checks()`, and the run-scoped state.

**Order inside `to_markdown`.**
1. **The checks, with no subprocess.** All of them are evaluated, and every one that fails is
   reported in one message: `asr_model` set, a file, and holding no `://`; the engine's binary
   found; `ffmpeg` found. The binary lookups go through an injectable `which` callable (default
   `shutil.which`), so tests never depend on what the machine has installed.
2. **The engine lock** (see Concurrency).
3. **Decode.**
4. **Transcribe.**

With the default empty `asr_model`, no subprocess starts. This matters for the test suite:
fixtures write placeholder `.ogg` bytes (`tests/fixtures/chat.py:198-203`), and decision 6a sends
every audio file to the converter.

**Decoding.** The base command is the
[whisper.cpp README](https://raw.githubusercontent.com/ggml-org/whisper.cpp/master/README.md)'s
conversion, `ffmpeg -i input.mp3 -ar 16000 -ac 1 -c:a pcm_s16le output.wav`. This project
adds:
- `-nostdin -hide_banner -loglevel error -y -map 0:a:0`: non-interactive, quiet, overwriting,
  first audio stream only.
- `-t <asr_max_minutes × 60 + 1>`, so that an over-long recording is never decoded in full
  (below).
- **`-protocol_whitelist file` before `-i`, and the input passed as `file:<absolute path>`.** The
  input is a file a stranger sent. ffmpeg picks its demuxer by content, so an `.ogg` whose bytes
  are an HLS or DASH playlist could otherwise make it open URLs. Neither the name nor a playlist
  inside the file may make ffmpeg open a network or pipe protocol. That is D5 applied to the
  decoder. This was not reproduced on the owner's Homebrew build; the guard costs nothing.

Why decode at all:
- The Homebrew build has no FFmpeg decoding: `WHISPER_COMMON_FFMPEG` is Linux-only and off
  ([CMakeLists v1.9.5](https://raw.githubusercontent.com/ggml-org/whisper.cpp/v1.9.5/CMakeLists.txt)).
- whisper-cli's built-in decoder lists only flac, mp3, ogg and wav
  ([cli.cpp](https://raw.githubusercontent.com/ggml-org/whisper.cpp/master/examples/cli/cli.cpp)).
- Mail and chat audio is often `.m4a`, `.aac`, `.opus` or `.amr`.

The duration is read from the WAV header (frames / 16,000), so there is no ffprobe dependency.
The WAV lives in a `TemporaryDirectory` in the system temp folder for the length of one call. It
is removed on success and on failure, and is never written into the archive.

**whisper.cpp invocation.** Every decoding knob is pinned, because the CLI's defaults are not the
library's, and recorded:

```
whisper-cli -m MODEL -f TMP/in.wav -l LANG -oj -of TMP/out -np \
            -nf -tp 0 -bs 5 -mc 0 -sns -t THREADS [--vad -vm VAD_MODEL]
```

Flags as read from `examples/cli/cli.cpp` on master, which matched tag v1.9.5 apart from one exit
code:
- `-l` is always passed: the CLI default is `en`, so German audio without it is decoded as
  English.
- `-oj -of TMP/out` writes `TMP/out.json`. Without `-of` the JSON lands next to the input.
- `-nf` turns off the temperature fallback; `-tp 0` sets temperature 0.
- `-bs 5`: beam search is the CLI default anyway, now explicit.
- `-mc 0`: no conditioning on earlier text. Users report that it reduces repetition loops but
  does not remove them
  ([whisper.cpp discussion #1490](https://github.com/ggml-org/whisper.cpp/discussions/1490):
  "near perfect (still have a little repeating sentence)").
- `-sns` suppresses non-speech tokens (off by default).
- `--vad -vm` runs Silero VAD, so that silence never reaches the decoder. The
  [README's VAD section](https://raw.githubusercontent.com/ggml-org/whisper.cpp/master/README.md)
  says a model file is required.
- `-tr` (translate) is never passed.
- Flash attention and the GPU stay at their defaults. The engine's version and digest are
  recorded instead.
- `whisper-cli --version` prints `whisper.cpp version: …` and exits (`cli.cpp:154-157`). It runs
  once per run, inside the checks, and only when the model and binary are found.

**Reading the result.** The exit code alone does not tell success:
- An unknown argument and an unknown language both exit 0. At v1.9.5 a flag with a missing value
  does too; master exits 1.
- Any non-zero exit is a failure. `cli.cpp` returns 1, 2, 3, 4, 10 and 11.
- Exit 0 is a success only if `TMP/out.json` exists, parses and holds a `transcription` array.

The wrapper reads `TMP/out.json` as bytes and decodes them with `errors="replace"`:
- `cli.cpp` notes that multi-byte characters split across tokens used to produce invalid UTF-8
  (issue #1798), and its fix covers only `-ojf`.
- It then parses with `json.loads(..., strict=False)`, because the CLI escapes only `"` and `\`.
- Any replacement character is counted in the row.

Segments are read from `transcription[].offsets.from/to` (milliseconds) and `.text`, and the
language from `result.language`. When the transcription is empty the language is recorded as
unknown: with VAD and no speech, detection never ran and `result.language` reads `en`
([whisper.cpp v1.9.5 source](https://raw.githubusercontent.com/ggml-org/whisper.cpp/v1.9.5/src/whisper.cpp)).

**The sidecar holds the words and nothing else.**
- One paragraph per run of segments. A new paragraph starts where the gap between two segments is
  2 s or more.
- Segment texts are stripped and joined with one space, NFC-normalised, and the file ends with a
  newline.
- No timestamps, header or speaker tags. Verification matches quotes against the whole sidecar
  text (`analysis/verify.py:609-615`), and its normalisation does not remove markup
  (`verify.py:179-184`). An inline timestamp would break every quote spanning two segments.
- The bytes depend only on the words and on where the 2 s gaps fall, so an unchanged transcript
  keeps its mtime (`convert/sidecar.py:178-186`). *Measuring it* step 2 checks both.

**Provenance goes in the manifest.** These `SidecarRecord` fields are new. `SidecarRecord` is a
frozen dataclass whose fields after `source_file` all default (`archive/provenance.py:131-139`).
`read_manifest` supplies each one from the JSON with a default (`:204-218`), so old rows read
unchanged.

| field | type and default | meaning |
|---|---|---|
| `transcribed` | `bool = False` | true for a transcript; the twin of `used_ocr` |
| `engine` | `str = ""` | `whisper.cpp`, … |
| `engine_version` | `str = ""` | the version number `whisper-cli --version` prints, e.g. `1.9.5` (never the line, which can carry a build path); `unknown` when it does not say; compared by nothing (since [wave 134](../waves/134-a-common-word-no-longer-searches-inside-other-words.md); a row written earlier keeps the whole line) |
| `engine_sha256` | `str = ""` | digest of the binary. The binary alone does not identify the code that ran: Homebrew links libwhisper and the separate `ggml` formula as shared libraries, so the version is recorded beside it |
| `model` | `str = ""` | the model's file name, not its path |
| `model_sha256` | `str = ""` | computed once per run and cached by path, size and mtime |
| `vad_model`, `vad_model_sha256` | `str = ""` | the same for the VAD model. Its size cannot tell Silero v5.1.2 from v6.2.0 (decision 7) |
| `language` | `str = ""` | detected or pinned; empty when nothing was heard |
| `language_pinned` | `bool = False` | whether `asr_lang` fixed it |
| `vad` | `bool = False` | whether silence was filtered |
| `duration_seconds` | `float \| None = None` | length of the audio; `None` for a file refused as over-long |
| `decoding` | `str = ""` | the pinned flags as one string, e.g. `beam 5, temperature 0, no fallback, max-context 0, suppress-nst, threads 4` |
| `suspect` | `tuple[str, ...] = ()` | segments that match a phrase Whisper produces on silence (below), verbatim |
| `replaced_bytes` | `int = 0` | invalid UTF-8 bytes in the engine's output, replaced |
| `local` | `bool \| None = None` | where it was computed. `None` means not recorded |
| `transcribed_members` | `tuple[TranscriptRecord, ...] = ()` | a ZIP's transcribed members, each with its `member` name |
| `last_error` | `str = ""` | the reason the latest attempt failed, when an older transcript is kept (below) |

- **Only transcripts carry the new keys.** `render_manifest` writes them only for a row whose
  `transcribed` is true, and `transcribed_members` only when it is non-empty. Every OCR and text
  row keeps today's nine keys, and a test asserts that an OCR row's JSON is unchanged.
  - `local` is therefore never written for those rows, and no OCR or text row is ever claimed to
    have been computed off the machine.
  - `last_error` is written on any row that carries one.
- **Reading.** `read_manifest` defaults every absent key. A bool reads true only from a literal
  `true`, as `hand_edited` does (`:217`).
- **How provenance travels.** `ConversionResult` gains `transcript: TranscriptRecord | None` and
  `transcribed_members: tuple[TranscriptRecord, ...]`. The driver copies both into the row.

**A transcript is never orphaned by a failed attempt.**
- `written_sidecars` drops every row whose status is `failed` (`archive/provenance.py:252-257`).
  The index, `report` and attribution all read through it.
- If a failed `--force` (say, on a machine without the engine) wrote a `failed` row over a
  transcript still on disk, the transcript would lose its provenance and its link to the audio.
- So when the old sidecar is still on disk and the previous row was a success, the failed branch
  (`convert/driver.py:331-346`) keeps that row's status and every field. It records this
  attempt's reason in `last_error`. A row becomes `failed` only when no sidecar is on disk.
- The skip branch carries the previous row's fields forward, as it already does the digest
  (`:303-305`).
- `transcribed` is always `previous row's transcribed or the source has an audio suffix`. An audio
  file's sidecar is always a transcript, so no third state is needed. `_marked_record`'s new-row
  branch (`:482-497`) applies the same rule.
- There is no marker scan, because the body carries no marker.

**Phrases Whisper produces on silence.** `convert/speech/phantoms.py` keeps two lists as data,
matched on normalised text against each segment.

- **`CERTAIN`**: subtitle credits that are never speech in a voice message.
  - "Untertitel im Auftrag des ZDF" and "Untertitelung im Auftrag des ZDF", any year, with or
    without "für funk";
  - "Untertitel der Amara.org-Community" and "Untertitelung aufgrund der Amara.org-Community";
  - "Untertitel von Stephanie Geiges";
  - "Transcribed by https://otter.ai".

  These are from [openai/whisper discussion #928](https://github.com/openai/whisper/discussions/928).
  Also in the list:
  - "Untertitelung des ZDF für funk, 2017", from
    [discussion #2608](https://github.com/openai/whisper/discussions/2608);
  - "Subtitles by the Amara.org community", one of the top phrases in
    [Barański et al. 2025](https://huggingface.co/papers/2501.11378). A review could not find it in
    the visible text of #928.

  The "Untertitel" and "Untertitelung" spellings are matched as prefixes of the same credit.
- **`SUSPECT`**: phrases that are sometimes real speech.
  - "Vielen Dank" ([#2608](https://github.com/openai/whisper/discussions/2608));
  - "Thanks for watching" and "Thank you for watching"
    ([#928](https://github.com/openai/whisper/discussions/928));
  - "Copyright WDR <year>" and "SWR <year>" (#928). These stay suspect, not certain, until the
    owner says otherwise: a voice note can name a broadcaster;
  - "Vielen Dank fürs Zuschauen". This one is named only in a third-party commit
    ([DCC-BS/bentoml-faster-whisper#161](https://github.com/DCC-BS/bentoml-faster-whisper/pull/161)),
    not a primary source.

The scale is documented: on 301,317 non-speech files, Whisper large-v3 produced text for 40.3%
([Barański et al. 2025](https://huggingface.co/papers/2501.11378)).

Rules:
- If **every** segment matches `CERTAIN`, the file is a failure: `no speech detected (only phrases
  Whisper produces on silence)`.
- Otherwise every word stays in the sidecar, and the matching segments go into the row's
  `suspect`.
- Nothing is deleted. A false flag costs a label. A false deletion would drop something a person
  said.

**Do not copy either list verbatim.** #928's own German array has no comma after its first entry,
"Untertitelung aufgrund der Amara.org-Community". The Hugging Face Space that reprints it drops
more. In both, Python silently joins neighbouring entries. `phantoms.py` is typed by hand, and a
test asserts each list's length and that no entry holds two credits.

**Failure modes.** Each is a failure `ConversionResult` with an actionable message, in the house
style of `OCR Error: …` (`convert/image.py:26-46`).
- **The reason is a fixed string per condition.** It never varies with run order or with the
  once-per-run state below.
- This matters because a ZIP member's reason is written into the ZIP's sidecar
  (`convert/zipped.py:354-355,522-524`). A reason that changed with order would change the
  sidecar's bytes on every `--force`, and with them its mtime.

| condition | message |
|---|---|
| any of the checks | the failing checks, joined with `; `, e.g. `no speech model set (extraction.asr_model); whisper-cli not found (brew install whisper.cpp)` |
| `ffmpeg` not on PATH | `ffmpeg not found (brew install ffmpeg)` |
| binary not found | `whisper-cli not found (brew install whisper.cpp)` |
| no model configured, or not a file | `no speech model set (extraction.asr_model; see README)` |
| `asr_model` / `asr_vad_model` contains `://` | `a speech model is a local file, never a URL` |
| VAD model not configured | not a failure: `vad: false` is recorded, and `convert` warns once per run that silence can be transcribed as words |
| longer than `asr_max_minutes` | `longer than extraction.asr_max_minutes (60 min); raise it to transcribe` |
| nothing heard | `no speech detected` |

- A non-`ok` result is always recorded `failed` (`convert/sidecar.py:172-176`). `skipped` is only
  for an existing sidecar.
- The precedent for "nothing heard" is the image converter's `OCR executed but no readable text
  was detected`: `ok` requires non-blank text (`convert/base.py:92-94`).
- Because ffmpeg runs with `-t`, a WAV that reaches the cap is refused without the whole
  recording being decoded on every `--retry-failed`.

**Once per run.** The first failure prints its reason in full, with the fix. Later files print a
one-line reference to it. The run's summary adds `N voice messages not transcribed: <reason>`.
`--retry-failed` picks them up once the reason is fixed. This governs console output only.

"Once per run" needs a run, and converters have none:
- `to_markdown(path, settings)` is the whole API (`convert/base.py:144-146`).
- Converters are process-wide singletons (`convert/registry.py:162-170`).
- The ZIP reader's contract says a converter holds no state (`convert/zipped.py:45-46`).
- The workshop calls `run_extraction` again and again in one long-lived process
  (`serve/http.py:576-578`). A module-level cache would keep "whisper-cli not found" after the
  owner installs it, until the server restarts.

So `run_extraction` calls `speech.reset_checks()` before it dispatches.
- The check's result, the cached digests and versions, and the once-per-run warnings live in
  that run-scoped state.
- The state is guarded by its own lock. With `workers > 1` converters run in a thread pool
  (`convert/driver.py:217-226`), and only one thread may claim "first failure".

**Concurrency.** whisper uses its own threads and the GPU.
- A module-level engine lock serialises transcriptions. `extraction.workers > 1` still runs other
  converters in parallel (`convert/driver.py:217-228`).
- Workers waiting on the lock hold their pool slot, so a run of adjacent voice notes still
  serialises the pool. That is accepted.
- The wait is not reading. Before it takes the lock, the converter prints
  `Waiting for the transcriber: x.ogg` once. Otherwise `sidecar.py`'s slow-notice watcher would
  report the wait as `Still reading` (`:213-218`).
- Threads are pinned (`asr_threads`, default 4) and recorded. Reproducibility across thread
  counts and backends is not documented anywhere fetched for this page.

**Settings.** Each one goes through every place `extraction.ocr_lang` does, except the
environment layer (`settings.py:1026-1027`):
- `ExtractionSettings` and `_default_layer` (`settings.py:291-316,621-623`);
- `_config_layer`, which is explicit per key, so a key missing there is silently inert
  (`settings.py:914-919`);
- `_layer_to_settings` (`settings.py:1112-1116`);
- `CLI_ARG_MAPPING` (`settings.py:1146-1195`), for the flags in the table;
- `cli._add_extraction_options` and the standalone `convert/driver.py` parser;
- `tests/test_settings.py` `NON_DEFAULT_VALUES` (`:761-801`).
  - It is enforced by `test_the_value_table_covers_every_generated_key` (`:820-829`) and
    `test_every_setting_in_config_json_is_actually_read_back` (`:832-858`).
  - The second writes a different valid value for every key. `asr_engine` accepts any non-empty
    string in settings, so any name serves there.

| key | default | flag | validated in `_layer_to_settings` |
|---|---|---|---|
| `extraction.asr_engine` | `whisper.cpp` | `--asr-engine` | non-empty |
| `extraction.asr_model` | `""` (must be set to transcribe) | `--asr-model` | — |
| `extraction.asr_lang` | `auto` | `--asr-lang` | `auto`, or a 2–3 letter code (`^(auto\|[a-z]{2,3})$`) |
| `extraction.asr_vad_model` | `""` | — | — |
| `extraction.asr_threads` | `4` | — | `parse_int`, at least 1 |
| `extraction.asr_max_minutes` | `60` | — | `parse_int`, at least 1 |

- **No environment variable is added, and no binary path is configurable.** whisper-cli and
  ffmpeg are found on PATH, as Tesseract is. A configurable binary path would let `config.json`
  name any executable as the transcriber, a wrapper that uploads included. The local-only memory
  forbids a config path that opens the gate.
- **The engine name is checked at the start of `run_extraction`,** against the engine registry,
  with a message listing the known engines. It is not checked in `_layer_to_settings`, for two
  reasons:
  - Importing `convert` loads the whole package (`convert/__init__.py:26-54`), which measured
    0.78 s against 0.04 s for `settings`. `query`, `serve` and `index` do not load `convert`
    today.
  - `settings` → `convert` → `driver` → `settings` would be a circular import.

**What `convert` says.**
- **The progress label** is `Converted (transcribed, de, 0:42): audio_1.ogg -> audio_1.ogg.md`.
  This is `detail`, which is shown and never written (`convert/base.py:79-81`), and takes the
  place `OCR`/`Direct` takes in `sidecar.py:195`. The `Unchanged:` line (`sidecar.py:184-185`)
  shows `detail` too, so a re-run's duration is visible.
- **The stats line** adds `, N via transcription` beside `, N via OCR`
  (`convert/driver.py:543-548`, `ConversionHistory.counts_by_extractor`).
- **ZIPs.** A ZIP's result counts transcribed members as it counts OCR'd ones
  (`convert/zipped.py:113-117,227-234,350-352`), and `_Read` gains the member's
  `TranscriptRecord`.
  - A ZIP has one sidecar and one manifest row (`convert/driver.py:306-315`), so its members'
    provenance goes in that row's `transcribed_members`.
  - A ZIP row's own `transcribed` stays false.
- **The engine-changed notice.** When a transcript's row names another engine, or another model
  file name, than the configured ones, `convert` prints once:
  `N transcripts were made with another engine or model; convert --force --only opus,ogg,m4a,…
  re-transcribes them`.
  - ZIPs holding such members are counted too, and the line names `--only zip` for them.
  - `model_sha256` is compared only when this run already computed it for a transcription. A
    plain `convert` never hashes a 1.5 GiB model just to compare.
  - It never re-transcribes on its own. `--force` keeps hand-corrected transcripts (feature 41).

**What changes elsewhere because audio becomes readable.**
- `tests/test_unreadable_attachments.py` replaces `Sprachnachricht.opus` with a format no extractor
  reads, and its pinned counts move (`:131,150-153,183,200,231`).
- `tests/test_extractors.py:282-286` pins `registry.names()`. It gains `"audio"`, and the loop at
  `:287-297` gains `AudioConverter()`.
- **`import-url`** would fetch audio linked from a page, because it accepts every registered
  suffix for page links (`acquire/import_url.py:118-122,311-312`). Audio is excluded there, as
  archives are (decision 5). A URL the operator names directly is still imported whatever it is
  (`:326-327`), and `convert` transcribes it.
- **`import-* --process`** now transcribes the voice notes of the units it wrote
  (`acquire/process.py:56-61`). Its report says so.
- **The workshop's Redo → convert** runs `run_extraction` with `force=True` inside the request,
  under the single write lock (`serve/http.py:572-578,769,788-790`). It would re-transcribe every
  voice note in the unit synchronously, blocking every other write for minutes.
  - So Redo leaves an audio file that already has a sidecar alone, unless the request asks for
    re-transcription (a checkbox on the Redo card).
  - Its response counts the transcripts it kept.
  - A test covers both.
- **`translate`** with no patterns translates every `.md`, transcripts included
  (`archive/storage.py:610-616`). That is unchanged and opt-in, and a translation is never read
  back as a source.

**Never MarkItDown for audio.**
- **The risk.** MarkItDown 0.1.7's audio path (`markitdown/converters/_transcribe_audio.py:51`,
  in the installed package) calls `speech_recognition.recognize_google`, a Google web service,
  once its audio-transcription extra is installed.
- **Today the call fails.** This project installs only `markitdown[docx,pdf,pptx,xlsx]`
  (`pyproject.toml:12`). The call raises `MissingDependencyException`, which
  `_audio_converter.py:97-98` swallows. The guard is against that extra arriving, for example
  through `markitdown[all]`.
- **Suffix dispatch is not enough.** Our own dispatch is by suffix, but MarkItDown also
  dispatches by content (magika), and its `AudioConverter` is registered by default. A review
  probe passed WAV bytes saved as `note.pdf` through `MarkItDown().convert(path)`, as `pdf.py:446`
  calls it, and they reached `AudioConverter`. `office.py`'s OOXML check (`office.py:63`) stops
  Office names before MarkItDown. The engine is shared, so the fix belongs in the engine.

So `convert/engine.py`'s `markitdown_engine()` builds its engine without MarkItDown's
`AudioConverter`: after `MarkItDown()`, it drops every registration whose converter is one.
- `_converters` is a private attribute (`markitdown/_markitdown.py:131`). The test fails if it is
  absent or holds no registrations, so a MarkItDown upgrade that renames it cannot turn the guard
  off silently.
- The test also asserts that the engine holds no `AudioConverter`, and that WAV bytes named
  `x.pdf` never reach one.

### 2. Engines on demand

`convert/speech/__init__.py` maps a name to a `Transcriber` class. Choosing one:
- per archive, `extraction.asr_engine` in `config.json`;
- per run, `convert --asr-engine NAME`;
- to redo old transcripts with it, `--force --only <audio suffixes>`.

The registry **refuses an engine whose `local` is false**: a test asserts it, and the refusal
names D5. That is where a hosted engine would have to change code and the hard rule, rather than
a setting.

Engines after whisper.cpp, each its own small module when the owner asks for it (module 9):

| engine | what it needs to stay local | notes |
|---|---|---|
| faster-whisper | a local CTranslate2 directory **that contains `tokenizer.json`**, checked before loading. For a directory, `local_files_only` is not consulted and does not stop the fallback `Tokenizer.from_pretrained("openai/whisper-tiny")`, so the `tokenizer.json` check is the guard. `local_files_only=True` and `HF_HUB_OFFLINE=1` stay as a second line | CPU or CUDA, no Metal ([source](https://raw.githubusercontent.com/SYSTRAN/faster-whisper/master/faster_whisper/transcribe.py)); VAD bundled; decodes with PyAV, no system ffmpeg; returns `language_probability` |
| mlx-whisper | `path_or_hf_repo` an **existing** local directory, since a missing path triggers `snapshot_download` | Apple Silicon; runs the ffmpeg CLI itself, so the protocol whitelist above must hold there too; README and code disagree on the default model, so never rely on it ([source](https://raw.githubusercontent.com/ml-explore/mlx-examples/main/whisper/mlx_whisper/load_models.py)) |
| Parakeet TDT 0.6B v3 | a local model file | 25 European languages including German, language auto-detected, CC-BY-4.0 ([model card](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3)). Reachable through `parakeet-mlx`, or whisper.cpp v1.9.5's `parakeet-cli`. That has no JSON flag: plain text comes via stdout or `-otxt -of`, and `-ps` gives segment information |
| Apple SpeechTranscriber | macOS 26 and a Swift helper | its models are downloaded from Apple's servers through `AssetInventory` ([Apple docs](https://developer.apple.com/tutorials/data/documentation/speech/assetinventory.json)). That is a model download, not user data. But no fetched page states that SpeechTranscriber transcribes on the device: the only "on-device" wording is an `SFSpeechError` code's description, and the SpeechAnalyzer page also links server-based recognition. It is unverified and must be checked before it is called local |

The Python engines would be the project's first optional runtime dependencies. They would be
extras such as `asr-mlx`, imported lazily, and a missing package is a failure with the install
command. Adding them is the owner's call at module 9.

**Decided:** module 9 is closed (22 November 2026), in the owner's words (translated): "OK to regard
module 9 as implemented with whisper.cpp only; further engines should be considered only in the
sense of extensibility." The feature is complete with whisper.cpp as its one engine, and the table
above is a record of options, not a queue. What a verify agent's extensibility check found, on a
synthetic archive with a fake ffmpeg and no whisper-cli or model:

- **The registry takes a second engine without touching convert, index or query.** A 10-line
  `Transcriber` registered with one `register()` call, set as `extraction.asr_engine`, went through
  `run_extraction`, the `.sidecars.json` row (`"engine": "probe.asr"`, `"local": true`), `index` and
  `query --text` (found, "from a transcript"), and `report`. `register()` still refuses an engine
  whose `local` is not true. The ffmpeg protocol and format whitelists run before any engine.
- **Adding one is two lines in `convert/speech/__init__.py`** (an import and a `register(X)`): there
  is no plugin or entry-point discovery. A new engine needs its own fake program in the tests
  (`tests/fixtures/speech.py` is whisper-cli shaped).
- **No test registers a second local engine and runs it.** The four registry tests prove the refusal
  of a non-local engine, the default name, an unknown engine stopping the run, and that no binary
  path or environment variable is a setting. Extensibility was claimed in this page before; it is now
  measured once, by a probe that is not in the repository.
- **Obstacle, closed in the wave 134 follow-up: `diag` was hard-coded for whisper.cpp.**
  `diag/machine.py` probed `whisper-cli` and its version in an
  `if extraction.asr_engine == "whisper.cpp"` branch, and the `Transcriber` contract had no hook
  for such facts, so a second engine showed only `Transcription engine=<name>`, ffmpeg and the
  model. It now has one: an optional `Transcriber.facts(settings, which, run)` that defaults to
  nothing, implemented by whisper.cpp in `whisper_cpp.py`; `diag` asks `engine_for(settings)` and
  names no engine. A test registers a second fake engine and shows `diag` printing its facts. The
  seam is checked with fakes only, not with a real second engine.
- **Shared post-processing assumes Whisper's shape.** `convert/audio.py` line 110 prints the no-VAD
  notice, which names `extraction.asr_vad_model`, whenever the record says no VAD, even for an
  engine without that setting (the probe's run printed it). The Whisper phantom-phrase list is
  applied to every engine, and its fixed reason `ONLY_PHANTOMS` says "phrases Whisper produces";
  that text is stored in rows, so rewording it changes stored text. Neither stopped the probe
  engine: its row and text came out correct. The shared `asr_model`, `asr_vad_model` and
  `asr_threads` settings assume one model file and degrade to empty fields for an engine without one.
- **Whisper wording remains outside `whisper_cpp.py`:** the `--asr-engine` help names only the default,
  the settings error says "e.g. whisper.cpp", `make check-deps` checks only `whisper-cli`, and the
  README says "the only engine so far". Wording only.
- **Side finding, not about extensibility: `whisper_cpp._version` stores the whole `--version` line**
  as `engine_version` in every transcript's `.sidecars.json` row, where `diag` deliberately keeps
  only the number because the line can carry a build path or a user name. The check fed it
  `whisper.cpp version: 1.7.5 (built from /opt/builds/alice-private/whisper.cpp)` and the full line,
  path included, came back. What a real `whisper-cli --version` prints was not checked.
  **Fixed in the wave 134 follow-up:** nothing compares `engine_version` (`_made_otherwise` reads
  `engine`, `model` and `model_sha256`; the field is only written and read back), so the row now
  stores the version number only (the pattern `diag` uses, defined once in `whisper_cpp.py`),
  `unknown` when the output does not say or the command fails, and `""` with no binary. A row
  written earlier keeps its whole line.
- **Diag hook (wave 134 follow-up):** `Transcriber.facts(settings, which, run)` returns
  (label, value) pairs, none by default; the 5 s time-out on a probe stays `diag`'s, set by
  wrapping `state.runner`. What remains of the extensibility findings: the `audio.py` ones (the
  no-VAD notice naming `extraction.asr_vad_model` for every engine, the Whisper phantom list applied
  to every engine with its reason stored in rows; ENGINE-F2 of the wave), not fixed, with the
  wording-only items above, and no entry-point discovery (an engine is an import and a `register()`
  line).

Not checked: any real second engine; the workshop and `serve` paths (read to catch `UnknownEngine`
only); a ZIP holding audio under a second engine; the full suite on the probe's tree.

### 3. A voice note belongs to the line that carried it

**At import, record which file each line carried.** The map is stored as `media_lines` in
`unit_metadata.json`:

```json
"media_lines": [
  {"file": "audio_1.ogg", "source": "voice_messages/audio_1.ogg", "message_id": "message102",
   "ordinal": 2, "minute": "2024-03-12 14:41", "speaker": "Anna", "how": "export"}
]
```

**Computing it.**
- **A pure function computes the map:** `media_lines_for(part, body, destinations, *, by_id, zone)`.
  `destinations` maps an export path to the unit file name it landed as. Nothing is copied.
- **On an import or a refresh,** `_copy_media` (`importer.py:695-709`) returns `destinations`.
  Today it returns a flat list and skips missing files, so pairing by position would break.
- **On the metadata-only branch** (`importer.py:861-871`), which never calls `_copy_media`,
  `destinations` is built from each attachment's `Path(path).name`, matched against the stored
  `documents`. A basename that two own lines name leaves both unlinked.
- **Messages are paired with spans by offset.**
  1. Render `_line(message, by_id, zone)` for each own message in order (`importer.py:446-479`).
  2. Find its offset in the body.
  3. Take the chat span that starts there and is not `reference_only`.

  A line cannot be found by its text alone, because Telegram voice notes all read
  `[t] Anna: <voice message>`.
- **`ordinal`** is that span's 1-based index among `chat_spans(body)`'s chat spans that are not
  `reference_only`. It is computed from the body actually on disk, so import and index agree by
  construction.
  - WhatsApp has no message id, and minute plus speaker is not unique, so `ordinal` is the key.
  - System notes count. A system line's `speaker` is `(system)`, as rendered.
  - An RC22 continuation line that looks like a prefix starts a span of its own
    (`archive/chat_spans.py:38-41`). The message holding it still starts its own span at its
    first line and still links; later ordinals count the extra span.
  - A message whose line starts no span is left unlinked. `_line` always writes `[time] who:`,
    so this is a defensive rule.
- **`how`** says where the link came from: `export`, `body` or `reconstructed`.
  - The link's provenance is counted in the coverage block (module 4) and stored on passages
    (`passages.voice_link`, module 5). Records do not show it.
  - It is **not** a new `Evidence` value. The parties keep `headers`, because the line's prefix is
    still the statement. `Evidence` and `EVIDENCE_ORDER` (`archive/envelope.py:28-44`) are
    unchanged.
- **Entries from the body or from reconstruction** have `source: ""` and `message_id: ""`.

**Storing it.**
- **`_write_metadata` takes `media_lines` as a required argument** at both call sites. It builds
  metadata from scratch and keeps only `documents` from what was stored (`importer.py:765-800`).
  When it cannot compute a map, it keeps the stored `media_lines` as it keeps `documents`, so a
  later `--refresh` never silently drops a backfilled one.
- `documents` stays `[BODY_FILENAME, *media]` for compatibility.
- **Metadata costs no re-analysis.** It is not identity: `segment_identity` digests the body only
  (`importer.py:665-666`). Nor is it a source `--redo-changed-sources` reads
  (`importer.py:138-141`).

**Basename collisions.** Today two export files with one basename give one copy and the name
listed twice (`importer.py:704-708`). A file map makes that a correctness bug. The fix:
- For each export file, look up its path in the stored `media_lines` (`source` → `file`) first.
- Failing that, walk the candidate names `NAME`, `NAME_2`, `NAME_3`, … in `_unique_capped_path`'s
  order (`acquire/attachments.py:109-127`). Reuse the first candidate whose bytes are identical,
  and take the first free one only when none matches.
- `_unique_capped_path` alone would not do. It returns the first name that does not exist and
  never compares bytes, so each refresh would add another copy.
- A refresh calls `_copy_media` again on an existing unit (`importer.py:882-890`). It therefore
  never duplicates media already there.
- Files already in the archive are not renamed. On a `--refresh` of an older unit, a second file
  under a shared basename is copied for the first time, as `NAME_2`. That is counted and printed,
  and its new sidecar re-analyses the unit.

**Older units get the map in one of three ways**, each counted and printed:

1. **`import-chat --refresh` with the export.** This is authoritative. `_metadata_needs_update`
   (`importer.py:712-735`) compares the computed map with the stored one, so an unchanged export
   stamps old units through the free metadata-only path.
2. **WhatsApp, without the export.** `import-chat --backfill-media-lines` is archive-only and
   modelled on `run_fingerprint_backfill` (`importer.py:1496-1575`): dry run, counts, then load,
   mutate and dump the metadata.
   - It is wired in both `cli.py` and `importer.main` (`cli.py:95-107,1669-1678`). Like
     `--backfill-fingerprints`, it is refused with `--refresh`, `--reparse`, `--process` or
     `--from`.
   - A unit whose `message_id` is empty is WhatsApp: `unit_message_id` anchors on stated ids,
     and WhatsApp states none (`importer.py:546-555`).
   - The stored body keeps the attachment marker exactly as the export wrote it. The backfill
     reads it with `whatsapp._ATTACHMENT` in all three forms: `<angehängt: NAME>`,
     `<attached: NAME>`, and `NAME (Datei angehängt)` / `(file attached)`
     (`acquire/chat/whatsapp.py:86-90`).
   - It maps `NAME` to `Path(NAME).name` in the unit. When two own lines name the same basename,
     both stay unlinked.
3. **Telegram, without the export.** A unit with a stated `message_id` is Telegram. Its body says
   only `<voice message>`, and the placeholder depends on the link, not on the file
   (`acquire/chat/telegram.py:149-157,326`). Media are copied flat, so the `voice_messages/`
   directory is lost (`importer.py:704`). The map is therefore rebuilt only where nothing
   contradicts it (decision 4):
   - The burst has exactly one own `<voice message>` line.
   - The unit holds exactly one file named in Telegram's voice form,
     `audio_N@DD-MM-YYYY_HH-MM-SS.ogg`. The parser test uses this shape
     (`tests/test_chat_telegram.py:136-148`).
   - No other own line reads `<audio file>` (`telegram.py:124,145`), and the unit holds no other
     audio-suffixed file.
   - **The stamp in the name is not read until the owner confirms its clock.** The body's minute
     is on the declared zone's clock (`importer.py:268-276`), and which clock Telegram writes the
     stamp in is unverified, so an early check could refuse every correct link. Once the owner
     confirms it on one real export and records it here, a stamp that disagrees with the line's
     minute refuses the link.

     **Decided:** on 22 November 2026 the owner, asked which clock the stamp is on, answered "Es
     ist die Ortszeit des Sendens", the local time of sending. This was not confirmed on a real
     export, and the answer does not say whose local time. The stamp is read as wall clock on the
     declared zone, the clock of the line's minute. It must have the line's own minute and date,
     with no tolerance (the line is the send time floored to the minute, so an honest stamp has
     exactly that minute), and no other speaker may have an own line in that minute (a captioned
     voice note reads as a text line, and a minute-only line cannot tell the two apart), or the
     link is refused and the file counted as awaiting the export. A `--refresh` drops a stored
     reconstructed link that now fails either test; a link the export stated is never dropped by
     them ([wave 135](../waves/135-a-voice-file-is-no-longer-linked-to-a-line-from-another-minute.md)).
     The first build allowed a minute of tolerance and checked only the stamp; an adversarial review
     showed that still linked the wrong speaker within about two minutes, and the second rule and
     the removal of the tolerance answer it. Costs, not solved: an export made on another zone's
     clock than the declared one has every reconstructed link refused (whose clock a real export
     writes is unverified), and a reply by another speaker in the same minute costs that note's
     link.

     **Decided:** on 22 November 2026 the owner, told that the body's line has only the minute,
     answered (translated): "Since we want to attribute statements in conversations correctly and make
     them evaluable, the comment in the code is possibly wrong or comes from the past: where possible,
     of course attribute to the second!" A Telegram voice file's name carries `HH-MM-SS`. Where the
     export states the second (Telegram always, WhatsApp iOS), it is stored as `line_seconds` in
     `unit_metadata.json`, and the stamp must equal the line's second; another line refuses only in
     that very second. The body and the fingerprint stay minute-precise, because a digest rebuilt from
     the stored body must equal one from a fresh export. A line with no stored second keeps the minute
     rule above ([wave 136](../waves/136-a-line-is-told-from-its-neighbour-by-the-second-where-the-export-gave-one.md)).

   Anything else stays unlinked and counted. These links have `how: reconstructed`.

The local-only memory says the owner deletes real *mailbox* exports after import. This page
assumes the same of chat exports, so paths 2 and 3 may be the only ones available.

**At index time, the transcript takes the line's envelope.** In `unit_spans`'s non-body branch
(`analysis/attribution.py:383-385`), for a chat unit:
1. **Find the source file.** `record = written_sidecars(unit_dir).get(name)`, as `_page_html`
   does (`attribution.py:434-441`), never a subscript.
   - With a record, the source is its `source_file`.
   - With none, it is the sibling the sidecar's name derives from (`archive/units.py:480-486`:
     `audio_1.ogg.md` → `audio_1.ogg`) when that file exists. Otherwise the file has no line.
   - With the failed-branch rule in §1 this lookup cannot lose a transcript, and it cannot
     raise. A raise would escape `unit_spans` and turn every record of the unit into `no-source`
     (`index/build.py:738-749`).
2. **Look the source up** in `media_lines`.
3. **Cut the body** with `chat_spans`, even when the body itself is not cited.
4. **Take the span at `ordinal`,** and check it. `minute` is compared verbatim with `CHAT_LINE`'s
   group 1 (`YYYY-MM-DD HH:MM`), and `speaker` with its group `who` (`archive/chat_spans.py:61-72`).
   A link whose line disagrees on either is refused, and the voice note stays unattributed:
   unknown beats a guess.
   - For a forward, `who` is the forwarder: the envelope's `passed_on_by`, not `authors[0]`,
     which is the original author (`archive/chat_spans.py:236-244`).
   - For a forward, the minute is `passed_on_at`, because a forward has no `said_at`.

   The check runs here, on the body as it is at index time. Import computes the map from the
   same body, so the backfill is the only other place it matters.

**For a transcript**, the span kind is new: `voice`. Its envelope is the line's own:
- `authors` and `addressees` as the line states them;
- `said_at` is the line's minute;
- a forwarded voice note keeps `authors = forwarded_from`, `passed_on_by` = the forwarder and
  `passed_on_at` = the minute (`archive/chat_spans.py:236-252`).

Do **not** pass the line's envelope as `_whole_file`'s `sender`. That reads `authors[0]` as the
passer, which would make a forward's original author its passer (`attribution.py:408-413`).
Letter cues are not read on a transcript: "Hallo Anna, …" is speech, not a salutation.

**For any other file a chat line carried** (a photo's OCR, a PDF), it is a `document` span as
today. But `passed_on_by` / `passed_on_at` become the line's prefix name and minute, as defined in
step 4. This mirrors the mail rule (feature 40's attachment row) and closes the gap that a chat
attachment had no passer.

**Audio attached to a mail, or imported as a file,** is also a `voice` span.
- Its authors and addressees come only from what the model names in that file (`named_in`), else
  they are unknown.
- `passed_on_by` / `passed_on_at` are the mail's `From` and `Date`, as for any mail attachment.
- A voicemail's speaker is not the person whose mail system forwarded it.

**What `voice` touches:**
- `SpanKind` (`archive/envelope.py:47-54`).
- The coverage bucket in `record_roles._source` (`:490-504`): a new `voice` row, with the voice
  notes counted by `how`.
- `build._actors_for` (`:710-721`), which replaces actors only when the unit is a chat. A `voice`
  span in a chat unit is treated like `chat`. A mail's or an imported file's `voice` span keeps
  `event.actors`, because its authors come only from `named_in`.
- Feature 40's tables, which gain a row.

`about` still comes from exact names in the quote. Named-in-text `about` stays document-only.
`render`'s `said:` line and the workshop's `whoLine` need no change: they read the same
envelope.

### 4. Passages: every sentence the archive holds, cut and attributed

**One cut serves records and search.** A new function cuts **every** source file of every unit,
analysed or not:
`source_spans(unit_dir, sources, metadata, analysis | None, zone, members, raw_inputs)`.
`unit_spans` becomes a filter of it: the cited files only. Feature 40's decision 1 (attribution
is derived at `index` time from the files) then holds for search too, and a text hit's speaker
agrees with a record's.
- **With no analysis, `named_in` returns `()`.** Today it reads `analysis.participants`, which
  would be an `AttributeError` on `None` for every non-body file (`attribution.py:410-463`).
  - `mail_envelope`, `_participant_parties` and `_sent_at` already accept `None` (`:474,540,566`).
  - `chat_spans`, `members_for`, `_page_html` and `page_envelope` take no analysis.
- **The cited-file filter is applied only in `unit_spans`.** It dereferences `analysis.events`
  (`:364`).
- **A mail's envelope still comes from `email.eml`** (`attribution.py:486-496`), and `said_at` from
  metadata.
- **Each file is cut inside its own `try`.** Today one exception in `_spans_for` turns the whole
  unit's records into `no-source` (`index/build.py:738-749`). A file no record cites must never
  do that. A file that fails to cut is counted in the coverage block.

**Two source lists.**
- **What `load_unit` returns:** the body and the top-level `*.md` (`archive/storage.py:398-418`).
- **`raw_inputs`:** declared inputs of knowledge or imported-file units that have no sidecar
  (raw `.txt`, `.csv`, `.html` never converted). `load_unit` never reads them, but the knowledge
  path indexes them today (`build.py:785-803`).
  - They are read as the knowledge path reads them, with HTML through `html_to_text`.
  - They are chunked like documents.
  - They fall under the same 2,000,000-character limit as every other file.

Each file gets a `source` label:

| file | `source` |
|---|---|
| `message_body.txt` | `body` |
| a sidecar of a mail or chat attachment, not a transcript | `attachment` |
| a transcript (§1's `transcribed`) | `transcript` |
| an input of an `import-files` or knowledge unit, its sidecar, or a raw input | `imported` |
| an `import-url` page or its sidecar (`_page_url`, `attribution.py:399-417`) | `page` |

**Spans become passages,** small enough to show and rank, each keeping its parent span's
envelope:

| span kind | indexed text | split |
|---|---|---|
| `chat` | the message text after the line's `[time] Who…:` cue, so a name search hits roles rather than every line a person wrote. Offsets cover the whole line. A message whose whole text is a media placeholder (`<voice message>`, `<photo>`, …) is not indexed, and attachment markers are removed from the indexed text | one passage per message |
| `own`, `quoted`, `forwarded` | for quoted spans, the `plain` lines (no `>` markers). A quoted span's `text` and `plain` are split on `\n` in parallel: `_plain` gives them equal line counts (`archive/quoted_history.py:1012-1025`). A paragraph's offsets come from `text`; its indexed and shown text from the same lines of `plain` | paragraphs, grouped to about 1,200 characters; a paragraph over 4,000 is split at a sentence end |
| `document`, `page`, `voice` | as read | first at structure (OCR page markers `<!-- Page N … -->`, ZIP `## member` headings), then paragraphs as above |
| `other` | not indexed (headers, context markers), **except** the fallback when `mail_spans` or `chat_spans` could not cut. That is recognised as a single `other` span covering the whole file (`archive/quoted_history.py:374-383`, `archive/chat_spans.py:118-132`), and is indexed with an unknown speaker. Chat also emits ordinary `other` spans for headers and markers (`chat_spans.py:149,157`), so the kind alone does not identify the fallback | — |
| `reference_only` chat context | not indexed: it is the previous burst's own text, indexed in its own unit | — |

There is no per-file cap like `KNOWLEDGE_FTS_CAP` (80,000 characters, applied silently today);
chunking replaces it. A file over 2,000,000 characters is indexed up to that point and counted in
the coverage block, not truncated in silence.

**Quoted copies are hidden, not dropped,** the way feature 40's decision 2b hides records.
1. **`mail_spans` records where a block's header ends.** A new field on each quoted or forwarded
   `Span`, `header_end: int = 0`, is an offset into `text`, with its counterpart into `plain`.
   `_Cutter` sets it from `_Found.end` (`archive/quoted_history.py:523-531`), which today is
   internal to the cutter. It stays 0 when the block has no header. Every existing `Span`
   comparison, `partition_problem` included, is unaffected because the field defaults.
2. **The header lines are removed** before the test: the attribution line, or Outlook's header
   block. The header belongs to the block (`archive/envelope.py:147-148`), and `plain` keeps
   unmarked lines.
3. **Paragraphs left empty** by that removal are ignored.
4. **A paragraph is a copy** when its normalised text occurs (`occurs_normalised`) in the own text
   of one thread ancestor.
5. **The test runs before paragraphs are grouped.** A group is a copy only when all its paragraphs
   are.

Without steps 1–2, no copy would ever be hidden. A review probe cut the commonest reply shape,
"Am 12.03.2024 um 14:41 schrieb Anna …:" followed by the `>` quote with no blank line between
them. Its only quoted paragraph began with the attribution line and did not occur in the
original. A second probe cut an Outlook block (`-----Original Message-----`, From, Sent, To,
Subject, unmarked text): neither the cue nor the `>` marks locate its header, which is why the
cutter must record it.

The ancestor walk and own-text cache are `link_quoted_copies`'s (`index/record_roles.py:279-344`,
`_ancestors` `:521-530`, `_own_text` `:549-565`). A copy gets `copy_of_unit` and is hidden unless
`--with-quoted-copies` is given. Forwards are not deduplicated, as for records.

**Knowledge units join the same path.** `_index_knowledge_sources` is retired.
- Sidecars and bodies of knowledge units become `page` or `imported` passages, and raw inputs come
  through `raw_inputs`. Nothing findable today stops being findable.
- Raw HTML is no longer indexed beside its own sidecar. Today it is, markup included
  (`build.py:203-225,789-803`).
- Until module 6 replaces the query, `_units_for_text` also selects from `passages_fts`, with
  today's literal-phrase rule and `search_fold` applied to the query for both tables (module 5).

**Schema, `INDEX_VERSION` 13.** A rebuild, not a migration (`index/schema.py:47-50`).
- `passages` and `passage_roles` go in `SCHEMA`.
- `passages_fts`, and module 8's trigram table, go in `FTS_SCHEMA`. That is created only when
  FTS5 exists (`schema.py:408-422,468-472`), so a SQLite without FTS5 still builds an index.

```sql
CREATE TABLE passages (
    id                INTEGER PRIMARY KEY,
    unit_id           INTEGER NOT NULL REFERENCES units (id),
    file              TEXT NOT NULL,      -- as load_unit keys it, or a raw input read with no sidecar
    source            TEXT NOT NULL,      -- body | attachment | transcript | imported | page
    ordinal           INTEGER NOT NULL,   -- position within the file
    start_offset      INTEGER NOT NULL,   -- into the file's text as it was read
    end_offset        INTEGER NOT NULL,
    text              TEXT NOT NULL,      -- as shown; the FTS row holds its folded form
    span_kind         TEXT NOT NULL,      -- own | quoted | forwarded | chat | voice | document | page | other
    depth             INTEGER NOT NULL DEFAULT 0,
    said_at           TEXT,               -- the five said_at columns and passed_on_at, as in `statements`
    said_at_instant   TEXT,
    said_at_original  TEXT NOT NULL DEFAULT '',
    said_at_precision TEXT NOT NULL DEFAULT '',
    said_at_evidence  TEXT NOT NULL DEFAULT '',
    passed_on_at      TEXT,
    copy_of_unit      INTEGER REFERENCES units (id),  -- a quoted copy whose original is in the archive
    voice_link        TEXT NOT NULL DEFAULT '',       -- export | body | reconstructed; '' unless a voice span
    from_ocr          INTEGER NOT NULL DEFAULT 0,
    from_transcript   INTEGER NOT NULL DEFAULT 0,
    from_edited_text  INTEGER NOT NULL DEFAULT 0,
    suspect           INTEGER NOT NULL DEFAULT 0      -- holds a segment the manifest flags
);
CREATE INDEX passages_unit ON passages (unit_id);
CREATE INDEX passages_said_at_instant ON passages (said_at_instant);

-- One row per party per passage: record_roles' columns, keyed by passage. No `about`.
CREATE TABLE passage_roles (
    id          INTEGER PRIMARY KEY,
    passage_id  INTEGER NOT NULL REFERENCES passages (id),
    unit_id     INTEGER NOT NULL REFERENCES units (id),
    role        TEXT NOT NULL,                -- speaker | addressee | passed_on_by | signer
    value       TEXT NOT NULL DEFAULT '',
    name        TEXT NOT NULL DEFAULT '',
    address     TEXT NOT NULL DEFAULT '',
    normalised  TEXT NOT NULL DEFAULT '',
    person_id   INTEGER REFERENCES people (id),
    resolution  TEXT NOT NULL DEFAULT '',
    evidence    TEXT NOT NULL DEFAULT 'unknown',
    disputed    INTEGER NOT NULL DEFAULT 0,
    cue         TEXT NOT NULL DEFAULT ''
);
CREATE INDEX passage_roles_passage ON passage_roles (passage_id);
CREATE INDEX passage_roles_person ON passage_roles (person_id, role);
CREATE INDEX passage_roles_normalised ON passage_roles (normalised, role);

-- In FTS_SCHEMA: rowid = passages.id; the text is folded.
CREATE VIRTUAL TABLE passages_fts USING fts5(text, content='');
```

- **Separate tables, not `record_kind = 'passage'` in `record_roles`.** `statements` is keyed per
  record, and coverage counters and `--said-by` filter by record kind. Reusing the tables would
  put passages in every record count that forgets the filter.
  - The people resolution (`resolve_record_roles`) is generalised to take the table, so both
    resolve by one rule.
  - `_envelope_roles` and `moment_columns` (`record_roles.py:228-250,443-452`) are reused as
    they are.
- **Contentless FTS** (`content=''`) stores the index without a second copy of the text. A review
  probe on SQLite 3.45.1 confirmed that `MATCH` returns the rowid and `bm25()` works on such a
  table. Snippets are cut in Python from `passages.text` (§5), because the indexed text is folded
  and FTS5's `snippet()` needs the content.
- **Folding.** `search_fold(text)` maps `ß→ss` and `ẞ→SS` before insert and on the query, for
  `passages_fts` and for the existing `fts`. unicode61 already folds case and diacritics, so
  "Muller" finds "Müller". `ue ↔ ü` is not folded ([left alone](#what-it-deliberately-leaves-alone)).
- **`documents` gains `transcribed INTEGER`** (NULL = nothing recorded), beside `used_ocr`
  (`build.py:346-395`). It is set by §3 step 1's rule, so a kept transcript is still marked.
- **`meta` gains `search_fold = "ss"` and `passage_rules = "1"`.** A later change to the cutting
  rules bumps the second, and `query` names it in a note.
- **The workshop's version mismatch now says "rebuild".** Today it shows "No index. Build one
  first" for both a missing and an outdated index (`serve/http.py:491-493`). This bump makes
  every user hit it.

**`index` prints the coverage**, as feature 40's block does:

```
  searchable text   records 41,203 · passages 388,410
  passages          body 211,002 · attachments 97,331 · transcripts 1,204 · imported 51,060 · pages 27,813
  said by           known 301,550 (headers 280,114 · quoted-header 11,020 · letter 6,333 · …) · unknown 86,860
  quoted copies     44,120 hidden (original in the archive)
  from OCR          18,410 · from a transcript 1,204 (suspect 37)
  voice notes       linked to their line 1,170 (export 960 · body 0 · reconstructed 210) · unlinked 34
  files             not cut 0 · cut short 2 (over 2,000,000 characters)
```

(Numbers are illustrative of the shape only.)

**Build time is a gate.** The workshop rebuilds the whole index synchronously after every
annotation and correction (`serve/http.py:271-286,694,736`).
- **Why a dedicated archive.** `make testdata` builds a small mail-only archive
  (`Makefile:58-62`, `tests/fixtures/mailbox.py`), so it would never exercise chat passages.
  Chat passages are the expensive kind:
  - every chat passage gets one addressee row per conversation member
    (`archive/chat_spans.py:255-264`);
  - every role row is resolved in Python (`index/people.py:749-761`).
- **The gate's archive.** A generator under `tests/fixtures/` writes it into `.bench/`:
  - `make testdata`'s mail;
  - the chat fixtures repeated to at least 10,000 units;
  - knowledge units;
  - sidecars written directly as files, so no `convert` and no engine is needed. CLAUDE.md
    forbids running `convert` unless asked.
- **Measured** before and after module 5: `index` seconds, `passage_roles` rows per passage, and
  the index file's size.
- **The gate trips** if a full rebuild more than doubles, or exceeds 10 s per 10,000 units. The
  module then stops and reports to the owner before query work begins.
- **The known remedies, in order:**
  1. Do not write `conversation`-evidence addressee rows for passages. `--said-to` then matches a
     chat passage through its conversation's members.
  2. A per-unit passage cache.

  Neither is built speculatively.

### 5. Asking for text

**Syntax** (`query --text`, the workshop's Text box, `queries.json`):
- **Bare words are ANDed, each as a prefix.** `Zahlung` finds Zahlungen and Zahlungserinnerung.
  A word shorter than three characters is matched whole.
- **`"quoted words"` is an exact phrase,** with no prefix: the old behaviour, now opt-in.
- **A token with digits or punctuation** (`1.840,00`, `4711/23`) becomes a phrase of its parts,
  with no prefix.
- **Every token is emitted as an FTS5 string,** with `"` doubled: `"tok"*` for a prefix,
  `"a b c"` for a phrase. AND, OR, NOT, NEAR, `:` and `-` are therefore always words, never
  operators. A review probe confirmed that a bare `AND` raises an FTS5 syntax error, and that
  `text:foo` is read as a column filter. A test feeds the input `AND OR` and expects no error.
- **AND holds within one FTS row:** one passage, or one record field. A unit is selected when any
  one row matches.
- **Folding** applies to the query as to the index.

`Kosten Schule` now finds "Kosten der Schule".
- "Zahlung" inside "Mietzahlung" needs a substring index (decision 2).
- "Schule" in "Schulkosten" needs decompounding (decision 2c). The joining form drops the "e", so
  no substring reaches it, while the prefix `Schul` already does.

**What matches.** Today `search` intersects unit-id sets in Python (`index/query.py:1214-1257`):
text is one set (`:1239-1240`), and the role and said-at filters are event clauses hard-coded to
`record_roles` / `statements` on `events.id` (`:455-476,535-560`). Decision 3a cannot be built as
one more unit set. If the record side still carried the role clause, a unit whose only match is
Anna's passage would be dropped by the intersection. So, when `--text` is given:

1. **The text predicate returns rows, not units.** `_units_for_text` returns:
   - the matched event ids: `fts.ref_id` where `field IN ('description', 'quote')`;
   - the units matched only through `subject` or `gist`;
   - the matched visible passage ids.
2. **The role and said-at clauses take the table and key as parameters.** `_RoleFilter.clause` and
   `_said_at_clause` are applied to `record_roles` / `statements` on `events.id`, or to
   `passage_roles` / `passages` on `passages.id`.
3. **With `--said-by`, `--said-to`, `--said-since` or `--said-until`** (decision 3), the text
   selection is the union of:
   - records whose description or quote matches **and** whose roles satisfy the filters;
   - visible passages that match **and** satisfy them.

   Subject and gist rows have no speaker, so they do not satisfy a role or said-at filter.
   `_units_for_events` then carries no role or said-at clause, so those filters are not applied
   a second time.
4. **Under a unit,** only records that match both the text and the role filter are listed and
   counted in `matched_records`. `role_coverage` is counted over the records that contain the
   text.

So `--said-by Anna --text Miete` means "Anna said something containing Miete": in a record, or in
her own words. A unit with no record of Anna's but a passage of hers is selected, and a test
asserts it. Passages resolve people by the same rule as records.

- **`--about` asks about records only.** Passages carry no `about` (below). With `--about` and
  `--text`, text hits come from records, and a note says so.
- **Record-only filters** are `--kind`, `--since`, `--until`, `--date-check`, `--verified-only` and
  `--unanswered` (as built: `_RECORD_ONLY_FLAGS`; `--grade` is not among them).
  - They ask about records, and `--since`/`--until` about the date a record is *about*
    (`query.py:645-661`).
  - Beside `--text` alone, a passage hit does not satisfy them: the unit must also hold a record
    that does, and a note says so.
  - Beside `--text` **and** a person or said-at filter, one record must satisfy everything
    (`_records_alone`): passages are not searched, and a note says so. A hit is lost by design: a
    passage of Anna's holding the word, next to a record of hers that does not hold it, is not
    found when a record-only filter is set.
  - `--said-since`/`--said-until` bound passages by when they were said. The workshop sends
    `since`/`until` with a text (`serve/static/query.js:90-91`), so its date fields are labelled
    accordingly.
- **Quoted copies.** `--with-quoted-copies` (`cli.py:1286-1296`) now shows passages with
  `copy_of_unit` too. Its help text and the hidden-copies note name records and passages
  separately.
  - Today a unit whose only text hit is a quoted-copy record is selected and then shows no record
    (`query.py:440-443,708,1239-1240`).
  - From now on, a quoted-copy record no longer selects a unit through `--text` unless the flag is
    given, as for passages.

The functions this touches in `index/query.py`:
- `QuerySpec`, `QueryResult`, `UnitHit`;
- `_fts_phrase`, which the parser replaces;
- `_units_for_text`, `_RoleFilter.clause`, `_role_filter_for` (its literal-match count is events
  only, `:495-498`), `_said_at_clause`, `_event_clauses` and `_units_for_events`;
- `_count_quoted_copies`, `_role_coverage` and `_count_said_at_unknown`;
- `search`, `render_text`, `render_json`, `spec_from_args` and `run_query`.

Outside it: `saved_queries.spec_from_payload`, and `cli.py`'s `--text` help (`:1199-1211`), which
says "Matched literally" and is rewritten.

**What is shown.** Under each unit come the records as today, then up to `--passages N` (default
3) matching passages, in file order. The who-line is the one records use (`_who_line`,
`query.py:1498-1524`), so it always has a `to` segment:

```
2024-03-12  chat      WhatsApp/Familie/2024-03-12_1441_…
  » audio_1.ogg.md · from a transcript · by Anna [headers] · to Bob [conversation] · 2024-03-12 14:41
    "… ich überweise die **Miete** morgen früh …"
  » message_body.txt · by Bob [headers] · to Anna [conversation] · 2024-03-12 14:52
    "… die **Miete** ist schon da …"
```

**Snippets and highlighting.** A helper `search_fold_display(text)` returns the folded text and a
map back to the original. It is used for the snippet's highlight; the no-FTS5 fallback reads text
through `match_fold` as well, so both apply the token rule: casefold, diacritics removed, `ß→ss`
(an approximation of `unicode61`: see the fallback below).

**The summary line** adds passages and their honesty notes:
`3 unit(s) matched · 2 record(s) · 7 passage(s) (12 quoted copies hidden; 1 with no known speaker; 1 from a transcript flagged as possibly not speech)`.
The same counts are appended to `result.notes`, together with the `--about` restriction. The
workshop already shows `notes` (`serve/static/query.js:367-368`), so they reach it without
waiting for RW6.

**JSON.** Each `units[].passages[]` has the record's role shape, so `query.py`'s `_who_line` and
the workshop's `whoLine` (`serve/static/who.js:30-40,94-131`) render passages unchanged:
- `roles` as `_roles_json` produces it (`query.py:1660-1677`): speaker, signer, addressee and
  passed_on_by, with no `about`;
- `span_kind`, `said_at`, `said_at_shown`, `said_at_original`, `said_at_precision`,
  `said_at_evidence`, `passed_on_at` and `copy_of`;
- `file`, `source`, `start`, `end`, `snippet` and `voice_link`;
- `from_ocr`, `from_transcript`, `from_hand_corrected_text` (the name records use in query JSON,
  `query.py:1746`) and `suspect`.

Records gain `from_transcript` too. At the top level, `matched_passages`, `passage_copies_hidden`
and `passages_speaker_unknown` are new.

**Ordering** stays newest first. `--by-relevance` orders units by the lowest (best) `bm25()` among
their matching passages.
- Units matched only through a record row follow, newest first. `bm25` values from `fts` and
  `passages_fts` cannot be compared, because the tables differ in row counts and lengths.
- Without `--text`, `--by-relevance` is refused with a note.

**Invocation settings.** `--passages` and `--by-relevance` are like `--limit`
(`saved_queries.py:9-11`):
- they are never written to `queries.json`;
- they are accepted with `--load` (`query.py:2041-2047`);
- the workshop's payload carries them beside `limit` and `offset` (`serve/http.py`'s `_page`).

**Without FTS5,** as built (`index/text_match.py`), no `LIKE`: SQLite's `LIKE` folds ASCII case
only and has a pattern-length limit. Instead:
- `match_tokens` and `passage_tokens` are registered with `conn.create_function`. Each reads a row
  as the tokens FTS5 would index (a passage through `passages.indexed_text`), folded by
  `match_fold`.
- Each term is matched with `instr` over those tokens, ANDed, over records, analysed units'
  subject and gist (`analysis_state = 'analysed'`, as FTS5 indexes them) and passages alike.
- It matches inside words and is slower, so it can find more than FTS5, never less; a note says so.
  `match_fold` approximates `unicode61`: NFKD also folds compatibility forms (the ligature "ﬁ",
  full-width digits) and every combining mark is stripped.
- Narrowed, not exact: it reads `units.subject`, which prefers the metadata subject, where FTS5
  holds `analysis.subject`; closing that needs a stored column.

**The query text** is read in NFC, and control (Cc) and format (Cf) characters that are not
whitespace are dropped before it is parsed; a term of any length is accepted.
`QueryResult.passages_said_at_unknown` counts the passages holding the text, and satisfying every
other filter, that have no `said_at` under `--said-since`/`--said-until`; a note and a summary
clause report it. In the records-alone case the unresolved-person note counts no passages.

**The workshop.** When a text is given, the hit's blurb becomes the first passage's snippet,
instead of the gist (`serve/static/query.js:252-258`). The blurb is escaped as plain text
(`:305`), so the passage's `whoLine` is rendered beside the caption, not inside the blurb.

**`queries.json` changes meaning, in both directions.**
- A saved `text` alone matches more than before: prefixes, ANDed words, every source text.
- A saved `text` combined with `said_by`, `said_to`, `said_since` or `said_until` can do either:
  - lose units, where the text was in another person's record;
  - gain them, where it is the person's own words in a passage.

The wave and README say both, and nothing is migrated.

### 6. Saying where a sentence came from

- **`report`.**
  - `records_from_transcript` is counted beside `records_from_ocr`. It is fed by §3 step 1's rule.
  - Transcript records stop counting as `records_from_text_layer` (`analysis/report.py:337-398`).
    The percentage's denominator becomes
    `records_from_ocr + records_from_transcript + records_from_text_layer` (`report.py:637`).
  - A record citing a ZIP sidecar counts as text layer. The line says ZIP members are not split
    out.
  - The text line reads `-- from a transcript   N  (x% - machine-heard speech, not the audio
    itself)`. JSON gains `records_from_transcript`.
- **`unit_summary.md` and the timeline.** `render` is pure and reads no files (its docstring).
  - A `derived` mapping (file → `transcript`) is passed in, the way `said` is.
  - A record's `source:` line then ends `— machine transcript of audio_1.ogg`.
  - `derived` is passed to `render_timeline_document` and `render_shard` too, so the timeline's
    `source:` lines (`shards.py:199`) carry the mark.
- **`query` and the workshop.**
  - `from_transcript` is set beside `from_edited_text` in `index/unit_view.py:111` and
    `index/timeline.py:228`, and for query records from `documents.transcribed`.
  - Records show `from a transcript` beside the existing `from hand-corrected text`
    (`index/query.py:1655-1656`, `serve/static/corrections.js:168`).
  - `reviewBadges` appears only in the unit view and the timeline, so passages in query hit lists
    get a badge of their own.
  - A passage flagged `suspect` is marked `possibly not speech`.
- **Audio in the workshop.**
  - `_file_kind` gains `audio` (`index/unit_view.py:453-470`), and `showFile` renders
    `<audio controls>` from `/api/file`. Today an `.ogg` would be fetched and printed as text in
    a `<pre>` (`serve/static/query.js:449-470`).
  - Two server changes are needed for that. `/api/file` gains single-range `Range: bytes=a-b` →
    206 support: today it returns the whole file with 200 (`serve/http.py:828-843`,
    `index/unit_view.py:331-346`), and Safari's media element is known to require byte ranges.
  - `unit_file` maps the audio suffixes explicitly: `.ogg`/`.oga`/`.opus` → `audio/ogg`, `.m4a` →
    `audio/mp4`, `.mp3` → `audio/mpeg`, `.wav` → `audio/wav`, `.aac` → `audio/aac`, `.flac` →
    `audio/flac`, `.amr` → `audio/amr`, `.caf` → `audio/x-caf`. Python's built-in table knows
    none of `.ogg`, `.oga`, `.m4a`, `.flac`, `.amr` or `.caf` without the system's `mime.types`,
    and the response carries `nosniff` (`serve/http.py:129`).
  - Where the browser still cannot play a codec, a download link is shown. Whether Safari plays
    Ogg Opus was not checked.
- **`diag`** adds the engine's facts next to the provider's (`diag/machine.py:74-114`):
  - the engine, and whether its binary and ffmpeg are found;
  - `whisper-cli --version` (as built; since wave 134 these two facts come from the engine's own
    `facts()` hook, so any registered engine names its own);
  - the model's file name and size;
  - VAD on or off.

  It records no paths, so redaction is unchanged.
- **`make check-deps`** adds whisper-cli (`brew install whisper.cpp`). ffmpeg is already listed
  (`Makefile:36-41`).

The model is **not** told that a source is a transcript. That would mean changing the extraction
prompt, which moves `prompt_id` and makes the whole archive stale. *What it deliberately leaves
alone* says when that would be worth it.

## Decisions for the owner

Formerly DECISIONS #35, now settled and removed from there. Each has a recommendation, and a
**Decided:** paragraph below it.
- A module that depends on an undecided one asks before it starts.
- The exception is module 2. It builds on 5a, 6a and 7a unless the owner has decided otherwise
  before it starts. Its wave records them as **Decided** here, and strikes them from #35.

### 1. Whose words a chat voice note is (module 4)

- **a. The speaker's own,** span kind `voice`, with the line's envelope: the voice note is that
  person's message, heard by a machine.
- b. A document the speaker passed on: author unknown, passed on by the speaker.

**Recommendation: a.** A voice note is a chat message spoken rather than typed. The trust marker
(from a transcript) carries the doubt about the words, not about who sent them.

**Decided:** a (21 November 2026). A chat voice note is the speaker's own words: its span kind is
`voice`, and it takes the envelope of the line that carried it. Built in
[wave 128](../waves/128-a-transcript-belongs-to-whoever-spoke-the-line.md).

### 2. Words inside compounds (module 8)

"Zahlung" in "Mietzahlung" and "Kosten" in "Schulkosten" are not reached by any prefix.
- **a. A second, contentless FTS5 table with the `trigram` tokenizer.**
  - It finds a word that occurs letter for letter inside a longer one.
  - It does not find "Schule" in "Schulkosten", where the joining form drops the "e". That needs
    (c).
  - It is used as a second pass, and its hits are listed apart as "inside a longer word".
  - It uses `tokenize='trigram remove_diacritics 1'` where the probe accepts it (SQLite 3.45.0
    and later). A review probe found that without it, `muller` misses "Müller" there, while the
    first pass finds it. Otherwise diacritics are stripped in Python (NFKD, combining marks
    dropped) before insert and query.
  - Only `MATCH` is used: `LIKE` cannot read a contentless column.
  - Trigram needs three characters, is larger, and ranks worse.
- b. Leave compounds alone.
- c. A German decompounding dictionary: a dependency and a data file.

**Recommendation: a, after measuring** its size and build time on the gate's archive (module 8
reports both). German compounds are where a word search misses most. Module 8 probes whether the
trigram tokenizer exists with `has_fts5`'s method, and degrades to (b) where it does not.

**Decided:** a (21 November 2026). Words inside compounds are found with a trigram table, after
measuring its size and build time, as module 8 does.

The owner had also asked whether a German dictionary (c) would help in any case. Module 8's
measurements are in [wave 133](../waves/133-a-word-inside-a-compound-was-never-found.md): the
second list was noisy for common words.

**Decided:** a stop list (22 November 2026), in the owner's words (translated): "Of course Zahlung
must also find Mietzahlung. Frequent German words such as articles (der) should not be searched, by
a list of stop words, as indexing systems like Elasticsearch use." So 2a stands as built in [wave 133](../waves/133-a-word-inside-a-compound-was-never-found.md)
and its second pass skips function words, built in
[wave 134](../waves/134-a-common-word-no-longer-searches-inside-other-words.md): a word in
`index/stop_words.py` still has to hold as a word and is named in a note. Option c, the
dictionary, is **not built**, and no minimum length was added. What it would address is measured in
wave 134: among content words `ende` (2,556 unrelated inside passages) and `tag` (2,224) stay
noisy. Whether that was worth a dictionary the owner then answered on 22 November 2026 ("Ja, als
Feature 43"): it is proposed as
[feature 43](43-a-word-list-tells-a-compound-part-from-a-coincidence.md), with eleven decisions for
the owner. Modules 1, 4 and 5 of it are built; modules 6 and 7 are not, by the owner's decision of
24 November 2026.

### 3. `--said-by` with `--text` (module 6)

- **a. The text was said by that person** (row-level), as §5 describes.
- b. As today: a unit containing the text in which some record was said by that person.

**Recommendation: a.** Feature 40's rule is that who said it is asked of records, not units, and
passages make it answerable for text. Saved queries that combine the two change in both
directions (§5), and the wave says so.

**Decided:** a (21 November 2026). `--said-by` together with `--text` means that person said the
text. Module 6 builds it; nothing is built yet.

### 4. Telegram voice notes when the export is gone (module 3)

- **a. Reconstruct only the links nothing contradicts** (§3, path 3), with `how: reconstructed`,
  and count the rest as unlinked.
- b. Only `--refresh` with the export.

**Recommendation: a.** The owner deletes real exports after import: the local-only memory says so
of mailbox exports, and this page assumes it of chat exports. Under (b), then, every older
Telegram voice note stays without a speaker. A unique pairing that the unit's files do not
contradict is a cross-check, not a guess.

**Decided:** a (21 November 2026). Without the export, only the Telegram links nothing
contradicts are reconstructed; the rest stay unlinked and counted. Built in
[wave 127](../waves/127-a-lone-voice-note-is-found-again-without-its-export.md).

### 5. Audio inside ZIPs and behind web links (module 2)

- **a. Transcribe audio inside ZIPs; do not fetch audio linked from a page in `import-url`.**
- b. Both.
- c. Neither.

**Recommendation: a.** A ZIP's member is something someone sent, and is bounded by the bomb limits
(`convert/zipped.py:74-90`). A web page's audio is a download nobody sent.

**Decided:** a, by this page's rule for module 2: the owner had not decided otherwise when
[wave 125](../waves/125-a-voice-message-is-heard-on-this-machine.md) built it (21 November 2026).

### 6. Registering the converter where no engine is installed (module 2)

- **a. Always registered.** A voice note on a machine without whisper.cpp is a counted failure,
  with every missing piece and its install command in one reason.
- b. Registered only when an engine is found. Voice notes stay under "No Extractor For Format"
  there, and discovery differs per machine.

**Recommendation: a.** The count should say what is missing and how to fix it, and the same
archive should count the same way on every machine.

**Decided:** a, by the same rule, in
[wave 125](../waves/125-a-voice-message-is-heard-on-this-machine.md).

### 7. The default model in the README (module 2)

The setting is a path, so this is advice, not code:
- **a. `ggml-large-v3-turbo.bin`**: 1.5 GiB. Its digest is `4af2b29d…e941` in
  [models/README.md](https://raw.githubusercontent.com/ggml-org/whisper.cpp/master/models/README.md).
  The column is headed "SHA" and holds 40 hex digits, so SHA-1. The manifest records SHA-256, so
  checking a download against the README needs `shasum -a 1` once; `model_sha256` is not that
  value.
- b. Its `q5_0`: 547 MiB.
- c. `ggml-medium.bin`.

**Recommendation: a**, pending the owner's measurement below. Nobody has measured German accuracy
on the owner's voice notes.

**Decided:** a, by the same rule, as the README's advice
([wave 125](../waves/125-a-voice-message-is-heard-on-this-machine.md)). It is still pending the
owner's measurement, and changing it later changes one line of the README and no code.

The VAD model is `ggml-silero-v6.2.0.bin` from `ggml-org/whisper-vad`. Its size, 885,098 bytes,
equals v5.1.2's, so it is identified by digest (`vad_model_sha256`), not by size.

## What it deliberately leaves alone

- **Who is speaking within one recording.** A voice note has one speaker, and the chat says who.
  A recording with several people talking needs diarisation: a separate feature.
- **Video.** Telegram's round video messages, `.mp4` and `.mov` are not transcribed. Their audio
  track could be, through the same boundary, later.
- **Timestamps in the transcript.** They would break verification of any quote spanning two
  segments (§1). Voice notes are short. A long recording that needs "where in the audio" can get
  segment times in the manifest later, outside the text.
- **Telling the model that a source is a transcript or OCR.** It moves `prompt_id`. If a
  measurement shows the model treating transcripts worse than typed text, it joins
  [the next prompt batch](../DECISIONS.md#batched-a-prompt-change-next) then.
- **`ue ↔ ü` equivalence.** Folding `ue` breaks words like "neue" and "Feuer" in ways a reader
  cannot predict. unicode61 already makes "Muller" find "Müller". Only `ß → ss` is folded.
- **Stemming.** RQ12 names it beside prefixes. Prefixes cover German inflection's most common
  case ("Zahlung" → "Zahlungen"). Stemming stays open.
- **`about` on passages.** Scanning every passage for every alias is the expensive half of
  feature 40's `about`. Records keep it; `--about` with `--text` says so.
- **Translations** are not indexed. Their offsets do not map to the source, and their front matter
  records no locality although `translate` accepts `--remote`
  (`archive/translation_record.py:40-48`).
- **A per-unit passage cache.** It is built only if the build-time gate says so.
- **RQ9 and RW6 stay open.**
  - RQ9: `--verified-only` drops text hits that have no record.
  - RW6: the workshop omits the CLI's honesty notes.

  This feature puts its own notes into `result.notes`, which both outputs show, and changes
  neither rule.
- **Action items in the workshop** still show no who-line (`serve/static/query.js:483-489`), and
  timeline shards show `said:` only after `render`. Neither is this feature's to change.
- **The features index's list numbering.** It renders entries from 22 on with shifted numbers,
  because CommonMark ignores item numbers after the first. That predates this page.

## Measuring it

Only the owner runs steps 1–3, on their own machine and archive. An agent never points the
pipeline at real data.

1. **Accuracy on the owner's own voice notes.** After `convert --only opus,ogg,m4a`, listen to ten
   voice notes and read their transcripts. Count the words that are wrong, missing or invented,
   and note any `suspect` flag that was real speech. This decides decision 7, and whether VAD
   stays optional.
2. **Determinism on the Mac.** Run `convert --force --unit <unit> --only <suffix>` twice on one
   voice note. The second run must print `Unchanged: … (re-extracted, same text)`, and leave the
   sidecar's bytes, words and paragraph breaks alike, and its mtime untouched. A plain second run
   would only skip. If it is not unchanged, the mtime signal is unreliable for transcripts, and
   that is reported before module 3.
3. **Speed.** Seconds of audio per second of wall clock, per model, on the owner's Mac. `convert`
   prints the duration in its `detail`, on a write and on `Unchanged:`.
4. **The index**, on the gate's archive (verify-agent): build time, `passage_roles` per passage
   and file size before and after modules 5 and 8, and the coverage block.
5. **Search recall,** as tests over synthetic fixtures. Each fails before and passes after, except
   the `Muller` case, which is a regression guard for the folding and passes both times:
   - `Zahlung` finds "Zahlungen";
   - `Kosten Schule` finds "Kosten der Schule";
   - `Strasse` finds "Straße";
   - `Muller` still finds "Müller", tested on a body passage;
   - a phrase in an unanalysed mail's body is found;
   - a sentence of a PDF attachment is found, with its passer;
   - a transcript's sentence is found with the voice note's sender and minute;
   - a reply's quoted copy is hidden and shown with `--with-quoted-copies`. This holds for a reply
     whose quote follows its attribution line with no blank line between them, and for an
     Outlook-style header block;
   - `--said-by Anna --text X`:
     - finds Anna's sentence in her own message, and the unit of an Anna passage that has no
       record of hers;
     - hides Bob's reply quoting her as a quoted copy, since its quoted passage is attributed to
       Anna too. With `--with-quoted-copies` it appears, marked as a copy;
     - lists a reply quoting a message that is not in the archive, as Anna's words in quoted
       history;
   - module 8 only: `Zahlung` finds "Mietzahlung", listed as "inside a longer word".

## Order of work, in small modules

**Each module is one change with its tests and its docs:** a wave via
[`wave-doc`](../../.claude/skills/wave-doc/SKILL.md), this page's *What shipped*, and every index
it touches.
- **When the first module ships,** the change also:
  - adds a row to the Built table in `docs/features/README.md`;
  - retags entry 42 there as partly delivered;
  - updates this page's Status line.
- **When a decision is settled,** its **Decided:** paragraph goes here. All seven are settled, and
  DECISIONS #35 is removed.

**Agents.** Paths are disjoint within a module.
- [pipeline-agent](../../.claude/agents/pipeline-agent.md) writes `src/` and tests. Its definition
  does not cover `serve/`, `diag/`, `Makefile` or `pyproject.toml`, so the dispatch prompt names
  those paths explicitly for the modules that change them (1, 5, 6, 7).
- [docs-agent](../../.claude/agents/docs-agent.md) writes the record.
- [verify-agent](../../.claude/agents/verify-agent.md) measures and re-checks.

**Dependencies.** Module 1 depends on no open decision. Module 2 depends on decisions 5–7 and
builds on their recommendations unless the owner has decided otherwise.

1. **The engine boundary and whisper.cpp** (`convert/speech/`).
   - `Transcriber`, `Transcript`, `TranscriptRecord`, the engine registry and its local-only
     refusal.
   - `decode.py`: ffmpeg with `-t`, `-protocol_whitelist file` and the `file:` input.
   - `whisper_cpp.py`: the argv, `--version`, the JSON read as bytes, and exit codes.
   - `phantoms.py`, typed by hand.
   - The run-scoped check state, its lock, and `speech.reset_checks()`.
   - The settings and their validation. The engine name is checked at `run_extraction`'s start.
   - **Tests.** Subprocesses go through one injectable runner, and binary lookups through an
     injectable `which`. Every test pins it or sets `PATH` to `tmp_path` only. Tests drive fake
     `ffmpeg` and `whisper-cli` executables written into `tmp_path`, with no network, and assert:
     - the pinned argv, with `-l` always present and the protocol whitelist on ffmpeg;
     - every non-zero exit is a failure, and so is exit 0 without JSON;
     - lenient JSON parsing, with invalid UTF-8 replaced and counted;
     - no subprocess starts while `asr_model` is empty;
     - every failing check is reported in one fixed reason;
     - a second `run_extraction` in one process re-checks after the engine appears;
     - an empty transcription gives an unknown language;
     - the phantom rules, and the list lengths;
     - a URL model path is refused;
     - a non-local engine is refused;
     - an unknown `asr_lang` is refused in settings.
   - **The opt-in real run.**
     - Marker `asr`, option `--run-asr`, and option `--asr-model PATH` beside it
       (`tests/conftest.py:52-64`). This is not an `EMAIL_TO_DISK_*` variable: every unknown one
       makes each CLI run warn (`settings.py:759-812`).
     - `make test-asr ASR_MODEL=…`, a target beside `test-ocr` (`Makefile:79-80`), added to
       `.PHONY` (`:1`) and to `help` (`:13`).
     - It synthesises German speech locally (`say -v Anna` on macOS, `espeak-ng` elsewhere),
       encodes `.opus` with ffmpeg, and transcribes. It asserts the key words, and that two runs
       give identical text.
   - **Docs:**
     - `README.md`: install, the model download as an operator step, and the `config.json` keys;
     - `README.md`'s Development section: `make test-asr`.
2. **The converter** (`convert/audio.py`) and its record.
   - The registry line; the new `ConversionResult`, `SidecarRecord` and `ConversionRecord` fields;
     `render_manifest` writing transcript keys only for transcripts.
   - The driver's manifest rows (`convert/driver.py:260-346,482-497`):
     - skip;
     - failed, keeping a successful row when the sidecar is still on disk;
     - `_marked_record`;
     - `storage._reconstructed_record`.
   - Stats `via transcription`, progress `detail` (also on `Unchanged:`), and ZIP counting with
     `transcribed_members`.
   - The once-per-run reason, the waiting line, the summary line, and the engine-changed notice,
     ZIPs included.
   - The `import-url` exclusion for page links, the `--process` report line, and the workshop
     Redo rule.
   - `markitdown_engine()` without MarkItDown's `AudioConverter`.
   - `test_unreadable_attachments` moved, and `test_extractors`' registry names.
   - **Tests:**
     - a skip carries every transcript field;
     - a failed `--force` keeps the row and sets `last_error`;
     - `_marked_record` marks an audio source's sidecar `transcribed`;
     - an OCR row's JSON keys are unchanged;
     - a ZIP with an audio member gets `transcribed_members`, and its sidecar bytes are identical
       across two engine-less runs in reverse file order;
     - the engine-changed notice prints once and names `--only zip`;
     - `import-url` does not fetch a page's `.ogg` link;
     - the `--process` report line and the not-transcribed summary line;
     - Redo keeps transcripts unless asked;
     - the two MarkItDown tests.
   - **Docs:** `artifacts.md` (the transcript sidecar row and the new `.sidecars.json` fields).
3. **The map from file to line** (`acquire/chat/`).
   - `media_lines_for`, and `_copy_media` returning `destinations`.
   - `media_lines` on both import paths.
   - The collision walk, and the refresh comparison.
   - `_write_metadata` keeping a stored map.
   - `--backfill-media-lines`: WhatsApp from all three marker forms; Telegram per decision 4,
     without the stamp (built afterwards, [wave 135](../waves/135-a-voice-file-is-no-longer-linked-to-a-line-from-another-minute.md)).
   - **Fixtures:**
     - a WhatsApp voice note. None exists: `tests/fixtures/chat.py` writes only
       `<angehängt: NAME>` lines for pictures and PDFs;
     - Telegram's `message102` file renamed `voice_messages/audio_1@12-03-2024_14-41-00.ogg`;
     - a forwarded voice note, and an `<audio file>` line with an `.ogg` in `files/`.

     The `asdict` round-trip test needs only its placeholder map extended
     (`tests/test_chat_telegram.py:286-297`). No `ChatMessage` field is added.
   - **Tests:**
     - a forwarded voice note links, with the cross-check on the forwarder;
     - a message holding an RC22 pasted prefix still links to its own first line, and a voice
       note after it links to its own span;
     - two different files sharing a basename, refreshed twice, give exactly two files;
     - a backfilled map survives a later `--refresh`;
     - a missing Telegram voice file beside an `<audio file>` stays unlinked.
   - **Docs:** `artifacts.md` (`unit_metadata.json`), `README.md` (the flag).
4. **Attribution** (decision 1).
   - `voice` spans and the chat attachment passer, in `unit_spans`. The source lookup is the
     never-raising rule from §3 step 1.
   - `record_roles` coverage by `how`, and `_actors_for` for chat units only.
   - **Tests:**
     - a WhatsApp voice note, a Telegram voice note, and a forwarded one;
     - a photo in a chat, which gains a passer;
     - a mail's `.m4a`, which keeps the model's actors;
     - a link whose minute disagrees, which is refused;
     - a failed `--force` followed by `index`, after which the voice span is still linked.
   - No `INDEX_VERSION` change: `span_kind` is text, and `how` goes only into the coverage block.
   - **Docs:** feature 40's tables, and `artifacts.md` (the coverage block).
5. **Passages in the index** (`INDEX_VERSION` 13).
   - `source_spans` with `raw_inputs`, and `unit_spans` as its filter.
   - `named_in` safe on `None`, and one `try` per file.
   - `Span.header_end` from `_Cutter`.
   - Chunking, `passages`, `passage_roles`, `passages_fts`, the `source` labels, and folding.
   - Quoted copies by paragraph, with the block's header removed.
   - `documents.transcribed`.
   - The knowledge path retired without loss, and `_units_for_text` reading `passages_fts` with
     today's phrase rule.
   - The coverage block, the `meta` keys, and the workshop's mismatch message.
   - **The gate's archive generator, then the build-time gate** (verify-agent). Stop and report if
     it trips.
   - **Acceptance:** `tests/test_knowledge.py:78`'s knowledge search and a `Straße` record query
     stay green. There are tests for an Outlook header block and for a wrapped attribution line.
   - **Docs:**
     - `artifacts.md` (`.index.sqlite3`);
     - `.claude/skills/develop/reference.md` (`INDEX_VERSION` 13);
     - feature 37's note on `source` rows.
6. **Asking for text** (decision 3).
   - The query parser, row-level text selection, and role and said-at clauses parameterised by
     table.
   - Copy records no longer selecting through `--text`.
   - Text and JSON output in the record role shape.
   - `--passages` and `--by-relevance` as invocation settings.
   - The no-FTS5 fallback (`instr` over folded tokens), `search_fold_display`, and notes in `result.notes`.
   - The workshop blurb and who-line, and its date-field labels.
   - The recall tests from *Measuring it*, and the `AND OR` input test.
   - **Docs:**
     - `README.md`: query syntax, and the `queries.json` note in both directions;
     - `cli.py`'s help for `--text`, `--passages`, `--by-relevance` and `--with-quoted-copies`.
   - **The wave records** that RQ12's prefix and message-body parts are closed, and that stemming
     stays open.
7. **Saying where it came from.**
   - `report`'s transcript count and denominator.
   - `render`'s `derived` mapping for `unit_summary.md` and the timeline.
   - The query and workshop marks.
   - The workshop audio player, with `/api/file` ranges and audio content types.
   - `diag` and `check-deps`.
   - **Tests:**
     - `records_from_transcript` and the denominator;
     - the `source:` line in a unit summary and a shard;
     - query and workshop marks;
     - `_file_kind` audio;
     - a 206 response with the right content type;
     - `diag` facts with no paths.
   - **Docs:**
     - `README.md`: the report line, workshop audio and `check-deps`;
     - `artifacts.md`: the `unit_summary.md` source line.
8. **Inside compounds** (decision 2). The trigram table and its second pass, if (a). Its size and
   build time go in the wave. It was to be `INDEX_VERSION` 14, unless decided before module 5, in
   which case it joined 13. Module 5 shipped at 16 without it ([wave 129](../waves/129-a-sentence-in-a-source-file-is-found-where-it-was-written.md)),
   so this module bumps to 17. **Built** in
   [wave 133](../waves/133-a-word-inside-a-compound-was-never-found.md); see *What shipped*.
   - **Docs:** `.claude/skills/develop/reference.md` and `artifacts.md` (the index version).
9. **Other engines, on demand.** One module per engine the owner asks for, from §2's table. Each
   needs:
   - a local model path only;
   - an offline environment;
   - the protocol whitelist wherever it runs ffmpeg;
   - an optional extra, imported lazily;
   - the same `Transcript`, and the same fake-runner tests.

**The owner's steps.** These are the owner's, never an agent's.
- **After module 2:**
  1. `brew install whisper.cpp ffmpeg`.
  2. Download a model and the VAD model.
  3. Set `extraction.asr_model` and `asr_vad_model`.
  4. Run `convert`. A plain run converts only what has no sidecar.
  5. Run `summarize --redo-changed-sources`, so the units that gained a transcript are
     re-analysed (`analysis/pipeline.py:235-247`).
- **After module 3:** `import-chat --backfill-media-lines`, or `--refresh` where the export still
  exists. The Telegram stamp's clock was given by the owner on 22 November 2026 (see the
  decision under module 3); no real export has checked it, and one that did, for a Telegram chat in
  the archive, would settle whose clock it is. A reconstructed link made before
  [wave 135](../waves/135-a-voice-file-is-no-longer-linked-to-a-line-from-another-minute.md) is not
  re-derived by `--backfill-media-lines`; `import-chat --refresh --from EXPORT`, which the owner
  runs, restates it, and a refresh drops one that fails the stamp or second-speaker test. The same
  `--refresh` adds `line_seconds` to a unit written before
  [wave 136](../waves/136-a-line-is-told-from-its-neighbour-by-the-second-where-the-export-gave-one.md);
  `--backfill-media-lines` cannot, as the stored body has no seconds.
- **After module 5:** `index`, then read the coverage block.

## What shipped

**A model named by repository and file**, in [wave 142](../waves/142-a-speech-model-can-be-named-by-repository-and-file.md)
(25 November 2026, the owner's "Ja, `hf:...` bauen"): `extraction.asr_model`, `extraction.asr_vad_model`
and `--asr-model` also take `hf:ORG/NAME/FILE`, the file of that repository in the local Hugging Face
cache at revision `main`, with no snapshot id in the config. Nothing is downloaded and a file that is
not cached is a counted failure naming `hf download ORG/NAME FILE`; no fallback to another snapshot,
no new field in the row. A value that begins with `hf:` is always a hub reference (a plain file named
`hf:...` needs a `./`), and a part with a control character, or `--` in the organisation or name, is
refused. The wave records two reviews and two limits left alone. **Not verified:** a real
`hf download`, the owner's machine, and the real-engine test (`make test-asr`) with an `hf:` value.

**Modules 1 and 2**, in [wave 125](../waves/125-a-voice-message-is-heard-on-this-machine.md)
(21 November 2026): the engine boundary with whisper.cpp, the `audio` converter, and the record
in `.sidecars.json`. `convert` transcribes an audio attachment on this machine and writes the
words as a sidecar, which `summarize` reads like any other attachment's text.

Decisions 5, 6 and 7 were built as recommended and are recorded as **Decided** above.

Where the build differs from this page, in the wave's own section:
- the run-scoped state is a module of its own (`convert/speech/state.py`);
- `Transcriber` has a third method, `provenance`;
- a VAD model that is set but is not a file is a failure;
- a file ffmpeg cannot read fails with one fixed reason, not ffmpeg's own message;
- the summary line counts "audio files", since a mail's `.m4a` is one;
- `Untertitelung des ZDF für funk, 2017` is the entry `Untertitelung des ZDF`, matched with a
  year, `für` or `funk` after it;
- the engine's version is asked at the first transcription, once per run;
- a failed attempt keeps a successful row for every format, not only for audio.

**Not verified.** No real transcription was run: whisper.cpp was not installed where this was
built, so the argv and the JSON shape were exercised against a fake `whisper-cli` only.
`make test-asr ASR_MODEL=…` is the real run, and *Measuring it* steps 1 to 3 are still the
owner's.

**Not built after module 2:** modules 3 to 9. A chat voice note's transcript has no speaker yet,
search finds records and not sentences, and nothing marks a record as coming from a transcript.

**Module 3**, in [wave 126](../waves/126-a-voice-note-belongs-to-the-line-that-carried-it.md):
`media_lines` in `unit_metadata.json`, written by `import-chat` on both import paths and on
`--refresh`; the collision walk (two different files with one basename are `NAME` and `NAME_2`);
`_write_metadata` keeping a stored map; and `import-chat --backfill-media-lines` for WhatsApp,
from all three marker forms. The logic is in `acquire/chat/media_lines.py`.

**Shipped without the Telegram reconstruction, because decision 4 was open.** Only what options 4a
and 4b share was built: a Telegram unit's map was written by `--refresh` with the export present,
and path 3 was a seam returning `[]`. The owner chose 4a on 21 November 2026 and
[wave 127](../waves/127-a-lone-voice-note-is-found-again-without-its-export.md) filled it (below).
The filename-stamp check was built later (below, wave 135).

Where the build differs from §3: the page's `_unique_capped_path` is `attachments._destination`
(its order is now `collision_candidates`); `_write_metadata`'s argument is `media_map`; each
export path gets its own copy even with identical bytes; a refresh keeps a unit file the export no
longer has; and every older chat unit gains `media_lines: []` or a map on its next refresh.

**Not verified:** against a real WhatsApp or Telegram export.

**Path 3, the Telegram reconstruction** (decision 4a), in
[wave 127](../waves/127-a-lone-voice-note-is-found-again-without-its-export.md).
`import-chat --backfill-media-lines` now links a Telegram voice note with `how: reconstructed`
when the burst has exactly one own `<voice message>` line, no own `<audio file>` line, and one
audio file that `documents` lists, the folder holds and Telegram's voice name fits. A refresh
keeps such a link when the export no longer names the file (`carried_forward`), counted apart
from the links the export made; after a rewritten body only when no own line was added, removed
or moved, else the link is dropped. Where the build differs from §3: a listed audio file the folder
lost, and an audio file the folder holds that `documents` does not list, each refuse the link.
**The filename-stamp check, built after module 3** ([wave 135](../waves/135-a-voice-file-is-no-longer-linked-to-a-line-from-another-minute.md)):
`stamp_contradicts` is read by the reconstruction. The owner confirmed on 22 November 2026 that the
stamp is the local time of sending; it is compared with the line's minute as wall clock in the
declared zone, and must have exactly the line's minute and date (no tolerance). A link is also
refused where another speaker has any own line in that minute, so a captioned voice note beside
another speaker's `<voice message>` line is not linked to that speaker at any gap the review
tried. `carried_forward` drops a stored reconstructed link that fails either test; a stated link is
kept. The first build, with a minute of slack and no second-speaker rule, still made the wrong link
within about two minutes; the page records that review. **Costs, not solved:** a reply by another
speaker in the same minute (a `(system)` note too) costs the note's link. **Not verified:** against
a real export, the zone the stamp is on when the export was made elsewhere (it would refuse every
correct link, as would a stamp one hour off), and whether a stamp can lag the message.

**The second, built after the stamp check** ([wave 136](../waves/136-a-line-is-told-from-its-neighbour-by-the-second-where-the-export-gave-one.md)):
`ChatMessage.second_stated` says whether the export gave the second, and `import-chat` stores
`line_seconds` (`ordinal`, `time` to the second on the declared zone) in `unit_metadata.json`,
read back by `carrying_line.line_seconds` only where the body still agrees. Where a line has a stored
second and the stamp's second is readable, `reconstruction_refused` requires the stamp to equal it and
lets another line refuse only if its own stored second is that very second, which also tells a
captioned carrier from the same speaker's lost `<voice message>` line; without a stored second (a
unit not refreshed, or another line with none) wave 135's minute rule applies unnarrowed, as before.
Only where both lines have a stored second, a bare photo, video, animation, sticker or video-message
line is not a candidate; a `(system)` line always is, because a captioned voice note opening a
Telegram page has no sender and is written `(system): <caption>` (the review's F1: narrowing it away
linked a file to another speaker's line), and another speaker's `<voice message, not included in the
export>` still is. `carried_forward` decides the same way. The body, fingerprint and identity are
unchanged. **Costs, not solved:** a stamp one second off the title is refused where a second is
stored; two lines in the same second refuse; a unit not refreshed has no seconds and gains nothing. The second in the index (`said_at`, `INDEX_VERSION` 17 to 18) was left to
[wave 139](../waves/139-a-chat-line-is-said-at-the-second-the-export-stated.md), below.
**Not verified:** against a real export, whether the stamp's second equals the title's.

**Module 4**, in [wave 128](../waves/128-a-transcript-belongs-to-whoever-spoke-the-line.md):
`index` reads `media_lines`. In a chat unit a transcript is one `voice` span with the envelope of
the line that carried the recording, after checking the line's minute and speaker against the
link; a link the line disagrees with is refused and the transcript stays unattributed. Where the
build narrows §3's "for a transcript" to decision 1a's voice note: a recording sent as a file
(Telegram's `<audio file>` line, or a file that is neither in Telegram's voice form nor `.opus`)
is a `document` span passed on by the line's speaker, and keeps the model's actors
(`carrying_line.is_voice_note`). A photo or PDF a chat line carried gains a passer, the line's speaker at its minute. A mail's or an imported
file's recording keeps what the model named in it. The coverage block counts the voice notes some
record cites, by `how`. No `INDEX_VERSION` change. Not verified against a real transcript or a
real export.

**Module 5**, in [wave 129](../waves/129-a-sentence-in-a-source-file-is-found-where-it-was-written.md):
`index` cuts every file of every unit, analysed or not, into passages (`index/passages.py`) and
writes `passages`, `passage_roles` and a folded, contentless `passages_fts`. `INDEX_VERSION` is 16.
`documents.transcribed` is added; the knowledge path's `KNOWLEDGE_FTS_CAP` is removed, and raw
`.txt`, `.csv` and `.html` inputs with no sidecar are read by `index/raw_inputs.py`. A quoted passage
whose paragraphs all occur in one thread ancestor's own text is marked `copy_of_unit`. `ß` and `ss`
are one on both sides (`index/search_fold.py`). `query --text` also searches the passages with
today's literal-phrase rule, and hides a quoted copy unless `--with-quoted-copies`. A stale index
is now reported as out of date by the workshop and the timeline. The coverage block counts passages
by source, speaker evidence, hidden copies, OCR and transcript origin, voice-note links, and files
not cut or cut short.

Where the build differs from this page:
- the version is 16, not 13: the page was written at 12, and later waves took the index to 15;
- no trigram table, so module 8 needed its own bump to 17 (the seam is commented in `FTS_SCHEMA`);
  it shipped in [wave 133](../waves/133-a-word-inside-a-compound-was-never-found.md);
- a transcript is labelled `transcript` wherever it lies, an imported audio file's included;
- raw inputs are chosen by the index's input role, as the retired knowledge path did;
- `## ` headings start a new part and stay in it, and a forwarded block loses its header lines
  as a quoted one does;
- a quoted passage's offsets start at its first word, after the `>` marker;
- a passage is a copy only when all its paragraphs occur in the same ancestor, nearest first;
- a cut that fails on a cited file still counts the unit as unattributed, but only that file's
  records become no-source; the failed files are counted as `not cut`;
- no new flag: the hidden copies are governed by the existing `--with-quoted-copies`.

- the line that closes an exporter's forward is left out of the forwarded passage;
- a passage writes no `conversation`-evidence addressee row (§4's remedy 1, applied).

**The build-time gate tripped, on a stand-in, and module 6 waits on the owner.** The gate's own
mixed archive and generator are not built. On a chat-only archive with no analyses (15 members,
20,000 messages, 4,947 units) a rebuild went from about 3.5 s to 15.6 s as first built, and to
about 9 s after remedy 1 and an index on `documents (unit_id)`: 2.5 times the earlier time, about
18 s per 10,000 units, file 7.1 MB to 16.4 MB. The rest is reading and cutting every unit's text,
which is what the module is for. The owner's choice, before module 6: accept that cost; or have
remedy 2 built (a per-unit passage cache, so a rebuild after one annotation re-cuts only what
changed); or first have the gate's own archive built and measured, since a mixed, analysed archive
will show a smaller ratio. [Wave 129](../waves/129-a-sentence-in-a-source-file-is-found-where-it-was-written.md)
has the table.

The owner chose the third on 21 November 2026, and it was measured the same day on the gate's own
archive (`tests/fixtures/gate_archive.py`, 10,251 units, every second chat unit analysed), by two
agents independently. A rebuild went from 21 to 22 s to 29 to 31 s: 1.4 times, so under double,
but 28 to 30 s per 10,000 units against a bound of 10. That bound was already broken before
module 5 (20 to 21 s), mostly by `relations.derive_relations`, whose tier 2 grows with obligations
times units. With no chat analysed the rebuild more than doubles (8.6 s to 19.5 s). The choice
between accepting the cost and building the cache is still the owner's, and module 6 still waits.

[Wave 130](../waves/130-a-rebuild-compared-every-obligation-with-every-unit.md) then removed
costs that need no cache, changing no row: on the same archive a rebuild takes 21.9 s, 1.09 times
the build before module 5 (20.1 s). The doubling bound holds there. The 10-second bound does not
(21.4 s per 10,000 units) and did not before module 5 (19.6 s). The archive with no chat unit
analysed was not measured again.

**Decided:** the owner accepts the build time (21 November 2026). The per-unit passage cache is
not built, and module 6 goes ahead.

**Not verified:** the gate on the owner's own archive; the SQLite-without-FTS5 path is written and not exercised; nothing
was run on a real export, a real transcript or a large archive.

**Module 6**, in [wave 131](../waves/131-a-search-for-what-anna-said-no-longer-finds-what-was-said-near-her.md)
(decision 3a): `query --text` is parsed by `index/text_query.py` (bare words ANDed, each a prefix,
within one row; a word under three letters whole; `"quoted"` an exact phrase; a token with a digit
or punctuation a phrase of its parts; `AND`, `OR`, `NOT`, `NEAR` are words) and selected row by row
by `index/text_match.py`. With `--said-by`, `--said-to`, `--said-since` or `--said-until` the record
or passage holding the words must itself satisfy them; an analysed unit's subject or gist then selects
nothing. A chat line naming no addressee matches `--said-to` through its conversation's members,
read at query time (`index/conversation_members.py`). `--passages N` (default 3) and
`--by-relevance` are invocation settings, never saved; passages are shown with the record's role
shape and snippets (`index/passage_hits.py`); `--with-quoted-copies` governs passages as well as
records. The workshop shows the first passage as the blurb, and its date labels are now "Records
dated since" and "Records dated until". No `INDEX_VERSION` change (16).

Where the build differs from this page:
- the no-FTS5 fallback registers `match_tokens` and `passage_tokens` (not `search_fold`), which fold
  with `match_fold`: the existing `search_fold` folds only `ß`, and `match_fold` also casefolds and
  removes diacritics, approximating the tokenizer; terms are matched with `instr`, not `LIKE`;
- with a record-only filter beside a person or said-at filter, one record must satisfy everything
  and passages are not searched (`_records_alone`, found by the first review);
- a passage with no `said_at` under a said-at filter is counted (`passages_said_at_unknown`), the
  query text is NFC-normalised with Cc and Cf characters dropped, and the unit subject or gist is
  only an analysed unit's (see wave 131, *What the review found*);
- the workshop page does not show `passages_said_at_unknown`; its note reaches the meta line;
- `_RoleFilter.clause(target, members)` and `_said_at_clause(spec, target)` take `"event"` or
  `"passage"` rather than a table name and key;
- `_units_for_text` is replaced by `_text_rows`, which returns the event ids, the units matched by
  subject or gist, and the passage clause;
- `--said-to` on a chat passage matches through the conversation's members only when the line has a
  speaker and no addressee or passer-on, and never when the person asked about is its speaker;
- `--by-relevance` without `--text` is not an error: the query runs newest first and says the flag
  was ignored;
- passage counts reach `result.notes` only where they admit something (hidden copies, no known
  speaker, possibly not speech), and the JSON has one extra top-level key, `passages_suspect`;
- text output does not print the "from a transcript" or "possibly not speech" marks on a passage's
  line: the JSON carries `from_transcript` and `suspect`, and the marks are module 7.

**Not verified:** the no-FTS5 path, tested only by patching `has_fts5` to false; `--said-to` through
`people.json` merges across conversations; the workshop script in a browser (a node harness ran it);
anything on a real archive.

**Not built after module 6:** modules 7 to 9, and stemming (RQ12 stays partly open as
[bug 122](../bugs/index-and-chat.md)). Module 7 followed (below).

**Module 7**, in [wave 132](../waves/132-a-record-read-from-a-transcript-did-not-say-so.md): where a
sentence came from is said, and the workshop plays audio. No `INDEX_VERSION` change (16) and no
change to the extraction prompt.

- `report` counts `records_from_transcript` apart from the text layer; the percentages share one
  denominator of OCR, transcript and text layer, and a note says the text layer includes N records
  from ZIP sidecars with audio inside, printed only when N is above 0. The JSON has
  `verification.records_from_transcript` and `verification.records_from_zip_with_audio`.
- `unit_summary.md` and the timeline shards end a transcript record's `source:` line with "machine
  transcript of" the audio file. `render` stays pure: `pipeline._derived_in` reads the folder by
  attribution's `source_of` and passes a `derived` mapping (cited file to `transcript`) to
  `render_email_summary`, and a `DerivedFiles` to `render_timeline_document` and `render_shard`.
- `query` and the workshop mark a record "from a transcript" and a passage with `· from a
  transcript`, and `· possibly not speech` where a transcript passage is `suspect`;
  `from_transcript` is set in `unit_detail` (read from the folder) and the timeline (from
  `documents.transcribed`).
- `_file_kind` returns `audio`; `unit_file` maps the ten audio suffixes; `/api/file` answers a single
  byte range with 206, or 416 past the end (in the file's own content type, an empty body; a header
  longer than 18 digits, non-ASCII or otherwise malformed is no range); `showFile` renders `<audio controls>` with a download
  link and a message where the browser cannot play it.
- `diag` has a "Transcription" block (engine, binaries found, `whisper-cli` version as a number
  only, asked with a 5 s time-out and "unknown" on any failure, model file name and size, VAD "on"
  only if its file exists, else "off" or "model not found") and no paths.
- A review of the module found seven defects and spec gaps and six nits, fixed but two (M7-5, the
  query hit list badges only the first passage; M7-HTTP-4, a range without an end still reads its
  window into memory); see the wave. `check-deps` already listed `whisper-cli`.

Where the build differs from §6:
- the mark names the audio file in a code span, ``— machine transcript of `audio_1.ogg` ``, not bare,
  because a file name is sender-controlled and the `source:` line already sets such names as code;
- the name is the cited sidecar's name without `.md`; it is not read from the manifest's
  `source_file`;
- the timeline takes a `DerivedFiles` keyed by analysis object, as `WhoSaid` is, not a plain mapping,
  since two units can share a folder and file name; `format_event` and `format_action_item` take the
  audio name as `transcript_of`;
- `summarize`'s end-of-run timeline carries the mark (the review's M7-2: `derived` is cheap, the
  manifest only) but no `said:` line; `render` gives the shards theirs;
- a ZIP sidecar whose row lists `transcribed_members` has a third state, "may be a machine
  transcript (audio inside `voices.zip`)" in summaries and the timeline and "may be from a
  transcript" in the unit view, query and workshop (`may_be_transcript`, from `heard_inside`;
  `documents.transcribed = 2`, `TRANSCRIBED_MIXED`; a passage keeps its label `attachment`). An
  index built earlier shows it only after `index` is rerun;
- the report's text line is padded like the OCR line, not at the page's spacing;
- `unit_file` takes the raw `range_header` and parses it itself (`parse_byte_range`); a malformed or
  multi-range header is no range, and `bytes=-0` is unsatisfiable;
- `Accept-Ranges: bytes` is sent on every file but HTML, not only on audio; HTML is left out because
  its bytes are rewritten before they are sent;
- the diag facts are a separate "Transcription" block, not merged into the Machine block, and
  `whisper-cli` and its version are asked for only for the `whisper.cpp` engine;
- the query hit list in the workshop badges only the first passage, the one it shows; the record
  lists badge every record (M7-1).

**Not verified:** nothing by the builders in a browser; a reviewer's headless Chromium played a WAV,
seeked and fell back on a broken mp3, and only Chromium (not Safari or Firefox, not a codec that
fails after its metadata has loaded, not the CSS); whether Safari plays Ogg Opus; a real `whisper-cli --version`; `make check-deps`;
`unit_detail`'s speed on a unit with very many files; anything on a real archive.

**Module 8**, in [wave 133](../waves/133-a-word-inside-a-compound-was-never-found.md): decision 2a,
the trigram table and a second pass. `INDEX_VERSION` 17 and no change to the extraction prompt.

- `index/trigram.py` (new): `passages_trigram`, a contentless FTS5 table keyed by `passages.id`,
  `tokenize='trigram remove_diacritics 1'` where the probe accepts it (SQLite 3.45.0 and later),
  plain `trigram` with Python's `match_fold` on the text and the query where not. The mode is read
  back from the table's own definition, so there is no meta row. Only `MATCH` is used. Where SQLite
  has no trigram tokenizer the table is not made and the search degrades to option b, with one note.
- `TextMatch.inside_passages()` is the second pass, over passages only: every bare word of three
  characters or more must be in the trigram table, every other term must hold by the word table in
  the same passage, and a row the first pass finds is excluded. The said-by, said-to, said-since
  and said-until filters apply to it as to the first pass. A unit found only by it is matched. A
  hidden quoted copy and the no-`said_at` count cover either pass.
- Output: a heading "inside a longer word:" in the text, a summary suffix, the JSON key
  `matched_passages_inside_a_longer_word` and `inside_a_longer_word` on each passage, and a caption
  in the workshop.

Where the build differs from §2 and §5:
- the second pass is passages only: a record's description or quote and a unit's subject or gist
  are not searched inside words;
- a term with no second pass (a short word, a phrase, a digit token) must still hold by the word
  table in the same passage, so `Zahlung ab` can match "Mietzahlung ab"; a query with no bare word
  of three characters has no second pass;
- `--passages N` is the total under a unit (changed in the review, REVIEW-F2: it first applied to
  each list): first-pass passages come first in one flat list, inside ones after them while room
  remains; `matched_passages` stays first-pass only and the inside count is separate, both
  complete, while the speaker-unknown and suspect counts include both;
- a bare word is eligible for the second pass on its *folded* length (three or more; the shorter of
  the tokenizer's and Python's fold, so "qb" with a combining mark is two): FTS5's trigram
  tokenizer matches every row for a string under three characters, which had let such a word
  widen the search (REVIEW-F1). A word that folds shorter holds as a whole word by the word table;
- on an inside-word hit only the words the second pass searched are highlighted inside words; a
  short word or phrase is highlighted as in the first pass (REVIEW-F3);
- `--text` drops lone surrogates, so an invalid byte in the argument is no crash (REVIEW-F5);
- `--by-relevance` ranks the first-pass units, and units found only by the second pass follow,
  newest first;
- the tokenizer removes diacritics inside a word as well, so `und` finds "Kündigungsfrist": the
  page's "letter for letter" holds for the letters, not for their accents;
- the workshop shows the first passage per hit as its blurb and renders no separate inside list.

**Measured** (the verify agent's runs on the gate archive; the table is in the wave): the table is
6.1 MB, 12.7% of the index, and the build 22.4 s per 10,000 units against 21.8 s at the previous
commit; the reviewer's own copy: 47.1 MB to 53.3 MB (+13.1%), build no different above the noise.
The second list is noisy: all 12 function words that got any hit got only unrelated ones.

**Review:** two reviews and four fixes are in the wave's "What the review found". Left to the owner
then: diacritics folded inside words (`und` finds "Kündigungsfrist") and the lack of a stop list or a
longer minimum (MEASURE-F1, MEASURE-F2). The stop list followed (below); the fold of diacritics
inside words is unchanged.

**Not verified:** an SQLite older than 3.45, or one without the tokenizer, except by patching the
probe; the workshop in a browser beyond the caption (a reviewer rendered `passageWho` in
Chromium); timing through the command line; anything on a real or large archive.

**Not built at module 8:** module 9; stemming; and a decompounding dictionary, a stop list or a
longer minimum for the second pass. The owner then decided on 22 November: the stop list below, and
module 9 closed.

**The stop list**, in [wave 134](../waves/134-a-common-word-no-longer-searches-inside-other-words.md):
decision 2's remedy for the noise, by the owner's decision of 22 November 2026. No `INDEX_VERSION`
change (it acts at query time), no configuration key, no step for an existing archive, nothing under
`prompts/`.

- `index/stop_words.py` (new): `STOP_WORDS` and `is_stop_word()`. Hand-written function words, 278
  German and 138 English forms, 408 after folding with `match_fold` (so `für` is stored as `fur`);
  a word is in only if it is a function word and a reader would not type it to find a compound
  that holds it (`waren`, `wohl`, `soll`, `laut` are out; `das`, `dass`, `mal`, `eben`, `halt`,
  `pro` and `statt` are in). Counts as of the review follow-up in
  [wave 134](../waves/134-a-common-word-no-longer-searches-inside-other-words.md), which lists the
  entries kept on purpose and what the three checks found.
- `trigram.eligible()` is false for a stop word, so it is not sent to the trigram `MATCH`; like a
  short word it must still hold as a word by the word table in the same passage, and the first
  pass is unchanged. `trigram.stopped(query)` names the words skipped, each folded word once as
  first typed; `trigram.asks(query)` says whether the query holds a bare word long enough for a
  second pass, which is what `wants_trigram` means (so the no-trigram note is still said for a text
  of only stop words).
- `query` adds one note when a word was skipped, the trigram table exists and the query is not
  records-only: "Not searched inside longer words, as common function words: der, und (each still
  has to hold as a word)." The `--text` help says so.

Where the build leaves something open:
- the list is not complete: it was measured only on the gate archive, `laut` is left out on
  purpose, and a missing function word costs a few unrelated hits. Entries a reader might want to
  see inside compounds (`haben`, `over`, `down`, `würde`) are kept; the wave names them;
- `fuer` and `ueber` are not caught, because the index fold does not map `ue` to `u`;
- the owner's example, `Zahlung` finding "Mietzahlung", is covered by a test, and not shown on the
  gate archive, which holds no such compound.

**Measured** (the verify agent's runs on the gate archive; the table is in the wave): the inside lists
of the 15 stop words that had any hit went from 15,363 passages to 0; first lists, content words and
the units of `der Vertrag` are identical before and after; queries on a stop word are up to about 8
times faster and the standard 20 are unchanged. Left among content words, for a dictionary to judge:
`ende` 2,556 unrelated inside passages, `tag` 2,224, `amt` 1, `laut` 2,457.

The figures above are of the first list (381 forms); nothing was re-measured after the review
follow-up grew it to 408.

**Not verified:** a real or large archive, `ruff` on `trigram.py` and `query.py`, the list entry by
entry beyond the 98 words measured, a re-measurement after the follow-up, and a real
`whisper-cli --version` output.

**Module 9** is closed by the owner's decision of 22 November 2026 (see *Engines on demand*): the
feature is complete with whisper.cpp as its one engine. The extensibility check found a second local
engine goes through convert, the sidecar row, `index` and `query` with one registry entry, and found
obstacles that a later engine would meet. Closed in the wave 134 follow-up: `diag` was hard-coded for
whisper.cpp (now `Transcriber.facts()`), and `whisper_cpp._version` stored the whole `--version`
line in each transcript's row (now the number only; rows written earlier keep the line). **What
remains** (ENGINE-F2): the no-VAD notice and the Whisper phantom list in `convert/audio.py` apply to
every engine, and the phantom reason stored in rows says "Whisper"; a new engine is an import and a
`register()` line, with no discovery. **Not built:** stemming and a decompounding dictionary.

**The second in the index**, in [wave 139](../waves/139-a-chat-line-is-said-at-the-second-the-export-stated.md), the owner's "where possible, of course attribute to the second" of 22 November 2026 applied to `query`. `archive/chat_seconds.with_seconds` puts the second [wave 136](../waves/136-a-line-is-told-from-its-neighbour-by-the-second-where-the-export-gave-one.md) stored (`line_seconds`, believed only through `carrying_line.line_seconds`) on the line's own time at the one body cut in `analysis/attribution`, so a chat passage, a record quoted from the line and a voice transcript linked to the line (this feature's modules 3 and 4) get `said_at` to the second, precision `second`, exactly where they took the minute before; a forward takes it in `passed_on_at`. A line without a believed second stays at its minute, and so does a malformed list. `INDEX_VERSION` 18 (no DDL change; `corpus index` rebuilds, `query` refuses 17). `query` shows the second where the precision is second, and `--said-since` / `--said-until` take a time with seconds and compare by the period a time states (`index/said_bounds.py`): a minute-precise passage is kept by a bound with seconds that falls in its minute and dropped outside it. A record whose same-minute lines carry different seconds keeps the shared minute. Body, `conversation_fingerprint` and message identity are untouched. **Not built, named limits:** a context-only line shows the minute; a forward's second has no precision column; the period rule differs from HEAD for a bound finer than a passage's precision, which the owner has not decided. **Not verified:** a real export or archive; the fixed state was not re-measured.
