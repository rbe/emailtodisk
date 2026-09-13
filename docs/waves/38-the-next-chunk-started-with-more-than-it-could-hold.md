# The next chunk started with more than it could hold

Wave 38: §7.4's `chunking.py` overlap. A flush seeded the previous tail into
the next chunk and then appended without measuring the two together.
`_enforce_budget` split the overflow afterwards; packing now drops the
overlap when it will not fit. Part of the development log split described in
[`docs/waves/README.md`](README.md).

---

The 22 August audit left `chunking.py` as unknown, not clean
([§7.4](../AUDIT-2026-08-22.md#74-not-audited--treat-as-unknown-not-clean)):
the filed "overlap can exceed the budget by up to `overlap_chars`" was still
unsettled. It lived on the suspected list because the overflow was ~512
characters against a 26k budget and had not been observed on a real run. The
public contract was already held: `_enforce_budget` is a post-condition, and
the suite already asserted that no returned chunk exceeds the budget. That is
a backstop. It is not a packing rule.

After a flush, the loop seeded `_tail_overlap` as the start of the next chunk
and then appended the next segment. A near-budget segment plus that overlap
is larger than the budget. `_enforce_budget` then split the assembled prompt,
which can cut through the overlap rather than keep the previous tail as a
prefix. The previous chunk already holds that tail.

This wave does not rewrite the audit snapshot.

## What changed

Packing re-checks after it seeds. If overlap plus the next segment will not
fit, the overlap is dropped and the segment starts a chunk alone. A
straddling fact is in the previous chunk's tail — the miss overlap exists to
prevent — rather than in an over-long prompt the runtime would truncate.

The backstop stays. A test disables `_enforce_budget` and still requires
every packed chunk to fit, so the known path cannot hide behind the split.
The existing property tests (every rotation, several overlaps) still hold.

The suspected item moves to Cleared. No numbered bug: it was filed as
unproven, and the public API was already inside budget.

## What it deliberately left alone

- **Overlap when it fits.** A small next segment still starts with the
  previous tail. The existing repeat-the-tail test is untouched.

- **`_enforce_budget`.** Still the post-condition for an oversized fence, a
  hard-wrapped word, a join that overflowed some other way.

- **Default overlap (128 tokens).** Unchanged. This is a packing rule, not a
  setting.

- **The rest of [§7.4](../AUDIT-2026-08-22.md#74-not-audited--treat-as-unknown-not-clean):**
  `translator.py` (idempotency, translation-of-a-translation, pointing at its
  own output), OCR provenance, `.sidecars.json` merge under concurrency,
  macOS case-folding / NFC-NFD.

- **[Feature 35](../features/35-remote-models-on-explicit-request.md)** stays
  held. 14b / [feature 29](../features/29-naming-what-this-became.md) stay last.

- **[`docs/AUDIT-2026-08-22.md`](../AUDIT-2026-08-22.md)** stays a snapshot.

There is no queued next product slice. Remaining unbuilt product is 14b, then
[feature 29](../features/29-naming-what-this-became.md) (last). Feature 35 is
held. Remaining §7.4 items are `translator.py` and OCR/sidecars/NFC-NFD.
