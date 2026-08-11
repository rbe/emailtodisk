# 3. Verification as a graded outcome, not a boolean

One design idea from the audits, part of the set indexed in [`docs/features/README.md`](README.md) — read that first for how these ideas rank against each other and what they have in common.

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
