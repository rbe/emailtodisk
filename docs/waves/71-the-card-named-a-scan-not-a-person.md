# The card named a scan, not a person

Wave 71: a queue card that is scrambled OCR goes on a redo list; convert
and summarise run on that folder only. Part of the development log split
described in [`docs/waves/README.md`](README.md).

---

The people queue files every unresolved mention string as if it named a
person. A scan whose OCR produced garbage still becomes a card. There
was no place to put that folder so convert and summarise could be run
again without walking the archive.

## What changed

- **`reanalyze.json`** at the archive root is a user-authored list of
  unit paths, next to `people.json` and `queries.json`. Absolute paths
  and `..` are refused.
- **`convert --unit` / `summarize --unit`** already named the
  restriction. The Redo screen is that restriction with buttons:
  Re-analyze on a queue card or an open unit appends the folder; Convert
  and Summarize call the same code as those flags with `--force` on that
  path alone.
- **`corpus serve`** now passes `PipelineSettings` into dispatch so those
  buttons can run. Without settings (the unit tests' default) convert
  and summarise return 503 rather than walking the archive.
- **`query --offset`** pages the CLI the same way the query screen pages.

## What it deliberately left alone

- **`--unit` is still a restriction, not a fifth staleness axis.** The
  buttons force the named folder; they do not change what counts as
  stale for a later whole-archive run.
- **Convert and summarise stay separate.** A junk sidecar and a junk
  analysis are different repairs. The list is not drained by a
  successful run; Remove is explicit.
- **The index is not rebuilt after Summarize.** Rebuild index is a
  button on Redo, the same `POST /api/index` the queue already had.
- **Loopback bind, Host gate, no request log** are unchanged. Serve
  still does not open a non-loopback socket.
- **Tests do not call a live model.** Summarize is asserted by
  monkeypatching the processing loop; convert uses a `.txt` sidecar.

