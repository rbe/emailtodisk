# The archive could not prove it was itself

Wave 21: the fingerprint backfill slice, completing the Phase 0 repairs started
in [wave 20](20-the-repair-paths-were-the-destructive-ones.md). Part of the
development log split described in [`docs/waves/README.md`](README.md).

---

Wave 20 closed four repair paths that were destroying data, and it did so by
making `import-chat --refresh` fail closed: an export would not overwrite a unit
unless that unit stated the conversation fingerprint and the incoming export
matched it. The failure mode was deliberate. The gap it created was not.

An archive imported before fingerprints existed held no `conversation_fingerprint`
field in any `unit_metadata.json`. Wave 20's safety said: no fingerprint, no
refresh. So the archive that most needed refreshing — the real one — was the one
that could not get it. It could not prove it was itself.

The fix is a metadata-only pass. Nothing in the analysis or the body moves.

## What it does

```bash
uv run email-pipeline import-chat --backfill-fingerprints [--dry-run]
```

`--backfill-fingerprints` walks the archive, finds every chat unit, and
reconstructs each conversation's opening fingerprint from what is already on
disk: the `message_body.txt` the original import wrote. It then writes
`conversation_fingerprint` into `unit_metadata.json` and — if that conversation
already has an entry in `chat_state.json` — into that entry too. It never creates
a new `chat_state.json` entry: a threshold-less row would let a later import pick
a different boundary.

`--dry-run` prints what it would write and exits without writing anything.

`--backfill-fingerprints` refuses to run alongside `--from` or `--refresh` —
they address different problems and do not compose.

### How the fingerprint is reconstructed

The same reconstruction the importer would do on a fresh import: read the body,
skip any `#` header lines and the context block, strip reply markers, treat a
`(system)` sender as an empty string, and collect the first eight
`(timestamp, sender, text)` triples from the remaining lines. Continuations —
lines with no timestamp, belonging to the message above — are joined to their
message first. The fingerprint is the SHA-256 digest of those eight triples.

Timestamps in `message_body.txt` are at minute precision. The fingerprint uses
the same (`%Y-%m-%dT%H:%M`) so a later export — WhatsApp and Telegram record
seconds the body drops — computes the same digest.

### What it refuses

Three situations cause the command to skip a conversation rather than write:

1. **Two units claim the same segment.** A name collision means the importer ran
   twice under different conditions. Writing either fingerprint would silently
   mask one of them.
2. **The opening cannot be reconstructed.** Missing segment 1, a gap in segment
   numbers before the conversation actually ends, or an unreadable body. A
   conversation that is simply *short* is not this case: fewer than eight
   messages is fingerprinted over everything it has, same as a fresh import.
3. **A stored fingerprint disagrees.** If a unit already has a
   `conversation_fingerprint` and the reconstruction does not match, the field
   is left alone. The backfill never replaces a non-empty value.

### What it permits

`--refresh` of a pre-fingerprint archive can now prove sameness from the bodies
without a prior backfill: if the reconstructed opening matches the incoming
export, the refresh proceeds and stamps the field. A different conversation
under the same folder name still refuses.

`--backfill-fingerprints` is the 962-at-once path — stamp every chat unit from
disk, no export in hand. Then a later `--refresh` of one conversation is the
classic fingerprint check, not a reconstruction.

## Deliberately left alone

**Analysis, bodies, and timelines** are untouched. This is a metadata-only pass,
and a metadata write does not raise the `--redo-changed-sources` flag.

**Phase 1 seams** waited on the package-layout pass and landed as
[wave 23](23-the-suite-could-not-see-a-seam.md). Product leftovers this wave
named, once modules had moved:

- L16: one end-to-end test per source kind (export/import/import-chat) running
  the full acquire → render path against a synthetic fixture.
- L3: a synthetic chat fixture generator and a synthetic directory generator for
  the `import` path, so those two source kinds join the test suite's deterministic
  coverage without reaching a real export.
- L2: stop hand-feeding chat participants in the people tests — the importer
  already writes `participants` to `unit_metadata.json`; the tests should read it.

**Phase 2** (L1/I7: read `unit_metadata.json["participants"]` for chat identity;
I1: store kind and quote beside the relation ordinal) landed as
[wave 24](24-the-export-already-knew-who-spoke.md).
`relations.json` stores kind and quote beside the ordinal; a mismatch is
refused rather than silently re-attached.

**Not next:** prompt work, a better tier-2 heuristic, the CLI rename pass (waiting
on DECISIONS.md rows 3/5), B1 (`budget` omits carried context). C1
(`interactive_menu` NameError) is phase 0 of the layout pass, not a product
slice. L5 and I4/I5/I6 landed as [wave 26](26-a-task-is-not-an-obligation.md).

No existing archive is re-exported, re-converted, or re-analysed by this wave.
Derived artifacts (`MASTER_TIMELINE.md`, `timeline/`, `.index.sqlite3`) are
unchanged and remain rebuildable with `render` and `index`.
