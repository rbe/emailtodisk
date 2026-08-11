# 4. Surface per-document extraction coverage, not just per-email verification counts

One design idea from the audits, part of the set indexed in [`docs/features/README.md`](README.md) — read that first for how these ideas rank against each other and what they have in common.

---

**What it is.** Two closely related additions: (a) have `extract_body_and_attachments` return
`warnings` and have `export_emails` print a run-level summary — *"N of 412 messages produced no
analysable text"* — with UIDs, so an entire class of silent export loss becomes a five-second
discovery; (b) record, per source document during analysis, how many chunks were produced, how
many the model actually answered, how many yielded zero records, and total characters sent, next
to the existing verification summary on `EmailAnalysis`.

**Problem it solves.** This is the same instrument the project already learned it needed once —
the `content[:4000]` truncation was fixed by adding per-email verification counts — applied one
level up and to the export side. Right now a message with genuinely no body, a chunk that
silently overflowed `num_ctx` ([bug 21](../bugs/llm.md)), a chunk that returned a non-dict payload and vanished
([bug 29](../bugs/llm.md)), and a chunk with truly nothing worth extracting are indistinguishable: all four
produce zero records with no signal. The project has already been bitten by exactly this shape
of failure twice — the `<meta>` regression that returned `""` for every HTML document while 285
tests stayed green, and [bug 18](../bugs/export.md) (unclosed `<head>`) doing the same thing again. A count at the end
of a run turns every future instance of this failure mode into something noticed immediately
instead of discovered by accident.

**Cost.** Small on the export side (a `warnings: list[str]` field, a tally in the run summary,
~40 lines). Moderate on the analysis side — `map_reduce` is deliberately generic over the
reduced type and currently discards per-chunk provenance by design, so threading counters
through it either specialises the abstraction or asks `reduce_fn` to carry them.

**Open question.** Some messages legitimately have no body (a bare attachment forward, a
calendar invite), so a raw zero-body count has a non-zero floor and risks being ignored as
noise — worth classifying reasons (`no text parts at all` vs. `HTML present but converted to
nothing`) so only the second, which should be flatly zero, is alarming. On the analysis side:
is a `Stats` field on the existing result type enough, or does this need its own concept?
