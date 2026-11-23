# A search for what Anna said no longer finds what was said near her

Wave 131: module 6 of [feature 42](../features/42-voice-messages-and-every-sentence-findable.md),
"Asking for text" (decision 3a). Part of the development log split described in
[`docs/waves/README.md`](README.md).
Numbered 127 on its branch `feature-42-audio-converter`; renumbered when it was merged after main's waves 121–124 (23 November).

---

After [wave 129](129-a-sentence-in-a-source-file-is-found-where-it-was-written.md) `query --text`
searched passages as well as records, but with module 5's stopgap rule: the whole text was one
literal phrase, and a unit was selected if *any* of its rows held it. So `--text Zahlung` missed
"Zahlungen", `--text "Kosten Schule"` missed "Kosten der Schule", and `--said-by anna --text Miete`
listed every unit Anna spoke in that mentioned Miete anywhere, whoever wrote it. The index already
held the rows to do better: each record and each passage has its own speaker, addressees and time.
This wave reads the text, and the people and times it is asked together with, one row at a time.

The module was built in the working tree and is **not committed**; the `make test` figure below is
the builder's, not re-run by the docs pass.

## What changed

**The syntax** (`index/text_query.py`, new, pure). Bare words are ANDed, each as a prefix, within
one row; a word under three letters is matched whole. A `"quoted"` string is an exact phrase. A
token with a digit or punctuation (`1.840,00`, `4711/23`) is a phrase of its parts, and punctuation
around a word is dropped. `AND`, `OR`, `NOT`, `NEAR`, `:` and `-` are always words: every term
reaches FTS5 quoted, so none can be an operator or a column filter. An unbalanced quote runs to the
end. Terms are folded as the index is (`ß` as `ss`). `snippet` cuts about 160 characters around the
first hit and says where each term lies, by the tokenizer's own rule.

**The selection** (`index/text_match.py`, new). One clause per kind of row: a record's description
or quote (`fts`, keyed by event), an analysed unit's subject or gist, and a passage
(`passages_fts`). Without FTS5 the module registers two SQL functions, `match_tokens` and
`passage_tokens`, which read a row as the tokens FTS5 would index (a passage through
`passages.indexed_text`, so a line break or a chat's attachment marker decides nothing), folded by
`match_fold`; each term is then matched with `instr`, which has no pattern-length limit. It still
matches inside words and is slower, so it can find more than FTS5, never less; `ranked` returns the
best `bm25` per unit.

**Row by row** (`index/query.py`). `_units_for_text` is replaced by `_text_rows`. With `--said-by`,
`--said-to`, `--said-since` or `--said-until`, the row that holds the words must itself satisfy
them: a record by its own `record_roles` and `statements`, a passage by its own `passage_roles` and
`said_at`. A unit's subject or gist has no speaker, so with such a filter it selects nothing. The
role and said-at clauses take `"event"` or `"passage"` as their target. `--about` asks about
records only (a passage carries no `about`). `--kind`, `--since`, `--until`, `--date-check`,
`--verified-only` and `--unanswered` are record-only filters. Alone beside `--text` a passage hit
does not satisfy them: the unit must also hold a record that does, and a note says so. Beside
`--text` **and** a person or said-at filter, one record must satisfy everything (`_records_alone`):
passages are not searched, and a note says so. A hit is lost by design there: a passage of Anna's
holding the word, next to a record of hers that does not hold it, is not found when a record-only
filter is set. A quoted copy, record or passage, selects nothing unless
`--with-quoted-copies`; the passages hidden are counted apart from the records.

**`--said-to` on a chat line** (`index/conversation_members.py`, new). A chat message that names no
addressee is said to the rest of its conversation (feature 40, decision 4). Passages carry no
`conversation` row, because one row per member on every line tripped wave 129's gate, so the members
are read at query time: the speakers each chat unit recorded with `headers` provenance, over every
unit of the same conversation. A line matches `--said-to P` this way only if it has a speaker, no
addressee and no passer-on, and P is not its speaker. The same members make the who-line's
`to … [conversation]`.

**What is shown** (`index/passage_hits.py`, new). Up to `--passages N` matching passages (default 3;
0 shows none) under each unit, in file order, each with the record's who-line and a snippet. JSON
gives a passage the record's role shape without `about`, and carries `from_ocr`, `from_transcript`,
`from_edited_text` and `suspect`. The JSON has one extra top-level key, `passages_suspect`.
`--by-relevance` orders units by their best passage's `bm25`; units matched only through a record
follow, newest first, since a record's score is not comparable with a passage's. Without `--text`
it is not an error: the query runs newest first and a note says the flag was ignored. Both are
invocation settings and are never written by `--save`. A record read from a voice-note transcript
carries `from_transcript`.

**The notes** say what a count admits. Passage counts appear only where they qualify something:
quoted copies hidden, passages naming no speaker, passages from a transcript holding a segment
flagged as possibly not speech. The literal-string note for a name that is not a resolved person
(`_role_filter_for`) counts passages as well as records when `--text` is given, through
`_literal_passages`; it counts only the rows a passage states, so `--said-to` through conversation
members may reach more lines than it says. Where passages are not searched (a record-only filter
beside a person or said-at filter, below) `_literal_passages` returns None: the note counts no
passages, and with no record matched either there is no note.

With `--said-since` or `--said-until`, a passage holding the text that satisfies every other filter
but has no `said_at` (a forward whose original time is unknown, an attachment's or a document's
text) cannot match. It is counted, not dropped silently: `QueryResult.passages_said_at_unknown`, a
note, a clause "left out with no known said_at" in the summary line's honesty list, and a key of the
same name in the JSON.

**The query text** is read in NFC (a decomposed "u" plus U+0308 is one word), and every control
(Cc) and format (Cf: soft hyphen, zero-width space and joiner, BOM) character that is not whitespace
is dropped before parsing, so a word pasted with a soft hyphen inside is the word without it and a NUL cannot end an FTS5
string early. A term of any length is accepted.

**The workshop** (`serve/http.py`, `static/query.js`, `static/index.html`). Its query endpoint accepts `passages` and
`by_relevance`, and the page shows the first matching passage's snippet as the blurb, with its file and who-line
beside it. Since and Until are now labelled "Records dated since" and "Records dated until", because
a passage found by its text has no date of its own; "Said since" and "Said until" are unchanged. A
blank `passages` value falls back to the default, as `limit` does, where it had been a 500; a value
that is not a number is a 400.

**`cli.py`** has help for `--text`, `--passages`, `--by-relevance` and `--with-quoted-copies`.
**`saved_queries.py`** reads `passages` and `by_relevance` as settings and writes neither.

The suite went from 5,099 passed (the baseline) to the builder's first `make test` line, `5148
passed, 31 skipped, 4 xfailed in 110.41s`, exit 0; after the review's fixes the fix agent's last
line was `5171 passed, 31 skipped, 4 xfailed in 127.39s`, exit 0 (neither re-run by the docs pass).
The new tests include the quoted-copy rule on
the Outlook header block as well as the plain reply, the passing-on guard (a PDF a person forwarded
is not that person's words: `--said-by ralf --text Nebenkostenabrechnung` finds nothing), and
`from_transcript` on a record read from a voice-note transcript.

## What the review found

The first review of the module found six defects; each was fixed in the working tree, with a test
in `tests/test_query_text.py`.

- **F1. Text, a person and a record-only filter widened the result.** `--text` with `--said-by` and
  `--kind` found a unit through a passage of the person and a record of another kind. Now one
  record must satisfy everything (`_records_alone`): passages are not searched and a note says so.
  A hit is lost by design: a passage of Anna's holding the word, next to a record of hers that does
  not hold it, is not found when a record-only filter is set.
- **F2. Passages without `said_at` were dropped silently under a said-at filter.** They are now
  counted: `passages_said_at_unknown`, with a note.
- **F3. The no-FTS5 fallback read different text than FTS5.** It read the stored passage text, not
  what the FTS row holds, and compared with `LIKE`. It now registers `match_tokens` and
  `passage_tokens` and matches with `instr` over the same tokens.
- **F4. No NFC normalisation.** A decomposed word typed or pasted was not the composed word stored.
  The query is read in NFC.
- **F5. A NUL character gave HTTP 500 in the workshop.** Control characters are dropped from the
  query before it reaches FTS5.
- **F6. A very long term raised.** `LIKE` has a pattern-length limit; `instr` has none.

The verifier measured the fixed module. An 834-query matrix per index (702 in the records-alone
case) found 0 widenings and 0 lost hits; the 570-query comparison of FTS5 against the fallback gave
526 the same, 44 where the fallback finds more and 0 where it finds less; 1,523 fuzz inputs gave 0
errors.

Three later items came from the fix round and were fixed too:

- **N1. The unresolved-person note counted passages that were not searched.** In the records-alone
  case `_literal_passages` now returns None, so the note counts none (test
  `test_the_unresolved_note_of_a_records_alone_query_counts_no_passages`).
- **N2. Format characters in a query word.** A soft hyphen or zero-width space typed in "Miete" kept
  it from matching. `_cleaned` now drops Cf as well as Cc (tests
  `test_a_soft_hyphen_or_zero_width_space_typed_is_no_part_of_the_word`, with and without FTS5).
  Stored text that itself holds such a character is not repaired: `unicode61` and the fallback's
  token rule both read it as a separator, so the two agree, and matching it would need a fold at
  index time, a schema or `INDEX_VERSION` change. Reasoned from the code, no test.
- **N3. The fallback read every unit's metadata subject, FTS5 only an analysed unit's.** The
  fallback's unit select now keeps `analysis_state = 'analysed'` (test
  `test_an_unanalysed_unit_s_metadata_subject_is_no_text_with_or_without_fts5`). Narrowed, not exact:
  it still reads `units.subject`, which prefers the metadata subject, where FTS5 holds
  `analysis.subject`, so an analysed unit whose two subjects differ can still disagree; closing that
  needs a stored column. `match_fold` is documented as an approximation of `unicode61`: NFKD also
  folds compatibility forms and every combining mark is stripped.

**Not checked.** Whether each new test fails without its fix was not re-checked by the verifier (the
fix agent saw each fail before its fix). The workshop was not run in a browser. Fallback speed on a
large index was not measured. `--date-check` (confirmed, absent, contradicted) and `--verified-only`
were not exercised with data that narrows. Whether any rendered note mentions passages in the
records-alone case beyond the one tested was not checked.

## What it deliberately left alone

- **No schema change.** `INDEX_VERSION` stays 16 and no rebuild is needed; the module reads rows
  wave 129 wrote. It does not touch `build.py`. The builder timed a rebuild on the gate archive
  (10,251 units) before and after: 17.2 to 19.2 s before, 17.9 to 18.4 s after, three runs each, the
  same 48.4 MB file; that is noise, not a change.
- **Stemming.** Prefixes cover "Zahlung" and "Zahlungen"; "Kosten Schule" finds "Kosten der Schule"
  because the words are ANDed within a row rather than a phrase. A form that changes its stem
  (a plural vowel, a past participle) is still missed. Words inside compounds are module 8.
- **`about` on passages.** Scanning every passage for every alias is the expensive half of feature
  40's `about`; records keep it.
- **`passages_said_at_unknown` in the workshop.** The JSON carries it; `serve/static/query.js` does
  not show it (it reads `said_at_unknown`, `role_coverage` and `minimum_grade`, and no key of this
  name). The note about it does reach the page, which joins `notes` into its meta line.
- **The marks.** Text output does not print "from a transcript" or "possibly not speech" on a
  passage's line yet: the JSON carries both and the summary counts the suspect ones. That, `report`,
  `render` and the audio player are module 7.
- **`--said-to` through `people.json` merges across conversations** reads the conversation's
  members by the rule role rows use; it was not tested with merges that span conversations.
- **Saved queries are not migrated.** See [`UPDATING_ARCHIVE.md`](../../UPDATING_ARCHIVE.md): a saved
  `text` is read by today's syntax, so the same question can find more units and, with a person or a
  said-at bound, fewer.

**Not verified.** The no-FTS5 path was exercised by patching `has_fts5` to false, not on a SQLite
built without FTS5. The workshop JavaScript ran through the node harness, not a browser. Nothing was
run on a real archive. Row counts of the two timed indexes were not compared (no `sqlite3` binary
where it was built).
