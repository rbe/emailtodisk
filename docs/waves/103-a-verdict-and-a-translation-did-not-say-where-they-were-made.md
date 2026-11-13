# A verdict and a translation did not say where they were made

Wave 103: module 2 of the owner's 9 November queue. Relation verdicts and translations record
where the model that made them ran, and `report` counts them. [Bug 94](../bugs/llm.md) and the
2 November review's [N8](../AUDIT-2026-11-02.md#n8) close. Part of the development log split
described in [`docs/waves/README.md`](README.md).

---

`CLAUDE.md` promises that the archive can always answer which of its contents left the machine.
For analyses it could: `create_provider` stamps every provider with `inference_provider`,
`inference_host` and `inference_local`, and `summarize` copies them into each `analysis.json`
(schema 6). But `--remote` also opens the gate for `relate`, which sends two records' quotes to the
model, and for `translate`, which sends a whole document. Neither wrote an `analysis.json`, and
neither of their own records said where the model ran. After a `relate --remote openai`,
`relations.json` held verdicts whose quotes had been to a hosted API, and nothing in the archive
said so. On 8 November the owner chose to record it rather than narrow the promise's wording.

## What changed

- **Relation verdicts.** `Verdict` gains `inference_provider`, `inference_host` and
  `inference_local`, copied from the provider `adjudicate` was handed, and every `relations.json`
  row writes them. Only a real boolean counts as a locality; a row written before reads as `null`,
  unrecorded, and a rewrite keeps it so. A provider built without `create_provider`'s stamp records
  nothing rather than a guess. `FILE_VERSION` did not move: `read_verdicts` reads by key.
- **Translations.** The front-matter block gains `inference_provider:`, `inference_host:` and
  `inference_local: true|false` lines, written only when known. `generated_by` stays the first
  line, so `parse_front_matter` still recognises every older file, and a file without the new
  lines reads as unrecorded. `write_translation` takes the provider as `llm=`; the host's
  `https://` round-trips because the parser splits on the first colon only.
- **`report`.** The Inference section adds a line each for relation verdicts and translations:
  how many on this machine, how many unrecorded, and `OFF THIS MACHINE ⚠️` with a count when any
  were not. `--json` carries the same under `provenance.inference.verdicts` and `.translations`.
  Verdicts are read from the archive root; translations are every Markdown file whose front
  matter says the translator wrote it.
- **The record.** Bug 94 is fixed; N8 closes on the 2 November banner. Feature 35's *What
  shipped* gains a dated note, `artifacts.md`'s `relations.json` and translation rows name the new
  fields, and `README.md` says verdicts and translations record where they were computed.

Pinned by `tests/test_remote_provenance_records.py`: a remote and a local verdict, a legacy row,
an unstamped provider, a remote translation, a legacy front matter, a host with colons, an
unreadable locality value, and the report's counts. `corpus report` ran on `.bench/mailbox`.

## What it deliberately left alone

- **The owner's 100 existing verdicts.** They keep their decisions and count as unrecorded. A
  decided pair is never re-asked, so the only way to learn where they were made is the owner's
  memory of the runs; nothing here guesses.
- **The index.** `units.inference_local` is still about analyses. A verdict's locality is in
  `relations.json` and in `report`, not in a query filter; nobody has asked a query to filter on
  it.
- **`--redo-changed-model`.** It still compares a model name, as feature 35 left it.
