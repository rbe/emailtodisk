# 40. Who said it, and when: a speaker and a time on every record

**Status: PROPOSED.** Not built. The design for review Phase 1
([§6](../AUDIT-2026-09-28.md#6-recommended-sequencing)), written for the owner to decide on. Part of
the set indexed in [`docs/features/README.md`](README.md).

---

## The gap

The question the archive exists to answer starts with *who said what, when*. Today it answers at
the grain of a message or a chat burst, not of the sentence a person wrote:

- **No record knows who said it.** `actors` is whatever the model wrote, and nothing it reads
  defines the field ([RV2](../AUDIT-2026-09-28.md#rv2)). `query --person Anna --kind commitment`
  selects *units* involving Anna, so it lists the owner's own commitment on a message to Anna
  ([RQ1](../AUDIT-2026-09-28.md#rq1)).
- **No record knows when it was said.** `Event.date` is what the text is *about*. "When did X
  say it" is the unit's send time, which no record carries, and date filters use only the first
  ([RQ9](../AUDIT-2026-09-28.md#rq9)).
- **Quoted history is read as the replier's own text.** A reply's quoted history sits inside the
  extraction region. The other party's sentence can be extracted, verified against the reply, and
  filed under the replier, then again under every later reply that quotes it
  ([RV4](../AUDIT-2026-09-28.md#rv4)).

[Feature 38](38-the-same-person-saying-the-opposite-later.md) (reversals) and all of review
Phases 2 and 3 are built on the answer. Its rule is the one this page has to deliver: a quote from
someone else's text is attributed to its own author or to nobody, never to the person quoting it.

## What already exists

- **Chat states both.** A chat body is rendered as `[YYYY-MM-DD HH:MM] Name: text`. At index
  time, `speaker_of_quote` replaces the model's actors with the line's speaker, but only when
  exactly one speaker's messages hold the quote ([RQ5](../AUDIT-2026-09-28.md#rq5), fixed in wave
  86). The line's minute is not used. A forwarded chat message (`Bob (forwarded from Carol): …`)
  is attributed to Bob, who forwarded it.
- **A forwarded message is already marked.** The exporter writes it into `message_body.txt`
  between its own `--- Forwarded message ---` / `--- End of forwarded message ---` lines, with
  its `From`, `Date` and `Subject`. Its author and time are known exactly.
- **A mail's own text has a sender and a time.** These are the `From` header and the `Date`,
  which keeps its offset ([wave 87](../waves/87-a-day-belonged-to-whoever-ran-the-import.md)).
- **The person model resolves strings to people.** It resolves addresses and names to people,
  and keeps "ambiguous" and "unknown" as visible states (`mentions.resolution`).
- **The verifier knows where a quote is.** It finds it on word boundaries after normalisation,
  but it returns a verdict, not the position.

**What is missing is the middle step.** Nothing cuts a mail body into *whose text is this*, and
nothing stores the answer per record.

## The design

Three parts, all deterministic, with no model call:

1. **Segment each source into spans with an author.** A mail body is cut into:
   - the sender's own text;
   - quoted blocks, each with the author and date its header states;
   - forwarded messages.

   Quoted history is recognised by what mail programs write:
   - a `>` prefix;
   - an attribution line (`Am 07.06.2018 um 10:00 schrieb Anna Schmidt <a@x>:`,
     `On Thu, Jun 7, 2018 at 10:00 AM, Anna Schmidt <a@x> wrote:`);
   - Outlook's header block (`Von:` / `Gesendet:` / `An:` / `Betreff:` and the English form), with
     or without `-----Ursprüngliche Nachricht-----`;
   - the forward banners of Gmail, Thunderbird and Apple Mail.

   A chat body is cut into its lines. An attachment's sidecar is one span whose author is not
   known.
2. **Attribute each record.** The verified quote is located with the verifier's own
   normalisation. The span it lies in gives:
   - `speaker` and `said_at`;
   - `quoted_from`: the archive's unit for that earlier message when it is there, otherwise the
     header as written;
   - `attributed_by`, which says how the attribution was reached: `own-text`, `quoted`,
     `quoted-unknown-author`, `forwarded`, `chat-line`, `document` or `ambiguous`.

   A quote found in two spans with different authors is `ambiguous`, never guessed. The speaker
   is resolved through the person model like any mention, so `ambiguous` and `unknown` stay
   visible and counted.

   A forward, in mail or in chat, is attributed to the person it was forwarded *from* when the
   source names them, and the forwarder is kept as who sent it. For chat this changes today's
   answer from Bob to Carol. That follows feature 38's rule that a person is not the speaker of
   words they pass on.
3. **Use it.**
   - `query --said-by PERSON` selects records, not units, and says how many records in scope
     have no resolved speaker.
   - `--said-since` and `--said-until` filter on `said_at`, by its day in the declared zone, the
     rule `units.date` already follows.
   - Every hit carries speaker, `said_at`, quote and ordinal, as text and JSON.
   - Undated statements sort by `said_at`.
   - The workshop and the timeline show who and when beside each record.

## Decisions for the owner

Each has a recommendation. **Decided:** paragraphs go here once settled, not into `DECISIONS.md`.

### 1. Where the attribution lives

| option | for | against |
|---|---|---|
| **a. Derived at `index` time only** (new index columns; `render` and the workshop call the same function) | No schema change and no re-analysis. A better rule reaches the whole archive on the next `index`, in seconds. It is the "derived, rebuildable" side of the line the review praised. | The analysis files alone do not say who spoke. |
| b. Stored in `analysis.json` (schema 7), filled by a model-free pass like `reverify` | Every reader of `analysis.json` sees it. | A migration, and a second copy of a derived fact to keep in step. |

**Recommendation: a.** Who spoke is a fact about the files on disk, recomputed from them, not a
model's output to preserve.

### 2. What happens to records taken from quoted history

The analyses already on disk contain such records. Three ways to treat them now:

- **a. Attribute them to their quoted author, and show them wherever they were found.** Honest,
  but a request quoted by five replies is listed six times.
- **b. Attribute them, and show each once.** When the quoted message is itself in the archive
  (found through `In-Reply-To` / `References`), the copy in the reply is marked as a duplicate of
  the original and hidden by default. Otherwise the quoted copy is the only one, and it stays,
  attributed to its author.
- **c. Hide every record from quoted history.**

**Recommendation: b, and it needs no re-analysis.** It fixes the misattribution half of RV4 at
once. The other half is the model being told not to extract from quoted history, the context
block chat already has. That is a prompt change and joins
[the next prompt batch](../DECISIONS.md#batched-a-prompt-change-next). There the same rule
applies: quoted history whose original is in the archive becomes context, and quoted history
that is the only copy stays extractable.

### 3. Who said what an attachment says

A letter attached to a mail was written by its author, who is often not the person who sent it.
The letterhead may say who that is; no header does.

- **a. Speaker unknown (`document`), with the sender recorded separately as who sent it.**
  `--said-by` leaves these out and says how many. The existing `--from` still finds them.
- b. Speaker = the mail's sender. Right when people send their own letters, and wrong for every
  forwarded notice or letter from a company.
- c. Ask the model for the author: a prompt-batch item, and a guess.

**Recommendation: a.** It says only what is known, and keeps "who sent it" answerable.

### 4. HTML-only mail

When a mail has no plain-text part, its body is rendered from HTML, and `<blockquote>` loses its
`>` markers. Its quoted history is still found by the attribution line or the Outlook header
block, which top-posted replies (most business mail) carry. An inline reply in HTML is not.

- **a. Start with the markers that survive, and measure.** `index` prints what share of mail
  records were attributed, and how.
- b. Also make the exporter write `>` for `<blockquote>`. That needs a re-render of existing
  bodies from `email.eml`.

**Recommendation: a.** Then b, if the owner's numbers show a gap.

### 5. A quoted header's time

"Am 07.06.2018 um 10:00 schrieb" states no offset. It is read in the declared zone, the rule for
any source that states none ([wave 87](../waves/87-a-day-belonged-to-whoever-ran-the-import.md)).
German and English formats are parsed, month names included. A date that does not parse leaves
`said_at` unknown and keeps the header as written. No recommendation is needed unless the owner
corresponds across time zones.

## What it deliberately leaves alone

- **Words quoted inline without a marker.** "Sie schreiben, Sie hätten gezahlt" sits in the
  writer's own text and is attributed to the writer. Who first said it is reported speech, which
  is feature 38's tier b and a prompt-batch question.
- **`actors` stays the model's.** It says who is involved, not who spoke. Defining it is a
  prompt-batch item, kept apart from this deterministic speaker.
- **No model calls, no fuzzy name matching.** A speaker the person model cannot resolve is
  counted, not guessed.

## Order of work, in small modules

1. **`archive/quoted_history.py`**: a mail body into spans. Its fixtures matter more than its code:
   - German and English replies and forwards from Outlook, Thunderbird, Gmail and Apple Mail;
   - `>` quoting, including inline replies;
   - HTML-only bodies.
2. **Record attribution** (`speaker`, `said_at`, `quoted_from`, `attributed_by`) from those
   spans, from chat lines, and for documents. The chat path moves here from `index/build.py` and
   gains the line's minute.
3. **Index version 11.** New columns, filled by `build`, which prints attribution coverage by
   kind.
4. **Query.**
   - `--said-by`, `--said-since` and `--said-until`;
   - hits carrying speaker, `said_at`, quote and ordinal;
   - ordering by `said_at`;
   - the denominators.
5. **The workshop and the timeline** show who and when.
6. **The prompt batch.** Mail quoted history becomes context when the original is in the archive
   (RV4), together with RV2 and the definition of `actors`. Benched before the re-run.

Steps 1–5 need no model and no re-analysis. **The owner's first measurement** is the coverage
`index` prints after step 3: how many mail records are own text, quoted with a known author,
quoted with an unknown author, forwarded, a document's, or ambiguous.
