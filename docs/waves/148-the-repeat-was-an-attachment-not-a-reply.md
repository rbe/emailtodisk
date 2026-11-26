# The repeat was an attachment, not a reply

Wave 148: the owner's measurement and decision of 26 November 2026 on [bug 145](../bugs/index-and-chat.md),
filed in [wave 147](147-the-payment-check-passed-and-found-a-second-question.md) as a payment quoted in
a reply. Part of the development log split described in [`docs/waves/README.md`](README.md).

---

## What was true before

Bug 145 stood at **Open, Medium**, titled for a payment quoted in a reply. It had a code reading, three
counts-only SQL queries and a list of fix options, and said how often it happened was not known. The
wave 147 page said the same: the three queries had run only against an empty index.

## The measurement

The owner ran queries B and C of the entry on his archive, read-only, counts only.

- B (what `--unanswered` can list, not already marked a copy): 33 repeated quotes in 72 records, 39
  surplus. An upper bound, since closing relations and notes are not subtracted.
- C (every record whose payment quote repeats and is not marked a copy), by `span_kind` / `location` /
  `original_here`: `document`/`quote`/0 57, `own`/`quote`/0 16, `forwarded`/`quote`/0 6,
  `quoted`/`quote`/1 1, `chat`/`quote`/0 1: 81 records. C does not filter `paid` or `verified`, which
  is why it counts more than B.

So the main source is not a quoted reply. 57 of 81 come from an attachment present in several
messages, 16 from the same text written again as a message's own text, 6 from forwards (never
deduplicated, `record_roles.py:343`) and 1 from a quoted reply, the only case the code reading and the
old title covered.

The owner then read the 33 repeated quotes on his machine: 3 are the same payment repeated, 27 are
different payments that share a wording (a standard sentence used in different invoices), 3 he could not
tell. Listing the 27 separately is correct.

The index stores no content fingerprint of a document, which is why it cannot see an identical
attachment: `documents` (`src/email_to_disk/index/schema.py:126-143`) holds `unit_id`, `filename`,
`role`, `extractor`, `source_file`, `used_ocr`, `edited` and `transcribed`, unique on
`(unit_id, filename)`, and no digest of the bytes.

## The decision

Option B, the owner, 26 November 2026: keep bug 145 open, Severity Low (it was Medium). The later fix is
that the index learns to recognise an identical attachment by a digest of its bytes, and lists a payment
read from the same attachment once. It adds a column and needs an index rebuild (`INDEX_VERSION` bump);
it affects about 3 to 6 cases in the owner's archive. Option A, close by decision and rely on `annotate`
notes, was not chosen.

## What changed

- **Bug 145** in [`docs/bugs/index-and-chat.md`](../bugs/index-and-chat.md): retitled "A payment read
  from the same attachment in several messages is listed once per message" (number kept), Low, Open, moved
  to the Low heading of the Open section. "What was seen" and "What is not known" carry the measurement;
  the code reading stays and says the quoted-reply path is 1 of 81; the fix options are replaced by the
  decision and the rejected text merge; the acceptance fixture is now the same invoice PDF (identical
  bytes) attached to two mails giving one obligation, and two different invoices sharing a sentence
  giving two. The three queries are kept.
- The tallies in [`docs/bugs/README.md`](../bugs/README.md): the open bug moves Medium to Low; Medium 76
  to 75, Low 19 to 20, the total stays 145.
- [`DECISIONS.md`](../DECISIONS.md) item 9's bullet for bug 145 says what was decided.

## What it deliberately left alone

- **No code and no index change.** The digest column, the `INDEX_VERSION` bump and the fixture are the
  queued work, not part of this wave.
- **Merging by identical quote text.** Rejected: 27 of the 33 repeated quotes are separate obligations,
  so a text merge would hide real ones. The same objection stops widening `link_quoted_copies` to match
  another kind with the same statement.
- **A prompt change.** The repeats are not records the model made from lifted quoted context, so bug 145
  is still not a row in the prompt batch of `DECISIONS.md`.
- **The 39 surplus is not a count of listings.** B is an upper bound, and
  `corpus query --unanswered --kind payment` stays the authority.
- **The wave 147 page and the decision of 9 November.** Wave 147 was true when written and is history;
  every payment stays an obligation and one obligation is still one.
- **Forwards and a message's own repeated text.** 22 of 81 records (6 and 16) are not reached by the
  digest fix, and are not covered by any queued change; the owner's decision names the attachment case.
