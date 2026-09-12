# The caveat could not see the cut or the reason

Wave 30: `near_miss_threshold` is now wired through the entire render path, and
the grade caveat reads `verification_reason` before labelling a record. A
verbatim quote rejected for low confidence no longer carries "paraphrased". Part
of the development log split described in [`docs/waves/README.md`](README.md).

---

Three findings from the 22 August audit shared one presentation seam: the render
path accepted the threshold and the reason, then ignored them.

**A1.** Every renderer accepted `near_miss_threshold`. No caller on the pipeline
render path supplied it. `_write_rendered` took only `include_unverified` and
called `render_email_summary` without the cut, so `DEFAULT_NEAR_MISS_THRESHOLD`
(0.8) always won. `write_timeline` already had the parameter for the show/hide
filter; `process_mailbox_timeline` and `render_mailbox` never passed the setting
in. Rendering the same archive at 0.9 and at 0.1 produced byte-identical output.

**A2.** The same missing wire reached `format_event` inside the timeline.
`render_email_summary` now passes `near_miss_threshold`; `render_timeline_document`,
`_timeline_entry`, and `render_master_timeline` forward it; `write_timeline`
resolves `None` to `DEFAULT_NEAR_MISS_THRESHOLD` once and passes that `cut` to
both `build_shards` and `render_shard`. A record shown because its overlap meets
a lowered threshold is now captioned as a near-miss, not labelled `"unverified"`
at 0.8.

**A8.** The grade caveat in `_grade_caveat` (`render.py`) used `grade_for` for
the bucket but did not read `verification_reason`. A verbatim quote that
`verify.py` accepted was later rejected by the confidence gate — the overlap
score is high, but the match confidence is low — and stored with
`verification_reason = "confidence"`. `_grade_caveat` saw `NEAR_MISS` and emitted
`"— ⚠️ paraphrased, not found verbatim"`, which is a false statement about a
verbatim quote. After this wave:

- `NEAR_MISS` + `verification_reason == "confidence"` → `" — ⚠️ low confidence"` (must not say paraphrased)
- `NEAR_MISS` + any other reason (typically `"quote"`) → `" — ⚠️ paraphrased, not found verbatim"` (unchanged)
- `UNSUPPORTED` → `" — ⚠️ unverified"` (unchanged)

The constant `LOW_CONFIDENCE_REASON = "confidence"` lives in `render.py`. The
schema was left alone.

`grade_for` is unchanged. No prompt or schema edit was made, so no stored
analysis is stale and no `bench-a-change` run was needed or made.

This wave does not rewrite the audit snapshot.

## What changed

- `pipeline.py` `_write_rendered` now *requires* `near_miss_threshold` and
  passes it to `render_email_summary`. `_analyze_one`,
  `process_mailbox_timeline` (`write_timeline`), and `render_mailbox` all pass
  `settings.analysis.near_miss_threshold`.
- `render_email_summary` accepts and forwards `near_miss_threshold` to
  `format_event` and into the timeline path.
- `render_timeline_document` / `_timeline_entry` take `near_miss_threshold`;
  `render_master_timeline` forwards it; `write_timeline` resolves `None` to
  `DEFAULT_NEAR_MISS_THRESHOLD` once, then passes the resolved `cut` to both
  `build_shards` and `render_shard`.
- `_grade_caveat` in `render.py` reads `verification_reason`: `NEAR_MISS` +
  `LOW_CONFIDENCE_REASON` → `" — ⚠️ low confidence"`; other `NEAR_MISS` →
  `" — ⚠️ paraphrased, not found verbatim"`; `UNSUPPORTED` → `" — ⚠️
  unverified"`.
- `LOW_CONFIDENCE_REASON = "confidence"` constant added to `render.py`.
- Four new hermetic tests in `tests/` cover the closures:
  `test_a_verbatim_quote_rejected_for_low_confidence_is_not_called_paraphrased`,
  `test_the_threshold_that_shows_a_record_also_captions_it`,
  `test_render_mailbox_renders_at_the_configured_near_miss_threshold`,
  `test_a_shard_is_captioned_at_the_cut_that_selected_its_entries`.

## What it deliberately left alone

- **[`docs/AUDIT-2026-08-22.md`](../AUDIT-2026-08-22.md)** stays a snapshot;
  its findings are not rewritten to reflect these closures.
- `grade_for` is unchanged — the grading logic was correct; only the wiring to
  the render path and the caveat's use of `verification_reason` were missing.
- `format_action_item` still emits a flat `"⚠️ unverified"` for `not
  item.verified`. The graded filter can *show* a near-miss action item and
  this caption still calls it unverified. Graded caveats on action items are
  not this wave. The participant marker has the same shape: `shown()` uses
  `grade_for`, the marker uses `verified` alone.
- A8's caption only appears on archives verified with `min_confidence` raised.
  The default is 0.0, so `verify_analysis` never writes
  `verification_reason="confidence"` on a default-configured run. `reverify`
  still does not re-render: a threshold change is still one `render`.
- No prompt or schema was changed. `prompt_id` does not move. No stored analysis
  is stale; no `bench-a-change` was needed and none was run.
- No mailbox is pointed at. No network. No re-summarise.
- No new CLI flag for the threshold — `analysis.near_miss_threshold` already
  exists in settings and config; the gap was the render path ignoring it.
- The unaudited areas in the audit's
  [§7.4](../AUDIT-2026-08-22.md#74-not-audited--treat-as-unknown-not-clean) are
  the audit-spine item before the local-only gate is treated as proven; they are
  not the next product slice.
- The rename pass and folding the audit into `docs/bugs/` are not this wave.
- Offsets on [feature 03](../features/03-graded-verification-outcome.md) are
  still unshipped.
- [Feature 35](../features/35-remote-models-on-explicit-request.md) is the
  owner's call. [Feature 29](../features/29-naming-what-this-became.md) rename
  waits on 14b.
- **Bug 52** (`conversion_history.json` absolute paths) landed as
  [wave 31](31-the-history-named-a-machine-not-an-archive.md). Product next
  is DECISIONS #8 — fold `threads --absence` into `query --unanswered`.
