# The record knew who sent the message, not who wrote the sentence

Wave 95: [feature 40](../features/40-who-said-it-and-when.md), review Phase 1, built except its
prompt batch. Every record says who said it, to whom, about whom and when, read from the files at
`index` time with no model call. Part of the development log split described in
[`docs/waves/README.md`](README.md).

---

The question the archive exists to answer starts with *who said what to whom, and when*. It
answered at the grain of a message, a chat burst or a whole unit:

- A record's speaker was the model's `actors`, which nothing the model reads defines
  ([RV2](../AUDIT-2026-09-28.md#rv2)). `query --person Anna --kind commitment` selected *units*
  involving Anna, so it listed the owner's own commitment on a message to Anna
  ([RQ1](../AUDIT-2026-09-28.md#rq1)).
- A reply carries the other party's sentence in its quoted history, inside the extraction region.
  The model could extract it, the verifier confirmed it against the reply, and it was filed under
  the replier, then again under every later reply that quoted it
  ([RV4](../AUDIT-2026-09-28.md#rv4)).
- No record had a time it was said. A date filter read the date a record is *about*
  ([RQ9](../AUDIT-2026-09-28.md#rq9)).
- A document's writer and addressee were nowhere. A letter, an imported scan and a copied page each
  have their own; the sender of the mail that carried the file is not that writer.
- A forwarded chat message was the forwarder's, as [wave 86](86-a-one-letter-change-was-still-a-verified-quote.md)
  had decided for [RC2](../AUDIT-2026-09-28.md#rc2).

Waves 86 and 87 had laid the ground: a chat quote refused when two people's messages held it
([RQ5](../AUDIT-2026-09-28.md#rq5)), and one declared zone that decides which day a moment belongs
to. This wave is the layer on top, and its shape is one idea. Every source is cut into **spans**,
each with one **envelope** (who wrote it, to whom, who passed it on, when, and how each was known),
and a record takes the envelope of the span its verified quote lies in. The owner accepted all
seven recommendations on 6 October. The result is derived from the files on disk, so
`analysis.json` is untouched (`schema_version` stays 7), `prompt_id` does not move, nothing is
stale, and a better rule reaches the whole archive on the next `index`.

## What changed

**One vocabulary** (`archive/envelope.py`). `Evidence` is the ladder of how a field was known,
strongest first: `headers`, `forwarded`, `quoted-header`, `letter`, `page`, `named-in-text`,
`conversation`, `unknown`. An `Envelope` holds authors, addressees, who passed it on and when, a
signer, when it was said, whether it is addressed to the public, and which fields are disputed;
empty means unknown, because a guess is not a value. A `Span` is a stretch of one file's text with
one envelope, with its offsets, its kind, its quoting depth, and `plain`: the text without the
`>` markers a client added, so a quote that runs across two quoted lines is still found.
`partition_problem` checks that spans cut a text without gap or overlap.

**Four cutters, one per source.**

- **Mail** (`archive/quoted_history.py`). `message_body.txt` is cut into the sender's own text,
  quoted history and forwarded messages. It reads the exporter's forward markers; attribution
  lines in German and English, wrapped over up to three lines; Outlook-style `Von:`/`Gesendet:`
  header blocks with their older history below; a client's inline forward; and `>` quoting at any
  depth, with inline replies and Apple Mail's attribution inside the quote. Quoted history is its
  author's or nobody's, never the replier's. A body it cannot cut is one span of nobody's text. It
  never raises.
- **Chat** (`archive/chat_spans.py`). One span per rendered message. The speaker, the reply target
  and the minute are the export's own statement; with no reply target, the addressees are the
  conversation's other members. Headers and context markers are nobody's. The previous burst's
  messages are `reference_only`.
- **Documents** (`archive/letter_cues.py`). The first salutation names the addressee, the first
  closing after it and the name under it the author, and the date line above it the date. They are
  joined with the people the model already named in that file with verified quotes.
- **Pages** (`archive/page_cues.py`). An `import-url` page's author (else its publisher, else the
  site it came from) and its published time come from its meta tags and JSON-LD. It is addressed to
  the public.
- **One reader of written dates.** `quoted_history.stated_moment` reads German and English dates,
  numeric and with month names, 12- and 24-hour clocks. A time with no zone is a wall time in the
  declared zone; a stated offset or zone name is kept; one that does not parse keeps its text and
  has no stamp. Letter cues and page cues call it too.

**Finding a quote in its spans** (`analysis/attribution.py`). A quote is located by the verifier's
own rule, `verify.occurs_normalised`, and its record takes the envelope of the span that holds it.
Five locations say how: `quote`, `citation`, `ambiguous`, `unlocated`, `no-source`
([decided while building](../features/40-who-said-it-and-when.md#decided-while-building)). Authors
are compared as people within one file, so one speaker saying it twice is one speaker, and a quote
held by two different authors is `ambiguous` and belongs to neither.

**The index** (`INDEX_VERSION` 11). Two tables, filled by `index` and never by `analysis.json`:

- `statements`, one row per record: where its quote lies and in what kind of span, when it was
  said (the declared zone's wall clock, the UTC key that orders it, and the stamp as stated), when
  it was passed on, which unit a quoted record was read from, and which record a hidden copy
  repeats.
- `record_roles`, one row per party: `speaker`, `addressee`, `passed_on_by`, `signer`, `about`,
  with how each was known, whether two sources disagreed, and the text that said so. A role is
  resolved to a person by `PersonResolver`, the one rule `mentions` are resolved by, read back from
  the people tables; the rows are not mentions, so the mention counts mean what they meant. Indexing
  one varied archive with the old and the new `people.py` gave identical mentions, people, aliases,
  shared names and stats.
- `about` comes from the exact names and addresses in the quote and from the people the model named
  as `mentioned` in a document. A record read from quoted history is linked along the reply graph to
  its original, and marked a copy when the original has a record of its own text that is the same
  statement.
- Why two tables, and not the one the proposal named: [feature 40](../features/40-who-said-it-and-when.md#the-model-as-built).

**`index` prints the owner's first measurement.** A coverage block: records by where their quote
lies, speakers and addressees by kind of source and evidence, `about` by evidence, records read
from quoted history and how many are hidden copies, and records of HTML-only mail by where their
quote lies (the gap decision 6 measures). Counts only, no name. One unit it cannot attribute is
counted, never fatal.

**`query` selects records** (`index/query.py`, `cli.py`). `--said-by`, `--said-to` and `--about`
read each record's own roles, so the owner's commitment on a message to Anna no longer answers
`--said-by Anna` ([RQ1](../AUDIT-2026-09-28.md#rq1)). `--person`, `--from` and `--to` keep their
unit-level meaning, by design: a person *in* a unit is a different question from a person who said
a record. `--said-since` and `--said-until` filter on when the record was said, by its day in the
declared zone ([RQ9](../AUDIT-2026-09-28.md#rq9), its date half). A copy of a quoted record whose
original is in the archive is hidden by default, in `--unanswered` too, and counted;
`--with-quoted-copies` shows it. Each role filter prints how many records in scope it could not
judge, and why. Each hit carries its ordinal, quote, roles with evidence and resolution, when it
was said, and where its quote lay. An index built before version 11 is refused until rebuilt.

**The verifier shares its rule and stops compiling it.** `match_quote` and attribution both decide
with `verify.occurs_normalised`, so an answer to "where is this quote?" cannot disagree with the
verifier about whether it is there. The word-boundary check became a scan, equal to `\w` on all
1,114,112 code points on Python 3.11 and 3.10 and pinned by a test against the regex it replaced.

**`render` says it** (`analysis/render.py`, `analysis/pipeline.py`, `analysis/shards.py`). Under each
event and action item in `unit_summary.md`, and under each event in the timeline shards, a `said:`
sub-bullet gives the author (and an "i.A." signer), the addressees and when, each with its
evidence, then who passed it on and when, "from quoted history", "forwarded", "from the previous
burst", "quote not in one passage; the whole file is theirs" or "disputed", or `unknown` with the
reason; a page is "to the public". Two lines from the tests, a reply's quoted history and a forward:

```
  - said: by Anna Schmidt \<anna@example.test\> (quoted-header) to unknown · 2018-06-07 10:00 (quoted-header) · from quoted history
  - said: by Hausverwaltung Nord \<info@hv-nord.test\> (forwarded) to Ralf Bensmann \<ralf@example.test\> (forwarded) · 2018-06-05 08:30:00 (forwarded) · passed on by Ralf Bensmann \<ralf@example.test\> (headers) at 2018-06-08 09:00:00 (headers) · forwarded
```

- **The same functions as the index** (decision 1): `unit_spans` cuts each unit's sources and
  `attribute` locates each record, so `render` needs no index. Names are as the source states them,
  because `render` has no person model, and every one is escaped.
- **Without attributions every renderer writes what it did before.** Compared with the previous
  `render.py` on 7,162 renders, byte for byte. A unit whose files cannot be read or cut is rendered
  as before and counted in `render`'s closing line.
- `summarize` writes the line into each `unit_summary.md` as it goes. Its end-of-run timeline does
  not carry it, so the shards gain their lines at the next `render`, the last step of the documented
  run order.
- `render` now reads each unit's sources, `email.eml` and `unit_metadata.json`, not only
  `analysis.json`. Measured on 400 synthetic units, it went from 0.4 s to 1.2 s.

**The workshop says it** (`index/timeline.py`, `index/unit_view.py`, `serve/static/who.js`,
`query.js`, `timeline.js`). From the index, so it reads the same as a query hit.

- **Query** gains **Said by**, **Said to** and **About** (several names, separated by `;`, because a
  display name is often "Schmidt, Anna"), **Said since** and **Said until**, and **show quoted
  copies**. The payload keys are the ones `query` already reads. Each record shows one line: by whom
  (signed by), to whom, when, passed on by whom, about whom, each with its evidence, `unresolved`,
  `ambiguous`, `shared name` or `disputed` where it applies, and `unknown` with its reason. The role
  denominators sit above the hits, and the number of hidden copies beside the checkbox.
- **The timeline's record cards** carry the same line. A quoted copy stays on the timeline, marked
  "quoted copy of …": it is not hidden there, so month counts and centering do not move.
- **A unit's events** carry it too. The index numbers a unit's events by their place in
  `analysis.json`, so the join is the unit's path and the event's ordinal, made only while the
  indexed row cites the same kind, file and quote as the analysis on disk. Where it does not, the
  event shows no roles and the payload carries `roles_note`, which says to rebuild the index.
- **Every value is escaped**, attributes included, in `who.js`. A sender named
  `<img src=x onerror=alert(1)>` renders as text: checked in Chromium on loopback, and under node in
  the tests when node is installed (the test skips otherwise).
- Two fixes on the way: the Query view opens on an archive with no `people.json` (it hung on
  "Loading the shelf…"), and the query form no longer overflows its pane.
- `query`'s text says "to the public" for a page record, as `render` and the workshop do
  (`d9a9389`).

**Found on the way.**

- A time with fractional seconds before its zone (`2018-06-07T08:00:00.000Z`, which JavaScript's
  `toISOString()` writes and pages put in their JSON-LD) was read as a naive wall time, so in the
  declared zone: a wrong instant. The page reader found it, and the clock reader skips the fraction
  now (`76d996e`).
- Three older defects. Two are filed and not fixed:
  [bug 90](../bugs/extraction.md), the OpenDocument converter gluing a note into the paragraph that
  anchors it and repeating it, which stops the letter reader recognising the closing; and
  [bug 91](../bugs/analysis.md), a verbatim quote that wraps across two `>` lines verifying only
  as a near miss. The third is fixed ([bug 92](../bugs/analysis.md), `e8292fe`): the Participants
  section of `unit_summary.md` escaped an address and wrote the brackets round it bare, so a
  model-authored address such as `img src=x onerror=alert(1)` became an HTML tag. The `said:` line
  escapes the same brackets. All three pre-date this work.
- Three code comments that still described the old behaviour (an unreadable body, a chat forward's
  speaker, a page date with a fraction) were corrected (`7349803`).

**What it cost.** `INDEX_VERSION` 11, so every index is rebuilt once. Measured on 500 synthetic
units (3,000 records), `index` took 1.3 s without attribution, 4.2 s with it, and 2.2 s once the
boundary check was a scan (`11fa26f`, `d2b7787`). Measured on 400 synthetic units, `render` went
from 0.4 s to 1.2 s; about half of the added time is parsing each `email.eml`'s headers twice
(`load_unit` and `mail_envelope`), which the index pays too.

**The review, and the audit.** RQ1 is closed. RV4 is half closed: the index attributes a quoted
record to its own author and hides a copy whose original is in the archive; the model still reads
the history as extractable text, which is the next prompt batch. RQ9's date half is closed; a unit
with no record is still not found by a date filter, and the `--verified-only` half is untouched.
RV2 stays in the batch. [The 28 September review](../AUDIT-2026-09-28.md) is a snapshot, and
neither its findings nor its status banner were edited.

**Eleven choices the seven decisions did not reach** are recorded as *decided while building* on
the feature page, with their reasons: `page` as evidence; a chat forward; a chat's system note and
its members; how `about` matches a name; when two parties are one person; the five locations;
quoted copies; a time nobody stated and a body nobody can read; HTML-only mail; the letter cues;
and what the query flags do.

## What it deliberately left alone

- **The prompt batch (step 8).** RV4's context block for quoted history, RV2, `actors` defined as
  "about", the document roles stated plainly (`sender` is whom a document is from, `recipient` to
  whom it is addressed), and `reported_speaker` if [feature 38](../features/38-the-same-person-saying-the-opposite-later.md)'s
  fixtures confirm it. All of it changes `prompt_id` and waits for one benched re-run:
  [DECISIONS](../DECISIONS.md#batched-a-prompt-change-next). Until then `event_actors` still holds
  what the model wrote, except on a verified chat quote, where it holds the located author.
- **Reported speech.** "Frau A. gab an, dass …" stays the writer's statement, and Frau A. is
  `about`. Making her its `reported_speaker` is feature 38's tier b.
- **A letter's address field.** The layout it depends on is gone from extracted text.
- **Fuzzy names.** None for resolving a person or finding an `about`: no initials expanded, no
  honorific stripped, a one-word header name never an alias. The one loose rule is the word-subset
  comparison that decides whether a letter's closing and the model's named sender are one party,
  and where they disagree both are kept and marked.
- **Forwards and chat context are not deduplicated.** Only a record read from a mail's quoted
  history is linked to its original.
- **Action items are not shown by `query` or the workshop.** They have `statements` and
  `record_roles` rows like events, and `render` gives them their `said:` line in `unit_summary.md`.
  `query`, the timeline and a unit's events list events.
- **The timeline still orders by the date a record is about**, not by when it was said.
- **`summarize`'s end-of-run timeline carries no `said:` line.** Only `render` writes it into the
  shards, and `render` is the last step of the documented run order, which is where they gain them.
- **`render` parses `email.eml`'s headers twice**, in `load_unit` and in `mail_envelope`. The index
  does the same. About half of `render`'s added time is that second parse, and it was left alone.
- **`render` resolves no one.** It has no person model, so a `said:` line names a party as the
  source states it. The resolved person is what `query` and the workshop show.
- **`passed_on_to` is not modelled.** Who a forwarder passed a message on to is not a field.
- **HTML-only quoting is measured, not fixed.** The exporter still writes no `>` for
  `<blockquote>`; the coverage block's HTML-only line is the number to decide that from.
- **What the mail cutter does not read**, listed in its docstring: quoting with anything but `>` at
  the start of a line, Lotus Notes headers, an attribution in another language, a date with no
  year.
- **`speaker_of_quote`.** It has had no caller since `11fa26f`. Its tests stay, and its cases are
  ported to `tests/test_chat_spans.py`. Removing it is a follow-up.
- **Bugs 90 and 91** are filed, not fixed.
- **The exporter, the importers and `analysis.json`.** No file written by acquisition or analysis
  changed shape.
