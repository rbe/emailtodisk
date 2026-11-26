# The blobs were not where the source said

Wave 144: an `hf:ORG/NAME/FILE` speech model is found when its snapshot file links into the blob
store the whole Hugging Face cache shares. Part of the development log split described in
[`docs/waves/README.md`](README.md).

---

[Wave 142](142-a-speech-model-can-be-named-by-repository-and-file.md) let `extraction.asr_model`
name a model by repository and file, and took the cache's layout from the source of
`huggingface_hub` 2.4.0, because the build environment's network refused the download itself. It
said so, under *What was not checked*. The layout it read keeps a repository's files in
`<cache>/models--ORG--NAME/blobs/`, and its path-safety rule accepted a snapshot file only when it
linked into that folder or the repository's `snapshots/`.

On 26 November 2026 the owner ran `hf download ggerganov/whisper.cpp ggml-large-v3-turbo.bin` on his
Mac and then the opt-in check with the `hf:` reference. It skipped. The skip line, which since the
commit before this one names the step that failed, read:

```
…/hub/models--ggerganov--whisper.cpp/snapshots/5359861c…/ggml-large-v3-turbo.bin is there, and links to
…/hub/blobs/5a/5a4b65b0…, outside the repository's folder
```

So the download had written the blob to `<cache>/blobs/<two hex>/<sha256>`, one store for the whole
cache, not to the repository's own `blobs/`. The safety rule refused a file the tool itself had
placed. `convert` would have refused it the same way, with the reason "the local Hugging Face cache
has no FILE at revision main of ORG/NAME", which was false: the file was there.

Wave 142's section on the owner's first run says the layout "is confirmed for one real download".
That held for the snapshot path, which is all that run's output showed, and not for where the blob
lies. This wave is the correction; the sentence there stays as written.

## What changed

- `hub_cache.locate` accepts a snapshot file whose target, followed through symlinks, lies in the
  repository's `blobs/`, the repository's `snapshots/`, or `<cache>/blobs/`. Anything else is still
  refused: another repository's folder, any other place inside the cache, and everything outside it.
- Two tests in `tests/test_speech_hub_cache.py`: the shared store resolves (seen failing first, with
  the owner's failure), and a link to another repository's blobs or out of the cache does not.
- The opt-in test's skip line names the failing step of the lookup with real paths (repository
  folder missing, folder linked out of the cache, `refs/main` missing, `refs/main` naming a snapshot
  without the file, target in no blobs folder). It is a developer's diagnosis on his own machine;
  the pipeline's reasons still print no path. That line is what found this.
- `make test` after the change, run by the main session: `5939 passed, 31 skipped, 4 xfailed`.

## What it deliberately left alone

- **The rule stays a list of three folders, not "anywhere inside the cache".** A snapshot file that
  links to another repository's data would make the name in the config say one model and the engine
  load another.
- **Which versions of the library write which layout** is not established. The shared store was seen
  once, written by the `hf` the owner ran through `uvx` on 26 November 2026; the per-repository
  `blobs/` comes from reading the 2.4.0 source. Both are accepted, so nobody needed to settle it.
- **The check has still not been seen to pass.** The main session rebuilt the owner's cache by hand,
  with the shared store, and saw the skip reason move on to "whisper-cli is not installed", true of
  that machine. A real transcription with an `hf:` model is the owner's next run.
  *Added 26 November 2026, later the same day:* the owner ran
  `make test-asr ASR_MODEL=hf:ggerganov/whisper.cpp/ggml-large-v3-turbo.bin` on his Mac with this
  change and reported `1 passed, 5973 deselected in 8.28s`. That is the first time the opt-in check
  has been seen to pass with an `hf:` model; it is his report, not a run of the main session.
- **Wave 142's two open limits** (invisible Unicode in a reference; a repository folder that is
  itself a link to another disk) are untouched.
