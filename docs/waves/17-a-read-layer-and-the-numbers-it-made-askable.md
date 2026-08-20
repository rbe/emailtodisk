# A read layer, and the numbers it made askable

Nine commits that give the archive a derived SQLite view, a person model, a query command, typed relations between records, and a timeline that no longer lives in one file. Part of the development log split described in [`docs/waves/README.md`](README.md); see that index for the full timeline.

---

## The thread worth carrying out of this one

The previous waves ended with an instrument problem: [wave 14](14-the-instrument-was-wrong.md) found
the instrument wrong six times over, [wave 15](15-writing-down-what-we-already-knew.md) wrote down
the facts nobody had recorded, and [wave 16](16-anything-can-be-a-unit.md) found that the *fixes*
were the largest source of new defects. This episode has a happier shape, and it is a direct
consequence of those three: **once there was somewhere to ask, four things that had been assertions
became numbers.**

| the question | how it was answered before | the number |
|---|---|---|
| how many facts rest on OCR? | a marker scan nobody had checked | **7 of 11 sidecars mislabelled** ([bug 53](../bugs/extraction.md)) |
| how much of the corpus can a person query reach? | "the hard part is entity resolution" | **45.0%**, then **46.4%** |
| which display names are not people? | not asked | one name on **26 addresses**, 14 names demoted |
| which obligations had nothing come after them? | per *message*, from headers | **911 obligations: 166 deterministic, 574 guesses, 171 nothing after** |

None of those is a new capability so much as a new *denominator*. The pipeline had been producing
typed, verified records for months; what it could not do was count them against each other.

## The five phases

[Feature 14](../features/14-scale-sqlite-state-and-sharding.md) was written as scale work — state
store, day sharding, `reorganize`. Sequencing it that way was wrong, and the reason surfaced the
moment [feature 17](../features/17-query-and-navigation-ui.md) was sequenced against it. **The page
is two features that share a database and nothing else:** a derived *read* index, which is
everything 17 needs and carries no risk, and a write-path migration, which is where all the risk is
and which nothing was waiting on.

| phase | what landed |
|---|---|
| A | `index` — units, documents, events, actors, participants, reply edges, FTS5. Read-only, rebuilt whole, replaced atomically |
| B | `people` / `aliases` / `mentions`, with `people.json` as the hand-written merge path |
| C | `query` — feature 17's four example queries, **and no socket** |
| D | `relations` — typed edges, tiers 1 and 2 of three |
| — | timeline shards, so `MASTER_TIMELINE.md` is an index rather than a file that stopped opening |

Splitting it that way bought the property the page had only asserted: a wrong schema costs
`email-pipeline index` again, in **1.2 seconds** over 1,384 units, rather than a migration.

## Bug 53, and the rule it refines

The rule this project keeps applying is **a record beats a heuristic** — the sidecar manifest beats
scanning a file for markers, an import record beats guessing from a filename. [Bug
53](../bugs/extraction.md) is the case that refines it.

Recording *skipped* conversions is what lets one `convert` backfill an existing archive. But a skip
runs no extractor, so its `ExtractionResult` carries `used_ocr=False` — the dataclass default, which
means **"not measured"**. That was written into the manifest as though it meant "measured, and not
OCR". And because a recorded value suppresses the marker scan, the fabricated negative did not
merely add a wrong row: it **hid the evidence sitting in the file that said the opposite**. Seven of
eleven sidecars in one month, 49 of 84 records resting on them, and `report` answering "how many of
these facts come from OCR?" with a confident zero.

So the rule survives with a clause: **a record beats a heuristic, unless the record was written by
something that did not know.** The fix derives `used_ocr` from the sidecar's own markers on the skip
path — the very evidence the record had been suppressing — and it repairs itself: an ordinary
`convert` rewrites the manifests, with no `--force`, no re-OCR and no model calls.

Worth noting how it was found. Not by a test. The owner ran `report` twice, and a count went from 34
to 0 with nothing in between that could explain it.

## What the person model refuses, and what that cost

Feature 17's warning is that a person query returning 6 of 11 documents *without saying so* is worse
than none. The model is therefore built as a list of refusals: an address is the anchor, compared
casefolded and nothing else; any other string resolves only on an **exact, unique** match; nothing
is matched fuzzily, so `Mueller` is never taken to mean `A. Mueller`; and nothing on disk is
rewritten.

That produced 45.0%, and the breakdown produced the wave's most useful single finding: **one display
name in the archive is carried by 26 different addresses**, another by 19, another by 14. Every
mention of one was "ambiguous", which is true and useless — there is nothing for a human to settle.
A name that common is a firm, a role mailbox or a department label, and headers put all three in the
field a person's name goes in.

Demoting those took `ambiguous` from 3,597 to 1,005. The resolution rate moved only 1.3 points, and
saying so is the honest report: what changed is that 2,464 mentions stopped carrying a verdict
nobody could act on, and what remains ambiguous is now small enough to settle by hand.

The lever nobody has pulled is recorded rather than taken: **962 of 1,384 units are chat, and a chat
participant has no address at all.** The anchor reaches none of them.

## Two things built by taking a document's own argument seriously

**`query` is a command because feature 17 says so.** The page asks for a UI and then spends four
sections proving that three of its four example queries are structured joins and only one clause
anywhere needs text matching. Following that gives a terminal command — and the consequence is that
the project **still has no network-facing surface**, so the page's fail-closed bind gate stays
hypothetical instead of being the first thing that has to be right.

**Tier 2 of the relations pass only ever sees what tier 1 could not resolve.** Also the page's own
argument, taken literally: 3,778 events pair into 14 million combinations, and the tiering is not a
nicety, it is what makes the thing finish.

Both results report their own limits. A person query prints how many mentions it cannot reach;
`--unanswered` prints how many units carry no analysis (684, so an obligation answered in one of
them is reported as unanswered) and how many obligations were closed by a guess.

## The suite stayed green through a change that should have broken it

Recorded because [wave 16](16-anything-can-be-a-unit.md) ended on the same lesson. Making
`MASTER_TIMELINE.md` an index moved every event out of it, and **1,337 tests passed** — because no
test asserted that an event appears in the *written* file. They asserted `.exists()` and byte
determinism. The regression would have been real and invisible; it was caught by rendering a
synthetic archive by hand and reading the output.

The tests that now hold it are the ones that check *placement*: an event is in its month's shard and
**not** in the index.

## What this wave deliberately left alone

- **Tier 3 of the relations pass** — asking the model whether B answers A. It needs a prompt, and it
  is one of four pending items that each invalidate every stored analysis, so it belongs in a batch.
  See [`docs/DECISIONS.md`](../DECISIONS.md).
- **14b, the write-path migration** — `ExportState` in SQLite, day-sharded folders, `reorganize`.
  Nothing is breaking at 1,384 units, and it is the only part that migrates a live archive.
- **The rename pass.** `corpus`, `import-imap`, `import-files` and `unit_summary.md` are decided and
  not done, because renaming `export_state.json` before 14b decides whether that file survives is
  work done twice. [Feature 29](../features/29-naming-what-this-became.md) also argues against
  rewriting git history to erase the old names, which is possible here and still a bad idea.
- **The UI.** Deliberately, and now cheaply reversible: the tables are there and a server is a
  second reader of them, not a prerequisite for asking anything.

## Documents this wave forced out

Three, and all three exist because the owner used the pipeline rather than read it:
[`docs/DECISIONS.md`](../DECISIONS.md), the open register — a forward queue, deliberately not folded
into these waves, which are history; [`docs/artifacts.md`](../artifacts.md), every file the pipeline
reads or writes and what losing it costs; and
[feature 29](../features/29-naming-what-this-became.md), which answers the rename proposals and
disagrees with one of them — `fact-pipeline` names the thing this project is built to withhold.
