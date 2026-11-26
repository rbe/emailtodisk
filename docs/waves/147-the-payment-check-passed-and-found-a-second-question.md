# The payment check passed and found a second question

Wave 147: the owner's decisions of 26 November 2026 on [bug 119](../bugs/index-and-chat.md), closed
after its check on the archive re-run, and on a new entry, [bug 145](../bugs/index-and-chat.md), that
the check turned up. Part of the development log split described in [`docs/waves/README.md`](README.md).

---

## What was true before

Bug 119 ("A payment received is listed as unanswered") stood at **Partially fixed**. Wave 117 built
the fix (a payment states its direction and its state, and the index closes a paid one by itself),
waves 122 and 123 measured it on four fixtures, and its last line said it was fixed when an archive
re-run no longer lists a received payment as unanswered. That run was the one thing outstanding, and
four pages said so: the bug, the 28 September audit's banner, the tally in
[`docs/bugs/README.md`](../bugs/README.md) and [`DECISIONS.md`](../DECISIONS.md) item 9.

## The check

The owner ran the check on his re-run: counts from the index with read-only SQL, no message text.

| | |
|---|---|
| payment records | 545 |
| `payment_state` | `due` 377 · `paid` 132 · `unstated` 36 |
| `payment_direction` | `sender_receives` 250 · `sender_pays` 227 · `unstated` 68 |
| `owner_side` | filled on 82 (payer 54, payee 28), empty on 463 |

`query --unanswered` leaves out exactly the records with `payment_state = 'paid'`
(`closed_by_itself_sql`, `index/relations.py:221-223`; the clause in `_event_clauses`,
`index/query.py`), so the 132 are never listed.

The question that matters is the other way round: a payment that did arrive but is not marked paid.
The owner searched the payments not marked paid for a quote holding *erhalten*, *eingegangen*,
*zahlungseingang*, *gutgeschrieben*, *überwiesen*, *bezahlt* or *received*. It found 13 records, all
`due`, and none says money arrived: 4 are an invoice being sent, 4 say that no payment has arrived, 4
are conditions ("once we have received…", "if you pay in advance…") and 1 announces a future
transfer. `due` is right on all 13. The limits are that only those seven words were searched, and
that SQLite's `lower()` is ASCII-only, so a quote with a capital Ü was missed.

The invoices the owner saw listed have no later message saying they were paid, because they were
paid by bank transfer, outside the archive. That is the decision of 9 November working as written:
every payment stays an obligation, and the owner's note (`annotate`) closes one when it says how it
ended.

## The second question

The same query showed that one payment quote can sit in several units: one invoice in 2 units, one
sentence in 3, another in 2. A reply quotes the mail it answers, so the quote travels. `--unanswered`
lists obligations per record, so it may list that payment once per message that quotes it. Nobody has
measured whether it does. The code was read and not run:

- Bug 106 ([wave 122](122-the-model-read-the-direction-backwards.md)) asks the model not to extract
  from quoted history whose original is in the archive (`analysis/pipeline.py:735-746`,
  `analysis/quoted_readings.py:152-192`). That lifts a span only when one ancestor's own text holds
  **all** of it (`:134-149`), is sent as it is when the reply has nothing else of its own
  (`:188-191`), reaches only the structured analyzer, and does not stop a model that takes a record
  from the block anyway (`:163-168`). It is a first defence, not a guarantee.
- The index already marks a record as a copy, for events as well as passages. `link_quoted_copies`
  (`index/record_roles.py:331-396`) sets `statements.duplicate_of` on a record read from quoted
  history when an ancestor has a record **of the same kind**, from its own text, with the same
  statement. `--unanswered` hides such a record (`_IS_A_COPY`, `index/query.py:691-695`, added by
  `_event_clauses` at `:1390-1391`) and `index` counts it the same way (`count_open`,
  `index/relations.py:713-755`). `index/passage_copies.py` is the text-search counterpart and does
  not touch records.
- So a repeat survives only where that rule does not reach: the original holds no record of the
  same kind for the sentence (or quotes different text, as when the payment came from an
  attachment), the quote was not located in a quoted span, the reply is not linked to its original,
  a forward, two replies quoting a mail the archive does not hold, or the same text as the own text
  of two units. Each is a candidate; none is shown to occur on the archive. The owner's grouping did
  not exclude the copies the index already hides.

## What changed

- **Bug 119** is **Fixed**, moved to the Fixed section of
  [`docs/bugs/index-and-chat.md`](../bugs/index-and-chat.md) with the counts above, the limits and the
  note on invoices paid elsewhere. Its "Still open" paragraph is gone. The status banner of the
  [28 September audit](../AUDIT-2026-09-28.md) says RQ6 is closed, and `DECISIONS.md` item 9's bullet
  for it says done.
- **Bug 145**, "A payment quoted in a reply is a separate obligation in every message that quotes
  it", is **Open**, Medium (the owner may adjust it), filed under the first Open section of that
  file. It carries the mechanism with file and line, the candidate escapes above, three counts-only SQL
  queries (the owner's grouping; the same restricted to what `--unanswered` can list; and why each
  survivor was not marked), checked against the columns in `index/schema.py`, and a named
  acceptance fixture, `test_a_payment_quoted_in_a_reply_is_listed_once`. It is queued in `DECISIONS.md`
  item 9, beside bug 119.
- The tallies in [`docs/bugs/README.md`](../bugs/README.md): Open 0 to 1, Partially fixed 3 to 2,
  Fixed 136 to 137, Total 144 to 145; Medium 75 to 76.

## What it deliberately left alone

- **No code.** Bug 145 is not fixed and not yet measured. The three queries ran against an empty
  index of the current schema, to check they are valid, and not against the owner's archive.
- **No prompt change.** The fix is likely an index change (widen the copy rule in
  `link_quoted_copies`, or group the same statement across units), so bug 145 is not a row in the
  prompt batch of `DECISIONS.md`. It would become one only if the measurement shows the repeats are
  records the model made from context it was told to leave.
- **The decision of 9 November.** Every payment stays an obligation, and an invoice paid outside the
  archive stays listed until the owner's note closes it. Bug 145 asks for one obligation per
  statement, not for fewer obligations.
- **Feature 40's decision 2.** A copy is kept and marked, never deleted, so a wrong match can be
  found; any fix keeps that.
- **The 13 "received" candidates and the seven search words.** Not widened. A capital-Ü miss and
  words outside the seven are the stated limits of the check, not findings.
- **Waves 114, 122 and 123,** which say bug 119 waited on the archive run. They were true when
  written and are history.
