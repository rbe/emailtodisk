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
