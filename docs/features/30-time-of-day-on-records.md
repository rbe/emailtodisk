# 30. A record should be able to say *when* on the day it happened

Raised by the project owner. One file per idea, indexed in
[`docs/features/README.md`](README.md).

---

**What exists.** `Event.date` is an ISO 8601 string that may be partial, and `Event.precision` is
one of four values: `day`, `month`, `year`, `unknown` (`analysis/schema.py`, `DatePrecision`). The
finest thing any record can say is *which day*. `ActionItem.due` has the same ceiling.

**Why that stops being enough.** Two reasons, and the second is now real rather than hypothetical.

**Chat.** [Feature 13](13-chat-exports-as-a-source.md) made a WhatsApp or Telegram conversation an
analysis unit, segmented into **bursts** — and a burst is minutes long. Every message in an imported
chat carries a timestamp to the minute, the segmentation policy is built entirely on the *gaps
between* those timestamps, and then the analysis stage rounds every fact extracted from them to a
day. Several bursts from one afternoon produce records that are simultaneous as far as the timeline
is concerned, ordered by nothing but the order they were written. For a corpus that is mostly chat,
that is not a rounding error, it is the loss of the ordering.

**Mail.** A day-only record cannot express "the 14:02 mail contradicts the 09:30 one", and the
envelope has had the exact time all along: `unit_metadata.json` records `date` as a full ISO
timestamp, and `sent_at` on the analysis is a full timestamp too. The *unit* knows the minute; only
the records extracted from it do not.

## What would change

- **`DatePrecision` gains `minute`** (and arguably `hour`). Adding to the enum is safe: `coerce`
  already maps anything unrecognised to `unknown`, so an older archive reads unchanged.
- **`Event.date` accepts `YYYY-MM-DDTHH:MM`.** It is already a partial-ISO string, and partial ISO
  sorts correctly as text against a fuller one — `"2021-08-11"` &lt; `"2021-08-11T12:58"` — so the
  timeline's existing sort and the index's `date >= ?` filters keep working untouched.
- **`parse_date` and `report._classify_date`** must accept the longer form, or a timestamped date
  gets counted as *unparseable* — which would show up as a quality regression that is really an
  instrument failure. This is the specific way this change could go wrong quietly.
- **The prompt** must say when a time may be given and when it may not, in the same shape as
  schema 4's amount rule: **record the time only when the text names one; never infer it.** A
  meeting "on Thursday" does not become Thursday at 00:00 — that is a fabricated precision, and
  precisely what `DatePrecision` exists to prevent.
- **Timeline shards** are unaffected: they key on the date prefix, and month sharding reads the
  first seven characters either way.

## What it costs

**A schema version and a prompt change**, so `prompt_id` changes and every stored analysis goes
stale under `--redo-changed-prompt`. That is the real price — not the code. It should therefore ride
with the next prompt change rather than arrive on its own, and it wants a benchmark run before and
after ([`scripts/bench_prompt.py`](../../scripts/bench_prompt.py)).

**The migration must not invent anything.** An existing `day`-precision record stays `day`; nothing
scrapes a time out of a description after the fact. Schema 4 set this precedent for amounts and gave
the reason: a figure recovered from prose afterwards is a guess, and a guessed value is worse than
none.

## Open

- **`minute` only, or `hour` too?** Correspondence says "at 14:00" and "this afternoon". The second
  is not an hour, it is a range, and inventing `14:00` for it would be exactly the fabrication above.
  Recommendation: **`minute` only**, and let anything vaguer stay `day`.
- **Time zones.** The envelope has an offset; a sentence in a body does not. Recommendation: store
  what the text says, without an offset, and leave the unit's own timestamp as the anchored one —
  a naive local time that is honest beats a UTC conversion computed from an assumption.

---

## What shipped

`DatePrecision.MINUTE`, a prompt rule, and one instrument repair. Both open questions were answered
as the page recommended: **`minute` only**, because "this afternoon" is a range and inventing `14:00`
for it is the fabrication this enum exists to prevent; and **no time zone**, because a sentence in a
body does not carry an offset and the unit's own timestamp remains the anchored one.

**Most of the parsing was already there.** `parse_date` has always accepted `2024-07-15T09:30` and
has always used time-of-day to break ties within a day — its docstring says so. What was missing was
a *precision* able to describe it: a record could carry a time in its string and nothing on the
record said the time was real. `precision_for` now returns `minute` when the string names one, using
a new `has_time_of_day` — the tuple `parse_date` returns cannot answer that question, because
seconds-into-day is 0 both for "no time given" and for "midnight".

**The instrument repair is the part that would have gone wrong quietly.** This page warned that
`report._classify_date` had to accept the longer form. It did not: it re-derived the rules with three
regexes and `date.fromisoformat`, which **rejects** `2024-07-15T14:30` outright. Shipping minute
precision without touching it would have produced a visible jump in "unparseable" dates — a quality
regression that was really a second parser disagreeing with the first. It now delegates to
`parse_date`, so there is one authority rather than two.

**The corpus gained a fixture, and the suite insisted on it.** Adding `minute` to the enum broke
`test_the_corpus_covers_every_event_kind_and_precision` — [feature 23](23-fixtures-covering-every-fact.md)'s
rule that a precision no fixture produces is a precision no local test can see. `named_times` states
two clock times and one bare day, so both directions are covered: a stated time is kept, and a day
stated without one does not acquire `00:00`.

**Unaffected, and checked:** the month shard key reads the first seven characters either way; the
index's `date >= ?` filters compare ISO text, and `"2024-07-15" < "2024-07-15T09:30"` sorts correctly
as a string; nothing migrates, so an existing `day`-precision record stays `day` and no time is
scraped out of prose after the fact.

### Measured, and the wording turned out to be the whole feature

The first attempt phrased the rule permissively — *"Append a time ONLY when the text names one"* —
and the model **ignored it**: the `named_times` fixture came back with three appointments, all
`day` precision, with the times dropped. It also cost something: `forwarded_message` regressed from
an appointment to a bare `statement`, losing the 1840.00 amount.

The second attempt states the requirement first and imperatively, with the shapes the text actually
uses:

> *When the text states a clock time for an event ('um 14:30', '09:00 Uhr'), the date MUST carry it:
> '2024-03-12T14:30'. When it states no time, write the date alone and NEVER add 00:00.*

Same corpus, same session, same everything else:

| | before | after |
|---|---|---|
| `named_times` | (did not exist) | **minute + day precision, as specified** |
| `explicit_request` | `{deadline: 2}` — missing `request` | **`{deadline: 1, request: 1}`** |
| `forwarded_message` | `{appointment: 1}` — missing `payment` | **`{appointment: 1, payment: 1, statement: 1}`** |
| failing fixtures | `explicit_request`, `forwarded_message` | **none** |
| `other` share | 6.2% | **4.8%** |

**Every fixture in the corpus passes for the first time.** Two of them had failed in every recorded
run since the corpus was built — `explicit_request` is [bug 42](../bugs/analysis.md)'s missing
`request`, and `forwarded_message` had never yielded its payment.

That is a larger result than this feature asked for, and worth being careful about rather than
pleased with. The change that produced it is a *date* rule, and what it recovered is an event kind
and an amount. The most likely mechanism is not subtle: the previous wording spent a long,
hedged sentence on a rare case, and a shorter imperative one leaves more attention for everything
else in the same rule. That is the same shape as
[feature 8](08-output-language-evidence-vs-presentation.md)'s finding, where a rule's *placement*
cost an event, and of schema 7's, where a verbose participants block cost the same one.

**What it does not prove:** that this generalises past seven synthetic messages. `statement` also
rose (6.2% → 9.5%), and the corpus gained a fixture, so shares are not comparable across the change
— only the per-fixture verdicts are, and those are unambiguous.
