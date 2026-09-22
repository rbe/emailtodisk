# The page sat among the letters

Wave 83: `refile` files an already-imported unit as knowledge or
correspondence. Part of the development log split described in
[`docs/waves/README.md`](README.md).

---

`--knowledge` is an acquisition flag. A URL imported without it is a
letter: Query Documents lists it, `summarize` extracted obligations,
and importing the same page again says already imported. Wave 78 left
re-filing for later.

## What changed

- **`corpus refile UNIT --register knowledge`.** Writes `register` on
  `unit_metadata.json`, re-summarises that folder without a model so
  invented events go away, rebuilds the index.
- **`--register correspondence`.** Writes the flag, queues the unit on
  Redo, rebuilds the index. Does not call the model.
- **File as knowledge / File as correspondence** on the open unit. Same
  job as the command.

## What it deliberately left alone

- **A fourth UnitKind.** Register is still the job.
- **Calling the model from refile.** Correspondence that needs
  obligations goes to Redo / `summarize --unit --force`.
- **Bulk refile.** One unit, the one that was imported wrong.
