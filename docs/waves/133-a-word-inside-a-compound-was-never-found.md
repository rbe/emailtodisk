# A word inside a compound was never found, and finding it costs a noisy second list

Wave 133: module 8 of [feature 42](../features/42-voice-messages-and-every-sentence-findable.md),
"Words inside compounds". Part of the development log split described in
[`docs/waves/README.md`](README.md).
Numbered 129 on its branch `feature-42-audio-converter`; renumbered when it was merged after main's waves 121–124 (23 November).

---

After [wave 131](131-a-search-for-what-anna-said-no-longer-finds-what-was-said-near-her.md)
`query --text` read bare words as ANDed prefixes: `Zahlung` found "Zahlungen". A prefix never
reaches the middle of a word, so `Zahlung` did not find "Mietzahlung", nor `Frist` "Kündigungsfrist".
German joins its nouns, and that is where a word search missed most. Feature 42's decision 2 chose a
trigram table for it (the owner decided a on 21 November 2026), to be measured for size and build
time on the gate archive, with a note that whether a German dictionary would help as well was to be
weighed after those measurements. This wave builds the table and reports the measurements, including
how noisy the second list is. The dictionary question is left open for the owner, below.

The module was built in the working tree and is **not committed** as this is written. The figures
are a verify agent's own runs on the gate archive, not re-run by the docs pass. Two agents then
reviewed it and a fix agent answered them: see "What the review found" at the end.

## What changed

**The table** (`index/trigram.py`, new). `passages_trigram` is a contentless FTS5 table keyed by
`passages.id`, like `passages_fts`, created with `tokenize='trigram remove_diacritics 1'`. The module
probes for the tokenizer (`has_trigram`) and for `remove_diacritics 1` (`accepts_remove_diacritics`,
SQLite 3.45.0 and later) the way `has_fts5` is probed. Where the second option is refused, the table
is made with plain `trigram` and Python's `match_fold` (case, diacritics, `ß`) folds both the
indexed text and the query. Which one built the table is read back from its own definition in
`sqlite_master` (`mode`), so no meta row is needed and a reader never guesses. Only `MATCH` is used
against it: a `LIKE` on a contentless column cannot be read. `index/schema.py` takes `INDEX_VERSION`
from 16 to 17 and builds the table after `FTS_SCHEMA`; `passage_rows.py` and `build.py` insert each
passage into it where it exists.

**The second pass** (`index/text_match.py`, `index/query.py`). `TextMatch.inside_passages()` is a
clause over `passages`: every bare word of three characters or more **once folded** (`trigram.eligible`,
`folded_length`; added by the review, REVIEW-F1) must be in the trigram table,
every other term (a short word, a quoted phrase, a token with a digit) must still hold by the word
table in the same passage, and a row the first pass already finds is excluded. A query with no bare
word of three characters gets no second pass. Each eligible word goes into the `MATCH` string as a
quoted string, so `OR`, `-` and `:` are never operators there. `_TextRows.inside` carries the clause
with the same visible-passage and said-by, said-to, said-since and said-until filters as the first
pass. A unit found only by the second pass is a matched unit. Hidden quoted copies and the count of
passages with no `said_at` cover a hit of either pass.

**What is shown.** `QueryResult.matched_passages_inside` is counted apart; `matched_passages` stays
first-pass only, and the speaker-unknown and suspect counts include the inside rows. The text output
puts the inside passages under their own heading, "inside a longer word:", after the unit's first-pass
passages, and the summary line gains "+ N inside a longer word". The JSON has
`matched_passages_inside_a_longer_word`, and each passage has `inside_a_longer_word`
(`PassageHit.inside_word`), one flat list with a boolean. `--passages N` is the total under a unit:
the first-pass rows come first, the inside rows fill the room that remains (`matched_passages` and
`matched_passages_inside_a_longer_word` stay complete). It was first built as a cap on each list
(REVIEW-F2, below). `--by-relevance` ranks the first-pass units; units found only
through the second pass follow, newest first. The workshop's `passageWho` (`serve/static/query.js`)
adds an "inside a longer word" caption to a second-pass hit; a unit found only that way shows that
passage as its blurb, and the workshop renders no separate list.

**Where there is no tokenizer.** A query with a word that could have had a second pass says once:
"No trigram tokenizer in this SQLite: words inside longer words (Zahlung in Mietzahlung) were not
searched." Where FTS5 itself is missing, only the existing note appears, and the fallback that
matches inside words stays as it was.

**Tests.** `tests/test_query_inside_words.py`, 23 cases: the acceptance case (`Zahlung` finds
"Mietzahlung", listed as inside, while "Zahlung" itself stays first-list), case folding, `ß` and
`ss`, diacritics, a word at the start, middle and end of a compound, operator characters, the
said-by, said-to, said-since and said-until rule on a second-pass hit, a hidden quoted copy,
`--passages`, `--by-relevance`, a contentless table, the Python-fold path, the missing-tokenizer
path and the workshop caption. The builder saw 21 of the 23 fail with only the probes written; the
two that passed first (a two-character word, a quoted phrase) have nothing to find without a second
pass. The five `INDEX_VERSION == 16` pins in the older tests now read 17. The suite ends
`5275 passed, 31 skipped, 4 xfailed`, run alone with the exit status checked, by the builder and
again by the verify agent. SQLite 3.53.1 was the only one available, so the `remove_diacritics 1`
path is the one that ran for real. After the review a fix agent added 21 cases to the file (44 as
collected by the docs pass), 11 of them seen failing against the unfixed code; the suite then ended
`5296 passed, 31 skipped, 4 xfailed in 139.34s`, exit 0 (the fix agent's run, not re-run by the docs
pass).

## What it cost, and how noisy the second list is

The verify agent's runs on the gate archive: 10,251 units (43 mail, 10,008 chat, 200 knowledge),
33,283 passages. The baseline arm ran `eabdb1e` from a detached worktree, the other the working tree,
both through `build_index_for`; three alternating runs, two more giving the same picture.

| | baseline `eabdb1e` (index 16) | working tree (index 17) |
|---|---|---|
| build, median of runs | 22.35 s | 23.01 s |
| build per 10,000 units | 21.8 s | 22.4 s |
| `.index.sqlite3` | 48,652,288 B | 54,820,864 B (+6,168,576, +12.7%) |
| trigram table | none | 6,127,616 B, 33,283 rows |
| `passages_fts`, for comparison | 1,413,120 B | 1,413,120 B |
| 20 `--text` queries, median of medians (2 rounds) | 163.9 ms, 151.2 ms | 196.9 ms, 218.4 ms |
| slowest single query | 452.8 ms, 396.4 ms | 446.4 ms, 437.0 ms |

- The build is about 3% slower, which is within the spread between runs. Inserting the passages alone
  takes 0.35 to 0.40 s. Against the 21.4 s per 10,000 units the owner accepted at module 5, this
  machine's baseline was already 21.8 s; the new build is about 1 s above that figure, and still over
  the original bound of 10 s, which was broken before this module.
- The table is 2.7 times the 2.26 MB of passage text and 4.3 times the word table.
- Queries whose words are found only inside compounds (`kosten`, `verwaltung`, `frist`, `erinnerung`,
  `plan`, `kosten --said-by Anna`) went from 15 to 32 ms and 0 to 2 units to 140 to 266 ms and 911 to
  2,049 units; the extra time is the many more results, not the lookup. `verwaltung` went from 0 to
  2,049 units and 2,888 inside passages. Whole-word, phrase, folding and said-by queries matched the
  same units and passages in both arms, at 0 to 75 ms more.
- Timing was in one process (open, search, render JSON), not through the command line.

How noisy the second list is, from the same archive. This is the measurement the owner asked for, and
it is not flattering:

| word | first list (passages) | inside list (passages) | found inside |
|---|---|---|---|
| `der` | 2,577 | 2,726 | geänderten, fordert, header, sonderfaellen: unrelated |
| `und` | 3 | 2,516 | "Kündigungsfrist" 2,508 (only once `ü` is folded to `u`), freundlichen, refunded: unrelated |
| `ich` | 5,562 | 1,130 | nachrichten 1,112, freundlichen: unrelated |
| `ende` | 1,112 | 2,556 | übersendet 2,553, senden: unrelated |
| `den`, `ein`, `eine`, `sich`, `von`, `nach`, `amt` | 0 to 4,228 | 1 to 7 each | keinen, vereinbarung, versicherung, davon: unrelated |
| `die`, `das`, `mal`, `zum`, `uhr`, `auch`, `frau`, `herr` | 1,112 to 9,889 | 0 | none |
| `frist` | 1 | 2,509 | kündigungsfrist 2,508, widerspruchsfrist 1: what the feature is for |
| `plan` | 2 | 2,423 | lieferplan: what the feature is for |
| `tag` | 0 | 2,224 | freitag: in between |

- Of 28 words of three or four letters (and `frist`, `zeit`), 15 got any second-pass hit. All 12
  function words among those 15 got only unrelated hits, about 9,000 passages. Only `plan` and
  `frist` gave the hits the feature exists for.
- For `der` and `ende` the inside list is as long as the first list or longer; `und` finds 1,780
  matched units where the first pass finds 4.
- The archive is generated from templates: 8,838 distinct texts among the 33,283 passages, 9,368
  distinct words. Passage counts are inflated by repetition; the distinct longer words are the more
  reliable measure. It is an approximation of real mail, not a measurement of it.
- The tokenizer removes diacritics, so inside a word it matches text that is not the query letter for
  letter: `und` finds 2,508 "Kündigungsfrist" passages (2,520 rows in the table against 8 passages
  with `und` inside a word when diacritics are kept). That was a deliberate choice, so that `muller`
  finds "Müller"; the feature page's wording ("letter for letter") did not foresee its effect inside a
  word.

## What it deliberately left alone

- **Stemming.** "Haus" still does not find "Häuser". RQ12 stays partly open as
  [bug 122](../bugs/index-and-chat.md).
- **A German compound dictionary (decision 2, option c).** Not built, and left for the owner to
  weigh from the table above. Trigram matching cannot tell "Frist" in "Kündigungsfrist", a real part
  of the compound, from "der" in "fordert", a coincidence; a dictionary that splits compounds into
  parts could. Two cheaper remedies were not built either, because each is a design choice: a stop
  list of function words, or a minimum of four or five letters for the second pass. The
  measurements say either would remove most of the noise above without a dictionary; neither would
  split "Schulkosten" for `Schule`, where the joining form drops the "e" (that needs the dictionary).
  Folding diacritics only at the start of a word is a third option for the `und` case.
- **Decided 2026-11-22 (owner): a stop list for the second pass.** Frequent function words get no
  second pass; they must still hold as words, and the first pass is unchanged. The list is
  `index/stop_words.py` (German and English, function words only, compared on the folded form), acts
  at query time only (no `INDEX_VERSION` change), and `query` says which words it skipped in a note.
  Module 9 is regarded as implemented with whisper.cpp only; further engines only as extensibility.
  The two options above (a minimum length, a dictionary) stay unbuilt.
- **Quoted phrases and words under three characters** get no second pass. A phrase or a short word
  in a query must still hold by the word table in the same passage, so `Zahlung ab` can match
  "Mietzahlung ab". A query with no bare word of three characters gets no second pass at all.
- **Records and subjects.** The second pass searches passages only. A record's description and quote
  (the `fts` table) and a unit's subject or gist are not searched inside words.
- **Ranking.** The trigram hits are not ranked against the first pass; they follow it. That the
  trigram "ranks worse" was in the proposal.
- **Module 9.** Other engines wait for the owner to name one.
- **Real old SQLite and a real archive.** Not available; see below.

## What was not checked

- The path for SQLite older than 3.45 (no `remove_diacritics 1`) is tested only by patching
  `accepts_remove_diacritics` to false on 3.53.1; the path with no trigram tokenizer only by patching
  `has_trigram`. No real old SQLite ran.
- The workshop caption was checked with Node, not in a browser.
- Timing is in one process, not through the command line, on a generated archive, not a real or
  large one.
- `ruff` was run on `trigram.py`, `text_match.py` and the new test file only; 819 findings existed in
  the repository before.
- The engine and an independent scan differ by one passage for `den` (4 against 5) and `die`
  (7,278 against 7,279), probably hidden quoted copies; not investigated.
- `ruff` was not run on the files the fix agent edited.

## What the review found

Two agents examined the uncommitted module: a measuring agent on the gate archive (findings
MEASURE-F1 to F4) and a reviewer of the code and its output (REVIEW-F1 to F5). A fix agent then
answered the reviewer's findings. The figures and reproductions are theirs, from probes in a
scratchpad, not in the repository; the docs pass read the fixed code for each claim below and ran no
probe, only `tests/test_bugs_tally.py`. The two agents used different copies of the gate archive
(10,251 units, 33,283 passages, SQLite 3.53.1), so their sizes and times differ.

**The reviewer's own measurements, beside the measuring agent's** (three alternating builds per
arm each; the measuring agent's table is above):

| | measuring agent (medians) | reviewer (runs) |
|---|---|---|
| `.index.sqlite3`, index 16 | 48,652,288 B | 47,116,288 B |
| `.index.sqlite3`, index 17 | 54,820,864 B (+12.7%) | 53,284,864 B (+13.1%) |
| build, baseline `eabdb1e` | 22.35 s (23.56, 22.17, 22.35) | 25.97, 23.21, 24.75 s |
| build, working tree | 23.01 s (27.07, 23.01, 22.18) | 23.62, 23.35, 24.00 s |

Both read it as no difference above the noise: the added table is about 6.1 to 6.2 MB. The reviewer
also found 14 queries identical in their first-pass lists between `eabdb1e` and the change, and
6,492 fuzz queries over five seeded 400-passage indexes with no false positive or negative on the
native and the Python-fold path for ordinary letters (the compatibility forms such as `ﬁ`, where the
native path misses, are by design and the first pass misses the same rows). Seven edited source
files and the new test file gave 18 ruff findings, the same 18 as at `eabdb1e`. Without FTS5, 307
queries gave byte-identical text output at `eabdb1e` and with the change.

### Findings of the measuring agent

- **MEASURE-F1. Diacritics are folded inside words.** Low, a design consequence. Because the
  tokenizer removes diacritics, `und` finds 2,508 "Kündigungsfrist" passages (folded to
  "kundigungsfrist"), 1,780 matched units against 4 from the first pass; the feature page's
  "letter for letter" did not foresee it. Reproduced: `query --text und` on the gate archive; the
  table holds 2,520 rows for `und`, while a scan with diacritics kept finds 8. **Left for the
  owner.** A minimum length, a stop list or folding diacritics only at a word's start are the
  options; each is a design choice, none was built.
- **MEASURE-F2. No stop list or longer minimum.** Info. Every word of three or more folded
  characters goes to the second pass; all 12 function words that got any hit got only unrelated ones
  (`der` 2,726 passages, `und` 2,516, `ich` 1,130, `ende` 2,556), for `der` and `ende` more than
  the first list. Reproduced with the agent's `noise.py` on the gate archive. **Left for the
  owner**, with the German dictionary question (above).
- **MEASURE-F3. Cost.** Info. 22.4 s per 10,000 units against 21.8 s on this machine's baseline,
  6,127,616 B (12.7%) added, about 0.4 s of insert time; under the doubling bound, over the old 10 s
  bound that the baseline already broke. Nothing wrong: recorded in the table above.
- **MEASURE-F4. A worktree not its own was still registered.** Info, housekeeping:
  `scratchpad/review-m8/base` at `eabdb1e`. When the fix agent looked, `git worktree list` showed
  only the main checkout, so nothing is left to remove and the record no longer carries it.

### Findings of the reviewer

- **REVIEW-F1. A word that folds under three characters widened the search.** Important. A bare
  word of three or more code points that folds to fewer (a letter with a combining mark that has no
  precomposed form, `qb` + U+0301, `x` + U+0302 + `y`) went to the trigram `MATCH` because
  eligibility counted `len(term.text)` before folding. FTS5's trigram tokenizer matches every row
  for a string under three characters inside an AND, so the word was silently dropped and every
  passage holding the other words was reported "inside a longer word" for a word it did not
  contain. Reproduced by the reviewer's `widen.py`: `--text 'Zahlung qb́'` returned both units, 2
  inside passages, where `Zahlung qb` and `Zahlung qbq` returned none; the same with Python fold; on
  the gate copy `kosten qb́` reported 2,533 inside passages though none contains "qb". At
  `eabdb1e` it matched nothing. **Fixed:** `trigram.folded_length` (the shorter of `match_fold` and
  `search_fold` with marks removed) and `trigram.eligible`; `words()` uses it, so
  `match_expression` never emits a term under three folded characters, and `others()` keeps such a
  word as a whole-word term, so the row fails by the word table if the word is absent. Tests: the
  fix agent saw the new ones fail on the old code on both fold paths (the `ß`, `ßa`, `ﬁx` and `ABC`
  cases passed before and stay as guards). A difference: eligibility takes the shorter of the two
  lengths, so `ﬁx` counts as 2, deliberately conservative; and in the first pass the same word still
  matches as a prefix, which was left alone.
- **REVIEW-F2. `--passages N` showed up to 2N passages.** Medium. The first-pass and the inside
  list were each fetched with `most=N`, so `--passages 1` listed 2, while the flag's help said "up
  to N under each unit"; the `--by-relevance` help did not mention inside-only units. Reproduced
  with `probe2.py`. **Fixed** by the cheaper of the two options the reviewer named: `search()` now
  takes first-pass rows first and the inside rows up to the room that remains, so N is the total;
  the counts stay complete. The help of `--text`, `--passages` and `--by-relevance` in `cli.py` was
  rewritten to say so. Tests seen failing: the help text, and the total cap (the first fixture was
  wrong, short paragraphs merged into one passage; padded, and the cap removed once to see it fail).
- **REVIEW-F3. Highlights claimed matches the search did not use.** Low. On an inside-word hit every
  term was highlighted anywhere in a word, including a short word or phrase that matched only as a
  whole word: for `Zahlung ab` the snippet also marked "ab" in "Labor", "Habicht", "Abend", in the
  text and in the JSON `highlights`. **Fixed:** `TextQuery.pattern` and `snippet` take
  `inside_terms`, and `shown_passages` passes `trigram.words(query)` on an inside hit, so only the
  words the second pass searched are marked inside words. Test seen failing.
- **REVIEW-F4. The record was not updated in the same change.** Medium, against the hard rule in
  `CLAUDE.md`. Closed by the record itself: this wave, the log entry, the feature page, `README.md`,
  `UPDATING_ARCHIVE.md`, `docs/artifacts.md` and the develop reference now describe the code as it
  is after the fixes. The size and build time the feature page asked for are in the tables above.
- **REVIEW-F5. A `--text` argument with an invalid byte crashed `query`.** Pre-existing, at
  `eabdb1e`, not introduced here. `_cleaned()` dropped Cc and Cf but not Cs, so a lone surrogate
  from surrogateescape (`$'Zah\xfflung'`) failed the SQLite bind with `UnicodeEncodeError`, exit 1,
  at the base commit as well. **Fixed:** `_cleaned` also drops category Cs. The fix agent saw the
  new test fail on the `parse()` assertion; it did not run the `query` path against the unfixed code,
  nor reproduce the `UnicodeEncodeError` from the command line.

### What the reviewer confirmed

The second pass does not duplicate or demote a first-pass row (14 queries including every
`--said-*` filter, `--with-quoted-copies`, a quoted phrase and `--by-relevance`: first-pass lists
identical field for field, no unit lost, `matched_passages` unchanged, inside rows after first-pass
rows); rows found only by the second pass equal a Python substring reference exactly (`kosten`
2,533, `verwaltung` 2,888, `erinnerung --said-by Anna` 833, every one with speaker Anna); the table
is only ever read with `MATCH` and bound parameters; with the tokenizer missing the note is said
once and the first pass is unchanged; a version 16 index is refused with a message to rebuild; JSON
and text agree; in headless Chromium `passageWho` shows the caption and escapes a hostile file name
and snippet; module 7's marks survive on second-pass hits (1,477 and 1,494 transcript passages,
same marks and roles as the whole words). The reviewer ran the suite alone: `5275 passed, 31
skipped, 4 xfailed in 136.33s`, and ran the new test file against `eabdb1e` with only `trigram.py`
copied in: 21 failed, 2 passed. The measuring agent's run: `5275 passed` in 138.47 s.

### The fixes were re-checked

A third agent re-ran the reviewer's reproductions against the fixed tree; the figures are its own
runs. REVIEW-F1: `Zahlung qb́` and `kosten qb́` match nothing on both fold paths; a scan of every
code point (546,878 queries per table, on a `trigram remove_diacritics 1` table and on a plain
`trigram` table) found no word admitted to the second pass that matched a row lacking it; a mixed
fuzz of 7,984 queries (short words, phrases, combining marks) against a Python reference of both
passes gave 0 false positives, 0 false negatives and 0 wrong `inside_a_longer_word` flags, and the
same fuzz with the old length rule put back found 15 false positives in 400 queries. REVIEW-F2: at
`--passages` 0 to 3 no unit shows more than N passages and the counts are the same at every N.
REVIEW-F3: highlights for `Zahlung ab` are `['zahlung','ab']`. REVIEW-F5: `--text $'Zah\xfflung'`
exits 0. The first pass is field for field what it is at `eabdb1e` in 16 queries on the gate
archive. The suite ran `5296 passed, 31 skipped, 4 xfailed`, exit 0, for that agent and again for
the main session.

It found one nit: the dropped byte was not announced. `--text $'Zah\xfflung'` was answered as
`Zahlung` with no note that a byte of the query was not text. **Fixed** in a following commit by
the main session: `query` now adds the note "--text held a byte that is not text; it was dropped
and the words around it were read as one." The test was seen failing first, and the suite then ran
`5297 passed, 31 skipped, 4 xfailed`, exit 0. It also left unchecked: an old SQLite, the workshop in a browser, a lone surrogate through
any flag other than `--text`, and whether the first pass should treat a word like `qb́` as a whole
word too (it is a prefix there, which only costs recall).

### Not checked

From the measuring agent:

- An SQLite older than 3.45, and the paths with no trigram tokenizer or no FTS5; only 3.53.1 was
  available.
- Query timing through the command line, with interpreter start-up; only in-process.
- The workshop caption in `query.js`, the `--by-relevance` and `--passages` ordering and the JSON
  key names were not read in output.
- A diff review against the develop invariants, and the docs, which were then unedited.
- `ruff` on the other edited source files.
- Why the engine and its scan differ by one passage for `den` (4 against 5) and `die` (7,278
  against 7,279), probably hidden quoted copies.
- An archive with no chat unit analysed, and any real or large archive.
- That each new test fails without the change (it took the builder's account).

From the reviewer:

- A real SQLite older than 3.45 or without the trigram tokenizer, both only simulated by patching.
- An index built with the trigram table, read by a SQLite that lacks the tokenizer (probably "no
  such tokenizer"; not tried).
- The workshop in full: `passageWho` and `hitBlurb` ran in Chromium, `renderUnitHits` and its
  escaping were read, not run, and `corpus serve` was not started.
- The `make testdata` mailbox; `.bench/gate` stood in.
- A suspect transcript passage on a second-pass hit: the gate copy has none, so only the builder's
  test covers it.
- Query latency of the second pass.
- The fuzz covered queries of eligible bare words only; mixed queries with phrases or short words
  were checked by hand.
- A soft hyphen or zero-width character inside a compound in the passage text.

From the fix agent, and the docs pass: real SQLite older than 3.45 (the Python-fold path only by
patching `accepts_remove_diacritics`), a browser check of the workshop, and `ruff` on the edited
files. The docs pass did not re-run the suite or any probe.
