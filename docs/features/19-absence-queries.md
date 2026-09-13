# 19. Absence queries: joining the conversation graph to the facts

**Status: built** (commit `b197c17`; surface folded to `query --unanswered` in
[wave 32](../waves/32-the-older-absence-was-the-weaker-of-two-commands.md)). Part of the set indexed
in [`docs/features/README.md`](README.md).

Unlike the other pages here, this one was written **after** the capability shipped rather than as a
proposal. It was never a separate idea: it is the first deterministic slice of
[feature 17](17-query-and-navigation-ui.md)'s absence section, which became buildable the moment
[feature 18](18-conversation-graph-from-threading-headers.md) produced reply edges. It gets its own
file because it is a capability with its own design decisions, and because 17 is a much larger
document that will not ship for a long time.

---

## What the join buys

`threads.py` answers *who replied to whom*, from headers, with no inference. `analysis.json`
answers *what was said*, from the model, with every record checked against a verbatim quote.
Neither half answers a question anyone actually asks. The join does, and the questions it unlocks
are almost all about **absence**:

- a deadline nobody ever acknowledged,
- a request that got no reply,
- a commitment made in the last message of a thread that then went silent.

[Feature 17](17-query-and-navigation-ui.md) argues at length why no search engine can answer these:
search finds what exists, and a missing thing has no text to match. The structural answer is to
enumerate what *should* exist and subtract what does — and the subtraction is what needed the
edges. `analysis/conversations.py`'s `unanswered_obligations` is that subtraction at
message level:

> "Nothing answers it" is precisely: the message has no children in the reply graph.

That sentence is why the join belonged on the deterministic tier. [Wave 32](../waves/32-the-older-absence-was-the-weaker-of-two-commands.md)
kept it as the library's definition and moved the CLI to `query --unanswered`, which subtracts
outgoing relation edges instead — the same four kinds, the same two refusals, a stronger notion
of "answered". The rest of this page is the refusals; they did not move.

The shape on disk is: `Conversation` (`conversations.py:86`) is one thread with every message's
stored analysis attached in time order; `Finding` (`conversations.py:65`) is one obligation with
nothing after it, plus how much to trust that.

## The two refusals, which are the actual design

Everything above is mechanical. What makes the output worth reading is what it declines to say.

### A finding may not rest on a record whose quote was never confirmed

An event whose quote could not be found in the file it cites is not evidence that anything was
promised — so it cannot be evidence that a promise went unanswered. Absence queries therefore take
a **minimum grade** and default to `VERIFIED` (`unanswered_obligations`, `conversations.py:164`;
`_meets` at `conversations.py:103` compares along the weakest-first `GRADE_ORDER` at
`conversations.py:58`). Lowering it is an explicit trade of precision for recall, spelled out in
the flag's own help text.

This is not a theoretical distinction. Measured on the fixture mailbox (`--dir .testdata`,
24 messages, 24 analyses):

| `--grade` | unanswered obligations |
|---|---|
| `verified` (default) | **1** |
| `near_miss` | 2 |
| `unsupported` | **41** |

Forty-one alarms, one of which is backed by a quote that exists. Defaulting to the widest setting
would have produced a report that is 97.5% manufactured, and manufactured alarm is worse than
silence because it is indistinguishable from the real thing at a glance.

The empty case is written to say so rather than to reassure (`format_absence`,
`conversations.py:270`):

```
 Unanswered obligations: none at this grade.
 (Nothing here means nothing *verified* went unanswered - lower the
  grade to include records whose quote could not be confirmed.)
```

**An unrecognised `--grade` coerces to the strictest value, not the weakest.**
`VerificationGrade.coerce` (`schema.py:248`) falls back to `VERIFIED`, deliberately breaking the
pattern the other `coerce` classmethods in that file follow, and the docstring says why: this one
parses "how much am I willing to trust", so a typo must not quietly widen an alarm. The CLI also
constrains `--grade` to the three enum values, so the fallback is a second line of defence rather
than the only one.

### A gap in the archive is not silence

A thread whose later messages live in a folder this pipeline never exported looks **exactly** like
a thread that went quiet. The pipeline cannot tell the difference, and the honest response is
neither to drop the finding (which hides a real obligation) nor to assert it (which invents a
silence). It is marked uncertain and counted separately (`_uncertainty`, `conversations.py:144`;
`Finding.uncertain_because` / `Finding.certain`, `conversations.py:79-83`), rendered with
`⚠️ uncertain` and the reason underneath it, and reported as its own `certain` / `uncertain` split
in the summary (`conversations.py:258-259`).

Two reasons exist, most specific first:

- `this message replies to something outside the archive` — the message's own parent is dangling.
- `this thread references messages the archive does not hold` — the thread has a missing ancestor
  somewhere, not necessarily at this message.

**The ordering is load-bearing, and it was wrong first.** A dangling parent is *always* also a
missing ancestor of its own thread — that is exactly what feature 18's union-on-named-identifiers
grouping guarantees — so checking the thread-level condition first made the message-level branch
unreachable, and the vaguer of two true statements always won. Found while testing, reordered, and
both branches now carry a test that fails without the ordering
(`test_the_message_level_reason_wins_over_the_thread_level_one`,
`test_a_gap_elsewhere_in_the_thread_still_makes_a_finding_uncertain`). The comment at
`conversations.py:147-150` records the reason so it cannot be "simplified" back.

## Four smaller rules, each of which is a refusal to guess

- **Only kinds that create an expectation are considered.** `OBLIGATION_KINDS`
  (`conversations.py:53`) is `deadline`, `request`, `commitment`, `payment` — nobody owes a reply
  to a `statement`, and treating every extracted fact as an obligation would bury the four kinds
  that are one. `test_every_obligation_kind_is_covered` pins the set literally, so widening it is a
  decision someone has to make on purpose rather than a side effect of adding a kind.
- **An unreadable date is never overdue.** `overdue_obligations` (`conversations.py:212`) compares
  only dates `parse_date` can actually read; absent or unparseable means *cannot tell*, and
  cannot-tell is not evidence. An unreadable `--as-of` yields nothing rather than everything
  (`conversations.py:224-226`) — the failure direction matters, because the other one turns a typo
  into a full-corpus alarm.
- **Messages with no `analysis.json` still count as replies.** They stay in the conversation
  (`build_conversations`, `conversations.py:114-123`). They cannot *produce* a finding — there are
  no facts on them — but dropping them would shorten a thread and so invent an unanswered
  obligation on the message before the gap. The summary reports
  `messages_without_analysis` as its own number so the denominator is visible, which is the caveat
  [feature 17](17-query-and-navigation-ui.md#absence-questions-about-what-is-not-there) insists on:
  an absence answer is only as good as the coverage behind it.
- **`threads` stays a header scan.** Absence needs the extracted facts as well as the
  headers, so it lives on `query --unanswered` (which already required the index). Two different
  prerequisites, two commands, not one flag apart.

## Measured on the fixture mailbox

`uv run email-pipeline threads --dir .testdata --absence` over the synthetic 24-message mailbox
(the command as measured when this page was written; the surface is now `query --unanswered`):

```
 Unanswered obligations: 1
 --------------------------------------------
   2024-01-25  payment     [1250 EUR]
     Zahlung
     due/dated: 2024-01
```

and the machine-readable form at the same grade:

```json
"absence": {
  "minimum_grade": "verified",
  "unanswered": {"total": 1, "certain": 1, "uncertain": 0, "by_kind": {"payment": 1}},
  "overdue": {"as_of": "", "total": 0},
  "conversations_with_facts": 21,
  "messages_without_analysis": 0
}
```

**What the fixture does not exercise.** `uncertain` is 0 at every grade, because the fixture's
21 conversations have no dangling parents and no missing ancestors (`gaps.missing_ancestors` is
`[]`). The uncertainty path — the second refusal, the more interesting one — is therefore covered
only by constructed tests in `tests/test_conversations.py`, never by the fixture. The same is true
of `messages_without_analysis`, which is 0 there. Both are worth knowing before anyone reads a
green fixture run as evidence the honesty machinery works; it is evidence the arithmetic works.

The fixture is also monotonous in a second way: every finding at every grade is a `payment`. All
86 events in the fixture analyses are `payment` or `appointment`, and `appointment` is not an
obligation kind, so `by_kind` cannot vary there. It is a synthetic mailbox, not a corpus.

## Decided: one absence surface

**Decided** ([wave 32](../waves/32-the-older-absence-was-the-weaker-of-two-commands.md)).
`query --unanswered` answers at the *record* level what `threads --absence` answered at the
message level, so the older command was the weaker of two overlapping surfaces. The CLI is
`query --unanswered [--grade G] [--as-of DATE]`. `threads` no longer joins to `analysis.json`.

The two refusals move with the flag. Default grade is still `verified`. A thread gap is stored on
the index (`threads.uncertain_because`, schema 6) so a finding can be marked uncertain without
rebuilding the graph. Presence search is unchanged: unverified records are still shown and marked.

Folding also gives absence the person model it did not have: `--unanswered` already intersected
with `--person` / `--from` / `--to`.

The message-level join (`unanswered_obligations`) remains as a library. Nothing in the CLI calls
it. The tests that pin the refusals still run against it, and now have a sibling on the index path.

## What is not built

- **Request → response *pairing*.** The original `--absence` answered "did anything come after this
  message", which is the coarse version. "Did the reply actually answer the question" is
  [feature 17](17-query-and-navigation-ui.md)'s LLM-adjudicated tier — **since built** as `relate`,
  and it is why the surviving surface is the record-level query rather than the message-level scan.
- **The other absence questions from 17.** "Says attached, nothing attached", "the same thing asked
  again in different words", contradiction and consistency — none of these is here. This is one
  question class out of several.
- **Per-person last-seen.** `--unanswered --person` filters obligations that mention someone. "Who
  went quiet" as a last-seen date across threads is still the harder question this page deferred
  to 17's entity resolution.
- **Off-channel resolution.** **Shipped** as
  [feature 22](22-off-channel-resolution.md) /
  [wave 35](../waves/35-a-phone-call-is-not-a-quote.md): `annotate` writes a
  sibling `annotations.json` against `(source_file, quote)`; after `index`,
  `query --unanswered` excludes a matching span instead of listing it. Action
  items are still not in `--unanswered` (wave 26).
