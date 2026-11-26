# A common word no longer searches inside other words

Wave 134: a follow-up to module 8 of
[feature 42](../features/42-voice-messages-and-every-sentence-findable.md), "Words inside
compounds" ([wave 133](133-a-word-inside-a-compound-was-never-found.md)), closing its decision 2's
open question about noise. Part of the development log split described in
[`docs/waves/README.md`](README.md).
Numbered 130 on its branch `feature-42-audio-converter`; renumbered when it was merged after main's waves 121–124 (23 November).

---

## What was true before

Wave 133 gave `query --text` a second pass over a trigram table, so `Zahlung` finds "Mietzahlung".
Every bare word of three characters or more, once folded, went to it. Its noise table, from the
verify agent's runs on the gate archive, showed what that costs for the words people type most: all
12 function words among the 15 that got any second-pass hit got only unrelated ones, about 9,000
passages. `der` found "geänderten" and "fordert", `und` found "Kündigungsfrist" (once `ü` is folded to
`u`), `ich` found "nachrichten", and for `der` and `ende` the inside list was as long as the first
list or longer. The wave left three remedies open for the owner: a stop list, a minimum length, a
German compound dictionary.

## The owner's decision

On 22 November 2026 the owner decided, in these words (translated):

> "Of course Zahlung must also find Mietzahlung. Frequent German words such as articles (der) should
> not be searched, by a list of stop words, as indexing systems like Elasticsearch use."

That is a stop list, option one of the three. On module 9 (other transcription engines) the owner
said: "OK to regard module 9 as implemented with whisper.cpp only; further engines should be
considered only in the sense of extensibility." That is recorded on the feature page, with what an
extensibility check found. That decision changed no code; the check's findings led to the diag hook
and the `engine_version` fix under "What the review found".

## What changed

- **The list** (`index/stop_words.py`, new). `STOP_WORDS`, a frozenset, and `is_stop_word()`. Function
  words only, written by hand: articles, pronouns, prepositions, conjunctions, auxiliary and modal
  verb forms, and common particles. As built, 259 distinct German forms and 129 English ones, 381
  after folding; **after the review follow-up below, 278 and 138, 277 and 138 after folding, 7
  shared (`also`, `am`, `an`, `in`, `so`, `was`, `will`), 408 in `STOP_WORDS`**. The entries are
  stored folded with `match_fold` (case, diacritics, `ß` as `ss`), so `Für`, `FÜR` and `fur` are
  one. The module's docstring says what belongs and what does not: a word is in only if it is a
  function word and a reader would not type it to find a compound that holds it; a content word,
  however noisy (`Zahlung`, `Frist`, `Plan`, `Tag`, `Amt`, `Zeit`, `Ende`), is left out, and "when
  in doubt, leave a word out".
- **The second pass** (`index/trigram.py`). `eligible()` is false for a stop word, so it never reaches
  the trigram `MATCH`. A skipped word is treated as a short word is: it still has to hold as a word,
  by the word table, in the same passage (`others()` was not changed). `der Vertrag` therefore still
  needs the word "der" in the passage, and finds the same 15 units as before. New `stopped(query)`
  returns the bare words long enough for the second pass that were skipped as stop words (as built,
  once per occurrence; each folded word once since the follow-up), and `asks(query)` says whether
  the query holds such a bare word at all, stop word or not.
- **The note** (`index/query.py`). When `stopped()` is not empty, FTS5 exists, the trigram table
  exists and the query is not records-only, one note: "Not searched inside longer words, as common
  function words: der, und (each still has to hold as a word)." It is in the JSON notes too. It is
  not said where there is no trigram table (the no-tokenizer note covers that), on the records-only
  path (no passage is searched there), nor for a stop word under three folded characters, which
  never had a second pass.
- **The help** (`cli.py`). The `--text` help says common function words such as der, und, the get no
  second pass. Checked by the verify agent in the rendered `--help`.
- **Tests** (`tests/test_query_inside_words.py`): 8 new test functions, 13 cases. The builder saw six
  fail on the old code (`der` finds the word but not the inside of other words; `und` does not find
  "Kündigungsfrist"; case and diacritics of a stop word, for `für`, `FÜR`, `über`, `ÜBER`; the note
  names the stop words once; no stop word reaches the trigram `MATCH`; the list is hand-written
  function words only). The others guard behaviour that must not change (`Zahlung` and `frist` still
  find compounds, `der Vertrag` still needs the word) and passed first. The `DER` and `Der` cases pass
  vacuously on the old code. The list test also checks that entries are lower case, fold-stable and at
  least 2 characters, a deny-list of content words, and the size. `make test` ended
  `5310 passed, 31 skipped, 4 xfailed in 138.93s`, exit 0, the builder's run alone with the exit status
  checked (the reviewer's own run: the same counts in 171.63 s). After the review follow-up the fix
  agent's run ended `5315 passed, 31 skipped, 4 xfailed in 123.34s`, exit 0; the docs pass ran only
  `tests/test_bugs_tally.py`.

## What the review found

Three checks ran on the uncommitted change as first built: a noise measurement on the gate archive
(a verify agent; findings STOP-F1 to F4), an engine extensibility check (ENGINE-F1 to F3) and an
adversarial review of the code and its output (REVIEW-F1 to F7). A fix agent then answered them,
each fix test-first where the finding was a defect. The figures and reproductions are the three
checks' own, from probes in a scratchpad (`review-stop/`, `measure-stop/`), not in the repository;
the docs pass read the code after the fixes for each claim below and ran no probe, only
`tests/test_bugs_tally.py`. The fix agent's account of the tests it saw fail is its own. The
figures under "Before and after" and below are of the **first list** (259 and 129 forms): nothing was
re-measured after the list changed.

### The noise measurement (verify agent)

- **STOP-F1. `das`, `dass` and `mal` were missing.** Low. `das` is the 5th most frequent token of
  the gate archive (10,350), and the docstring said articles belong in the list. None of the three
  had inside hits on the gate archive, so the measured noise did not change, but on real mail `das`
  would have reached the second pass. Reproduced: `is_stop_word` returned False for all three.
  **Fixed:** added `das`, `dass`, `daß` (which folds to the same entry as `dass`) and `mal`; the
  test asserts `das` and `dass` are in.
- **STOP-F2. Five function words still gave unrelated inside hits:** `eben` (5,438 passages, in
  "unterschriebene", "nebenkostenabrechnung", "geschrieben"), `laut` (2,457, in "erläutert"),
  `statt` (2), `halt` (1), `pro` (1). Low. Reproduced with the agent's `noise2.py` on the new
  tree. **Fixed for `eben`, `halt`, `pro`, `statt`** (added). **Left alone: `laut`**: it is also a
  noun in compounds (Wortlaut), and the owner decides; the test's deny-list now holds it. `statt`
  was flagged by the verify agent as content-like too (a part of "stattfinden") and was added all
  the same, by the fix agent's reading of the rule; the owner may reverse that.
- **STOP-F3. `fuer` and `ueber` are not caught.** Info. `match_fold` does not map `ue` to `u`.
  Disclosed by the builder; on the gate archive `fuer` occurs 7 times and `ueber` 3, with no inside
  hits. **Left alone**: the fold is not changed here.
- **STOP-F4. Content-word noise the list cannot address:** `ende` (2,556), `amt` (1), `tag`
  (2,224), unchanged by the change, as intended. **Left alone**, for a dictionary that is not
  queued.

**The verify agent's figures** (its runs, on the first list; the table is under "Before and
after"): no function word of the 58 measured still gave an inside list; the inside lists of the 15
stop words with hits went from 15,363 passages to 0; no content word lost a hit and the 40 most
frequent words kept identical first-list, inside-list and unit counts; the 20 standard queries
unchanged in time within run-to-run noise, queries on a stop word up to about 8 times faster; index
build 27.9 s before, 28.7 s after.

### The extensibility check (verify agent)

- **ENGINE-F1. `diag` was hard-coded for whisper.cpp.** Medium. `diag/machine.py` probed
  `whisper-cli` and its version in an `if extraction.asr_engine == "whisper.cpp"` branch, and the
  `Transcriber` contract had no hook for such facts, so a second engine showed only its name, ffmpeg
  and the model. Reproduced by registering a 10-line `probe.asr` engine on a synthetic archive and
  printing `speech_facts`. **Fixed:** `Transcriber.facts(settings, which, run)` returns
  (label, value) pairs, none by default; whisper.cpp's program and version facts moved into
  `whisper_cpp.py`; `diag` asks `engine_for(settings)` for its facts and names no engine (an unknown
  engine yields no engine facts). The output is unchanged: same labels, version number only,
  `unknown` on a failure. The 5 s time-out stays diag's, set by wrapping `state.runner`, because an
  engine's `run` takes only an argv. A test registers a second fake engine and unregisters it in a
  `finally`; the existing diag tests pass unchanged.
- **ENGINE-F2. Shared post-processing assumes Whisper's shape.** Low. `convert/audio.py` prints the
  no-VAD notice, which names `extraction.asr_vad_model`, whenever the record says no VAD, even for
  an engine without that setting; the Whisper phantom list is applied to every engine, and its
  fixed reason `ONLY_PHANTOMS` says "phrases Whisper produces", which is stored in rows. Neither
  stopped the probe engine: its row and text came out correct. **Left alone** (the owner decides
  whether a second engine is ever wanted); the feature page says what remains.
- **ENGINE-F3. `whisper_cpp._version` stored the whole `--version` line** as `engine_version` in
  every transcript's `.sidecars.json` row, where `diag` keeps only the number because the line can
  carry a build path or a user name. Low, a side finding. Reproduced with the line
  `whisper.cpp version: 1.7.5 (built from /opt/builds/alice-private/whisper.cpp)`, which came back
  whole. **Fixed:** the row stores the number only, or `unknown` when the output does not say or the
  command fails, and `""` when there is no binary, as before. Nothing compares `engine_version`
  (`driver._made_otherwise` reads `engine`, `model` and `model_sha256`), so no transcript is re-made
  or flagged; a row written earlier keeps its whole line. The pattern (`VERSION_NUMBER`,
  `version_number()`) is defined once, in `whisper_cpp.py`, and used by both the facts and the row.

**The verify agent's figure:** with one `register()` call a second local engine went through
convert, the `.sidecars.json` row (`"engine": "probe.asr"`), `index`, `query --text` (found, "from a
transcript") and `report`, with no change to convert, index or query. The probe is not in the
repository.

### The adversarial review

- **REVIEW-F1. Without the trigram table the query no longer said how it searched.** Medium.
  `TextMatch.wants_trigram` had come to mean "has a word that is not a stop word", so a `--text` of
  only stop words lost HEAD's "No trigram tokenizer" note on an index built without the table.
  Reproduced on a mini archive built with `has_trigram` patched to False: 10 of 14 specs differed
  from HEAD (`waren`, `würde`, `soll`, `wohl`, `down`, `over`, `will`, `der`, `der der`, `der`
  with `--said-by`). **Fixed:** `wants_trigram` again means "has a bare word of three folded
  characters" (`trigram.asks()`); `inside_passages()` separately requires a word that is not a
  stop word. The test (seen failing) asserts the old note for a text of only stop words; a first
  version of it matched the stop note's substring and was corrected.
- **REVIEW-F2. The list held words a reader would type to find a compound.** Medium. Against the
  docstring's own "when in doubt, leave a word out": `waren` (Backwaren), `wohl` (Kindeswohl),
  `soll` (Sollzinsen), `würde` (Menschenwürde, folded to `wurde`), `haben` (Guthaben), `over`
  (handover), `down` (shutdown), `out`, `will`, `fast` (breakfast), `man`, `bin`, `hat`, `most`,
  `same`, `all`; and because entries compare folded, `für` also stops `fur`. Reproduced on a mini
  archive: `waren`, `würde`, `wohl`, `down`, `over` each found their compound at HEAD and not on the
  tree. No duplicates and no fold collisions were found in the list (259 and 129 entries, 381 after
  folding, 7 shared, 32 entries under three characters and inert). **Fixed in part:** `waren`,
  `wohl` and `soll` were removed and the membership rule written into the docstring, with the
  price of the fold. The rest were **kept on purpose**, as function words whose compounds a reader
  rarely types for: `war`, `hat`, `haben`, `over`, `down`, `out`, `will`, `fast`, `man`, `bin`,
  `most`, `same`, `all`, `würde`. So "Shutdown", "Handover", "Menschenwürde" and "Guthaben" are
  still not found by their parts; the owner may want to judge those entries.
- **REVIEW-F3. High-frequency function words were missing**: `das`, `dass`, `schon`, `jetzt`,
  `wegen`, `trotz`, `obwohl`, `worden`, `mal`, `eben`, `erst`, `gar`, `ganz`, `selbst`, `bereits`,
  `denen`, `möchte`, `konnten`; in English `must`, `may`, `might`, `us`, `yet`, `via`, `within`,
  `without`, `among`. Low. Reproduced: `is_stop_word` returned False for each, and `die das` sent
  `"das"` to the trigram `MATCH`. **Fixed:** all added (with `halt`, `pro`, `statt` from STOP-F2).
- **REVIEW-F4. A repeated word was named once per occurrence in the note** (`der der` gave
  "der, der", `Der DER der` gave "Der, DER, der"). Low. **Fixed:** `stopped()` is folded-unique, in
  the first-typed spelling and query order; the test names each word once in that spelling and
  order, not only one note.
- **REVIEW-F5. The stop note was added on the records-only path**, beside the note that passages
  were not searched (`--text der --kind request --said-by Anna`). Low. **Fixed:** skipped there, as
  the trigram note is. Test seen failing.
- **REVIEW-F6. The record described a world the code no longer is.** Medium, against the hard rule
  in `CLAUDE.md`. `README.md` still said "`der` also finds 'fordert'", `docs/DECISIONS.md` called
  the stop list open, wave 133's log entry listed it as open, and the builder had added only one
  bullet to wave 133. **Fixed by this pass** (the docs pass read each page): `README.md`;
  `docs/DECISIONS.md`; `docs/waves/README.md`, whose wave 133 entry now points to this wave; the
  feature 42 page; `.claude/skills/develop/reference.md`. Wave 133's own body stays as written (it
  is history) with its one added bullet.
- **REVIEW-F7. Weak guards.** Nit. The `DER` and `Der` cases passed vacuously on HEAD, and the
  test's deny-list did not hold the ambiguous entries; two new ruff SIM905 warnings were in
  `stop_words.py`. **Fixed:** the fixture holds "fordert", so both cases fail on the old code (the
  fix agent ran the test file against `git archive 99da537` source: 12 failed, including both); the
  deny-list holds `waren`, `wohl`, `soll`, `laut`; the SIM905 warnings are gone (the word text is
  split where it is used). `query.py`'s import-order warning (I001) existed at HEAD and is not
  touched.

**The reviewer's figures** (its runs, on the first list, SQLite 3.53.1):

- 30 query specs on a copy of the gate archive (stop words only, mixed, and each of `--said-by`,
  `--said-to`, `--said-since` and `--said-until`, alone and combined) with the second pass disabled
  in the baseline arm: identical field for field in JSON, notes and text, except the added stop
  note.
- 3,000 mixed queries on each of the tokenizer path and the Python-fold path, over 400 generated
  passages, against a Python reference of both passes: 0 false positives and 0 false negatives, on
  both paths and both passes, and no passage in the second pass where a stop word did not hold as a
  whole word. **Positive control:** the same check on HEAD failed with 11,892 false positives and
  2,170 stop words sent to `MATCH`, so the check can fail.
- 58 trigram `MATCH` parameters traced on the gate connection; none held a stop word.
- Gate counts: `der` 3,547 to 1,837 units (inside 2,726 to 0), `und` 1,780 to 3, "und frist" 1,771
  to 1, "Straße und" 412 to 0; `frist`, `plan`, `tag`, `kosten` and `Zahlung` unchanged.
- The path without FTS5 is identical to HEAD over 14 specs; the path without the trigram table was
  not (REVIEW-F1, fixed).

### Left alone from the review

`ENGINE-F2`, `STOP-F3` (`fuer`, `ueber`), `STOP-F4` (`ende`, `amt`, `tag`) and `laut`, for the
reasons above; and the 14 entries of REVIEW-F2 kept on purpose.

### The fixes were re-checked

A further verify agent re-ran the reproductions against the fixed tree; the figures are its own
runs. REVIEW-F1, F3, F4, F5, F7, STOP-F1, STOP-F2, ENGINE-F1 and ENGINE-F3 no longer reproduce.
The no-trigram and no-FTS5 paths are byte-identical to `99da537` over 24 query specs each; the
first pass is identical on the gate archive in 39 specs but for the added note; none of 92 traced
trigram `MATCH` strings holds a stop word. On the gate archive `eben` went from 5,438 inside
passages to 0, `halt`, `pro` and `statt` to 0, and every word that is not a stop word (`frist`,
`plan`, `kosten`, `verwaltung`, `rechnung`, `tag`, `ende`, `laut` and ten more) gives output
byte-identical to `99da537`. The suite ran `5315 passed, 31 skipped, 4 xfailed`, exit 0, for that
agent and again for the main session.

It judged **REVIEW-F2 only partly closed**, and that stands as a known price: `würde`, `haben`,
`war`, `down`, `over`, `out` and `fast` are still stop words, so `--text würde` no longer lists
"Menschenwürde" as an inside hit, nor `down` "Shutdown", nor `over` "Handover" (reproduced on a
small archive: inside 1 before, 0 now, with the stop note). They were kept because each is far
more often a function word than a search for the compound, and the compound is still found by
typing it. No test guards that choice; the owner may strike any of them. It also noted that the
version pattern stores `unknown` for a git-describe form such as `v1.8.0-12-gabc` (unchanged from
before), and that `diag` prints an engine's `facts()` values unfiltered apart from `redact()`.

## Before and after

The verify agent's runs on the gate archive: 10,251 units, 33,283 passages, SQLite 3.53.1, Python
3.13.18, a fresh copy of the archive per arm. Before is `99da537` in a detached worktree, after is the
working tree, each with its own index (`INDEX_VERSION` 17 in both); every script printed which package
it loaded. These are the verify agent's figures, of the first list (before the review follow-up), not
re-run by the docs pass or after the list changed. Counts are passages from
the engine's own search; the longer words are tokens of the engine's inside passages, not an
independent scan.

| word | first list | inside list | units | the unrelated longer words (before) |
|---|---|---|---|---|
| `der` | 2,577 to 2,577 | 2,726 to 0 | 3,547 to 1,837 | geänderten 1,660, fordert 1,546, header, sonderfaellen, widerspruchsfrist |
| `und` | 3 to 3 | 2,516 to 0 | 1,780 to 3 | Kündigungsfrist 2,508, freundlichen, refunded |
| `ich` | 5,562 to 5,562 | 1,130 to 0 | 4,468 to 3,338 | nachrichten 1,112, freundlichen, nachricht, absichtlich and 8 more |
| `aus` | 2 to 2 | 2,888 to 0 | 2,052 to 3 | hausverwaltung 2,887, betriebsausflug |
| `ist` | 12 to 12 | 2,510 to 0 | 1,784 to 12 | Kündigungsfrist, widerspruchsfrist, fristverlaengerung |
| `and` | 1 to 1 | 2,428 to 0 | 1,737 to 1 | geänderten 2,423 and 5 more |
| `auf` | 4 to 4 | 1,112 to 0 | 1,116 to 4 | drauf |
| `den` | 4,228 to 4,228 | 4 to 0 | 6,595 to 6,595 | identisch, einverstanden, senden, schadens |
| `ein` | 11 to 11 | 7 to 0 | 19 to 12 | keinen, vereinbarung, dateinamen, bereinigung, kein |
| `bei` | 2 to 2 | 6 to 0 | 8 to 2 | anbei, ueberarbeitete, ueberarbeitung |
| `wer` | 1,113 to 1,113 | 3 to 0 | 1,116 to 1,113 | messwerte, holzwerkstatt, handwerker |
| `sich`, `eine`, `von`, `nach` | 0 to 3,344 | 1 to 3 each, to 0 | | absichtlich, versicherung, keinen, davon, textnachricht |

- The inside lists of the 15 stop words that had any hit shrank from 15,363 passages to 0. Their
  first lists are unchanged. Five of the 28 words of the wave 133 table were never recorded there, so
  the verify agent measured `wie`, `aus`, `bei`, `dem`, `vom` in their place.
- 58 function words measured: none still gives an inside list after the change among the words in the
  list. Of the 58, `das`, `mal` and `dass` were function words that were **not** in the first list
  (all three had no inside hits on this archive, so the figures do not change; they were added
  afterwards); `frau`, `herr` and `uhr`
  are content words.
- No content word lost a hit. All 15 content words measured and the 40 most frequent words of the
  passage text have identical first-list, inside-list and unit counts before and after
  (`frist` 1 first, 2,509 inside; `plan` 2 and 2,423; `kosten` 0 and 2,533; `verwaltung` 0 and 2,888;
  `rechnung` 2,474 and 1,741; `erinnerung`, `abrechnung`, `tag`, `ende`, `amt` likewise). 10 of the 40
  most frequent words are stop words; `am` and `in` are under three characters and never had a second
  pass.
- Query time on the 20 standard queries of wave 133 is unchanged within the spread between runs
  (median of medians 192.2 and 194.4 ms before, 196.8 and 186.8 ms after, two rounds). Queries on a
  stop word are faster, because the second pass is skipped: `und` 180 to 21 ms, `aus` 200 to 25 ms,
  `and` 182 to 24 ms, `der` 306 to 185 ms (its first list is long); `ich` stays at about 300 ms. In one
  process, on a generated archive, not through the command line.
- Index build 27.9 s before, 28.7 s after, within the spread; no schema or indexed text changed.
- The note prints as expected in the CLI, checked by the verify agent on one query.
- The archive is generated from templates (8,838 distinct texts), so passage counts are inflated by
  repetition; the number of distinct longer words is the more reliable measure.
- **The owner's example is not shown on the gate archive**: it holds no "Mietzahlung"-type compound,
  so `zahlung` has an inside list of 0 in both arms. The builder's tests cover `Zahlung` finding
  "Mietzahlung"; the docs pass and the verify agent did not run them.

## What it deliberately left alone

- **The first pass.** A stop word is still found as a word, with its prefixes, as before: `der` finds
  `der` has 2,577 first-list passages before and after. Only the search inside longer words is skipped.
  A stop word in a query still has to hold as a word, never dropped.
- **Diacritics folded inside words.** The tokenizer still removes accents inside a word, so a word
  not in the list is still matched against accent-folded text inside others (wave 133's
  MEASURE-F1). The list removed the common case (`und` in "Kündigungsfrist") by
  naming the word, not by changing the fold.
- **A German compound dictionary (decision 2, option c).** Not built. The residue the verify agent
  measured among **content** words, which a list of function words cannot touch, and which a
  dictionary that splits compounds into parts might:
  - `ende`: 2,556 unrelated inside passages (übersendet 2,553, senden, unverändert), more than its
    first list of 1,112;
  - `tag`: 2,224 ("Freitag", a real compound but rarely what a search for `tag` means);
  - `amt`: 1 ("gesamten");
  - `laut`: 2,457 in "erläutert" (both a preposition and an adjective).
  Compounds such as `kosten`, `rechnung`, `frist` and `plan` give the hits the feature exists for.
  The owner can judge from these figures whether the residue is worth a dictionary; none is queued.
- **A complete list, and `laut`.** The list is not complete and was never meant to be: a missing
  function word costs a few unrelated hits. As first built it lacked `das`, `dass`, `mal` and four
  that gave unrelated inside hits (`eben`, `statt`, `halt`, `pro`); those were added in the review
  follow-up. `laut` (2,457 passages in "erläutert") is left out, as a preposition that is also a
  noun in compounds; the owner decides. The entries `man`, `war`, `will` and others kept on purpose
  are listed under "What the review found" (REVIEW-F2). Nobody reviewed all 408 entries for what
  they would hide; the verify agent looked only through the 98 words it measured.
- **Transliterated spellings.** `fuer` and `ueber` are not caught, because `match_fold` does not map
  `ue` to `u`, and that fold was not invented here (`ue ↔ ü` equivalence stays out, as the feature
  page says). On the gate archive `fuer` occurs 7 times and `ueber` 3 times, with no inside hits.
- **No configuration key.** The list is code, not a setting. An operator cannot add or remove an
  entry without editing `index/stop_words.py`.
- **No `INDEX_VERSION` change.** The list acts at query time only: no table, schema or indexed text
  changed, and an index built at version 17 is valid as it is. **No step for an existing archive**, so
  [`UPDATING_ARCHIVE.md`](../../UPDATING_ARCHIVE.md) gets no new section (its wave 133 section says
  that `der` is noisy; that sentence is corrected there).
- **A minimum length for the second pass** (the second option of wave 133). Not built; the owner
  chose the list.
- **`src/email_to_disk/prompts/`.** Untouched.
- **Module 9.** No second engine was built. The decision and what the extensibility check found are
  on the feature page; the diag seam it found was closed here, the `audio.py` one (ENGINE-F2) not.

## What was not checked

From the three checks' own "not checked" accounts:

- A real or large archive: every figure is of the generated gate archive (template-repeated, 8,838
  distinct texts) or of generated mini archives; the reviewer was not allowed to query a real one.
  Timing ran in one process, not through the command line.
- No Mietzahlung-type compound exists in the gate archive, so the owner's example is shown by the
  builder's test only, not by the measurement.
- An older SQLite (before 3.45) and one without FTS5 or the trigram tokenizer: simulated by patching
  `accepts_remove_diacritics`, by dropping the FTS tables and by `has_trigram`; no real one ran. The
  fuzz reference tokenises with `match_fold`, not `unicode61`, so compatibility forms (ligatures,
  full-width letters) are approximated, from a vocabulary of about 110 forms.
- The list entry by entry: only the 98 words measured, and the entries the reviewer named. No hits
  inside longer words were measured for the words missing from the first list, because the gate
  archive has no compounds holding them.
- A real `whisper-cli --version` output (only fakes), a real second engine, the `serve` and
  workshop paths for `UnknownEngine`, and a ZIP of audio under a second engine.
- The wave 133 table never recorded 5 of its 28 words; `wie`, `aus`, `bei`, `dem`, `vom` were
  measured in their place.

From this pass:

- **No re-measurement after the follow-up**: the noise and fuzz figures are of the first list, and
  nobody re-ran them on the 408-entry list or on the changed `stopped()`, `asks()` and `facts()`.
- `make test` was not re-run by the docs pass; the `5315 passed` figure is the fix agent's. The
  tests said to have failed before the fix were not re-run to see them fail.
- `ruff` is reported clean on `stop_words.py` and on `diag/machine.py` apart from existing `UP037`
  warnings in `whisper_cpp.py`; it was not run on `trigram.py` or `query.py`, and not by the docs
  pass.
- The note wording and `--help` text were seen by the verify agent on one query and one rendering
  each, before the follow-up.
