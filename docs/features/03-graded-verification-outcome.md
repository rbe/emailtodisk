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
