# The prompt batch, and learning to distrust a judge

Fourteen commits that spend the local model deliberately for the first time: four queued prompt and schema changes landed together, a third relation tier built on top of them, and a long argument with an instrument that kept answering questions nobody had asked it. Part of the development log split described in [`docs/waves/README.md`](README.md).

---

## The thread worth carrying out of this one

[Wave 17](17-a-read-layer-and-the-numbers-it-made-askable.md) ended with four things that had been
counted for the first time. This one is about what happens when you start acting on counts: **three
separate conclusions were drawn, published, and then withdrawn**, each because the instrument was
pointed at something other than what it appeared to measure.

| the reading | what it actually measured | what settled it |
|---|---|---|
| "the fact corpus is deterministic at temperature 0" | two runs in the same session; across sessions it is not | the stamp, which said "nothing differs" about runs that did |
| "tier 2 produces noise" | an adjudicator that rejects everything, including its own best evidence | a calibration against the deterministic tier |
| "the adjudicator is broken" | a calibration set that was never ground truth, and a prompt bug inside it | a fixture with a **known** correct verdict |

The last row is the lesson. On real data a rejection is indistinguishable from a pair that genuinely
is not an answer, so no amount of running the thing on the archive could separate "the machinery
cannot see answers" from "there are few answers here". Only a case whose correct verdict is known
can, which is [feature 23](../features/23-fixtures-covering-every-fact.md)'s argument one layer up —
and the fixture then immediately caught a bug in a fix made an hour earlier.

## The batch

Four items had been queued because each changes what the model is asked and therefore marks every
stored analysis stale. Done separately that is four benchmark runs and four archive re-runs.

| item | outcome |
|---|---|
| [Bug 54](../bugs/analysis.md) — bound the strings | 17 `maxLength` constraints sized from 3,778 real records. Measured as **no behaviour change**: the bound does not clip. |
| [Feature 30](../features/30-time-of-day-on-records.md) — time of day | `minute` precision, and the wording turned out to be the whole feature |
| [Feature 13](../features/13-chat-exports-as-a-source.md)'s overlap gap | carried context moved outside the extraction markers; byte-identical on the mail corpus |
| The `statement` subtype | **dropped** by the owner: it had regressed `other` when tried, and feature 30 then took `other` to 4.8% without it |

**Bug 54 is the one worth reading twice.** Constrained decoding was working — `enable_thinking` was
off, the grammar was in force — and two units still ran away to the 8,192-token cap. The grammar
enforces `maxItems` and there was not one `maxLength` in the entire schema: structure bounded, every
string inside it unbounded. A model repeating itself inside a single `quote` stays grammar-valid for
as long as it is allowed to generate. The project had been trusting constrained decoding to make a
class of failure *impossible* rather than merely detectable, and for content it never had anything
to enforce.

**Feature 30's result was larger than the feature.** Phrased permissively — *"append a time ONLY
when the text names one"* — the model ignored the rule entirely and cost `forwarded_message` its
payment. Phrased imperatively with the shapes the text actually uses, the same corpus in the same
session recovered [bug 42](../bugs/analysis.md)'s missing `request`, recovered a 1,840.00 payment,
took `other` from 6.2% to 4.8%, and made **every fixture pass for the first time**. A date rule is
not supposed to do that. The likely mechanism is unglamorous and is now on the page: a long hedged
sentence about a rare case was costing attention inside the rule that held it — the same shape as
[feature 8](../features/08-output-language-evidence-vs-presentation.md)'s placement finding.

## Bug 55, found because an instrument said "no change"

Moving a chat's carried context outside the BEGIN/END markers changes what the model may extract
from. The benchmark reported *"nothing in the stamp differs: same prompt, same schema, same
settings"* — and it was right, which was the bug. `prompt_id` digested the extraction schema and the
**system** prompt, and `structured_extraction.md` — the template carrying the body, the markers, and
every instruction attached to them — was in neither half.

[Bug 46](../bugs/analysis.md) one file over, and the docstring that fixed 46 had predicted the
general case: *"an ingredient that must be remembered at three call sites will be forgotten again."*
It was, as a second ingredient nobody had listed.

## Relations, and three withdrawals

Tier 3 shipped as `relate`: a separate command, because `index` is declared to make no model calls
and a command that can spend hours of inference is not that command. Verdicts live in
`relations.json`, keyed on `<unit path>#<ordinal>` rather than a row id, so a rebuild cannot
invalidate them.

Then it confirmed nothing — 260 real pairs, zero — and the next several hours were spent finding out
why. In order:

1. **The sample was a prefix, not a sample.** `--limit 100` asked about 100 chat-to-chat pairs and
   nothing else, because candidates came back in path order and the chat imports start earlier than
   the mail. Fixed by ordering on a digest of the pair, which is equally stable.
2. **A calibration against the "deterministic" tier rejected 20 of 20**, which read as a broken
   adjudicator and withdrew the tier-2 conclusion.
3. **Tier 1 was never deterministic.** The reply *edge* is a header fact; choosing which event in
   that reply answers which obligation is a kind rule applied on top. `index` had been printing
   `(deterministic)` for a guess. It now says *header edge, paired by kind*.
4. **Three date bugs, one confusion.** An event's date is when the *thing* happens; a unit's date is
   when it was *said*; only the second orders a conversation. That produced tier 1's graph-only
   pairing (8 of 17 edges pointed backwards, one by 1,336 days), then a backwards guard that
   rejected the deadline case outright — a deadline's date is when it falls *due*, so what satisfies
   it is dated earlier — and then a prompt line reading "-6 days later", which the model cited by
   name when it rejected the fixture.
5. **The fixture settled it.** With the gap corrected, tier 3 confirms an answer relation it is
   known to be looking at, and the real archive **did not move**: still 0 of 20. So the adjudicator
   says yes when an answer is genuinely there, and the 260 rejections are about the candidates. The
   first reading was right; it simply had no evidence until there was a positive control.

Tier 2 was tightened along the way, and the two halves of that are worth separating: the chat cut is
**structural** — inside a conversation every unit has the same participants, so "a shared resolved
person" is true of every pair by construction — while the `appointment` cut rests on an argument
only, its supporting measurement having been withdrawn. It is labelled a judgement in the code.

## The person model, and the largest number in the wave

Chat landed in the owner's archive during this wave — 962 of 1,384 units — and resolution fell from
46.4% to **38.9%**, because 2,074 of 2,157 chat participants carry no address and the anchor reaches
none of them. `unit_metadata.json` has recorded `conversation` since feature 13 and the index had
never read it, so there was nothing to scope an identity to; `source_id` for a chat is the *export
root*, and one export in this archive holds 220 distinct display names.

Scoping a display name to its conversation — not a fuzzy match: an export states who spoke, the same
way a header does — took resolution to **65.4%** and ambiguous mentions from 4,620 to 1,176.

## Smaller things that landed

`summarize --only-kind` (a restriction, not a fifth staleness axis, checked before `--force` and
reusing rather than skipping so the timeline is not rewritten missing what it declined to touch);
[feature 31](../features/31-linked-citations-in-the-timeline.md), so a citation is a link rather
than a filename in code; [feature 32](../features/32-opendocument-extraction.md), stdlib-only
OpenDocument; one timestamp format everywhere, enforced by a test that fails if any module reaches
for `datetime.now().isoformat()` again; and OCR progress that names the unit as well as the file.

## What this wave deliberately left alone

- **`relate` at scale.** 3,633 candidates remain and are not worth adjudicating: the generators, not
  the judge, are what need work. [Feature 33](../features/33-chat-replies-and-repeated-messages.md)
  — Telegram records `reply_to` — is the concrete next step, and chat is two thirds of the corpus.
- **The archive re-run.** Three prompt and schema changes mark every stored analysis stale, and
  `--redo-changed-prompt` will now correctly say so; spending the inference is the owner's call.
- **The rename pass, 14b, and the remote-model work**, all still queued in
  [`docs/DECISIONS.md`](../DECISIONS.md).
