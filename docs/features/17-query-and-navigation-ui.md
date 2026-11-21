# 17. A UI to query and navigate content, facts, links and people

One design idea proposed by the project owner, part of the set indexed in [`docs/features/README.md`](README.md) — read that first for how these ideas rank against each other and what they have in common.

**Status: PARTLY DELIVERED.** Store, person model, `query`, all three relation tiers, and a
loopback UI (`corpus serve`, [wave 61](../waves/61-the-workshop-bound-only-this-machine.md))
shipped. Embeddings did not. Proposal text below is kept as written; later *What shipped*
sections record what actually landed.

---

**Contents.** [What was asked for](#what-was-asked-for) ·
[A taxonomy of what people ask](#a-taxonomy-of-what-people-ask) ·
[**Absence: questions about what is not there**](#absence-questions-about-what-is-not-there) ·
[What genuinely needs embeddings](#what-genuinely-needs-embeddings-and-what-does-not) ·
[The architectural conclusion](#the-architectural-conclusion-two-tiered-stacks) ·
[Entity resolution](#the-hard-part-is-entity-resolution-not-search) ·
[Shape of the store](#shape-relational-tables-plus-an-fts-index-do-not-reach-for-a-graph-database) ·
[Schema gaps](#schema-gaps-these-questions-expose) ·
[Security](#security-this-is-the-projects-first-network-facing-surface-and-it-must-fail-closed) ·
[Sequencing](#sequencing)

## What was asked for

An interface for asking the corpus questions instead of scrolling a rendered timeline. The
owner's four example queries:

1. documents from a given sender that mention a given subject;
2. documents where any of several named people discussed a given subject;
3. documents sent to a given recipient;
4. what a given person talked about, and when.

**The first thing to notice: most of these are structured queries, not semantic ones.** They read
like search, but only one clause in the whole set actually needs text matching. Laid against what
each requires:

| query | what it actually needs |
|---|---|
| from sender X, mentioning Y | **structured** filter on sender (header ground truth) + **text match** on Y |
| any of people A/B/C discussed Y | **structured** filter on a set of people + **text match** on Y |
| sent to recipient X | **purely structured** — an index on recipients, no text matching at all |
| what person X talked about, when | **purely structured** — a join from person to their units to those units' events, ordered by date |

Three of the four are joins and filters over data the pipeline already extracts and verifies.
Only "mentioning / discussed Y" is a matching problem, and even that is a *lexical* one more
often than a semantic one. Building this as "a search box over the corpus" would get the
architecture backwards: the search is the small part.

Those four are also the *easy* four. The rest of this document is about the questions people ask
once they have an interface that answers questions at all.

## A taxonomy of what people ask

Grouped by what each class **demands of the store**, cheapest first. The point of the grouping is
that the classes are not equally expensive, and only two of them need anything the pipeline does
not already produce.

### Lookup — plain SQL, near-free

Everything from a person in a given month. Documents mentioning a reference number. Attachments
over N pages. These are `WHERE` clauses over columns that exist the moment `analysis.json` is
indexed — and `page_count` is already recorded per attachment (`ConversionRecord.page_count`,
`storage.py`). Nothing here needs inference, ranking, or a person model. This class is worth
building first precisely because it is boring: it is most of the everyday traffic.

### People — needs entity resolution first

Who *is* this person: first seen, last seen, volume over time, topics, frequent
co-participants. Who was copied on what. **Who appears exactly once** — a one-off correspondent is
frequently the significant one, and is invisible in any interface that ranks by volume. Who
introduced a topic (first unit in which a term or event kind appears, attributed to a person).

Every one of these is an ordinary aggregate *once a person is a row*. Today it is not; see
[the entity-resolution section](#the-hard-part-is-entity-resolution-not-search), which is the real
prerequisite for this whole class.

### Chronology — SQL over typed events

A timeline for one person. What happened in the two weeks before a given date. One topic's
progression across email, chat and documents in one ordering. The pipeline already emits typed,
dated, source-attributed `Event` records, which is exactly the substrate this needs — and the
cross-source version becomes available with [feature 9](09-source-abstraction.md)'s merged
timeline. Cost is a date index.

### Quantitative — SQL plus numeric extraction that does not exist yet

Sums of amounts by month and by party. Response latency per person. How many appointments were
rescheduled.

This was the first class that **hit a wall in the current schema**. `EventKind.PAYMENT` is defined
to the model as "money transferred, demanded, owed or falling due - an amount, an invoice, a fee, a
reimbursement" (`analysis/schema.py`, `EVENT_KIND_DEFINITIONS`), but the `Event` dataclass had
fields `date`, `precision`, `kind`, `subtype`, `description`, `actors`, `source`, `confidence`,
`verified`, `verification_reason` — and no amount and no currency. The number lived inside
`description` as prose, so "what did this total" was not a hard query but an **impossible** one:
there was nothing to sum.

**Schema 4 (`b3015db`) closed that half.** `Event` now carries `amount: float | None` and
`currency: str`, null when the text names no figure. The wall is gone; what remains for this class
is somewhere to run the query, which is [feature 14](14-scale-sqlite-state-and-sharding.md)'s
database. Response latency had the other shape — it needs reply edges — and
[feature 18](18-conversation-graph-from-threading-headers.md) built them: `threads` reports median,
fastest and slowest latency over every edge it can time. Per *person* still waits on the entity
model below.

### Evidence — walking fact → quote → document → message

What is the evidence for this claim. What cites this document. Which claims rest on a quote that
failed verification. This class is nearly free and unusually well served here, because every
record already carries a `SourceRef` (file + verbatim quote) and a `verified` flag with a
`verification_reason` — the pipeline was built to make exactly this walk possible. An interface
that surfaces it turns a stored audit trail into a navigable one.

### Archive health — the `report` command generalised

What fraction of the corpus is unverified, and how is that distributed.
**Which messages produced no facts at all** — those are the ones a human should read, because a
message the model found nothing in is either genuinely empty or a silent extraction failure, and
the pipeline cannot tell you which. Where coverage is thin: which folders, senders or periods have
the fewest records per message.

This is [feature 15](15-report-command.md) with a query surface instead of a terminal summary, and
it inherits 15's decision to report the *distribution* rather than one aggregate — and to keep run
errors on a separate axis from quality failures.

## Absence: questions about what is not there

**This is the section that justifies the whole investment.**

> What did I ask for and never get an answer to?
> Which commitments made to me were never fulfilled?
> Which deadlines passed with nothing recorded afterwards?
> Where does a message say "attached" and no attachment arrived?
> Who went quiet, and when?
> Which of my questions got a reply that did not answer them?

**No search engine can answer any of these.** Not a better search engine, not a bigger index, not
embeddings. Search finds what exists; every question above is about what is *missing*, and a
missing thing has no text to match, no document to rank, and no keyword to hit. Grepping a mailbox
— or asking a semantic index over it — will never reveal what was asked and never received,
because the thing being looked for was never written.

Only a structured model of the corpus can answer them, and only in one way: enumerate what *should*
exist and subtract what does. "Requests with no matching response" is a left join with a null on
the right side. "Deadlines with nothing recorded after them" is a date comparison against the
event stream. "Says attached, nothing attached" is a text signal checked against
`export_metadata.json`'s `attachments` list, which `mail_exporter.write_export_metadata` already
writes per message. "Who went quiet" is a per-person last-seen date against the corpus end date.
Each of these is a handful of lines of SQL — **and none of them is expressible at all until the
records and the edges between them exist.**

That is the return on the typed-record investment, and it is invisible until the records are
there. Everything the pipeline does — extracting typed events instead of prose summaries,
verifying every record against a quote, storing unverified records rather than discarding them —
buys this class of question and nothing else buys it. It is also the class the owner cannot get
from any tool they already have, which is the honest test of whether a feature is worth building.

One caveat, stated plainly because it is the failure mode this project keeps designing against: an
absence answer is only as trustworthy as the coverage behind it. "You never got an answer" is
wrong if the answer arrived in a message the extractor produced no facts for. So absence queries
must always report **against what** they are computed — this many messages in range, this many
with zero extracted records, this many actors unresolved — or they become confident
incompleteness with a friendlier interface. The archive-health class above is not a separate
feature from this one; it is the denominator this one needs.

### The deterministic tier of this now exists

**Built** (`422ad17`, `b197c17`): [feature 18](18-conversation-graph-from-threading-headers.md)
reconstructs the reply graph from headers, and [feature 19](19-absence-queries.md) joins that graph
to `analysis.json`. `email-pipeline query --unanswered [--grade G] [--as-of DATE]` answers the first
of the questions in the block above — *which obligations had nothing come after them* — with no
model call. The first shipping command was `threads --absence`;
[wave 32](../waves/32-the-older-absence-was-the-weaker-of-two-commands.md) folded it onto `query`,
which already answered the same question at the record level (relation edges, not only "no
children in the reply graph") and could carry the two refusals.

It is a narrow slice, and worth being precise about which one. The first command implemented
**"nothing answers it" as "the message has no children in the reply graph"** — a header fact, not
a judgement about intent. `query --unanswered` keeps that honesty and tightens the subtraction:
an obligation is unanswered when it has no outgoing relation edge, so a reply that does not
actually answer the record does not close it, and a candidate or `relate` verdict can. That is
the cheapest of this document's three derivation tiers, now sitting on the store the later
tiers already write.

What it delivers of the list above: *which commitments were never fulfilled* and *which deadlines
passed with nothing recorded afterwards*, restricted to the four `EventKind`s that create an
expectation (`deadline`, `request`, `commitment`, `payment` — nobody owes a reply to a
`statement`), with the passed-deadline half comparing only dates the pipeline can actually read.
*Who went quiet* is answered per **message**, not per person.

The caveat above — that an absence answer is only as good as the coverage behind it — was taken
literally rather than deferred, and it produced the two refusals that are the real design of
[19](19-absence-queries.md). A finding may not rest on an unverified record (`--grade` defaults to
`verified`; on the fixture mailbox that is 1 finding versus 41 at the lowest grade), and a gap in
the archive is not silence (a thread with a dangling parent or a missing ancestor yields findings
marked uncertain and counted separately). The denominator this section demanded is reported
alongside the numerator: `conversations_with_facts` and `messages_without_analysis` are in the
`--json` payload.

**What still needs the other two tiers**, and therefore still needs this document
*(as of the absence command shipping; tiers 2 and 3, the `relations` table, and pairing
shipped later — see [What shipped](#what-shipped-typed-relations-tiers-1-and-2) and
[tier 3](#what-shipped-tier-3-and-what-it-is-allowed-to-conclude). Remaining gaps: the UI,
embeddings, and per-person absence)*:

- **Structural heuristics (tier 2) and LLM adjudication (tier 3) are both unbuilt.** *"Which of my
  questions got a reply that did not answer them"* needs tier 3 outright — a reply edge exists, so
  the deterministic tier calls it answered. Same for a reply that arrives outside the thread.
- **Request → response *pairing*** as such. Today the graph says something came after; nothing says
  *which* obligation it responded to.
- **"Says attached, nothing attached"** — a text signal checked against `export_metadata.json`'s
  `attachments` list. Cheap, deterministic, and simply not written. *(Built as
  `query --says-attached` — [wave 51](../waves/51-the-citation-landed-on-a-directory-listing.md).)*
- **"The same thing asked again in different words"** — the one genuinely embedding-shaped item on
  the whole list, and untouched.
- **Per-person absence.** *Who went quiet, and when* in the sense this section means it is a
  per-person last-seen date, which needs the
  [entity resolution](#the-hard-part-is-entity-resolution-not-search) below. Message-level is what
  exists.
- **Persistence.** No `relations` table, because there is no derived store: both `threads` and
  `--absence` recompute from a local scan on every invocation. Fast at this corpus size, and it
  cannot go stale, but it is not the "computed once offline and stored" model argued for below.
  *(Later: 14a stored reply edges; wave 32 stores the gap reason on `threads.uncertain_because`
  so `query --unanswered` does not rebuild the graph.)*

### Contradiction and consistency

The same argument, one step further. Where do two sources give different dates or different
amounts for the same thing. Where did someone reverse a position they had stated earlier. Which
facts rest on a **single** source, and would collapse if that one document were wrong.

Like absence, none of these is a text-matching problem: each is a comparison between two records
that a search interface would return as two unrelated hits and leave the reader to notice. The
single-source question is the cheapest of the three and worth having early — it is a `GROUP BY`
over source references, and it tells the user which parts of their own picture are load-bearing.

### Provenance: which facts came from OCR

One the pipeline could already answer today and does not.

`ExtractionResult` records `used_ocr` (`extractors/base.py`), whose docstring says outright that it
"matters downstream: OCR output is far less trustworthy than a real text layer, so the analysis
stage may want to weight it differently or surface it to the user." The flag survives into
`ConversionRecord.used_ocr` and is aggregated by `ConversionHistory.counts_by_extractor`
(`storage.py`).

Then it stops. `EmailContext` — the object the analysis stage actually reads — has no OCR field,
and `SourceRef` carries only `file` and `quote`. So a fact derived from a blurry scan and a fact
derived from a clean text layer arrive at the reader with **identical presentation and identical
confidence semantics**, and there is no query that can separate them. The information exists, was
deliberately captured, and is dropped one stage before it would be useful.

Worth noting that the join is fragile even where it exists: `convert_attachments` calls
`history.records.clear()` and rebuilds a record per attachment on every run
(`extractors/driver.py`), so `conversion_history.json` describes only the latest run — see
[feature 14](14-scale-sqlite-state-and-sharding.md). Propagating the flag onto the record itself,
rather than joining to a file that is rewritten wholesale, is the durable fix.

## What genuinely needs embeddings, and what does not

Everything above is structured. Not "mostly structured" — structured, with a lexical clause in a
minority of queries. That is the finding that should drive the build order, and it survives the
much longer question list in this document rather than being an artifact of the original four.

A vector index earns its cost for these, and this is the whole list:

- **The same thing asked again in different words.** Repeated requests are a signal of
  non-compliance, and the second ask is almost never phrased like the first — "as discussed",
  "coming back to my question below", a fresh paraphrase with no shared vocabulary. This is the
  single best case for embeddings in this corpus, and it is not incidental: it feeds the absence
  class directly, because a request repeated three times is a request that was not answered.
- **Topic queries where vocabulary varies widely** and no single keyword covers the field.
- **Similarity from an example document** rather than a query string — "more like this one", where
  there is no query text to lexically match with in the first place.
- **Clustering the archive into themes nobody thought to ask for.** This is the one thing
  embeddings do that nothing else on this list does: every other capability answers a question the
  user already had. Clustering surfaces the question.
- **Shifts in tone or register over time** — a correspondence turning formal, or terse.
- **Hedged, non-committal language**, which is a stylistic property with no keyword.

And what is emphatically **not** on that list: names, reference numbers, amounts, dates. For these
FTS5 beats embeddings outright — exact matching is the correct semantics, and "close to" a
reference number is a wrong answer delivered confidently. They also happen to dominate real
queries against correspondence, which is why the ordering below is what it is.

## The architectural conclusion: two tiered stacks

Two stacks, built in order. The first is search. The second is not search at all, and is the more
valuable of the two.

### Stack one: search, in three tiers

**1. Structured SQL — roughly 60% of the value, and the cheapest thing here.** Every Lookup,
Chronology, Evidence and Archive-health question, and every People question once there is a person
row. No matching, no ranking, no index beyond ordinary ones.

**2. FTS5 lexical — free with SQLite, and better than embeddings for this corpus.** FTS5 ships with
the stdlib `sqlite3` module: no new dependency, nothing to download, nothing resident in memory —
which matters concretely, because a 12B model on a 16 GB machine has no room to share with an
embedding model, and a vector index would compete for exactly the resource inference needs. A
lexical hit is also **explainable**: the interface can show which term matched where, which is the
same standard the rest of the pipeline holds itself to when it verifies every record against a
quote. "These twelve documents are semantically similar to your query" is not a claim this project
can check.

**3. Embeddings last, and only against a demonstrated failure.** Recorded as a **later layer over
the same schema**, not a rejected idea and not part of the first build. The bar is concrete: a real
query from the list above that tiers 1 and 2 demonstrably fail — a paraphrase-only match with no
shared vocabulary — not a general expectation that semantic search is more modern. Because the
store is derived (see below), adding a vector column later is an indexing change, not a
re-inference.

### Stack two: typed relations — the part that is not search at all

The absence and contradiction questions need something the schema has no concept of: **edges
between records**, not just records. Specifically —

```
request     -> response          (was it answered, and how long did it take)
commitment  -> fulfilment        (was it kept)
deadline    -> action after it   (did anything happen)
statement   -> contradiction     (does another record disagree)
```

These are typed, directed relations between events that may live in different messages, different
documents, or different sources entirely. No amount of search produces them, and no query computes
them on the fly at acceptable cost.

**Computed once, offline, and stored** — in the same artifact model as everything else in this
pipeline: expensive to derive, cheap to query, and recomputable when the rules improve. This is not
a new idea here, it is the shape `analysis.json` already has. The pipeline does not summarise a
message every time someone reads the timeline; it does the expensive inference once, writes a
typed artifact, and renders deterministically from it — which is what makes `render` free and
re-runnable. Relations get the same treatment: a relation-inference pass writes edges, and every
absence query afterwards is a left join.

**Candidate edges come from three sources, cheapest first:**

1. **Headers. Built.** `In-Reply-To` and `References` give the reply structure with **zero
   inference** — deterministic, exact, and free. They are captured into `export_metadata.json`
   (`mail_exporter.write_export_metadata`) and the graph is reconstructed from them by
   [feature 18](18-conversation-graph-from-threading-headers.md) (`threads.py`), which is the
   substrate the rest of this runs on. [Feature 19](19-absence-queries.md) is the first consumer:
   it joins those edges to `analysis.json`, which is this tier's edges being used as edges rather
   than merely existing.
2. **Structural heuristics.** Same actors, adjacent dates, complementary kinds
   (`request`/`decision`, `commitment`/`payment`, `deadline`/anything after it). Cheap SQL over the
   event table; generates candidates, does not decide them.
3. **LLM adjudication, for ambiguous pairs only.** "Does event B answer event A?" asked of the
   local model, restricted to the pairs the first two tiers surfaced and could not resolve.

Note that this mirrors the search tiering exactly, and for the same reason: **the expensive layer
only ever sees what the cheap layers could not resolve.** Header threading is free and covers the
clean cases; heuristics are cheap and narrow the field; inference runs over a candidate set that is
orders of magnitude smaller than the pairwise product of the event table. Any design that starts by
asking a model about every pair of events is not a slower version of this — it is one that does not
finish.

## The hard part is entity resolution, not search

Every one of the four example queries is person-centric, and so is the entire People class above —
and person identity is currently **unmodelled**. There are two unrelated sources of person-like
strings in the pipeline and neither is a person:

- **Participants** come from email headers (`storage.py:header_participants`), which the code
  treats as ground truth and deliberately never asks the model for. An address is a **strong
  anchor** — `a.mueller@example.com` is the same mailbox every time it appears.
- **`Event.actors`** (`analysis/schema.py`, the `Event` dataclass) is a tuple of **model-authored
  free text**. The same human is "A. Müller", "Herr Müller", "Andrea Mueller", "die
  Sachbearbeiterin" and "Müller" across five events, with no address attached to any of them.

So one human appears as several strings, and a query for that human silently returns *part* of
the truth. That is the same **confident incompleteness** this project keeps designing against —
the shape of [bug 22](../bugs/analysis.md) (records destroyed by a too-narrow key, uncounted), of
the export-side silent-loss family, and of [entry 38](../bugs/analysis.md), where a filter returns
almost nothing and the user reasonably concludes there is almost nothing there. A person query
that returns 6 of 11 documents with no indication that 5 are missing is worse than no person
query, because it will be trusted.

What that requires:

- a **`person` entity distinct from the strings that mention it** — the person is a row, the
  strings are references to it;
- an **alias table**, so "Herr Müller" and `a.mueller@example.com` can both resolve to the same
  person without either being rewritten on disk;
- **actors resolved to a person where possible and left dangling where not.** Dangling is a
  legitimate, visible state, not a failure to hide: an unresolved actor string is shown as
  unresolved, and counted, so the user can see how much of the corpus a person query cannot yet
  reach;
- a **manual merge path**, because automatic resolution will not close the last gap and the user
  is the one who knows that two names are the same person. Merges are user-authored data and must
  therefore survive a rebuild — see the note on derivedness below.

Address-bearing participants resolve nearly for free. Free-text actors are the work, and they are
where the honest reporting has to live.

### What shipped: the person model, and what it declines to do

**Built** as phase B of [feature 14a](14-scale-sqlite-state-and-sharding.md)'s index
(`src/email_to_disk/index/people.py`): `people`, `aliases` and `mentions`, exactly the three
tables this section asked for. Every requirement above is met, including the one that is easiest
to skip — dangling is a visible, counted state rather than a silent drop.

The design is a list of refusals, and they are the point:

- **An address is the anchor, compared casefolded and nothing else.** No plus-address stripping,
  no provider-specific dot folding: those are true of some hosts and false of others, and a wrong
  merge destroys a distinction that cannot be recovered from the merged result.
- **Any other string resolves only by exact normalised match, and only when that match is
  unique.** A name two people answer to is recorded as `ambiguous` with a NULL `person_id` — a
  different finding from "no match", and counted separately.
- **No fuzzy matching at all.** "Mueller" is not matched to "A. Mueller", initials are not
  expanded, honorifics are not stripped. Each would be right most of the time and silent when it
  was not, which is this project's recurring failure mode with a friendlier face.
- **Nothing on disk is rewritten.** `participants` keeps what the headers said and `event_actors`
  keeps what the model wrote; resolution is a layer above them, so getting it wrong costs a
  rebuild and never an archive.

**`people.json` at the archive root** is the merge path, and it is the one thing in the
index that is *not* derived: a rebuild reads it back rather than regenerating it.
`corpus people --draft` ([wave 58](../waves/58-the-listing-was-not-a-people-file.md))
starts it from unresolved mentions; you revise aliases, then `index`. A hand-written
entry can join two addresses into one person, or name a person who has no address at all — which
is how a user says that two free-text actor strings are the same human. A broken or unreadable
file is ignored with a warning rather than failing the build: the index is still worth having
without the merges. The index reads only the `people` list; `review` and `ignore` are draft
metadata.

**The number that decides whether any of this can be trusted is printed**: `index` reports
resolved, ambiguous and unresolved mentions as counts and a share, and never prints a name or an
address — the same discretion `report` is tested for.

**Wave 24: a chat speaker is a header, and a verified quote names its speaker.**
`header_participants()` reads `unit_metadata.json["participants"]` when there is no envelope and
stamps them `headers` — the same class of fact as From:/To:. `index` merges that list even when
`analysis.json` is empty, so a re-index of an already-summarised archive is enough.
For a verified chat quote citing `message_body.txt`, the unique `[time] Name: text` line that
contains it is `event_actors`, and it wins over whatever the model wrote. Mail is untouched.
See [wave 24](../waves/24-the-export-already-knew-who-spoke.md).

What is still open here is what this section predicted: free-text actors on *mail* are the work.
On a real corpus the unresolved share is the measurement that says how much of a person query's
answer is missing, and it is now a query rather than a guess. Chat's 46% measurement below is
dated: re-run `index` after this wave.

## Shape: relational tables plus an FTS index. Do not reach for a graph database

In the SQLite database already agreed in [feature 14](14-scale-sqlite-state-and-sharding.md):

```
documents            one per source file
units                one per analysis unit (message, or imported directory — see feature 11)
people               the resolved entity
aliases              string -> person, with the evidence for the link
mentions             which string occurred in which unit/document, resolved or dangling
events               the typed records already in analysis.json
event_participants   event <-> person
relations            event -> event, typed and directed, with how it was derived
threads              unit -> parent unit, from headers (feature 18)
fts                  FTS5 over quotes and descriptions
```

The last three are what this document adds to 14's list. `relations` and `threads` are ordinary
tables — a directed edge is two foreign keys, a type, and a provenance column saying which of the
three derivation tiers produced it, so a header-derived edge is never confused with an inferred
one and re-running inference can replace its own rows without touching the deterministic ones.

"Documents where any of several people discussed a subject" is a join across
`people → mentions → units → documents` intersected with an FTS match. "Requests that were never
answered" is `events LEFT JOIN relations ... WHERE relations.id IS NULL`. Both are ordinary
relational queries with a handful of joins over a few hundred thousand rows at most. Neither is a
graph traversal problem — the queries are not recursive, they are joins one or two hops deep — and
a graph database would be a new dependency, a new query language and a new storage format bought to
answer questions SQL answers directly. Thread reconstruction is the one place a recursive walk
appears, and SQLite's recursive CTEs cover it.

**Because the database is derived, all of this rebuilds from `analysis.json`** — the property
[feature 14](14-scale-sqlite-state-and-sharding.md) makes a hard requirement. The practical
consequence for this feature is large: a schema change here means **re-indexing, not
re-inference**. Getting the person model wrong on the first attempt costs minutes of rebuild
rather than hours of local inference over the corpus, which is what makes it reasonable to start
building it before the entity model is fully settled.

Two exceptions to "derived", both of which need a home a rebuild reads back in rather than
regenerates: **user-authored data** — manual merges, alias corrections — which is not derivable
from any artifact; and **LLM-adjudicated relations**, which are derivable in principle but only by
re-running inference, so they belong in the same durable-artifact category as `analysis.json`
itself rather than in the disposable index. Header-derived and heuristic edges are cheap enough to
recompute on every rebuild.

## Schema gaps these questions expose

Four, in the order they bite:

1. **Threading headers were not captured — closed.** `write_export_metadata`
   (`mail_exporter.py`) writes `message_id`, `in_reply_to` and `references` into
   `export_metadata.json`, normalised into plain join keys, and
   [feature 18](18-conversation-graph-from-threading-headers.md) (`422ad17`) now consumes them:
   `threads.py` reconstructs the graph, tolerating dangling parents, forests and cycles, and
   recording per-edge provenance so "which edges came from a truncated `References` chain" stays
   answerable. Backfill reads the stored `email.eml`, so no re-export was needed.
2. **Amounts are not typed — closed.** A `payment` event carried a `description` and nothing else
   numeric, so every quantitative question died at the first `SUM`. Schema 4 (`b3015db`) added
   `amount: float | None` and `currency: str` to `Event`, exactly as proposed here: nullable, empty
   for the kinds where they are meaningless, digits only, and **null when the text names no
   figure — never estimated**. The entry-38 lesson was applied as well as cited: the prompt tells
   the model how to fill the fields (`SYSTEM_PROMPT` rule 5, `analyzers/structured.py`) rather than
   leaving a schema field undescribed. The 3→4 migration deliberately refuses to scrape an amount
   out of an older record's description, so an archive analysed before schema 4 has null amounts
   until it is re-analysed — a figure recovered from prose after the fact is a guess, and a guessed
   amount is worse than none. The Quantitative class is now open at the schema level; what it still
   needs is somewhere to run the `SUM`.
3. **OCR trust does not propagate into facts — half-closed.** Still captured at extraction and
   dropped before analysis, so no record carries it. But `report` (`0ba9373`) answers the question
   at read time instead, deriving it per record from the `<!-- Page N (OCR) -->` markers the OCR
   fallback already writes into the sidecar — deliberately not from `conversion_history.json`,
   which clears its records every run and so cannot speak about a past extraction. That settles
   *whether* the signal is worth carrying (it is, and it needed no schema change to prove) without
   settling *where* it should live. See
   [the provenance section above](#provenance-which-facts-came-from-ocr).
4. **There is no relation concept at all — the deterministic tier of it now exists.** The one edge
   type that needs no inference, *this message replied to that one*, is built and is consumed:
   [feature 19](19-absence-queries.md) (`b197c17`) joins it to the stored facts, and
   `analysis/conversations.py` is the "compute once, query cheaply" pass this section asked for —
   minus the *stored* part, since it recomputes on demand for want of a derived store. The three
   **typed** relations remain unbuilt at this point in the page: `request → response`,
   `commitment → fulfilment`, `statement → contradiction`. *(All three tiers later shipped; see
   [What shipped](#what-shipped-typed-relations-tiers-1-and-2) and
   [tier 3](#what-shipped-tier-3-and-what-it-is-allowed-to-conclude).)* Everything in
   [Contradiction](#contradiction-and-consistency) is still unanswerable, and so is the half of
   [Absence](#absence-questions-about-what-is-not-there) that needs to know *what* a reply
   responded to rather than that one arrived. This was still the largest gap.

Gap 1 closed. Gaps 2 and 3 closed on their own, ahead of this feature and for reasons of their own,
which is the useful pattern: the schema work this page identified is worth doing whether or not the
UI is ever built. Gap 4 is the feature, and at this point in the page it is open at its cheap end
rather than shut at every end. *(All three tiers later shipped; see
[What shipped](#what-shipped-typed-relations-tiers-1-and-2) and
[tier 3](#what-shipped-tier-3-and-what-it-is-allowed-to-conclude). The remaining gap is the UI.)*

### Measured on the real archive: 45% of name mentions resolve

The first index over the owner's full corpus — 1,384 units (422 mail, 962 chat), 3,727 events,
9,915 name mentions:

| | mentions | share |
|---|---:|---:|
| resolved | 4,466 | **45.0%** |
| ambiguous | 3,597 | 36.3% |
| unresolved | 1,852 | 18.7% |

So a person query reaches under half the corpus, and now says so instead of implying otherwise.
Three things the breakdown shows that the headline does not:

- **Chat resolves well and mail does not.** Chat mentions are overwhelmingly `name`-resolved
  (1,590 of ~1,800); the ambiguity is almost entirely mail actor strings — 2,827 of the 3,597.
- **2,116 of 3,959 participants carry no address.** Those are schema 7's document-derived
  participants and chat's display names, and the then-current rule built a person only from an
  address, so none of them could anchor anything. Dated: [wave 18](../waves/18-the-batch-and-the-judge.md)
  scoped a chat display name to its conversation, and [wave 24](../waves/24-the-export-already-knew-who-spoke.md)
  feeds the export's speaker list into that model. Re-run `index` to replace the count. Document-derived
  participants still have no address; the 26-address finding below is unchanged.
- **A handful of strings poison the rest.** One display name is claimed by **26** different
  addresses, another by 19, another by 14. Every mention of those becomes `ambiguous`.

That last one is the actionable finding, and it points at a rule rather than a tweak: **a display
name shared by twenty-six addresses is evidence that it is not a personal name.** It is an
organisation, a role, or a mailbox label. Treating it as an alias is what makes it ambiguous, and
resolving it to any one person would be worse. The fix is to stop admitting it as an alias at all —
demote a name above a threshold of owners, and say *"this string names an organisation or a role"*
rather than *"this string is ambiguous between 26 people"*, which is technically true and useless.

Worth noting the design held under this: none of these mentions was lost, mis-merged, or silently
attributed. The corpus is 45% reachable and every one of the remaining 55% is a row with a reason.

### Acted on: a name twenty-six people answer to is not a name

The finding above became a rule (`people.py`, `SHARED_NAME_THRESHOLD`). A display name is **not
admitted as an alias at all** when it answers to five or more people, or to three or more whose
addresses all sit on **one domain** — two people called Anna use two providers, while a firm's name
appears on every mailbox at the firm, which makes the domain the cheaper signal of the two. Demoted
names go into a `shared_names` table with their owner count, so a mention of one resolves to
`shared` — *"this names an organisation or a role"* — instead of *"ambiguous between 26 people"*.

**Decided:** `SHARED_NAME_THRESHOLD` stays a constant, not a setting, until a second archive
disagrees with it.

Measured on the same archive, before and after:

| | before | after |
|---|---:|---:|
| resolved | 4,488 (45.1%) | **4,644 (46.4%)** |
| ambiguous | 3,597 | **1,005** |
| naming an organisation or role | — | 2,464 |
| unresolved | 1,871 | 1,897 |

**The resolution rate is not the point** — it moved 1.3 points, and only because removing a shared
name from the alias table lets a *different* name resolve uniquely. The point is the 2,464 mentions
that stopped carrying a verdict nobody could act on. What is left in `ambiguous` is 1,005 mentions
that are genuinely ambiguous between a handful of people, which is exactly the set a human can
settle in `people.json` — and it is now small enough to be worth an afternoon.

Fourteen display names were demoted, from 26 addresses down to 3. The threshold is declared rather
than tuned in silence, and `index` prints how many strings crossed it, because a threshold applied
silently is a threshold nobody can check.

**`people.json` can override a demotion** ([wave 26](../waves/26-a-task-is-not-an-obligation.md)).
Listing the demoted string as that person's name or alias admits it and takes it out of
`shared_names`. Header copies on other identities stay unwritten, so the override does not
re-ambiguate the name. Domain demotion counts addresses, not identities — a hand-written row with
no mailbox cannot push two firm addresses over a line that asked for three. `index` prints how
many previously unique names the edit made ambiguous, and how many demotions it overrode, without
printing a name or an address.

## What shipped: a command, and therefore no socket at all

**Built** as phase C of [feature 14a](14-scale-sqlite-state-and-sharding.md)'s index
(`src/email_to_disk/index/query.py`): `email-pipeline query`, answering all four of the example
queries above.

```bash
email-pipeline query --from anna@example.test --text "Rechnung 4711"
email-pipeline query --person "Andrea Müller" --kind payment --since 2021-01
email-pipeline query --to bob@example.test --source-kind chat
```

**This page argued for a UI and then spent four sections proving the search is the small part.**
Taking its own finding seriously produces a command rather than a server: three of the four
queries are structured joins, one has a lexical clause, and none of that needs a browser. The
consequence is the section immediately below — **the project still has no network-facing surface**.
No bind address, no fail-closed gate to get wrong, no process listening while a 12B model has the
GPU. A UI over the same tables stays possible and is now a convenience rather than the only way to
ask a question, which is a much better position to design one from.

Three decisions worth carrying:

- **Every person query prints its own blind spot.** This page's warning is that an answer
  returning 6 of 11 documents *without saying so* is worse than none, so a query that goes
  through the person model reports how many mentions in the corpus are unresolved and therefore
  unreachable. The answer is incomplete either way; the difference is whether the reader knows.
- **Unverified records are shown and marked, not hidden** — the opposite of
  [19](19-absence-queries.md), and deliberately. That one makes claims about what is *absent*,
  where an unconfirmed quote can invent a silence. A search reports what is present, and dropping
  records the model produced would make the corpus look emptier than it is.
- **`query` never builds an index behind your back.** A missing or out-of-date index prints the
  command to run. Silently spending an archive-wide scan would make a one-second question
  occasionally take a minute with no way to tell which.

Also settled by shipping: filters **intersect**, so adding a term always narrows; an unmerged
string still matches literally and says that is what happened, so an actor nobody has merged is
findable; a name two people answer to returns both and says so rather than picking one; and a date
filter reports how many records carry no readable date and therefore cannot match it.

## What shipped: typed relations, tiers 1 and 2

**Built** as phase D (`src/email_to_disk/index/relations.py`). Gap 4 opened at two of its three
tiers here; the third follows in the next section.

```bash
email-pipeline query --unanswered
```

A `relations` table of typed, directed edges between events, with a `derivation` column naming the
tier that made each one, exactly as this page specified. Two tiers built:

1. **Reply edges.** An obligation in one unit, the first record that could answer it in the nearest
   unit the reply graph says came after. No inference: the edge is a header fact and the pairing is
   a kind rule. **One** edge per obligation - the first thing that could answer it is the answer,
   and a hundred edges from one request is not a stronger answer than one.
2. **Structural heuristics.** A shared *resolved* person, complementary kinds, and a bounded window
   afterwards. Capped at three candidates, and stored as candidates.

**Tier 2 only ever sees what tier 1 could not resolve.** That is the tiering argument taken
literally rather than admired, and it is also what makes the thing finish: 3,745 events pair into
14 million combinations, and the full index over the owner's archive builds in **1.2 seconds**.

### The numbers, and why they are printed the way they are

On the owner's archive: **911 obligations · 166 answered by a reply edge · 574 answered only by a
candidate · 171 with nothing after them.**

The counts are deliberately not totalled into one "740 answered". A single obligation can collect
three candidate edges, so an edge count read as an obligation count overstates the coverage - and,
worse, hides that **574 of the 740 rest on a guess**. Splitting by evidence is the difference
between a number a reader can act on and one they will simply trust.

### What it refuses

- **A `statement` answers nothing.** It is the kind the model reaches for when unsure
  ([bug 39](../bugs/analysis.md)), so admitting it as an answer would let noise close obligations.
  Since [wave 123](../waves/123-a-request-lived-only-as-a-to-do.md), an `other` or `statement`
  in a reply is a *candidate* for the request it replies to, for `relate` to decide: the vocabulary
  files "I have sent it" as `other`, so no reply reporting the asked-for thing done could close a
  request before. It still closes nothing by its kind.
- **An obligation with no readable date gets no window invented for it** - the same refusal
  [19](19-absence-queries.md) makes for overdue deadlines.
- **`--unanswered` states its denominator every time**: how many units carry no analysis (687 on
  the owner's archive, so an obligation answered in one of them is reported here as unanswered),
  what share of name mentions resolve (45%, so the candidate tier cannot follow an answer through
  the rest), and how many obligations were closed by a guess rather than a header fact.

**Tier 3 — asking the model "does B answer A?" — follows in the next section.** It belongs on
the pairs the first two tiers surfaced and could not resolve.

## What shipped: tier 3, and what it is allowed to conclude

**Built** (`src/email_to_disk/index/adjudicate.py`). Gap 4 is now open at all three tiers.

```bash
uv run email-pipeline relate --limit 50    # costs model calls; resumable
uv run email-pipeline index                # applies the verdicts
```

A separate command, for the reason `report` is separate from `render`: `index` is declared to make
no model calls and to be safe to run at any time, and a command that can spend hours of local
inference is not that command.

**Verdicts are durable, not derived.** They live in `relations.json` at the archive root — the same
category as `people.json`, and the exception to "everything in the index is derived" that
[feature 14](14-scale-sqlite-state-and-sharding.md) already carved out. The index is rebuilt from
the tree in seconds and may be deleted at will; an adjudication cannot be.

**Keyed on `<unit path>#<ordinal>`, never on a row id.** A row id is assigned by whatever order a
rebuild walked the tree, so a file full of them would be meaningless after the next `index`. A test
rebuilds twice and asserts the verdict still lands on the right edge.

**Kind and quote sit beside the ordinal** ([wave 24](../waves/24-the-export-already-knew-who-spoke.md)).
The ordinal is a position; `enumerate(analysis.events)` reshuffles it on every `--force` /
`--redo-*` / prompt change. A verdict whose stored kind and quote no longer match the records
under those keys is not applied, and `index` prints the stale count. `relate` treats a mismatch
as undecided, so the pair can be asked again rather than closing the wrong obligation. Verdicts
written before those fields existed have empty descriptors and still apply.

### What it is not allowed to conclude

- **Unsure is a no.** The prompt says so, and the code says so independently: anything that is not
  an explicit `true` is recorded as a rejection, so a malformed answer cannot close an obligation.
  The asymmetry is [19](19-absence-queries.md)'s — an obligation left open is a question someone can
  still look at; one closed wrongly is a question they will never ask again.
- **A rejected candidate reopens the obligation.** It is kept as a row rather than deleted, because
  *"we asked and the answer was no"* is worth more than the absence of a row, which is
  indistinguishable from never having asked. `query --unanswered` lists it again and says why.
- **A reply edge is never adjudicated.** A header fact has nothing for a model to decide about.

### ActionItem is a task extract, not a graph node

**Decided** ([wave 26](../waves/26-a-task-is-not-an-obligation.md)). The prompt dual-writes an
explicit command as a `request` event *and* an `ActionItem`. Wiring both onto the relation graph
would mint two obligations for one fact. Folding `ActionItem` into `Event` is a prompt and schema
change that stale-marks every analysis. So the task list stays on the per-unit summary
(`## Action Items`); the graph, `--unanswered`, and absence stay Event-only. A task with no
sibling request is an extraction miss, not a second node type. Bug 42, cited by the 22 August
audit as facts crossing this boundary, is Event-*kind* confusion — it does not move records into
`action_items`.

### Measured before spending anything on it

Three synthetic probes against the local model, covering the two confusions the prompt warns about:

| pair | verdict |
|---|---|
| request → "we have sent it" | **answers** |
| request → an invoice about the same reference | does not answer |
| request → a reminder of the same request | does not answer |

### Settled by a fixture: the machinery works, and the rejections were right

`answered_request` is the case with a **known correct verdict**: an explicit request with a
deadline, and a reply that names the same document and says it has been sent. Run through the real
pipeline, indexed, and put to tier 3.

It was rejected — and the reason it gave named the date. The prompt was telling it
**"-6 days later"**, because the gap was measured from the obligation's *event* date and a
`deadline`'s event date is when it falls **due**. The thing that satisfies a deadline is dated
*before* it, by definition. The model read the negative number as the answer arriving before the
request and said so: *"das falsche Datum"*.

That was the **third** appearance of one confusion. An event's date is when the *thing* happens; a
unit's date is when it was *said*; only the second orders a conversation. It had already produced
tier 1's graph-only pairing, then the backwards-edge guard, and now the gap in the prompt. Fixed in
all three.

With the gap corrected the fixture **passes**: tier 3 confirms an answer relation it is known to be
looking at.

**And the real archive did not move: still 0 of 20.** Which settles the fork, in the direction the
first reading guessed and could not support:

- The adjudicator says **yes** when an answer is genuinely there — proven, not assumed.
- It says **no** to 260 pairs from tiers 1 and 2.
- Therefore those pairs mostly **are not answers**, and both generators are producing candidates
  that do not stand in an answer relation.

The withdrawal above was still right at the time: without a positive control, "it rejects
everything" and "it rejects everything real because there is nothing real to accept" are the same
observation. A fixture is what separates them, and it also caught a bug in the fix made an hour
earlier — which nothing on the real archive could have shown, because there a rejection is
indistinguishable from a pair that genuinely is not an answer.

**One consequence for the stored file.** The 240 verdicts already in `relations.json` were decided
under the buggy prompt, and a decided pair is never re-asked. 13 of them have a `deadline`
obligation and are the ones the bug could have flipped. Verdicts now carry a `prompt` stamp for
exactly this question — the same argument `analysis.json`'s `prompt_hash` makes — but the existing
240 predate it and cannot be told apart from the inside. Deleting the file re-decides everything at
about 6 s a pair.

### The adjudicator does not work on this corpus, and finding that out cost the conclusions above

**Calibration, run after 240 rejections had already been acted on:** twenty pairs from the
*deterministic* tier — where a header fact says one message replied to the other and the kinds are
complementary, the strongest evidence in the archive — were put to the same adjudicator. It rejected
**20 of 20**.

So the 240 rejections measured the adjudicator, not the candidates. Everything below that reads as
"tier 2 produces noise" is unsupported: what was demonstrated is that this prompt, on real records,
says no to everything. It says yes on a clean synthetic pair, which is what made it look usable.

**The probe, run next: three causes tested, three eliminated.**

| hypothesis | test | result |
|---|---|---|
| "Say false when you are unsure" is doing too much work | relaxed wording, same 20 pairs, plus three controls | controls still correct (1 true, 2 false); real pairs **still 0/20** |
| The pairs point backwards in time | 8 of 17 datable tier-1 edges had the "answer" dated *before* the obligation, one by 1,336 days — a real bug, now fixed | after the fix, 0 backwards; real pairs **still 0/20** |
| Tier 1 is ground truth to calibrate against | it is not — see below | the calibration was never valid |

**The third one is the finding.** This module called tier 1 "deterministic" and the index printed it
that way. The reply *edge* is a header fact; choosing **which event in that reply answers which
obligation** is a kind rule applied on top, and a kind rule is a guess. So the calibration set was
not ground truth, and an adjudicator rejecting it was not necessarily wrong. The label is corrected
in the code and in `index`'s output: *header edge, paired by kind*.

Where that leaves the question: the adjudicator confirms a clean synthetic answer and rejects three
kinds of non-answer, so it is not stuck on "no". On 260 real pairs from both tiers it confirmed
none. The remaining explanation that fits everything is that **neither tier produces pairs that
actually stand in an answer relation** — both are structural guesses, and the true relation is rarer
than either generator assumes.

What has not been tested, and is the right next instrument: a **fixture**. A synthetic mail thread
carrying a genuine request and its answer, run through the real pipeline, where the correct verdict
is known. If tier 3 confirms it, the machinery works and this archive simply holds few such pairs;
if tier 3 rejects it, the machinery cannot see an answer in pipeline-shaped records at all. That is
[feature 23](23-fixtures-covering-every-fact.md)'s pattern applied one layer up, and it is the only
way to tell those two apart.

Superseded, and kept for the record — the three causes as first written:

- **"Say false when you are unsure" is doing too much work.** It was put there deliberately, and the
  asymmetry behind it is still right — but a real pair is messier than a synthetic one, so "unsure"
  may be the answer to almost every genuine case.
- **A description and one quote is not enough context** to see a link that a human reads off the
  surrounding message.
- **The pair is presented without its thread**, so a reply that answers by implication ("passt,
  danke") has nothing in it to match against the obligation.

What survives from the run: the *structural* argument about chat, which never depended on a verdict
— inside a conversation every unit has the same participants, so "a shared resolved person" is true
of every pair by construction. What does not survive is the evidential claim about `appointment`;
the cut stays on its own argument and is labelled a judgement.

**Recorded rather than patched over**, because it is the second time in this project that an
instrument's output was read as a finding about the thing it was pointed at. The first was
`report`'s OCR count ([bug 53](../bugs/extraction.md)).

### Run on the archive: 160 asked, 160 rejected

**Tier 2's candidates are noise on this corpus.** Not a broken prompt — the probes above show it
discriminates, and every rejection carries a reason in the source language. What the run measured is
*tier 2*, whose heuristic (a shared resolved person, complementary kinds, a 90-day window) is
deliberately loose because its job is to generate candidates rather than decide them. On 3,793
candidates it generated, the model confirmed **none**.

The composition says why:

| | edges | share |
|---|---:|---:|
| chat → chat | 2,516 | 66% |
| mail → mail | 1,103 | 29% |
| across the two | 174 | 5% |

| kind pair | edges |
|---|---:|
| `commitment` → `appointment` | 1,333 |
| `request` → `appointment` | 1,116 |
| `request` → `commitment` | 611 |

Two mechanisms, both fixable without a model:

- **`appointment` should rarely answer anything.** 2,449 of 3,793 edges — 65% — end in one. A
  request to meet is fairly answered by an appointment; a *commitment* almost never is, and that
  single pairing is 1,333 edges on its own.
- **"A shared resolved person" carries no information inside a chat.** Every unit of a conversation
  has the same participants, so the predicate is trivially true for every pair in it — which is
  exactly where two thirds of the candidates come from. The day gap is not the problem: the median
  candidate is 7 days apart.

**The first run's sample was wrong, and that is worth recording.** `--limit 100` asked about 100
pairs that were *all* chat-to-chat, because candidates came back in path order and the chat imports
start in 2018 while the mail does not. The result read as "tier 2 produces noise" when it measured
"tier 2 produces noise **in chat**". Candidates are now ordered by a digest of the pair — just as
stable, so a resumed run re-asks nothing — which makes a limited run a sample instead of a prefix.
The corrected sample (142 chat, 18 involving mail) rejected all 160.

## Security: this is the project's first network-facing surface, and it must fail closed

A UI means a process listening on a socket. Every other part of this pipeline is a batch command
that opens nothing, in a project whose entire premise is that the corpus never leaves the
machine. That premise is not weakened by a UI, but it now depends on a bind address instead of on
there being no server at all.

- **Bind loopback only by default** (`127.0.0.1`), never `0.0.0.0`.
- **Refuse any other bind address unless explicitly overridden**, and refuse **loudly** — an
  error that names what was requested and why it is being refused, not a warning line above a
  server that started anyway.
- **Treat this as the same class of gate as the LLM provider check** in
  `llm/factory.py::create_provider`, which raises `RemoteProviderNotAllowedError` rather than
  proceeding, and whose message states outright that "localhost is not a convenience default, it
  is a requirement." That gate's hostname check was probed with 31 crafted bypass attempts; the
  hop — env proxies and a 302 off the machine — is a second check
  ([bug 58](../bugs/llm.md) / [wave 36](../waves/36-the-gate-checked-the-name-not-the-hop.md)).
  It is the pattern to copy — the refusal, the explicit single opt-in flag, and the test suite
  that attacks it — not merely the sentiment.

Two further consequences worth writing down now: the corpus is the most sensitive data on the
machine, so anything the UI logs is a copy of it in a new place; and any query interface that can
be reached can be reached by something automated, so "it is only on my laptop" is an argument for
loopback binding, not a substitute for it.

## Sequencing

**After the SQLite work ([feature 14](14-scale-sqlite-state-and-sharding.md)) and after entity
resolution.** Both are prerequisites in the strict sense — without the database there is nothing
to query, and without a person model three of the four example queries return answers that are
wrong in the specific way this project cannot tolerate.

**Two pieces were named as landing earlier, because they are cheap and everything else waits on
them. One has.** [Feature 18](18-conversation-graph-from-threading-headers.md) — the threading
headers and the graph over them — is built, and [feature 19](19-absence-queries.md) has already
taken the first absence query off this page and made it a command, long before there is a database
or a UI. That is the useful confirmation of the tiering argument: the cheapest tier was worth
shipping on its own. Propagating `used_ocr` into the analysis record is the other similarly small
change with no dependency on any of this, and it is still outstanding.

**And the schema implications should inform 14 now**, while it is still being designed. Feature 14
has not been built; its schema is currently a paragraph, not a migration. Designing the state
store knowing a query UI is coming — that there will be a `person` entity, that units and
documents are separate rows, that there will be a `relations` table and a `threads` table, that
quotes and descriptions want an FTS index — is much cheaper than retrofitting it into a schema
that already has a corpus in it. A forward reference has been added to
[feature 14](14-scale-sqlite-state-and-sharding.md) for this reason. Nothing here asks 14 to
change a decision; it asks 14 to draw its tables with one more reader in mind.

---

## What shipped: says attached, nothing attached ([wave 51](../waves/51-the-citation-landed-on-a-directory-listing.md))

**Built** as `query --says-attached`. INDEX_VERSION 8 adds three columns to `units`:
`attachment_count` (`NULL` = no list recorded, `0` = list recorded and empty, `N` = N
filenames), `claims_attachment`, and `attachment_claim` (the matched phrase).

Matching is in `src/email_to_disk/index/attachment_claim.py`: lexical, German and English,
no model call. Bare `Anlage`/`Anlagen`/`Anhang` are excluded (ordinary prose); only
contextualised forms match — `im Anhang`, `als Anhang`, `Anlagen:` — and English
`attached` / `attachment(s)` / `enclosed`.

The finding is `claims_attachment = 1 AND attachment_count = 0`. Units where the count is
`NULL` — chat and import-files, which have no `attachments` key — are excluded and counted
in a denominator note. `--json` carries `units_with_a_recorded_list`, `claiming`,
`findings`, and `unknown`. Combining with `--unanswered` or `--unresolved-people` is
refused: separate questions have separate denominators.

**Per-person absence** (who went quiet, per person) is still open and still waits on the
entity model. Embeddings are still open. The UI shipped as
[`corpus serve`](#what-shipped-corpus-serve-wave-61).

## What shipped: `--unresolved-people` ([wave 51](../waves/51-the-citation-landed-on-a-directory-listing.md))

`corpus query --unresolved-people` lists the mention strings whose resolution is `unknown`
or `ambiguous`, grouped, counted, ordered by count. It writes nothing. Strings resolving to
`shared` (naming an organisation or a role) are counted in a note and not listed — they
name no individual and the count is the useful thing.

`index` continues to print the resolution breakdown as counts and never prints names or
addresses.

DECISIONS #9 (`people.json` editing) is settled in
[wave 58](../waves/58-the-listing-was-not-a-people-file.md): `corpus people --draft`
writes stubs from this listing; ambiguous names go to `review` and are not merged.
`--unresolved-people` remains the listing, and still writes nothing.

## What shipped: `people --draft` ([wave 58](../waves/58-the-listing-was-not-a-people-file.md))

**Decided:** a draft is not a merge. Unknown strings become `{name, aliases: [itself]}`
stubs. Ambiguous strings go to `review` and are never applied until the operator adds
distinguishing aliases. `shared` names stay out. `ignore` is how a rejected stub stays
rejected. `--add` keeps hand edits; `--force` replaces the people list and keeps `ignore`.
`--min-mentions` defaults to 2.

`query` still writes nothing unless `--save`. Rebuild with `index` after editing.

`summarize --only-repair` shipped in the same wave: a restriction that re-runs missing
analyses, duplicate records, and 100% drop, not a fifth staleness axis and not
`--force` over quiet units.

## What shipped: saved queries and `--ignore-below` ([wave 59](../waves/59-the-question-lived-in-the-shell-history.md))

**Decided:** a reusable question is a named `QuerySpec` in `queries.json`, not
shell history. `--save NAME` writes and still runs; `--load NAME` is the whole
question (extra filters refused; `--limit` / `--json` still apply); `--list`
does not need an index. Limit is presentation, not part of the saved question.

`people --counts` prints mention buckets over the current stubs. `--ignore-below N`
moves unedited stubs (and review rows) below that count into `ignore`. Merge
stays a later action that names both strings. `corpus serve` is not this wave.

## What shipped: indexed stubs still count ([wave 60](../waves/60-the-stubs-were-still-people-after-the-file-was-gone.md))

`--counts` and `--ignore-below` take mention counts from the table, including
strings this index already resolved as people. `--draft` writes nothing when
that would produce an empty people list against an index that still holds a
deleted file's aliases. Deleting `people.json` does not rebuild the index.

## What shipped: `corpus serve` ([wave 61](../waves/61-the-workshop-bound-only-this-machine.md))

**Decided:** the first socket binds loopback only, with no override. `--bind`
any other address is a refusal, not a warning. The Host header must name
loopback; a cross-origin POST is refused. Paths and bodies are not logged.

The people workshop is a queue, not a spreadsheet: unedited stubs and review
rows, frequent names first, J keep / K ignore / M merge. Keep marks `kept` on
the stub; merge names both strings; review rows stay ambiguous. The query
screen is a `QuerySpec` form over the same `queries.json` the CLI writes.
Unit pages and embeddings are not this wave.

The UI and embeddings are no longer both open: the UI shipped; embeddings
still wait on a query lexical match cannot answer.

## What shipped: attach, distinct, and the list ([wave 63](../waves/63-keep-did-nothing-on-two-people.md))

First usage of the wave 61 queue put ambiguous review rows first. Keep and
Merge did nothing useful on those cards; chips were any co-occurring
`participants.address`; `[` / `]` need Option on a German layout.

**Decided:** a review card's verbs are "this spelling is one person" (attach
to a mailbox, or merge into a person already in `people.json`) or "these are
two different people" (`distinct`, so `--draft --add` does not re-offer).
Keep without an address still refuses. Chips are emails only; click fills
Address, then Keep attaches. Arrow keys and visible buttons move the queue.
`/list` is everyone in the file: kept, stub, review, ignore, distinct.

## What shipped: several addresses, one person ([wave 65](../waves/65-one-message-had-several-mailboxes.md))

Chips toggle. **All on this message** selects every email on that unit. Keep
writes all of them as aliases. Two mailboxes that already name two
people.json rows are refused rather than merged.

## What shipped: a searchable merge list ([wave 66](../waves/66-merge-into-was-a-combo-box.md))

Merge into… is a search field and a list of person rows, not a combo box.
Enter merges when one row remains; Merge on the row writes immediately.

## What shipped: the merge list stays open ([wave 67](../waves/67-the-merge-list-closed-after-one-name.md))

A write no longer closes the picker or clears the filter. The next card can
use the same short list; Enter repeats the last chosen person.

## What shipped: the card stays until Next ([wave 68](../waves/68-the-merge-jumped-to-the-next-name.md))

Merge sits next to the person name. A write held that person until Next
until [wave 75](../waves/75-merge-jumped-to-the-other-person.md), which
leaves you on the person you were filing.

## What shipped: the list is an editor ([wave 69](../waves/69-the-list-could-not-undo-a-merge.md))

Display name, status, address, aliases and notes. Apply status moves
kept / stub / ignore / review / distinct. Merge into… on the editor uses
the same searchable list. Ignore and review store only the spelling.

## What shipped: query pages and opens the unit ([wave 70](../waves/70-the-query-named-a-folder-not-a-fact.md))

Offset paging, event kinds as checkboxes, a people.json picker instead of
a typed person, records on each hit, and Open unit for gist, events,
excerpt and thread mates.

## What shipped: a scan is a redo, not a person ([wave 71](../waves/71-the-card-named-a-scan-not-a-person.md))

**Decided:** a queue card that is scrambled OCR is not a person record.
Re-analyze appends the unit path to `reanalyze.json`. Convert and
Summarize on that list are `convert --unit` / `summarize --unit --force`
for that folder only. The index is rebuilt only when asked.

## What shipped: a kindergarten is not a person ([wave 72](../waves/72-the-stub-named-a-kindergarten-not-a-person.md))

**Decided:** a spelling that names a place, role, organisation or
building is a collective in `people.json` `topics`, not ignore and not a
person. `query --person Kindergarten` matches units that mention it;
people on those messages are listed as participants. A later draft does
not re-offer it.

**Decided:** `corpus serve` stays a stdlib JSON API and a loopback static
workshop. A React/TypeScript frontend belongs with the project this UI
will merge into, not as a second stack here. FastAPI is not a
prerequisite for an API that already exists. The workshop is a sidebar
and two panes. Address chips
toggle on one click. `/api/file` serves one archive-relative path
inside a unit and refuses `..`. An opened unit is the modal in
[wave 73](../waves/73-the-click-opened-a-tab-not-the-letter.md). Merge
opens under the queue card; kinds come from Python
([wave 74](../waves/74-this-is-that-person-sat-beside-the-letters.md)).

## What shipped: a title and a modal, not a new tab ([wave 73](../waves/73-the-click-opened-a-tab-not-the-letter.md))

Query hits are a title depending on kind (mail: subject, date, gist;
chat: subject, conversation or people; document: subject or "Document")
and a short blurb. Clicking one opens a native `<dialog>`: original
body and HTML, images and PDFs in the page via `/api/file`, analysis
on a third tab. Subject and date are the heading. Nothing uses
`target="_blank"`. `unit_detail` returns `body` and `summary`
separately; `excerpt` is the body when there is one. Query JSON
includes `gist`. This is the workshop viewer, not the unit pages the
proposal still lists as unbuilt.

## What shipped: merge under the card, kinds from Python ([wave 74](../waves/74-this-is-that-person-sat-beside-the-letters.md))

**Decided:** still no React and no FastAPI. The workshop splits into
ES modules under `/static/` (`app.js` boots; people, query, redo,
lookups, util) with no bundler. `GET /api/lookups` is the one copy of
`EventKind`, `UnitKind`, topic kinds and person statuses; the HTML
does not paint a second list. Merge opens below the queue card.
Keep and **This is that person** sit on the card. Typed text is a
draft until Keep or Enter; Add puts it on the selection first. The
viewer dialog grows with the letter, capped at 90% of the viewport.
A text body is the Message tab; HTML is a Contents file when both
exist.

## What shipped: merge stays put; identities come off ([wave 75](../waves/75-merge-jumped-to-the-other-person.md))

**Decided:** after Merge the workshop stays on the person you were
filing. The queue card is still the unknown and folds into the person
you pick; the next queue card opens. On the list, Merge absorbed the
clicked person into the open record until
[wave 76](../waves/76-a-review-spelling-could-not-join-the-person.md),
which folds a stub or review into the kept person. Identities are a
list with Remove (`POST /api/people/detach`): a leftover name returns
as a stub; an address is only dropped. The display name stays.

## What shipped: a review joins the kept person ([wave 76](../waves/76-a-review-spelling-could-not-join-the-person.md))

**Decided:** on List, stubs and review spellings appear next to Merge.
If one side is kept, that person is the survivor. Apply status from
review to stub writes an unedited people row. Keep still refuses a
review row until it has an address — Merge is the way that spelling
joins someone already kept.

## What shipped: List is not a letter ([wave 77](../waves/77-the-list-did-not-need-the-letter.md))

**Decided:** the List editor does not show event quotes. Merge there
is identities and notes. Correspondence is the queue card (unknown
spelling) and Query (pick the person, open the unit).

## What shipped: a page is not a conversation ([wave 78](../waves/78-a-handbook-is-not-a-conversation.md))

**Decided:** `query --register knowledge` / `--register correspondence`
filters on `units.register` (INDEX_VERSION 9). Empty means both.
Knowledge converted text is in FTS so `--text` can find a handbook
that has no event quotes. The workshop paints the same checkboxes
from `/api/lookups`. Acquisition and summarize for knowledge are
[feature 37](37-a-page-is-not-a-conversation.md).

## What shipped: hits beside the form ([wave 80](../waves/80-the-hits-sat-under-the-form.md))

**Decided:** Query is two panes: a narrow filter rail and hits beside
it. The people search picks one name from `people.json` and asks
whether they are mentioned, the sender, or a recipient — the same
three QuerySpec fields the CLI already had. Mentioned remains the
default. Kind, source, register and saved queries sit behind
disclosures. `/import` runs `import-imap`, `import-files`,
`import-chat` and `import-url` with the `--process` checkbox from
[wave 79](../waves/79-the-import-converted-the-archive-it-was-adding-to.md).

## What shipped: the shelf is Query ([wave 82](../waves/82-the-shelf-waited-for-run.md))

**Decided:** Query opens with hits listed. Documents, Records and Knowledge
are one QuerySpec: correspondence units, flattened events, knowledge
units. Date, person and kind stay the same filters. No new index, no
month rail in this slice.

## What shipped: filing the open unit ([wave 83](../waves/83-the-page-sat-among-the-letters.md))

**Decided:** the unit viewer files the job. File as knowledge /
File as correspondence is `corpus refile`. Knowledge rewrites analysis
without a model; correspondence is queued on Redo.

## What shipped: the record in the middle ([wave 84](../waves/84-the-record-sat-in-the-middle.md))

**Decided:** Timeline is a window on `events.date`, not a second
catalogue and not a graph. The latest month opens. Selecting a record
centers earlier and later records; other months stay counts. The
centered card shows annotations and one-hop relations already in the
index. Writing a note on the centered card is the same `annotate` file.
Person filters and a map of every edge are later.
