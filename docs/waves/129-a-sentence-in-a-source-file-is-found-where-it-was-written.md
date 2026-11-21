# A sentence in a source file is found where it was written

Wave 129: module 5 of [feature 42](../features/42-voice-messages-and-every-sentence-findable.md),
passages in the index. Part of the development log split described in
[`docs/waves/README.md`](README.md).
Numbered 125 on its branch `feature-42-audio-converter`; renumbered when it was merged after main's waves 121–124 (21 November).

---

Until now `query --text` searched what the model had written down about a source (descriptions,
quotes, subjects, gists) and, for a knowledge unit, the first 80,000 characters of each converted
file. A message body, a page of a scanned letter or a transcript was findable only where a record
happened to quote it, and a unit with no analysis was findable only by its subject. Module 4 had
cut the cited files into spans with an envelope; module 5 cuts every file, analysed or not, and
keeps the pieces as rows.

## What changed

**`index/passages.py`** (new, pure). `passages_of(file, text, spans)` turns one file's spans into
`Passage` rows, numbered from 1 in file order.
- A chat message is one passage: the text after the line's `[time] Who:` cue, so a search for a
  name hits the roles and not every line the person wrote. Its offsets cover the whole line. A line
  that is only a media placeholder is none, and an attachment marker is removed from the indexed
  text.
- Mail text (own, quoted, forwarded) is cut into paragraphs and grouped up to 1,200 characters; a
  paragraph over 4,000 is split at a sentence end where there is one. A quoted passage is read by
  its plain lines (no `>`), and the header that introduced the block is left out. A forwarded
  block also loses its header lines.
- A document, a page or a transcript is cut first at an OCR page marker (dropped from the text) and
  at a `## ` heading (which starts a new part and stays in it, because a heading is findable
  text).
- A file no cutter could cut is one `other` span over the whole file, and is indexed with nobody
  named. Other `other` text and the previous burst's context are not indexed.
- A file is indexed up to `FILE_LIMIT` (2,000,000 characters) and counted as cut short beyond it.
  `PASSAGE_RULES = "1"` is written to `meta.passage_rules`; a change to the rules bumps it.

**`index/passage_rows.py`** (new). Writes one `passages` row per passage, a `passage_roles` row per
party the span's envelope states (the rows a record gets from `record_roles.envelope_roles`, with
no `about`), and a `passages_fts` row. Each passage is labelled `body`, `attachment`, `transcript`,
`imported` or `page` by `source_label`, and marked where its words are a machine's reading (OCR, a
transcript, a hand-corrected sidecar). `suspect` means the passage holds one of the segments the
transcript's manifest row flags, word-bounded and normalised. It also holds `PassageStats` and
`format_passages`, the coverage block.

**`index/passage_copies.py`** (new). `mark_copies` sets `copy_of_unit` on a quoted passage when
every one of its paragraphs occurs in the own text of one thread ancestor, nearest first. The row is
kept; a text search leaves it out.

**`index/raw_inputs.py`** (new). Reads the raw `.txt`, `.csv`, `.html` and `.htm` inputs of an
imported or knowledge unit that has no sidecar, since `load_unit` reads only the body and Markdown.
HTML goes through `html_to_text`. This replaces the retired knowledge path, which indexed the same
files by the index's input role.

**`index/search_fold.py`** (new). `search_fold` maps `ß` to `ss` and `ẞ` to `SS`, nothing else.
It is applied to every `fts` and `passages_fts` row on insert and to the query text, so "Strasse"
finds "Straße". `ue` for `ü` is not folded. `meta.search_fold` records `ss`.

**Schema** (`index/schema.py`). `INDEX_VERSION` is **16**. New: `passages`, `passage_roles`, the
contentless `passages_fts` (in `FTS_SCHEMA`, so a SQLite without FTS5 still builds the rest), and
`documents.transcribed`, set by the `source_of` rule (the manifest row says so, or the source has
an audio suffix; NULL where no source is known).

**The build** (`index/build.py`). `_cut_unit` cuts each unit once for the records and the passages,
analysed or not. Passage roles are resolved after record roles (`people.resolve_record_roles` now
takes `table="record_roles"` or `"passage_roles"`), and `mark_copies` runs after
`link_quoted_copies`. The coverage block gains: records and passages; passages by source; said by,
known by evidence or unknown; quoted copies hidden; from OCR and from a transcript (and suspect);
voice notes by link; and files not cut or cut short. `_index_knowledge_sources`,
`KNOWLEDGE_FTS_CAP` and `_KNOWLEDGE_FTS_SUFFIXES` are removed.

**Cutting a unit** (`analysis/attribution.py`, `archive/envelope.py`, `archive/quoted_history.py`).
`source_spans(..., raw_inputs, failed)` cuts every file of a unit, each inside its own try, and
reports the ones that failed. `unit_spans` is now that cut filtered to the files records cite; when
a cited file fails it raises the new `CutError`, so render still treats the unit as one it could
not cut. `Span` gains `header_end` and `plain_header_end` (default 0), which the quoted-history
cutter sets, so the header of a quoted or forwarded block can be left out. `named_in(None, ...)`
returns `()`.

**Where a failed cut now costs less.** A file that fails and is cited makes the unit count as
unattributed (`failed_units`) as before, but only that file's records become no-source; before, the
whole unit's did. Files that fail are counted as `not cut`.

**Search** (`index/query.py`). `_units_for_text` also searches `passages_fts`, with the same
literal-phrase rule as before and `search_fold` on the query. A quoted-copy passage selects nothing
unless `with_quoted_copies` (the existing `--with-quoted-copies` flag, no new one). Without FTS5 the
LIKE fallback also searches `passages.text`.

**A stale index is said to be stale** (`index/query.py`, `serve/http.py`, `index/timeline.py`).
`index_unavailable(root)` tells a missing index from an outdated one. Every existing index is
version 15 and is refused until rebuilt, so the workshop and the timeline now say "The index is
out of date (built by index version 15, this is version 16). Rebuild it: corpus index" instead of
"No index".

Tests: `tests/test_passages.py` (29 tests). Four existing test files moved their version assertion from
15 to 16 (`test_annotations.py`, `test_attribution.py`, `test_m9c_index_reads_stated_fields.py`,
`test_says_attached.py`), and `test_m9_review_actors_and_rebuilds.py` pins `serve/http.py` at line
384 instead of 383, because the import block gained a line.

`tests/test_passages.py` failed first, at collection, because `index.passages` did not exist; each
of the builder's 29 tests was not run one by one against the old code.

## What the review found

Two readers tried to break the uncommitted change. Three findings were reproduced; each fix has a
test seen failing first.

1. **The line that closes a forward was the forwarded person's words.** The exporter writes
   `--- End of forwarded message ---` after an inline forward, and it lay inside the forwarded
   span, so it was shown, indexed and found as that person's text. The passage cut now leaves it
   out (`passages.FORWARD_CLOSING`, held equal to the exporter's constant by a test).
2. **One long paragraph of short lines was cut in quadratic time.** A CSV or a log has no blank
   line; the offset of each cut was found by scanning every line. A 2,000,000-character file took
   five seconds. It is a `bisect` now.
3. **The build-time gate trips on a chat-heavy archive.** See the next section.

What held: speakers and depths over twelve reply and forward shapes, offsets over 3,000 fuzzed
files, the version bump (no reader half-reads an older index), two rebuilds giving identical rows,
and the `ß` folding.

## The build-time gate: measured on a stand-in, and tripped

The feature page (§4) makes build time a gate: a full rebuild must not more than double, nor
exceed 10 seconds per 10,000 units, and if it does the module stops and reports to the owner
before query work begins. The gate's own mixed archive and its generator are not built yet. A
reviewer measured a stand-in instead: one synthetic WhatsApp group of 15 members, 20,000 messages
in 4,947 units, **none of them analysed**, which is the worst case, because before this module an
unanalysed unit was not cut at all.

| | index build | file size | `passage_roles` rows |
|---|---|---|---|
| before module 5 | 3.3 to 3.7 s | 7.1 MB | none |
| module 5 as built | 15.6 s | 59.9 MB | 300,000 (15 per passage) |
| with remedy 1 and an index on `documents (unit_id)` | 8.6 to 9.1 s | 16.4 MB | 20,000 (1 per passage) |

The first two rows of the "as built" line are the reviewer's; the others were measured by the main
session on the same machine, two runs each. The machine's timings vary by about a tenth.

- **Remedy 1 is applied**, as the page orders: a passage writes no `conversation`-evidence
  addressee row. A chat line addressed to everyone else in the conversation states no addressee of
  its own; the members are the unit's participants. A stated addressee (a reply target, a mail's
  recipients) is still written.
- **`documents (unit_id)` has an index.** The build asked for each unit's inputs with a table
  scan, which grew with the archive.
- **It still trips on the stand-in:** about 2.5 times the earlier time, and about 18 seconds per
  10,000 units. What is left is the work the module exists to do: reading and cutting every unit's
  text, analysed or not. Remedy 2, a per-unit passage cache, is not built, because the page says
  it is not built speculatively and the decision is the owner's.

So module 6 has not been started. What the owner needs to decide is on the feature page under
*What shipped*.

## The build-time gate on its own archive

The generator the page asks for is `tests/fixtures/gate_archive.py`
(`python -m tests.fixtures.gate_archive [DIR]`, default `.bench/gate/`; it refuses a directory that
is not empty). It writes 10,251 units: `make testdata`'s 43 mails, the nine chat coverage fixtures
repeated to 10,008 units, and 200 knowledge units, with 7,994 sidecars written as files. All mail
and knowledge units and every second chat unit have an `analysis.json`, 12,603 events and 1,514
action items in all, each citing text its file holds. No `convert`, no model, no network.
`tests/test_gate_archive.py` holds it to that.

Two agents measured a full `build_index_for` on it, one after the other, each on its own freshly
generated archive, three alternating runs per arm. "Before" is commit `a57d1bf`, "after" `98b9008`.

| chat units analysed | before | after | ratio | after, per 10,000 units |
|---|---|---|---|---|
| none | 8.6 s | 19.5 s | 2.3 | 19 s |
| every second (the generator's default) | 21.1 s and 22.1 s | 28.9 s and 30.9 s | 1.37 and 1.40 | 28 s and 30 s |
| all (one run, first agent only) | 45.6 s | 51.7 s | 1.13 | 50 s |

Where two figures stand, they are the two agents' means; the "none" row is the second agent's.
After module 5 there are 33,283 passages and 34,621 `passage_roles` rows, 1.04 per passage, and
the index grows from 32 MB to 47 MB. Events, statements and `record_roles` are the same in both
arms.

- **The 10-second bound is broken at every share, and was broken before module 5** wherever chat
  is analysed: 20 to 21 s per 10,000 units at the default. Module 5 adds 6 to 12 s per 10,000
  units, the more the less is analysed.
- **The doubling bound depends on how much chat is analysed:** more than double with none, under
  double from somewhere below half. That share is the generator's choice; the owner's archive was
  not measured.
- **Where the time goes** (first agent, phase timers on the default archive, after): the older
  `relations.derive_relations` 5.6 s; `_cut_unit` 7.9 s, up from 3.5 s because every unit is cut
  now; `passage_rows.write_unit` 3.3 s; `_insert_documents` 2.8 s; `_insert_analysis` 2.6 s.
- **A cost older than this module:** `derive_relations` tier 2 tests every unanswered obligation
  against every analysed unit (`index/relations.py`, the loop over `dated_units`), so it grows
  with obligations times units: 28 to 31 s at "all". Both agents read the loop; neither fixed it.
- **Costs in module 5 that need no cache** (named by the first agent, not built):
  `_cut_unit` calls `ArchiveStorage.load_unit`, which reads `unit_metadata.json` and classifies
  every Markdown file again; `SpanIndex` normalises every span for quote lookup, which only a
  cited file needs; `write_unit` inserts row by row.
- **What the archive is not:** its chat units are 2 to 5 short lines between 2 or 3 people, in
  nine conversations; real bursts are longer and groups larger, which costs more, not less.

`make test`, run by the main session after the fixes: 5,094 passed, 31 skipped, 4 xfailed (the
baseline was 5,062; 32 added in `tests/test_passages.py`).

## Where the build differs from the feature page

1. **`INDEX_VERSION` is 16, not 13.** The page was written when the index was at 12; later waves
   took it to 15.
2. **No trigram table.** Decision 2a was settled before this module, so the page says module 8 joins
   the version this module bumps. The module was not to build it here; module 8 needs its own bump
   to 17, and `FTS_SCHEMA` keeps a comment at the seam.
3. **A transcript is `transcript` wherever it lies**, an imported audio file's included, so its
   doubt is not hidden under `imported`. In an imported or knowledge unit every other file and the
   body are `imported`, and a `page` span is `page`.
4. **Raw inputs are chosen by the index's input role**, not only by the declared list, as the
   retired knowledge path did, so nothing findable stops being findable.
5. **A quoted passage's offsets start at its first word**, after the `>` marker, and end at its
   last; the markers between lines are inside the range. The shown text is the plain lines, and an
   unmarked span shows the file's own slice.
6. **A passage is a copy only when all its paragraphs occur in the same ancestor.**
7. **Hidden copies are excluded from `query --text`** through the existing `--with-quoted-copies`
   flag. Without that, a copy would select its unit.

## What it deliberately left alone

- **The query surface.** Prefix matching, row-level selection, the new `--text` syntax and a flag
  that says which passage matched are module 6. `_units_for_text` still selects whole units by a
  literal phrase; its docstring says module 6 replaces it. A saved `queries.json` is unchanged in
  format, but a saved `text` now also matches source passages.
- **Reports, `render` and the workshop's marks and player** (module 7), and the trigram table
  (module 8). Nothing marks a hit as coming from a transcript yet; the columns that will carry it
  (`from_transcript`, `suspect`, `from_ocr`, `from_edited_text`) are filled and unread.
- **`about` on a passage.** Scanning every passage for every alias is left to records.
- **Previous-burst context** is indexed in its own unit, not again here.
- **`ue` for `ü`** is not folded: "neue" and "Feuer" would match words a reader cannot predict.
- **Pre-existing lint** at `index/build.py:24` (an unused `datetime` import) and elsewhere in
  `index/` is not touched.

## Not verified

- **The build-time gate on its own archive.** The generator the page describes (mail, chat,
  knowledge units and sidecars, mixed, with analyses) is not built, so the gate was measured only
  on the chat-only stand-in above. On a mixed, analysed archive the ratio will be smaller; by how
  much is not known.
- **`--said-to` over chat passages.** With remedy 1 a chat passage has no addressee row; matching
  it through its conversation's members is module 6's.
- **The SQLite-without-FTS5 path** is written, not exercised.
- **A real export, a real transcript, a large archive.** Everything ran on synthetic fixtures.
- **The workshop and timeline wording** is covered only by a unit test of `index_unavailable`. No
  browser check.
