# The caveat stopped at the event

Wave 33: `_grade_caveat` now captions action items and document participants,
not just events. Part of the development log split described in
[`docs/waves/README.md`](README.md).

---

Wave 30 left a gap on purpose. The filter `shown()` already used `grade_for`
to decide whether a near-miss record is visible; `_grade_caveat` had just learned
to read `verification_reason` so a verbatim low-confidence quote would not be
called paraphrased. But `format_action_item` still tested `if not item.verified`
to generate its caveat, and the document-participant marker built its string the
same way. A near-miss action item could pass the `shown()` gate and be captioned
"⚠️ unverified" — both true in the narrow sense and wrong in the important one.
The two remaining call sites had the same shape the events had before wave 30's
A1/A2 pass.

## What changed

- `format_action_item` takes `near_miss_threshold` (default
  `DEFAULT_NEAR_MISS_THRESHOLD`) and calls `_grade_caveat` instead of
  `if not item.verified`. `render_email_summary` passes the same cut into
  `format_action_item` that `shown()` used, so the show/hide filter and the
  caption now read from the same threshold.
- `_document_participant_marker` is extracted as a separate helper. Document
  participants still get `_(named in the text)_`; the grade is a separate
  `_grade_caveat` suffix appended after it — empty when verified. Header
  participants still carry no marker.
- User-visible change for an unverified document participant shown with
  `--include-unverified`: was `_(named in the text, unverified)_`, now
  `_(named in the text)_ — ⚠️ unverified`. Near-miss: `_(named in the text)_
  — ⚠️ paraphrased, not found verbatim` (or `— ⚠️ low confidence` when
  `verification_reason == "confidence"`).
- Four new or updated hermetic tests in `tests/test_analysis_render.py`:
  `test_a_near_miss_action_item_is_not_captioned_unverified`,
  `test_the_threshold_that_shows_an_action_item_also_captions_it`,
  `test_a_near_miss_participant_is_not_captioned_unverified`,
  `test_an_unquotable_participant_is_hidden_like_any_other_unsupported_record`
  (updated to assert the new caption shape).

## What it deliberately left alone

- **`grade_for` is unchanged.** The grading logic was correct in wave 30; only
  the two call sites that bypassed it were wrong.
- **No schema, prompt, or `prompt_id` change.** No stored analysis is stale.
  No `bench-a-change` run was needed or made.
- **`ActionItem` and `Participant` still have no `confidence` field.**
  `verify.py` still does not apply `min_confidence` to them (bug 30 closed by
  decision for action items). The renderer still reads `verification_reason`,
  so a constructed record with reason `"confidence"` is captioned correctly;
  this wave did not add confidence to the schema.
- **Participants still stay out of `VerificationSummary`.** The provenance tally
  in `report.py` (`named in the text, quote verified` is a label, not a
  per-record caveat) is unchanged.
- **Action items still do not appear on the timeline.** Events only.
- **Offsets on [feature 03](../features/03-graded-verification-outcome.md) are
  still unshipped.** The open question about mapping normalised offsets back to
  the original file is still open.
- **[Feature 35](../features/35-remote-models-on-explicit-request.md) is held.**
  It amends a hard rule; the owner's call.
- **[Feature 29](../features/29-naming-what-this-became.md) / 14b rename pass**
  is not this wave; it waits on the write-path migration.
- **[§7.4](../AUDIT-2026-08-22.md#74-not-audited--treat-as-unknown-not-clean)
  remains the audit-spine item** before the local-only gate is treated as proven.
  It is not the next product slice.
- **[Feature 22](../features/22-off-channel-resolution.md) (off-channel notes)
  stays unbuilt.** An obligation settled off-channel is still listed as
  unanswered, and nothing can tell the tool otherwise.
- **No mailbox, no network, no re-summarise.** Caveats are presentation; a
  re-render is enough.
- **Next product slice is [feature 24](../features/24-explain-artifacts-per-message.md)**
  — `EXPLAIN.md` beside the unit.
