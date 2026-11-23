# A synonym is left out only when its spelling really collides

Wave 140: module 4 of [feature 43](../features/43-a-word-list-tells-a-compound-part-from-a-coincidence.md)
(`query --text --synonyms`, [wave 138](138-a-synonym-is-listed-apart-and-names-the-word-it-stands-for.md))
no longer leaves out every synonym with an umlaut or accent, only those whose search would find a
different word. Part of the development log split described in [`docs/waves/README.md`](README.md).
Numbered 136 on its branch `feature-42-audio-converter`; renumbered when it was merged after main's waves 121–124 (23 November).

---

## What was true before

The index folds accents and umlauts, so it cannot tell Zählung from Zahlung. Wave 138's review (finding
F1) found 3,123 of 4,819 synonym hits on the gate archive under a wrong reason, and the fix was the
blunt one: **every** single-word synonym whose spelling differs from its index fold was left out and
named. The re-check of the fixed state put the price in numbers ("The re-check of the fixed state", V1
in wave 138): 16,050 of 96,275 single-word OpenThesaurus terms were left out, of which only 334 fold
onto another list term. Apt synonyms went with them: Übereinkunft for vertrag, Geschäftszimmer for
büro, Kalkül for plan. The same re-check named a second nit (V2): a typed word with an accent
(`--text zählung`) was searched as `zahlung` and then listed synonyms "for zählung", with no warning.
The narrower rule was not built; wave 138 called it the owner's call.

## The owner's decision

On 23 November 2026, in a question dialog, the owner chose "Synonyme mit Umlaut enger filtern": leave a
synonym out only when it really collides, not all accented ones. In the same dialog he confirmed
decisions 8, 9 and 11 of feature 43 as built ("Ja, so lassen"), recorded on the feature page, not here.

## What changed

A synonym whose spelling differs from its index fold is left out **only if searching that fold would
find a different word**, which is exactly two cases:

1. **The list.** Its fold equals the fold of another single-word term of the word list with a different
   spelling (case and ß/ss do not count as a different spelling; diacritics do): Zählung beside
   Zahlung. "Another term" is any line of the list, in a set or alone.
2. **The archive.** This archive holds a word under that fold whose spelling does not start with the
   synonym's. A synonym is searched as a whole word or a prefix, so some token has a fold starting with
   the synonym's fold but a spelling that does not start with the synonym's spelling (Kalkül, where the
   archive has Kalkulationsblatt).

An unaccented synonym is searched as before. An accented one that passes both checks is searched too.

- **`index/synonym_sets.py`**: `spellings(text, folds)` gives the list's single-word terms per fold as
  written, found by `str.find` over the joined folded text and a bisect to the line; `lookup` decides
  ambiguity through it; `Sets.collides_with` names the other list term.
- **`index/synonym_hits.py`**: `_archive_other` reads the archive's spellings with no index change. It
  finds the passages holding the synonym by FTS `MATCH` (`LIMIT SPELLING_SCAN + 1`), reads their text
  in chunks of 200, splits with the same token regex as wave 137's spelling read and compares the
  folded and spelled forms per token. It runs only for accented synonyms the archive is confirmed to
  hold. The cost is bounded: `SPELLING_SCAN` (2,000 passages per word) and `SPELLING_BUDGET` (20,000 per
  run). The result is exact only when the passages are read to the end; a word with more passages than
  the bound, or a run past its budget, is **left out and named, never guessed**.
- **The note** still names every synonym left out, now with the reason: `Zählung (searched as zahlung;
  the list also spells Zahlung)`, `this archive holds Kalkulationsblatt`, or `its spelling in this
  archive was not checked to the end`.
- **The typed word (V2 of wave 138).** With `--synonyms`, a typed word whose spelling differs from its
  fold gets a warning under the same two rules ("`--synonyms`: zählung is searched as zahlung (the index
  folds accents and umlauts); the list also spells Zahlung, so a hit may be that word."). A typed word
  is warned about, never left out. Without the flag nothing changes, because the expansion runs only
  with it.
- **JSON**, only under the flag: each word of the `synonyms` object gains `ambiguous_why`, `searched_as`,
  `same_fold_as` and `same_fold_where` (`list`, `archive`, `unchecked` or empty).
- **Tests** (`tests/test_synonym_sets.py`, `tests/test_query_synonyms.py`), tiny lists in `tmp_path`,
  written first: an accented synonym no list term folds onto is kept; only the colliding one is left out
  and names the other term; case and ß/ss are no other spelling; `spellings`; Übereinkunft is searched
  and headed "by a synonym, Übereinkunft for vertrag"; a synonym is left out where the archive holds
  Kalkulationsblatt; left out and named where the scan bound is cut; both typed-word warnings. Four
  existing tests changed for the new reasons and return shapes. Which of them failed on the old code and
  which are regression guards is the pipeline-agent's account, not re-run by this page's writer.
- **No index change** (`INDEX_VERSION` stays 18), no network, no model, no data file in the repository.
  `query` stays free. No `UPDATING_ARCHIVE.md` step: nothing stored changes.

## What was measured

An independent verify-agent, which had not written the change, measured it on a copy of the gate
archive with the real OpenThesaurus file, against `47ae8c4`. Its verdict: fit to commit.

- **Left out now:** of 95,344 distinct single-word terms (96,275 by raw spelling), 15,965 carry an
  umlaut or accent. The list rule leaves out 328 of them; the reviewer's own count by fold agrees
  exactly. On the gate archive the archive rule leaves out 5 more (Kürze beside kurzes, zäh beside
  Zahlungserinnerung, Mär beside Markt) and 4 are "not checked to the end" (über, Kündigung, Büro,
  übers). Total 337, against 16,050 before.
- **No wrong heading:** all 9,445 passages listed with `--synonyms` over 312 queries were checked
  token by token without FTS. Each holds the synonym its heading names, in that spelling. Wrong: 0.
  The limit of this check: no accented synonym is both present and kept on this archive, so the new
  "kept" path was exercised only on tiny archives built for it.
- **Tiny adversarial archives:** Zählung/Zahlung, Bär/Bar, drücken/drucken, Mütter/Mutter,
  fördern/fordern and Café/Cafe are left out in every collision case, with the reason named, and
  kept and searched where nothing collides.
- **Without the flag:** 315 queries, with and without the list, in process and through the CLI:
  0 differences from `47ae8c4`.
- **Time added per flagged query:** median 6 to 7 ms, worst 0.19 to 0.32 s.
- **The new tests fail without the change; the suite:** the reviewer's run and the main session's
  own `make test` with `pipefail` both end 5750 passed, 31 skipped, 4 xfailed, exit code 0.

What the re-check found and this wave does not fix:

- **The scan bound swallows the common words (F3, F4).** A synonym with more than 2,000 passages is
  left out as "not checked to the end", and a typed accented word of that size always gets the
  warning (11 of 11 on the gate archive: über, büro, prüft and others). So the decision is met for
  rare words; the most frequent accented synonyms are still left out, now for cost and not by rule.
  Raising the bound or reading spellings from an exact source is open.
- **ß and ss can be two words (F1, older than this wave).** Maße as a synonym finds Masse, Buße
  finds Busse, and a typed Maße gets no warning, because the comparison treats ß as ss. The list
  merges 11 such groups.
- **The mirror case (F2, older than this wave).** An unaccented synonym finds an accented word under
  the same fold: Zahlung "for rechnung" lists a unit that holds only Zählung.
- **Decomposed text (F6).** A word stored with a separate combining mark is misread by the
  spelling check; nothing in the pipeline normalizes passage text.
- **Two test gaps (F5):** the per-run budget and the typed word's "not checked" branch.
- **Not checked by anyone:** a real archive, the HTTP path, lint.


What the pipeline-agent's own run (unverified here) showed in kind: the gate archive is mostly
non-German text, so most accented synonyms are not searched simply because the archive does not hold
them; they are no longer excluded by rule. A typed accented word held by more passages than the bound
(`büro`) draws the "not checked to the end" warning, which is noisy for common accented words.

## What it deliberately left alone

- **The cheap error.** A word read only in part is left out and named, not guessed. Exact when read to
  the end; the bound trades synonyms for certainty.
- **An index change.** The archive's spellings are read from the passages at query time; a stored table of
  spellings per fold (`INDEX_VERSION` 19) would answer faster and was not built.
- **Wave 138's pre-existing limit.** A search for the unaccented synonym finds a longer accented word that
  shares its prefix (Zahlung finding Zählungen); the narrowing does not check it, as before.
- **Hidden quoted copies.** The archive check reads them too, which is stricter and safe.
- **Sense choice, multi-word terms, prefix matching, the 25-synonym bound, passages only.** Unchanged
  from wave 138, with the owner's calls on units and on a synonym that holds the typed word still open.
- **Decisions 8, 9 and 11.** Confirmed by the owner on the same day; recorded on the feature page.
- **Word forms (module 5).** The owner asked for sources to be looked for and proposed, and nothing to be
  built; the research is a section of the feature page.
- **Not confirmed by this page's writer:** that FTS matches only tokens the reading regex also finds, so
  a wrong spelling FTS indexes otherwise would be missed; that `match_fold` equals the tokenizer's fold in
  every case (the existing prefilter assumes it); byte identity without the flag on the 315 queries (by
  construction and by the existing tests only); lint (`ruff` is not in the environment); a real archive.
