# Another form of a word is listed apart and names its lemma

Wave 141: module 5 of [feature 43](../features/43-a-word-list-tells-a-compound-part-from-a-coincidence.md),
`query --text WORD --forms`, built on the pattern of [wave 138](138-a-synonym-is-listed-apart-and-names-the-word-it-stands-for.md)
and the collision rule of [wave 140](140-a-synonym-is-left-out-only-when-its-spelling-really-collides.md).
Part of the development log split described in [`docs/waves/README.md`](README.md).
Built on 23 November 2026 and reviewed five times by agents that did not write it; the low and nit findings of the last checks (W1, W3, then W4 to W7) were fixed afterwards (below), and the verify-agent then measured that fix on the real file (below). The figures of
the build are the pipeline-agent's report; the figures under "What was measured" are the verify-agent's,
on the real UniMorph German file and on a copy of the gate archive, and say so. The three findings of
the last re-check (N1 to N3) were fixed afterwards by the pipeline-agent (below); that fix is not
re-measured on the real file.

---

## What was true before

`query --text` found the typed word as a word or a prefix, inside longer words (wave 137) and, with
`--synonyms`, by a synonym (wave 138). It did not find another form of the same word: `zahlen` did not
find a passage that held only "zahlte" or only "gezahlt", and typed `gezahlt` did not find "zahlen".
The owner asked for inflected forms among the things a dictionary should give
([feature 43, section 2.2](../features/43-a-word-list-tells-a-compound-part-from-a-coincidence.md#22-inflected-forms)),
and bug 122 names stemming as open. No source among the three the owner named holds forms, so the
module waited on a file. On 23 November 2026 a research agent proposed sources (a section of the
feature page: UniMorph deu first, DEMorphy as the larger alternative), and the owner has **not
chosen** one. This wave builds the reader of the format, so that whichever file he chooses can be
named by path; it does not choose the file.

## What changed

`--forms` is a flag of one run, beside `--synonyms` and `--letters-only`. Without it the output, text
and JSON, is meant to be byte-identical to what it was, with or without `search.word_forms` set (the
pipeline-agent's test pins this; no 300-query comparison like wave 138's was run).

- **The setting.** `search.word_forms` in `config.json` names a local file the operator supplies.
  Nothing is bundled and nothing is fetched. The refusals are `search.word_list`'s: a value containing
  `://` is refused before anything is opened, only a regular file is read, strict UTF-8 (the note is
  "is not UTF-8 text"), a missing or unreadable file is a note and the output is what it was. The file
  cap is **64 MiB** (the proposal's UniMorph German table is 18.9 MB); a larger file is refused with a
  note that names the cap. The file-reading part of `index/word_list.py` was extracted as `read_text`,
  so both files share these refusals; `word_list.load` behaves as before.
- **The format.** One pair per line, `lemma<TAB>form`, further columns ignored (the UniMorph shape
  `lemma form features` and the lemmatization-lists shape). A UTF-8 BOM and CRLF are tolerated. A line
  without a tab, with an empty field, or with a space or a hyphen in a field is skipped; the skips are
  counted in a note only if nothing usable remains. Terms under three letters and pairs whose lemma and
  form are spelled alike are dropped. Spellings are kept as written (case and ß/ss folded, diacritics
  kept), because the index folds diacritics and the file does not.
- **The lookup.** The typed word, folded as the index folds it (`match_fold`), is looked up both as a
  lemma and as a form. Its family is every form of every lemma it belongs to, and those lemmas. Typed
  `zahlen` reaches `zahlte` and `gezahlt`; typed `gezahlt` reaches the lemma `zahlen` and `zahlte`.
- **The search.** Each family member other than the typed word is searched as a **whole word**
  ("zahlte" is not found inside "bezahlte"). Passages found only that way are a list of their own,
  after the others, headed "by another form: zahlte (zahlen)" ("by another form: zahlen (the lemma)"
  for a lemma), the form highlighted. Under a unit found only that way a line says "found only by
  another form". They are never in the first list and never counted as a hit for the typed word; a
  passage already in an earlier list is counted as listed above, not repeated. `--passages` caps all
  lists together. The flag is per run, not stored by `--save`.
- **The code.** New `index/word_forms.py` (reading, parsing, the family) and `index/form_hits.py`
  (search, notes, JSON, heading). `synonym_hits.py` gave up its machinery for reuse: `rows_for` (the
  counts and the exact matching clause), `_archive_other(..., whole=)` (the archive's spelling read,
  whole words only here), and `_ambiguous(word, noun)`; `count` and `unit_pairs` are reused as they
  stand. `passage_hits.PassageHit` gained `by_form` and `forms`. `query.py` carries the spec fields
  (`word_forms`, `forms`), the rendering and the JSON; a note says so when `--forms` is given without
  `--text`.
- **Bounds.** `MAXIMUM_FORMS = 40` forms per typed word, searched in the file's order among those the
  archive holds, and a cut is said ("the bound of 40 forms per word left out N") (module 4's bound is
  25). Multi-word entries cannot occur (a space in a field skips the line). A form that starts with the
  typed word is not searched again (the first list's prefix match finds it), and function words are
  skipped; both are counted in the note.
- **Several lemmas** (DEFAULT, provisional, below). A form the file gives several lemmas expands to all
  of them, and each form names all its lemmas, not only the one it was reached by: "leitet (leiten,
  geleiten)". A lemma reads "zahlen (the lemma)". No lemma is chosen.
- **The umlaut collision** (DEFAULT, provisional, below). The index cannot tell "zählte" from "zahlte".
  A form is left out, counted and named, only where its spelling really collides in this archive: an
  accented form when the file also spells another term with that fold; a form the file also spells with
  another case (below); any form that has an accent or holds `a`, `o`, `u` or `ss` when this archive
  holds another spelling under that fold. A form whose archive spelling cannot be read to the end is a
  separate group, not an umlaut reason. Each note names the reason ("zählte (searched as zahlte; the
  file also spells zahlte)", "trägt (searched as tragt; this archive holds tragt)", "held in more than
  2000 passages"). The archive is read only for forms that could have a twin
  (`form_hits.TWIN_LETTERS`), within wave 138's bounds (`SPELLING_SCAN`, `SPELLING_BUDGET`). Typed `zahlen` also reaches the lemma `zählen` through the fold;
  its forms that fold like the typed word's own are left out and named, and the lemma `zählen` counts
  as the typed word, not as another form.
- **A form is named by its own line, and a case twin is left out** (third re-check, F1). The index
  folds case, so the verb form `stand` (`stehen<TAB>stand`) finds the noun `Stand`, and `zahl`
  (imperative of zahlen) finds `Zahl`. A form is now named by the spelling its own line writes in the
  form column (`word_forms.pair_forms`), never the first spelling seen for its casefold key, and a form
  gets only the lemmas whose lines spell it that way (the lemma `zahlen` is no longer labelled "the
  lemma, Zahl" because `Zahl<TAB>Zahlen` is a different spelling). A member the file also spells with
  another case, in either column (`word_forms.case_twins`, `_Index.variants`), is left out and named
  ("stand (searched as stand; the file also spells Stand)"; the heading says the index folds "case,
  accents and umlauts"), as an umlaut twin is. This also leaves out a lemma whose capitalised twin is
  a noun form (typed `zahlte`: the lemma `zahlen` beside `Zahlen`): the cost is passages of the real
  verb that are not listed, and the note says why. The rule is the file's alone; it does not read the
  archive. Not measured on the real file since this change.
- **One line for a unit found by both lists** (F2). A unit found by a synonym and by another form
  said "found only by a synonym" and, next, "found only by another form". It now says "found only by a
  synonym and by another form: zahlen for begleichen; beglich (begleichen)". A unit found by one of
  them alone keeps its line. The JSON lists are unchanged.
- **The note counts a word's own lemmas** (F3). "The family of each lemma is searched" is said only
  when the word stands for more than one lemma of its own; one reached only through the index's fold
  (fahren and the lemma Fähre) no longer makes it say so.
- **With the other flags.** `--forms` works beside `--synonyms` and `--letters-only`, and neither
  changes the other's list: a passage that holds both a synonym and a form is shown in both lists. The
  summary says how many are in both ("N of them in both the synonym list and the forms list, counted in
  each"; JSON `matched_passages_in_synonym_and_form_lists`), and the speaker-unknown and suspect honesty
  counts count such a passage once.
- **JSON, only under the flag.** `matched_passages_by_form`, `matched_passages_by_form_listed_above`,
  and a `forms` object: `searched`, `word_forms` (path as shown, digest, pairs, lemmas), `bound`,
  `passage_copies_hidden`, per typed word the lemmas, the forms used with their passage counts, the
  forms left out by the bound, and `ambiguous` with `ambiguous_why`, and the passage counts per form;
  `found_only_by_form` on each unit and `forms` on each form passage (`passage_hits`' passage JSON has
  a `forms` key). Per word the object also carries `is_lemma`, `is_form`, `in_file`, `in_archive`,
  `own_forms`, `function_words`, `lemmas_by_fold`, `unchecked` with `unchecked_why`, and, for an
  accented typed word, `searched_as`, `same_fold_as` and `same_fold_where`. (`in_archive` is the number
  of other forms of the file the archive holds, searched or left out, and `searched` how many of those
  were searched; N2.)
- **`INDEX_VERSION` 18 to 19.** A separate decision of the main session, made in the same change. Version
  18 could not tell an index built on this branch before the merge with main's waves 122 and 123 from
  one built after; nothing refused the older one. Version 19 stores nothing new: the forms are read at
  query time. An index at version 18 now gets "Rebuild it:  corpus index" from `query` and the workshop.
  The step for an archive is *After wave 141* in `UPDATING_ARCHIVE.md`. Six tests that pinned 18
  (`test_attribution`, `test_annotations`, `test_chat_second_in_index`,
  `test_m9c_index_reads_stated_fields`, `test_passages`, `test_says_attached`) were changed to 19.
- **The workshop does not take `--forms`.** Decision 10 of the feature page (local lists only for the
  workshop) is the reason; a test checks that a workshop request carrying `forms` or `word_forms` is
  ignored.
- **Tests.** `tests/test_query_forms.py` (77 test functions; the first build had 51, the first
  check's fixes 6, F1 to F6, the second re-check 8, R1 to R3, the third 5, F1 to F3, the fourth check's
  fixes 6, N1 to N3, and the fifth's 1, V1, each seen failing first),
  hermetic: `tmp_path` files, `settings_for`, synthetic archives. Written first and seen failing:
  collection failed (`form_hits` did not exist), the two settings tests failed on the new key, the six
  version tests failed with `assert 18 == 19`. The suite after the third re-check ended
  `5849 passed, 31 skipped, 4 xfailed`, and the verify-agent's own run of `make test`, alone, ended the
  same (131 s, exit 0). After the fixes of N1 to N3 the suite ended `5855 passed, 31 skipped, 4 xfailed`
  (138 s), and after V1 `5856 passed, 31 skipped, 4 xfailed` (130 s). The first build's `make test` ended `5830 passed`. The file is clean under
  `ruff` (F5), and `query.py` has 5 `UP037` findings, as `HEAD`'s copy has. Acceptance, as the
  pipeline-agent reports it: `zahlen` finds "zahlte" only and "gezahlt" only in the forms list, each
  named; typed `gezahlt` finds "zahlen" (the lemma) and "zahlte"; a `://` value is refused; a BOM and
  CRLF file is read; a file over 64 MiB is refused naming the cap; a form with two lemmas names both;
  the umlaut cases are left out and named.

## Two defaults the owner may overturn

Both are answers to questions 5 and 6 of the proposal's "Questions only the owner can answer", taken
by the main session as **provisional defaults** so the module could be built; **the owner has not
seen or confirmed either.**

*Added 24 November 2026:* the owner confirmed both defaults as built ("Ja, so lassen"); the record is on [feature 43](../features/43-a-word-list-tells-a-compound-part-from-a-coincidence.md).

1. **A form with several lemmas expands to all of them** (question 5), each named. The alternative is
   to expand only a form with one lemma. The cost of the default is breadth: a form shared by an adjective
   and a verb searches both families (1,726 forms of UniMorph deu, 0.8 %, have more than one lemma;
   22 % of DEMorphy's, per the research agent's measurement, not re-run).
2. **The umlaut collision follows wave 140's narrow rule** (question 6): left out only where the
   spelling really collides in this archive, counted and named, not every accented form. The
   alternative is the blunt rule of wave 138's first build (every accented form left out).

## What the review found

Three rounds, each by an independent agent that did not write the code, against the working copy
(nothing of this module is committed). The builder fixed the findings of the first and second round and
the third; the fourth check, the verify-agent's, re-ran every one of them and measured. The labels F1 to
F6 and R1 to R4 are the rounds' own; the third round reused F1 to F3 for new findings, so a bare "F1"
below always names the round. The tests of each round sit under their own heading in
`tests/test_query_forms.py`, and each was seen failing before its fix, as the builder reports. The
verify-agent could not show that for the third round's tests (it could not recover the code from before
that round; `form_hits.py` and `word_forms.py` are untracked and the stash is denied), so that claim is
the builder's.

**First round (F1 to F6).** An earlier version of this page reconstructed these six by inference; the
entries below are the round's true findings.

- **F1, `zahlte` was searched although the archive holds `zählte`.** Only accented forms, or forms with
  a twin in the file, were checked against the archive, so a plain form whose umlaut twin only the
  archive holds was searched blind. Now the archive is read for a form another spelling could fold onto,
  within wave 138's bounds, and the form is left out and named where the archive holds that other
  spelling. Closed.
- **F2, an accented typed word got its unaccented twin's family.** Typed `zählte` was given the family
  of `zahlen`, with a false "form of 2 lemmas" claim and no warning. A plain typed word stands for its
  fold, an accented one for its own spelling only (`zählte` is a form of `zählen`, never of `zahlen`),
  and a note says which. Closed.
- **F3, a passage in both lists was counted twice.** With `--synonyms` and `--forms`, a passage in both
  was counted twice in the total and in the honesty counts. It is shown in both and said to be in both;
  the honesty counts (speaker unknown, suspect) count it once. Closed.
- **F4, a lemma was shown in the first spelling the file wrote for its casefold key** (`gezahlt
  (Zahlen)`). Rebuilt on a firmer rule in the second round (R1): every pair keeps the spelling its own
  line writes. Closed.
- **F5, the README `--forms` paragraph contradicted itself** on whether a passage can be in two lists.
  Closed.
- **F6, the `--forms` help hardcoded "at most 40"** as a second copy of `MAXIMUM_FORMS`. It now reads
  `MAXIMUM_FORMS` from the code. Closed.

**Second round (R1 to R4).**

- **R1, lemma names crossed spellings.** `Zahlen` (the noun) and `zahlen` (the verb) share a casefold
  key, so a form took the lemmas of the other spelling and `gezahlt` was named as a form of `Zahlen`.
  Now every pair keeps the spelling its own line writes, in both columns, and the two names are one
  lookup. The verify-agent re-ran it: on the real file `family('zahlen')` gives `gezahlt` (zahlen) and
  `Zahlens` (Zahlen). It also checked 75,411 lemma names of 12,000 sampled typed words against the
  file's own lines: 674 members carry a name no line states, all of them ß/ss cross-products
  (`misshandelnd`: misshandeln, mißhandeln), and all 674 are left out as ambiguous, none searched or
  shown with that label. Closed for what is shown. N3 changed only `lookup()`, which decides the typed
  word's own lemmas; `WordForms.family()` still gives these members the crossed names (on the real file
  `family('misshandeln')` returns `misshandelte` with `(misshandeln, mißhandeln)`). They stay crossed and
  are never shown, because `case_twins` leaves every one of them out.
- **R2, scanning every form spent the reading budget.** 1,900 units each holding 12 forms of `gehen`
  used up the run's 20,000 passages and left `gingest` out under the umlaut heading. Now a form is
  scanned only if it has an accent or its fold holds a, o, u or ss (`form_hits.TWIN_LETTERS`), and a
  scan that cannot finish is a group of its own with the true reason. Re-run: 1,901 units, 12 forms,
  "11 other forms in the file, 11 of them in this archive, all searched"; at 2,100 units with 13 forms
  of `sagen`, 10 forms were "held in more than 2000 passages" and 2 "the run's reading budget of 20000
  passages was spent", each in its own group, and `gehe` was searched without a scan. Closed, with a
  cost (N2): on a large archive a common form with an `a` can be left out as unchecked.
- **R3, a plain typed word was said to be a form of a lemma the file does not list it under.** Typed
  `zahlen` reached `zählen` through the index's fold and the note called it a lemma of the word. Now it
  says "The index's fold of zahlen also reaches the lemma zählen" and keeps the lemma out of the word's
  own. Re-run on the real file: "zahlen is both a lemma and a form, of 3 lemmas in all (Zahlen, zahlen,
  Zahl) ... The index's fold of zahlen also reaches the lemma Zählen". Closed for the diacritic fold;
  open for ß and ss until the fix of N3.
- **R4, the README did not list every JSON key.** It now does, and its "40" equals
  `form_hits.MAXIMUM_FORMS`. Closed. This page lagged the README until this edit (N4).

**Third round (F1 to F3, new findings under the same labels).**

- **F1, a form was named by the first spelling seen for its casefold key, and a case twin was searched.**
  `stand` (a form of `stehen`) found the noun `Stand`, `zahl` found `Zahl`. A form is named by its own
  line, and a form the file also spells with another case is left out and named. The cost: a lemma whose
  capitalised twin is a noun form (typed `zahlte`: the lemma `zahlen` beside `Zahlen`) is left out too.
  Closed, cost kept. Not quantified over the real file: `lag`, `lagen`, `gelegen`, `zahl`, `zahlen` and
  `laufe` were seen left out by this rule.
- **F2, a unit found by a synonym and by another form had two contradictory lines.** It says "found only
  by a synonym and by another form". Closed.
- **F3, the note said "the family of each lemma is searched" for a word with one lemma of its own.** It
  is said only when the word stands for more than one lemma of its own. Closed.

**The verify-agent's check of the whole (fit to be recorded; N1 to N3 found, then fixed).**

- **Held.** Without `--forms` the output is byte-identical to `HEAD`'s: 115 gate queries, text and JSON,
  with `search.word_forms` unset and set, 230 comparisons per arm, 0 differences in each (14 queries
  carried `--synonyms` or `--letters-only`). The only difference, `HEAD` with the key set, is `HEAD`'s own
  "unknown keys (ignored)" warning. Adding `--forms` left the other lists unchanged for 10 words times
  `--synonyms`, `--letters-only` and both (342 to 622 non-form passages each) and for three words on
  the archive of hand-made twins. No crash in 10 edge invocations (a phrase, two `--text`, ß, digits, an
  accented word, upper case, a trailing `*`, `--passages 0`, the flags combined). The suite ended
  `5849 passed, 31 skipped, 4 xfailed` and `ruff` is clean on the new files.
- **N1, fixed (low), pipeline-agent: a ß/ss collision that only the archive holds is missed.**
  `synonym_hits._archive_other(..., whole=True)` compares `synonym_sets.spelled()`, which folds ß to ss,
  so with `Straße` in the archive and the form `Strasse` (plural of `Strass`) searched, the two compare
  equal and no twin is reported; the street passage is listed as the form. `TWIN_LETTERS` holds `ss`, so
  the scan runs but can never name a ß twin. The real file is not affected for Strasse and Straße,
  because it spells both and `case_twins` leaves the form out; the miss needs a file without the ß word.
  **How it ended:** `_archive_other` takes `keep_eszett` (default `False`, so the synonym path, which
  deliberately reads ß and ss as one word, is unchanged and its tests pass as they were); `form_hits`
  passes `True`, so the archive's `Straße` is named as a twin of `Strasse` ("this archive holds Straße")
  and the street passage is not listed as the form. Test `test_n1_a_sz_collision_only_the_archive_holds_is_left_out_and_named`,
  seen failing first, and `test_n1_the_synonym_path_still_treats_sz_and_ss_as_one_word`.
- **N2, fixed (low), pipeline-agent: the per-word note counts the wrong forms as "in this archive".**
  `Word.in_archive` is the number of forms searched, so forms present in the archive but left out (an
  archive twin, or unchecked) are not counted, and the note contradicts itself: `prüfen` prints "11
  other forms in the file, none of them in this archive" beside "1 form left out ... prüft (held in more
  than 2000 passages)"; the 2,100-unit `sagen` archive prints "1 of them in this archive" while 12
  more forms are unchecked; `zahlen` on the archive of twins prints "2 of them" while `zahlt` and
  `zahlte` are left out. The JSON key `in_archive` has the same meaning and the README does not define
  it. **How it ended:** `in_archive` now counts the forms the archive holds, searched or left out
  though held (a collision, an unchecked form), and a new key `searched` counts those searched; the
  note says "2 of them in this archive, 1 searched". The README defines both. Tests
  `test_n2_forms_the_archive_holds_but_the_run_left_out_are_counted_as_held` and
  `test_n2_in_archive_is_held_and_searched_is_the_forms_actually_searched`, seen failing first. The
  first of the existing test's two assertions (`in_archive == 1`) was changed to `searched == 1`, since
  the key's meaning changed: the archive holds `zahlte`, and `zählte` folds onto it.
- **N3, fixed (low), pipeline-agent: R3's wording is still wrong for ß and ss.** `word_forms.spelled()`
  folds ß to ss, so the lemmas listed under a ß twin count as the typed word's own: `misshandelte` is
  said to be "a form of 2 lemmas (misshandeln, mißhandeln)" though the file has no
  `mißhandeln<TAB>misshandelte` line, and `strasse` is said to be "both a lemma and a form, of 2 lemmas
  in all (Straße, Strass)" though no lemma `Strasse` exists. This contradicts the sentence of the README
  and of this page that the note never says a word is a form of a lemma the file does not list it under.
  **How it ended:** ß/ss is treated like the diacritic fold for naming. For a plain typed word only the
  lemmas whose own lines spell it exactly (case aside, ß kept) are its own; the others are "reached
  through the index's fold". The parser keeps each line's (lemma, form) spellings together
  (`_Index.pair_lines`), because the two columns kept apart could not say which lemma went with which
  spelling of the form. Tests `test_n3_a_lemma_listed_under_the_sz_twin_is_not_the_typed_words_own` and
  `test_n3_a_word_spelled_with_the_sz_only_by_the_fold_is_not_a_lemma_of_it`, seen failing first.
- **N4, closed by this edit (docs-agent): the JSON bullet and the not-measured section of this page.**
  The bullet now lists every key, and the section below holds the figures.
- **Not verified by the verify-agent:** that each new third-round test fails without its fix; how much
  of the memory the two new dictionaries of the third round add on their own; whether the agent touched
  files outside its scope (the git status holds a wider feature 42 and 43 diff it cannot separate by
  round).

**The last check (fit to be recorded; its two findings are closed below).** After the fixes of N1 to N3 the
verify-agent re-ran them: all three are closed, the synonym output is byte-identical to the commit
before this module (184 comparisons on an archive with ß and ss words), and `make test` ended
`5856 passed, 31 skipped, 4 xfailed`. It raised V1 to V4 (a typed `Straße` reached the family of
`Strass`; three sentences of this page), which the pipeline-agent fixed, and a further check then
left these:

- **W1, closed (low): a typed ß word still got the forms of its ss twin when both are one lemma.**
  `mißhandeln` and `misshandeln` share one key, so `query --text mißhandeln --forms` searches
  `misshandelte (misshandeln)` while the same note calls that lemma "reached through the index's
  fold". The form found is usually the same word in the other spelling. On the real file a mechanical
  scan counts at most 150 such members over 67 typed words; nobody labelled them. (This first fix held
  only a word typed with ß and no other accent; see W4 below, which closed the rest.)
  **How it ended:** `WordForms.family` takes, for a typed word held to its own spelling, only the forms
  whose pair lines write the lemma in one of the word's own lemma spellings; a form stated only under
  the fold-reached lemma is not searched, and the note that names that lemma stays. The repro
  (`misshandeln<TAB>misshandelte`, `mißhandeln<TAB>mißhandelt`) now searches `mißhandelt` only; typed
  plain `misshandeln` still stands for its fold and searches both. Tests
  `test_w1_a_typed_sz_takes_forms_only_from_the_lines_of_its_own_lemma_spelling` (seen failing first:
  `AssertionError: assert ['misshandelte', 'mißhandelt'] == ['mißhandelt']`) and
  `test_w1_a_plain_typed_word_still_stands_for_its_fold` (passed before and after, a guard).
- **W2, closed by this paragraph:** the header said "reviewed three times" and did not record this check.
- **W3, closed (nit):** the note for a typed ß word said "(the index folds accents and umlauts)", and
  ß is neither; and the note appears only when the file or the archive holds another spelling (or the
  scan could not finish), not always, as the README's sentence could be read.
  **How it ended:** the `--forms` note says "(the index folds accents, umlauts and ß)" for a word typed
  with ß and keeps the old wording for an accent-only word; the `--synonyms` note is a separate string
  in `synonym_hits` and is untouched (byte-identical). The README sentence now states the condition.
  Test `test_w3_the_note_for_a_typed_sz_says_the_index_folds_sz_and_synonyms_say_what_they_did` (seen
  failing first: the note read "(the index folds accents and umlauts)").

After W1 and W3 the suite ended `5859 passed, 31 skipped, 4 xfailed` (141 s).

A re-check of that fix left four findings, closed afterwards, and then measured on the real file by the verify-agent (below):

- **W4, closed (low): W1 held only a word typed with ß and no other accent.** `begrüßen`, `grüßen`,
  `süßen` kept the forms stated only under their ss twin and named the twin as a lemma ("grüßen is 2
  lemmas (grüßen, grüssen)"), because `exact` was set for them and the ß filter never ran.
  **How it ended:** `form_hits.resolve` holds any typed ß word to its own lemma spelling, with or
  without an umlaut; `exact` still names the spelling, the ß is kept by the strict form. Test
  `test_w1_a_typed_sz_with_an_umlaut_is_held_to_its_own_lemma_spelling_too` (seen failing first:
  `AssertionError: assert ['grüßte', 'gegrüsst'] == ['grüßte']`). The sentences "a typed ß word takes
  forms only from the lines of its own lemma spelling" now hold without exception.
- **W5, closed (nit): a capital ẞ got the old note wording.** The note tested `"ß" in word.word`;
  it now tests the lowercased word, as the lookup does. Test
  `test_w3_a_capital_sz_is_a_sz_word_in_the_note_too` (seen failing first: the note read "(the index
  folds accents and umlauts)").
- **W6, closed (low, older than this module): a form of a typed ß word was named by its ss spelling.**
  `_pair_form_names(lemma, form)[0]` on a key that merges both spellings named `misshandelt` where the
  `mißhandeln` line writes `mißhandelt`. For a typed ß word a form is now named by the spelling of a
  line whose lemma is one of the word's own spellings. The forms that collide with their ss twin stay
  left out as twins, now under the right name, and the left-out sentence says "case, accents, umlauts
  and ß" for a ß word. Test `test_a_form_of_a_typed_sz_word_is_named_by_the_spelling_its_own_line_writes`
  (seen failing first: `AssertionError: assert ['abzubeissen'] == ['abzubeißen']`).
- **W7, closed (nit): this page's W1 bullet kept a caveat that no longer holds, and the header called
  W3 a low finding.** The caveat is replaced by a pointer to W4; the header now says "low and nit".

**Measured afterwards by the verify-agent, on the real UniMorph German file.** Over the 93 typed ß
lemma names whose ss twin is also a lemma, no form is searched any more that no line pairs with the
typed spelling (before these fixes: 16 forms over 6 words, and 10 over `begrüßen`). Forms named in ss
although the word's own line writes ß went from 197 to 4, all four of `Fluß`, whose lines write both
spellings. The three new tests fail on the commit before the fix, with the outputs given above.
Against that commit, on a synthetic archive with ß and ss words, 210 plain and 142 synonym comparisons
differ in none; of 210 with `--forms`, 70 differ, each by the wording or the rule these findings ask
for, and no unit list or passage changed. `make test` ended `5862 passed, 31 skipped, 4 xfailed`.

One nit of that check was closed by the main session afterwards: the left-out sentence took its
reason from the typed word alone, so a word typed without ß whose form collides only through ß/ss
read "because the index folds case, accents and umlauts". It now names ß when the typed word, a form
left out or the spelling it collides with is written with one
(`test_a_plain_typed_word_whose_form_collides_only_through_sz_is_given_that_reason`, seen failing
first). No agent re-checked this one-line change at the time; `make test` ended `5863 passed, 31 skipped, 4 xfailed`.

**24 November 2026, an independent re-check of that nit's commit (3c7b567).** It confirmed that the
commit's test fails on the old code, and found two low gaps, both being fixed in the same change as
this paragraph: (A1) an upper-case ẞ in the archive or in the file did not make the reason name ß;
(A2) when a form collides through an umlaut and through ß/ss, only the first colliding spelling was
looked at, so ß could go unnamed. Both are fixed with tests seen failing first; a second agent reproduced both and found A2 closed for
spellings in the file only (R2-1, low, left as a limit): where the archive itself holds two other spellings of a form, the scan stops at the first it reads, so whether the reason names ß depends on the order of the passages. Which forms are searched or left out is the same either way. What the re-check
left as is: when the typed word itself holds ß, the reason names ß even if the collision is by umlaut
only. The sentence states what the index folds, which is true, but a reader may take it as the cause.
So the earlier sentence is no longer the whole of it: the nit's change had no independent re-check
when it was made, and has one now, with these two gaps and these two limits. After A1 and A2 the main session ran
`make test`: `5867 passed, 31 skipped, 4 xfailed`.

Timing and memory were not re-measured after the last rounds.

## What was measured

By the verify-agent, an agent that did not build the module, in the container the session runs in,
which is shared; wall-clock times are from `date` and are not a quiet machine's.

- **Read and parse time and peak memory of `word_forms.load`.** Each run a fresh process, five timed
  runs and one under `tracemalloc`.
  - The real UniMorph German file (18,932,560 bytes, 519,143 lines; 138,432 pairs and 35,761 lemmas
    after parsing): 1.005, 1.083, 1.107, 1.113, 1.141 s, median 1.107 s, worst 1.141 s. Peak resident
    size grew from 24.8 to 281.0 MiB (about 256 MiB added); `tracemalloc` peak 231.8 MiB.
  - A file 4,113 bytes under the 64 MiB cap (67,104,751 bytes; 452,871 pairs and 125,606 lemmas):
    4.247, 4.290, 4.460, 4.556, 4.709 s, median 4.460 s, worst 4.709 s. Resident size grew from 24.8 to
    877.3 MiB (about 852 MiB added); `tracemalloc` peak 803.1 MiB. This file was made for the
    measurement, so it is a size, not a real list.
  - So the cap bounds the file, not the memory: a file at the cap costs about 0.85 GiB while loaded.
    The verify-agent did not compare it with the code before the third round.
- **Time added per flagged query.** `corpus query --text zahlen --forms` on a copy of the gate archive
  (5,004 units) with the real file set, one warm-up, then seven interleaved fresh-process runs per arm.
  Plain: 0.790 to 0.966 s, median 0.819 s. With `--forms`: 2.127 to 2.382 s, median 2.293 s, worst
  2.382 s. Added: median +1.47 s, worst +1.56 s against the plain median, of which about 1.1 s is the
  load above. The command-line `query` pays that load on every run. The output was "1113 unit(s)
  matched ... 0 passage(s) + 1113 by another form", with the form `zahle` (zahlen).
- **Byte identity without the flag.** 115 gate queries, text and JSON, `HEAD` against the working tree,
  with `search.word_forms` unset and set (HEAD's source extracted by `git archive`, each copy of the gate
  archive re-indexed by its own code): 0 differences of 230 in each arm. Details under "What the review
  found".
- **Precision of the forms list.** 53 distinct passages labelled by the verify-agent from two sources
  (an archive of hand-made twins with 16 typed words, and the gate archive with 28):
  - 48 of 53 (90.6 %) are right by meaning; 53 of 53 by spelling, since every listed word is a form
    the file gives for one of the typed word's lemmas.
  - The 5 wrong: typed `Stand` listed `steht` (stehen) twice, right for the verb and wrong if the noun
    was meant; and `bitte` (bitten) three times, where the word is the particle "please" in "bitte
    senden Sie".
  - The gate archive is template-generated, so its 28 passages come from 6 forms only (`berechnet`: 10
    sampled of 2,548, `verschiebt`: 10 of 2,478, all right). **This is not an estimate of precision on
    real mail.**
  - Recall costs were seen, not counted: `prüft` and `bestätigt` are left out as unchecked (more than
    2,000 passages); `lag`, `lagen` and `gelegen` are left out by the case-twin rule.

## What was not measured

- **Precision and recall on real mail.** Nobody has run this on a real archive; the gate archive is
  generated.
- **How many real forms the case-twin rule leaves out** over the whole file (examples seen above).
- **That `match_fold` equals the FTS tokenizer's fold in every case**, and that FTS matches only
  tokens the reading regex also finds: assumed here as wave 140 assumed it, checked by nobody.
- **The memory the third round's two dictionaries add**, and the cost of the same file loaded on a quiet
  machine.
- **The gate archive copies** the verify-agent used come from an earlier round; it did not rebuild them
  with `make testdata` or diff them against `.bench/gate/archive`.

## What it deliberately left alone

- **Derivation** (Zahlung from zahlen, zahlbar). The file gives inflection of one lemma, not word
  formation, and the proposal left it out; `--forms` does not search it, and a note in the README says
  so.
- **Bundling, and the choice of source and licence.** The project ships no word forms file and fetches
  none. Which file (UniMorph deu, DEMorphy or another), what its licence asks of the operator, and
  whether lists derived from the host the owner excluded are acceptable stay the owner's, as the six
  questions on the feature page say; this wave only reads a file in the common `lemma<TAB>form`
  shape. Nothing here uses `danielnaber.de`.
- **An index table of forms.** The family is read at query time from the parsed file. A stored table
  would answer faster and was not needed; the version bump of this wave is not for it.
- **Stemming in the first list.** The typed word's prefix match is unchanged, and bug 122's stemming
  question is not closed by a list that only the owner's file feeds.
- **A form found by another form's lemma that the file lacks.** A word the file does not know is not
  found (the proposal's limits: UniMorph lacks Mietzahlungen, größeren and others).
- **A plain form with no twin in the file** is no longer searched blind (a check of the module found
  `zahlte` listing a passage about `zählte`, because UniMorph deu has no `zählen`): the archive is
  read for a form another spelling could fold onto, within `SPELLING_SCAN` and `SPELLING_BUDGET`, and
  a form is left out and named where the archive holds another spelling of its fold. A second
  re-check found that reading every form spent the run's budget (1900 units each holding 12 forms of
  `gehen`) and left `gingest` out under the umlaut heading. Now a form is scanned only if it has an
  accent or its fold holds `a`, `o`, `u` or `ss` (`form_hits.TWIN_LETTERS`, read from the fold of
  `äöüß`); forms like `gingen` are searched without a scan and spend no budget. The limit: other
  accents (é, ñ) are not in that set, so a plain form whose only twin carries one is not scanned.
  A scan that cannot finish (more than `SPELLING_SCAN` passages hold the form, or the budget of
  `SPELLING_BUDGET` passages is spent) leaves the form out, as for synonyms, in a group of its own
  with the true reason ("held in more than 2000 passages", "the run's reading budget of 20000
  passages was spent"), not under the umlaut heading; JSON `unchecked` and `unchecked_why`. On a
  large archive a very common form with an `a` can go that way, and says so.
- **A plain typed word stands for its fold** (`zahlen` also reaches the lemma `zählen`), and the note
  says so for a lemma reached only that way ("The index's fold of zahlen also reaches the lemma
  zählen"; JSON `lemmas_by_fold`). The note says so for the diacritic fold (R3) and, since N3, for ß
  and ss alike ("The index's fold of strasse also reaches the lemma Straße"); what it does not do is
  call such a lemma the word's own: a lemma the file lists only under the ß twin is reached through
  the fold.
- **A word typed with ß is held to its own spelling** (V1). `spelled` folds ß to ss, so typed `Straße`
  was taken for a plain word and got the family of every lemma under `strasse`, including `Strass`
  (rhinestone, form `Strasse`), with no note. A typed ß is now an accent for this decision: the family
  is that of the lemmas whose lines spell the word with ß (`WordForms.family(..., typed)`), the lemmas
  reached through the fold are left out of it, and the note says "Straße is searched as strasse" and
  names the other spellings the file (`WordForms.sz_twins`) or the archive (read with ß kept) holds.
  `synonym_sets.spelled` is unchanged. Test `test_v1_a_typed_sz_is_held_to_its_own_spelling_and_said_to_be_searched_as_its_fold`,
  seen failing first.
- **An accented typed word** is looked up by its own spelling (`zählte` is a form of `zählen` only,
  never of `zahlen`) and a note says it is searched as its fold and which other spelling, in the file
  or the archive, a hit may be (wave 140's warning). A plain typed word still stands for its fold.
- **Lemma names** are the spelling the form's own line writes in the lemma column, so a capitalised
  `Zahlen` (noun) and a lowercase `zahlen` (verb) are two names and one lookup (second re-check, R1).
  Form names follow the same rule since the third re-check (F1, above).
- **Sense choice.** None, as for synonyms.
- **The workshop**, by decision 10, and **`--save`**, by the rule for every per-run list flag.
- **A network or a model.** None; `query` stays free.
- **Decisions 1 to 4, 6, 7 and 10** of the feature page, and module 6. Untouched.
