# A word list can say a compound part and a coincidence apart

Wave 137: module 1 of [feature 43](../features/43-a-word-list-tells-a-compound-part-from-a-coincidence.md),
built under the page's recommendations for decisions 8, 9 and 11, which **the owner has not decided**.
Closes, for a query run with a word list, the noise [wave 134](134-a-common-word-no-longer-searches-inside-other-words.md)
left among content words (finding STOP-F4). Part of the development log split described in
[`docs/waves/README.md`](README.md).
Numbered 133 on its branch `feature-42-audio-converter`; renumbered when it was merged after main's waves 121–124 (23 November).

---

## What was true before

`query --text` lists a word found inside a longer one apart, "inside a longer word", but by letters
alone: `ende` found "übersendet" as readily as `frist` found "Kündigungsfrist". Wave 134's stop list
removed the function words and left content words alone on purpose, because a wrong entry hides a
compound; the gate archive's residue was `ende` (2,556 passages), `laut` (2,457), `tag` (2,224) and
`amt` (1), by the feature page's account. The trigram table holds letters, not morphemes, so no
change to the index could tell the two apart. A list of words can, in one direction only: it can
explain a word as a compound, never prove a coincidence.

## The three decisions this was built under

The owner approved the feature ("Ja, als Feature 43") and has answered none of its eleven decisions.
Module 1 depends on decision 11 only, but its design also had to take a side on 8 and 9. Each side
is the page's own recommendation, each is reversible, and **none is decided**:

- **8, Freitag.** Built as recommended: it stays a compound part of `tag`. There is no list of fixed
  words that moves it to letters-only. Reversing it means a fixed-word list in `compound.py`.
- **9, the letters-only list.** Built as recommended: counted and the words named, not listed in
  full; `--letters-only` lists the passages. Reversing it means listing them by default.
- **11, the word-list file.** Built as recommended: the owner supplies a path (`search.word_list`),
  nothing is bundled, nothing is fetched, a value containing `://` is refused. Reversing it is a
  different page of the feature (a bundled or downloaded list).

## What the review found

The module was built once and then reviewed and fixed twice, each time by an independent agent who
did not write the code, and then checked a third time. The principle the fixes were made under: a
passage labelled "letters only" is still found, counted and named, so a wrong refusal is the cheaper
error; but where the form of a word cannot decide, the rule refuses; and a compound a reader plainly
means (Lieferplan for `plan`) must be a part. The third round was announced as the last rule round:
what remains is recorded as a limit below, not fixed.

All figures are against the real OpenThesaurus file (95,022 words after the reader's filter, fetched
by the reviewers, never kept in the repository), the gate archive (`.bench/gate/archive`, template
generated), and three fixtures of hand-labelled generic German pairs, none from mail. **Every fixture
is one agent's labelling, not adjudicated by a second person**, and the three agents knew, in part,
the rule they were testing; the fixed-state figures below are the third reviewer's, and where the
builder's figures differed the reviewer's are the ones given (they did not differ except as noted at
the end of this section).

### Round 1: the first build, ten findings (F1 to F10)

Measured on the first build, before any fix: 360 pairs, precision 0.786 and recall 0.750 (TP 165,
FP 45, FN 55, TN 95) against the page's 0.95 and 0.90.

| # | What was measured | What was done |
|---|---|---|
| F1 | `plan` held 0 of 2,423 passages as a part: Lieferplan was letters-only because `liefer` (liefern) is no list word and no stem was read off a verb; the page allows 3 lost. `rechnung` lost all 1,741 Nebenkostenabrechnung passages because `ab` is under the four-letter minimum. 14 of 21 verb-stem compounds in the fixture were missed (Fahrrad, Wohnzimmer, Trinkgeld, Heizkosten, Lieferfrist). | A head piece may be a verb stem (a list verb without `en`, or `n` after `er`/`el`, stem of four letters or more, refused when stem plus `e` is itself a list word, so Suppe's plural `suppen` gives no stem). The closed set of separable prefixes (`ab an auf aus bei ein mit nach vor zu`) may stand directly before the typed word. Both kept because the fixture supports them; the prefix rule was narrowed in round 2 (V1). |
| F2 | 45 false parts: suffix look-alikes (thematisch, sichtbar, ernsthaft, arbeitslos, Freundschaft; 1 of 29 right), participles in -ende (Reisende, Wartende, Laufende; 2 of 10 right), a dropped-e cover (Support as supp(e)+ort, Rapport; and `support` was confirmed for `ort` on the gate archive), full covers (Plantage, Banknote, Fassade, Blockade, Kamerad). On the 260 ordinary pairs alone 0.988 and 0.952. | Four refusals, by rule and not by a growing word list: a present participle is no part of `ende`; the suffixes `bar haft los sam schaft tum ling ade` are no part when they close the word (no rule tells Milchbar from sichtbar, so both are refused); `tisch` closing a word whose left part ends in `a`; and a typed word of three letters or fewer, closed only by an ending, in a word the list itself holds (Plantage, Banknote). A dropped-e stem is refused when it ends in a doubled consonant. `DENIED` is still the same five words. The guard "all pieces short and the whole word a list word" was not used: it also refuses Haustür and Freitag, which no form tells apart. |
| F3 | Every three-letter first piece was refused: 0 of 25 (Rathaus, Ostsee, Tatort, Neubau, Bargeld, Notarzt, Alltag, Mittag, Uhrzeit); ae/ue spellings 0 of 8 (Kuendigungsfrist, Buerostuhl). OpenThesaurus also lacks common heads (`nacht`, `nord`, `finanz`, `tanz`), so Nachttisch, Nordsee and Finanzamt were missed. | A three-letter head piece is accepted when it is a whole list word and not a stop word (`index/stop_words.py`, so never *der* or *mit*); a three-letter whole word may also close a chain (Fristlos). `ae oe ue` are read as the folded umlaut in the pieces, only for a word the list does not explain as written; the typed word is left alone, so Feuer is safe. A word the list lacks stays letters-only. |
| F4 | `load()` never checked for a regular file: a fifo blocked the query until `timeout` killed it at 60 s, `/dev/zero` was read until the kernel killed the process (exit 137), a 50 MB file cost 4.1 s and 262 MB on every cold query, and a random binary file was accepted as a usable list of one word. | `load` stats first: a path that is not a regular file is a note and is never opened; a file over the size cap is a note and is not read; a file with a NUL byte is "not text"; a file with no usable word is "holds no usable word". The cap and the decoding were changed again in round 2 (V4, V5). |
| F5 | Cold, one process per query, a list with inside hits added a median 0.345 s (0.278 to 0.374 s over six words, 7 runs each) against the page's 0.3 s: the list load, 0.33 s, is paid every time. In one process the added time was 0.7 ms median, 52 ms worst. | `parse` rewritten with C-level string methods, giving the same 95,022 words as the old one (compared as sets). No cache file and no index change. The cold bound is still **not met** (see the measured state below). |
| F6 | The residue moved rather than disappeared: units matched only by letters-only passages stayed in `matched_units` and were shown with no passage line. `laut`: 25 of 25 shown units bare, 11 with no record either; `plan` 25 of 25 (14 with nothing); `send` 25 of 25; `ung` 25 of 25; `ende` 15 of 25 (8 with nothing). At HEAD every shown unit had a passage. | A unit that matched only by letters stays matched (the unit counts do not move) but is never bare: its listing says "found only inside a longer word, by letters: Etage", naming up to five words as written. JSON carries `found_only_by_letters` per unit, only where a list sorted. "Only" means: no first-pass passage, no part, and no record or subject/gist match. |
| F7 | The letters-only "and N more word(s)" was capped at 1,000 considered words without saying so: 6,000 distinct coincidence words holding `ende` printed "990 more" for a true 5,990. | The text says "and at least N more word(s)" when capped; JSON adds `inside_by_letters_only_more_words_capped`. |
| F8 | `_before` and `_last` were recursive without memoization: a 96-letter ambiguous token took 0.97 s in one `is_part` call, growing about fourfold per ten letters; a tiny-lexicon case grew about sevenfold per eight. | The split is memoized per call, so its time is polynomial. A word over `MAXIMUM_WORD` (120 letters) is never confirmed. Tests: a 100-letter ambiguous token under a 3 s bound, and a 5,000-letter token that must not crash. |
| F9 | The workshop never passed the setting, so it said "No word list is set" where one was configured (a false sentence). `NO_VOCABULARY` blamed "no fts5vocab" for any SQLite error. The notes printed the setting raw rather than through `shown_path`. | The workshop passes `settings.search.word_list` (a local file only; a path in a request body or a saved question is ignored), so the note is true. `vocabulary` raises `VocabularyError` carrying SQLite's own message and the note names it. List notes print the path through `archive.display.shown_path` where an archive root exists. `WordList.note` is built from a `reason` field, with `note_for(shown)`. |
| F10 | Two before-figures on the feature page were wrong: `zahlung` has 0 inside passages on the gate archive (Zahlungserinnerung is a first-list prefix hit; the 2,444 belongs to `erinnerung`), and `plan` is 2,423 inside, not 2,425. The prototype's three "missed" passages (Fristverlaengerung, Planungsbuero) are first-list prefix hits, not inside hits. | Corrected on the feature page as a dated note under the original text. The proposal was not rewritten. |

### Round 2: a held-out fixture on the fixed build (V1 to V8)

The second reviewer wrote a **held-out fixture** (`heldout.tsv`, 353 pairs, written before opening the
fixed code, the pairs it shared with the first fixture removed; 51 of the pairs deliberately probe the
rule). Every number the builder gave reproduced, as did the suite and byte-identity (315 queries); the
exception was how well the rule generalised. On the fixture the builder had tuned against (`pairs.tsv`,
358 distinct pairs) the fixed build measured 0.976 precision and 0.936 recall; on the held-out one 0.867
and 0.900. Eight findings:

| # | What was measured | What was done |
|---|---|---|
| V1 | 32 false parts on the held-out fixture. The largest source was the prefix rule: a bare prefix explained Aufwand, Einwand, Vorwand / wand, Beispiel / spiel, Vorrat / rat, Vormund / mund, Abort / ort, Anzug, Auszug, Vorzug / zug, Feierabende / ende; and a prefix after a three-letter head explained gigantisch and semantisch (gig+an+tisch). | **Decision A.** A closed-class prefix directly before the typed word counts only when the typed word has at least six letters (`PREFIX_MINIMUM`); a prefix may not follow a three-letter head piece (it may follow another prefix, nothing, or a chain whose last head piece has four letters or more). Gone: Aufwand, Einwand, Beispiel, Vorrat, Anzug, Abort, Abende, Vormund, gig+an+tisch. Kept: Abrechnung, Einzahlung. Real compounds lost with it: Ausland, Vorname, Zuname, Vorstadt, Aufpreis, Ausgang, Eingang, Beileid, Anbau, Ausbau, Vortag, Mittag, Nachmittag, Vormittag, whose typed words have three to five letters; they are letters-only now. |
| V2 | Rare three-letter list words as heads (Sektor, Pastor, Karton, Kapelle, Tabelle, Gazelle, Tausende, Transport), a dropped-e stem (Plankton from `plank`), and a linking `s` read as the start of the next piece (Arbeitsamt, Gesundheitsamt / samt; Lohnsteuer, Mehrwertsteuer / teuer; Ortsteil, Landesteil / steil). The two guards the reviewer measured cost more recall than they gained. | **Decision B**, a refusal when the word has a competing full cover in which the typed occurrence is not a piece of its own, was **built as a scratch patch, measured, and not shipped** (table below). The rest is a limit. |
| V3 | Under-acceptance the builder had not reported: the participle rule refuses Schulende (schulen) and Schichtende; `tisch` after `a` refuses Sofatisch; the suffix refusal costs Cocktailbar, Weinbar, Strandbar, Untersuchungshaft, Einzelhaft, Lottolos, Freilos (0 of 8 right in the suffix-trap class). | Not changed. Recorded as limits. |
| V4 | The parse rewrite (F5) split lines on `\n` only, where the old one used `splitlines()`: a list with CR-only line ends gave 0 words ("holds no usable word"); a UTF-8 BOM dropped the first word (before and after the rewrite). | **Decision C.** `parse` strips a leading BOM and reads `\r\n`, `\r` and `\n` as line ends. (U+2028 and NEL are no longer line ends, which the old `splitlines()` took them for; a limit, see N3.) |
| V5 | The 32 MiB cap admitted a 30.6 MB list that took 4.9 s and 984 MB of memory on every cold query; 200 kB of random bytes without a NUL byte were accepted as a one-word list. | **Decision C.** `load` decodes strictly as UTF-8: any other bytes, Latin-1 included, give the note "is not text" and the list is not usable (accepting Latin-1 would read a binary file as a list of noise). The cap `MAXIMUM_BYTES` is **8 MiB** (8,388,608 bytes), twice the OpenThesaurus file; a file of exactly that size loads and one byte more is refused unread. Measured peak memory of `load()` alone, by the re-check: OpenThesaurus (4.08 MB, 95,022 words) 90 MB and 0.31 s; 4 MB of distinct words 152 MB and 0.43 s; 8 MB 282 MB and 0.97 s; exactly at the cap 287 MB and 1.01 s; for comparison with the earlier cap, 16 MB 509 MB and 2.07 s, 30 MB 939 MB and 4.05 s. The distinct-word lists are a worst case. |
| V6 | `test_an_ambiguous_long_token_that_is_a_compound_is_found_quickly` passed on the pre-fix code in 0.05 s, so guarded nothing. The docstring said "Three refusals" and listed four. | **Decision D.** The test is removed and replaced by one that is a real guard: `"ende" + "a"*100 + "x"` must be refused within 3 s (the earlier code did not finish in 60 s on it); the left-side 100-letter guard stays. The docstring says "Four refusals" and states the prefix rule. |
| V7 | F6 raised the in-process cost of a query with inside hits from 0.7 ms to a median 23.9 ms added (118 ms worst); cold CLI median added 0.365 s in one run and 0.305 s in another. | Not changed; measured again in the final state below. |
| V8 | F1, F4, F6, F7, F8 and F9 confirmed by run; byte-identity without a list: 0 unexpected differences in 315 queries. | Nothing to do. |

### Round 3: the final re-check (I1 to I3, N1 to N3)

A third reviewer wrote a third fixture (`third.tsv`, 268 generic pairs, 170 labelled part and 98
coincidence; frozen before reading the earlier reports or the changed code; 71 pairs shared with the
other two removed; 41 of the 268 were written knowing the rule's description from the task and are
reported separately), rebuilt the earlier states by replaying the agents' logged edits, and ran the
whole check again. It found no defect in what decisions A, C and D asked for except the one below, and
confirmed that leaving B out is right. Its verdict: fit to commit once its limits are stated and the
record is updated in the same change.

| # | What was found | What was done |
|---|---|---|
| I1 | Decision A does not hold for `nach`. `nach` is a four-letter list word, so it is accepted as an ordinary head piece and never meets the six-letter gate: Nachteil / teil, Nachsicht / sicht, Nachwort / wort and Nachname / name are accepted. (Nachmittag / tag is refused, but only because of the three-letter `mit`.) Measured fix, never treating the prefixes as head pieces: no change on `pairs.tsv`; loses Nachname on the held-out fixture (0.912 / 0.857 to 0.853 recall); removes the Nachteil false part on the third (0.905 to 0.911 precision): about zero net. | **Not fixed, recorded as a limit.** The rule as the source states it holds for `ab an auf aus bei ein mit zu`; `nach` is read as a word. The fix is one line (do not let `PREFIXES` count as head pieces). |
| I2 | The participle refusal misses compound participles, which are common in administrative mail: Alleinerziehende, Gewerbetreibende, Arbeitsuchende, Hilfesuchende are accepted as compounds of `ende` (allein + erzieh(en) + ende). A variant that also refuses when a suffix of five letters or more of the base (minus `d`) is a list verb in -n flips 0 pairs on the first two fixtures, removes 2 false parts on the third (0.905 to 0.916) and costs no recall; the gate archive's `ende` count is unaffected. | **Not fixed, recorded as a limit with the fix option.** The round was announced as the last. |
| I3 | The record was stale: "32 MiB" in seven places and "replacement" decoding on the wave page. | Corrected in this change (README, this page, feature 43, artifacts). |
| N1 | The builder's report said Landesteil and Ortsteil / steil were not in the held-out error list. They are false parts on the current code. | Recorded as limits (steil). |
| N2 | The builder removed the `competing()` method with a line-numbered `sed -i` on `src/`, against the project's rule to edit with Edit or Write. The result is clean (module imports, no trace left, suite and replay agree); the builder's test edits also went through Bash. | Noted; no code consequence. |
| N3 | "is not text" is inaccurate for a Latin-1 or UTF-16 list, which is text, just not UTF-8; older German lists are often ISO-8859-1 and such a list is refused as a whole. U+2028 and NEL no longer end a line. The BOM in `removeprefix` is an invisible literal. | Recorded as limits; wording and source not changed. |

### Round 4: the main session closed I1, I2 and N3

The "What was done" column above for I1, I2 and N3 describes the state the third reviewer left.
The main session then made the three changes the reviewer had measured as variants, test-first
(six tests in `tests/test_compound_rules.py` and `tests/test_query_word_list.py` failed before the
change and pass after it):

- **I1.** A prefix is never read as a head piece (`_is_head`), so `nach` meets the six-letter gate
  like the other prefixes. Nachteil / teil and Nachwort / wort are refused; Nachzahlung / zahlung
  stays a part. The price: the real compound Nachname / name is letters only.
- **I2.** The participle refusal also applies when the base ends in a list verb of five letters or
  more with another piece before it (`_participle_cut`): Alleinerziehende and Gewerbetreibenden are
  no parts of `ende`.
- **N3.** A file that is not valid UTF-8 gives the note "is not UTF-8 text". A NUL byte still gives
  "is not text".

The main session re-ran the reviewers' `evalpairs.py` on the three fixtures with the OpenThesaurus
file. The results equal what the third reviewer had predicted for these variants:

| fixture | TP | FP | FN | TN | P | R |
|---|---|---|---|---|---|---|
| pairs | 201 | 4 | 19 | 136 | 0.980 | 0.914 |
| held-out | 197 | 19 | 34 | 103 | 0.912 | 0.853 |
| third | 153 | 13 | 17 | 85 | 0.922 | 0.900 |

No second agent checked round 4. The gate-archive table and the byte-identity comparison were not
re-run after it; neither change touches a word of those ten queries' parts by the rule's reading,
but that is argued, not measured. The main session ran `make test` with `pipefail` on the final
tree: 5573 passed, 31 skipped, 4 xfailed, exit code 0.

**Decision B, measured and not shipped.** The rule as decided refused an occurrence when the word has
another full cover of two pieces or more in which the typed occurrence is not a piece of its own
(arbeit+s+amt for samt, lohn+steuer for teuer). The builder measured it and three variants; the
re-check measured the as-decided variant independently and reproduced it:

| fixture | A only (shipped) P / R | A + B as decided P / R | boundary-only variant P / R |
|---|---|---|---|
| pairs (358 to 360) | 0.980 / 0.914 | 0.975 / 0.723 | 0.980 / 0.905 |
| held-out (353) | 0.912 / 0.857 | 0.947 / 0.697 | 0.937 / 0.835 |
| third (268) | 0.905 / 0.900 | 0.903 / 0.765 | not measured by the re-check |

In the real list a whole-word last piece plus an inflection ending always gives a "competing" cover
(kost+en for Kosten, bah+n for Bahn, kaste+n for Kasten), and the list holds `stag`, `nerde` and
`steuer` beside `tag`, `erde` and `teuer`. B as decided refused Geburtstag, Nebenkosten, Autobahn,
Blumenerde, Fahrkarte, Kreditkarte, Reisekosten, Steuererklärung, Deutschland and Kopfschmerzen, and
Arbeitstag has the same shape as Arbeitsamt, so no cover rule separates them. On the third fixture it
removed 2 false parts and cost 23 true ones. The boundary-only variant removed samt and steil false
parts and lost Bordstein, Wirtschaftsminister, Kirchenglocke, Kindergarten and Haltestelle: net about
zero. The shipped code has no competing-cover rule; a test pins the decision (Geburtstag / tag and
Nebenkosten / kosten stay parts; Arbeitsamt / samt is a known false part).

## What the fixed state measures

The third reviewer's figures, with OpenThesaurus. Precision P is true parts over everything accepted;
recall R is true parts over every labelled part. The page's thresholds (0.95 precision, 0.90 recall)
are **the architect's proposal; the owner has not set them**, and this page does not call the module
passed or failed beyond what the numbers say: after round 4 (below) precision is 0.980, 0.912 and 0.922 on the three
fixtures (0.95 met on one), recall 0.914, 0.853 and 0.900 (0.90 met on two). The table shows the state the third reviewer measured, before round 4.

| fixture | state | TP | FP | FN | TN | P | R |
|---|---|---|---|---|---|---|---|
| pairs (358 distinct) | before round 2 | 206 | 5 | 14 | 135 | 0.976 | 0.936 |
| pairs | now | 201 | 4 | 19 | 136 | 0.980 | 0.914 |
| held-out (353) | before round 2 | 208 | 32 | 23 | 90 | 0.867 | 0.900 |
| held-out | now | 198 | 19 | 33 | 103 | 0.912 | 0.857 |
| third (268) | before round 2 | 157 | 18 | 13 | 80 | 0.897 | 0.924 |
| third | now | 153 | 16 | 17 | 82 | 0.905 | 0.900 |
| third, 227 ordinary pairs | now | 152 | 2 | 10 | 63 | 0.987 | 0.938 |
| third, 41 rule-aware pairs | now | 1 | 14 | 7 | 19 | 0.067 | 0.125 |
| all three together | before to now | 571 to 552 | 55 to 39 | 50 to 69 | 305 to 321 | 0.912 to 0.934 | 0.919 to 0.889 |

Round 2 bought precision with recall, on purpose: 16 fewer false parts across the three fixtures and
19 more missed parts. The same shape holds in the rule-aware classes, where the rule is weakest: the
fixtures that were written to probe it are the ones it fails.

Per class now, correct out of n, where it matters. Held-out: prefix 15/26 (25 before round 2),
prefix-cover 11/11 (0), suffix-homograph 28/29 (26), coincidence 52/57, full-cover 3/8, link-cover
0/8, suffix-trap 0/8, verb-stem-short 1/6, participle-trap 1/3, tisch-trap 5/7, short-head 20/23.
Third: prefix 1/5 (5), prefix-cover 2/4 (0), prefix-derivation 0/7, prefix-short 0/2, participle
1/3, link-cover 1/3, coincidence 53/55, plain 80/85; fully correct: derivation 10/10, verb-stem 22/22,
suffix-homograph 12/12, full-cover 3/3, stem-e 4/4 and the link-e, link-er, link-es and plural classes.

**The gate archive** (a fresh copy per arm, 315 queries from the review's list, HEAD 7723232 against
the working tree):

- Without a list: 132 queries have inside hits; each gained exactly one note and nothing else, and
  no new JSON key appeared.
- With OpenThesaurus: all 132 were split, with 0 differences in the first list, the counts or the
  `--passages` cap, and part plus letters-only equal to the old inside total in all 132. None of the
  315 outputs with the list changed from the round before.

| word | inside | part | letters only (named) | units marked / shown |
|---|---|---|---|---|
| ende | 2,556 | 0 | 2,556 (übersendet 2,553, senden 2, unveraendert 1) | 15/25 |
| laut | 2,457 | 0 | 2,457 (erläutert) | 25/25 |
| amt | 1 | 0 | 1 (gesamten) | 1/1 |
| tag | 2,224 | 2,224 | 0 | 0/25 |
| frist | 2,509 | 2,509 | 0 | 0/25 |
| verwaltung | 2,888 | 2,888 | 0 | 0/25 |
| kosten | 2,533 | 2,533 | 0 | 0/25 |
| erinnerung | 2,444 | 2,444 | 0 | 0/25 |
| plan | 2,423 | 2,423 | 0 | 0/25 |
| rechnung | 1,741 | 1,741 | 0 | 0/25 |

**Time.** Cold, one process per query, 6 words, 7 alternating runs: the list adds a median **0.307 s**
(0.243 to 0.406 s); worst single run 1.902 s; the code before round 2 added 0.305 s. A word with no
inside hits adds nothing measurable (noise, -0.117 s). In one process, 56 queries five times each:
queries with inside hits add a median 13.7 ms (worst 44.9 ms, `ung`), queries without 4.7 ms; absolute
median 0.206 s, worst single run 0.623 s (`termin`). **Against the page's proposed 0.3 s bound the
cold time is missed narrowly**: the median is 7 ms over it and the run-to-run noise is about 0.1 s, so
on this machine it is neither reliably within nor clearly outside. The load, not the split, is the
cost.

**Suite**, run alone: `5568 passed, 31 skipped, 4 xfailed`, exit 0 (136.97 s by the re-check, 125.64 s
by the builder). The round's new tests were run against the code before round 2 and fail there (14
failed, 108 passed in the two list test files: eight prefix refusals and six reader tests); the test
that pins decision B passes on both, as a pin should. **Constraints confirmed** by the re-check:
`INDEX_VERSION` 17, no network code in the new modules, no word-list data in the repository (the
untracked files are the three modules, two test files and this page), no domain-specific vocabulary,
`CLAUDE.md` and `.claude/` untouched.

## What changed

- **The setting** (`settings.SearchSettings.word_list`, default empty; `PipelineSettings.search`).
  Read from the `search` section of `config.json`. There is no command-line option and no
  environment variable for it. `run_query` copies it into `QuerySpec.word_list`; a saved question
  and a workshop request never carry a path (`spec_from_payload` does not set it), so a path cannot
  arrive through either. The workshop (`serve/http.py`, `_handle_query_post`) is given the setting by
  `_route` and sets it on the spec after the request is parsed.
- **The reader** (`index/word_list.py`). `load(value)` returns a frozen `WordList` and does not
  raise. It reads the OpenThesaurus text format (`#` comment lines; terms divided by `;`;
  parenthesised tags stripped) or one word per line, which is the same format. `\r\n`, `\r` and `\n`
  end a line and a leading UTF-8 BOM is dropped. A term is kept only if it is a single word made of
  letters, folded as the index folds (`match_fold`) and at least three characters long. A value
  containing `://` is refused before anything is opened. Only a regular file of at most
  `MAXIMUM_BYTES` (8 MiB, twice the OpenThesaurus file) is opened; a path that is not one, a file over
  the cap, a file with a NUL byte or any byte that is not valid UTF-8 ("is not text"; there is no
  Latin-1 fallback), an unreadable or missing file, and a file with no usable word each give a note
  and the list is not usable. The SHA-256 of the file's bytes is its digest; the parse is cached for
  the process on (path, size, modification time). `parse` reads the text in bulk (the F5 change).
- **The split rule** (`index/compound.py`, `is_part`), the full-cover method, all strings folded, in
  its final form:
  1. The typed word must be in the list. The word must hold it (every occurrence is tried), must not
     be it, must be at most 120 letters, and must not be one of `DENIED` (`legende`, `dividende`,
     `spende`, `etage`, `insgesamt`, a hand-written set, unchanged, not extensible from the file).
  2. Left of the typed word is a chain of head pieces, each followed by at most one link from
     `s es n en e er`. The chain may be followed by closed-class prefixes `ab an auf aus bei ein mit
     nach vor zu` directly before the typed word, but **only if the typed word has six letters or
     more**; a prefix may follow another prefix, nothing, or a chain whose last head piece has four
     letters or more, and may not follow a head piece of three letters. A prefix is never read as a
     head piece, so `nach`, a four-letter list word, meets the six-letter gate too (finding I1,
     closed in round 4).
  3. Right of the typed word is nothing, an ending `e en n s es er ern`, or an optional link and then
     a chain whose last piece is a whole list word with an optional ending. That word has four
     letters or more, or three that are no function word; the last piece is never a stem.
  4. A head piece is a list word of four letters or more, or a three-letter list word that is no
     function word. It can also be a stem of four letters or more: a noun without its final `e`,
     unless it ends in a doubled consonant; a verb without `en`/`n`, unless the stem plus `e` is a
     list word.
  5. If the word is not explained as written, left and right are retried with `ae oe ue` read as
     `a o u`; the typed word is never so read.
  6. Four refusals: a present participle is no compound of its ending (Reisende / ende); `bar haft
     los sam schaft tum ling ade` are refused when they close the word; `tisch` closing a word whose
     left part ends in `a` is refused; a typed word of three letters or fewer closed only by an
     ending, in a word the list holds as a headword, is refused (Plantage, Banknote).
  7. No competing-cover refusal (decision B, above). The split is memoized per call.
- **The sorting** (`index/inside_parts.py`, with `index/query.py`). The archive's vocabulary comes
  from a temporary `fts5vocab` over the word table, created and dropped per query, so the index is
  untouched and `INDEX_VERSION` stays 17. If SQLite cannot make it, `VocabularyError` carries
  SQLite's own message. For each typed word, the vocabulary words that hold it inside are classified
  with `is_part`; a passage is a part when, for every such typed word, it holds a word with the typed
  word as a prefix (the first pass's own rule) or a confirmed word. The part clause is
  `inside AND (part)` and the letters-only clause is `inside AND NOT (part)`, so **part plus
  letters-only equals the old inside total by construction**. Confirmed words go into the word-table
  `MATCH` in chunks of 200 OR-ed in SQL.
- **The output**, with a usable list. Text headings "inside a compound, as a part (by the word
  list):" and "inside a longer word, by letters only:"; the summary line reads "N passage(s) + P as
  a compound part + L inside a longer word by letters only"; a follow-on line names the words
  ("Inside longer words by letters only, L passage(s): Legende 2, Dividende 1, …") and says
  `--letters-only` lists them. At most 10 words are named, from at most 1,000 counted, most
  passages first, each in the spelling of one passage that holds it; when more than 1,000 distinct
  words were found the tail reads "and at least N more word(s)". A unit whose only matches are
  letters-only passages carries a line "found only inside a longer word, by letters: …" (at most five
  words, as written). `--passages` caps the first list, the parts and the letters-only passages
  together, in that order. JSON keeps `matched_passages_inside_a_longer_word` as the total and adds
  `…_as_a_part`, `…_by_letters_only`, `inside_by_letters_only_words`,
  `inside_by_letters_only_more_words`, `inside_by_letters_only_more_words_capped`, `word_list` (path
  as shown, digest, word count), `found_only_by_letters` on each unit, and `inside_kind` (`part` or
  `letters_only`) on each second-pass passage; none of these appears where no list sorted.
- **Without a usable list** (none set, missing, not a regular file, too large, not text, no usable
  word, a `://` value, or an index whose vocabulary cannot be read) the answer is today's with one
  note saying why, added only when the second pass found something; the vocabulary note quotes
  SQLite's error, and a list note names the path as `shown_path` shows it. The old heading and
  summary stay and no new JSON key appears. The first list, the matched units and the unit counts
  are not touched by the list in any case.
- **The flag** `query --letters-only` (`QuerySpec.letters_only`, read in `spec_from_args`, not saved
  by `--save`). Without `--text`, or without a usable list, a note says it had nothing to do.
- **Tests.** `tests/test_compound_rules.py` (11 test functions, several parametrized; the split rule,
  the review's classes, the pin for decision B, two timing guards: a 100-letter ambiguous token on the
  left and `"ende" + "a"*100 + "x"` on the right, each under 3 s) and `tests/test_query_word_list.py`
  (53 test functions, with the reader's line ends, BOM, strict UTF-8 and the 8 MiB cap) write their
  own tiny lists to `tmp_path`; `tests/test_settings.py` gains the `search.word_list` row. Existing
  tests were changed to match the new rules (the verb-stem and ue-spelling refusals became
  acceptances, the vocabulary monkeypatch raises, a list with one invalid byte is now "is not text").
  No word list or dictionary data is in the repository.

## What it deliberately left alone

- **Any external lookup, and every change to the local-only rule** (module 6 of the feature):
  no network code, no `--expand`, `CLAUDE.md` and `.claude/memory/` untouched. `query` stays free:
  no model call, no network.
- **The index, and any cache file.** No `INDEX_VERSION` change, no new table; the vocabulary is read
  per query. Moving the list into the index (version 18) stays in reserve; it is the remedy for the
  cold-load time if the owner holds it to the page's 0.3 s.
- **The first list and the stop list.** Prefix noise in the first list is not touched; the stop list
  keeps acting first.
- **Matched units.** A unit found only by letters-only passages stays in `matched_units`, so the unit
  counts are what they were. Its passages are not listed without `--letters-only`, but the unit is no
  longer shown bare (F6). Dropping such units would change the answer's unit counts, which is the
  owner's call.
- **A growing hand list.** `DENIED` is five words and no fix added one; the refusals are rules.
- **The highlighting of the part list**, which still marks the typed letters inside the word, not
  the whole word.
- **A bundled list, a download, and a deny list read from the file.** The file cannot extend `DENIED`.
- **Typed inflected words.** Searching `zahlungen` is not confirmed, because the typed word itself
  must be a list word. Inflected forms are module 5.
- **Synonyms, other forms, cross-language** (modules 4, 5, 7) and the pair fixture as a standing
  instrument (module 2, the verify agent's).
- **A real archive.** No real mailbox was read; the gate archive is template-generated.

### Limits, recorded and not fixed

The third round was the last rule round, so these stay as measured. In every case the passage is
still found, counted and named: a false part is a passage listed under "as a part" that is a
coincidence; a missed part is a compound listed under "by letters only".

- **Rare three-letter list words as heads.** A short list word that is rarely a word on its own
  becomes a head piece: Sektor, Pastor / tor (sek, pas); Karton, Plankton / ton (kar; and `plank`
  from Planke); Kapelle, Tabelle, Gazelle / elle; Tausende / ende (tau); Transport / port (tran);
  Digital / tal (digi); Passage / sage (pas). Posten / post is an inflection cover. No structural
  guard separated them from true compounds without costing recall (the V1 and V2 guards of round 2:
  held-out recall 0.866 and 0.784).
- **Competing covers** (decision B, measured and not shipped). False parts: Einkommensteuer,
  Mehrwertsteuer, Lohnsteuer, Hundesteuer / teuer; Arbeitsamt, Gesundheitsamt, Ordnungsamt,
  Bundesamt / samt; Landesteil, Ortsteil / steil.
- **The participle rule.** It refuses Schulende and Schichtende (a head that is also a verb in -en),
  Since round 4 it also refuses compound participles (Alleinerziehende, Gewerbetreibende,
  Arbeitsuchende, Hilfesuchende; finding I2), whose base ends in a list verb. Tausende
  / ende is a false part too (a three-letter head, above).
- **The suffix refusals.** Weinbar, Cocktailbar, Strandbar, Hotelbar / bar; Einzelhaft, Untersuchungshaft,
  Schutzhaft / haft; Lottolos, Freilos / los are letters-only by design (no rule tells them from
  sichtbar), as is Sofatisch / tisch. Romantisch and Touristisch / tisch are false parts.
- **Prefixes.** The six-letter gate loses short real compounds after a prefix (Ausland, Vorname,
  Zuname, Vorstadt, Aufpreis, Ausgang, Eingang, Beileid, Anbau, Ausbau, Vortag, Mittag, Nachmittag,
  Vormittag, Ausfahrt, Einfahrt, Anfrage, Anteil). A prefix nominalisation of six letters or more
  still passes as a compound: Abstimmung, Zustimmung, Einladung, Mitteilung, Einstellung,
  Ausstellung, Vorstellung, Anstellung, Einrichtung, Abteilung, Anmeldung (0 of 7 right on the third
  fixture). Dropping the prefix rule altogether gives precision 0.950 on the third fixture but recall
  0.805 on the held-out one and loses all 1,741 `rechnung` passages on the gate archive, so the rule
  as built is the better variant. `nach` is judged as a prefix since round 4 (I1: Nachteil / teil,
  Nachsicht / sicht, Nachwort / wort are refused, and so is the real compound Nachname / name). Prefixes outside the set (Umweg,
  Inland) are missed.
- **Other false parts.** Kamerad / rad, Stecknadel / adel, England / land, Armbrust / brust.
- **Other missed parts.** Words the list lacks (Zahnbürste, Suppenteller, Taschenmesser, Wasserkocher,
  Kilogramm, Dreieck, Nordsee, Nachttisch, Hufeisen, Erdbeben, Gasrechnung / gas), heads the list lacks
  (Girokonto, Adventskalender, Ökostrom), function-word heads (Alltag, Notarzt), doubled-consonant
  stems (Sonntag, Rollstuhl) and three-letter verb stems (Esstisch, Esszimmer, Hörgerät, Gehweg,
  Sehtest).
- **The list's encoding.** A Latin-1 or UTF-16 list is refused as a whole; since round 4 the note says "is not UTF-8 text",
  which tells the owner what to do (a NUL byte still gives "is not text"). U+2028 and NEL no longer end a line (N3).
- **The cold-load time against the page's proposed 0.3 s bound.** The median added by a list-sorted
  `corpus query` is 0.307 s on the re-check's machine, 0.243 to 0.406 s over runs: narrowly over the
  bound, within the noise of it. The remedy is the list in the index (`INDEX_VERSION` 18), which is
  the owner's call. The 8 MiB cap exists to bound the worst case (287 MB and 1 s at the cap), not to
  meet the bound.
- **The fixtures.** The three fixtures are three agents' own labels, hand-written, not adjudicated,
  and partly written knowing the rule; the page's thresholds are the architect's proposal. The
  numbers are evidence about German words in general, not about the owner's mail.
- **No real archive** was read, and the `--with-quoted-copies` and `--said-by` options were run only
  inside the 315 byte-identity queries, not probed under visibility filters.

## What could not be confirmed from the code

- Any real archive, and the real list on any machine but the reviewers'. The reviewers' timings are
  from one machine with about 0.1 s of cold-start noise.
- A SQLite without `fts5vocab` or without the trigram tokenizer: the first review simulated the
  first with an authorizer; the tests provoke a SQLite error by a bad table name.
- The workshop over HTTP or in a browser: tested through `dispatch` only.
- Windows: paths and line ends were not tested on Windows.
- Memory during a full query: measured for `load()` alone, on synthetic distinct-word lists.
- The earlier code states used for the before-figures were rebuilt by replaying the agents' logged
  edits, which reproduced the builders' before-figures exactly; the tests' history was not rebuilt.
- Existing archives need no step: no file is written, `INDEX_VERSION` is unchanged and the setting is
  optional, so [`UPDATING_ARCHIVE.md`](../../UPDATING_ARCHIVE.md) is not touched.

On 24 November 2026 the owner accepted the thresholds as not required ("Ja, so annehmen"), the cold load as enough ("Ja, reicht") and the three search behaviours as built ("Ja, alle drei so lassen"), and closed feature 43 ("Ja, dann fertig"); see its page.
