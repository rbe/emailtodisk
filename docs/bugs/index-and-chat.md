# Bugs — Index & chat acquisition

Findings scoped to the derived SQLite index (`index/`) and the chat importer (`acquire/chat/`) — the two
areas that did not exist when the original audits ran. Part of the bug tracker split described in
[`docs/bugs/README.md`](README.md). The first two entries were found the same way: by running a
feature on the owner's archive and finding that the number that should have moved could not.
Bug 73 is the 22 August audit's I3, folded here because `--until` lives on the derived index.
The workshop (`serve/`, and the `annotations.json` it writes) has no file of its own and is filed
here, beside the index it reads. Bugs 113–135 were folded in from the dated registers in
[wave 110](../waves/110-the-tracker-said-open-and-meant-filed-here.md).

**In this file:** Open: 1 · Partially fixed: 1 · Fixed: 31 · **Total: 33**

---

## Open

### Low

#### 145. A payment read from the same attachment in several messages is listed once per message

**Severity:** Low · **Status:** Open — found 26 November 2026 on the owner's archive; measured the same day, kept open by the owner's decision (option B below) · **Location:** `src/email_to_disk/index/record_roles.py` (`link_quoted_copies`, `_QUOTED_COPIES`, `_OWN_RECORDS`); `src/email_to_disk/index/query.py` (`_IS_A_COPY`, `_event_clauses`, `_obligations_in_scope`); `src/email_to_disk/analysis/quoted_readings.py` (`QuotedOriginals.holds`, `archived_quotes_as_context`) — found while checking [bug 119](#119-a-payment-received-is-listed-as-unanswered) on the owner's re-run

**What was seen.** In the owner's check of bug 119 (counts only, no text) the same payment quote
appeared in more than one unit: one invoice's quote in 2 units, one sentence in 3 units, another
sentence in 2. The entry first read this as replies quoting the mail they answer. The measurement of
26 November (read-only SQL on the owner's archive, counts only; the queries are under *Acceptance*)
says that is the smallest part of it.

- Query B (what `--unanswered` can list, not already marked a copy): **33** repeated quotes in
  **72** records, so **39** surplus listings. This is an upper bound: B does not subtract a closing
  relation or the owner's note.
- Query C (every record whose payment quote repeats and is not marked a copy; its inner subquery
  does not filter `paid` or `verified`, so it counts more than B), by `span_kind` / `location` /
  `original_here`:

  | where the quote was read | original in the archive | records |
  |---|---|---|
  | `document` / `quote` | 0 | 57 |
  | `own` / `quote` | 0 | 16 |
  | `forwarded` / `quote` | 0 | 6 |
  | `quoted` / `quote` | 1 | 1 |
  | `chat` / `quote` | 0 | 1 |

  81 records. So **57 of 81** come from an attachment (span `document`) present in several messages,
  **16** from the same text written again as a message's own text, **6** from forwards (never
  deduplicated by design, `record_roles.py:343`), and **1** from a quoted reply, the one case the
  title used to name.
- The owner read the 33 repeated quotes on his machine and judged them: **3** are the same payment
  repeated, **27** are different payments that share a wording (a standard sentence used in different
  invoices), **3** he could not tell. Listing those 27 separately is correct. A fix that merges
  records by identical quote text would wrongly merge separate obligations, and is rejected below.

**What is not known.** How many of the 39 surplus listings `--unanswered` actually prints once
closing relations and notes are applied (`corpus query --unanswered --kind payment` is the
authority). And which of the 57 attachment records are one invoice sent twice and which are different
invoices from the same sender sharing a template line: the owner's judgement covers the 33 repeated
quotes, not the attachment grouping directly. The decision below estimates the affected cases at
about 3 to 6 in the owner's archive.

**Why the index cannot see it today.** The index stores no content fingerprint of a document: the
`documents` table (`src/email_to_disk/index/schema.py:126-143`) holds `unit_id`, `filename`, `role`,
`extractor`, `source_file`, `used_ocr`, `edited` and `transcribed`, and is unique on
`(unit_id, filename)`. There is no digest of the file's bytes anywhere in the schema, so the same PDF
attached to two mails is two unrelated rows that share only a file name, and the file name is a weak
key (two different invoices are both called `Rechnung.pdf`).

**What the code does, read and not run.** This reading is still correct. It describes the quoted-reply
path, which the measurement puts at 1 of 81 records; the attachment case, which is most of it, is
only touched by the closing sentence of item 3.

1. *The model is told not to extract quoted history it already holds*
   ([bug 106](analysis.md), [wave 122](../waves/122-the-model-read-the-direction-backwards.md)).
   `pipeline.model_input` (`analysis/pipeline.py:735-746`) calls
   `archived_quotes_as_context` (`analysis/quoted_readings.py:152-192`), which moves a quoted span
   into the reference-only block when `QuotedOriginals.holds` (`:134-149`) finds **all** of the
   span in one ancestor's own text. That reduces the problem and cannot close it, for reasons in
   the code itself: a span the original does not hold in full (the replier edited it, or the
   block runs on past the original) stays extractable (`:138-143`); a reply with nothing of its
   own left once the block is lifted is sent as it is (`:188-191`); only the structured analyzer
   gets it (`pipeline.py:744`); and the docstring says outright that a record the model takes from
   the block anyway still verifies and is kept (`:163-168`). The condition is that the original
   is in the archive and linked as an ancestor by `In-Reply-To`, then `References`
   (`:93-95`). It is: the invoice unit exists. So context-only is the first defence, and the
   unit's own copy of the record may still exist for those reasons. Whether it does for these
   payments was not looked at.
2. *The index does know a record is a copy, for events as well as passages.*
   `link_quoted_copies` (`index/record_roles.py:331-396`) takes each record whose quote is in a
   quoted span (`_QUOTED_COPIES`, `:483-490`: `span_kind = 'quoted'` and `location = 'quote'`),
   walks the unit's thread ancestors nearest first, and sets `statements.duplicate_of`
   (`index/schema.py:413-417`) when an ancestor has a record **of the same kind**, read from its
   own text (`_OWN_RECORDS`, `:492-499`), whose quote is the same statement
   (`attribution.same_statement`, `analysis/attribution.py:207-227`: equal once normalised, or one
   inside the other on word boundaries). `query` hides such a record: `_IS_A_COPY`
   (`index/query.py:691-695`) is added by `_event_clauses` (`:1390-1391`), and
   `_obligations_in_scope` (`:1427-1429`) reads it with `shown=True`, so `--unanswered` already
   leaves a marked copy out, and `count_open` (`index/relations.py:713-755`) counts it the same way
   (bug 132). `tests/test_query_roles.py::test_a_copy_of_an_obligation_is_the_same_obligation`
   pins this for a `request`. `index/passage_copies.py` is the same idea for text passages
   (`passages.copy_of_unit`, `schema.py:481`) and is a separate mechanism: it does not touch
   records.
3. *Where a copy escapes that rule*, from the same function, so each is a candidate and none is
   shown to happen on the archive:
   - the original has **no record of the same kind from its own text** for that sentence: the
     model did not record it, or recorded it as another kind, or its quote is worded differently.
     The record gets `quoted_from_unit` only, "the only copy there is, stays shown"
     (`record_roles.py:376-387`, docstring `:340-341`);
   - the quote was not located in a quoted span (`location` other than `quote`), so the record is
     not considered at all (`:483-490`);
   - the reply is not linked to its original (no `In-Reply-To` or `References`), so there is no
     ancestor to look in;
   - a forward is never deduplicated (`:343`);
   - two replies quote a mail the archive does not hold: each is the only copy, and replies are
     never compared with each other (the walk is over ancestors only, `:362-375`);
   - the same text is the **own** text of two units (a resend, or a pasted original with no
     quote marker the cutter reads): neither is quoted, so neither is a copy.
   A payment is more exposed to the first case than a request: its quote may be in an attachment
   the original's analysis read, while the reply quotes the mail's own sentence, and then the two
   records quote different text.

**Not a regression, as far as read.** `duplicate_of` was added with the attribution core
(`e43fec2`, 6 October) and the hiding in `query` with `f9d89ce` (7 October), both before the
payment fields of [wave 117](../waves/117-the-example-contradicted-the-schema-and-a-paid-payment-stayed-owed.md);
nothing in the rule is specific to payments. Not established: whether any version of the code
hid these records and stopped, because it was not run at an older commit.

**Contradicts.** [Feature 40](../features/40-who-said-it-and-when.md) decision 2 (a quoted copy of
a record whose original is in the archive is hidden, one record per statement) and the note in
`query.py`'s module docstring that "the same sentence filed under every reply that quotes it would
otherwise be counted once per reply". The decision is kept; this entry is about the cases it does
not reach. [Decision of 9 November](#119-a-payment-received-is-listed-as-unanswered) (every payment stays an
obligation) is not touched: one obligation is still one.

**Decision of the owner, 26 November 2026: option B. The bug stays open, Severity Low (it was
Medium).** The measurement above is the reason: the main source is an attachment present in several
messages, not a quoted reply, and most repeated quotes are different payments that happen to share a
sentence. Two options were put to the owner:

- *A. Close by decision* and rely on the owner's note (`annotate`) to close a duplicate. **Not
  chosen.**
- *B. Keep it open and fix the attachment case later.* **Chosen.** The index learns to recognise an
  identical attachment by its content, a digest of the file's bytes, and lists a payment read from
  the same attachment **once**, whichever message carries it. That adds a column to `documents` and
  changes what the build stores, so it needs an `INDEX_VERSION` bump and an `index` rebuild (a step
  for [`UPDATING_ARCHIVE.md`](../../UPDATING_ARCHIVE.md) when it is built). It affects about 3 to 6
  cases in the owner's archive, which is why the severity is Low and why the work is queued rather
  than urgent. It is an index change, not a prompt change: it does not touch `prompt_id` and is not a
  row in the batch table of [`DECISIONS.md`](../DECISIONS.md#batched-a-prompt-change-next).

**Explicitly rejected as a fix: merging records by identical quote text.** The owner's reading
found 27 of the 33 repeated quotes to be different payments sharing one wording. A merge on the text
would list one obligation where there are several and hide real ones, which is worse than the
duplicates it removes. The same follows for widening `link_quoted_copies` to accept another kind
with the same statement: it matches on text and meets the same objection, and for the quoted-reply
case it is one record in 81. Not chosen, either: stopping the model recording it
(`archived_quotes_as_context`), because the measurement shows the repeats are not records made from
lifted quoted context.

Do not delete a record: copies are kept and marked so a wrong match can be found again
(`schema.py:413-416`); the fix marks a later reading of an identical attachment as a copy of the
first, as `duplicate_of` does for a quoted one.

**Acceptance.**

1. *Fixture, named:* `test_a_payment_in_the_same_attachment_is_listed_once` (in
   `tests/test_query_roles.py`, beside the `request` case). The same invoice PDF, **identical
   bytes**, attached to two mails, each analysed with a payment record quoting the attachment:
   `query --unanswered` lists **one** obligation. A second case in the same test: two **different**
   invoices (different bytes) that share one sentence give **two** obligations. The second case is
   the guard against the rejected text merge and must keep passing. It must fail without the fix for
   the first case. Files with the same name and different bytes are not merged.
2. *On the archive, counts only, read-only* (`index` first, if the index is older than the
   record): three queries against `.index.sqlite3`, run once on 26 November (results above) and to
   be run again after the fix. Column names are from
   `src/email_to_disk/index/schema.py` (`all_events`/`events`, `statements`); the quote is
   compared as `lower(trim(quote))`, which is ASCII-only in SQLite and misses a capital umlaut,
   so it undercounts rather than overcounts.

   ```sql
   -- A. What the owner measured: repeated payment quotes, any record, hidden or not.
   SELECT count(*) AS quotes, coalesce(sum(n), 0) AS records FROM (
     SELECT lower(trim(quote)) AS q, count(*) AS n FROM events
     WHERE kind = 'payment' AND quote <> '' GROUP BY q HAVING count(*) > 1);

   -- B. What `--unanswered` can list: not paid, verified, not already marked a copy.
   --    `extra` is the number of surplus listings; 0 means the bug does not occur.
   SELECT count(*) AS quotes, coalesce(sum(n), 0) AS records,
          coalesce(sum(n) - count(*), 0) AS extra FROM (
     SELECT lower(trim(e.quote)) AS q, count(*) AS n FROM events e
     WHERE e.kind = 'payment' AND e.payment_state <> 'paid' AND e.verified = 1 AND e.quote <> ''
       AND NOT EXISTS (SELECT 1 FROM statements s WHERE s.record_kind = 'event'
                       AND s.record_id = e.id AND s.duplicate_of IS NOT NULL)
     GROUP BY q HAVING count(*) > 1);

   -- C. Why each survivor was not marked: where its quote was read from, and whether the
   --    archive holds the original it quotes.
   SELECT s.span_kind, s.location, s.quoted_from_unit IS NOT NULL AS original_here, count(*)
   FROM events e JOIN statements s ON s.record_kind = 'event' AND s.record_id = e.id
   WHERE e.kind = 'payment' AND e.payment_state <> 'paid' AND e.verified = 1
     AND s.duplicate_of IS NULL
     AND lower(trim(e.quote)) IN (SELECT lower(trim(quote)) FROM events
                                  WHERE kind = 'payment' AND quote <> '' GROUP BY 1 HAVING count(*) > 1)
   GROUP BY 1, 2, 3;
   ```

   B counts records a closing relation or the owner's note may still have closed, so it is an upper
   bound on what `--unanswered` prints; `corpus query --unanswered --kind payment` is the
   authority. The owner ran B and C on 26 November (B: 33 quotes, 72 records, 39 extra; C as in the
   table above). After the fix, B's `extra` falls by the attachment cases, and C's
   `document` / `quote` row shrinks; what remains there are different invoices, which are meant to
   stay. B's `extra` will not reach 0, because 27 of the 33 repeated quotes are separate payments.

**Guardrails.** Do not run `all`, `import-imap` (`export`), `import-files` (`import`),
`import-chat`, `import-url`, `convert`, `summarize`, `translate` or `relate`, nor any import with
`--process`. Use `make testdata` → `.bench/mailbox/` and `make test`; never point anything at a
real mailbox. The queries above are free and read-only.

**Pages to update when it closes.** This entry and the counts in [`README.md`](README.md); a wave;
[`DECISIONS.md`](../DECISIONS.md) item 9's bullet for this bug; feature 40's page only if the
decision-2 rule itself changes (it does not, for the digest fix); `UPDATING_ARCHIVE.md`, a step to
re-run `index` after the `INDEX_VERSION` bump.

---

## Partially fixed

### Medium

#### 122. Full-text search is a literal phrase, and does not search message bodies

**Severity:** Medium · **Status:** Partially fixed — message bodies in [wave 129](../waves/129-a-sentence-in-a-source-file-is-found-where-it-was-written.md), prefixes in [wave 131](../waves/131-a-search-for-what-anna-said-no-longer-finds-what-was-said-near-her.md), stemming not built · **Location:** `src/email_to_disk/index/query.py`, `index/text_query.py` — filed from the [28 September review](../AUDIT-2026-09-28.md#rq12) (RQ12)

There was no prefix matching or stemming: "Zahlung" missed "Zahlungen", and "Kosten Schule" missed
"Kosten der Schule". It searched descriptions, quotes, subjects and gists, not the bodies.

**Fixed so far.** [Feature 42](../features/42-voice-messages-and-every-sentence-findable.md)'s
passages are the message bodies, searched since wave 129. Since wave 131 bare words are ANDed
within one row, each as a prefix (a word under three letters is matched whole), so `--text Zahlung`
finds "Zahlungen" and `--text "Kosten Schule"` finds "Kosten der Schule". Pinned by
`tests/test_text_query.py` and `tests/test_query_text.py`.

**Still open.** Stemming: a form whose stem changes ("Häuser" for "Haus") is not found. Feature
42 decided to leave it open; words inside compounds are its module 8.

---

## Fixed

### Medium

#### 119. A payment received is listed as unanswered

**Severity:** Medium · **Status:** Fixed ([wave 147](../waves/147-the-payment-check-passed-and-found-a-second-question.md)): built in [wave 117](../waves/117-the-example-contradicted-the-schema-and-a-paid-payment-stayed-owed.md), measured in [wave 122](../waves/122-the-model-read-the-direction-backwards.md) and [wave 123](../waves/123-a-request-lived-only-as-a-to-do.md), and checked on the owner's archive re-run on 26 November · **Location:** `src/email_to_disk/index/relations.py` (which kinds are obligations); `src/email_to_disk/index/stated.py`; `src/email_to_disk/analysis/schema.py` (`payment`) — filed from the [28 September review](../AUDIT-2026-09-28.md#rq6) (RQ6)

`payment` covers amounts "owed, paid or falling due", and every payment is an obligation, so "fee
received" appeared under `--unanswered`.

**Decided** (a) on 9 November: every payment stays an obligation. **Decided 17 November,
direction and state:** a payment records whether the money goes to or from the message's sender,
and whether it is still due or already paid; either may be unstated.

**Fixed (wave 117).** `Event` carries `payment_direction` (`sender_receives`,
`sender_pays`, `unstated`; `to_sender`/`from_sender` until wave 122) and `payment_state` (`due`, `paid`, `unstated`), asked of the model and held to
payments. The index files both and reads them: a payment that states itself paid is closed by
itself, outcome `fulfilled`, derivation `reported-paid`, neither tier looks for its answer and it
is not listed under `--unanswered`; with the owner's addresses, an open payment is shown as "you
owe" or "owed to you" (`owner_side`). An analysis stored before the fields reads as `unstated`,
so nothing closes until `summarize --redo-changed-prompt` has re-read it. Pinned by
`tests/test_m9c_index_reads_stated_fields.py`.

**Measured once (wave 122).** The four payment fixtures `fee_received`, `invoice_due`,
`deposit_refund_promised` and `refund_sent` cover every pairing of direction and state. On the
owner's run, `payment_state` was right on all four. `payment_direction` was reversed on
`invoice_due` and `refund_sent`. The values were renamed for what the sender does
(`sender_receives`, `sender_pays`), with the rule restated in those terms.

**Measured again ([wave 123](../waves/123-a-request-lived-only-as-a-to-do.md)).** At `8d6e18a`
all four fixtures passed, in the bench and in the fact tests.

**Checked on the archive (26 November).** The owner's re-run, counted in the index with read-only
SQL, no text. The index holds 545 payment records: `payment_state` `due` 377, `paid` 132,
`unstated` 36; `payment_direction` `sender_receives` 250, `sender_pays` 227, `unstated` 68;
`owner_side` filled on 82 (payer 54, payee 28) and empty on 463. `query --unanswered` leaves out
exactly the records with `payment_state = 'paid'` (`closed_by_itself_sql`,
`index/relations.py:221-223`, read by `_event_clauses` in `index/query.py`), so the 132 paid
payments are never listed.

A search for a payment not marked paid whose quote holds *erhalten*, *eingegangen*,
*zahlungseingang*, *gutgeschrieben*, *überwiesen*, *bezahlt* or *received* found 13 records, all
`due`. None says money arrived, as the owner read them: 4 are an invoice
being sent, 4 say that no payment has arrived, 4 are conditions ("once we have received…", "if you
pay in advance…") and 1 announces a future transfer. `due` is right on all 13.

**Limits of that check.** Only those seven words were searched; SQLite's `lower()` is ASCII-only, so
a quote written with a capital Ü was missed. A payment the model read as `due` or `unstated` that
says nothing of its payment in the words searched is not covered.

**Not a defect: an invoice with no later message.** The invoices the owner saw listed have no
message saying they were paid: they were paid by bank transfer, outside the archive. Listing them is
the decision of 9 November (every payment stays an obligation). The owner's note (`annotate`) closes
such an obligation when it says how it ended.

The check also found a second question, not part of this bug: the same payment may be listed once per
message. It is [bug 145](#145-a-payment-read-from-the-same-attachment-in-several-messages-is-listed-once-per-message),
measured on 26 November: mostly one attachment in several messages.

#### 140. The index declared only `documents` as a unit's inputs, so a mail attachment named like the pipeline's output was left out of search

**Severity:** Medium · **Status:** Fixed ([wave 116](../waves/116-what-each-module-left-was-still-on-the-list.md)) · **Location:** `src/email_to_disk/index/build.py` — the two `declared = …` lines that feed `_document_role`; `src/email_to_disk/index/unit_view.py` — `_declared_inputs` — found on 17 November while making `_document_role` share `analysable_inputs`' rule (module 7)

The stages count a file acquisition recorded under `documents` **or** `attachments` as an input,
by its name. The index's full-text build counted `documents` only. A mail attachment named like
something the pipeline writes (`summary_2021.md`) was read by the model, so its records were in the
index, but its text was marked generated and never entered search. `unit_view` used both lists
but compared full strings, a third reading.

**Fixed:** all three read one function, `archive/units.recorded_input_names`. The case that
disagreed is pinned in `tests/test_m7c_markdown_roles.py`, where it was a strict expected failure
until this change. The next `index` rebuilds every row, so `INDEX_VERSION` stays.

#### 123. `annotations.add` rewrites the file from the entries it parsed, so a hand-added field disappears

**Severity:** Medium · **Status:** Fixed ([wave 115](../waves/115-the-workshop-said-less-than-the-command-line.md)) · **Location:** `src/email_to_disk/archive/annotations.py` — `add`, `set_outcome`, `save` — filed from the [28 September review](../AUDIT-2026-09-28.md#rc16) (RC16)

A field added to `annotations.json` by hand, and a mistyped key, were dropped the next time the
workshop wrote a note.

**Fix.** Each note keeps the entry as the file held it (`Annotation.raw`), and a write replaces only
the fields whose value changed, so a note the write did not touch goes back exactly as read. The
file's unknown top-level keys survive every write, and an entry that cannot be read as a note
stays where it was; `load` now warns about such entries instead of dropping them from the index in
silence. Wave 114's refusal to write while an unknown `outcome` is in the file is kept. Pinned in
`tests/test_annotations_round_trip.py`.

#### 125. After a people edit, queries run on the stale index with no hint

**Severity:** Medium · **Status:** Fixed ([wave 115](../waves/115-the-workshop-said-less-than-the-command-line.md)) · **Location:** `src/email_to_disk/serve/http.py`; `src/email_to_disk/index/freshness.py` — filed from the [28 September review](../AUDIT-2026-09-28.md#rw7) (RW7)

The workshop's JavaScript never sent `reindex`, and nothing told the reader that the answer
predated the edit.

**Fix** (decided 16 November: shown, not rebuilt behind the owner's back). `index` records a digest
of `people.json` (meta `people_digest`), taken just before it reads the file; `GET
/api/index/state` compares it with the file now, so an edit from `corpus people` is caught too.
Every page shows a banner while they differ, with a Rebuild button (`POST /api/index`, under the
write lock), and checks again after every write and when the tab is shown. An index built before
the key reads as unknown and shows no banner. Pinned in `tests/test_serve_people_stale.py`; checked
live on a scratch archive.

#### 126. An out-of-order response in the people queue attaches an address to the wrong person

**Severity:** Medium · **Status:** Fixed ([wave 115](../waves/115-the-workshop-said-less-than-the-command-line.md)) · **Location:** `src/email_to_disk/serve/static/people.js` — filed from the [28 September review](../AUDIT-2026-09-28.md#rw8) (RW8)

A card's response carried no sequence check, so a slow response landed on whichever card was
showing.

**Fix.** Every card request takes a ticket (`fetchCard`), and its answer is applied only while it is
the newest, the card showing is the one it asked for, and the server's `card.name` matches;
anything else is dropped. Moving the cursor clears the old card at once. Pinned in
`tests/test_people_js.py::test_a_slow_card_answer_does_not_land_on_the_card_showing`, which answers
out of order under node.

#### 127. Destructive people actions have no confirmation or undo

**Severity:** Medium · **Status:** Fixed ([wave 115](../waves/115-the-workshop-said-less-than-the-command-line.md)) · **Location:** `src/email_to_disk/serve/static/people.js`; `src/email_to_disk/index/people_undo.py`; `src/email_to_disk/serve/http.py` — filed from the [28 September review](../AUDIT-2026-09-28.md#rw9) (RW9)

Single-key shortcuts fired on key repeat. Setting a kept person to "ignore" and back left a bare
stub, and no part of the UI called `/api/people/restore`.

**Fix** (decided 16 November: Undo, no dialogs). Every people write answers with an undo snapshot
(`people_undo.undo_snapshot`: what the write removed, where, and what it added), and the page offers
Undo (**U** on the queue) for the last write until the next one. Undo posts the snapshot to
`/api/people/restore`, which puts the entries back exactly (`apply_undo`) and refuses with 409,
writing nothing, when an entry it would remove has changed since. So "ignore, then Undo" brings back
the whole record, not a stub. Key repeat fires nothing, a key pressed while a write is in flight is
dropped, and no dialog is shown. Pinned in `tests/test_people_undo.py` (twenty actions undone
exactly) and `tests/test_people_js.py`.

#### 128. The Query UI's date fields accept any text and say nothing when they cannot read it

**Severity:** Medium · **Status:** Fixed ([wave 115](../waves/115-the-workshop-said-less-than-the-command-line.md)) · **Location:** `src/email_to_disk/serve/static/query.js`; `src/email_to_disk/index/query.py` — `date_refusal` — filed from the [28 September review](../AUDIT-2026-09-28.md#rw10) (RW10)

`05.03.2024` returned everything, unfiltered; `März 2024` returned nothing; neither showed a note.
The server and `corpus query` accepted the same text as a filter and compared it as text.

**Fix.** One rule: a date is `YYYY`, `YYYY-MM` or `YYYY-MM-DD` naming a real period. The page refuses
anything else in the field, with the expected form, and sends nothing; `query.date_refusal` refuses
it in `/api/query` (400), `/api/query/save` and a loaded saved query, and in `corpus query`
(exit 1), for `--since`, `--until`, `--said-since`, `--said-until` and `--as-of`. An `--as-of` with
a time is now refused too. Pinned in `tests/test_query_page_statements.py` and
`tests/test_query_date_refusal.py`; checked live.

#### 134. The Query UI leaves out the statements the CLI prints so an incomplete answer admits it

**Severity:** Medium · **Status:** Fixed ([wave 115](../waves/115-the-workshop-said-less-than-the-command-line.md)) · **Location:** `src/email_to_disk/serve/static/query.js` — filed from the [28 September review](../AUDIT-2026-09-28.md#rw6) (RW6)

The review found the UI showed none of `people_coverage`, `uncertain`, `overdue`, `off_channel` and
`grade`. It was taught the notes, role coverage and the hidden quoted copies at some point no page
records.

**Fix.** The page prints `render_text`'s statements word for word (`statementLines`): the people
line, on an empty answer too; `Nothing matched at grade …`; the overdue and uncertain counts; and,
under `--unanswered`, *possibly answered* with its candidates, notes marked *outcome not stated*, and
the **Refused** section ([wave 114](../waves/114-a-refusal-was-counted-as-an-answer.md)). The form
gains Grade and As of for `--unanswered`, sent as the CLI sends them and restored from a saved
query, which dropped both before. `render_json` gains `uses_mentions`. Pinned in
`tests/test_query_page_statements.py`, which renders one answer through `render_text` and through
the page and compares the lines, and `tests/test_query_page_unanswered.py`.

#### 143. A reply reporting the asked-for thing done could never close a request

**Severity:** Medium · **Status:** Fixed ([wave 123](../waves/123-a-request-lived-only-as-a-to-do.md)) · **Location:** `src/email_to_disk/index/relations.py` — `REPLY_REPORTING_KINDS` and tier 1 in `derive_relations` — found on 21 November from the relation fact tests in the owner's measurement of module 9 ([wave 122](../waves/122-the-model-read-the-direction-backwards.md))

`answered_request` asks for a signed agreement; the reply says "die unterzeichnete Vereinbarung
haben wir Ihnen heute, am 14.03.2024, zugesandt". The vocabulary files that sentence as `other`,
"an occurrence reported for the record", and the model did, on both arms. Only a decision, a
commitment or a payment answered a request (an appointment too, along a reply edge), so no reply
reporting the requested action could close it. At `534f9ed` the index paired the request with
the reply's other sentence, an earlier kickoff appointment, which `relate` rightly rejected; at
`d0fa110` no pair formed. Wave 123 put that down to the date check; that was wrong. The fixture's
two mails share one sender, so since wave 114 the speaker check refused every pair, and the
fixture's units have no date, so the date check never ran
([wave 124](../waves/124-the-fixture-answered-its-own-request.md)). `relate` itself confirmed this
exact pair, `de-sent-the-document`, in the fixed-pair bench. Three relation fact tests failed
for it, one of them on both arms because it expected a commitment, decision or payment.

**Fix (decided 21 November).** Along a reply edge, when nothing in the reply answers a `request`
by kind, the nearest `other` or `statement` in it that passes the date and speaker checks pairs
with the request as a `heuristic` candidate: possibly answered, put to `relate`, closed only by a
confirmed verdict. Tier 2 still runs for that request. `index` prints the count as `reported`.
Requests only: deadlines and commitments were not part of the decision.
`test_the_request_and_its_answer_are_both_extracted` accepts `other` and `statement` for the
reply, and `tests/test_index_relations.py::test_a_statement_answers_nothing` now asserts the
candidate and that the request stays unanswered. Pinned by
`tests/test_relations_reported_answer.py`.

### Low

#### 135. The workshop's HTTP layer needs hardening

**Severity:** Low · **Status:** Fixed ([wave 115](../waves/115-the-workshop-said-less-than-the-command-line.md); one item kept by decision) · **Location:** `src/email_to_disk/serve/http.py`; `src/email_to_disk/serve/bind.py`; `src/email_to_disk/index/unit_view.py` — filed from the [28 September review](../AUDIT-2026-09-28.md#rw11) (RW11)

The review listed eight: the body is read before the size cap and the Origin check; `text/html` was
served without a charset; a CRLF in a filename splits `Content-Disposition`; malformed JSON values
drop the connection; `HEAD` returns 404; a refused bind exits 0; the Origin/Referer gate fails open
when both are absent; and there is no `frame-ancestors`.

**Fix.** The gate and the size cap run before the body is read (`preflight`; a chunked body is 411).
Every text the pipeline writes is served with `charset=utf-8`, an attachment deliberately without.
`unit_view.content_disposition` replaces control characters and adds an RFC 6266 `filename*`. A
malformed value answers 400 naming the key, and any handler failure 500 with nothing from the
request in it. `HEAD` answers as `GET` without a body. A refused bind or a non-loopback address
exits 1 with the reason. Every HTML page carries `frame-ancestors 'none'` and `X-Frame-Options:
DENY`. **Kept by decision** (16 November, `DECISIONS.md` module 6): a write with neither Origin nor
Referer is accepted, because the owner calls the API from scripts; a foreign Origin or Referer is
refused, and both are pinned. Pinned in `tests/test_serve_hardening.py`; checked live on a loopback
socket.

### High

#### 114. Tier 1 closes an obligation with any complementary record in any later reply, whoever wrote it

**Severity:** High · **Status:** Fixed ([wave 114](../waves/114-a-refusal-was-counted-as-an-answer.md)) · **Location:** `src/email_to_disk/index/relations.py` — tier 1 and tier 2 — filed from the [28 September review](../AUDIT-2026-09-28.md#rq2) (RQ2)

The requester's own follow-up to their own request closed it, and a refusal (`decision`) counted as
an answer.

**Decided** (9 and 16 November): an answer is `responded | fulfilled | refused`; a refusal closes
the obligation and is reported as refused, never as answered. The outcome comes from the first
source that has one: the owner's note, `relate`'s verdict on the pair, after module 9 a
`decision`'s own yes or no, otherwise the kind.

**Fix.** Neither tier pairs a record with one its own speaker said, when both resolve to the same
person through `record_roles`; unknown on either side lets the pair through, as an undated pair is
let through to the graph, and `index` counts the pairs it did not make (`same speaker`). Every
relation row carries `outcome` (`relations.relation_outcome`): a confirmed verdict's own, else a
payment fulfils and anything else responded. `query --unanswered` reports a refused obligation in a
**Refused** section with what refused it, never among the answered or the unanswered; a note's
outcome outranks a relation's, and among relations a refusal outranks an answer. Until module 9 a
refusal inside a reply edge shows as responded. Pinned in `tests/test_relations_phase2.py` and
`tests/test_query_outcomes.py`.

#### 115. Tier 2's "shared person" is true of every pair of mails, so an unrelated message closes a request

**Severity:** High · **Status:** Fixed ([wave 114](../waves/114-a-refusal-was-counted-as-an-answer.md)) · **Location:** `src/email_to_disk/index/relations.py` — tier 2's shared-person predicate; `src/email_to_disk/index/query.py` — what closes an obligation — filed from the [28 September review](../AUDIT-2026-09-28.md#rq3) (RQ3)

The archive's owner is on every message, so "the two units share a resolved person" always held on
mail. In the review an unrelated message from a third party, 19 days later, closed a request, and
`--unanswered` then hid it and printed only a count.

**Fix.** Two parts. A candidate closes nothing until `relate` confirms it
(`relations.CLOSING_DERIVATIONS` is reply edges and confirmed verdicts): `query --unanswered` lists
the obligation marked **possibly answered**, with its candidates beside it. And tier 2 drops the
owner from "shared person" (decided 16 November): every IMAP account username that is an address,
plus the optional `owner_addresses` in `config.json` (`PipelineSettings.archive_owner_addresses`),
resolved to people through the address aliases. With no address known it drops no one, and `index`
says so on its `owner:` line. Pinned in `tests/test_relations_phase2.py` and
`tests/test_query_outcomes.py`.

#### 113. `query` prints no people-coverage line when nothing matched

**Severity:** High · **Status:** Fixed ([wave 113](../waves/113-a-date-its-own-quote-contradicted-was-filed-anyway.md)) · **Location:** `src/email_to_disk/index/query.py` — the empty-result path of `render_text` — filed from the [22 August audit](../AUDIT-2026-08-22.md#i2) (I2)

An empty answer is the one most likely to be believed, and it was the only one printed without a
denominator: a person query that found nothing did not say how many name mentions were resolved,
so "no one said this" could not be told from "this person was never resolved".
[Wave 26](../waves/26-a-task-is-not-an-obligation.md) left it.

**Fix.** The empty answer prints the same `People: N of M name mentions resolved …` line
(`_people_line`) as a full one, whenever the query names a person. Pinned in
`tests/test_index_dates.py::test_an_empty_person_answer_prints_people_coverage`; checked by hand
with `query --person Niemand` on a scratch copy of the synthetic mailbox.

### Medium

#### 118. Tier 2 opens its window at a deadline's due date, so an answer before it is missed and a late one accepted

**Severity:** Medium · **Status:** Fixed ([wave 114](../waves/114-a-refusal-was-counted-as-an-answer.md)) · **Location:** `src/email_to_disk/index/relations.py` — tier 2's window — filed from the [28 September review](../AUDIT-2026-09-28.md#rq4) (RQ4)

Tier 1 and `adjudicate._gap_days` had already fixed this confusion; tier 2 still opened its window
at the obligation's event date, which for a deadline is when it falls due.

**Fix.** The window opens at the obligation's *unit* date, when it was stated, and keeps its 90 days
and its cap of three. A unit with no date gets no window and is counted (`no window`); the event
date is not used in its place, because for a deadline it is the due date this bug was about. An
obligation whose own date is missing or contradicted now gets a window when its unit has a date.
Pinned in `tests/test_relations_phase2.py` and `tests/test_index_relations.py`.

#### 121. `--unanswered`'s notes count candidate edges as obligations, across the whole archive

**Severity:** Medium · **Status:** Fixed ([wave 114](../waves/114-a-refusal-was-counted-as-an-answer.md)) · **Location:** `src/email_to_disk/index/query.py` — the `--unanswered` notes — filed from the [28 September review](../AUDIT-2026-09-28.md#rq8) (RQ8)

One obligation with three candidates printed "2 obligation(s)". The notes counted the whole archive
whatever the filters, and said the obligations of rejected edges "are listed" when nothing was.

**Fix.** The notes count obligations, once each, inside the query's own scope (the list's filters,
the unit filters included), and say only what the answer shows: how many are possibly answered,
how many had a candidate `relate` rejected and are therefore unanswered, how many carry a note
that states no outcome, and how many were refused. Pinned in `tests/test_query_outcomes.py`; the
old code's wording was probed against the same fixtures.

#### 124. Any off-channel note closes the obligation it is attached to

**Severity:** Medium · **Status:** Fixed ([wave 114](../waves/114-a-refusal-was-counted-as-an-answer.md)) · **Location:** `src/email_to_disk/archive/annotations.py`; `src/email_to_disk/index/query.py`; `src/email_to_disk/serve/static/timeline.js` — the note form — filed from the [28 September review](../AUDIT-2026-09-28.md#rw5) (RW5)

The form had no outcome field, so "they refused" and "done" closed an obligation alike. The note's
date was free text and not validated.

**Fix** (decided: a note closes an obligation only when it states its outcome; 16 November: notes
written before stop closing). A note carries `outcome`, `responded`, `fulfilled` or `refused`
(`annotations.OUTCOMES`), and `outcome_at`; `annotations.json` is schema 2 and a version-1 file
reads as stating none. `corpus annotate --outcome` gives one to a new note, or sets it on an
existing one found by unit, file and quote (`--on` narrows), keeping its text; the workshop's form
and each stored note have the same choice. A note with no outcome closes nothing: `--unanswered`
lists its obligation with the note, marked *outcome not stated*. The date (`--on`, the form) must be
`YYYY`, `YYYY-MM` or `YYYY-MM-DD`, checked on write by the CLI and by the server; a stored note with
another date still loads. Pinned in `tests/test_annotation_outcomes.py`.

#### 132. `index` and `query --unanswered` still count obligations differently

**Severity:** Medium · **Status:** Fixed ([wave 32](../waves/32-the-older-absence-was-the-weaker-of-two-commands.md), [wave 114](../waves/114-a-refusal-was-counted-as-an-answer.md)) · **Location:** `src/email_to_disk/index/build.py` — `index`'s summary; `src/email_to_disk/index/relations.py` — `count_open` — filed from the [22 August audit](../AUDIT-2026-08-22.md#l6) (L6)

The audit found four overlapping surfaces answering "what went unanswered". Wave 32 folded them into
`query --unanswered`; `index`'s summary still counted obligations of every grade, by a different
closing rule.

**Fix.** The summary prints the all-grade total, then, at `query --unanswered`'s floor (verified,
quoted copies counted at their original), what closed each obligation (a note, a reply edge,
`relate`), how many are unanswered, and how many of those are possibly answered.
`relations.count_open` and `query` read one closing rule (`closed_by_relation_sql`,
`closed_by_note_sql`), and `test_count_open_agrees_with_query_unanswered` pins that the two
numbers are equal. The summary says *closed by*, not *answered*, and does not split refusals out;
`query --unanswered` does.

#### 120. The timeline files year-only and non-ISO dates under a fake month that becomes the default view

**Severity:** Medium · **Status:** Fixed ([wave 113](../waves/113-a-date-its-own-quote-contradicted-was-filed-anyway.md)) · **Location:** `src/email_to_disk/index/timeline.py`; `src/email_to_disk/serve/static/timeline.js` — filed from the [28 September review](../AUDIT-2026-09-28.md#rq7) (RQ7)

Such records went under a month called `undated`. It sorted last, so it was what opened first, and
its records could not be reached from the real undated block. A month over `MONTH_CAP` (80) showed
80 records with no note that more existed.

**Fix.** The timeline groups by `index/dates.period_key` of the filed date: a year-only record is
a group of its own, `2024 · month unknown`, at the start of its year, and a month-only record sits
in its month marked as known to the month. A non-ISO or contradicted date
([bug 107](analysis.md), [bug 130](index-and-chat.md)) goes to the real undated block, with its
date shown as written. The default view opens the latest real month, never the undated block. A
capped month says how many records it leaves out and gives the `corpus query --since … --until …`
that lists them all. Pinned in `tests/test_index_dates.py` (the `timeline` tests from
`test_a_non_iso_date_goes_to_the_real_undated_block` to
`test_a_capped_month_says_how_many_more_and_how_to_see_them`).

#### 133. A unit with no record is not found by a date filter, and `--verified-only` drops hits that have no records

**Severity:** Medium · **Status:** Fixed ([wave 95](../waves/95-the-record-knew-who-sent-the-message-not-who-wrote-the-sentence.md), [wave 113](../waves/113-a-date-its-own-quote-contradicted-was-filed-anyway.md)) · **Location:** `src/email_to_disk/index/query.py` — the date and `--verified-only` filters — filed from the [28 September review](../AUDIT-2026-09-28.md#rq9) (RQ9)

The review found that date filters used only the event date, and that `--verified-only` meant "the
unit has at least one verified record", so knowledge units and text hits without records vanished.
Wave 95 fixed the date half for units with records.

**Fix** (decided: a unit with no dated record is found by its send date, with a note saying so,
and `--verified-only` keeps hits that have no records, labelled as such). When the only record
filters are `--since`/`--until` or `--verified-only`, a unit holding no record is matched by its
send date (`_recordless_units`); it is shown with `matched by its send date: no record in it is
dated`, and a note counts such units. `--verified-only` narrows records and keeps a unit with none,
shown as `no records: found by its own text or metadata`. Any other record filter (`--kind`,
`--unanswered`, a role, `--date-check`) still needs a record. Pinned in
`tests/test_index_dates.py`, from `test_a_unit_with_no_dated_record_is_found_by_its_send_date` to
`test_verified_only_still_drops_a_unit_whose_records_all_failed`; checked by hand on a scratch
copy of the synthetic mailbox.

### Low

#### 131. A person merged across three addresses on one domain can have their name demoted to an organisation's

**Severity:** Low · **Status:** Fixed ([wave 114](../waves/114-a-refusal-was-counted-as-an-answer.md)) · **Location:** `src/email_to_disk/index/people.py` — `_demoted` — filed from the [28 September review](../AUDIT-2026-09-28.md#rq11) (RQ11)

A person merged in `people.json` across three addresses on one domain could have the name from their
headers treated as the domain's organisation name.

**Mechanism and fix.** The domain rule counted addresses even when one identity alone used the
name, so one person's three addresses read as three people sharing a name. Both demotion rules now
need at least two identities to share it; the domain rule still counts addresses once they do, as
[wave 26](../waves/26-a-task-is-not-an-obligation.md) intended. Pinned in
`tests/test_index_people.py`, reproduced there before the fix.

#### 130. An unreadable model date is stored raw and compared as text

**Severity:** Low · **Status:** Fixed ([wave 113](../waves/113-a-date-its-own-quote-contradicted-was-filed-anyway.md)) · **Location:** `src/email_to_disk/index/build.py`, `src/email_to_disk/index/query.py`; the rule is `src/email_to_disk/index/dates.py` — filed from the [28 September review](../AUDIT-2026-09-28.md#rq10) (RQ10)

"unbekannt" and "Anfang März" were kept as they came and compared as strings, so they matched
`--since 2025-01`.

**Fix.** The index stores beside the raw `date` the date that files the record,
`all_events.date_filed`: the date when it is one `parse_date` reads and its quote does not
contradict it ([bug 107](analysis.md)), NULL otherwise. Every date filter, the sort, the overdue
mark and the timeline read `date_filed`; `date` is still shown as written. A date filter says how
many records count as undated and why. `analysis.json` keeps the model's text unchanged. Pinned in
`tests/test_index_dates.py::test_an_unreadable_date_does_not_match_a_date_filter` and
`::test_the_date_filter_note_counts_the_unreadable_dates`.

### High

#### 116. WhatsApp messages are kept in file order, and no page decides whether they should be sorted

**Severity:** High · **Status:** Fixed ([wave 86](../waves/86-a-one-letter-change-was-still-a-verified-quote.md), [wave 112](../waves/112-a-system-note-had-a-name-and-a-late-message-stayed-late.md)) · **Location:** `src/email_to_disk/acquire/chat/whatsapp.py` — filed from the [22 August audit](../AUDIT-2026-08-22.md#a4-chat) (A4-chat)

The audit found that day-first or month-first was decided per line, so one export was parsed in two
calendars at once, and that WhatsApp messages were never sorted.

**Fixed so far.** The date order is decided once per file (the 28 September review's RC4).

**Decided, 15 November:** WhatsApp messages are sorted by time. Messages with the same timestamp
keep their order in the file, so the sort changes nothing an export already has in order.

**Fixed** (15 November 2026), as decided. `whatsapp._in_time_order` sorts by the instant, not the wall clock, and Python's sort is stable, so ties keep file order and an export already in order comes back unchanged. The autumn's repeated hour needs one rule of its own (`_second_pass`): a WhatsApp time states no offset, so inside that hour a time earlier than one already seen marks it and every later time in the hour as the second pass. File order is the only evidence there; the cost is that a message genuinely written out of order inside that one hour is read an hour later. Pinned in `tests/test_chat_ios_notes_and_order.py` (`TestTimeOrder`), and `test_chat_whatsapp.py::test_a_german_export_reads_exactly_as_before`, whose input is out of order on purpose, now expects time order with every stamp, sender and text unchanged. Only an export that was out of order changes: its bodies, burst boundaries, anchors and fingerprint move, and one `import-chat --refresh --reparse` heals it (`test_an_archive_imported_before_is_healed_by_one_reparse`).

### Medium

#### 117. A folder of several WhatsApp exports imports only the first, and a system note with a colon invents a sender

**Severity:** Medium · **Status:** Fixed ([wave 111](../waves/111-the-text-the-model-read-was-not-the-text-that-was-there.md)) · **Location:** `src/email_to_disk/acquire/chat/importer.py`; `src/email_to_disk/acquire/chat/whatsapp.py` — filed from the [28 September review](../AUDIT-2026-09-28.md#rc18) (RC18), whose second half is the [22 August audit](../AUDIT-2026-08-22.md#a5-chat)'s A5-chat

A folder holding several WhatsApp `.txt` exports imports the first and says nothing of the rest.
A system note containing ": " is read as a message, so "Anna hat den Gruppennamen geändert zu"
becomes a participant: the case the parser's own docstring says must not happen.

**Fixed** (13 November 2026), as decided. A system note is recognised by German and English phrase lists, `whatsapp.SYSTEM_NOTE_PHRASES`, matched only against the words before a line's first ": ", never against a message's text, so "Anna: Bob hat die Gruppe verlassen: schade" stays Anna's. A phrase is added there with a case in `tests/test_chat_text_integrity.py`'s `SYSTEM_NOTES`. A folder holding several `.txt` files counts only those holding a WhatsApp header as exports; with more than one, `import-chat` refuses, names every one, and says how to import one (`SeveralExportsError`), so a text attachment beside an export is not a second export. A conversation whose first eight messages hold such a note gets a new fingerprint and needs `import-chat --refresh --reparse`.

**And iOS** (15 November 2026, [wave 112](../waves/112-a-system-note-had-a-name-and-a-late-message-stayed-late.md), decided by the owner). An iOS export files some notes under the group's or the contact's name (`Projektgruppe: <U+200E>Anna hat die Gruppe erstellt`, and the end-to-end encryption note in a one-to-one chat). Such a line is a note when three things hold (`whatsapp._note_under_a_name`): the export's own U+200E mark straight after *that sender's* colon, a note's words, and neither an attachment nor a deleted message, which iOS marks too and which stay their sender's. A person who types a note's words has no mark and stays the sender. Pinned in `tests/test_chat_ios_notes_and_order.py` (`TestANoteUnderAName`). Nearly every iOS export opens with the encryption note, so nearly every one gets a new fingerprint, healed by the same re-parse. Not checked against real iOS exports in other locales.

### Low

#### 129. A continuation line shaped like `[..] Name: …` makes `speaker_of_quote` name that person

**Severity:** Low · **Status:** Fixed ([wave 111](../waves/111-the-text-the-model-read-was-not-the-text-that-was-there.md)) · **Location:** `src/email_to_disk/acquire/chat/importer.py` — `speaker_of_quote` — filed from the [28 September review](../AUDIT-2026-09-28.md#rc22) (RC22)

A line inside someone else's message that looks like a message header is read as one, so the quote
is attributed to the name on it.

**Fixed** (13 November 2026), as decided, with [wave 99](../waves/99-a-chat-a-scanned-letter-and-a-web-page-shared-one-day-folder.md)'s Telegram date line. When a body is written, a line of a message's text that begins with a bracketed minute (`[YYYY-MM-DD HH:MM]`), or is a context marker line, gets one more backslash in front, and every reader removes exactly one (`acquire/chat/body_lines.py`). It is reversible, visible and adds no invisible character, and a body that needed no escape is written byte for byte as before. `speaker_of_quote` takes no name from an escaped line, and a Telegram fingerprint computed from bodies now equals the export's. Pinned in `tests/test_chat_text_integrity.py` and `tests/test_chat_spans.py`. A body holding such a line changes once, in the same `--refresh --reparse` as bug 117. The marker half of the escape is what closes [bug 137](analysis.md).

### High

#### 86. `import-chat --refresh` cannot apply a parser fix: it calls the same export "a different conversation", and the stale digest outlives the units

**Severity:** High · **Status:** Fixed ([wave 88](../waves/88-a-re-import-copied-the-history-it-meant-to-correct.md)) · **Location, as filed:** `src/email_to_disk/acquire/chat/importer.py` — `conversation_fingerprint` (~175), the guard in `run_chat_import` (`agreed = on_disk == {fingerprint} and in_state in ("", fingerprint)`, ~913-945), `remember_fingerprint` (~344) — found while applying [wave 86](../waves/86-a-one-letter-change-was-still-a-verified-quote.md)'s chat fixes to an archive imported before it

**Mechanism.**

- `conversation_fingerprint` digests `(sent_at to the minute, sender, text)` of the first
  `FINGERPRINT_MESSAGES = 8` *parsed* messages. Its docstring promises "which chat, not which
  rendering … rewriting the rendering is precisely `--refresh`'s legitimate job".
- A parser correction changes exactly those fields. Wave 86 does it in four ways:
  - it stops pasted date lines becoming WhatsApp messages
    ([RC5](../AUDIT-2026-09-28.md#rc5));
  - it re-dates US exports ([RC4](../AUDIT-2026-09-28.md#rc4));
  - it makes a forward's forwarder its sender ([RC2](../AUDIT-2026-09-28.md#rc2));
  - it keeps media-only Telegram messages ([RC1](../AUDIT-2026-09-28.md#rc1)).
- So the guard refuses the whole refresh with `refuse_refresh`'s "holds a different
  conversation".
- `remember_fingerprint` "Only ever fills a gap", so `chat_state.json` keeps the old digest even
  after every unit of the conversation has been deleted and re-imported.

**Evidence** (lead, 29 September). A synthetic `Chat Anna/_chat.txt`:

```
12.03.24, 14:32 - Anna: Termine:
15.03.24 10:00 Zahnarzt
20.03.24 08:30 Treffen
Bitte bestaetigen
12.03.24, 14:40 - Bob: ok
13.03.24, 09:00 - Anna: Danke
```

1. Imported with the pre-wave-86 tree (`git archive f90ed70`): 5 messages, 4 units, digest
   `b21c2bd293c1`. Two of the units are misdated bursts made of pasted lines, with no sender:
   `2024-03-15_1000_Chat_Anna_0002_…` and `2024-03-20_0830_Chat_Anna_0003_…`.
2. `run_chat_import(..., refresh=True)` with the current tree: *Refusing --refresh for 'Chat
   Anna': … holds a different conversation … stored fingerprint(s) b21c2bd293c1, this export
   03124e386631*. Nothing written.
3. A plain re-import with the current tree adds 2 correct units beside the 4 old ones, making 6.
   `chat_state.json` still holds `b21c2bd293c1`.
4. Delete every unit of the conversation and import again: 2 units. Then `--refresh` of the
   same file is refused again: *stored fingerprint(s) 03124e386631, b21c2bd293c1, this export
   03124e386631*.

Reported by the wave-86 chat agent and **not re-run by the lead**: a refresh that *is* allowed
(first eight messages unchanged) rewrote segments 1–2 of the new segmentation in place and left
the old segments 3–4, still holding fake messages.

**Not a regression.**

- The guard and the fill-only `remember_fingerprint` date from `edb3b0c` (wave 20, audit
  [A1-chat](../AUDIT-2026-08-22.md#a1-chat)). Wave 86 changed only `_MESSAGE_LINE_RE` near them,
  to read the forward marker.
- Wave 86 is the first change to what the parsers return for text already imported, so this is
  the first time the guard has met a legitimate re-parse.
- Established by running the import on the pre-wave-86 tree and the refresh on the current one.

**Contradicts:**

- the digest's own docstring, quoted above;
- wave 86's advice for an existing archive, which holds only for conversations whose first
  eight messages read the same;
- `README.md`: "`import-chat --refresh` rewrites the affected bursts in place instead of making
  second copies of them".

Related: [RC6](../AUDIT-2026-09-28.md#rc6), a burst's identity keyed on "Segment i of N".

**Fix, as options.**

1. **An explicit re-parse** (recommended), e.g. `--refresh --reparse`; the name is open.
   - It prints both digests and, per segment, the old and new message counts.
   - It proceeds only when asked, then replaces the digest in `chat_state.json` and in every
     unit.
   - It removes, or moves aside, segments past the new count together with their
     `analysis.json`, listing each one.
   - Precedent: the refusal already prints both digests; `import-imap --full` and
     `convert --force` are the tree's explicit re-do flags.
   - Best done together with RC6's identity, so a burst is keyed on its first message rather
     than on its position.
2. **Fingerprint what a parser cannot change**, such as the export's raw opening header lines.
   This survives parser fixes, but it needs a migration for every stored digest, and the
   bodies-only reconstruction that pre-fingerprint archives rely on cannot produce it.
3. **Accept a partial match**, e.g. k of 8 opening messages agreeing on minute and sender.
   This is fuzzy, and against the person model's and the verifier's rule. Not recommended.

**What must not change.** A genuinely different conversation unpacked under the same folder name
is still refused, and a refusal still writes nothing.

**Acceptance check.** In `tests/test_chat_importer.py`, write units and a `chat_state.json`
carrying the digest of the old five-message parse of the export above, then assert:

- (a) `--refresh` alone still refuses, and now says a re-parse is the likely cause;
- (b) the re-parse flag rewrites the bursts, removes the two misdated ones, and leaves
  `chat_state.json` holding `conversation_fingerprint` of the current parse;
- (c) a following plain `--refresh` succeeds with nothing to change.

**Pages to update when fixed:**

- this entry;
- wave 86's "For an existing archive" and "deliberately left alone";
- `README.md`'s `--refresh` paragraphs;
- the status banner of [the 28 September review](../AUDIT-2026-09-28.md).

**Fixed** by option 1, as [DECISIONS #33](../DECISIONS.md) (a), together with RC6's identity
([wave 88](../waves/88-a-re-import-copied-the-history-it-meant-to-correct.md)):

- `import-chat --refresh --reparse` prints both digests and what happens to each burst.
- It rewrites matched bursts in place and moves the rest aside, with their `analysis.json`,
  into `.superseded-reparse-<key>-<digest>/`. Nothing is deleted.
- It replaces the digest in `chat_state.json` and in every remaining unit. The old digest is
  kept as `replaced_fingerprint`.
- `--dry-run` shows the plan only.
- A refused `--refresh` now names the re-parse.
- A burst is found by the minute it begins, not by "Segment i of N".

What must not change still holds. `--reparse` refuses an export in which nobody who spoke before
speaks, or one that begins bursts of one stored parse and none of another's. Every refusal
writes nothing.

The acceptance check lives in `tests/test_chat_reparse.py::TestBug86` rather than
`test_chat_importer.py`, and runs on the export above. Its digests are the ones in the evidence:
`b21c2bd293c1` for the old parse, `03124e386631` for the current one. (a), (b) and (c) pass, and
(b) moves exactly the two misdated units. Step 4 of the evidence has its own test: a digest that
outlived deleted units is replaced by the re-parse.

#### 57. `import-chat --refresh` gave a burst its `message_id` only when its body happened to change

**Severity:** High · **Status:** Fixed · **Location:** `src/email_to_disk/acquire/chat/importer.py` (`import_segment`) — found by running [feature 33](../features/33-chat-replies-and-repeated-messages.md) on the owner's archive

A chat unit joins the reply graph through two metadata fields, `message_id` and `in_reply_to`, and
`threads.py` resolves an edge only when it can find a unit *owning* the id being pointed at. The
importer wrote both fields at the same moment it wrote the body — inside the branch that runs when
the body has changed.

**The target of a cross-segment reply is exactly the burst least likely to change.** It contains the
message being answered, not the reply, so nothing in its rendering moves, so it was returned as
`already_present` before any metadata was written. Every edge pointing at it then resolved against
nothing and was recorded as *dangling*.

Measured on the owner's archive, after the refresh that was supposed to deliver the feature:

```
rows with a parent 146          # all mail
   in-reply-to 134   references 12   dangling 36   root 1202
chat units with a message_id: 36 of 962
   dangling chat parent: chat:1fb30878:message4230
   dangling chat parent: chat:1fb30878:message4714
   dangling chat parent: chat:1fb30878:message7213
```

Three cross-segment edges, three dangling, **zero** chat edges in the graph. The feature reported
success and delivered nothing to the thing it was built for.

**The fix separates the two writes, and the separation is free.** `_sources_changed_since_analysis`
stats `*.md` and the body file — `unit_metadata.json` is not among them. So a burst whose body is
already correct can have its metadata brought up to date at no cost: nothing is re-analysed, and
`--refresh` now reports the two kinds of write separately. `_metadata_needs_update` keeps a refresh
over an already-current archive from rewriting 962 identical files and calling it work, and the
metadata-only path keeps the stored `documents` list rather than regenerating it from a segment that
copied no media — which would have dropped every attachment the first import brought in.

**Confirmed fixed against the owner's archive.** The second refresh: 0 bodies rewritten, 656
metadata-only, and all 692 bursts of the conversation now carry a unit id. `threads` went from 3
dangling chat rows and 0 chat edges to 3 chat `in-reply-to` edges and 0 dangling — and 5 obligations
moved from "nothing after" to answered by a stated edge.

**What it cost to find.** The run that exposed it was read as a *result*: 3 cross-segment edges,
therefore 3 graph edges, therefore a tiny but real gain. The graph had none. Entry 56 below is why
that was not visible.

---

#### 84. `--draft` after deleting people.json wrote an empty file because the index still named those stubs

**Severity:** High · **Status:** Fixed · **Location:** `src/email_to_disk/index/people_draft.py` (`mention_counts`, `run_people`) — found on the first archive that drafted, indexed, then deleted `people.json`

`query --unresolved-people` lists `unknown` and `ambiguous` only. Wave 59's `--counts` and `--ignore-below` took their mention numbers from that listing. Indexing a `{name, aliases: [itself]}` stub sets `mentions.resolution = 'manual'`, so the string leaves the listing. `--ignore-below` then could not see the junk tail; a deleted `people.json` followed by `--draft` wrote 0 people and looked like success. The strings were still people in `.index.sqlite3`.

Pinned by `test_ignore_below_still_moves_stubs_after_they_were_indexed` and `test_redraft_after_deleting_people_json_warns_until_the_index_is_rebuilt`. Closed as [wave 60](../waves/60-the-stubs-were-still-people-after-the-file-was-gone.md).

---

#### 85. A review spelling on List could not merge into the kept person, and Apply status did not make it a stub

**Severity:** High · **Status:** Fixed · **Location:** `src/email_to_disk/index/people_edit.py` (`set_status`) and `src/email_to_disk/serve/static/people.js` (`mergeCandidates`, list Merge) — found on the people list with one kept row and extra review/stub spellings of the same person

The list merge picker kept `row.kind !== "person"`, so a review row never appeared next to Merge. Merge always sent `source: clicked, target: open`. Opening the review and clicking the kept person therefore asked `merge_names` to absorb a person *into* a review spelling, which it refuses (`"Merge into a person who is already in people.json."`). Apply status to stub only ran `_unkeep_person` (people rows) and `_topic_to_stub`; a review is in neither, so the write returned `"That name is not in people.json."` Save does not send status. After a status that did write, the editor looked up `name` *and* the previous status and closed.

The list picker now includes review rows. If one side is kept, that person is the merge target. `set_status(..., "stub")` lifts a review (or distinct, or collective) into an unedited stub. The editor rebinds to the row by name so the new status stays on screen. Pinned by `test_set_status_review_to_stub_puts_the_spelling_in_people` and `test_status_moves_review_to_a_stub_through_the_workshop`. Closed as [wave 76](../waves/76-a-review-spelling-could-not-join-the-person.md).

---

### Medium

#### 93. Two conversations that share a name were one conversation to `import-chat`

**Severity:** Medium · **Status:** Fixed ([wave 100](../waves/100-two-chats-called-anna-were-one-conversation-to-the-importer.md)) · **Location, as filed:** `src/email_to_disk/acquire/chat/importer.py` — `load_chat_state` / `frozen_threshold(state, name)` / `stored_fingerprint(state, name)`, `stored_bursts(storage, conversation.name)`, `refresh_agrees` — found while reviewing the archive layout that files a WhatsApp and a Telegram chat in trees of their own

**Mechanism.** `read_conversation` names a conversation after its directory, and import-chat
keyed everything it reads of its own past by that name: the frozen threshold and fingerprint in
`chat_state.json`, and every unit whose `unit_metadata.json` says `conversation == name`. A
WhatsApp "Anna" and a Telegram "Anna" were therefore one conversation to it:

1. Both imported. The second was cut at the first's frozen threshold.
2. `--refresh` of either was refused: "holds a different conversation from the 6 unit(s) already
   imported under that name", listing both digests.
3. A plain re-import of either reported the other's 3 units as matching "no burst of this export"
   and suggested `--refresh --reparse --dry-run`. The re-parse was refused by its fingerprint
   guard, whose advice to re-import from a directory with a distinct name would have filed a
   second copy.

It failed safe: nothing was written. `main` behaves the same way with both at the archive root.

**Fix.** A burst recording another messenger, or another fingerprint when this export begins none
of the bursts recording it, is another conversation's. A burst recording no fingerprint stays
ambiguous, and a group this export begins is still this conversation read differently (bug 86).
`chat_state.json` keeps an entry per conversation and finds it by evidence, not by name. The
`--refresh` guard reads this conversation's burst for a segment another claims too. The guards
that refuse on another conversation stay. `tests/test_chat_same_name.py` is the acceptance check:
both import, `--refresh` of each goes through, and neither re-import mentions the other, for two
messengers and for one.

---

#### 56. The index report printed the unit count under the label "reply edges"

**Severity:** Medium · **Status:** Fixed · **Location:** `src/email_to_disk/index/build.py` (`_insert_threads`, `format_report`)

`threads` holds **one row per unit** — every unit gets one, parent or not, because a root is a fact
worth storing. `_insert_threads` returned the number of rows it wrote, and the report printed that
number as `reply edges`.

So the line was the unit count, exactly, in every run that has ever been taken:

```
  units              1384
  reply edges        1384      # 146 units actually have a parent
```

It has been wrong since the index shipped in wave 17, and it is the reason bug 57 was invisible:
the count cannot move when a reply edge is added, because it never counted edges. The advice given
to the owner alongside the refresh — *"watch the reply edges line, expect +3"* — was advice to watch
a number that is structurally incapable of changing.

**Fixed** by counting the three populations separately: rows, resolved edges, and dangling ones. The
report now reads `reply edges 146 (of 1384 unit(s))` with the dangling count on its own line, so a
stated reply whose parent this archive does not hold is neither counted as an edge nor silently
folded into the roots.

**Confirmed fixed against the owner's archive:** `reply edges 149 (of 1384 unit(s))` with
`dangling 33` on its own line — numbers that moved when edges were added, which is the entire point.

**The pattern.** [Wave 18](../waves/18-the-batch-and-the-judge.md) is a wave-long argument about
instruments that measure something other than what they appear to. This is one more, and the
cheapest kind: a correct number under a wrong label.

#### 73. `--until` with a partial date excluded the period it named

**Severity:** Medium · **Status:** Fixed, verified in current source

`query` compared event dates as ISO text. `--since 2024-01` includes January because a full day
is greater than the prefix. `--until 2024-12` used `date <= "2024-12"`. `"2024-12-15" <= "2024-12"`
is false, so December dropped out. `--since 2024-01 --until 2024-12` returned eleven months.
The same comparison dropped a time on the named day: `--until 2024-12-15` excluded
`2024-12-15T09:30`.

Current source cuts `--until` at `exclusive_after` of the argument — `2024-12` → `2025-01`,
`2024-12-15` → `2024-12-16` — with `date <` that bound. `--since` is unchanged. An unreadable
`--until` keeps `<=` rather than inventing a calendar. Pinned by
`test_until_a_partial_month_includes_that_month` and
`test_until_a_day_includes_times_on_that_day`. Closed as
[wave 44](../waves/44-the-until-excluded-the-month-it-named.md) (audit I3).
