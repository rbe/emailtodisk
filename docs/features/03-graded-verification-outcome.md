# 3. Verification as a graded outcome, not a boolean

**Status: built** (commit `8e8f351`, schema 3; grade counts added to `report --json` in `79f886f`).
The proposal below is kept as written; what actually shipped, and where it diverges from this
page, is recorded at the end under [What shipped](#what-shipped). Part of the set indexed in
[`docs/features/README.md`](README.md).

---

**What it is.** Replace `verified: bool` with a match-quality value plus the matched span's
offsets in the source (`match: {kind: "exact" | "fuzzy" | "none", score: 0.94, span: [1204,
1279]}`), keeping the boolean as a derived property so nothing downstream breaks. A related,
smaller move: make the verbatim check itself strict (exact match only) and give "the claim is
supported nearby but the quote isn't verbatim" its own labelled outcome instead of forcing one
fuzzy threshold to do both jobs.

**Problem it solves.** [bug 20](../bugs/analysis.md) and [bug 28](../bugs/analysis.md) are two faces of one design limitation: a single fuzzy
threshold has to simultaneously tolerate transcription noise (typos, dropped umlauts) and reject
invention (flipped negations, changed amounts) — and it turns out nothing loose enough for the
first job is tight enough for the second. A graded score with offsets makes the failure mode
auditable after the fact: a whole mailbox's verification can be re-thresholded without
re-running local inference, the same argument that justified storing unverified records at all
in schema 2. Coupled with [bug 21](../bugs/llm.md) (chunking bypass) and the coverage-accounting idea below, this
targets the actual production risk in this pipeline — quiet, plausible-looking wrongness in the
one place ("this is a verified quote") the user is meant to trust without re-checking.

**Evidence.** [Bug 38](../bugs/analysis.md)'s controlled experiment gives this idea a number
instead of a principle. Of 191 events extracted from a single month, 45 were unverified. Measured
by longest-common-substring overlap against the cited source after normalisation:

- near-miss (>80% present): 11 — grounded but paraphrased
- partial (40–80%): 16
- unrelated (<40%): 18 — effectively fabricated; 17 of the 18 in `decision`/`statement`

Today all 45 render identically: hidden by default, or all shown identically with
`render --include-unverified`. A quote 90% present with a reflowed clause is a categorically
different object from one with no relationship to the text, and the current boolean cannot say so.
A graded outcome — verified / near-miss / unsupported — would surface the 11 near-misses with a
caveat instead of burying them alongside the 18 inventions, recovering real content at **zero
inference cost**: the records are already stored, flagged, under schema 2
([wave 11](../waves/11-schema-v2-verification-recorded.md)), so this is a `render.py` change, not a
re-run. `--include-unverified` becomes the coarse escape hatch it already is; the graded outcome is
what should feed the default view.

**The corollary that makes this safe.** This is not an argument for showing more; it is an
argument for distinguishing. The 18 unrelated records — 9.4% of the 191 events, quotes essentially
absent from their cited source — must stay hidden regardless of the flag. Under the fuzzy verifier
this pipeline used before [bug 20](../bugs/analysis.md) was fixed, records this far from their
source would have been accepted and rendered as verified fact with a quote attached,
indistinguishable from a grounded record. That 9.4% is the clearest available justification for
keeping verification a hard gate at all, and for building the graded outcome as an addition on top
of it rather than a replacement for it.

**Cost.** A schema 3 and a migration — the machinery for both already exists and this is close
to the addition it was built for. `verify.py` needs to return offsets, which the current
`SequenceMatcher` approach can supply. Order of a day.

**Open question.** Offsets are natural in the normalised string, but a "show me this quote in
context" view needs them in the original file, and whitespace-collapsing normalisation isn't
offset-preserving. Either maintain a position mapping, or normalise lazily — both cost more than
the rest of the feature. Separately: is a labelled "paraphrase" bucket actually actionable for
the user, or a third category nobody reads? If nobody would act on it differently than on
"unverified," the simpler move is just to make the verbatim check strict and accept a higher
drop rate — which is arguably what the module's own docstring already wants ("a high drop rate
is the user's signal that the model or the prompt is bad").

---

## What shipped

Schema 3, in commit `8e8f351`. The shape is close to the proposal but not the same, and three
of the differences are deliberate.

**What is stored.** One number, not a match object: `overlap` on both `Event` (`schema.py:244`)
and `ActionItem` (`:262`) — the longest contiguous run of the quote present in the cited source,
as a fraction of the quote, measured by `quote_overlap` (`verify.py:101-117`) during the pass
verification already makes. `UNMEASURED_OVERLAP = -1.0` (`schema.py:151`) is the "never measured"
sentinel, distinct from a measured 0.0.

**The boolean/derived relationship is inverted from the proposal, and this is the improvement.**
This page suggested replacing `verified: bool` with a match value and keeping the boolean as a
derived property. What shipped keeps `verified` as the stored gate and derives the *grade* from it:
`grade_for(verified, overlap, near_miss_threshold)` (`schema.py:162-174`) returns `VERIFIED`
exactly when `verified` is true, and only partitions the failing set into `NEAR_MISS` and
`UNSUPPORTED`. Two consequences the other direction would not have given: the grade can never
contradict `verified`, because it is computed from it, and **nothing that failed before can pass
now** — the trust boundary this page's "corollary that makes this safe" section insisted on is
enforced structurally rather than by care.

**Two grades, not three.** The measurement below distinguished near-miss (>80%), partial (40–80%)
and unrelated (<40%). What shipped is a single threshold, `analysis.near_miss_threshold`, defaulting
to 0.8 from that measurement (`settings.py:240`) — so the 40–80% band grades `UNSUPPORTED` with the
inventions. It is a **presentation cut applied at render time**, never stored, so retuning it is one
`render` and no rewrite of any file.

**What the user sees.** A near-miss is shown with `— ⚠️ paraphrased, not found verbatim`
(`render.py:177-184`); an unsupported record stays hidden unless `--include-unverified`
(`render.py:268-273` for the per-message summary, `:333-337` for the timeline). That answers this
page's own open question — the paraphrase bucket *is* actionable, because it is the difference
between recovering the 11 grounded records and burying them with the 18 inventions.

**`reverify`, which the proposal did not anticipate needing.** This page argued the feature was "a
`render.py` change, not a re-run", and that was very nearly right but not quite: the overlap has to
be *measured*, and a file written before schema 3 has no measurement in it. The 2→3 migration
(`store.py:144-166`) refuses to invent one — a verified record gets 1.0, a failing one is marked
unmeasured, which grades `UNSUPPORTED`, provisional and wrong in the safe direction. The new
`reverify` command (`cli.py:124`, `pipeline.py:174`) then measures them properly against the
documents already on disk, **with no model calls**. That keeps the page's central promise —
improving verification must not cost another pass of the model over the archive — which is the
same reasoning that keeps rendering pure, one layer up.

`reverify` rewrites verification fields only, with one deliberate exception added later
(`ff018cc`): `Event.precision`, which verification now derives from the record's own `date` rather
than trusting the model's separate claim about it ([entry 37](../bugs/analysis.md)). It qualifies
because it is a claim *about* another stored field and can be checked against it. Descriptions,
dates, quotes, kinds and amounts come back exactly as the model wrote them.

**Not shipped: offsets.** The proposal's `span: [1204, 1279]` and the "show me this quote in
context" view it was for do not exist. The open question about mapping normalised offsets back to
the original file is therefore still open, and still costs more than the rest of the feature did.

**Reported on.** `report` breaks records down by grade, and `report --json` carries the same counts
(`79f886f`) with a parity test asserting the text and JSON outputs agree — `--json` is what gets
diffed between runs, so it must not lag.

**What the audit found, and what wave 30 closed.** The 22 August audit found three defects in
how the threshold and the reason were used after being stored. **A1:** every renderer accepted
`near_miss_threshold` and no caller on the pipeline render path supplied it, so
`DEFAULT_NEAR_MISS_THRESHOLD` (0.8) always won and the "presentation cut applied at render time"
claim above was not yet true. **A2:** where a threshold *was* passed (the library API), the
show/hide filter used it and `format_event` did not, so a record could be shown by one cut and
captioned by another. **A8:** `_grade_caveat` used `grade_for` for the bucket but did not read
`verification_reason`, so a verbatim quote rejected for low confidence (reason `"confidence"`,
overlap 1.0) was labelled `"— ⚠️ paraphrased, not found verbatim"` — false. All three are
closed in [wave 30](../waves/30-the-caveat-could-not-see-the-cut-or-the-reason.md):
`near_miss_threshold` is now wired end-to-end; `_grade_caveat` emits `"— ⚠️ low confidence"`
for `NEAR_MISS` + reason `"confidence"` and `"— ⚠️ paraphrased, not found verbatim"` for other
`NEAR_MISS` (typically reason `"quote"`). `grade_for` is unchanged; no schema or prompt moved.

**Wave 30 leftover, closed in wave 33.** Wave 30 wired the threshold and fixed the reason label
for events, but `format_action_item` still tested `if not item.verified` and the
document-participant marker built its string the same way. A near-miss action item or participant
could pass the `shown()` gate and still be captioned "⚠️ unverified".
[Wave 33](../waves/33-the-caveat-stopped-at-the-event.md) closes this:
`format_action_item` now calls `_grade_caveat` with the same threshold `shown()` uses, and
`_document_participant_marker` applies the same pattern — document participants keep
`_(named in the text)_` with a `_grade_caveat` suffix, empty when verified. No schema, prompt,
or `prompt_id` change; no stored analysis is stale.
