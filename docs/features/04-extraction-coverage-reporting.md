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

---

## What shipped: half (a), and the open question answered

**Half (a) — the export side — shipped.** Half (b), the per-chunk counters during analysis, did
not; see below for why it was left, which is not the same as forgetting it.

**The open question is answered, and the answer changed the shape of the feature.** This page
worried that a raw zero-body count "has a non-zero floor and risks being ignored as noise", and
proposed classifying reasons. That was right, and it is the whole design:
[`body_outcome.py`](../../src/email_to_disk/archive/body_outcome.py) classifies every message into five
outcomes rather than counting one. Four of them have a legitimate non-zero count in any real
mailbox — a plain body, a body converted from HTML, attachments with no body (a bare forward, a
calendar invite), and a message with nothing in it. One does not: **an HTML body that produced no
text is always a defect**, because the message carried text and the pipeline lost it. Its floor is
zero, so it can be stated as a fault without ever crying wolf, and the benign classes are reported
beside it without diluting it.

The proposal's `warnings: list[str]` lost to an enum for that reason. A list of strings can say
what happened; it cannot say which entries are supposed to be there.

**Where the verdict lives.** The classification is a pure function of four facts — body length,
whether an HTML part was present, whether the body came from it, and how many attachments there
are. `extract_body_and_attachments` records its verdict in `export_metadata.json`
(`body_outcome`, alongside `body_chars`, which was computed and discarded before this), and the
export prints a run summary naming the failing UIDs:

```
Body text recovered from 392 of 398 message(s): 380 plain, 12 from HTML.
  3 message(s) carried attachments but no body text (normal for a forward).
  WARNING: 2 message(s) had an HTML body that produced no text.
           That is a conversion failure, not a property of the mail.
           UID(s): 1042, 1187
```

UIDs are printed for that class only. For the benign ones they would be a list of things to go and
look at that are fine, which is how a summary teaches its reader to skip it.

**The part that was not proposed, and matters more: the existing archive is auditable now.**
A field written at export time answers the question only for mail exported afterwards, and the
mailbox that most needs the question asked is the one already on disk. So `report` grew an
**Extraction** section that *derives* the same verdict from the files in each folder — the body,
`message_body.html`, and the recorded attachment list. That derivation is sound rather than a
guess, because those are the same facts the extractor classified from, which is why it is reported
as *derived* rather than as a third "unknown" state (contrast
[feature 25](25-provider-capabilities-and-inference-provenance.md), where unknown genuinely is
unknown and must never be folded into a guarantee). A recorded verdict always wins; the derivation
is the fallback, the same relationship [feature 2](02-sidecar-provenance-tracking.md)'s front
matter has to the filename heuristic.

The section also carries a count this page did not ask for and that turns out to be the sharpest
line in it: **messages with no analysable text at all**. `storage.load_email_context` returns
`None` when a folder has neither a body nor an attachment sidecar, and every later stage then
passes over that message without a word — it is not counted as failed, not counted as skipped, and
appears nowhere. That silence is the same class of loss as the `content[:4000]` truncation this
page's opening paragraph invokes, one level further out.

**Half (b) is still open, and the page's own cost note is why.** `map_reduce` is generic over the
reduced type and discards per-chunk provenance by design; threading counters through it either
specialises the abstraction or pushes them into every `reduce_fn`. The page's second open question
— "is a `Stats` field on the existing result type enough, or does this need its own concept?" — is
a real design question, not a detail, and half (a) does not settle it. What half (a) does settle is
that classification beats counting, which is the answer half (b) should start from: a chunk that
returned nothing, a chunk that overflowed `num_ctx` ([bug 21](../bugs/llm.md)) and a chunk with
genuinely nothing in it are three findings, not one number.
