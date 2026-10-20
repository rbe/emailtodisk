# 42. A voice message is read on this machine, and every sentence the archive holds can be found

One design idea proposed by the project owner, part of the set indexed in
[`docs/features/README.md`](README.md) — read that first for how these ideas rank against each
other.

**Status: PROPOSED** (20 October 2026). Not built. Specified to be implemented in a later
session, module by module, in the order at the end of this page. Three choices were the owner's
and are recorded under [Decided](#decided); seven more are open under
[Decisions for the owner](#decisions-for-the-owner) (DECISIONS #35), each with a recommendation
and each tied to the module that needs it.

Code references are `path:line` at commit `0dbf826` (wave 97). Line numbers drift; the names
do not.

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

**Decided** (20 October 2026), in the owner's words above:

- **D1, engine.** whisper.cpp on macOS (Apple Silicon, Metal) is the default engine. The
  transcriber is a plug-in boundary so other local engines (faster-whisper, mlx-whisper,
  Parakeet, Apple's on-device speech framework) can be added later and chosen on demand: a
  setting plus a per-run flag.
- **D4, search.** Transcript text is searchable, and so is the source text of every other kind
  of file the discussion named: bodies and converted attachments of correspondence, not only of
  knowledge units.
- **D5, locality.** Everything runs locally. Nothing leaves the machine unless the user
  explicitly allows it, per run. This feature builds **no** hosted engine. CLAUDE.md's
  "No cloud OCR … ever" covers transcription, which is OCR's twin in the convert stage, so a
  hosted engine would first need the owner to amend that rule. It would then come through the
  `--remote` per-run gate ([feature 35](35-remote-models-on-explicit-request.md)), never from
  config, and each transcript would record where it was computed. Until then, the engine registry
  refuses an engine that is not local ([§2](#2-engines-on-demand)).

Three more recommendations from the same discussion stand as the design. The owner's reply did
not change them:

- **Sidecar, not inline.** A transcript is a sidecar (`audio_1.ogg.md`), linked to its chat
  line at index time. It is never written into the chat body: the body is what a chat unit's
  identity digests (`acquire/chat/importer.py:665-666`), and a better model later must not change
  identities or disturb `--refresh`.
- **A transcript is marked as a machine's reading,** like OCR. "Verified" on a record from a
  transcript means "the transcript says this", not "this was said".
- **Language** is auto-detected and recorded, can be pinned per archive or per run, and is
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
  (`archive/provenance.py:22-30`): a sidecar's bytes are the model's input and the verification
  text, and rewriting them moves the mtime that `--redo-changed-sources` reads. Readers tolerate
  extra keys, and adding one does not bump the manifest version (`:145-149`).
- **A hand-corrected sidecar survives `--force`** ([feature 41](41-a-correction-a-re-run-cannot-erase.md)).
  So correcting a mis-heard transcript by hand is already supported once a transcript exists.
- **What the model and the verifier read is `load_unit`.** That is `message_body.txt` plus every
  top-level `*.md` that is not generated or a recorded translation (`archive/storage.py:398-421`).
  A sidecar `audio_1.ogg.md` beside `audio_1.ogg` is read automatically (rule 2 of
  `is_generated_markdown`, `archive/units.py:409-410,480-486`). No loader change is needed for
  the model to read a transcript.
- **Attribution cuts files into spans with an envelope** (feature 40). A `Span` carries `file`,
  `start`, `end` (offsets into the text as `load_unit` read it), `kind`, `envelope`, `text`,
  `plain`, `depth` and `reference_only` (`archive/envelope.py:140-173`). The `Envelope` carries
  `authors`, `addressees`, `passed_on_by`, `passed_on_at`, `signed_by`, `said_at`, `public` and
  `disputed` (`:127-134`). There are four cutters:
  - `mail_spans` for own text, quoted history and forwards;
  - `chat_spans`, one span per message;
  - `document_envelope`, which reads letter cues;
  - `page_envelope`.

  But `unit_spans` cuts **only files some record cites**, and needs an analysis
  (`analysis/attribution.py:364,375-387`).
- **A chat attachment has no envelope of its own.** Any non-body file goes through `_whole_file`
  with a sender only for mail units (`analysis/attribution.py:383-385`). A transcript in a chat
  unit would therefore get letter cues and no speaker.
  - **WhatsApp** keeps `<attached: NAME>` in the line text, so the body names the file
    (`acquire/chat/whatsapp.py:220-222`).
  - **Telegram** writes `<voice message>` and the file name never reaches the body
    (`acquire/chat/telegram.py:149-157`, `importer.py:465-479`).
  - **No map from file to line is stored.** `documents` is a flat list
    (`importer.py:768-800`).
- **Search is records only, for correspondence.** The one FTS5 table (`index/schema.py:415-422`;
  no `tokenize=`, so unicode61) holds:
  - each visible event's description and quote, and each analysed unit's subject and gist
    (`index/build.py:459-473,516-518`);
  - raw text only for knowledge units: one row per file, field `source`, capped at 80,000
    characters, with no file name and no offsets (`build.py:100-104,765-804`).

  Action items, unanalysed units, bodies and attachments of correspondence are not in it.
  `query --text` wraps the input in one literal phrase (`index/query.py:595-597`) and returns unit
  ids only. It shows no snippet, no field, and no ranking (`:600-608`).
- **Measured on this container's SQLite 3.45.1** with the same table:
  - "Zahlung" misses "Zahlungen";
  - "Kosten Schule" misses "Kosten der Schule";
  - "Strasse" misses "Straße";
  - "Mueller" misses "Müller", although "Muller" matches;
  - no prefix reaches a compound's second part ("Zahlung" in "Mietzahlung").

  This is [RQ12](../AUDIT-2026-09-28.md#rq12), plus two gaps the review did not list.

## Design

### 1. Transcription: a converter like any other

```
audio_1.ogg ──ffmpeg──▶ 16 kHz mono WAV (system temp, removed after)
            ──engine──▶ segments + language
            ──writer──▶ audio_1.ogg.md (plain paragraphs) + a .sidecars.json row (provenance)
```

**Modules.**
- `convert/audio.py`: `AudioConverter(Converter)`, `name = "audio"`, suffixes
  `.opus .ogg .oga .m4a .mp3 .wav .aac .amr .caf .flac`. None collides with an existing claim
  (`convert/registry.py:87-106` would raise). `ZipConverter` looks members up at call time
  (`convert/zipped.py:299`), so once audio is registered it is transcribed inside a ZIP too,
  whatever the registration order (decision 5).
- `convert/speech/` is the engine boundary, and the only thing tests replace:
  - `base.py`: `Transcriber` (`name`, `local = True`, `check(settings) -> str | None`, a reason
    when unusable, and `transcribe(wav, *, language, settings) -> Transcript`).
    `Transcript` holds `segments` (text, start ms, end ms), `language`, `engine`, `model`,
    `model_sha256`, `decoding` and `vad`.
  - `decode.py`: the ffmpeg step.
  - `whisper_cpp.py`: the first engine.
  - `phantoms.py`: the phrase list described below.
  - `__init__.py`: the registry of engines.

**Order inside `to_markdown`.** Checks come first, before any subprocess:
1. `asr_model` is set, is a file, and holds no `://`;
2. the engine's binary is found;
3. `ffmpeg` is found.

Only then is the file decoded. With the default empty `asr_model`, no subprocess starts. This
matters for the test suite: fixtures write placeholder `.ogg` bytes (`tests/fixtures/chat.py:198-203`),
and decision 6a sends every audio file to the converter.

**Decoding.** Every input is decoded first, with the
[whisper.cpp README](https://raw.githubusercontent.com/ggml-org/whisper.cpp/master/README.md)'s
conversion (`ffmpeg -i input.mp3 -ar 16000 -ac 1 -c:a pcm_s16le output.wav`). This project adds
`-nostdin -hide_banner -loglevel error -y -map 0:a:0` to make it non-interactive, quiet,
overwriting and first-audio-stream-only, and `-t <asr_max_minutes × 60 + 1>`, so that an
over-long recording is never decoded in full (below).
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
- `-nf` turns off the temperature fallback.
- `-tp 0` sets temperature 0.
- `-bs 5`: beam search is the CLI default anyway, now explicit.
- `-mc 0`: no conditioning on earlier text. Users report that it reduces repetition loops but
  does not remove them
  ([whisper.cpp discussion #1490](https://github.com/ggml-org/whisper.cpp/discussions/1490):
  "near perfect (still have a little repeating sentence)").
- `-sns` suppresses non-speech tokens (off by default).
- `--vad -vm` runs Silero VAD so that silence never reaches the decoder (the
  [README's VAD section](https://raw.githubusercontent.com/ggml-org/whisper.cpp/master/README.md)
  says a model file is required).
- `-tr` (translate) is never passed.
- Flash attention and the GPU stay at their defaults. The engine's version and digest are
  recorded instead.

**Reading the result.** The exit code alone does not tell success:
- An unknown argument and an unknown language both exit 0. At v1.9.5 a flag with a missing value
  does too; master exits 1.
- Any non-zero exit is a failure. `cli.cpp` returns 1, 2, 3, 4, 10 and 11.
- Exit 0 is a success only if `TMP/out.json` exists, parses and holds a `transcription` array.

The wrapper reads `TMP/out.json` as bytes and decodes them with `errors="replace"`. `cli.cpp`
notes that multi-byte characters split across tokens used to produce invalid UTF-8 (issue
#1798), and its fix covers only `-ojf`. It then parses with `json.loads(..., strict=False)`,
because the CLI escapes only `"` and `\`. Any replacement character is counted in the row. Segments are read from `transcription[].offsets.from/to` (milliseconds) and `.text`, and
the language from `result.language`. When the transcription is empty the language is recorded as
unknown: with VAD and no speech, detection never ran and `result.language` reads `en`
([whisper.cpp v1.9.5 source](https://raw.githubusercontent.com/ggml-org/whisper.cpp/v1.9.5/src/whisper.cpp)).

**The sidecar holds the words and nothing else.**
- One paragraph per run of segments. A new paragraph starts where the gap between two segments is
  2 s or more.
- Segment texts are stripped and joined with one space, NFC-normalised, and the file ends with a
  newline.
- No timestamps, header or speaker tags. Verification matches quotes against the whole sidecar
  text (`analysis/verify.py:609-615`) and its normalisation does not remove markup
  (`verify.py:179-184`), so an inline timestamp would break every quote spanning two segments.
- The bytes depend only on the words and on where the 2 s gaps fall, so an unchanged transcript
  keeps its mtime (`convert/sidecar.py:178-186`). *Measuring it* step 2 checks both.

**Provenance goes in the manifest.** These `SidecarRecord` fields are new. `SidecarRecord` is a
frozen dataclass whose fields all default (`archive/provenance.py:102-139`), so old rows read
unchanged:

| field | type and default | meaning |
|---|---|---|
| `transcribed` | `bool = False` | true for a transcript; the twin of `used_ocr` |
| `engine` | `str = ""` | `whisper.cpp`, … |
| `engine_version` | `str = ""` | the output of `whisper-cli --version` (`cli.cpp:154-157`), e.g. `whisper.cpp version: 1.9.5` |
| `engine_sha256` | `str = ""` | digest of the binary. The binary alone does not identify the code that ran: Homebrew links libwhisper and the separate `ggml` formula as shared libraries, so the version is recorded beside it |
| `model` | `str = ""` | the model's file name, not its path |
| `model_sha256` | `str = ""` | computed once per run and cached by path, size and mtime |
| `vad_model`, `vad_model_sha256` | `str = ""` | the same for the VAD model. Its size cannot tell Silero v5.1.2 from v6.2.0 (decision 7) |
| `language` | `str = ""` | detected or pinned; empty when nothing was heard |
| `language_pinned` | `bool = False` | whether `asr_lang` fixed it |
| `vad` | `bool = False` | whether silence was filtered |
| `duration_seconds` | `float \| None = None` | length of the audio |
| `decoding` | `str = ""` | the pinned flags as one string, e.g. `beam 5, temperature 0, no fallback, max-context 0, suppress-nst, threads 4` |
| `suspect` | `tuple[str, ...] = ()` | segments that match a phrase Whisper produces on silence (below), verbatim |
| `replaced_bytes` | `int = 0` | invalid UTF-8 bytes in the engine's output, replaced |
| `local` | `bool \| None = None` | where it was computed. `None` means not recorded and is written only for transcripts, so no OCR or text row is ever claimed to have been computed off the machine |
| `transcribed_members` | `tuple[...] = ()` | for a ZIP only: one entry per transcribed member, holding the member's name and the fields above |

`read_manifest` builds the record field by field (`archive/provenance.py:199-218`), so each field
is added there and in `render_manifest`. A bool is read as true only from a literal `true`, as
`hand_edited` is (`:217`).

The driver carries the previous row's transcript fields forward in two places while the old
sidecar is still on disk: on a skipped re-run, as it already does the digest
(`convert/driver.py:303-305`), and on a failed one (`:331-346`). A failed `--force` on a machine
without the engine must not leave the old transcript under a row that says it is not one. If the
carried row has no `transcribed` value (no row, a legacy row, a failed row), `transcribed` is true
when the source has an audio suffix. `_marked_record`'s new-row branch (`:482-497`) applies the
same rule. There is no marker scan, because the body carries no marker.

**Phrases Whisper produces on silence.** `convert/speech/phantoms.py` keeps two lists as data,
matched on normalised text against each segment:
- **`CERTAIN`**: subtitle credits that are never speech in a voice message. All of these are
  from [openai/whisper discussion #928](https://github.com/openai/whisper/discussions/928),
  except the last, which is from
  [discussion #2608](https://github.com/openai/whisper/discussions/2608):
  - "Untertitel im Auftrag des ZDF" and "Untertitelung im Auftrag des ZDF", any year, with or
    without "für funk";
  - "Untertitel der Amara.org-Community" and "Untertitelung aufgrund der Amara.org-Community";
  - "Untertitel von Stephanie Geiges";
  - "Transcribed by https://otter.ai" and "Subtitles by the Amara.org community";
  - "Untertitelung des ZDF für funk, 2017".

  The "Untertitel" and "Untertitelung" spellings are matched as prefixes of the same credit.
- **`SUSPECT`**: phrases that are sometimes real speech:
  - "Vielen Dank" ([#2608](https://github.com/openai/whisper/discussions/2608));
  - "Thanks for watching" and "Thank you for watching" ([#928](https://github.com/openai/whisper/discussions/928));
  - "Copyright WDR <year>" and "SWR <year>" (#928). These stay suspect, not certain, until the
    owner says otherwise: a voice note can name a broadcaster;
  - "Vielen Dank fürs Zuschauen". This one is named only in a third-party commit
    ([DCC-BS/bentoml-faster-whisper#161](https://github.com/DCC-BS/bentoml-faster-whisper/pull/161)),
    not a primary source.

The scale is documented: on 301,317 non-speech files, Whisper large-v3 produced text for 40.3%
([Barański et al. 2025](https://huggingface.co/papers/2501.11378)).

Rules:
- If **every** segment matches `CERTAIN`, the file is a failure: "no speech detected (only
  phrases Whisper produces on silence: …)".
- Otherwise every word stays in the sidecar, and the matching segments go into the manifest's
  `suspect`.
- Nothing is deleted. A false flag costs a label. A false deletion would drop something a person
  said.

Do not copy the list from the Hugging Face Space that reprints #928: commas are missing, so Python
silently concatenates its entries.

**Failure modes.** Each is a failure `ConversionResult` with an actionable message, in the house
style of `OCR Error: …` (`convert/image.py:26-46`):

| condition | message (shape) |
|---|---|
| `ffmpeg` not on PATH | `ffmpeg not found (brew install ffmpeg)` |
| binary not found | `whisper-cli not found (brew install whisper.cpp)` |
| no model configured, or not a file | `no speech model: set extraction.asr_model to a ggml model file (see README)` |
| `asr_model` / `asr_vad_model` contains `://` | refused: a model is a local file, never a URL |
| VAD model not configured | not a failure: `vad: false` is recorded, and `convert` warns once per run that silence can be transcribed as words |
| longer than `asr_max_minutes` | a failure: `NN min, over extraction.asr_max_minutes (60); raise it to transcribe`. A non-`ok` result is always recorded `failed` (`convert/sidecar.py:172-176`); `skipped` is only for an existing sidecar. Because ffmpeg is run with `-t`, a WAV at the cap is refused without decoding the whole recording on every `--retry-failed` |
| nothing heard | `no speech detected`. The precedent is the image converter's `OCR executed but no readable text was detected`: `ok` requires non-blank text (`convert/base.py:92-94`) |

The engine checks run **once per run**: the first failure prints the reason in full, and later
files fail with the same short reason. The run's summary adds one line:
`N voice messages not transcribed: <reason>`. `--retry-failed` picks them up once the reason is
fixed.

"Once per run" needs a run, and converters have none:
- `to_markdown(path, settings)` is the whole API (`convert/base.py:144-146`).
- Converters are process-wide singletons (`convert/registry.py:162-170`).
- The ZIP reader's contract says a converter holds no state (`convert/zipped.py:45-46`).
- The workshop calls `run_extraction` again and again in one long-lived process
  (`serve/http.py:576-578`). A module-level cache would keep "whisper-cli not found" after the
  owner installs it, until the server restarts.

So `run_extraction` calls `speech.reset_checks()` before it dispatches. The check's result and
the once-per-run warnings live in that run-scoped state.

**Concurrency.** whisper uses its own threads and the GPU. A module-level lock serialises engine
calls, so `extraction.workers > 1` still parallelises other converters
(`convert/driver.py:217-228`) but never runs two transcriptions at once. Threads are pinned
(`asr_threads`, default 4) and recorded, because reproducibility across thread counts and
backends is not documented anywhere fetched for this page.

**Settings.** Each one goes through every place `extraction.ocr_lang` does:
- `ExtractionSettings` and `_default_layer` (`settings.py:291-316,621-623`);
- `_config_layer`, which is explicit per key: a key missing there is silently inert
  (`settings.py:914-919`);
- `_layer_to_settings` (`settings.py:1112-1116`);
- `CLI_ARG_MAPPING` (`settings.py:1146-1195`), for the flags in the table;
- `cli._add_extraction_options` and the standalone `convert/driver.py` parser;
- `tests/test_settings.py` `NON_DEFAULT_VALUES` (`:761-801`). It is enforced by
  `test_the_value_table_covers_every_generated_key` (`:820-829`) and
  `test_every_setting_in_config_json_is_actually_read_back` (`:832-858`), which writes a
  different legal value for every key. Modules 1–2 register only whisper.cpp, so
  `extraction.asr_engine` has no legal non-default value. The test registers a fake local engine
  for it, or the key joins `structural` (`:852`) with a test of its own.

| key | default | flag |
|---|---|---|
| `extraction.asr_engine` | `whisper.cpp` | `--asr-engine` |
| `extraction.asr_model` | `""` (must be set) | `--asr-model` |
| `extraction.asr_lang` | `auto` (or an ISO 639-1 code) | `--asr-lang` |
| `extraction.asr_vad_model` | `""` | — |
| `extraction.asr_binary` | `whisper-cli` | — |
| `extraction.asr_threads` | `4` | — |
| `extraction.asr_max_minutes` | `60` | — |

No environment variable is added. `asr_engine` is validated against the engine registry in
`_layer_to_settings`. An unknown name raises `ValueError` there, which `resolve_or_exit` turns
into a `SystemExit` for the CLI. The engine names are imported inside the function, never at
module level. `settings` → `convert` → `driver` → `settings` would be a circular import, and
`archive/storage.py:570-574` already imports lazily for the same reason.

**What `convert` says.**
- The progress label reads `Converted (transcribed, de, 0:42): audio_1.ogg -> audio_1.ogg.md`.
  This is `detail`, which is shown and never written (`convert/base.py:79-81`), and takes the
  place `OCR`/`Direct` takes in `sidecar.py:195`.
- The stats line adds `, N via transcription` beside `, N via OCR` (`convert/driver.py:543-548`,
  `ConversionHistory.counts_by_extractor`).
- A ZIP's result counts transcribed members as it counts OCR'd ones (`convert/zipped.py:113-117,227-234,350-352`).
  A ZIP has one sidecar and one manifest row (`convert/driver.py:306-315`), so its members'
  provenance goes in that row's `transcribed_members`. The audio-suffix fallback cannot see
  members, because the source suffix is `.zip`.
- When the configured engine or model differs from what a transcript's row records, `convert`
  prints once: `N transcripts were made with another engine or model; convert --force --only
  opus,ogg,m4a,… re-transcribes them`. ZIPs holding such members are counted too, and the line
  names `--only zip` for them. It never re-transcribes on its own. `--force` keeps
  hand-corrected transcripts (feature 41).

**What changes elsewhere because audio becomes readable.**
- `tests/test_unreadable_attachments.py` replaces `Sprachnachricht.opus` with a format no extractor
  reads, and its pinned counts move (`:131,150-153,183,200,231`).
- `tests/test_extractors.py:282-286` pins `registry.names()`. It gains `"audio"`, and the loop at
  `:287-297` gains `AudioConverter()`.
- `import-url` would accept audio links, because it takes every registered suffix
  (`acquire/import_url.py:118-122`). Audio is excluded there, as archives are (decision 5).
- `import-* --process` now transcribes the voice notes of the units it wrote
  (`acquire/process.py:56-61`). Its report says so.
- `translate` with no patterns translates every `.md`, transcripts included
  (`archive/storage.py:610-616`). That is unchanged and opt-in, and a translation is never read
  back as a source.

**Never MarkItDown for audio.**
- **The risk.** MarkItDown 0.1.7's audio path (`markitdown/converters/_transcribe_audio.py:51`,
  in the installed package) calls `speech_recognition.recognize_google`, a Google web service,
  once its audio-transcription extra is installed.
- **Today the call fails.** This project installs only `markitdown[docx,pdf,pptx,xlsx]`
  (`pyproject.toml:12`), so the call raises `MissingDependencyException`, which
  `_audio_converter.py:97-98` swallows. The guard is against that extra arriving, for example
  through `markitdown[all]`.
- **Suffix dispatch is not enough.** Our own dispatch is by suffix, but MarkItDown also
  dispatches by content (magika), and its `AudioConverter` is registered by default. A review
  probe saved WAV bytes as `note.pdf`, `note.docx`, `note.xlsx` and `note.pptx`; through
  `MarkItDown().convert(path)`, the way `pdf.py` and `office.py` call it, each reached
  `AudioConverter`.

So `convert/engine.py`'s `markitdown_engine()` builds its engine without MarkItDown's
`AudioConverter`: after `MarkItDown()`, it drops every registration whose converter is one. A
test asserts that the engine holds no `AudioConverter`, and that WAV bytes named `x.pdf` never
reach one.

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
| faster-whisper | a local CTranslate2 directory **with `tokenizer.json`**, else it fetches a tokenizer from the Hub; `local_files_only=True`; `HF_HUB_OFFLINE=1` in its environment | CPU or CUDA, no Metal ([source](https://raw.githubusercontent.com/SYSTRAN/faster-whisper/master/faster_whisper/transcribe.py)); VAD bundled; decodes with PyAV, no system ffmpeg; returns `language_probability` |
| mlx-whisper | `path_or_hf_repo` an **existing** local directory, since a missing path triggers `snapshot_download` | Apple Silicon; needs the ffmpeg CLI; README and code disagree on the default model, so never rely on it ([source](https://raw.githubusercontent.com/ml-explore/mlx-examples/main/whisper/mlx_whisper/load_models.py)) |
| Parakeet TDT 0.6B v3 | a local model file | 25 European languages including German, language auto-detected, CC-BY-4.0 ([model card](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3)). Reachable through whisper.cpp v1.9.5's `parakeet-cli` (no JSON flag listed, so stdout parsing) or `parakeet-mlx` |
| Apple SpeechTranscriber | macOS 26 and a Swift helper | its models are downloaded from Apple's servers through `AssetInventory` ([Apple docs](https://developer.apple.com/tutorials/data/documentation/speech/assetinventory.json)). That is a model download, not user data, but the fetched pages do not say "on-device", so it is unverified and must be checked before it is called local |

The Python engines would be the project's first optional runtime dependencies, as extras such as
`asr-mlx`, imported lazily. A missing package is a failure with the install command. Adding them
is the owner's call at module 9; the features index notes that no idea here proposes a new runtime
dependency.

### 3. A voice note belongs to the line that carried it

**At import, record which file each line carried.** The map is stored as `media_lines` in
`unit_metadata.json`:

```json
"media_lines": [
  {"file": "audio_1.ogg", "source": "voice_messages/audio_1.ogg", "message_id": "message102",
   "ordinal": 2, "minute": "2024-03-12 14:41", "speaker": "Anna", "how": "export"}
]
```

- **Computing it.** A pure function `media_lines_for(part, body, names)` computes the map from
  `part.messages`, the body on disk, and the file names the unit holds, without copying anything.
  - `_copy_media` (`importer.py:695-709`) returns the destination names it chose.
  - On the metadata-only branch (`importer.py:861-871`), which never calls `_copy_media`, the map
    is computed against the unit's existing flat basenames: the stored `documents` list, with no
    new-import suffixing. A basename two own lines name leaves both unlinked.
- **`ordinal` is the key.** WhatsApp has no message id, and minute plus speaker is not unique.
  - `ordinal` is the index, among `chat_spans(body)`'s chat spans that are not `reference_only`,
    of the span that starts at that message's rendered line. It is computed from the body actually
    on disk, so import and index agree by construction.
  - System notes count.
  - A message whose line does not start a span is left unlinked. RC22's rule makes a pasted line
    that looks like a prefix start a new span (`archive/chat_spans.py:38-41`), which would shift
    every later position by one.
- **The cross-check.** `minute` and `speaker` are compared with the line's *prefix*: the name
  before the colon (`CHAT_LINE`'s `who`) and its minute. A link whose line disagrees on either is
  refused, and the voice note stays unattributed: unknown beats a guess.
  - For a forward, the prefix name is the forwarder: `passed_on_by` in the envelope, not
    `authors[0]`, which is the original author (`archive/chat_spans.py:236-244`).
  - For a forward, the prefix minute is `passed_on_at`, because a forward has no `said_at`.
- **`how`** says where the link came from: `export`, `body` or `reconstructed`.
  - It is counted in the coverage block and shown beside the speaker.
  - It is **not** a new `Evidence` value. The parties keep `headers`, because the line's prefix is
    still the statement. `Evidence` and `EVIDENCE_ORDER` (`archive/envelope.py:28-44`) are
    unchanged.
- **`_write_metadata` takes `media_lines` as a required argument** at both call sites. It builds
  metadata from scratch and keeps only `documents` from what was stored (`importer.py:765-800`).
  When it cannot compute a map, it keeps the stored `media_lines` as it keeps `documents`, so a
  later `--refresh` never silently drops a backfilled one.
- `documents` stays `[BODY_FILENAME, *media]` for compatibility.
- **Metadata costs no re-analysis.** It is not identity: `segment_identity` digests the body only
  (`importer.py:665-666`). It is also not a source `--redo-changed-sources` reads
  (`importer.py:138-141`).
- **Basename collisions are fixed for new imports only.** Today two export files with one
  basename give one copy and the name listed twice (`importer.py:704-708`), and a file map makes
  that a correctness bug.
  - Within one call, `_copy_media` keeps a map from export path to destination, and a source
    already mapped reuses its name.
  - An existing destination with identical bytes is reused, as mail's `write_attachment` does
    (`acquire/attachments.py:152-157`).
  - Only a different file under the same basename gets `_unique_capped_path`'s `_2`, `_3`
    (`:109-127`).
  - A refresh, which calls `_copy_media` again on an existing unit (`importer.py:882-890`),
    therefore never duplicates media already there.
  - Files already in the archive are not renamed.

**Older units get the map in one of three ways**, each counted and printed:

1. **`import-chat --refresh` with the export.** This is authoritative. `_metadata_needs_update`
   (`importer.py:712-735`) compares the computed map with the stored one, so an unchanged export
   stamps old units through the free metadata-only path.
2. **WhatsApp, without the export.** `import-chat --backfill-media-lines` is archive-only and
   modelled on `run_fingerprint_backfill` (`importer.py:1496-1575`): dry run, counts, then load,
   mutate and dump the metadata. It is wired in both `cli.py` and `importer.main`
   (`cli.py:95-107,1669-1678`).
   - The stored body keeps the attachment marker exactly as the export wrote it. The backfill
     reads it with `whatsapp._ATTACHMENT` in all three forms: `<angehängt: NAME>`,
     `<attached: NAME>`, and `NAME (Datei angehängt)` / `(file attached)`
     (`acquire/chat/whatsapp.py:86-90`).
   - It maps `NAME` to `Path(NAME).name` in the unit. When two own lines name the same basename,
     both stay unlinked.
3. **Telegram, without the export.** The body says only `<voice message>`, and the placeholder
   depends on the link, not on the file (`acquire/chat/telegram.py:149-157,326`). Media are
   copied flat, so the `voice_messages/` directory is lost (`importer.py:704`). The map is
   therefore rebuilt only where nothing contradicts it (decision 4):
   - The burst has exactly one own `<voice message>` line.
   - The unit holds exactly one file named in Telegram's voice form
     (`audio_N@DD-MM-YYYY_HH-MM-SS.ogg`). The test fixture's name has this shape
     (`tests/test_chat_telegram.py:136-148`).
   - No other own line carries an audio-suffixed file. An `<audio file>` message also leaves an
     `.ogg` in the unit (`telegram.py:124,145`).
   - The line's minute equals the name's stamp read in the declared zone. Which clock Telegram
     writes the stamp in is unverified. Before module 3 relies on this check, the owner confirms
     it on one real export and records it on this page. Until then, only the first three
     conditions link, and a stamp that disagrees refuses the link.

   Anything else stays unlinked and counted. These links have `how: reconstructed`.

The local-only memory says the owner deletes real *mailbox* exports after import. This page
assumes the same of chat exports, so paths 2 and 3 may be the only ones available.

**At index time, the transcript takes the line's envelope.** In `unit_spans`'s non-body branch
(`analysis/attribution.py:383-385`), for a chat unit:
1. Map the sidecar to its source with `written_sidecars(unit_dir)[name].source_file`, as
   `_page_html` already does (`attribution.py:434-441`).
2. Look it up in `media_lines`.
3. Cut the body with `chat_spans`, even when the body itself is not cited.
4. Take the matching own span's envelope.

**For a transcript**, the span kind is new: `voice`. Its envelope is the line's own:
- `authors` and `addressees` as the line states them;
- `said_at` is the line's minute;
- a forwarded voice note keeps `authors = forwarded_from`, `passed_on_by` = the forwarder and
  `passed_on_at` = the minute (`archive/chat_spans.py:236-252`).

Do **not** pass the line's envelope as `_whole_file`'s `sender`: that reads `authors[0]` as the
passer and would make a forward's original author its passer (`attribution.py:408-413`). Letter
cues are not read on a transcript: "Hallo Anna, …" is speech, not a salutation.

**For any other file a chat line carried** (a photo's OCR, a PDF), it is a `document` span as
today, but `passed_on_by` / `passed_on_at` become the line's prefix name and minute, as defined
for the cross-check above. This mirrors the mail rule (feature 40's attachment row) and closes the
gap that a chat attachment had no passer.

**Audio attached to a mail, or imported as a file,** is also a `voice` span. Its authors and
addressees come only from what the model names in that file (`named_in`), else they are unknown.
`passed_on_by` / `passed_on_at` are the mail's `From` and `Date`, as for any mail attachment.
A voicemail's speaker is not the person whose mail system forwarded it.

**What `voice` touches:**
- `SpanKind` (`archive/envelope.py:47-54`);
- the coverage bucket in `record_roles._source` (`:490-504`): a new `voice` row;
- `build._actors_for` (`:711-721`), which treats `voice` like `chat`;
- the `passages.span_kind` comment in the new DDL (§4). `statements.span_kind`'s comment
  (`index/schema.py:347`) lists no kinds and needs no change;
- feature 40's tables, which gain a row.

`about` still comes from exact names in the quote. Named-in-text `about` stays document-only.
`render`'s `said:` line and the workshop's `whoLine` need no change: they read the same
envelope.

### 4. Passages: every sentence the archive holds, cut and attributed

**One cut serves records and search.** A new `source_spans(unit_dir, sources, metadata,
analysis | None, zone, members)` cuts **every** file `load_unit` returns, for every unit, analysed
or not. `unit_spans` becomes a filter of it: the cited files only. Feature 40's decision 1
(attribution is derived at `index` time from the files) then holds for search too, and a text
hit's speaker agrees with a record's.
- **With no analysis, `named_in` returns `()`.** Today it reads `analysis.participants`, which
  would be an `AttributeError` on `None` for every non-body file (`attribution.py:410-463`).
  `mail_envelope`, `_participant_parties` and `_sent_at` already accept `None`
  (`:474,540,566`). `chat_spans`, `members_for`, `_page_html` and `page_envelope` take no
  analysis.
- **The cited-file filter is applied only in `unit_spans`.** It dereferences `analysis.events`
  (`:364`).
- A mail's envelope still comes from `email.eml` (`attribution.py:486-496`), and `said_at` comes
  from metadata.
- **Each file is cut inside its own `try`.** Today one exception in `_spans_for` turns the whole
  unit's records into `no-source` (`index/build.py:738-749`). A file no record cites must never
  do that. A file that fails to cut is counted in the coverage block.

**Spans become passages,** small enough to show and rank, each keeping its parent span's
envelope:

| span kind | indexed text | split |
|---|---|---|
| `chat` | the message text after the line's `[time] Who…:` cue, so a name search hits roles rather than every line a person wrote; offsets cover the whole line | one passage per message |
| `own`, `quoted`, `forwarded` | `plain` for quoted spans (no `>` markers); offsets always into the original text | paragraphs, grouped to about 1,200 characters; a paragraph over 4,000 is split at a sentence end |
| `document`, `page`, `voice` | as read | first at structure (OCR page markers `<!-- Page N … -->`, ZIP `## member` headings), then paragraphs as above |
| `other` | not indexed (headers, context markers), **except** the fallback when `mail_spans` or `chat_spans` could not cut, recognised as a single `other` span covering the whole file (`archive/quoted_history.py:374-383`, `archive/chat_spans.py:118-132`): indexed, with an unknown speaker. Chat also emits ordinary `other` spans for headers and markers (`chat_spans.py:149,157`), so the kind alone does not identify the fallback | — |
| `reference_only` chat context | not indexed: it is the previous burst's own text, indexed in its own unit | — |

There is no per-file cap like `KNOWLEDGE_FTS_CAP` (80,000 characters, applied silently today).
Chunking replaces it. A file over 2,000,000 characters is indexed up to that point and counted in
the coverage block, not truncated in silence.

**Quoted copies are hidden, not dropped**, the way feature 40's decision 2b hides records.

The test is per paragraph:
1. Remove the block's header lines: the attribution line or header block that `mail_spans` puts
   at the head of the quoted span. The header belongs to the block (`archive/envelope.py:147-148`),
   and `plain` keeps unmarked lines (`archive/quoted_history.py:1012-1025`).
2. Ignore paragraphs left empty by that removal.
3. A paragraph is a copy when its normalised text occurs (`occurs_normalised`) in the own text of
   one thread ancestor.
4. The test runs before paragraphs are grouped. A group is a copy only when all its paragraphs
   are.

Without step 1, no copy would ever be hidden. A review probe cut the commonest reply shape,
"Am 12.03.2024 um 14:41 schrieb Anna …:" followed by the `>` quote with no blank line between
them. Its only quoted paragraph began with the attribution line and did not occur in the
original.

The ancestor walk and own-text cache are `link_quoted_copies`'s
(`index/record_roles.py:279-344`, `_ancestors` `:521-530`, `_own_text` `:549-565`). A copy gets
`copy_of_unit` and is hidden unless `--with-quoted-copies` is given. Forwards are not
deduplicated, as for records.

**Knowledge units join the same path.** `_index_knowledge_sources` is retired.
- Sidecars and bodies of knowledge units become `page` or `document` passages.
- A declared input with no sidecar (raw `.txt`, `.csv`, `.html` that was never converted) is
  indexed whole, as today, so that nothing findable today stops being findable.
- Raw HTML is no longer indexed beside its own sidecar. Today it is, markup included
  (`build.py:203-225,789-803`).

**Schema, `INDEX_VERSION` 13.** A rebuild, not a migration (`index/schema.py:47-50`).

```sql
CREATE TABLE passages (
    id                INTEGER PRIMARY KEY,
    unit_id           INTEGER NOT NULL REFERENCES units (id),
    file              TEXT NOT NULL,          -- as load_unit keys it: message_body.txt or a sidecar name
    source            TEXT NOT NULL,          -- body | attachment | transcript | imported | page
    ordinal           INTEGER NOT NULL,       -- position within the file
    start_offset      INTEGER NOT NULL,       -- into the file's text as load_unit read it
    end_offset        INTEGER NOT NULL,
    text              TEXT NOT NULL,          -- as shown; the FTS row holds its folded form
    span_kind         TEXT NOT NULL,          -- own | quoted | forwarded | chat | voice | document | page | other
    depth             INTEGER NOT NULL DEFAULT 0,
    said_at           TEXT,                   -- the five said_at columns and passed_on_at, as in `statements`
    said_at_instant   TEXT,
    said_at_original  TEXT NOT NULL DEFAULT '',
    said_at_precision TEXT NOT NULL DEFAULT '',
    said_at_evidence  TEXT NOT NULL DEFAULT '',
    passed_on_at      TEXT,
    copy_of_unit      INTEGER REFERENCES units (id),  -- a quoted copy whose original is in the archive
    from_ocr          INTEGER NOT NULL DEFAULT 0,
    from_transcript   INTEGER NOT NULL DEFAULT 0,
    from_edited_text  INTEGER NOT NULL DEFAULT 0,
    suspect           INTEGER NOT NULL DEFAULT 0      -- holds a segment the manifest flags
);
CREATE TABLE passage_roles (...);   -- record_roles' columns, keyed by passage_id; roles speaker |
                                    -- addressee | passed_on_by | signer (no `about`: see below)
CREATE VIRTUAL TABLE passages_fts USING fts5(text, content='');  -- rowid = passages.id; folded text
```

- **Separate tables, not `record_kind = 'passage'` in `record_roles`.** `statements` is keyed per
  record, and coverage counters and `--said-by` filter by record kind. Reusing the tables would
  put passages in every record count that forgets the filter.
  - The people resolution (`resolve_record_roles`) is generalised to take the table, so both
    resolve by one rule.
  - `_envelope_roles` and `moment_columns` (`record_roles.py:228-250,443-452`) are reused as they
    are.
- **Contentless FTS** (`content=''`) stores the index without a second copy of the text. Ranking
  uses `bm25()`. Snippets are cut in Python from `passages.text`, because the indexed text is
  folded and FTS5's `snippet()` needs the content. Check `bm25()` on a contentless table against
  the owner's SQLite. If it is unavailable there, fall back to a content table and accept the
  second copy.
- **Folding.** `search_fold(text)` maps `ß→ss` and `ẞ→SS` before insert and on the query, for
  `passages_fts` and for the existing `fts`. unicode61 already folds case and diacritics, so
  "Muller" finds "Müller". `ue ↔ ü` is not folded ([left alone](#what-it-deliberately-leaves-alone)).
- `documents` gains `transcribed INTEGER` (NULL = nothing recorded), beside `used_ocr`
  (`build.py:346-395`).
- `meta` gains `search_fold = "ss"` and `passage_rules = "1"`. A later change to the cutting rules
  bumps the second, and `query` names it in a note.
- The workshop's version mismatch now says "rebuild". Today it shows "No index. Build one first"
  for both a missing and an outdated index (`serve/http.py:491-493`), and this bump makes every
  user hit it.

**`index` prints the coverage**, as feature 40's block does:

```
  searchable text   records 41,203 · passages 388,410
  passages          body 211,002 · attachments 97,331 · transcripts 1,204 · pages 78,873
  said by           known 301,550 (headers 280,114 · quoted-header 11,020 · letter 6,333 · …) · unknown 86,860
  quoted copies     44,120 hidden (original in the archive)
  from OCR          18,410 · from a transcript 1,204 (suspect 37)
  voice notes       linked to their line 1,170 · unlinked 34 (reconstructed 210)
  files cut short   2 (over 2,000,000 characters)
```

(Numbers are illustrative of the shape only.)

**Build time is a gate.** The workshop rebuilds the whole index synchronously after every
annotation and correction (`serve/http.py:271-286,694,736`). `index` on the bench archive is
timed before and after this module. If it more than doubles, the module stops there and reports
to the owner before query work begins. A per-unit passage cache is the known remedy and is not
built speculatively.

### 5. Asking for text

**Syntax** (`query --text`, the workshop's Text box, `queries.json`):
- **Bare words are ANDed, each as a prefix.** `Zahlung` finds Zahlungen and Zahlungserinnerung.
  A word shorter than three characters is matched whole.
- **`"quoted words"` is an exact phrase,** with no prefix: the old behaviour, now opt-in.
- **A token with digits or punctuation** (`1.840,00`, `4711/23`) becomes a phrase of its parts,
  with no prefix.
- **Folding** applies to the query as to the index.

`Kosten Schule` now finds "Kosten der Schule".
- "Zahlung" inside "Mietzahlung" needs a substring index (decision 2).
- "Schule" in "Schulkosten" needs decompounding (decision 2c): the joining form drops the "e", so
  no substring reaches it, while the prefix `Schul` already does.

**What matches.** A unit is selected when any record row (subject, gist, description, quote, as
today) or any visible passage matches.
- **Role and time filters** (`--said-by`, `--said-to`, `--said-since`, `--said-until`) apply to
  the text: a passage counts only if its envelope satisfies them, and a record only if it does
  (decision 3). So `--said-by Anna --text Miete` means "Anna said something containing Miete",
  in a record or in her own words. Passages resolve people by the same rule as records.
- **`--about` asks about records only.** Passages carry no `about` (below). With `--about` and
  `--text`, text hits come from records, and a note says so.
- **Record-only filters** (`--kind`, `--verified-only`, `--unanswered`, `--grade`) ask about
  records. A passage hit does not satisfy them alone. Passages are listed only under units the
  whole query selected.

**What is shown.** Under each unit, the records as today, then up to `--passages N` (default 3)
matching passages, in file order:

```
2024-03-12  chat      WhatsApp/Familie/2024-03-12_1441_…
  » audio_1.ogg.md · transcript · by Anna [headers] to Bob [conversation] · 2024-03-12 14:41
    "… ich überweise die **Miete** morgen früh …"
  » message_body.txt · by Bob [headers] · 2024-03-12 14:52
    "… die **Miete** ist schon da …"
```

The summary line adds passages and their honesty notes:
`3 unit(s) matched · 2 record(s) · 7 passage(s) (12 quoted copies hidden; 1 with no known speaker; 1 from a transcript flagged as possibly not speech)`.
- **JSON** gains `units[].passages[]`, each with `file`, `source`, `start`, `end`, `span_kind`,
  `snippet`, `said_by[]`, `said_to[]`, `passed_on_by`, `said_at`, `said_at_shown`, `evidence`,
  `from_ocr`, `from_transcript`, `from_edited_text`, `suspect` and `quoted_copy`. Top level gains
  `matched_passages`, `passage_copies_hidden` and `passages_speaker_unknown`.
- **Ordering** stays newest first. `--by-relevance` orders units by their best `bm25()`.
- **Without FTS5**, the LIKE fallback (`query.py:610-619`) also searches `passages.text`, word
  by word.
- **The workshop's hit blurb** becomes the first passage's snippet and its who-line when a text
  is given, instead of the gist (`serve/static/query.js:252-258`). Its notes line already shows
  `notes` (`:343-376`).

**`queries.json` changes meaning in one direction:** a saved `text` matches more than before.
That is written in the wave and README, not migrated.

### 6. Saying where a sentence came from

- **`report`.**
  - `records_from_transcript` is counted beside `records_from_ocr`. It is fed by the manifest's
    `transcribed`, or by the source's audio suffix.
  - Transcript records stop counting as `records_from_text_layer` (`analysis/report.py:337-398`).
  - The text line reads `-- from a transcript   N  (x% - machine-heard speech, not the audio
    itself)`. JSON `records_from_transcript`.
- **`unit_summary.md`.** `render` is pure and reads no files (`render.py` docstring), so a
  `derived` mapping (file → `transcript`) is passed in the way `said` is. A record's `source:`
  line then ends `— machine transcript of audio_1.ogg`.
- **`query` and the workshop.** A record or passage from a transcript is marked
  `from a transcript`, beside the existing `from hand-corrected text` (`index/query.py:1655-1656`,
  `serve/static/corrections.js:168`). A passage flagged `suspect` is marked `possibly not speech`.
- **Audio in the workshop.** `_file_kind` gains `audio` (`index/unit_view.py:453-470`).
  `showFile` renders `<audio controls>` from `/api/file`, where the browser plays the codec, and a
  download link otherwise. Today an `.ogg` would be fetched and printed as text in a `<pre>`
  (`serve/static/query.js:449-470`). Whether Safari plays Ogg Opus was not checked.
- **`diag`** adds the engine's facts next to the provider's (`diag/machine.py:74-114`):
  - the engine, and whether its binary and ffmpeg are found;
  - the model's file name and size;
  - VAD on or off.

  It records no paths, so redaction is unchanged.
- **`make check-deps`** adds whisper-cli (`brew install whisper.cpp`). ffmpeg is already listed
  (`Makefile:36-41`).

The model is **not** told that a source is a transcript. That would mean changing the extraction
prompt, which moves `prompt_id` and makes the whole archive stale. The page left alone says when
that would be worth it.

## Decisions for the owner

DECISIONS #35. Each has a recommendation; **Decided:** paragraphs go here once settled. A module
that depends on an open one asks before it starts.

### 1. Whose words a chat voice note is (module 4)

- **a. The speaker's own,** span kind `voice`, with the line's envelope: the voice note is that
  person's message, heard by a machine.
- b. A document the speaker passed on: author unknown, passed on by the speaker.

**Recommendation: a.** A voice note is a chat message spoken rather than typed. The trust marker
(from a transcript) carries the doubt about the words, not about who sent them.

### 2. Words inside compounds (module 8)

"Zahlung" in "Mietzahlung" and "Kosten" in "Schulkosten" are not reached by any prefix.
- **a. A second, contentless FTS5 table with the `trigram` tokenizer** over folded passage text.
  - It finds a word that occurs letter for letter inside a longer one.
  - It does not find "Schule" in "Schulkosten", where the joining form drops the "e". That needs
    (c).
  - It is used as a second pass, and its hits are listed apart as "inside a longer word".
  - Trigram needs three characters, is larger, and ranks worse.
- b. Leave compounds alone.
- c. A German decompounding dictionary: a dependency and a data file.

**Recommendation: a, after measuring** its size and build time on the bench archive (module 8
reports both). German compounds are where a word search misses most. Module 8 probes whether the
trigram tokenizer exists with `has_fts5`'s method, and degrades to (b) where it does not.

### 3. `--said-by` with `--text` (module 6)

- **a. The text was said by that person** (span-level), as §5 describes.
- b. As today: a unit containing the text in which some record was said by that person.

**Recommendation: a.** Feature 40's rule is that who said it is asked of records, not units, and
passages make it answerable for text. Saved queries that combine the two narrow. The wave says so.

### 4. Telegram voice notes when the export is gone (module 3)

- **a. Reconstruct only the links nothing contradicts** (§3, path 3), with `how: reconstructed`,
  and count the rest as unlinked.
- b. Only `--refresh` with the export.

**Recommendation: a.** The owner deletes real exports after import. The local-only memory says
so of mailbox exports, and this page assumes it of chat exports. Under (b), then, every older
Telegram voice note stays without a speaker. A unique pairing that the file's name does not
contradict is a cross-check, not a guess.

### 5. Audio inside ZIPs and behind web links (module 2)

- **a. Transcribe audio inside ZIPs; do not fetch audio links in `import-url`.**
- b. Both.
- c. Neither.

**Recommendation: a.** A ZIP's member is something someone sent, and is bounded by the bomb limits
(`convert/zipped.py:74-90`). A web page's audio is a download nobody sent.

### 6. Registering the converter where no engine is installed (module 2)

- **a. Always registered.** A voice note on a machine without whisper.cpp is a counted failure,
  with the reason and the install command.
- b. Registered only when an engine is found. Voice notes stay under "No Extractor For Format"
  there, and discovery differs per machine.

**Recommendation: a.** The count should say what is missing and how to fix it, and the same
archive should count the same way on every machine.

### 7. The default model in the README (module 2)

The setting is a path, so this is advice, not code:
- **a. `ggml-large-v3-turbo.bin`**: 1.5 GiB, SHA1 `4af2b29d…e941` in
  [models/README.md](https://raw.githubusercontent.com/ggml-org/whisper.cpp/master/models/README.md).
- b. Its `q5_0`: 547 MiB.
- c. `ggml-medium.bin`.

**Recommendation: a**, pending the owner's measurement below. Nobody has measured German accuracy
on the owner's voice notes.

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
- **`about` on passages.** Scanning every passage for every alias is the expensive half of
  feature 40's `about`. Records keep it; `--about` with `--text` says so.
- **Translations** are not indexed. Their offsets do not map to the source, and their front matter
  records no locality although `translate` accepts `--remote`
  (`archive/translation_record.py:40-48`).
- **A per-unit passage cache.** It is built only if the build-time gate says so.
- **RQ9** (`--verified-only` drops text hits that have no record) and **RW6** (the workshop omits
  the CLI's honesty notes) stay open. This feature adds its own notes to both outputs and changes
  neither rule.
- **Action items in the workshop** still show no who-line (`serve/static/query.js:483-489`), and
  timeline shards show `said:` only after `render`. Neither is this feature's to change.

## Measuring it

Only the owner runs steps 1–3, on their own machine and archive. An agent never points the
pipeline at real data.

1. **Accuracy on the owner's own voice notes.** After `convert --only opus,ogg,m4a`, listen to ten
   voice notes and read their transcripts. Count the words that are wrong, missing or invented,
   and note any `suspect` flag that was real speech. This decides decision 7 and whether VAD stays
   optional.
2. **Determinism on the Mac.** Transcribe one voice note twice with the same settings. The
   sidecar must be byte-identical, words and paragraph breaks alike, so the second run says
   `Unchanged`. If it is not, the mtime signal is unreliable for transcripts, and that is
   reported before module 3.
3. **Speed.** Seconds of audio per second of wall clock, per model, on the owner's Mac. `convert`
   prints the duration in its `detail`.
4. **The index**, on the bench archive (verify-agent): build time and file size before and after
   modules 5 and 8, and the coverage block.
5. **Search recall,** as tests over synthetic fixtures, each failing before and passing after:
   - `Zahlung` finds "Zahlungen";
   - `Kosten Schule` finds "Kosten der Schule";
   - `Strasse` finds "Straße";
   - `Muller` still finds "Müller";
   - a phrase in an unanalysed mail's body is found;
   - a sentence of a PDF attachment is found, with its passer;
   - a transcript's sentence is found with the voice note's sender and minute;
   - a reply's quoted copy is hidden and shown with `--with-quoted-copies`, including a reply
     whose quote follows its attribution line with no blank line between them;
   - module 8 only: `Zahlung` finds "Mietzahlung", listed as "inside a longer word";
   - `--said-by Anna --text X` finds Anna's sentence and not Bob's reply quoting it.

## Order of work, in small modules

Each module is one change with its tests and its docs: a wave via
[`wave-doc`](../../.claude/skills/wave-doc/SKILL.md), this page's *What shipped*, and every
index it touches. Agents:
- [pipeline-agent](../../.claude/agents/pipeline-agent.md) writes `src/` and tests;
- [docs-agent](../../.claude/agents/docs-agent.md) writes the record;
- [verify-agent](../../.claude/agents/verify-agent.md) measures and re-checks.

Modules 1–2 need no owner decision except 5–7, which have defaults.

1. **The engine boundary and whisper.cpp** (`convert/speech/`).
   - `Transcriber`, `Transcript`, the engine registry and its local-only refusal.
   - `decode.py` (ffmpeg, with `-t`), `whisper_cpp.py` (argv, `--version`, JSON read as bytes,
     exit codes) and `phantoms.py`.
   - The run-scoped check state and `speech.reset_checks()`.
   - The settings, the lazy import of engine names, and the drift guard's fake engine.
   - Subprocesses go through one injectable runner. Tests drive fake `ffmpeg` and `whisper-cli`
     executables written into `tmp_path`, with no network, and assert:
     - the pinned argv, `-l` always present;
     - every non-zero exit is a failure, and so is exit 0 without JSON;
     - lenient JSON parsing, and invalid UTF-8 replaced and counted;
     - no subprocess starts while `asr_model` is empty;
     - a second `run_extraction` in one process re-checks after the engine appears;
     - an empty transcription gives an unknown language;
     - the phantom rules;
     - a URL model path is refused;
     - a non-local engine is refused.
   - Opt-in real run: marker `asr`, option `--run-asr`, `make test-asr`, mirroring `ocr`
     (`tests/conftest.py:32-87`, `pyproject.toml:41-54`, `Makefile:76-86`). It synthesises German
     speech locally (`say -v Anna` on macOS, `espeak-ng` elsewhere), encodes `.opus` with ffmpeg,
     and transcribes with the model named in `EMAIL_TO_DISK_TEST_ASR_MODEL`. It skips without
     it. It asserts the key words, and that two runs give identical text.
2. **The converter** (`convert/audio.py`) and its record.
   - Registry line, and the `ConversionResult` / `SidecarRecord` / `ConversionRecord` fields.
   - The driver's manifest rows: skip, failed and `_marked_record`, with the audio-suffix fallback
     (`convert/driver.py:260-346,482-497`). Also `storage._reconstructed_record`.
   - Stats `via transcription`, progress `detail`, and ZIP counting with `transcribed_members`.
   - The once-per-run reason and the summary line. The engine-changed notice, ZIPs included.
   - The `import-url` exclusion and the `--process` report line.
   - `markitdown_engine()` without MarkItDown's `AudioConverter`, and its two tests.
   - `test_unreadable_attachments` moved, and `test_extractors`' registry names.
   - Docs: `artifacts.md` (the transcript sidecar row and the new `.sidecars.json` fields),
     `README.md` (install, model download as an operator step, `config.json` keys), and
     `pipeline-orientation.md` (`make test-asr`).
3. **The map from file to line** (`acquire/chat/`).
   - `media_lines_for`, `media_lines` on both import paths, the collision fix for new imports,
     the refresh comparison, and `_write_metadata` keeping a stored map.
   - `--backfill-media-lines`: WhatsApp from all three marker forms; Telegram per decision 4.
   - Tests:
     - a forwarded voice note links, with the cross-check on the forwarder;
     - an RC22 pasted prefix leaves its message unlinked and shifts nothing;
     - a refresh copies no media twice;
     - a backfilled map survives a later `--refresh`;
     - a missing Telegram voice file beside an `<audio file>` stays unlinked.
   - Fixtures: a WhatsApp voice note (none exists: `tests/fixtures/chat.py` writes only
     `<angehängt: NAME>` lines) and the existing Telegram `message102`.
   - The round-trip tests that compare `asdict` stay green. Do not add a `ChatMessage` field for
     this (`tests/test_chat_telegram.py:286-297`).
   - Docs: `artifacts.md` (`unit_metadata.json`), `README.md` (the flag).
4. **Attribution** (decision 1).
   - `voice` spans and the chat attachment passer, in `unit_spans`.
   - `record_roles` coverage, `_actors_for`, the schema comment, and feature 40's tables.
   - Tests:
     - a WhatsApp voice note, a Telegram voice note, and a forwarded one;
     - a photo in a chat, which gains a passer;
     - a mail's `.m4a`;
     - a link whose minute disagrees, which is refused.
   - No `INDEX_VERSION` change: `span_kind` is text.
5. **Passages in the index** (`INDEX_VERSION` 13).
   - `source_spans`, with `unit_spans` as its filter, `named_in` safe on `None`, and one `try`
     per file.
   - Chunking, `passages`, `passage_roles`, `passages_fts`, and folding.
   - Quoted copies by paragraph with the block's header lines removed.
   - `documents.transcribed`, and the knowledge path retired without loss.
   - The coverage block, the `meta` keys, and the workshop mismatch message.
   - **Then the build-time gate** (verify-agent). Stop and report if it trips.
   - Docs: `artifacts.md` (`.index.sqlite3`), `pipeline-orientation.md` (`INDEX_VERSION` 13), and
     feature 37's note on `source` rows.
6. **Asking for text** (decision 3).
   - Query syntax, passage selection and role filters on passages.
   - Text and JSON output, `--passages`, `--by-relevance`, and the LIKE fallback.
   - The workshop blurb.
   - The recall tests from *Measuring it*.
   - Close RQ12's prefix half in the wave.
   - Docs: `README.md` (query syntax and the `queries.json` note).
7. **Saying where it came from.**
   - `report`'s transcript count, `render`'s `derived` mapping, and the query and workshop marks.
   - The workshop audio player, `diag`, and `check-deps`.
8. **Inside compounds** (decision 2). The trigram table and its second pass, if (a). Its size
   and build time go in the wave. `INDEX_VERSION` 14, unless decided before module 5, in which
   case it joins 13.
9. **Other engines, on demand.** One module per engine the owner asks for, from §2's table. Each
   needs: a local model path only, an offline environment, an optional extra, a lazy import, the
   same `Transcript`, and the same fake-runner tests.

**After module 2, the owner runs** these steps. They are the owner's steps, not an agent's:
1. `brew install whisper.cpp ffmpeg`.
2. Download a model and the VAD model.
3. Set `extraction.asr_model` and `asr_vad_model`.
4. `convert` (a plain run converts only what has no sidecar).
5. `summarize --redo-changed-sources`, so the units that gained a transcript are re-analysed
   (`analysis/pipeline.py:235-247`).

After module 3: `import-chat --backfill-media-lines`, or `--refresh` where the export still
exists. After module 5: `index`, and read the coverage block.
