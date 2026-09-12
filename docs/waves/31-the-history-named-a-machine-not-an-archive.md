# The history named a machine, not an archive

Wave 31: `conversion_history.json` is retired; its unique fields move to the
per-folder manifest. Part of the development log split described in
[`docs/waves/README.md`](README.md).

---

`conversion_history.json` recorded absolute paths, so moving the archive
silently invalidated every record in it. `SourceRef`'s own docstring said
outright that a source reference is "a filename inside the email folder, never
an absolute path — the mailbox has to stay movable"; one file quietly opted out.
The structural root of the problem was not the absolute path: the history was
written once at the archive root and rebuilt from scratch on every run, so it
described only the latest one. Meanwhile `.sidecars.json` was already a
per-folder, merged, append-safe record of exactly the same event, holding the
extractor and the OCR flag, keyed by a filename relative by construction.
[Decision #4](../DECISIONS.md) had recommended retirement since the manifest
existed; the owner accepted that recommendation and asked to close the tracker.

The two uniquely valuable fields the history held — `page_count` and
`error_message` — were not in the manifest. They are now.

## What changed

- **`SidecarRecord` gains three fields:** `status` (`converted` | `skipped` |
  `failed`, or `""` on an older record), `error_message: str = ""`, and
  `page_count: int | None`. All have defaults so existing manifests are valid
  without migration. `MANIFEST_VERSION` is not bumped.

- **Failed attempts are now recorded** under the intended sidecar name.
  `written_sidecars()` is the classifier: a `"failed"` row is not a claim, and
  the sidecar file must also exist before a row counts as a successful
  conversion. `read_manifest` stays raw — `stats` needs to see failures.

- **`save_history` / legacy migration / `ConversionRecord.from_dict` /
  `schema_version`** removed from `storage.py`. The write path that produced
  `conversion_history.json` is gone.

- **`ArchiveStorage.load_history`** reconstructs the same picture from
  attachments + manifests. `relative_to_root` makes every path archive-relative,
  so a planted leftover history file cannot inject stale absolute paths —
  discovery ignores `conversion_history.json` and the manifest is the authority.

- **Both names stay in `PIPELINE_OUTPUT_NAMES`** (`conversion_history.json`,
  `pdf_conversion_history.json`) so a leftover file in an existing archive is
  not treated as an attachment to convert.

- **`stats` now walks the archive** (same discovery as `convert`) rather than
  reading one file. The trade is explicit: more honest about the current archive
  state, O(n) rather than O(1) on a large volume.

- **`--only` no longer claims it will poison `stats`.** The flag's help text had
  warned that running with `--only` would leave `stats` unable to see the
  omitted types; since `stats` now walks, the warning no longer applies.

- Hermetic suite: **1646 passed, 20 skipped** (parent measured before this
  write).

## What it deliberately left alone

- **Leftover files are not deleted.** Existing `conversion_history.json` and
  `pdf_conversion_history.json` files in an archive are ignored by the new code
  and left on disk — the owner's data is not destroyed on upgrade. If the
  leftover is unwanted it can be removed by hand.

- **In-memory `ConversionHistory`** is retained for the single-run summary
  printed to the terminal on completion. It is never written to disk.

- **`MANIFEST_VERSION` not bumped.** The new fields default to `""` / `None`,
  so every manifest written by an earlier version of the code is still valid.

- **No mailbox pointed at; no network; no model calls.** The test suite uses
  synthetic fixtures throughout.

- **`docs/AUDIT-2026-08-22.md`** is not rewritten. It is a dated snapshot; its
  present tense describes audit-day state.

- **§7.4** ([not-audited areas](../AUDIT-2026-08-22.md#74-not-audited--treat-as-unknown-not-clean))
  remains the audit-spine item before the local-only gate is treated as proven.
  It is not the next product slice.

- **`stats` now costs a walk** of the archive rather than reading one file. This
  is a deliberate trade: the old reading was instant but could be stale or
  absent; the walk is honest. Recorded here because a future reader should not
  treat this as an accidental performance regression.

- **Feature 29 rename / 14b** is not this wave.

- **Feature 35 (remote models)** is held — it amends a hard rule and is the
  owner's call.

- **DECISIONS #8** (fold `threads --absence` into `query --unanswered`) is the
  next product slice and is not this wave.
