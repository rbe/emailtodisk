# 40. Who said it, to whom, about whom, and when

**Status: BUILT. Step 8's model half is built and unmeasured.** Steps 1–7 of the order of work are
built ([wave 95](../waves/95-the-record-knew-who-sent-the-message-not-who-wrote-the-sentence.md)).
Step 8, the prompt batch, is built in
[wave 117](../waves/117-the-example-contradicted-the-schema-and-a-paid-payment-stayed-owed.md);
what a model does with it waits for the owner's measurement, and `reported_speaker` was left out
of it ([feature 38](38-the-same-person-saying-the-opposite-later.md)).
The proposal below is kept as written, in the present tense of 6 October 2026; what was actually
built, and where it diverges, is in *What shipped* at the end. Part of the set indexed in
[`docs/features/README.md`](README.md).

**Original status: PROPOSED.** Not built. The design for review Phase 1
([§6](../AUDIT-2026-09-28.md#6-recommended-sequencing)), written for the owner to decide on.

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

Built as listed, in the order 3, 1, 4–5 (the core), 2, 4–5, 6, 7. Steps 1–7 are built (wave 95)
and step 8 in wave 117, unmeasured. *What shipped* says where the build differs.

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

---

## What shipped

Steps 1–7 are built ([wave 95](../waves/95-the-record-knew-who-sent-the-message-not-who-wrote-the-sentence.md)),
in the order they landed: chat spans (step 3, `d888473`), mail spans (step 1, `9936f87`), the
attribution core (steps 4–5, first half, `e43fec2`), documents and pages (step 2, `cbe0752`), the
index (steps 4–5, `11fa26f`), `query` (step 6, `f9d89ce`), and the workshop and `render` (step 7,
`a3733a1` and `73b8c38`). The proposal and its seven decisions were `4f29e93`, `a6c58e4` and
`e584c63`, which also landed the shared vocabulary. Step 8 was not built then; see *Step 8* below.

No model and no re-analysis was needed. No prompt, no `analysis.json` field and no acquisition
file changed shape, so `schema_version` stays 7, `prompt_id` does not move and no stored analysis
is stale. An existing archive rebuilds its index once (`corpus index`), because `INDEX_VERSION` is
now 11 and `query` refuses an older one.

| module | what it is |
|---|---|
| `archive/envelope.py` | the vocabulary: `Evidence`, `SpanKind`, `Party`, `Moment`, `NamedInText`, `Envelope`, `Span`, and `partition_problem`, which checks that spans cut a text without gap or overlap |
| `archive/quoted_history.py` | `mail_spans` cuts a mail body; `stated_moment` is the archive's one reader of written dates; `party_of` and `parties_of` read names and addresses |
| `archive/chat_spans.py` | `chat_spans` cuts a rendered chat body; `CHAT_LINE` is the one copy of the rendered-line pattern, which the importer imports |
| `archive/letter_cues.py` | `letter_cues` reads the salutation, closing and date line; `document_envelope` joins them with the people the model named |
| `archive/page_cues.py` | `page_envelope` reads an imported page's meta tags and JSON-LD |
| `analysis/attribution.py` | `unit_spans` cuts each cited file by its source's own module; `attribute` locates a quote; `AliasMatcher` finds `about`; `mail_envelope`, `conversation_members`, `own_texts` and `named_in` feed them |
| `index/record_roles.py` | the rows `index` writes for each unit, `about` from the quote, quoted copies, and the coverage block |
| `index/people.py` | `PersonResolver`, the one rule that turns a string into a person, read back from the people tables; `resolve_record_roles` |
| `index/schema.py`, `index/build.py` | `INDEX_VERSION` 11 and the two tables; the walk that fills them |
| `index/query.py`, `cli.py`, `index/saved_queries.py` | the flags, the denominators, the roles on a hit |
| `analysis/verify.py` | `occurs_normalised`, the one rule verification and attribution share |
| `analysis/render.py`, `analysis/pipeline.py`, `analysis/shards.py` | the `said:` line under each record of `unit_summary.md` and the timeline shards; `_said_in` attributes a unit's records with `unit_spans` and `attribute` |
| `index/timeline.py`, `index/unit_view.py` | `record_statements` reads a record's roles from the index for the timeline and for a unit's events |
| `serve/static/who.js`, `query.js`, `timeline.js`, `index.html` | the who-line, the Query inputs, the denominators; `who.js` escapes every value |

The tests are `tests/test_quoted_history.py`, `test_chat_spans.py`, `test_letter_cues.py`,
`test_page_cues.py`, `test_attribution.py`, `test_index_record_roles.py`, `test_query_roles.py`,
`test_render_attribution.py` and `test_workshop_roles.py`, and a pin in `test_verify_strict.py`.

### The model, as built

The envelope and the spans are as proposed. Five things differ.

- **Two tables, not one.** The page proposed one table of `(record, role, person, value,
  resolution, evidence)`. Built: `statements`, one row per record, and `record_roles`, one row per
  party. What is one value per record, where its quote was found and when it was said, is stated
  once and not repeated on every party. And a record nobody can be named for still has a row, so
  "how many records in scope have no speaker" is a count over `statements` and not an inference
  from missing role rows. A future role is still a new value, not a new column.
- **A fifth role, `signer`.** The signer of an "i.A."/"i.V."/"ppa." letter, kept beside the
  organisation that is its author. `--said-by` reads speaker and signer.
- **`page` is a rung of the ladder**, between `letter` and `named-in-text`
  ([decided below](#decided-while-building)).
- **`quoted_from` is two columns**: `quoted_from_unit`, the unit holding the original, and
  `duplicate_of`, the record a hidden copy repeats.
- **The envelope gained what the sources needed**: `passed_on_at`, `signed_by`, `public` and
  `disputed`. A `Span` carries `plain`, its quoting `depth` and `reference_only`.

Where the index keeps it:

| `statements`: one row per event or action item | |
|---|---|
| `record_kind`, `record_id`, `unit_id` | the record, as `events.id` or `action_items.id` |
| `span_kind` | `own`, `quoted`, `forwarded`, `chat`, `document`, `page`; empty when no one span is the record's |
| `location` | `quote`, `citation`, `ambiguous`, `unlocated`, `no-source` |
| `depth`, `reference_only` | the quoting level; whether it is a chat's previous-burst context |
| `said_at`, `said_at_instant`, `said_at_original`, `said_at_precision`, `said_at_evidence` | when it was said: the declared zone's wall clock, the UTC key that orders it, and the stamp as the source stated it (its text when it did not parse); unknown is NULL |
| `passed_on_at` | when it was passed on, as a wall clock |
| `quoted_from_unit` | the unit holding the original of a record read from quoted history, when the archive has it |
| `duplicate_of` | the record of the same kind a hidden copy repeats |

| `record_roles`: one row per party per record | |
|---|---|
| `role` | `speaker`, `addressee`, `passed_on_by`, `signer`, `about` |
| `value`, `name`, `address` | the party as stated |
| `normalised`, `person_id`, `resolution` | what the person model decided: `address`, `conversation`, `name`, `manual`, `shared`, `ambiguous`, `unknown` |
| `evidence` | how it was known: the ladder, and for an `about` found in the record's own quote, `quote` |
| `disputed` | two sources named different parties for this role |
| `cue` | the text that said so, checkable like a quote |

It is derived at `index` time from the files, as decision 1 chose. A role is resolved by the rule
`mentions` are resolved by, and written to `record_roles` and not to `mentions`, so the mention
counts `index` and `query` print mean what they meant before. Indexing one varied archive with the
old and the new `people.py` gave identical mentions, people, aliases, shared names and stats.

### What each source states, as built

| source | author | addressees | said_at |
|---|---|---|---|
| mail, own text | `From` (`headers`) | `To`, `Cc` (`headers`) | `Date` with its offset (`headers`); none when the exporter synthesised it |
| mail, quoted block | the attribution line or the `Von:` block (`quoted-header`); nobody for `>` lines no attribution names | the block's `An:`/`Cc:` where it has them; an attribution line states none | the header's date, read in the declared zone unless it states an offset or zone name |
| mail, forwarded | the forwarded `From` (`forwarded` for the exporter's markers, `quoted-header` for a client's inline forward); passed on by the forwarder, at the enclosing mail's time | the forwarded `To`/`Cc` | the forwarded `Date` |
| chat message | the speaker (`headers`); for a forward, the original author, passed on by the forwarder at that minute; none for a `(system)` note | the reply target (`headers`), else every other member of the conversation (`conversation`); none for a forward or a `(system)` note | the line's minute (`headers`); none for a forward |
| attachment | the letter's closing (`letter`), else the model's named sender (`named-in-text`), else unknown; passed on by the mail's sender at the mail's `Date` | the salutation (`letter`), else the model's named recipient | the date line (`letter`) |
| imported file | as an attachment, with no one passing it on | as an attachment | as an attachment |
| web page | its author meta, JSON-LD author, `article:author`, publisher or site name, else the host it was fetched from (`page`) | the public | its published time (`page`) |

What each reader does not read. The mail cutter does not read quoting by anything but `>` at the
start of a line (`|`, indentation), Lotus Notes headers, an exporter marker inside `>` quoting, an
attribution in another language or prose that introduces a quote ("Wie ich Ihnen schrieb:"), a date
with no year, or a zone name outside RFC 2822 and the Central European ones; a quote under any of
those has no author. The letter reader does not read the address field.

### How a record finds its span

`analysis/attribution.py` cuts each file a unit's records cite by its source's own module and
locates each record's quote in the result by the verifier's own rule, `verify.occurs_normalised`:
on word boundaries, after the normalisation quotes are verified under. A quote that runs across two
`>` lines is found through `Span.plain`. The record takes the envelope of the span that holds it,
read from the first holding span that is the writer's own text, neither quoted history nor a chat's
reference-only context. Where several spans hold it, the authors are kept and every other field only
where all of them agree; a field they disagree on is unknown, because the two copies state two
things. A cited file that was never loaded gets no spans and its records are `no-source`, as
verification found them `missing-source`. The five locations are in
[decided while building](#decided-while-building).

### The coverage block, and the owner's first measurement

`index` prints the owner's first measurement: a coverage block, counts only, no name. This one is
from the six-record synthetic archive of `tests/test_index_record_roles.py`, not from any real
archive:

```
  records               6  (who said each, to whom, about whom, when)
    located      quote 4, unlocated 1, no-source 1
    speaker      document: letter 1, unknown 1
                 mail: headers 1, quoted-header 2, unknown 1
    addressee    document: letter 1, unknown 1
                 mail: headers 1, unknown 3
    about        named-in-text 1  (on 1 record(s))
    quoted       2 read from quoted history: 0 with the original here, 0 hidden as copies
    HTML-only    own text 1, quoted history 2, elsewhere 1  (mail with no plain-text part)
```

It answers what the proposal asked of it. `located` says how each record's quote was found.
`speaker` and `addressee` say, per kind of source, how many are known by headers, quoted headers,
letter cues, a page, the model or the conversation, and how many are unknown (`public` for a page,
which is addressed to everyone). `about` says how many people were found and by what. `quoted` says
how many records were read from quoted history, how many of those have their original in the
archive, and how many are hidden as copies. `context` counts records read from a chat's previous
burst. `HTML-only` is decision 6's measurement. `unattributed` appears when a unit could not be
read: it is counted and its records are `no-source`, never fatal. No number from the owner's
archive is recorded here: an agent never points the pipeline at real data. The owner runs
`corpus index` and reads the block.

### `query`

```bash
uv run corpus query --said-by anna@example.test --kind commitment --said-since 2018-06-01
```

- **Records, not units.** `--said-by`, `--said-to` and `--about` read each record's own roles.
  `--said-by` matches a speaker or a signer. They resolve a value like `--person` does, so a name
  two people answer to includes both and says so. A party the person model left unresolved matches
  its literal value, and only an unresolved row does: a resolved row is its person, whatever it was
  called there. Repeating a flag narrows, and so does adding another, because every filter
  intersects. `--person`, `--from` and `--to` keep their unit-level meaning, by design.
- **When.** `--said-since` and `--said-until` compare `said_at`, the declared zone's wall clock, by
  its day, as `--since` and `--until` compare a record's own date; a partial date includes the period
  it names. (Since [wave 139](../waves/139-a-chat-line-is-said-at-the-second-the-export-stated.md) a
  chat line's `said_at` can be to the second and the bounds take a time; a time is kept by any bound
  that falls in the period it states.) A record nothing dates cannot match and is counted in a note.
- **Copies.** A record read from quoted history whose original is in the archive is hidden by
  default, in `--unanswered` too, and counted in a note. `--with-quoted-copies` shows it, marked
  as a copy of the original (`<unit path>#<ordinal>`).
- **Denominators.** Each role filter prints, per role, how many records in scope it could not
  judge and why: unknown (nothing states one), unresolved, ambiguous, or naming an organisation or
  role. In scope means what the query's other filters select.
- **A hit** carries its ordinal, quote, every role with its evidence, resolution and cue, when it
  was said to the precision the source stated and in which zone it is shown, and where its quote
  lay. Text output adds one line per record, and the quote when a role filter was used; JSON
  carries every field. Within a unit a record with no date of its own sorts by when it was said.
- **An index of another version** is refused with "Rebuild it: corpus index". One of this version
  whose tables were never filled says so instead of answering. Saved queries (`queries.json`) and
  the workshop's `/api/query` carry the new fields.
- **Action items** have `statements` and `record_roles` rows like events, and no `query` surface:
  `query` lists events.

From the two-mail thread of `tests/test_query_roles.py` (synthetic; the `?` is the date column of a
record with no date of its own). The reply quotes the first mail:

```
$ corpus query --said-by "Anna Beispiel"
2024-01-10   mail      2024-01-10_0800_a_1000
             Vertrag
    ?          request     bitte schicken Sie mir d
             by Anna Beispiel [headers] · to Ralf Owner [headers] · 2024-01-10 08:00:00 [headers]
             "bitte schicken Sie mir den Vertrag bis Ende Januar"

1 unit(s) matched · 1 record(s)
--said-by: 2 of 2 record(s) in scope name a resolved person as speaker or signer; 0 cannot match a person: 0 unknown (nothing states one), 0 unresolved, 0 ambiguous, 0 naming an organisation or role.
note: 1 record(s) are quoted copies of a statement whose original message is in the archive, and are listed there rather than here. --with-quoted-copies shows them.
```

With `--with-quoted-copies`, the reply's record is listed too, as
`by Anna Beispiel [quoted-header] · to unknown · 2024-01-10 08:00 [quoted-header] · quoted copy of 2024-01-10_0800_a_1000#0`.

### The render and the workshop

Step 7 puts the answer where people read. The proposal said "the workshop and the timeline show who,
to whom and when beside each record"; built, that is three places.

**`render`** writes a `said:` sub-bullet under each event and action item in `unit_summary.md` and
under each event in the timeline shards. Its form:

```
said: by AUTHORS[, signed by SIGNER,] to ADDRESSEES · WHEN [· passed on by X at T]
      [· from quoted history | · forwarded] [· from the previous burst]
      [· quote not in one passage; the whole file is theirs] [· disputed: FIELD]
said: unknown (ambiguous | unlocated | no-source: the reason)
```

Each party is as the source states it, followed by how it was known in brackets. A page is "to the
public". Real lines, from `tests/test_render_attribution.py`:

```
  - said: by Anna Schmidt \<anna@example.test\> (quoted-header) to unknown · 2018-06-07 10:00 (quoted-header) · from quoted history
  - said: by Hausverwaltung Nord GmbH (letter), signed by Weber (letter), to Frau Schmidt (letter) · 2018-06-07 (letter) · passed on by Ralf Bensmann \<ralf@example.test\> (headers) at 2018-06-08 09:00:00 (headers)
```

It is computed from the unit's own files with `unit_spans` and `attribute`, the functions `index`
uses (decision 1), so `render` needs no index. It has no person model and so resolves no one: it
names a party as the source states it, escaped like every model-authored string in the file. Called
without attributions, every renderer writes what it wrote before, compared byte for byte with the
previous `render.py` on 7,162 renders. A unit whose files cannot be read or cut is rendered as
before and counted in `render`'s closing line. `summarize` writes the line into each
`unit_summary.md` as it goes, but the timeline it writes at the end of a run does not carry it: the
shards gain their lines at the next `render`, the last step of the documented run order. `render`
therefore reads each unit's sources, `email.eml` and `unit_metadata.json`, not only `analysis.json`.

**The workshop** shows the same from the index. Query gains **Said by**, **Said to** and **About**,
each taking several names separated by `;` (never a comma: a display name is often "Schmidt,
Anna"), **Said since** and **Said until**, and **show quoted copies**, all sent as the payload keys
`query` already reads. Each record carries one line: by whom (signed by), to whom, when, passed on
by whom, about whom, whose copy it is, each party with its evidence and with `unresolved`,
`ambiguous`, `shared name` or `disputed` where it applies, and `unknown` with its reason. The role
denominators sit above the hits and the number of hidden copies beside the checkbox. The
timeline's record cards carry the line, and so do a unit's events. A quoted copy stays on the
timeline, marked "quoted copy of …", and is not hidden there, so month counts and centering do not
move. A unit's events join the index on the unit's path and the event's ordinal, and only while the
indexed row cites the same kind, file and quote as `analysis.json`; where it does not, the event
shows no roles and the unit says to rebuild the index (`roles_note`). `who.js` builds the line and
escapes every value, attributes included: a sender named `<img src=x onerror=alert(1)>` renders as
text (checked in Chromium on loopback, and under node in the tests when node is installed).

Not done: the timeline still orders by the date a record is about, not by `said_at`; and action
items are not shown in the workshop, as `query` does not list them either. Two fixes came with it:
the Query view opens on an archive with no `people.json`, and the query form no longer overflows its
pane. `query`'s text says "to the public" for a page, as `render` and the workshop do (`d9a9389`).

### What it cost, and what it answered

Measured on 500 synthetic units (3,000 records), `index` took 1.3 s without attribution, 4.2 s with
it, and 2.2 s once the verifier's word-boundary check became a scan (`11fa26f`, `d2b7787`). The scan
is equal to `\w` on all 1,114,112 code points on Python 3.11 and 3.10, and a test pins it to the
regex it replaced. Measured on 400 synthetic units, `render` went from 0.4 s to 1.2 s; about half of
the added time is parsing each `email.eml`'s headers twice, in `load_unit` and in `mail_envelope`,
which the index pays too and which was left alone.

The review findings it addresses: [RQ1](../AUDIT-2026-09-28.md#rq1) (record-level `--said-by`),
[RV4](../AUDIT-2026-09-28.md#rv4) on the index side (a quoted record is attributed to its own author
and a copy is hidden), and [RQ9](../AUDIT-2026-09-28.md#rq9)'s date half (`--said-since`,
`--said-until`). [RV2](../AUDIT-2026-09-28.md#rv2) and the model's half of RV4 stayed in the prompt
batch (built in wave 117, see *Step 8* below). The audit is a dated snapshot, and neither its findings nor its status banner were edited:
the closure is recorded here and in the wave.

### Decided while building

The owner's seven decisions did not reach these. Each was made in the build, each is recorded with
its reason, and each can be reversed by changing one function.

**1. A web page is `page` evidence.** A page's author, publisher and date are in metadata written
for search engines and link previews: not a header, not a letter's fixed place, not something the
model named. The ladder is now `headers`, `forwarded`, `quoted-header`, `letter`, `page`,
`named-in-text`, `conversation`, `unknown`. A page with no stated author falls back to its
publisher, then its site name, then the host it was fetched from, each still `page` evidence with
the value it was read from as the cue. A page is addressed to the public (`Envelope.public`), which
is not the same as unknown; the coverage block prints it as `public`.

**2. A chat forward is its original author's text, passed on by the forwarder at that minute.**
`Bob (forwarded from Carol): …` is Carol's text, passed on by Bob at that minute. When Carol wrote
it, and to whom, are not stated, so `said_at` and the addressees stay unknown; the group is the
forwarder's audience, not Carol's, and who it was passed on to is not modelled. This replaces
[RC2](../AUDIT-2026-09-28.md#rc2)'s reading, "the forwarder is the speaker", for the record: wave 86
made the forwarder the sender of the rendered line, and the line is unchanged, but a record's chat
actor is now its original author (`_actors_for` in `index/build.py`). A mail forward already read
this way.

**3. A chat's system note has no author and addresses nobody.** A reply to oneself or to a system
note names nobody new, so it counts as no reply target and falls back to the conversation's members.
The members are every speaker of the conversation across the archive's bursts, because one burst
does not hold them all: `conversation_members` reads each burst's `participants`, keyed by the
conversation as the person model scopes it. They are `conversation` evidence, and never include the
speaker.

**4. `about` from the quote: exact aliases, and few of them.** An address matches anywhere in the
quote, as a whole address: `anna@example.test` is not found in `hanna@example.test`. A name of two
or more words matches corpus-wide, on word boundaries after the normalisation quotes are verified
under. A one-word name matches only inside its own chat or when `people.json` lists it, because a
one-word name from a mail header ("Anna", "Buchhaltung") is too often a first name many people share
or a role. The longer occurrence decides: "Maria Schmidt" inside "Anna Maria Schmidt" is part of a
longer name. A string two people answer to, and a string `shared_names` lists, never match.
Nothing is expanded, stripped or fuzzy, and the speaker is not `about` unless the text names them.

**5. Within one file, two parties are one person** when both state an address and the addresses are
equal, or when their names are equal and at least one of them states no address: "Anna Schmidt
<anna@example.test>" in a `From` and "Anna Schmidt" in an attribution line are one author. The rule
is symmetric and not transitive ("Anna" matches "Anna <a@x>" and "Anna <b@y>", which do not match
each other), so every pair is compared. It decides whether a quote sits in one author's text or in
two. Across files the person model decides.

**6. Where a quote is: five locations.** `quote`: it is in the file by the verifier's rule and
every span holding it has the same authors. `citation`: it is not there verbatim, a paraphrase or a
quote running across two messages, but every statement in the file has the same authors, so
whoever wrote the file wrote it. `ambiguous`: it is in spans whose authors differ (the replier
repeating a sentence that also sits in the quoted history, or a chat system note holding the same
words as a person, [RQ5](../AUDIT-2026-09-28.md#rq5)), so choosing one is a guess and the envelope
is unknown. `unlocated`: it is not there verbatim and the file holds more than one author's text,
or none; or it is there only in text nobody wrote, such as a chat's header lines. `no-source`: the
cited file has no spans. They are kept beside the envelope: "nobody is named because the quote sits
in two people's text" and "because the file was never cut" are different findings.

**7. Quoted copies.** A record read from quoted history is a copy when an ancestor of its unit along
the reply graph (`In-Reply-To` and `References`, nearest first, at most 100 steps) holds a record of
the same kind, read from that message's own text, whose quote is the same statement: equal once
normalised, or one inside the other on word boundaries, because the model quotes the same sentence
a little longer or shorter in each and never rewords it. Then it has `quoted_from_unit` and
`duplicate_of` and is hidden by default. Otherwise, when an ancestor's own text holds the quote, it
has `quoted_from_unit` alone and stays shown as the only copy, attributed to its author. When no
ancestor holds it, nothing links it. The copy is kept and marked, never deleted, so a wrong match
can still be found. The original may never have been analysed, so its own text is cut again to look.
Forwards and a chat's carried context are not deduplicated.

**8. A time the exporter made up states no time, and a body nobody can read is nobody's.** A mail
whose `Date` the exporter synthesised (`date_synthesised`) gets no `said_at`: the mail did not
state one. A body the cutter cannot read is one `other` span with no envelope and never the
sender's, because it may hold quoted history, and a quote from someone else's text is attributed
to its author or to nobody. One odd unit never stops `index`: its records count as `no-source`, and
the coverage block says how many units could not be read.

**9. HTML-only mail.** `<blockquote>` loses its `>` markers in conversion. An attribution line that
names its author and a date, or its author's address, with unprefixed text below it quotes
everything after it to the end of its block. An Outlook-style header block does the same, and is
right to, because the older messages follow it. For an inline reply in HTML-only mail this misreads
the replier's own answers as quoted history: the gap decision 6 chose to measure first. `index`
counts the records of mail with a `body_from_html` flag by where their quote lies (own text,
quoted history, elsewhere) in its HTML-only line. An attribution with no date and no address
("Anna schrieb:") quotes only above `>` lines.

**10. Letter cues.** The first salutation is the addressee, the first closing after it is the
author's, and the date line nearest above the salutation is the date (with no salutation: the first
closing in the text, and the first date line that names a place or says "Datum:", else a bare date
near the top). "i.A.", "i.V." and "ppa." make the organisation the author and the signer
`signed_by`. A greeting to a group ("Damen und Herren") names nobody. Each cue is cited by the line
it was read from. A letter's cue and the model's named participant agree when one's words are a
subset of the other's, honorifics and titles dropped and an initial standing for a word with that
letter ("Frau Dr. Müller" and "Dr. Anna Müller"); then the field is one party, with the named
participant's name and address. Where they disagree both are kept, the letter's first, and every row
of that field is `disputed`. The date text is read by `quoted_history.stated_moment`, the archive's
one reader of written dates.

**11. Query.** The role filters intersect. A party the person model left unresolved matches its
literal value. The denominators are counted per role over what the other filters select. Copies are
hidden by default, in `--unanswered` too. `--said-since` and `--said-until` compare `said_at` by
its day in the declared zone (to the second for a chat line that states one, since
[wave 139](../waves/139-a-chat-line-is-said-at-the-second-the-export-stated.md)), which for a mail's own text is the day of its `Date` and for quoted
history or a letter is when that text was written. [Wave 87](../waves/87-a-day-belonged-to-whoever-ran-the-import.md)
expected these flags to filter on `units.date`; they filter on the record's own time.

### Found while building

Three older defects. Two are filed and not fixed: [bug 90](../bugs/extraction.md) (the OpenDocument
converter glues a note into the paragraph that anchors it and repeats it, so a letter's closing is
not recognised) and [bug 91](../bugs/analysis.md) (a verbatim quote that wraps across two `>` lines
verifies only as a near miss). The third is fixed: [bug 92](../bugs/analysis.md), where
`unit_summary.md` wrote the brackets around a participant's address bare, so an address could open
an HTML tag (`e8292fe`). All three pre-date this feature. A fourth was found in the build's own new
code and fixed with it: a stated time with fractional seconds before its zone was read as a wall
time (`76d996e`). Three code comments that still described the old behaviour were corrected
(`7349803`).

### What the build left alone

[Wave 95](../waves/95-the-record-knew-who-sent-the-message-not-who-wrote-the-sentence.md#what-it-deliberately-left-alone)
lists it, among them the timeline's order, the action items, and the second parse of `email.eml`
that `render` pays. Two items were open: the model's half, built since in wave 117 (*Step 8* below; `reported_speaker`
stayed out, with [feature 38](38-the-same-person-saying-the-opposite-later.md)), and closing the
HTML-only gap, which waits on the owner's number from the coverage block.

### Step 8, the model's half (wave 117)

Built in [wave 117](../waves/117-the-example-contradicted-the-schema-and-a-paid-payment-stayed-owed.md),
not measured: no model has run on it.

- **Decision 2 is now applied before the model, not only after it.** A reply's quoted block whose
  original is in the archive reaches the model as the reference-only context block a chat's
  previous burst uses, so it is told to extract nothing from it
  (`quoted_readings.archived_quotes_as_context`, applied by `pipeline.model_input`, and by
  `explain`). "In the archive" is decided by the walk `index` links a quoted copy by
  (`record_roles.thread_ancestors`, public since the wave), so the two cannot disagree. A block
  whose original is absent stays extractable, as decision 2 said, and a forward is never lifted.
  `message_body.txt` is unchanged and verification reads the unit as loaded, so a record the model
  takes from the block anyway still verifies and `index` still attributes it to the quoted author
  and links it to its original. The record this closes is [RV4](../AUDIT-2026-09-28.md#rv4),
  [bug 106](../bugs/analysis.md).
- **Decision 5's `actors` source is built.** The prompt defines `actors` as the people a record
  is about, never who wrote it; `index` writes an `about` row for each, evidence `actors`, after
  the quote's own rows. Only for an analysis made by the current prompt: before the wave nothing
  told the model what `actors` meant, so an older analysis's actors are not evidence, and `index`
  prints how many units that leaves until `summarize --redo-changed-prompt`.
- **The document roles are stated:** sender is whom the document is from, recipient is to whom it
  is addressed, mentioned is whom it is about. [RV2](../AUDIT-2026-09-28.md#rv2), the prompt's
  example in the schema's shape, is [bug 105](../bugs/analysis.md).
- **Left out:** `reported_speaker`, by the owner on 17 November.
