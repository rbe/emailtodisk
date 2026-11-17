# 38. The same person, saying the opposite later

One design idea proposed by the project owner, part of the set indexed in
[`docs/features/README.md`](README.md) — read that first for how these ideas rank against each
other.

**Status: PROPOSED.** Not built. Its two prerequisites are built. The attribution layer
([review Phase 1](../AUDIT-2026-09-28.md#6-recommended-sequencing), [feature 40](40-who-said-it-and-when.md),
[wave 95](../waves/95-the-record-knew-who-sent-the-message-not-who-wrote-the-sentence.md)) gives every
record a resolved speaker where one can be named, and a `said_at`. The decision about time it also
waited on ([audit L4](../AUDIT-2026-08-22.md#l4), DECISIONS #32) is built as
[wave 87](../waves/87-a-day-belonged-to-whoever-ran-the-import.md): statements order by the
instant, and a day is the archive's `time_zone`'s. The owner ranked it first of the two divergence
views; the sibling view, *two people's accounts of one occasion*, reuses almost all of it
([below](#the-sibling-view-two-accounts-of-one-occasion)).

---

## The question

For one person: **which of their statements does a later statement of theirs contradict?**

- "Ich habe der Terminverschiebung zugestimmt" in March, and "Einer Verschiebung habe ich nie
  zugestimmt" in June.
- "I received the invoice on 3 May", and later "I never received an invoice".
- A commitment ("Ich bringe das Paket am Freitag") followed by a denial that it was ever made.

The goal is to answer this with every pair shown as **two verbatim, verified quotes**, each with
who said it, when it was said, and a link to its source.

[Feature 17](17-query-and-navigation-ui.md#contradiction-and-consistency) named the question and
left it unanswerable. What is missing is not search: search returns the two statements as
unrelated hits and leaves the reader to notice. What is needed is an edge between two records,
built the way [relations](../../src/email_to_disk/index/relations.py) built *answers*.

## What it must refuse

These follow the project's existing refusals, applied to a claim that is more damaging to get
wrong than an unanswered request.

- **It never says someone lied.** It says: *these two statements by the same person are
  candidates for a contradiction, for this stated reason*. The human judges. Nothing in the
  output, the CLI or the workshop uses a word stronger than *reversal candidate*.
- **Same speaker means the same resolved person.** That comes from the attribution layer, never
  from a name match. A statement whose speaker is unresolved is counted and left out, the same
  way a person query reports the mentions it cannot reach.
- **A quote from someone else's text is not their statement.** Quoted mail history, a forwarded
  message, and the carried context block of a chat burst are attributed to their own author or
  to nobody (review [RV4](../AUDIT-2026-09-28.md#rv4), [RQ5](../AUDIT-2026-09-28.md#rq5)).
  Without this, a person would "contradict themselves" every time they quote the other side.
- **An unconfirmed quote cannot create a contradiction.** The grade floor defaults to
  `verified`, for [feature 19](19-absence-queries.md)'s reason: a finding about the relation
  between two records must not rest on a record that may not exist. `--grade near_miss` lowers
  the floor explicitly.
- **Reported speech is not the person's own statement.** When one party writes down what another
  said ("Frau A. gab an, dass …"), the speaker is the writer. Such records are listed separately,
  labelled *as reported by X* (see [Tier b](#tier-b-what-others-record-them-as-saying)), and never
  paired as if the person had written them.

## Prerequisites

1. **Record-level `speaker` and `said_at`** (review Phase 1). A chat line states both. For a mail
   quote, they come from whether the quote sits in the author's own text or in a quoted block.
   `said_at` is what orders the pair. `Event.date` is what the statement is *about*, and is often
   empty for a statement.
2. **A time decision** (L4). A pair is ordered by `said_at`, across mail (an offset in the
   `Date` header) and chat (phone time, no offset). Without one frame, two statements made an
   hour apart can come out in the wrong order.
3. **The Phase 0 verification fixes** ([RV1](../AUDIT-2026-09-28.md#rv1),
   [RV6](../AUDIT-2026-09-28.md#rv6)). A verifier that certified "keine" → "eine" would
   manufacture exactly the reversals this feature reports.

## Design

### 1. Candidates, deterministically

The lesson of `relate` is that candidates, not the judge, decide the quality: the adjudicator
confirmed none of 260 tier-2 candidates on the owner's archive. So this page spends its effort
on the candidate set and keeps the model step optional.

**Scope.** Records with a resolved speaker, at or above the grade floor, of kind `statement`,
`decision`, `commitment` or `request`. Each record is paired only with **later** records by the
**same** speaker. There is no time window: a reversal across two years is the interesting kind.

**A pair needs a key, and every key is printed on the pair.**

| key | pairs two records when | why it is a reasonable key |
|---|---|---|
| `same-occasion` | both carry a readable `date` at day precision or finer, on the same day | the strongest key: two statements about the same occasion |
| `shared-topic` | both mention the same resolved topic from `people.json` (a place, an organisation, a role) | already resolved by hand, so not a guess |
| `shared-terms` | they share rare content terms, ranked by BM25 over the speaker's own records in the existing FTS5 index | lexical, explainable ("shares: Verschiebung, zugestimmt"), no embeddings |

At most three candidates per record, as with `MAX_HEURISTIC_CANDIDATES`. Otherwise one busy
subject pairs with everything after it, and a hundred candidates are not a stronger finding than
three.

**Polarity is a ranking signal, not a filter.**

- A pair where exactly one quote carries a negation marker ranks first.
- Not every reversal is negated ("weekends suit me" → "weekends are impossible"), so a pair
  without that difference is kept, not dropped.
- The markers are a short per-language list kept as data beside the code. This is the one place
  a language-specific list is acceptable: it orders candidates for a human and decides nothing.
  The verifier, which decides, stays language-neutral.

### 2. Storage

Candidate pairs are `relations` rows with a new `type`, `reversal`, directed from the earlier
record to the later one:

- `derivation` is the key (`same-occasion` | `shared-topic` | `shared-terms`), or `model` /
  `rejected` after adjudication;
- `detail` names the shared date, topic or terms.

They are derived, so `index` rebuilds them, and `INDEX_VERSION` is bumped. Relations already
separate derivations, so no reader confuses a reversal candidate with an answer edge. Readers
filter on `type`.

### 3. Adjudication, optional and local

`relate --reversals` asks the local model one question per candidate: *can both statements be
true at the same time?* Only an explicit **no** confirms. Unsure, malformed or yes is recorded as
`rejected`, and the row is kept, as with `relate` today.

Verdicts are stored beside `relations.json` and keyed on each record's identity (unit path, kind
and a hash of the quote), never on its position in `analysis.json`. Audit
[I1](../AUDIT-2026-08-22.md#i1) is what happens otherwise.

Before any run on the archive, the adjudicator is calibrated on fixtures with known answers in
both directions, as [feature 19](19-absence-queries.md) and `test-relations` do for answers. An
adjudicator that says no to everything was the last instrument this project had to withdraw.

### 4. Surfaces

- `corpus query --reversals [--person P] [--said-since D] [--said-until D] [--grade G]`:
  one block per pair, earlier then later, each with `said_at`, speaker, kind, quote, grade and a
  source link, plus the key.
- Every run prints its denominators: how many of P's statements have a resolved speaker, a
  `said_at`, and a verified quote, and how many were left out for each reason.
- The workshop gets a *Changed positions* tab on a person, with the two quotes side by side.
  Each pair can take a human note (`confirmed`, `not a reversal`, free text), stored like
  `annotations.json`. The note records the reader's judgement and never deletes the pair.
- An export writes a per-person list of confirmed pairs as Markdown or PDF, with citations,
  for a reader outside the tool.

### Tier b: what others record them as saying

A large share of what a person is held to is written by someone else: minutes, a report, a
letter summarising a call. Pairing P's own statement with P's words *as reported by X* is often
the most important comparison. It is also the weakest evidence, because the writer may have
recorded P wrongly.

This needs one extracted field the schema does not have: `reported_speaker`, the person whose
words a record reports. That is a prompt and schema change, so it joins
[the next prompt batch](../DECISIONS.md#batched-a-prompt-change-next) as one archive re-run.
**Decided 17 November (the owner): not in module 9's batch**
([wave 117](../waves/117-the-example-contradicted-the-schema-and-a-paid-payment-stayed-owed.md)),
so it waits for a batch after that one.
Pairs from tier b are listed in their own section, and every quote is labelled with both
speaker and writer.

## The sibling view: two accounts of one occasion

The same machinery with one condition inverted: **different** speakers, same `same-occasion` or
`shared-topic` key, and statements about it that cannot both hold. It needs no further schema
work beyond this page. It comes second because its candidate set is larger: every occasion with
two participants has two accounts, most of which agree. Its adjudication question differs
slightly (*do these two accounts of the same occasion conflict?*).

## Measuring it

Measure it before trusting it, using the house instrument
([`bench-a-change`](../../.claude/skills/bench-a-change/SKILL.md)).

A synthetic fixture group, `reversals`, holds threads with:

- known reversals, with and without a negation word;
- decoys:
  - the same subject restated with the same polarity;
  - a negation in an unrelated clause;
  - a person quoting the other side's words;
  - two people disagreeing (which belongs to the sibling view, not this one);
  - a position revised with a stated reason.

The last decoy is still worth showing, but it is a different finding from a silent reversal.

Numbers to report:

- candidate recall on the true pairs;
- candidates per statement;
- precision after adjudication;
- how often the key was `same-occasion` versus `shared-terms`.

Only the first two need no model.

## Order of work

1. The fixture group, and a deterministic test of candidate generation over it.
2. Candidates, the `reversal` relation type, `query --reversals` and its denominators.
3. The workshop tab and the human note.
4. Optional adjudication, calibrated first.
5. `reported_speaker` in a prompt batch of its own, if tier b's value is confirmed on the
   fixtures. **Decided 17 November:** not in module 9's batch, which fixes open bugs only; each
   extra field can cost recall on the others, and this feature's own batch costs the owner one
   more archive re-run.
6. The sibling view.

## Open decisions

Registered as [DECISIONS #31](../DECISIONS.md).

- **Negation markers as data in the repository**, starting with German and English. The
  recommendation is yes: they only rank candidates.
- **The grade floor.** The recommendation is `verified` by default, as for `--unanswered`.
- **Tier b placement.** Reported speech could share the reversal list or have its own. The
  recommendation is its own section of the same output, labelled on every quote.
