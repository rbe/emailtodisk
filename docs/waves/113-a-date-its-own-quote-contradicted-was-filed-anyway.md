# A date its own quote contradicted was filed anyway

Wave 113: module 4 of the owner's 9 November queue, verification and dates. Nothing here calls the
model: an archive gets all of it from `reverify`, `render` and `index`. It closes bugs
[107](../bugs/analysis.md) (the 28 September review's RV5), [108](../bugs/analysis.md) (RV7),
[110](../bugs/analysis.md) (RV10), [120](../bugs/index-and-chat.md) (RQ7),
[130](../bugs/index-and-chat.md) (RQ10), [133](../bugs/index-and-chat.md) (RQ9's open parts),
[113](../bugs/index-and-chat.md) (the 22 August audit's I2) and [104](../bugs/extraction.md)
(EXT-3's leftovers), and files [bug 138](../bugs/extraction.md), found on the way. Part of the
development log split described in [`docs/waves/README.md`](README.md).

---

Verification proved that a quote is in its source and said nothing about the date the model put
beside it. An event quoting "am 12.07.2024" dated `2024-12-07` was verified and filed under
December, and nothing anywhere could tell. The other defects here sat on the same path from a
record's date to where it is shown:

- `report` and `query --unanswered` called `2024-07` overdue on 2 July, because a partial date was
  compared as its first day.
- "unbekannt" and "Anfang März" were stored as dates and compared as text, so they matched
  `--since 2025-01`. The workshop's timeline filed them, and every year-only date, under a month
  called `undated` that sorted last and so opened first, and cut a full month at 80 records
  without saying so.
- A unit with no record could not be found by a date at all, and `--verified-only` dropped every
  hit that had no records to be verified.
- An empty person query printed no people coverage, so "no one said this" read the same as "this
  person was never resolved".
- The schema 2→3 migration stamped an exact match on verdicts the old fuzzy matcher had given, and
  nothing told the archive to re-measure them.
- `report` and `load_unit` still disagreed about a `NOTES.MD` and about a body with no UTF-8 in it.

## What changed

- **The date check** (bug 107, the owner's three choices of 15 November). `verify_analysis` sets
  `Event.date_check` on every event: `confirmed` when a date its quote states agrees with `date`,
  `contradicted` when the quote states a comparable date and none agrees, `absent` otherwise, and
  `""` in a file stored before the check. The forms read live in `analysis/quote_dates.py`, so
  `verify.py` stays language-neutral: digit dates (`12.07.2024`, `12.07.`, `2024-07-12`) and
  German and English month names (`12. Juli 2024`, `July 12th, 2024`, `Juli 2024`), from lists
  that can be extended. Dates are compared at the event's precision on the parts both state. A
  slash date, a bare month name and a bare year are not read; a two-digit year is read as no
  year; a date joined to another by a range or a list ("12.-14.07.2024") can confirm and never
  contradicts. Each rule leans the same way: a form not read can only miss a contradiction, never
  invent one. The verdict is untouched: a contradicted event stays, verified, because its quote is
  in the source.
- **Filed, not shown.** A record's `date` is always shown as the model wrote it. What files it is
  separate: `schema.filed_date` for what reads `analysis.json` (the unit summary, the timeline
  shards, `report`'s obligations), and `all_events.date_filed` in the index, the date when it is
  ISO and not contradicted and NULL otherwise (`index/dates.py`, bug 130). Every date filter,
  sort, overdue mark, timeline group and tier-1/tier-2 relation window reads the filed date. A
  contradicted date is shown with `⚠️ contradicts its quote` and is in the undated block;
  `query --date-check` selects by the check, and a date filter's note says how many records count
  as undated and why. A date a human amends resets the check, so the model's verdict is never
  shown on a human's date.
- **Overdue** (bug 108). `conversations.period_over` cuts at `schema.exclusive_after`, and
  `report` and `query --unanswered` both call it: `2024-07` is overdue from 1 August, `2024`
  from 1 January 2025. A contradicted date is never overdue.
- **The workshop's timeline** (bug 120). A year-only record is a `2024 · month unknown` group at
  the start of its year, and a month-only one sits in its month marked as known to the month. The
  undated block is the real one, holding non-ISO and contradicted dates too, and the default view
  opens the latest real month. A capped month says how many it leaves out and gives the
  `corpus query --since … --until …` that lists them.
- **Units with no record** (bug 133, decided). A date filter finds a unit with no record by its
  send date, labelled `matched by its send date`, with a note counting them; `--verified-only`
  keeps such a unit, labelled `no records`. Any other record filter still needs a record.
- **People coverage on an empty answer** (bug 113). A person query that finds nothing prints the
  same `People: N of M name mentions resolved` line as one that finds something.
- **The migration** (bug 110). Every migrated record's overlap is unmeasured, and a run that loads
  a verified record with an unmeasured overlap says once that `corpus reverify` re-checks it.
- **One definition of what a stage reads** (bug 104). `storage.analysable_inputs` yields every
  input in a folder; `load_unit` reads all of it and `report.has_analysable_text` asks for the
  first, so they cannot disagree. A `.md` is Markdown in any case, for `translate` too.
- **`report` counts the check.** Under *Dates*, how many ISO dates their own quote contradicts,
  and how many were never checked, with "run `corpus reverify`" beside the second.

`date_check` is in the stored schema and not in what the model answers in, so `prompt_id` does
not move and no analysis looks stale: tests pin both. `SCHEMA_VERSION` stays 7, because a file
without the field reads as never checked; `INDEX_VERSION` is 13.

Three agents built it, with disjoint files: the analysis side, the index side and the input rule.
Two were sent back: the index agent to test the relations change and to give `query --unanswered`
the same overdue cut, and the input agent to make `translate` find a `.MD`. Each change was read by
hand, the date reader probed with fresh quotes, and the full suite run on the whole tree. On a
scratch copy of the synthetic mailbox with one planted analysis, `reverify` set the check on a file
stored without it, `render` moved the contradicted event to `timeline/undated.md`, and `query`
showed it marked, matched a unit with no record by its send date, kept it under `--verified-only`,
called `2024-07` overdue on 1 August and not on 2 July, and printed people coverage on an empty
person query. Every fix is pinned by tests that fail on the old code, named in each bug entry.

## What an archive needs

No model call. In the owner's archive run ([`DECISIONS.md` → Next](../DECISIONS.md#next)):
`reverify`, which checks every stored event's date and re-measures migrated verdicts, then
`render` and `index`. Until `index` runs, `query` refuses the version-12 index. A unit analysed
again by `summarize` is checked as it is written.

## What it deliberately left alone

- **A reference date in the quote.** A quote that names another date beside the event's own ("the
  letter of 12.07.2024; the reply is due 14 days later", dated by the model as the deadline) reads
  as a contradiction, and the event is filed as undated with its date marked. The owner chose to
  flag contradictions only; how often this happens in a real archive was not measured, because no
  real data was used. `report` gives the count after `reverify`.
- **A number shaped like a date.** "Version 3.12.2024" or "Artikel 1.2.2024" reads as a date. Only
  a number with a digit or a dot directly before or after it ("1.250.000") is excluded.
- **`relate`.** The index's relation windows read the filed date, but `analysis/adjudicate.py`
  still reads the model's raw date. It is queued as module 5's first question.
- **Bug 138.** An imported `.md` that is not UTF-8 is read with its other bytes dropped, as it
  always was; changing that changes what the model reads, so it waits for a decision before
  module 9.
- **Two copies of the input rule.** `index/build.py`'s `_document_role` still has its own;
  `NOTES.md` and `NOTES.MD` in one folder translate to the same file. Both are in module 7.
