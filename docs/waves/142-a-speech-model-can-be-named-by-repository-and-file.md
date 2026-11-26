# A speech model can be named by repository and file, without a path or a snapshot id

Wave 142: `extraction.asr_model`, `extraction.asr_vad_model` and `--asr-model` accept a second form,
`hf:ORG/NAME/FILE`, read from the local Hugging Face cache. Part of the development log split
described in [`docs/waves/README.md`](README.md), and a change to the speech settings of
[feature 42](../features/42-voice-messages-and-every-sentence-findable.md).
Built on 25 November 2026 by the pipeline-agent and reviewed twice by agents that did not write it
(below); the figures are the builder's report, re-run by the documentation writer where a line says so.

---

## What was true before

The two speech settings were a path to a local file (`~` expanded; a URL refused). The README's
step-by-step for an archive with voice messages fetched the two files with `curl` into `~/models`.
The owner asked on 25 November 2026: "Könnten wir dabei nicht HuggingFace-kompatible Pfade
verwenden? Z.B. ~/.cache/...?", and then decided "Ja, `hf:...` bauen", adding that the model is to
be referenced by its repository and file name, never by a snapshot id, as the `hf` command line
tool allows. A cache path would have carried the snapshot's commit hash
(`models--ORG--NAME/snapshots/<hash>/FILE`), which changes whenever the repository does.

## What changed

**The value.** `hf:ORG/NAME/FILE`, for example `hf:ggerganov/whisper.cpp/ggml-large-v3-turbo.bin` and
`hf:ggml-org/whisper-vad/ggml-silero-v6.2.0.bin`. `FILE` may hold `/` for a file in a subfolder.
`model_path` in `convert/speech/base.py` hands an `hf:` value to the new module
`convert/speech/hub_cache.py`; a plain path behaves as before, `~` included. Which module reads how:
`whisper_cpp` (the `-m` argument, the VAD file, the provenance) and `convert/driver` (its "made otherwise"
comparison) call `model_path`; `model_reasons` in `base.py` asks `hub_cache.locate` itself and never
calls `model_path` for an `hf:` value; `diag/machine` calls `hub_cache.locate` directly and does its own
`://` check, and reads a plain path with `Path(value).expanduser()`; `convert/audio` calls neither, since
the key of its check is the raw setting text. `model_path` is therefore not the one entry point:
`model_reasons` and `diag` agree on `hf:` and `://` only because a test pins them (below).

**The lookup**, with plain path reads only, as the hub library resolves revision `main` from its
cache:

1. Cache root, the first that is set and not blank (a value is stripped first): `HF_HUB_CACHE`, `HUGGINGFACE_HUB_CACHE`,
   `$HF_HOME/hub`, `$XDG_CACHE_HOME/huggingface/hub`, `~/.cache/huggingface/hub`. A leading `~` is
   expanded; a relative value stays relative to the working directory. The environment is read at
   the moment of resolution, through one function that takes the mapping as a parameter (default
   `os.environ`).
2. Repository directory `<root>/models--ORG--NAME`.
3. The commit is the text of `<repository>/refs/main`, stripped, read to at most 256 bytes.
4. The file is `<repository>/snapshots/<commit>/FILE`, usually a symlink into `blobs/`.

**Nothing is downloaded.** No socket, no import of `huggingface_hub`, no new dependency. A reference
that is not cached is a counted failure, and its reason names the command the operator runs himself.

**Three fixed reasons**, beside `NO_MODEL` and `NO_VAD_MODEL`, which are unchanged. `S` is the
setting, `extraction.asr_model` or `extraction.asr_vad_model`:

- malformed: `S is not a hf:ORG/NAME/FILE reference`;
- the repository is not in the cache: `S: hf:ORG/NAME/FILE is not in the local Hugging Face cache
  (fetch it yourself: hf download ORG/NAME FILE)`. After the fix round this reason also covers a cache
  root that cannot be resolved (a `~` that cannot be expanded, a NUL in the variable, a root that is a
  file) and a name too long for the file system: until a repository directory is found, every failure
  is "not cached";
- `refs/main` is missing or unusable, or the snapshot it names lacks the file: `S: the local Hugging
  Face cache has no FILE at revision main of ORG/NAME (fetch it yourself: hf download ORG/NAME FILE)`.

The reasons carry the operator's own reference and no path of the machine. A value that holds `://`
is still refused first, with the reason it had.

**A value that begins with `hf:` is always a hub reference.** Surrounding whitespace is stripped for
such a value and for no other. A plain file that is literally named `hf:model.bin` (or `hf:o/n`), which
worked before, is now malformed; a capital `HF:` stays a plain path. No archive step follows from this
(nothing stored changes), so `UPDATING_ARCHIVE.md` has no entry; the README says it.

**Path safety.** Each of ORG, NAME and each part of FILE must be non-empty and must not be `.` or `..`
or hold a backslash or any control character (Unicode category `Cc`, which includes NUL, newline, tab
and DEL), so a reason can never hold a raw line break. `--` in ORG or in NAME is malformed too, since
the folder name `models--ORG--NAME` would make `hf:a/b--c/m.bin` an alias of another repository's
directory; `--` in FILE stays allowed. The commit read from `refs/main` is untrusted text and must be
one path component (checked by `_commit` itself, and a test calls it directly). The repository directory, followed through symlinks, must lie inside the cache root, and
the file, followed through symlinks, inside that repository's `blobs/` or `snapshots/`. Nothing
raises: an unreadable directory, a `refs/main` that is a directory, undecodable bytes, a symlink loop
and a `~` that cannot be expanded all end as "not a usable model" with a reason. A reference that
fails comes back from `model_path` as its own text, and `model_reasons` never asks the file system
about that text, so a directory named `hf:org/repo/m.bin` in the working directory is not accepted
(a test).

**The record.** `hub_cache.locate` returns the snapshot path itself, the symlink, without following
it. `model.name` therefore stays the file's own name, and the `.sidecars.json` row, the driver's
"made otherwise" comparison and the key `audio.py` keeps for its check store no cache path and no
commit. `model_sha256` is computed through the link, so it is the digest of the real content.

**`diag`** says, without printing a path: `FILE (N bytes, Hugging Face cache)`, `FILE (not in the
Hugging Face cache)`, or `not a hf:ORG/NAME/FILE reference` for the speech model, and `on` or `model
not found` for the VAD model. A value that holds `://` is answered first, for the speech model with
`a speech model is a local file, never a URL`, the same text `model_reasons` gives; the first build
answered `not a hf:ORG/NAME/FILE reference` there (review finding F6, below). For the VAD model the
same value still shows `model not found`, which is not `model_reasons`' wording: left as it is.

**The hub library's own rules**, read in the installed `huggingface_hub` 2.4.0 (the uv cache of the
build machine, `constants.py` and `file_download.py`): `refs/<revision>` holds the commit,
`snapshots/<commit>/` holds the files, `models--ORG--NAME` is the repository directory, and the order
of the environment variables is the one above. The library also applies `expandvars` to `HF_HOME`
and `HF_HUB_CACHE`; this module applies `expanduser` only. A variable holding `$SCRATCH/hub` is
therefore expanded by the library and read literally here, and the operator who sets it that way
sees "not in the local Hugging Face cache" from the pipeline while `hf download` works.

The deviations are listed in `cache_root`'s docstring since the fix round: a value is stripped and an
empty or blank one counts as unset (the library would take "" as a working-directory path); `$VAR` is
not expanded; `refs/main` is stripped; a missing `refs/main` is a failure, where the library would look
for a literal `snapshots/main` folder (the first review's reading of `try_to_load_from_cache`; the
re-check did not re-read it); and no other snapshot is ever tried.

**Tests.** `tests/test_speech_hub_cache.py` holds 69 tests (`pytest --collect-only` on the file, run by
the documentation writer). `tests/test_speech.py`: the opt-in `asr` test now resolves its model through
`model_path`, so an `hf:` value and `~` both go through the pipeline's own lookup. The five files
`test_speech.py`, `test_speech_hub_cache.py`, `test_settings.py`, `test_cli.py` and `test_diag.py`
together: 373 passed, 1 skipped (the opt-in test), as the builder's fix report says, the re-check
found, and the documentation writer re-ran. The `--asr-model` help in `cli.py` gains one clause and its
metavar is `PATH|hf:ORG/NAME/FILE`; the option help and the skip text of the opt-in test in
`tests/conftest.py` and `tests/test_speech.py`, and the `make help` line, name `hf:ORG/NAME/FILE` too.

**A suite-level guard.** `tests/conftest.py` has an autouse fixture, `_hub_cache_is_empty`, that sets
`HF_HUB_CACHE` (the first variable in the order) to an empty temporary directory for every test, so no
test reads the developer's real Hugging Face cache; a test that wants a cache sets its own. A test
checks that the guard holds. It is a guard on the suite, not a design: settings still carry no
environment, and `hf:` values are resolved from `os.environ` at the moment of use. Whether settings
should carry one is a design question nobody has answered.

`make test` after the fix round, run by the main session: `5936 passed, 31 skipped, 4 xfailed`.

## What was not checked

- **No real `hf download` was run in this environment.** The network refused the hub's storage host
  on 25 November 2026; the main session ran `hf download --help` at version 2.4.0, and that was all.
  The cache layout in the tests is therefore built from the library's source (above), not from a
  cache a real download made.
- **Nobody ran it on the owner's Mac.** Whether `hf download ggerganov/whisper.cpp
  ggml-large-v3-turbo.bin` puts the file where `hf:ggerganov/whisper.cpp/ggml-large-v3-turbo.bin`
  finds it there is the first thing to try.
- The real-engine test (`make test-asr`) was not run with an `hf:` value; the Makefile passes
  `ASR_MODEL` through unchanged.
- Windows (backslash paths, `expandvars`) was not tested.
- A cache that another process fills while a run is going: `audio.py` keeps its check under the raw
  setting text, so a failed check of an `hf:` value stays failed until the next run. Not tested.
- The review's own gaps: a cache root or repository the user may not read (`chmod 000`) was not
  produced, since the suite and the probes ran as root; the builder says it takes the same path as an
  over-long name, which the re-check confirmed. A `refs/main` that is a FIFO or a device (`open()` would
  block) was not run. The claim that `hf download --help` was run at 2.4.0 rests on the 2.4.0 dist-info
  in the uv cache being consistent with it.

## What the review found

Two rounds, each by an independent agent that did not write the code, against the working copy
(nothing of this wave is committed). The builder fixed the first round's findings test-first; the second
round re-checked them. The labels F1 to F9 and R1 to R6 are the rounds' own. The builder saw eight of
the new tests fail before the fix; the F3 test was already green, as a test of existing behaviour.

**First round (F1 to F9).**

- **F1, a failure before the repository was found was reported as a missing file.** An unresolvable
  root, a NUL in `HF_HUB_CACHE` or a 5000-character NAME came back as "has no FILE at revision main".
  `locate` now has two stages: every failure before a repository directory is found is "not cached",
  and only a failure after it is "no FILE at revision main". Fixed, with a test. The `chmod 000` case is
  not run (the suite runs as root).
- **F2, two kinds of value were accepted that should not be.** `hf:a/b--c/m.bin` aliased the directory
  `models--a--b--c`, and a newline or other control character in a part reached the reason string.
  Both are malformed now (see Path safety). The hub's full repo-id charset was not applied, to keep the
  feature narrow. Fixed, with tests.
- **F3, the check of the commit was untested.** A mutation that replaced the last line of `_commit` by
  `return text` passed the suite. A test now calls `_commit` directly with `../x`, `a/b`, `a\b`, `..`,
  `.`, an empty text, a NUL and a space. The re-check re-ran the mutation: 6 failed, 63 passed at that
  count. Fixed (a test only).
- **F4, the differences from the hub library were not written down.** Recorded in `cache_root`'s
  docstring and in this page ("The hub library's own rules"). Fixed.
- **F5, the suite could read the developer's real cache.** Fixed by the autouse fixture above.
- **F6, `diag` and `model_reasons` disagreed about `hf://...`.** `diag` said "not a hf:ORG/NAME/FILE
  reference", `model_reasons` said a speech model is never a URL. `diag` now gives the second. The
  VAD line still differs (above). Fixed for the speech model, with a test.
- **F7, the help did not name the new form everywhere.** The metavar of `--asr-model`, the option help
  and the skip text in the tests now name it. Fixed; the opt-in test's skip text and the `make help` line
  were missed in this round and are R5.
- **F8, a value that begins with `hf:` is always a hub reference.** Intended, no code change; recorded
  above and in the README.
- **F9, the README paragraph.** The README's `hf:` passage and feature 42's were written before the
  fix round; brought up to date with this page.

**Second round (R1 to R6).**

- **R1, the test counts were the pre-fix figures** (53 and 357). Corrected above from a fresh count.
- **R2, the page did not record the fix round.** The path-safety list, the `diag` wording, the wider
  meaning of "not cached", the library deviations, the `hf:`-prefix rule, the metavar and the autouse
  fixture are written above now. No `UPDATING_ARCHIVE.md` step: nothing stored changes.
- **R3, the sentence about `model_path` was false for two modules.** `audio.py` and `diag/machine.py` do
  not call it. Rewritten under "The value". The re-check suggested, as the owner's call, that `diag`
  go through `model_path` or a helper in `base.py` so that its `hf:` and `://` handling cannot drift
  again; not done (`src/` is not this change's).
- **R4, open limit, left alone.** `_part_ok` rejects category `Cc` only. A line or paragraph separator
  (U+2028, `Zl`), a bidi override (U+202E, `Cf`) and a zero-width character (U+200B) are accepted and
  reach a reason string verbatim: a viewer that honours U+2028 can split one reason in two, and U+202E
  can reorder how it reads. Nothing raises and nothing leaves the cache. The re-check's option is to
  reject `Cc`, `Cf`, `Zl` and `Zp`, or to apply the hub's repo-id charset to ORG and NAME.
- **R5, fixed by the main session.** The skip text of the opt-in `asr` test and the `make help` line now
  name `hf:ORG/NAME/FILE`.
- **R6, open limit, left alone.** A `models--ORG--NAME` directory that is a symlink out of the cache
  root is refused with the "not in the local Hugging Face cache" reason, which tells someone who linked
  the repository to another disk to download it again. The refusal itself holds (a test pins it); the
  wording is misleading for that reader. See question 3.

## The first run on the owner's machine (25 November 2026)

The owner ran `hf download` for both files and then
`make test-asr ASR_MODEL=hf:ggerganov/whisper.cpp/ggml-large-v3-turbo.bin` on his Mac, on main after
this wave was merged. Two things came of it.

- **The cache layout is confirmed for one real download.** `hf download` printed
  `~/.cache/huggingface/hub/models--ggerganov--whisper.cpp/snapshots/<40 hex>/ggml-large-v3-turbo.bin`,
  and the same form for the voice-activity model: the layout this wave took from the library's source.
- **The opt-in check skipped all the same**, with "no model file for hf:…". The cause was F5's own fix:
  the autouse fixture `_hub_cache_is_empty` points `HF_HUB_CACHE` at an empty directory for every
  test, the opt-in `asr` test included, so the one test whose job is to use the real model could
  never find it. Neither review caught it, because neither could run the real-engine test with an
  `hf:` value (named under *What was not checked*). The fixture now leaves a test marked `asr`
  alone. The main session rebuilt the owner's situation with a hand-made cache under a scratch
  `HOME` and saw the skip reason change from "no model file for hf:…" to "whisper-cli is not
  installed", which is true of that machine; it could not run the engine itself. `convert` was never
  affected: the fixture exists only in the test suite.

## What it deliberately left alone

- **Nothing is downloaded, ever.** The rule "the pipeline never downloads a model" holds for this
  form too. There is no `huggingface_hub` import and no new dependency; the operator fetches the file
  with `hf download` himself.
- **No fallback to another snapshot.** If `refs/main` is missing, or the snapshot it names lacks the
  file, that is a failure with its own reason, even when an older snapshot holds the file (a test). A
  fallback to "the only snapshot that holds FILE" was considered and not built: it would pick a
  model by guesswork. Whether it is wanted is the owner's question (below).
- **No revision syntax.** There is no `hf:ORG/NAME@REV/FILE` and no commit in the config. The config
  never holds a snapshot id; revision `main` of the local cache is the only one there is.
- **Only the two speech settings.** `search.word_forms`, `search.synonyms` and every other path
  setting still take a path only.
- **No new field in the transcript record.** The commit that `refs/main` named is not recorded, since
  that would change the schema. A changed model shows as a different `model_sha256`.
- **Plain paths, `~`, and the `://` refusal** are unchanged, as are `whisper_cpp.py`,
  `convert/driver.py`, `convert/audio.py` and `settings.py`.
- **`expandvars`** on the cache variables, which the hub library applies, was not copied.
- **Characters beyond `Cc`** (R4) and **the wording for a symlinked repository directory** (R6) are as
  described above.
- **The hub library's full repo-id charset** was not applied (F2); **`diag`'s VAD line** keeps its own
  wording for `://`.

## Questions for the owner

1. Should the commit that `refs/main` named be recorded in the transcript's row? It would be a new
   field and a schema change; today the row keeps the file name and the model's digest.
2. Should a missing `refs/main`, or a snapshot without the file, fall back to the one snapshot that
   holds it? Not built (see above).
3. A repository directory that is itself a symlink leading outside the cache root is refused, with the
   reason "not in the local Hugging Face cache", so someone who links `models--*` to another disk is
   told to download it again. Relax it to "inside the repository directory's own `blobs/` or
   `snapshots/`"? The file check already works that way: dropping the repository-in-root check would
   still keep a file inside the linked repository. If the refusal stays, should its reason differ from
   "not in the cache"?
