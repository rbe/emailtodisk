# The model read the direction backwards

Wave 122: the owner's run of
[module 9's measurement](117-the-example-contradicted-the-schema-and-a-paid-payment-stayed-owed.md#the-measurement)
on 21 November, at `d0fa110`, and the first change it asked for: a payment's direction is
renamed for what the sender does. Bug 106 closes. Module 9 does not close yet.
Part of the development log split described in [`docs/waves/README.md`](README.md).

---

## What was measured

All of it ran on the owner's Mac against the synthetic corpus, with the local model
(`omlx`, gemma-4-26b-a4b-it-8bit, temperature 0, seed 0, `num_ctx` 16384, `num_predict` 6144).
The archive calibration ran on the owner's archive; only its totals came back.

| instrument | before | after |
|---|---|---|
| extraction bench, 21 groups | 7 failing | 3 failing |
| fact tests (`-m extraction_facts`) | not run (the before code has no such fields) | 3 failed, 19 passed |
| `relate` on the twelve fixed pairs | 6/12; recall 6/6, false yes 0/6 | 6/12; recall 6/6, false yes 0/6, outcome right 6/6 |
| relation fact tests (`-m relation_facts`) | 2 failed, 1 passed (at `534f9ed`) | 3 failed |
| archive reply edges, 100 pairs | 28 confirmed | 24 confirmed (2 as refused) |
| `corpus budget` | | all five checks pass with the owner's config, ~27.8 tok/s |

- **Fixed by module 9:** `fee_received`, `deposit_refund_promised`, `decision_refused`,
  `decision_accepted`, and `quoted_original_in_archive`. The last one quoted `850,00` and the other
  party's sentences from history before the change, and quoted none after it.
  `quoted_original_absent` passed in both arms.
- **`payment_state` was right on all four payment groups, and `decision_outcome` on both
  decisions.**
- **`payment_direction` was right on two of four.** `invoice_due` came back `from_sender` (wanted
  `to_sender`) and `refund_sent` came back `to_sender` (wanted `from_sender`). That is a reversal,
  not noise: the two the model got right are the two where the sender's own verb carries the
  direction. "Received" goes with *to*, and "will refund" goes with *from*.
- **`explicit_request` regressed.** It gave `{deadline: 1, request: 1}` before and `{deadline: 1}`
  after: the request was not extracted. This is the shape of
  [bug 42](../bugs/analysis.md), `deadline` absorbing `request`. The bench showed a failing group's
  counts and not its records, so why is not known.
- **The older groups held.** Eleven of the twelve shared groups were unchanged. `other` fell from
  15.4% to 13.9% of events (6 of 39 to 5 of 36). The response sizes were max 812, p95 723 and
  median 459 tokens, against max 724, p95 678 and median 447 before.
- **The required `outcome` cost `relate` no recall** on the fixed pairs: 6/6 both arms, no false
  yes, and every outcome right. That answers the question in DECISIONS item 9.
- **On the owner's archive, 28 of 100 reply edges were confirmed before and 24 after.** Fisher's
  exact test on 28/100 against 24/100 gives p ≈ 0.63 (two-sided), which is no evidence of a change.
  Tier 1 measures agreement, not recall, so this is calibration and not a regression.
- **The relation fact tests are not diagnosed.** `test_the_request_and_its_answer_are_both_extracted`
  and `test_tier_three_confirms_an_answer_it_is_known_to_be_looking_at` fail in both arms.
  `test_a_pair_is_produced_for_the_request` passed before and fails after. The span is waves
  114–117, so extraction and relations both changed between the arms. The first test wants the
  reply ("…zugesandt") extracted as a commitment, decision or payment; a reply that reports
  something sent may honestly be a `statement`, which it does not accept. A probable cause of the
  new failure is bug 106's fix itself: before it, the reply's quoted request was extractable and
  could pair with the original. That is a hypothesis; the assertion lines of both logs decide it.

## What changed

- **The direction values are `sender_receives`, `sender_pays` and `unstated`**, decided by the
  owner on 21 November (`analysis/schema.py` `PaymentDirection`). `to_sender` and `from_sender`
  name where the money goes, relative to someone the model must first place. The new names say
  what the sender does, which is what the text says. The rule in `prompts/structured_system.md` and
  the schema description now say it in those terms. The sender receives when they bill it, are
  owed it, or report it arrived. The sender pays when they owe it, promise it, or report sending or
  refunding it. The renderer writes "sender receives" and "sender pays". The workshop's correction
  form, `correct`'s help, the index's `owner_side` and the fixtures' expectations use the new
  names.
- **An old value reads as `unstated`.** No archive analysis carries the field yet (the archive run
  has not happened), so there is no migration; `--redo-changed-prompt` re-reads every analysis
  anyway, because the prompt changed. A bench record saved before this wave keeps the old strings
  and the verdicts it was saved with; `before-m9` has no direction at all, so the re-run below
  compares against it.
- **A failing group now shows what the model wrote.** `scripts/bench_prompt.py` saves one line per
  record (`records`: kind, stated fields, description and the start of the quote), and the summary
  prints them under each FAIL. These are synthetic fixtures, so they are safe to paste back. The
  next run says what `explicit_request` produced in place of its request.
- **`UPDATING_ARCHIVE.md` step 1** says `owner_addresses` is a top-level key, not one inside
  `imap`. The owner had put it inside `imap`, where it is ignored with
  `unknown keys (ignored): imap.owner_addresses`.

Tests: the stated-field, index, correction and prompt tests use the new values, and
`tests/test_m9d_fixtures.py` gains `test_a_failing_group_shows_what_the_model_wrote`.

## Record

- [Bug 106](../bugs/analysis.md) is **Fixed**: its own acceptance check passed.
- [Bug 119](../bugs/index-and-chat.md) stays **Partially fixed**: state is right and direction is
  not yet.
- [Bug 99](../bugs/config-cli.md) stays **Open**. The owner's config passes every check, and
  the built-in defaults still fail two. The bench's 812 is a floor from short mail.
- [Feature 23](../features/23-fixtures-covering-every-fact.md)'s table gave `fee_received`'s
  direction backwards (the fixture was right). It is corrected.

## The re-run

Only the after arm runs again. `before-m9` is still valid, and the relate and archive numbers need
no re-run.

```bash
cd ~/emailtodisk && git pull --ff-only && uv sync
uv run python scripts/bench_prompt.py --label after-m9b 2>&1 | tee .bench/after-m9b.txt
uv run python scripts/bench_prompt.py --compare before-m9 after-m9b > .bench/diff-m9b.txt
uv run pytest -q -m extraction_facts --run-model 2>&1 | tee .bench/facts-after-m9b.txt
grep -h "^E " .bench/relations-before-114.txt .bench/relations-after-m9.txt .bench/facts-after-m9b.txt
```

Paste back `after-m9b.txt`'s summary, `diff-m9b.txt`, the FAILED lines and the `grep` output. All
of it is synthetic.

## What it deliberately left alone

- **`explicit_request`** is not touched until its records show what the model did. A rule written
  blind against bug 42's shape could cost the groups that pass.
- **The relation fact tests' expectations** stay as written until their assertion lines are back.
- **The defaults of bug 99** wait for the archive run's response sizes, as planned.
- **Waves 117 and 118** keep the old value names: they describe what was built then.
