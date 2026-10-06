# 40. Who said it, to whom, about whom, and when

**Status: PROPOSED.** Not built. The design for review Phase 1
([§6](../AUDIT-2026-09-28.md#6-recommended-sequencing)), written for the owner to decide on. Part of
the set indexed in [`docs/features/README.md`](README.md).

---

## The gap

The question the archive exists to answer starts with *who said what to whom, when*. Today it
answers at the grain of a message, a chat burst or a whole unit, not of the sentence a person
wrote:

- **No record knows who said it.** `actors` is whatever the model wrote, and nothing it reads
  defines the field ([RV2](../AUDIT-2026-09-28.md#rv2)). `query --person Anna --kind commitment`
  selects *units* involving Anna, so it lists the owner's own commitment on a message to Anna
  ([RQ1](../AUDIT-2026-09-28.md#rq1)).
- **No record knows whom it was addressed to.** The recipients are known for a mail as a whole
  and nowhere else.
- **No record knows whom it is about.** "Frau A. hat die Miete nicht gezahlt" is said by the
  writer, to the addressee, *about* Frau A. Only the model's undefined `actors` comes near that.
- **No record knows when it was said.** `Event.date` is what the text is *about*. "When did X
  say it" is the unit's send time, which no record carries, and date filters use only the first
  ([RQ9](../AUDIT-2026-09-28.md#rq9)).
- **Quoted history is read as the replier's own text.** A reply's quoted history sits inside the
  extraction region. The other party's sentence can be extracted, verified against the reply, and
  filed under the replier, then again under every later reply that quotes it
  ([RV4](../AUDIT-2026-09-28.md#rv4)).
- **A document's author is not the person who sent it.** A letter attached to a mail, a scan
  imported from a folder and a page copied from the web each have a writer and an addressee of
  their own. Nothing per record says who they are.

[Feature 38](38-the-same-person-saying-the-opposite-later.md) (reversals) and all of review
Phases 2 and 3 are built on the answer. Its rule is the one this page has to deliver: a quote from
someone else's text is attributed to its own author or to nobody, never to the person quoting it.

## What already exists

- **Chat states the speaker and the minute.** A chat body is rendered as
  `[YYYY-MM-DD HH:MM] Name: text`, with `(reply to … Name)` when the export says which message
  is answered.
  - At index time, `speaker_of_quote` replaces the model's actors with the line's speaker, but
    only when exactly one speaker's messages hold the quote
    ([RQ5](../AUDIT-2026-09-28.md#rq5), fixed in wave 86).
  - The minute and the reply target are not used.
  - A forwarded chat message (`Bob (forwarded from Carol): …`) is attributed to Bob, who
    forwarded it.
- **A forwarded mail is already marked.** The exporter writes it into `message_body.txt` between
  its own `--- Forwarded message ---` / `--- End of forwarded message ---` lines, with its `From`,
  `To`, `Cc`, `Date` and `Subject`.
- **A mail's own text has a sender, recipients and a time.** These are the `From`, `To` and `Cc`
  headers, and the `Date`, which keeps its offset
  ([wave 87](../waves/87-a-day-belonged-to-whoever-ran-the-import.md)).
- **Documents already name their people, per file.** The model reports the people a document
  names as `sender`, `recipient` or `mentioned`, each with the quote that names them. That quote
  is verified like an event's, and the participant keeps the file it came from (provenance
  `document`, schema 7). They sit beside the header participants in the index, but no record is
  linked to them.
- **The person model resolves strings to people.** It resolves addresses and names to people,
  and keeps "ambiguous" and "unknown" as visible states (`mentions.resolution`).
- **The verifier knows where a quote is.** It finds it on word boundaries after normalisation,
  but it returns a verdict, not the position.

**What is missing is the middle step.** Nothing cuts a source into *whose text is this, written
to whom*, and nothing stores the answer per record.

## The model: one envelope per stretch of text, three roles per record

Every source is cut into **spans**: stretches of text with one **envelope**.

| envelope field | meaning |
|---|---|
| `author` | who wrote or said this span |
| `addressees` | to whom: the recipients, the reply target, the letter's addressee |
| `passed_on_by` | who handed someone else's text on: a forwarder, or the mail sender of an attachment |
| `said_at` | when it was written or said |
| `evidence` | how each was known (see below) |

A record (event, action item) takes the envelope of the span its verified quote lies in. It
gains:

- `speaker` (the author);
- `addressees`;
- `passed_on_by`;
- `said_at`;
- `quoted_from` (the earlier message, when the span is quoted history);
- `about`: the people the record is about.

This is the same for every source. A new source (SMS, Signal, `.msg`, mbox) only has to cut its
own text into spans with envelopes; everything after that, from the index to the queries, is
shared.

**Evidence** is kept per field and shown with every hit, so a reader can see how strong each
claim is. From strongest to weakest:

1. `headers`: a mail envelope or a chat export, ground truth;
2. `forwarded`: the exporter's own forward markers, which carry the forwarded headers;
3. `quoted-header`: "Am … schrieb Anna Schmidt", Outlook's "Von:/An:/Gesendet:" block;
4. `letter`: what a document states in fixed places, described below;
5. `named-in-text`: the model named this person in this role, and the quote naming them is
   verified;
6. `conversation`: the members of the chat, when no reply target narrows it;
7. `unknown`.

### How each source states it

| source | author | addressees | said_at |
|---|---|---|---|
| mail, own text | `From` (`headers`) | `To`, `Cc` (`headers`) | `Date`, with its offset |
| mail, quoted block | the attribution line or `Von:` (`quoted-header`) | `An:`/`Cc:` when the block has them, else unknown | the header's date, in the declared zone |
| mail, forwarded | the forwarded `From` (`forwarded`); the forwarder is `passed_on_by` | the forwarded `To`/`Cc` | the forwarded `Date` |
| chat line | the line's speaker (`headers`); for a forward, the person it was forwarded from, with the forwarder as `passed_on_by` | the reply target when stated (`headers`), else the conversation's other members (`conversation`) | the line's minute |
| attachment | the document's own author (`letter`, else `named-in-text`, else unknown); the mail's sender is `passed_on_by` | the document's own addressee, the same way | the letter's date line, else unknown; the mail's `Date` is kept as when it was passed on |
| imported document | as an attachment, with no one passing it on | as an attachment | as an attachment |
| web page | the page's stated author or publisher, else the site | the public | the page's stated date, else unknown |

**What a document states in fixed places.** These cues are deterministic and cited like a quote:

- **Addressee:** the salutation ("Sehr geehrte Frau Dr. Müller", "Dear Ms Smith").
- **Author:** the closing formula and the name under it ("Mit freundlichen Grüßen", "Kind
  regards", "Hochachtungsvoll"). "i.A." and "i.V." mean the signer writes for someone else: the
  organisation in the closing or the letterhead is the author, and the signer is kept beside it.
- **Date:** the date line ("Berlin, 07.06.2018", "Datum:").
- **Not read:** the address field. It depends on a page layout that extracted text does not keep.

Where these cues and the model's named participants agree, the field is settled. Where only one
says, its evidence says which. Where they disagree, the field is `ambiguous` and both are shown.

### About whom

`about` comes from three places, each kept with its evidence:

- **Names in the quote itself:** an address, or a name the person model holds as an alias,
  matched exactly. "Frau Schmidt" counts only if that string is an alias of one person;
  `people.json` can add it. No fuzzy matching.
- **For a document,** the people the model named as `mentioned` in that file, with verified
  quotes.
- **The model's `actors`,** once the prompt batch defines it as "the people this record is
  about", not who said it.

The speaker is not `about` unless the text is about them too ("ich habe gezahlt"). Reported speech
("Frau A. gab an, dass …") stays the writer's statement: Frau A. is `about`, and becoming her
`reported_speaker` is [feature 38](38-the-same-person-saying-the-opposite-later.md)'s tier b.

### Using it

- **`query`:**
  - `--said-by PERSON`, `--said-to PERSON` and `--about PERSON` select records, not units.
    `--person` keeps meaning any role.
  - `--said-since` and `--said-until` filter on `said_at`, by its day in the declared zone, the
    rule `units.date` already follows.
  - Every hit carries speaker, addressees, `said_at`, quote, ordinal and the evidence of each.
  - Every person query says how many records in scope have no resolved speaker, addressee or
    subject.
  - Undated statements sort by `said_at`.
- **The workshop and the timeline** show who, to whom and when beside each record.
- **The index** keeps one table for all of it: `(record, role, person, value, resolution,
  evidence)`, with role one of `speaker`, `addressee`, `passed_on_by` and `about`. A future role
  is a new value, not a new column.

## Decisions for the owner

Each has a recommendation. **Decided:** paragraphs go here once settled, not into `DECISIONS.md`.

**Decided** (6 October 2026): the owner accepted all seven recommendations: 1a, 2b, 3a, 4a, 5a,
6a and 7 as written.

### 1. Where the attribution lives

- **a. Derived at `index` time** (`render` and the workshop call the same functions). No schema
  change and no re-analysis. A better rule reaches the whole archive on the next `index`.
- b. Stored in `analysis.json` (schema 8) by a model-free pass like `reverify`. Every reader of
  the file sees it, at the cost of a migration and a second copy of a derived fact.

**Recommendation: a.** Who spoke to whom is a fact about the files on disk, recomputed from them.
The model's own part, the named participants and `actors`, is already stored where it belongs.

### 2. Records already taken from quoted history

- a. Attribute them to their quoted author, and show them wherever they were found.
- **b. Attribute them, and show each once.** When the quoted message is in the archive (through
  `In-Reply-To` / `References`), the copy in the reply is marked as a duplicate and hidden by
  default. When it is the only copy, it stays, attributed to its author.
- c. Hide every record from quoted history.

**Recommendation: b, with no re-analysis.** The model-side half of RV4 joins the prompt batch:
quoted history whose original is in the archive becomes context, and the only copy stays
extractable.

### 3. A document's author and addressee

- **a. From the document itself**, as in the table: the letter cues first, then the model's
  verified named participants, with the mail's sender as `passed_on_by`. Unknown only when the
  document names no one.
- b. The mail's sender as the author. Right for people who send their own letters, and wrong
  for every forwarded notice or letter from a company.
- c. Unknown, with only the mail's sender kept.

**Recommendation: a.** It uses what the documents state, and what the pipeline already extracts
with verified quotes, and says how each was known.

### 4. Addressees nobody states

A chat message in a group with no reply target, or a quoted block whose header names only its
author:

- **a. The chat's members, as `conversation` evidence, and unknown for the quoted block.**
- b. Unknown in both cases.
- c. A guess: the replier for the quoted block, the previous speaker for the chat message.

**Recommendation: a.** In a group chat, everyone in the conversation was addressed. "The replier
must have been the addressee" is a guess.

### 5. About whom

- **a. Exact names and addresses in the quote, plus documents' `mentioned` people, plus `actors`
  once defined**, each with its evidence.
- b. Only `actors`, after the prompt batch.

**Recommendation: a.** The first two need no model run. `about` is useful before the next re-run.

### 6. HTML-only mail

When a mail has no plain-text part, `<blockquote>` loses its `>` markers in the body. Quoted
history is still found by the attribution line or Outlook's header block, which top-posted
replies carry.

- **a. Measure first.** `index` prints the share of records attributed, and how.
- b. Also make the exporter write `>` for `<blockquote>`, which means re-rendering bodies from
  `email.eml`.

**Recommendation: a, then b if the owner's numbers show a gap.**

### 7. Times that state no zone

A quoted header ("Am 07.06.2018 um 10:00"), a letter's date line, or a page's date is read in the
declared zone, the rule for any source that states none. German and English formats are parsed,
month names included. One that does not parse leaves `said_at` unknown and keeps the text.

## What it deliberately leaves alone

- **Words quoted inline without a marker.** "Sie schreiben, Sie hätten gezahlt" sits in the
  writer's own text. It is the writer's statement and is `about` the person named. Who first said
  it is feature 38's tier b.
- **A letter's address field.** It is not read from text that lost its layout. The salutation and
  the model's verified recipient cover it.
- **No fuzzy name matching and no guessed roles.** A person the person model cannot resolve is
  counted. A role nothing states is unknown.

## Order of work, in small modules

1. **The envelope and the mail spans** (`archive/quoted_history.py`): own text, quoted blocks and
   forwards. The fixtures are German and English replies and forwards from Outlook, Thunderbird,
   Gmail and Apple Mail, with `>` quoting, inline replies and HTML-only bodies.
2. **Document envelopes** (`archive/letter_cues.py`): salutation, closing with "i.A."/"i.V.", and
   date line. Joined with the named participants already extracted.
3. **Chat envelopes.** Speaker, reply target or conversation, minute, and forwards. This replaces
   `speaker_of_quote`'s use in `index/build.py`.
4. **Record roles.** Each record gets its span's envelope, plus `about` from the quote and the
   document's `mentioned` people.
5. **Index version 11.** The record-roles table, filled by `build`, which prints coverage by
   source kind and role.
6. **Query.**
   - `--said-by`, `--said-to`, `--about`, `--said-since` and `--said-until`;
   - hits with roles and evidence;
   - ordering by `said_at`;
   - the denominators.
7. **The workshop and the timeline.**
8. **The prompt batch.** Benched before the re-run:
   - RV4's context block for quoted history whose original is in the archive;
   - RV2;
   - `actors` defined as "about";
   - the document roles stated plainly: sender = whom the document is from, recipient = to whom
     it is addressed;
   - `reported_speaker`, if feature 38's fixtures confirm it.

Steps 1–7 need no model and no re-analysis. **The owner's first measurement** is the coverage
`index` prints after step 5, by source kind and role:
- how many speakers are known by headers, quoted headers, letter cues or the model, and how many
  are unknown;
- the same for addressees;
- how many `about` people were found.
