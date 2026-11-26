# A synonym is listed apart and names the word it stands for

Wave 138: module 4 of [feature 43](../features/43-a-word-list-tells-a-compound-part-from-a-coincidence.md),
`query --text --synonyms`, read from the same word list as [wave 137](137-a-word-list-can-say-a-compound-part-and-a-coincidence-apart.md).
Built under the page's recommendation for decision 11 (the owner supplies the file), which **the
owner has not decided**. Part of the development log split described in
[`docs/waves/README.md`](README.md).
Numbered 134 on its branch `feature-42-audio-converter`; renumbered when it was merged after main's waves 121–124 (23 November).

---

## What was true before

`query --text` found the typed word as a word or a prefix, and, since wave 137, inside longer words
(compound parts and letters-only coincidences). It found no other word that means the same. The owner
asked for synonyms among the things a dictionary should give
([feature 43, section 2.3](../features/43-a-word-list-tells-a-compound-part-from-a-coincidence.md#23-synonyms)),
with the rule that governs search here: nothing is hidden, and every hit says why it is a hit. The
OpenThesaurus text file the owner supplies for wave 137 already holds the sets (one set of synonyms per
line, terms divided by `;`), so no new source and no network were needed.

## What this built

`--synonyms` is a flag of one run. With it, each typed word that can have synonyms is looked up in the
sets of the word list, and the passages that hold one of those synonyms, and no earlier list holds,
are shown in a list of their own: "by a synonym, Faktura for rechnung". The synonym and the typed word
are named on the list and highlighted in the passage. Without the flag nothing changes.

The measured state below is the **reviewed** one, an independent verify-agent's run on a copy of the
gate archive against HEAD `9bd9e1a`, before the fixes. A second verify-agent re-checked the fixed
state; its figures are under "The re-check of the fixed state" below.

### What the review found

Seven findings, F1 to F7, all against the first build. The reviewer's numbers:

- **Held: without the flag the output is byte-identical to HEAD.** 315 queries, text and JSON, with no
  list (22,046,642 bytes, equal on both arms) and with the real OpenThesaurus file (20,847,120 bytes,
  equal); six more through the CLI each way. Counts matched a recount without FTS for ten words (for
  example `rechnung` 1,379 synonym passages and 336 listed above; `abrechnung` 1,684 and 790). Over 312
  queries with the flag, no key or note was removed, the earlier lists were unchanged, no passage
  appeared twice, the `--passages` cap held, and `--save` stored only the text.
- **F1, important: an umlaut collision named the wrong word.** The index folds accents, so Zählung
  (counting) and Zahlung (payment) are one word to it. Rechnung's synonym Zählung was searched as
  `zahlung*`, and 1,379 Zahlungserinnerung passages were listed under "by a synonym, Zählung for
  rechnung", though no passage held Zählung; the note said Zählung was "in this archive". `zahlung`
  also joined Zählung's sets and gained Rechnung, Berechnung and Kalkulation (1,744 passages labelled
  "Rechnung for zahlung"). Together 3,123 of the 4,819 synonym hits on the gate archive carried a
  reason that was not true.
- **F2, important: units found only by a synonym pushed word-holding units off the first page.** With
  the default `--limit 25`, `zahlung` showed 15 synonym-only units and moved 15 word-holding ones to
  later pages; pages differed on 23 of 312 queries.
- **F3 (nit): a synonym is matched by prefix**, so Date finds Dateinamen and Date-Header (`termin`),
  Absicht finds absichtlich (`plan`), Dame finds Damen (`frau`).
- **F4 (nit): existing numbers moved with the flag** (`passages_speaker_unknown` and its note add the
  synonym passages), quoted copies holding a synonym were hidden uncounted, and the "listed above,
  inside longer words" line could read as saying the synonym is inside a longer word.
- **F5 (nit): two typed words that are each other's synonyms** turn the AND into an OR without saying
  so (`Rechnung Zahlung`: 3,123 synonym passages holding only one of the two).
- **F6 (nit): "in this archive" probes the whole index**, so a synonym found only in hidden quoted
  copies or outside the role and said-at filters takes one of the 25 places and finds nothing; the
  4 MB list was re-folded on every flagged query (about 0.12 s floor).
- **F7 (nit): the acceptance criterion cannot be met as written** (below).

The reviewer also hand-labelled 102 hits on the gate archive: **36 of 102 (35 %) apt as synonyms**
(66 of 102 if related-topic invoices count; weighted by population 1,690 of 4,819). The labels are one
agent's, from one reviewer, on a template-generated archive where three patterns hold 4,807 of the
4,819 hits; they are not an estimate of quality on real mail. All of the 30 `abrechnung` by Rechnung
hits were apt; the 30 `rechnung` by Zählung and 30 `zahlung` by Rechnung were not (F1).

### What the fixes did

Reported by the pipeline-agent (its own `make test` printed
`5630 passed, 31 skipped, 4 xfailed`, up from 5568 at HEAD):

- **F1.** A typed word belongs to a set only when a list term spells it alike (NFC and casefold, ß and
  ss agree, diacritics kept). A synonym whose spelling differs from the index fold is left out and
  named: "1 synonym left out, because the index folds accents and umlauts and so cannot tell them
  from another word: Zählung (searched as zahlung)". The cost is stated: **every accented synonym is
  left out**, harmless ones such as Büro or Prüfung included, and typing `cafe` no longer finds the set
  that spells it "Café".
- **F2.** Units found only by a synonym are ordered after every unit the typed word found. Still open:
  `matched_units` and, where their records are listed, `matched_records` include them, as the output
  labels each of them "found only by a synonym".
- **F3.** Not fixed. Each word's note now says a synonym is found as a word or at the start of a longer
  word (Date also finds Dateinamen). Whole-word matching would lose Abrechnungen.
- **F4.** Quoted copies holding a synonym are counted (`synonyms.passage_copies_hidden`, and a note
  ending "--with-quoted-copies shows them"); the listed-above line reads "already listed above, in the
  list of words found inside longer words, and not repeated". Not changed: `passages_speaker_unknown`
  and `passages_suspect` include synonym passages, and the note says so.
- **F5.** A note names the pair and says a passage holding only one of the two is also in the synonym
  list.
- **F6.** The folded list text is cached per list text. Not fixed: the archive probe is still over the
  whole index.

## What changed

- **`query --synonyms`** (`cli.py`, `QuerySpec.synonyms`): per run, **not stored by `--save`**
  (followed `--letters-only`); on `--load` it comes from the command line. The workshop never passes it
  and ignores a `"synonyms"` key without a note.
- **`index/synonym_sets.py`** (new): reads the sets of the list text for the typed words. A set is a
  line of two terms or more; tags are cut; a multi-word or hyphenated term is counted as left out;
  a term under three letters is skipped silently; the synonyms of every set holding the word are its
  synonyms, in file order, each once. A one-word-per-line list has no sets.
- **`index/synonym_hits.py`** (new): the expansion, the notes, the SQL clauses, the counts and the JSON.
  A passage is in the synonym list when the expanded query matches it, the typed words alone do not
  (not in the first list), the second pass did not find it (not in the part or letters-only lists)
  and the same visible, role and said-at scope holds. Counts are exact in SQL.
- **`index/word_list.py`** keeps the decoded file text on the loaded list (`text`, and an `is_url`
  property); it parses no sets at load. The agent measured the cold load of the real file unchanged
  within noise (median 0.267 s against 0.278 s, RSS 90 MB, 7 fresh processes each, before the fixes).
- **`index/query.py`, `index/passage_hits.py`**: the list, its heading, `--passages` capping all lists
  together, per-unit and per-passage naming, the summary line, notes and JSON keys. Under a unit the
  order is first list, compound parts, letters-only, synonyms.
- **Rules.** A typed word gets no synonyms when it is a phrase or holds a digit, folds under three
  letters, is a stop word, is in no set, or its sets hold no other single word; one note names each
  reason. A synonym that is a stop word, or that starts with the typed word (the first list's prefix
  rule finds it), is not searched and is counted in the note. Only synonyms the archive holds are
  searched, the first 25 per typed word in file order; if that cuts, the note says "the bound of 25
  synonyms per word left out N" and names what was searched, and without a cut the word "bound" does not
  appear. A word in several sets takes the union and the note says "no sense is chosen".
- **Matching.** A synonym is a whole word or a prefix, as the first list matches, not inside longer
  words: the second pass exists because the typed word may sit in a compound, a synonym is another
  word, and the list cannot tell its compounds from coincidences (Zeit in Zeitung).
- **JSON**, only with the flag: `matched_passages_by_synonym`,
  `matched_passages_by_synonym_listed_above`, a `synonyms` object (`searched`, `word_list`, `bound`,
  per word `reason`, `sets`, `in_list`, `in_archive`, `used`, `left_out_by_bound`, `left_out_terms`,
  `function_words`, `own_forms`, `ambiguous`, plus `passage_copies_hidden` and the pairs), per unit
  `found_only_by_synonym`, per synonym passage `synonyms`. Without a usable list: `"synonyms":
  {"searched": false}` and one note.
- **No index change** (`INDEX_VERSION` stays 17), no network, no model call, no data file in the
  repository (the tests write tiny lists to `tmp_path`). `query` stays free. Tests: 13 in
  `tests/test_synonym_sets.py` and 36 in `tests/test_query_synonyms.py` at the first build, seen failing
  before the code, and more with the fixes (counted by the agent, not by this page).
- **No `UPDATING_ARCHIVE.md` step.** Nothing stored changes: no schema, no index, no config key, and the
  flag is per run. An existing archive needs no re-run.

### The acceptance criterion does not describe what was built

The page asked that Rechnung find a passage holding only "Abrechnung", in its own list. On a normal
index the trigram second pass is present and Abrechnung is already in the list of compound parts
(ab and rechnung), so by the rule that no passage is repeated it is counted as "listed above", not
listed again; the reviewer found `rechnung` 336 listed above and the agent's test confirms the passage
reaches the synonym list only where no second pass exists. The list does add synonyms that share no
letters with the typed word (Faktura, Kalkulation, Zeche). The example word was poorly chosen; the
feature page says so and restates the check with Faktura.

### The re-check of the fixed state

A second verify-agent, which had written neither the module nor the fix, re-checked the fixed tree
on a copy of the gate archive with the real OpenThesaurus file. Its verdict: fit to commit with the
limits stated.

- **Without the flag** the output is byte-identical to `9bd9e1a` on 315 queries, with no list and
  with the list (0 of 315 differ in each arm).
- **F1 is fixed.** `--text rechnung --synonyms` lists no Zahlungserinnerung passage under a Zählung
  heading; the note names "Zählung (searched as zahlung)" as left out. A recount without FTS agrees
  with the tool for 9 words.
- **F2 is fixed for the page.** The shown page differs on 6 of 312 queries (23 before), and in each
  of the 6 the run without the flag shows fewer units than the limit; no unit the typed word found
  is moved. `matched_units` still differs on 42 queries and `matched_records` on 40, because units
  found only by a synonym are counted.
- **Each new test fails without its fix** (mutation checks in a scratch copy).
- **Time added per query with the flag,** in one process: median 0.055 s, worst 0.068 s.
- **The price of the F1 rule (V1).** Of 96,275 single-word terms in the list, 16,050 (16.7 %) are
  left out as synonyms because they carry an umlaut or accent; only 334 of them fold onto another
  list term. Apt synonyms are lost: Übereinkunft for vertrag, Geschäftszimmer for büro, Kalkül for
  plan. Over the 312 queries the synonym passages fell from 10,543 to 3,932, which includes the
  removed mislabelled hits. A narrower rule (leave a synonym out only when its fold collides with
  another list term or an indexed word of another spelling) was not built; it is the owner's call.
- **Still open, as nits:** the typed word itself is not warned about (`--text zählung` searches
  zahlung, pre-existing, and then adds Rechnung "for zählung"; V2); prefix matching of synonyms
  brings Dateinamen for Date (F3, said in a note); a synonym found only in hidden quoted copies
  still takes one of the 25 places (V4).

The main session ran `make test` with `pipefail` on the final tree: 5630 passed, 31 skipped, 4 xfailed, exit code 0.

## What it deliberately left alone

- **No sense choice.** A word in several sets takes the union and says so. `ende` is in 10 sets,
  `amt` in 9; nothing disambiguates, and the notes can run to many lines. Choosing a sense needs
  something the file does not hold (part of speech, context).
- **Multi-word terms** ("auf Rechnung") and hyphenated terms are left out and counted.
- **Accented synonyms**, all of them, since the index cannot tell them from another word (F1). The
  alternative, naming the spelling found in the passage, was offered by the reviewer and not built.
- **Prefix matching of a synonym** (F3), kept, with the limit stated in the note.
- **Synonyms of record descriptions, subjects and gists.** Only passages are searched.
- **The aptness of the synonyms.** 35 % apt rests on 102 hits one agent labelled, on three patterns of
  a template-generated archive. How the list performs on real mail is **not known**: no real archive
  was read by anyone.
- **The counts of units and records**: `matched_units` and `matched_records` include synonym-only
  units (labelled). Excluding them is the owner's call.
- **The existing lists.** Whole words, compound parts and letters-only are unchanged, by test and by
  the reviewer's byte comparison (before the fixes).
- **Decision 11 and the rest of the feature.** Built under the recommendation; modules 5 to 7 still
  wait for the owner (other forms need a source he accepts; the external lookup needs the rule
  amendment).
- **Not confirmed in the code or by anyone:** a real archive;
  SQLite without FTS5 or trigram beyond a patched-mode test; Windows; the workshop over
  HTTP; combining marks outside the Latin blocks in the list prefilter; `--offset` paging with the flag;
  whether the new tests each fail on behaviour against HEAD (the reviewer saw only the collection
  error).

On 24 November 2026 the owner confirmed that a synonym-only unit counts, labelled, after the units the word found, and that a synonym holding the typed word is listed only among the compound parts ("Ja, alle drei so lassen"), and closed feature 43 ("Ja, dann fertig"); see its page.
