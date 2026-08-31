# The repair paths were the destructive ones

Phase 0 of the [22 August 2026 audit](../AUDIT-2026-08-22.md): stop following the
documentation from losing data. Part of the development log split described in
[`docs/waves/README.md`](README.md).

---

The audit's Pattern 4 was that four *repair* mechanisms were net-negative, and
in each case the docs prescribed the operation that did the damage. This wave
closes those paths, plus the three other Critical findings that destroy evidence
without being framed as repairs. Nothing here costs a model call.

| id | the repair, or the silent loss | what it does now |
|---|---|---|
| EXT-1, L11, L12, EXT-2 | `convert --force` | refuses to write a sidecar onto a name acquisition recorded as an input; `is_generated_markdown` consults that record before any filename rule |
| A1-chat | `import-chat --refresh` | refuses when the incoming export's fingerprint disagrees with the units it would overwrite. An empty field is reconstructed from the stored bodies ([wave 21](21-the-archive-could-not-prove-it-was-itself.md)); reconstruction failure or a different conversation still refuses |
| A3, A7, C2 | `control --stop`, then "re-run" | the timeline is topped up from every `analysis.json` on disk before it is rewritten, so a partial run cannot prune months it never reached; honouring a stop consumes the control file |
| ACQ-2 | re-export / identity | identity and `content_digest` are taken from the same body chooser as `message_body.txt`, so two HTML mailings with a shared plain placeholder no longer share a folder |
| EXT-4, L13 | HTML-only fallback | a skip region closed by anything other than its own end tag is recovered; escaped markup is not re-parsed as tags |
| ACQ-1 | adding a second account | refused before any IMAP connect when mail already lives at the single-stream root. No silent migration |

`make testdata` writes the synthetic mailbox to `.bench/mailbox/` so a wipe cannot
take prompt-benchmark records with it. `make test` / `make test-ocr` /
`make test-model` / `make test-relations` are the suite entry points.

## Deliberately left alone

The rest of the audit. Phase 1 (an end-to-end test per source kind, a chat
fixture generator) and Phase 2 (read the chat `participants` the importer
already writes, stop keying `relations.json` on a position) were left for later,
in that order. I1, B1 and C1 are not data-loss paths and were not part of this
pass. The package-layout pass is [wave 22](22-packages-at-the-top.md); Phase 1
seams are [wave 23](23-the-suite-could-not-see-a-seam.md). Phase 2 (L1/I7, I1)
landed as [wave 24](24-the-export-already-knew-who-spoke.md); L5 and I4/I5/I6 as
[wave 26](26-a-task-is-not-an-obligation.md).

Wave 20's `--refresh` refused a pre-fingerprint archive outright. That was the
safety. Wave 21 relaxes it: empty fingerprints may be reconstructed from stored
bodies, and `import-chat --backfill-fingerprints` stamps them in bulk.

No existing archive is migrated, re-exported or re-analysed by this wave.
Derived artifacts (`MASTER_TIMELINE.md`, `timeline/`, `.index.sqlite3`) remain
rebuildable with `render` and `index`.
