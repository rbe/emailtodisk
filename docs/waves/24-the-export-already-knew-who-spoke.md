# The export already knew who spoke

Wave 24: audit Phase 2. Chat speakers enter the person model from the
acquisition record, a verified chat quote is attributed to the speaker on that
line, and a stored relation verdict keeps kind and quote beside the ordinal.
Part of the development log split described in
[`docs/waves/README.md`](README.md).

---

The 22 August audit's product question was *who said what, when, and what
relates to what*. Phase 0 stopped the repair paths from destroying data. Phase 1
gave the suite a seam to see. This wave is the two structural reasons the
corpus could not answer: for 69% of units there were no ground-truth
participants to resolve, and a `yes` from `relate` could silently close a
different obligation after the next `summarize`.

It does not implement L5 (a design decision) or I4/I5/I6, and it does not
rewrite the audit snapshot.

## L1 / I7 — the importer's speaker list has a reader

[`archive/units.py`](../../src/email_to_disk/archive/units.py)
`header_participants()` reads `email.eml` when one exists. When it does not, it
reads `unit_metadata.json["participants"]` and stamps them `provenance=headers`.
That is the same class of fact as From:/To:: the export stated who spoke.

[`index/build.py`](../../src/email_to_disk/index/build.py) merges that list into
the participants table even when `analysis.json` never received it. A re-index
of an already-analysed chat archive is enough; `summarize --force` is not
required. `_with_header_participants` still writes them into a fresh analysis
so a later reader of `analysis.json` sees the same list.

The Wave 23 seam test asserted `analysis.participants == ()` after a stub
summarize. That was the documented gap. It now asserts Anna and Ralf, stamped
`headers`, and `query --from Anna` finds the unit.

[`tests/test_index_people.py`](../../tests/test_index_people.py) `chat_unit()`
stopped copying the importer's list into `analysis.json`. The person model
reads what `index` merged from the acquisition record.

## The second half of L1 — the speaker on that line

A 14-hour burst with five speakers is not an attribution. The body is
`[time] Name: text`, and a verified quote is a literal substring of one such
line. [`speaker_of_quote`](../../src/email_to_disk/acquire/chat/importer.py)
inverts `_line`: exactly one matching line names the speaker; two lines, or
none, or `(system)`, is a refusal.

`index` uses that name as `event_actors` for a verified chat quote citing
`message_body.txt`, and it wins over whatever the model wrote. Mail is
untouched. No model calls.

## I1 — a verdict is about a record, not a slot

[`relations.json`](../artifacts.md) is still keyed on `<unit path>#<ordinal>`
so a rebuild does not invalidate it. The ordinal is a position.
`enumerate(analysis.events)` reshuffles it on every `--force` / `--redo-*` /
prompt change.

New verdicts also store `from_kind` / `from_quote` / `to_kind` / `to_quote`.
`apply_verdicts` refuses a descriptor that no longer matches the records under
those keys, and `index` prints the stale count. `relate` treats a mismatch as
undecided, so the genuinely decided pair can be asked again rather than
closing the wrong obligation.

Verdicts written before this field existed have empty descriptors and still
apply: there is nothing to disagree with.

## What it deliberately left alone

- **L5** — whether `ActionItem` and obligation-kind `Event` should remain two
  representations. Settled as [wave 26](26-a-task-is-not-an-obligation.md):
  the task list stays a summary projection.
- **I4 / I5 / I6** — `people.json` overriding a demotion, and reporting what a
  hand edit changed in both directions. Settled in the same wave.
- **14b** and the [feature 29](../features/29-naming-what-this-became.md) CLI /
  artifact rename.
- **[Feature 34](../features/34-pdf-comment-anchoring.md)** is no longer blocked
  by this wave; it was never ahead of L1/I7 and I1, and those have landed.
  Built as [wave 27](27-a-comment-needs-the-text-it-was-written-about.md).
- **[`docs/AUDIT-2026-08-22.md`](../AUDIT-2026-08-22.md)** is a snapshot. This
  wave does not rewrite it and does not fold its findings into `docs/bugs/`.
- No mailbox is pointed at. No network. No re-summarise of a live archive.

L5 and I4/I5/I6 landed as [wave 26](26-a-task-is-not-an-obligation.md).
Feature 34 landed as [wave 27](27-a-comment-needs-the-text-it-was-written-about.md).
Not prompt work, not a better tier-2 heuristic, not the rename pass.
