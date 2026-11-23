# The fixture answered its own request

Wave 124: why the relation fact tests still failed on the owner's run at `a5ce611` on 21 November,
and the fixture the owner chose to replace them with the same day (option A). Tests only: no
change to the prompt, the analyzer or the index.
Part of the development log split described in [`docs/waves/README.md`](README.md).

---

## What the run showed

- The bench passed 21 of 21 groups and the extraction fact tests 22 of 22. The analyzer added
  the request in `explicit_request` and `chat_whatsapp_request` ([bug 142](../bugs/analysis.md)).
- Two of the three relation fact tests failed: the index formed no pair, so there was nothing for
  `relate` to judge.

## Why

Reproduced here without a model, by giving the `answered_request` mailbox the records the model
wrote (a `request`; an `other` and the kickoff `appointment` in the reply) and building the index:

- **Both mails have one sender.** `build_eml` defaults to `sender@example.test`, and the group
  passes no sender. Since [wave 114](114-a-refusal-was-counted-as-an-answer.md) neither tier pairs
  a record with one its own speaker said, so the index took the reply for the requester's own
  follow-up and refused both pairs.
- **Neither unit has a date.** `build_mailbox` writes no `unit_metadata.json`, so `units.date` is
  empty. With no date `_may_answer` allows the pair: given distinct speakers, the index paired the
  request with the kickoff of 02.03., before the request was written, as a reply edge that closed
  it.

[Wave 123](123-a-request-lived-only-as-a-to-do.md) and [bug 143](../bugs/index-and-chat.md) said
the date check had refused the kickoff. That was wrong, and both now say so.

The owner's archive has no unit without a date: `SELECT count(*) FROM units WHERE date IS NULL`
returned 0 on 21 November. So the second gap is the fixture's, not the archive's.

## What changed

- **`tests/fixtures/mailbox.py`, `build_answered_thread`.** The same two mails, sent from
  `REQUESTER` to `ANSWERER` and back, each unit with the metadata `write_export_metadata` writes.
  `_b_answered_request` takes the two senders as options; without them it builds the pinned
  group's bytes exactly as before, which `SHARED_WITH_MAIN` checks.
- **`tests/test_relation_fixture.py`** builds its thread with `build_answered_thread`.
- **`tests/test_answered_thread.py`** (2 tests, no model) gives both threads the records the model
  wrote. The new thread yields one `heuristic` pair, request to `other`, and the kickoff is
  refused by date. The pinned group yields no pair and no unit date.

## The run

```bash
cd ~/emailtodisk && git pull --ff-only && uv sync
uv run pytest -q -m relation_facts --run-model 2>&1 | tee .bench/relations-m9d.txt
```

About 30 seconds. It runs beside step 7 of `UPDATING_ARCHIVE.md`, sharing the local model, so it
may take longer. Paste back the last line, and the `E` lines if any test fails. Module 9 closes
when all three pass.

**Result (21 November, at `627bffb`):** `3 passed`. Module 9's measurement is done; what is left
of it comes from the archive run. A first run on `a5ce611` still had the old fixture and failed
as before: main had not yet taken this wave.

## What it deliberately left alone

- **The pinned `answered_request` group.** It stays as it was, so the bench can still compare it
  with records from before module 9.
- **The other fixture mail units** still have no `unit_metadata.json`. Only the relation tests
  read unit dates from them.
