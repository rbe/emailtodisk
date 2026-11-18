# The leftovers had answers

Wave 118: four small items the owner decided on 18 November, the questions modules 7 and 9 left
open and one fault in the bench. No model and no network; nothing in it changes what the model is
asked, so it does not touch `prompt_id` or module 9's measurement. Part of the development log
split described in [`docs/waves/README.md`](README.md).

---

Module 7 ([wave 116](116-what-each-module-left-was-still-on-the-list.md)) left two questions for
the owner: what to do with `--backfill-threading-headers` now that its console script was gone, and
whether a page fetched with a login should say so. Module 9
([wave 117](117-the-example-contradicted-the-schema-and-a-paid-payment-stayed-owed.md)) left a
third: `correct` could not set the three fields it added. And its instruments found a fault in the
bench that it left alone so as not to move the ground under the measurement. The owner was asked
to start module 8, which was already done (waves 104–110); asked what to do instead, they chose
these, each as recommended.

## What changed

### The threading-header backfill is gone

`--backfill-threading-headers` wrote `message_id`, `in_reply_to` and `references` into the
metadata of mail exported before those headers were captured. It was reachable only as
`python -m email_to_disk.acquire.mail_exporter --backfill-threading-headers`. It is removed, with
`backfill_threading_headers`, `BackfillStats` and their four tests.

Nothing depended on it. The thread graph reads those headers from `email.eml` whenever the metadata
lacks them (`analysis/threads.load_thread_messages`, pinned by
`tests/test_threads.py::test_threading_is_backfilled_from_the_stored_eml`), and so does `dedupe`
(`acquire/duplicates.py`). `backfill_identities`, which an export runs on its own, is a different
thing and stays.

### A page fetched with a login says which kind

`import-url` writes `"login"` into the unit's `unit_metadata.json`: the kinds of login the run sent,
`cookies`, `basic` or `header` (`url_login.Login.kinds`), and `[]` when it sent none. Never a value,
a user name, a cookie or a header's name: the record says a page came from behind a login, not
whose. `tests/test_m7a_url_login.py` checks the three kinds together, one alone, none, and that the
header's name is not written.

### `correct` sets a payment's direction and state, and a decision's outcome

`corpus correct` and the workshop's correction form take `payment_direction`, `payment_state` and
`decision_outcome`, with exactly module 9's values (`analysis/review.STATED_FIELDS`):

```bash
uv run corpus correct UNIT --file message_body.txt --quote "..." --set payment_state=paid
uv run corpus correct UNIT --file message_body.txt --quote "..." --set kind=payment --set payment_direction=to_sender
uv run corpus correct UNIT --file message_body.txt --quote "..." --set decision_outcome=refused
```

- **A value outside the vocabulary is refused**, naming the allowed ones, and nothing is written.
- **A field set on an event of another kind is refused**, naming the kind. The kind that counts is
  the one the same correction sets, else the one the reader sees with the unit's earlier
  corrections applied, in the command and the workshop alike (`build_correction(in_force=...)`).
- **A later correction that changes the kind away** leaves the earlier one in force without
  effect: off its kind the field reads `unstated` (`Event.__post_init__`), as module 9 decided.
  Withdrawing the kind change brings the value back.
- **The index uses the corrected value**: a payment corrected to `paid` closes itself
  (`reported-paid`) and leaves the unanswered list, and a decision corrected to `refused` is a
  refusal; both survive a re-run that rewrites `analysis.json`. The index needed no change: it
  already reads the corrected analysis.
- The workshop form always shows the three selects, with a note saying which kind each belongs to,
  because the form does not vary by kind.

`tests/test_correct_stated_fields.py` (22 tests) was written first and failed on the code before
the change.

### The bench measures a group of two messages on its first

`scripts/bench_prompt.py`'s `measure()` analysed every unit of a fixture group and kept the last,
so `answered_request` was measured on its reply while the fact test's `_for` reads its request:
`min_action_items=1` was checked against two different messages. It now measures the first and does
not ask the model about the second at all.
`tests/test_m9d_fixtures.py::test_a_group_of_two_messages_is_measured_on_its_first` fails on the
old script, which asked about the reply.

Module 9's measurement runs both arms with this checkout's script (`--src`), so both see the fix. A
bench record written before this wave measured `answered_request` on its reply; compare that group
only between records from the same side of it.

## What it deliberately left alone

- **The `units.message_id` column of the index** stays empty for a mail exported before threading
  headers were captured, because `index` reads it from the metadata only. No code reads that
  column; the backfill was the only thing that would have filled it.
- **The login kind is not shown anywhere** but `unit_metadata.json`: not in `report`, the index or
  the workshop. Nothing asked for it yet.
- **A correction made in the timeline's compact form** cannot set the three fields; only the full
  event form can.
- **Wave 117's sentence that `correct` cannot edit these fields** stays as written: waves are
  history, and this one supersedes it.
- **`storage`'s function-local imports** (the rest of [bug 112](../bugs/config-cli.md)) and the
  two other module 7 leftovers, the owner's run on a real APFS or HFS+ volume and a split tool, are
  unchanged ([`DECISIONS.md` → Next](../DECISIONS.md#next), module 7).
