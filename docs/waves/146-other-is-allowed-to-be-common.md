# `other` is allowed to be common

Wave 146: the owner's decision on [bug 39](../bugs/analysis.md) after the full archive re-run: the
goal is no longer a low `other` share, so the bug is closed with no prompt change. Part of the
development log split described in [`docs/waves/README.md`](README.md).

---

## What was true before

[Bug 39](../bugs/analysis.md) held that the catch-all had moved rather than closed: a partial run
(222 messages, 1,305 events) put `other` at 10.3% and `statement` at 47%. Wave 117 set down how to
settle it, after the one full re-run, mail alone, on at least 1,700 to 2,600 events. The entry stood
at "Partially fixed — corpus rate not yet re-measured" and the goal it carried was "`other` below about
10%".

## The measurement

The owner re-ran the whole archive and sent counts from the index's `events` view; no message text.

| kind | all sources (8,837) | mail (6,295) | chat (2,542) |
|---|---|---|---|
| `request` | 26.5% | 24.2% | 32.2% |
| `appointment` | 22.4% | 23.9% | 18.5% |
| `other` | 21.9% (1,938) | 23.6% (1,484) | 17.9% (454) |
| `statement` | 12.2% | 10.3% (649) | 16.7% |
| `payment` | 6.2% | 6.7% | 4.9% |
| `decision` | 5.3% | 6.3% | 3.0% |
| `commitment` | 3.7% | 2.9% | 5.8% |
| `deadline` | 1.8% | 2.1% | 1.0% |

Against August's mail figures, `statement` fell from 47% to 10.3% and `other` rose from 10.3% to
23.6%. The sample-size requirement is met by 6,295 events. The rise is the designed consequence of the
17 August definitions (`EVENT_KIND_DEFINITIONS`, `STATEMENT` and `OTHER` in
`analysis/schema.py`): an occurrence is not a statement and belongs in `other`.

The 25 most common mail `other` subtypes cover 559 of the 1,484 records. Sorted by label only, with no
message seen: about 356 (64%) are occurrences no kind fits (Schließung, event, Speiseplan, Urlaub,
incident, Geburt, Gesundheitszustand, Telefonat, Abwesenheit and similar); 119 (21%) record the
correspondence itself (correspondence, communication, document transmission, document receipt); 53 to
84 (9 to 15%) are records a listed kind fits (Termin, consultation, meeting as appointments; possibly
Absage and Umgang). The labels were sorted by the session, not checked against messages, and "event"
can hide anything.

## What changed

- **The goal.** The owner's decision, 26 November 2026, option A: "`other` share below about 10%"
  becomes "`other` holds no record a listed kind fits". His reason: "this project should be able to
  process any content/communication between humans, so `other` is quite common." Measured as above,
  the misfiled records are 9 to 15% of the top 25 subtypes.
- **Bug 39** is **Closed by decision, 26 November**, in the area file's "Closed by decision" section,
  with the measurement and the decision added after its history, which is kept. The tallies in
  [`docs/bugs/README.md`](../bugs/README.md) follow (Partially fixed 4 to 3, Closed by decision 3 to 4).
- **[`DECISIONS.md`](../DECISIONS.md)**: the item that waited for this re-measurement is done, and the
  batch table gains rows B and C, which this decision left for the next prompt batch.

## What it deliberately left alone

- **No prompt change.** Option A changes nothing the model reads, so `prompt_id` is unchanged and no
  stored analysis goes stale.
- **B, a ninth kind for an occurrence** (working name `occurrence`), so `other` holds only real
  leftovers and one can filter "what happened". About 356 of the top-25 records. Queued, not built.
- **C, no event for the correspondence itself.** The archive already knows a message was sent from its
  headers. 119 of the top-25 records. Queued, not built.
  B and C each change `prompt_id`, so each means a full re-run (about 16 hours on the owner's machine).
  They ride the next batch together and each is measured with the bench before it touches the archive.
- **The few real misfilings** (appointments filed as `other`). Not chased: they are the 9 to 15%, and
  labels alone cannot say which are wrong.
- **The 17 August definitions and wave 117's reasoning,** which stand; this wave only records what
  they produced on the whole archive.
