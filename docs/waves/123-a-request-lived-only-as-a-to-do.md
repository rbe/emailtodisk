# A request lived only as a to-do

Wave 123: what the owner's re-run of module 9 at `8d6e18a` found on 21 November, and the two
fixes the owner chose the same day. Bugs 142 and 143, both fixed.
Part of the development log split described in [`docs/waves/README.md`](README.md).

---

## What the re-run showed

- **The direction rename worked.** `invoice_due` and `refund_sent` passed. All four payment
  fixtures now pass in the bench and in the fact tests ([bug 119](../bugs/index-and-chat.md)).
- **The bench failed 1 of 21 groups and the fact tests 2 of 22.** `chat_whatsapp_request` failed
  in both, and `explicit_request` failed in the fact tests while it passed in the bench.
- **A request lost its `request` event.** The record lines from
  [wave 122](122-the-model-read-the-direction-backwards.md) showed what the model wrote for
  "bitte senden Sie mir bis zum 12.02.2024 die unterschriebene Einverständniserklärung". It wrote
  an action item and no event.
  - Across the owner's runs, the mail group lost the event in 3 of 3 runs at `d0fa110` and 1 of 2
    at `8d6e18a`. The WhatsApp group lost it in 0 of 3 and 2 of 2. The third run at `d0fa110` is
    the one labelled `archive` in [wave 121](121-an-empty-archive-path-ran-the-wrong-bench.md).
  - The only prompt change between the two commits was a payment sentence.
  - Why one commit gives different results on the same fixture is not known. A model server that
    does not repeat itself at temperature 0 is one possibility; it was not tested.
- **The relation fact tests failed on a vocabulary gap.** Their assertion lines showed the event
  kinds `appointment`, `other` and `request` on both arms. The reply's "zugesandt" is `other` by
  the vocabulary's own definition, and nothing let an `other` answer a request
  ([bug 143](../bugs/index-and-chat.md) has the detail). `relate` was not at fault: it confirmed
  this pair in the fixed-pair bench. *Corrected in
  [wave 124](124-the-fixture-answered-its-own-request.md):* the fixture itself also kept the pair
  from forming, because its two mails share one sender and have no unit date.

## Decided (21 November, the owner)

1. **A dropped request is restored by code, not by the prompt.** Rewording the prompt cannot be
   measured in one run, and an unrelated wording change already flipped the result.
2. **Along a reply edge, an `other` or `statement` is a candidate for the request it replies to.**
   No new kind and no prompt change.

## What changed

- **`analysis/analyzers/structured.py`, `requests_for_action_items`.** After the merge, an action
  item whose quote no event's quote contains, or is contained in, gets a `request` event. The new
  event takes the item's quote, due date, description and owner. An event of any kind on that
  sentence prevents it, so a payment asked for by a command is not counted twice.
  `summarize` prints `request: N request event(s) added`.
- **`Event.added_from`** (`analysis/schema.py`, `serde.py`, the storage schema). It is `""` for
  the model's records and `action_item` for an added one. `parse_extraction` clears it on every
  model record. A file stored before it reads as `""`. The extraction schema the model sees is
  unchanged, so `prompt_id` and `extraction_schema_id` did not move.
- **`unit_summary.md`** marks an added event `_(added from an action item)_`.
- **The bench** counts added requests per group and prints them with the group's records, because
  a group can now pass on an added request.
- **`index/relations.py`, `REPLY_REPORTING_KINDS`.** In tier 1, if nothing in a reply answers a
  `request` by kind, the nearest `other` or `statement` that passes the date and speaker checks
  is a `heuristic` candidate. Such a candidate is listed as possibly answered and put to `relate`,
  and a confirmed verdict closes it. `index` prints the count as `reported`.
- **Two tests changed with the decisions.** `test_relation_fixture.py`'s first test accepts
  `other` and `statement` for the reply. `test_index_relations.py::test_a_statement_answers_nothing`
  now expects the candidate, and asserts that the request stays unanswered.

New tests: `tests/test_requests_from_action_items.py` (9) and
`tests/test_relations_reported_answer.py` (6). Both files failed before the change; the bench
test `test_a_request_the_analyzer_added_is_counted_and_shown` was written after it and not seen
failing.

## The run

```bash
cd ~/emailtodisk && git pull --ff-only && uv sync
uv run pytest -q -m extraction_facts --run-model 2>&1 | tee .bench/facts-m9c.txt
uv run pytest -q -m relation_facts --run-model 2>&1 | tee .bench/relations-m9c.txt
uv run python scripts/bench_prompt.py --label after-m9c 2>&1 | tee .bench/after-m9c.txt
```

The two test runs take about 6 minutes, and the bench about 5 more. Paste back the last line of
each test run, its FAILED lines, and the bench summary, which says per group how many requests
the analyzer added. All of it is synthetic. Module 9 closes when both test runs pass.

## What it deliberately left alone

- **The prompt.** Rule 5 stays as it was. How often the model skips it is now a count in the bench
  rather than a failing group.
- **Deadlines and commitments** take no reported answer: the decision named requests.
- **The index** has no column for `added_from`; it lives in `analysis.json` and the summary.
- **The archive.** No analysis there has the field yet. The archive run writes it.
