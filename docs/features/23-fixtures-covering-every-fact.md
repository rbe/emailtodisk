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
