# The import converted the archive it was adding to

Wave 79: `--process` on `import-*` converts and summarises only the
units this run wrote. Part of the development log split described in
[`docs/waves/README.md`](README.md).

---

`convert` and `summarize` without `--unit` walk every folder. They skip
completed sidecars and analyses, but they still visit the tree. After
`import-files` of one handbook, that walk was the cost of last year's
letters. `--unit` already named the restriction; import did not pass it.

## What changed

- **`--process`** on `import-imap`, `import-files`, `import-chat` and
  `import-url`. After a successful import, convert then summarize run
  with `only_units` set to the archive-relative paths this run wrote
  (and, for chat `--refresh`, the bodies it rewrote). Empty: both
  stages are skipped, not a full walk.
- **Importers return those paths.** IMAP records them relative to the
  archive root, not the stream tree, so `--unit` still resolves under
  `<account>/<folder>/`.
- **`--process` with `--dry-run`** is refused (nothing was written).
  **`--process` with `--backfill-fingerprints`** is refused (metadata
  only). LLM flags (`--remote`, `--model`) parse on the import commands
  because `--process` may call summarize.
- **`all` is unchanged.** After IMAP it still converts and summarises
  the whole tree, so an interrupted convert still finishes on the next
  `all`. Leftovers remain `convert` / `summarize` without `--process`.

## What it deliberately left alone

- **Auto-index.** `--process` prints `Next: index` and does not rebuild
  the derived database.
- **`--force` on convert/summarize** as a side effect of import. A
  re-downloaded message is converted only if it has no sidecar yet.
  Chat `--refresh` is the exception: summarize uses
  `--redo-changed-sources` so a rewritten body is re-analysed.
- **A new ingest command.** The four import commands already existed;
  the missing piece was chaining `--unit`.
