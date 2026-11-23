# 23. Test data covering every fact we claim to extract

One design idea proposed by the project owner, part of the set indexed in [`docs/features/README.md`](README.md) — read that first for how these ideas rank against each other and what they have in common.

---

## What was asked for

> Improve test data with all kinds of facts we want to extract.

## What the fixtures actually cover today

Measured over the 25 analysed fixtures in `.testdata`:

| EventKind | fixtures produce it |
|---|---|
| `appointment` | ✓ 5 |
| `deadline` | ✓ 14 |
| `payment` | ✓ 1 |
| `decision` | ✓ 1 |
| `request` | **✗ 0** |
| `commitment` | ✓ 2 |
| `statement` | ✓ 2 |
| `other` | **✗ 0** |

| DatePrecision | fixtures produce it |
|---|---|
| `day` | ✓ 16 |
| `month` | **✗ 0** |
| `year` | **✗ 0** |
| `unknown` | ✓ 9 |

Two of eight kinds and two of four precisions are never exercised end to end. `deadline` alone is
more than half of all extracted events.

## Why that matters more here than in most projects

Three of this archive's hardest-won lessons are invisible to a corpus with these gaps:

- **[Bug 39](../bugs/analysis.md) is about `other`.** The catch-all was measured at 90% of events,
  then at 10.3%, and the prompt was rewritten twice against those numbers. The fixture set
  produces `other` **zero times**, so no test can tell whether a prompt change makes it better or
  worse. The one signal we most need is the one we cannot see locally.
- **Partial dates are a documented refusal.** `precision_for()` exists so a record claiming
  `date="2024-07"` with `precision="day"` is caught, and `reverify` repairs exactly that. No
  fixture ever produces a month- or year-precision date, so the repair path is unit-tested and
  never integration-tested.
- **`request` is the kind most likely to be confused with an action item.** The prompt now carries
  a rule drawing that line ("extract an action item ONLY if the text contains an explicit
  command"). Nothing in the corpus tests it.

There is also a whole feature with no fixture at all: **forwarded messages**. `forwarded_text` and
the `message/rfc822` branch of `collect_body` exist because "forwarded mail is often where the
substance is" — and `grep` for `forwarded_text|FORWARDED_OPENING|rfc822` across `tests/` returns
nothing. A documented capability, exercised by no test, on the path that handles the content its
own docstring calls the important part.

## What to add

One message per gap, written so the expected extraction is unambiguous:

- a **request** ("Bitte senden Sie mir…") and, in the same corpus, a near-miss that is a deadline
  rather than a request, so the boundary is tested from both sides;
- an **`other`** event that genuinely fits nothing — and, more valuably, several events that
  *tempt* `other` while fitting a listed kind, which is what bug 39 measured;
- **month- and year-precision dates** ("im Juli", "2024"), including one where the text's
  precision and a plausible mis-claim differ;
- a **forwarded message** carrying a fact only present in the forwarded part, so a regression in
  `collect_body` fails a test instead of silently losing content;
- an **amount with a European decimal comma** and a currency other than EUR, since `4.250,50 EUR`
  → `4250.50` is a normalisation the prompt states and nothing checks end to end.

## The part that needs deciding

**A fixture is only useful if the expected output is written down.** Today the corpus is a set of
messages and the tests assert aggregate properties — counts, no crashes, determinism. That catches
a crash and misses a regression in *what* was extracted.

The honest options:

1. **Golden `analysis.json` per fixture.** Precise, and immediately brittle: it pins the model's
   wording, so every prompt change rewrites every golden file and the diff becomes unreadable.
2. **Assert the facts, not the prose.** Per fixture, a short expectation — "contains a `payment`
   event with amount 4250.50 and currency EUR", "contains no `other` events". Survives rewording,
   fails on a real regression, and reads as documentation of what the corpus is for.
3. **Both, with (2) in CI and (1) as a diffable snapshot** kept out of the assertion path.

Option 2 is the one that matches how the rest of the suite is written, and it is the only one that
stays useful across the prompt iteration this project now does routinely.

Note this cannot run in the hermetic suite — it needs a model. It belongs in a marked, opt-in
integration test that a developer runs deliberately, the way `--explain` is run deliberately.

## Depends on

Nothing. This is buildable now, and it is a prerequisite for measuring any future prompt change
locally instead of against the owner's real archive.


---

## What shipped

`70ad2c7`. Seven fixture groups, an expectations module beside them, and an opt-in model-backed
test (`pytest -m extraction_facts --run-model`).

**The proposal understated one gap.** It listed `request`, `other`, `month` and `year` as missing.
It did not notice that `decision`, `commitment` and `statement` were present only *incidentally* —
by-products of messages written to test encodings. That is precisely how `request` and `other`
reached zero unnoticed, so a seventh group makes those three deliberate.

**Option 2 was taken**, as the page argued: expectations assert facts, never prose. Each also
records *why* it exists, which the page did not ask for — a rule without a reason becomes one
nobody dares change.

**The forwarded-message fixture needed a change to `build_eml`.** An attachment with
`content_type="message/rfc822"` is base64-encoded, and `sub_message` reads the inner message out of
`get_payload()`, which only returns a `Message` when the part was *parsed* as one. Encoding it
would have produced a fixture that looks right in a mail client and is invisible to the code under
test. It now attaches a parsed part, and a test asserts the outer body carries neither the date nor
the amount — so dropping the forwarded part fails on the facts rather than on a byte count.

**They found [bug 42](../bugs/analysis.md) on their first run**, which is the outcome the page
predicted in the abstract and did not expect so immediately.

**Still open from this page:** nothing structural. The corpus does not yet cover
attachments with extractable facts, only bodies. Chat and directory groups now
exist so a prompt measurement is not a mail-only measurement
([wave 23](../waves/23-the-suite-could-not-see-a-seam.md)).

### Module 9: nine groups for the prompt batch (wave 117)

Built in [wave 117](../waves/117-the-example-contradicted-the-schema-and-a-paid-payment-stayed-owed.md),
and not yet run against a model. Nine groups in ten messages, each there because the batch gave
the model something to get right that no older group could show:

| group | what it is for |
|---|---|
| `fee_received` | a payment the sender reports as received: `sender_receives`, `paid` (bug 119: it must not be listed as unanswered) |
| `invoice_due` | the ordinary obligation, as the control for the one above: `sender_receives`, `due` |
| `deposit_refund_promised` | money the sender will return: `sender_pays`, `due` |
| `refund_sent` | money the sender reports returned: `sender_pays`, `paid`; together the four cover every pairing of direction and state |
| `decision_refused` | a `decision` that refuses (RQ2's third source) |
| `decision_accepted` | its twin that accepts: a model that says `refused` to every decision would pass the first alone |
| `quoted_original_in_archive` | a reply quoting a message that is in the corpus: nothing may be extracted from the quote (bug 106). Two messages |
| `quoted_original_absent` | its twin, quoting a message the corpus lacks: the quote is the only copy and must still be extracted |
| `document_mentioned_person` | a letter from one person about another: the mentioned person is `mentioned`, never `sender` |

The direction values were `to_sender` and `from_sender` until
[wave 122](../waves/122-the-model-read-the-direction-backwards.md). Until then this table also
gave `fee_received` the wrong direction; the fixture itself was right.

**One rule, written once.** `expectations.observe` reads an analysis into what the rule judges and
`expectations.problems` judges it. The fact tests and the prompt bench both call them; before, each
kept its own copy, and the two could disagree about the same record. A field an old record or an
old package lacks is reported as missing, so a check on the new fields **fails rather than skips**
against a package that cannot produce them: a silent skip would read as a pass.

**The older groups are pinned.** The twelve groups `main` already had are held byte-identical
(`SHARED_WITH_MAIN` in `tests/test_m9d_fixtures.py` carries each input's digest), and new groups
are appended so the older folders keep their numbers. A before and after across the module compares
those twelve; editing one throws that comparison away, so the test fails first. Do not edit them.
The corpus is about 22 analysed units.

**The instrument that measures them** is `scripts/bench_prompt.py`, described in
[wave 117](../waves/117-the-example-contradicted-the-schema-and-a-paid-payment-stayed-owed.md)
and in the `bench-a-change` skill. `tests/fixtures/relations.py` adds twelve pairs with known
verdicts for the adjudicator alone (six answer, six do not).
