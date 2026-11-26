# Bugs — Analysis

Findings scoped to the typed fact-extraction stage — the `analysis/` package (`schema.py`, `store.py`, `verify.py`, `render.py`, `analyzers/`) that produces and renders `analysis.json`. Part of the bug tracker split described in
[`docs/bugs/README.md`](README.md) — see that index for the full status/severity summary
across all areas and for the cross-area "Recurring patterns", "Suspected but unproven",
and "Cleared" sections. Bug numbers are preserved from the original audits and are not
renumbered here; within a status/severity group they appear in numeric order.

**In this file:** Fixed: 30 · Closed: 3 · **Total: 33**

---

## Fixed

### High

#### 144. `corpus report` ran out of memory on a file whose name ends in a date

**Severity:** High · **Status:** Fixed ([wave 145](../waves/145-a-date-in-a-file-name-was-counted-as-copies.md)) · **Location:** `src/email_to_disk/archive/leftovers.py` — `_reexport_copies`, found 26 November 2026 on the owner's archive

`corpus report` grew past 25 GB and never finished; the owner's Ctrl-C traceback ended in
`_reexport_copies`, line 121. A free, read-only command was unusable on a real archive.

`_COPY_NAME` matches any attachment whose name ends in `_<digits>`, and for each such file the scan
built the list of every name `stem_2 … stem_<number-1>` to look for an earlier copy. A name carrying
a date or a long number (`Rechnung_20240115.pdf`, `IMG_20231231_235959.jpg`) made that list about
20 million strings, for each such file. Memory and time followed the number in the name, not the
size of the folder. Introduced in [wave 116](../waves/116-what-each-module-left-was-still-on-the-list.md)
(commit f40ddd0, module 7, the leftovers scan); it never showed on the synthetic mailbox, whose
copies are `_2`.

The only caller of `scan_unit` is `build_report` (`analysis/report.py`), reached from `run_report`,
so `corpus report` and `report --json` were the commands affected; no other command scans.

**Fix.** `_earlier_names` looks only at the folder's own files: the unnumbered name first, then
`stem_K` ascending for 2 <= K < number, in the writer's spelling (no leading zeros). The result is
identical for every case the old code could finish. Pinned by
`tests/test_m7d_leftovers.py::test_a_number_in_a_file_name_is_not_a_copy_count` (5-second budget;
under the old code it raised `MemoryError` with a 4 GB limit) and
`test_a_numbered_copy_is_compared_against_the_earlier_numbered_files_only`.

#### 105. The prompt's output example contradicts the schema

**Severity:** High · **Status:** Fixed ([wave 117](../waves/117-the-example-contradicted-the-schema-and-a-paid-payment-stayed-owed.md); the parser half, [wave 86](../waves/86-a-one-letter-change-was-still-a-verified-quote.md)) · **Location:** `src/email_to_disk/prompts/structured_system.md` — `<output_format>`; `src/email_to_disk/analysis/extraction_schema.py`; `src/email_to_disk/analysis/serde.py` — filed from the [28 September review](../AUDIT-2026-09-28.md#rv2) (RV2)

The example showed a flat `quote`, no `actors`, no `confidence` and `due_date`, and said "Output
ONLY the keys shown"; the grammar requires `actors`, `confidence` and `source{file,quote}`.
Wherever constrained decoding is off (Ollama's fallback tiers, oMLX with `enable_thinking`,
`--explain`), a response that followed the prompt parsed to `quote=""`, so every record was
unverified and hidden. Nothing told the model what `actors` means.

**Fix.** Wave 86 made the parser accept the flat shape. Wave 117 made the example the schema's own
shape (`source: {file, quote}`, `due`, `actors`, `confidence`, participants with `role`), with the
three outcome fields, and a test compares the example's keys with the grammar's
(`tests/test_m9a_prompt_batch.py`), so the two cannot drift apart again. The prompt now says what
`actors` is (the people a record is about, never who wrote it) and what a document's participant
roles mean. The defect was in the prompt text and is gone from it. How a model behaves under the
corrected prompt is [bug 106](analysis.md)'s and the fact tests' measurement, not this entry's.

#### 106. A mail reply's quoted history is inside the extraction region

**Severity:** High · **Status:** Fixed — built in [wave 117](../waves/117-the-example-contradicted-the-schema-and-a-paid-payment-stayed-owed.md), measured in [wave 122](../waves/122-the-model-read-the-direction-backwards.md) · **Location:** `src/email_to_disk/analysis/quoted_readings.py`; `src/email_to_disk/analysis/pipeline.py` (`model_input`); `src/email_to_disk/analysis/context_block.py` — filed from the [28 September review](../AUDIT-2026-09-28.md#rv4) (RV4)

The other party's quoted sentence can be extracted from a reply, passes verification, and is filed
under the replier's unit and date, then again under every later reply that quotes it. A chat
carries the previous burst as a context block; mail had no equivalent. The review confirmed the
boundary admits it; whether a given model takes the bait was not run.

**Fixed.** The index attributes a record read from quoted history to its own author, and
hides a copy whose original is in the archive
([feature 40](../features/40-who-said-it-and-when.md)). Since wave 117 the model is not asked
about that history either: `pipeline.model_input` moves a quoted block whose original is in the
archive into the reference-only context block a chat's previous burst uses
(`quoted_readings.archived_quotes_as_context`, feature 40's decision 2). A block whose original is
absent stays extractable, a forward is never lifted, and `message_body.txt` and verification are
untouched. Pinned by `tests/test_m9b_quoted_history_as_context.py`.

**Measured (wave 122).** The acceptance check was the two fixture groups: fixed when
`quoted_original_in_archive` never quotes from history and `quoted_original_absent` still does. On
the owner's run (local model, 21 November) the first failed before module 9 and passed after it,
and the second passed in both arms. That is one run of one model; a model or prompt change
measures it again through the same two groups.

**Fixed first.** [Bug 91](analysis.md), the verifier reading `>` markers (wave 111).

### Medium

#### 107. An event's date is never checked against its quote

**Severity:** Medium · **Status:** Fixed ([wave 113](../waves/113-a-date-its-own-quote-contradicted-was-filed-anyway.md)) · **Location:** `src/email_to_disk/analysis/verify.py`; the forms of date read are in `src/email_to_disk/analysis/quote_dates.py` — filed from the [28 September review](../AUDIT-2026-09-28.md#rv5) (RV5)

Verification checked that the quote occurs in the source, and nothing checked the `date` the model
attached to it. An event quoting "am 12.07.2024" with `date=2024-12-07` was verified, and was
filed under December.

**Decided, 15 November** (the owner, all three as recommended): only a contradiction is flagged; a
contradicted date files as undated, and the event stays, verified; the forms read are digit dates
and German and English month names, from lists kept out of `verify.py`, and a slash date never
flags.

**Fix.** `verify_analysis` sets `Event.date_check` on every event, verified or not, to
`confirmed`, `contradicted` or `absent` (`""` means never checked: a file stored before the
check). `quote_dates.date_check(date, quote)` reads the dates the quote states and compares them
at the event's precision on the parts both state: a `2024-07` event is confirmed by "12.07.2024",
and a `2024` event shares nothing with "12.07." and is `absent`. A date joined to another by a
range or a list ("12.-14.07.2024", "3., 4. und 5. Juli") can confirm and never contradicts, and a
two-digit year is read as no year. The verdict is never changed. `schema.filed_date(event)` is
the date an event is filed under, `None` for a contradicted one, and every place that files or
sorts uses it: the unit summary and the timeline (`render.py`), `report`'s unanswered and overdue
obligations (`conversations.py`), and the index (`all_events.date_filed`, wave 113's
`index/dates.py`). A contradicted date is shown with `⚠️ contradicts its quote`
(`schema.CONTRADICTED_DATE_MARKER`), `query --date-check contradicted` lists them, and `report`
counts them and the dates never checked. A date a human amended (`review.py`) resets the check to
`""`, so the model's verdict is not shown on the human's date. `date_check` is in the stored
schema (`ANALYSIS_JSON_SCHEMA`) and not in what the model answers in, so `prompt_id` is
unchanged. Pinned in `tests/test_quote_dates.py`, `tests/test_index_dates.py` and
`tests/test_report.py::test_dates_count_a_contradicted_date_and_one_never_checked`.

**Not measured.** How often the owner's archive holds a contradicted date is not known; no real
data was used. A quote that names a reference date beside the event's own ("on the letter of
12.07.2024, the reply is due 14 days later", the model dating the deadline) is read as a
contradiction, and is filed as undated.

#### 108. A partial date counts as overdue from the first day of its period

**Severity:** Medium · **Status:** Fixed ([wave 113](../waves/113-a-date-its-own-quote-contradicted-was-filed-anyway.md)) · **Location:** `src/email_to_disk/analysis/conversations.py`; `src/email_to_disk/index/query.py` — `_is_overdue` — filed from the [28 September review](../AUDIT-2026-09-28.md#rv7) (RV7)

With `as_of=2024-07-02`, both `2024-07` and `2024` were overdue, although neither period had
ended. `query --unanswered` compared the same way.

**Fix.** `conversations.period_over(date, today)` cuts at `schema.exclusive_after`: a month is
overdue from the first day of the next, a year from the next 1 January, a day from the next day as
before. `report`'s overdue obligations and `query`'s `⏰ overdue` both call it, so the two agree. A
contradicted date ([bug 107](analysis.md)) is never overdue. Pinned in
`tests/test_conversations.py::test_a_date_is_overdue_only_after_the_period_it_names` and
`tests/test_index_dates.py::test_unanswered_marks_a_period_overdue_only_after_it_ends`, whose
four mid-period cases fail on the old code.

#### 142. A request the model wrote only as an action item never became an obligation

**Severity:** Medium · **Status:** Fixed ([wave 123](../waves/123-a-request-lived-only-as-a-to-do.md)) · **Location:** `src/email_to_disk/analysis/analyzers/structured.py` — `requests_for_action_items`, called in `StructuredAnalyzer.analyze`; `src/email_to_disk/analysis/schema.py` — `Event.added_from` — found on 21 November in the owner's measurement of module 9 ([wave 122](../waves/122-the-model-read-the-direction-backwards.md))

Rule 5 of the prompt says a request that becomes an action item is still a `request` event. The
fixture sentence "bitte senden Sie mir bis zum 12.02.2024 die unterschriebene
Einverständniserklärung" lost its `request` event on the owner's runs: the mail group in 3 of 3
runs at `d0fa110` and 1 of 2 at `8d6e18a`, the WhatsApp group in 0 of 3 and 2 of 2. Before module
9 neither lost it, in one run each. The one run whose records were printed shows the model wrote
the sentence as an action item and nothing else. The
only prompt change between `d0fa110` and `8d6e18a` was a payment sentence, and it moved the
WhatsApp group from always kept to always lost. An action item takes no part in obligations, so
such a request was never listed by `--unanswered` and never paired with its answer.

**Fix (decided 21 November).** After the merge, the analyzer adds a `request` event for each
action item whose quote no event's quote contains or is contained in. It takes the action item's
quote, due date, description and owner, and `added_from = "action_item"`. An event of any kind on
the sentence stops it: a payment asked for by a command is already an obligation. Verification
checks the added quote like any other. `parse_extraction` clears `added_from` on the model's
records, the summary marks an added one `_(added from an action item)_`, `summarize` prints how
many it added, and the bench counts them per group. Pinned by
`tests/test_requests_from_action_items.py` and
`tests/test_m9d_fixtures.py::test_a_request_the_analyzer_added_is_counted_and_shown`.

**Not fixed:** the model's own rate. A group can now pass on an added request, so the bench's
`added from action items` line, not the verdict, says how often the model skipped the rule.

### Low

#### 110. The schema 2→3 migration stamps `overlap=1.0` on records the pre-bug-20 matcher verified, and nothing prompts `reverify`

**Severity:** Low · **Status:** Fixed ([wave 113](../waves/113-a-date-its-own-quote-contradicted-was-filed-anyway.md)) · **Location:** `src/email_to_disk/analysis/store.py` — the 2→3 migration — filed from the [28 September review](../AUDIT-2026-09-28.md#rv10) (RV10)

A record verified by the fuzzy matcher that [bug 20](analysis.md) replaced was migrated as an
exact match, and an archive holding such records was not told to run `reverify`.

**Fix.** The migration marks every record's overlap unmeasured, so a verified one keeps its
verdict and claims no exact match. Loading a file that holds a verified record with an unmeasured
overlap prints, once per run, that `corpus reverify` re-checks them without the model. It is read
from the content, not from the migration, because loading upgrades the file in place and the next
run would otherwise never hear of it; `reverify` itself loads without the reminder, and the
records it measures stop it. Pinned in
`tests/test_analysis.py::test_loading_pre_bug_20_verdicts_says_once_per_run_to_reverify` and
`::test_reverify_measures_migrated_verdicts_and_the_reminder_stops`.

### Medium

#### 91. A quote that runs across two `>`-quoted lines verifies only as a near miss, because the verifier reads the markers

**Severity:** Medium · **Status:** Fixed ([wave 111](../waves/111-the-text-the-model-read-was-not-the-text-that-was-there.md)) · **Location:** `src/email_to_disk/analysis/verify.py` — `_check` (line 600) calls `match_quote` (lines 234-256), which decides with `occurs_normalised` (lines 259-272) — found while building [feature 40](../features/40-who-said-it-and-when.md)'s attribution, which finds the same quote through `Span.plain` ([wave 95](../waves/95-the-record-knew-who-sent-the-message-not-who-wrote-the-sentence.md))

**Mechanism.** `_check` gives `match_quote` the file as `load_unit` read it, `>` markers included. `normalise_for_matching` folds Unicode form, hyphenation, typographic punctuation, whitespace and capitalisation, and does not remove quote markers. A quote that runs across two quoted lines is therefore not a substring of the file: the file has `> ` between "juni" and "am". So `occurs_normalised` is False and `needle in haystack` is False. Then `_near_miss_contains` aligns by `\w+` words, and a `>` is not a word, so the same words in the same order, with identical digits and a character ratio of at least 0.92, is `near-miss`.

Attribution has the marker-free reading. `Span.plain` is a span's text "without what a mail client added to it - the `>` markers of a quoted block - so a quote that runs across two quoted lines is still found" (`archive/envelope.py`), and `SpanIndex.holding` (`analysis/attribution.py`) searches it. The verifier does not use it.

**Evidence.** Synthetic body, no archive involved:

```
match_quote("ich habe die Miete fuer Juni am 05.06.2018 ueberwiesen",
            "Ok.\n\nAm 07.06.2018 um 10:00 schrieb Anna:\n> ich habe die Miete fuer Juni\n"
            "> am 05.06.2018 ueberwiesen.\n")
-> "near-miss"            (overlap 0.537, grade near_miss)
```

The same quote against the body with the markers removed, or with the sentence on one quoted line, returns `""`: verified. A shorter quote across the same two lines (`"Juni am 05.06"`, 13 characters) is under the near-miss floor of 24 characters, so it fails as plain `quote`, overlap 0.692, grade `unsupported`.

**Effect.** A verbatim quote from quoted history that wraps is stored `verified: false` with reason `near-miss`, graded `near_miss` ("check the original"), or `unsupported` when short. It is not lost. It is dropped by `--verified-only` and by `query --unanswered`'s default floor (`--grade verified`), and shown marked `~` elsewhere. Plain-text mail wraps long lines, so every quoted sentence that wraps is affected. The index can say who said it (feature 40 locates the quote and names its author) while the verifier will not call it verbatim. The next prompt batch does not remove this: a quote whose original is not in the archive stays extractable (feature 40, decision 2), and that only copy fails to verify when it wraps.

**Not a regression.** `verify.py` as of `f80dafa`, the commit before feature 40's first, loaded by path and called with the same arguments, returns `'near-miss'`. Feature 40's two changes to the file keep the rule: `e43fec2` factored `occurs_normalised` out of `match_quote`, and `d2b7787` made its word-boundary check a scan, which `test_the_boundary_scan_agrees_with_the_regex_rule_it_replaced` pins against the regex it replaced.

**What it contradicts.** The verifier's own statement that a verbatim match on word boundaries verifies (`verify.py` module docstring, rule 1) is true of the text it is given and false of what a reader sees: the sentence is verbatim in the message. And [feature 40](../features/40-who-said-it-and-when.md) decision 2, which keeps the only copy of a quoted record shown and extractable.

**Fix, as options.**

- **Verify a mail body against its spans.** For a mail unit's `message_body.txt`, also try the `Span.searchable()` texts of `quoted_history.mail_spans` (each span's text and its `plain` form), the way `SpanIndex.holding` finds a quote. Each span is one author's text, so this cannot join a sentence of the replier's own to the first line of the history. Recommended: verification and attribution then ask one question of one reading.
- **Strip a leading `>` run from every line before matching.** Smaller, does not reuse the cutter, and does join the last line of the replier's own text to the first quoted line into one "verbatim" quote. Not recommended.
- Must not change: only a verbatim, word-boundary match verifies, and a near miss never does; the exporter keeps its `>` markers in `message_body.txt`, which the model reads and the cutter needs; `occurs_normalised` stays the one rule; the near-miss floor; `verify.py` stays language-neutral.

**Acceptance check.** Tests in `tests/test_verify_strict.py` that assert, through `verify_analysis` over a mail unit with the body above: the event quoting `ich habe die Miete fuer Juni am 05.06.2018 ueberwiesen` is stored `verified=True, overlap=1.0`; the same quote with one character changed across the two lines stays unverified; and a quote that joins the last line of the replier's own text to the first quoted line does not verify. Run `uv run pytest -q tests/test_verify_strict.py tests/test_attribution.py`. An existing archive takes the fix with `corpus reverify`, then `render` and `index`: no model calls.

**Guardrail.** Reproduce with the call above and `make test`. Do not run `summarize` or `reverify` over a real archive for this.

**Fixed** (13 November 2026), by the recommended option, one span at a time. `analysis/quoted_readings.py` gives, for a mail unit's `message_body.txt` only, the marker-free text (`Span.plain`) of each quoted block that `quoted_history.mail_spans` cuts, the cutter attribution uses. `_check` looks for a quote the file's text does not hold in each of those texts, by the same rule (`occurs_normalised`). Only the verdict can come from them: a quote found in none keeps the reason and overlap the file gives, so near-miss and partial-word grading, the digit rules and the near-miss floor are unchanged. Because each block is searched alone, a quote joining the replier's line to the quoted line below it still fails. The block's text begins with its attribution line ("Am … schrieb Anna:"), as the cutter assigns it, so a quote running from that line into the first quoted one verifies, as attribution already finds it. Summarize and `reverify` both pass the readings. So does every place that checks a quote a person added (`corpus correct --add`, `review`, `render`, `report` and `index`), through `verify.quote_occurs_in_file`, so the operator and the verifier cannot disagree. Pinned in `tests/test_verify_strict.py` and `tests/test_verify_added_quotes.py`. An existing archive takes it with `corpus reverify`, then `render` and `index`.

#### 109. The merge dedupe key includes the model's `precision`, so one fact from two chunks stays two records

**Severity:** Medium · **Status:** Fixed ([wave 111](../waves/111-the-text-the-model-read-was-not-the-text-that-was-there.md)) · **Location:** `src/email_to_disk/analysis/analyzers/structured.py` — the merge's dedupe key — filed from the [28 September review](../AUDIT-2026-09-28.md#rv8) (RV8)

The same fact extracted from two chunks with different `precision` survives the merge as two
records. Verification then makes them identical, and the unit stays an `--only-repair` target
indefinitely.

**Fixed** (13 November 2026). `precision` is no longer part of `event_key`: it is a claim about `date`, which is. The merged record keeps the precision its date supports (`precision_for(date)`), whichever chunk carried it, and never "the finer one": a `day` on `2024-07` is a day no text gave. Nothing stored is keyed on `event_key`: `relations.json` keys on unit path and ordinal. Pinned in `tests/test_structured_merge.py`, including `summarize --only-repair --force` clearing a stored pair. A unit already stored with such a pair stays a repair target until it is analysed again, which module 9's re-run does for every unit; `reverify` does not collapse it, because bug 51 keeps stored duplicates as the `--only-repair` signal.

#### 137. A context marker's words inside a chat message moved the block the model may not extract from

**Severity:** Medium · **Status:** Fixed ([wave 111](../waves/111-the-text-the-model-read-was-not-the-text-that-was-there.md)) · **Location:** `src/email_to_disk/analysis/context_block.py` — `split_context`; `src/email_to_disk/archive/chat_spans.py` — `_lifted` — found while escaping header-shaped lines for [bug 129](index-and-chat.md)

**Mechanism.** A chat burst opens with the previous burst's last messages between two marker lines, `--- earlier context, for reference only ---` and `--- this segment begins here ---`, and the prompt tells the model to extract nothing above the second. `split_context` found both with `str.find`, anywhere: the first within 2,000 characters, the second anywhere after it. `chat_spans._lifted` did the same on its own. So a message whose text held a marker's words, on a line of their own or in the middle of one, was taken for a boundary.

**Effect.** In a burst without context, such a message lifted a block that does not exist: everything above it was handed to the model as reference only, and its records were not extracted. In a burst with context, an end marker inside a context message ended the context early, so the rest of the context became extractable in a second burst (shown by the tests at prompt level; whether a model then recorded it twice was not measured).

**Not a regression.** The substring search is as old as the context block.

**Fixed** (13 November 2026). A marker counts only as a line of its own (trailing whitespace allowed, as every line reader of a body already strips it). `context_block.context_bounds` is the one locator, and both `split_context` and `chat_spans._lifted` take the block from it, so the text the model may not extract from and the spans marked reference-only are the same text. The importer escapes a marker line inside a message with a backslash (bug 129's escape), so a marker in a message is never a line of its own in a body written from now on. Pinned in `tests/test_context_block.py`: a frozen copy of the old function splits every body the current `render_segment` writes exactly as the new one does, and the old one gets the marker-in-a-message cases wrong where the new one gets them right. A body written before keeps an unescaped marker line until `import-chat --refresh --reparse`.

### High

#### 54. The extraction schema bounds how many records may come back, and not how long any of them may be

**Severity:** High · **Status:** Fixed · **Location:** `src/email_to_disk/analysis/schema.py` — found in the owner's 1,384-unit run, two units lost at 436s and 535s

Two units failed with `finish_reason='length'` after 8,192 generated tokens and ~17,000 characters
of partial JSON. The truncation message says there are two causes with opposite remedies — a model
repeating itself, or a genuinely long response — and leaves the reader to work out which. **Here it
is measurably the first, and the numbers say so without another run:**

| | tokens |
|---|---:|
| a response filling *every* schema limit (25 events, 15 action items, 20 participants, each with a quote) | **5,450** |
| `llm.num_predict` in force | **8,192** |

The cap is **1.5x the largest response the schema can legitimately contain**. A run that reaches it
has produced more than the schema permits — which is only possible in one way.

**Constrained decoding was on and did not prevent it.** `llm.enable_thinking` is `False`, so
xgrammar was active (this is *not* [bug 49](llm.md) again). The grammar enforces `maxItems` —
`MAX_EVENTS`, `MAX_ACTION_ITEMS`, `MAX_PARTICIPANTS` — and **there is not one `maxLength` in the
entire schema**. So the structure is bounded and every string inside it is not: a model repeating
itself inside a single `quote` or `description` stays grammar-valid for as long as it is allowed to
generate. The only thing that stops it is `num_predict`, which is a budget, not a rule.

That is the gap worth naming. Constrained decoding is trusted here to make a class of failure
impossible rather than merely detectable — that is the whole argument of
[`docs/backends.md`](../backends.md) — and it does, for structure. For content it never had
anything to enforce.

**The fix is `maxLength` on the string fields**, chosen from what a real record needs rather than
from what feels safe: a `quote` is a verbatim span, a `description` is a sentence or two, a `gist`
is one or two sentences. The grammar then *cannot* run away, and truncation stops being a thing to
diagnose after paying 500 seconds for it.

**It changes `EXTRACTION_JSON_SCHEMA`, and therefore `prompt_id`**, so it marks every stored
analysis stale — which puts it in the batch described in [`docs/DECISIONS.md`](../DECISIONS.md)
rather than on its own. Note the interaction with `--only-kind`: the two units that failed have no
stored analysis at all, so a kind-restricted re-run will not reach them. They need
`--redo-changed-prompt` or a targeted `--dir`.

**Not the fix:** lowering `num_predict`. It caps the waste and loses the same two units slightly
sooner. Nor is raising it — 8,192 is already 1.5x what the schema can hold.

**Fixed: every model-authored string is bounded.**

Seventeen `maxLength` constraints across the extraction schema, **chosen from measurement**. These
are the lengths real records actually reach across 3,778 events in the owner's archive, and each
bound sits roughly 2–4x above the observed maximum:

| field | median | p99 | observed max | bound |
|---|---:|---:|---:|---:|
| `quote` | 86 | 433 | 1,160 | 2,000 |
| `description` | 78 | 190 | 274 | 1,000 |
| `gist` | 158 | 369 | 479 | 2,000 |
| `subtype` | 11 | 34 | 51 | 120 |
| `actor` | 11 | 33 | 60 | 150 |
| participant `name` | 12 | 39 | 97 | 200 |
| `address` | 27 | 75 | 175 | 320 |

Deliberately generous: the bound exists to make a runaway impossible, not to shape a record, and one
that clipped a legitimate quote would trade a rare loud failure for a frequent silent one.

**What it does not do**, stated so nobody reads more into it: `maxLength` does not by itself
guarantee a response fits `llm.num_predict` — 25 maximal events still would not. What it removes is
the *unbounded* case, where one field grows without limit. A response that reaches the cap now has
to do it with many individually plausible records, which is a different and far rarer failure.
`worst_case_response_tokens()` remains the check for the other half and deliberately still models a
realistic full response rather than these ceilings.

A test enforces the rule by walking the schema: every string property without an `enum` must carry a
`maxLength`. The gap it immediately found was the participant `quote`, which is a flat string on the
participant object rather than a nested `SourceRef` and so was missed by hand.

#### 55. The prompt fingerprint covered the system prompt and the schema, and not the template between them

**Severity:** High · **Status:** Fixed · **Location:** `src/email_to_disk/analysis/prompts.py` — found while measuring [feature 13](../features/13-chat-exports-as-a-source.md)'s overlap fix

Moving a chat's carried-over context *outside* the BEGIN/END markers that rule 1 restricts
extraction to is a change in what the model may extract from. The benchmark measured it and
reported:

> *Nothing in the stamp differs: same prompt, same schema, same settings.*

It was right, and that was the bug. `prompt_id` digests `extraction_schema_id()` plus **the system
prompt** — and `structured_extraction.md`, the template carrying the body, the markers and any
instruction attached to them, was in neither half. So the change asked the model something
materially different while every stored analysis kept looking current, and
`--redo-changed-prompt` had nothing to offer.

**This is [bug 46](#) one file over**, and the docstring that fixed 46 predicted it in the general
case: *"the bug was a forgotten ingredient, and an ingredient that must be remembered at three call
sites will be forgotten again."* It was forgotten again — not at a call site, but as a second
ingredient nobody had listed. [Feature 7](../features/07-externalise-prompts-and-templates.md)
specified the fingerprint as covering "the template *before* substitution, the variable names, and
the JSON schema"; two of the three were built.

**Fixed** with `template_id()`, folded into `prompt_id` centrally for the same reason the schema is
— before substitution, so a resolved prompt (which differs per message and answers nothing) and a
whitespace edit (which would invalidate an archive for nothing) both stay out of it. Deliberately
over-broad: a strategy that does not use the extraction template still has its analyses marked stale
when that template changes. Over-broad costs a re-run; under-broad tells the archive a stale
analysis is current, and this codebase has now paid for that twice.

**Why no run caught it.** Nothing can observe a re-run that fails to happen. Both this and bug 46
were found by reading a specification against the code — 46 deliberately, 55 by accident, because an
instrument said "no change" about a change that was staring at it.

---

#### 51. A repeated record is never deduped in a single-chunk message, and the repetition crowds out the rest

**Severity:** High · **Status:** Fixed · **Location:** `src/email_to_disk/analysis/analyzers/structured.py`, `src/email_to_disk/llm/chunking.py` — found by the owner in an `email_summary.md` from the 422-message run

`merge_results` deduplicates records; `reduce_all` returns a lone item **untouched**:

```python
if len(items) == 1:
    return items[0]
```

That shortcut is correct for *merging* — there is nothing to merge one item with — but
`merge_results` carries a second responsibility, and dedupe is needed whether or not a second
chunk existed. **A single-chunk message is the common case**, so for most of an archive the
model's raw output was stored verbatim.

The reported message: **25 events collapsing to 7 distinct records, one of them repeated 19
times, and 15 action items collapsing to exactly 1.** Both numbers are the schema's own caps
(`MAX_EVENTS`, `MAX_ACTION_ITEMS`), so the model repeated itself until it ran out of permitted
slots — and the rest of the message was never extracted, because there was no room left to
extract it into.

**Nothing downstream could see it.** Every duplicate verifies, because the quote genuinely is in
the source; the message scored 40/40 verified with a 0% drop rate. Verification checks that a
claim matches its source, not that the archive contains it once. This is the same shape as
[bug 50](extraction.md): a record that is individually valid and collectively wrong.

**Fixed in two parts.** `merge_results` is now applied unconditionally to the final result, so
dedupe no longer depends on how the message happened to chunk. And the collapse is **printed**
when it happens, because deduping hides the symptom without recovering what it cost — a model
that spends 19 of its 25 events on one fact has not read the rest of the message, and only the
raw-versus-deduped counts show that.

**Not fixed retroactively.** Analyses already written keep their duplicates. `report` shows
how widespread it is; `summarize --only-repair --force` re-runs those units without
`--force` over the rest of the archive ([wave 58](../waves/58-the-listing-was-not-a-people-file.md)).

**Still open: why the model repeats.** Repetition penalties are pinned neutral, deliberately —
[wave 14](../waves/14-the-instrument-was-wrong.md) found `qwen3.5`'s default `presence_penalty`
of 1.5 applied to grammar-constrained JSON, where repeated keys and closing braces are the format
rather than a flaw, so penalising them penalises finishing. A mild penalty might suppress this
loop, and might reintroduce that one; it is a change that needs
[`scripts/bench_prompt.py`](../../scripts/bench_prompt.py) and a baseline, not a guess.


### Critical

#### 20. The fuzzy quote-verification fallback accepted fabricated quotes, including flipped negations and altered amounts

**Severity:** Critical (was) · **Status:** Fixed, verified in current source

The old fallback (`_fuzzy_contains`) scored scattered character coverage against a window three times the quote's width, accepting at ≥0.92 — small enough that inserting "nicht", changing `1.250,00` to `9.250,00`, or stitching two unrelated words together all cleared the bar.

Current source (`analysis/verify.py`) replaces this entirely with a word-alignment near-miss check: `quote_occurs` (`:120`) → `_near_miss_contains` (`:139`) → `_words_align` (`:205`, same word count and order required) → `_within_one_edit` (`:221`, at most one word may differ, by at most one character, with digits matched exactly). All four original false-positive cases are now rejected:

```
negation flipped ("...nicht faellig")   -> rejected
amount 1.250 -> 9.250                   -> rejected (digits compared exactly)
date 15 -> 16 Juli                      -> rejected (digits compared exactly)
stitched far-apart words                -> rejected (word order/count no longer satisfied)
```

Verbatim, reflowed-whitespace, and case-changed quotes are still accepted — no recall was lost tightening this. Probe: `probe-analysis/p2_verify.py`, `p3_verify_quant.py` (adapted).

#### 22. `merge_results` deleted genuinely distinct events that shared a date, kind, and description

**Severity:** Critical (was) · **Status:** Fixed, verified in current source

The dedupe key used to be `(date, kind, normalised description)` — excluding the quote, amount, and actors — so two different payments on the same day with a generic model-written description ("Zahlung geleistet") collided, and the second record was destroyed with no count or warning.

Current source (`analysis/analyzers/structured.py:202`, `_event_key`) now includes the source file and the normalised quote (`normalise_for_matching(event.source.quote)`) in the key, plus `subtype`.

```
two events, same date/kind/description, different amounts and actors:
  merged events: 2   (was: 1, second event silently destroyed)
  kept: quote='Zahlung von 1.250,00 EUR an Mueller'
  kept: quote='Zahlung von 8.900,00 EUR an Schneider'
```

Both events now survive. Probe: `probe-analysis/p7_merge_verify.py` (adapted).

#### 23. `FutureSchemaVersionError`'s guard was defeated by its own caller: the file it refused to read got overwritten

**Severity:** Critical (was) · **Status:** Fixed, verified in current source

`load()` deliberately refuses a newer-schema file; `load_quietly` used to convert that refusal into `None`, and the pipeline treated `None` as "no analysis yet," re-ran inference, and called `store.save()` — replacing the newer file.

Current source adds `load_for_update` (`analysis/store.py:274`), returning `(analysis, writable)` so "absent" and "present but unreadable" are distinguishable. `analysis/pipeline.py:109-110` now checks `writable` and leaves the file untouched (counted as `skipped`, not re-analysed) when it's `False`; `load_quietly` (still `None`-collapsing) is only used by the read-only `render_mailbox` path now, never before a `save()`.

```
before: schema_version 999 (simulated future version), real content on disk
store.load_for_update(email_dir) -> (None, False)
"pipeline would SKIP this dir, not overwrite" -> confirmed
after: file on disk byte-identical to before   (was: silently downgraded/overwritten)
```

Probe: `probe-analysis/p11_future_overwrite.py` (adapted).

### High

#### 28. The fuzzy verification fallback no longer silently gives up on large documents

**Severity:** High (was) · **Status:** Fixed, verified in current source

The old 40-occurrence anchor budget was shared across all anchors and never reset; anchors were the quote's three *longest* words, which repeat throughout contracts, so the budget was spent on early irrelevant occurrences and the true match was never reached in a large document — the same quote verified differently depending purely on document length.

Current source (`analysis/verify.py`) ranks candidate anchors by **rarity** in the source rather than length (`_anchor_indices`, `:242`, `sorted((len(positions[token]), ...))`), and the `_MAX_ALIGNMENTS = 1000` budget (`:83`) is a local counter reset per `_near_miss_contains` call rather than a single global budget shared across all anchors.

```
95,659-char fixture, quote correct except one dropped character:
  verified against ONLY its own paragraph : True
  verified against the FULL document      : True   (was: False)
```

Same near-miss quote, same verdict regardless of document length. Probe: `probe-analysis/p4_anchor_budget.py`, `p4b_anchor_budget.py` (adapted).

#### 38. The `kind` vocabulary is not being used: 90% of events are `other` and `statement` is never emitted

**Severity:** High (was) · **Status:** Fixed, measured in a controlled experiment (single month, 40 messages, same corpus and model before/after — `gemma4:12b`, temperature 0, seed 0, `num_ctx` 32768) · **Location:** `src/email_to_disk/analysis/schema.py:649-652` (`kind`, which was a bare enum with no per-value descriptions), `analysis/analyzers/structured.py:73` (`SYSTEM_PROMPT`, whose rule 4 was the only instruction about the vocabulary anywhere), `analysis/schema.py:142` (`EventKind`)

Measured over the owner's most recent completed run at the time this entry was filed, 419 analysed messages and 1025 extracted events:

```
other         921   (89.9%)
decision       48
appointment    27
request        14
payment        11
deadline        2
commitment      2
statement       0
```

Nine out of ten events carried the escape hatch, and one member of the vocabulary was never emitted at all. `schema.py`'s own module docstring states the design intent this violated: "``EventKind`` is a small fixed enum - a controlled vocabulary is what makes filtering, dedupe, and constrained decoding reliable - with ``OTHER`` plus a free-text ``subtype`` as the escape hatch that keeps it general." An escape hatch taken 90% of the time is not an escape hatch; it is the default.

**Cause, verified by reading both sites.** The model was told what `other` is for and nothing else about the vocabulary. The JSON schema exposed `kind` as a bare enum — a list of eight strings with no `description` on the property and no per-value descriptions, in a file where neighbouring properties *do* carry descriptions (`date`: "ISO 8601 date, possibly partial…"; `subtype`: "Free-text refinement; only meaningful when kind is 'other'."). The single instruction about the vocabulary was rule 4 of `SYSTEM_PROMPT`, quoted verbatim:

> 4. Use the fixed 'kind' vocabulary. Use 'other' with a short free-text 'subtype' only when nothing else fits.

That sentence named exactly one member and explained exactly one member. Given eight labels of which one was documented and defined, the model took the one documented path — which was the behaviour observed. Note this was never a verification failure and never showed up in the drop rate: these events were correctly quoted and largely verified. The record was right about *what happened*; it was uninformative about *what sort of thing happened*.

**Fix and outcome, measured.** A controlled single-month experiment (40 messages) tested giving the
model per-value definitions for the vocabulary — the schema/prompt change proposed above — against
a baseline from the same corpus and model:

| | baseline | after |
|---|---|---|
| events | 116 | 191 |
| `other` | 97 (84%) | 5 (2.6%) |
| distinct `other` subtypes | 77 | 5 |
| appointment | 4 | 20 |
| statement | 0 | 78 |
| messages at 100% drop rate | — | 0 |

The fix worked, and it answers the entry's own open question about whether the vocabulary needed
extending: the baseline's 77 distinct `other` subtypes were scattered, not clustered, so the enum
was adequate all along — the fix was definitions, not more members. The 5 surviving `other` events
after the fix each occur exactly once, which is the escape hatch behaving as designed, not as a
default.

Two predictions made in advance were wrong, and are recorded because they are informative, not
because they flatter the fix:

- The event count was expected to fall (mislabelled events collapsing into fewer, more accurate
  ones). It rose 65% instead (116 → 191). The vocabulary's absence had been suppressing extraction
  outright, not merely misfiling it — a model with no definition of `statement` or `appointment`
  was declining to extract cases that fit neither label it understood, not silently mislabelling
  them as `other`.
- The verification rate was expected to hold flat (the fix touches classification, not quoting).
  It fell from 85% to 77% instead. `statement` and `decision` — the two kinds the fix newly
  unlocked in volume — are also the two hardest to quote verbatim (see the near-miss/fabrication
  breakdown in [feature 3](../features/03-graded-verification-outcome.md)), so extracting more of
  them cost verification rate. That is a real trade, not a wash.

**Caveat on comparing to the 11.4% mean per-message drop rate reported in
[feature 15](../features/15-report-command.md).** That figure was measured by the pre-entry-20
fuzzy verifier (entry 20, above), which accepted altered amounts and flipped negations as verified.
It is not a valid baseline for the 23% drop rate above (77% verified), which was measured by the
strict verifier entry 20 replaced it with. A higher drop rate against a stricter test is a better
result, not a regression — comparing the two figures directly would credit the old number with
accuracy it got from leniency, not from the model.

This closes the entry's cause and its open question. What it leaves open is downstream: the fix
increased the unverified count in absolute terms (45 of 191 events), concentrated in `decision` and
`statement`, which is the subject of [feature 3](../features/03-graded-verification-outcome.md)'s
graded-outcome proposal.

### Medium

#### 42. The catch-all moved again: `deadline` absorbed `request` and `payment`

**Severity:** Medium (was) · **Status:** Fixed, verified by measurement on the fact corpus

[Bug 39](#)'s sequel, and the third time this vocabulary has grown a catch-all. First `other` at
90%, then `statement` at 47%, now `deadline`. Measured on the new extraction fixtures
([feature 23](../features/23-fixtures-covering-every-fact.md)), qwen3.5 4-bit via oMLX with the
current prompt:

| fixture text | expected | got |
|---|---|---|
| "bitte senden Sie mir bis zum 12.02.2024 … zurueck" | `request` | `deadline` |
| "Rechnung 8842 ueber 12.480,75 EUR ist am 01.03.2024 faellig" | `payment` | `deadline` |
| "fiel gegen 15:00 Uhr im gesamten Gebaeude der Strom aus" | `other` | `statement` |

The pattern is that **an event carrying a date is classified by its date**. It corroborates a
measurement taken before these fixtures existed: across the 25 analysed fixtures, `deadline` was
14 of 25 events, more than every other kind combined.

Not all three are equally clear, and the entry is weaker if that is not said:

- **The payment is a genuine misclassification.** `payment` is defined as "money transferred,
  demanded, owed or **falling due** - an amount, an **invoice**". The text is an invoice falling
  due. Nothing about `deadline` fits it better.
- **The power cut is a genuine misclassification.** `statement` is defined as a position "someone
  could later rely on or be held to … **NOT description, background or narration**". An incident
  report is narration. This is the definition being ignored rather than a boundary being unclear.
- **The request is genuinely ambiguous.** "Send me X by the 12th" is both a request and a
  deadline, and the prompt says to pick the most specific kind that fits without saying which wins
  when two fit. That is a gap in the vocabulary, not a model error, and the fixture expectation
  may be the thing that is wrong.

**A separate, worse symptom in the same fixture.** The message stating three facts - an invoice in
EUR, a charge of `950,00 CHF`, and an unpriced item - produced **one** event. The CHF charge was
dropped entirely. That is recall, not classification, and it is the more serious of the two.

**What is working**, recorded so a fix does not regress it: the amount normalisation is exact.
`12.480,75 EUR` came back as `amount=12480.75, currency=EUR`, which the prompt states and nothing
had ever checked end to end.

**Update, after the fix and a reproducible re-measurement.** The `payment` half is closed. A
`--explain` trace caught the model paraphrasing that definition out loud as "payment is money
transferred/demanded" - reading the first clause and dropping the rest, which is where "an
invoice" and "falling due" lived. Reordering it so the concrete nouns come first (`1d2f6b7`) moved
the failure from "missing `payment`" to "missing the second amount", i.e. the invoice is now
classified correctly and only the dropped record remains.

That re-measurement also cost a false alarm worth recording. An intermediate run showed
`forwarded_message` regressing, which would have been an argument for reverting the fix. It was
sampling noise: `config.json` carried `temperature: 0.1` against the project default of `0.0`,
whose own comment says "any non-zero temperature loses that property" - the property being that a
diff between two runs means the data or the code changed. At `temperature: 0` the fixture passes
again and the three real failures reproduce exactly. **No measurement in this entry is meaningful
without temperature 0**, and none taken before it was.

Current state, at temperature 0, with the reordered definition:

| fixture | status |
|---|---|
| invoice classified `payment` | **fixed** |
| `950,00 CHF` extracted at all | **fixed** - it was thinking, not the grammar; see below |
| "bitte senden Sie mir … bis zum 12.02." → `request` | open, and the expectation may be the thing that is wrong |
| power cut → `other` rather than `statement` | open, and `statement`'s definition already excludes narration |

**The dropped record was diagnosed wrongly here for a day, and the correction is the useful part.**
This entry previously said the loss sat "between the reasoning and the constrained emission",
reasoning that the `--explain` trace runs unconstrained and the production run does not. But the
trace differs from production in **two** ways - grammar *and* thinking - and only one was ever
varied. Holding the grammar constant on the same message:

```
grammar ON, think OFF (production)   302 tokens   1 event
grammar ON, think ON                 444 tokens   3 events
```

Nothing was lost between reasoning and emission; the reasoning simply did not happen. Without
deliberation the model reads the first sentence, emits one event and stops. `llm.enable_thinking`
(`aaa4175`) makes it switchable, and the setting that caused it - `enable_thinking: false` - had
been added in the same week, correctly, back when oMLX accepted a schema without applying it. It
became expensive the moment xgrammar was repaired, was noted at the time as "belt-and-braces", and
was not re-tested.

Two lessons, and the second is the one that generalises: a comparison with two variables changed
answers nothing, and a fix that is correct under one condition needs re-testing when that
condition changes.

Reproduce with `uv run pytest -m extraction_facts --run-model -q`. Do not read this as an argument
for reverting the prompt: the same run shows `tempting_other` passing, i.e. four meetings named
things the vocabulary does not use were all classified `appointment` with no `other` in sight -
which is bug 39's original mechanism, fixed.

---

**Closed (2026-08-17).** Both remaining items pass. Measured on the fact corpus at temperature 0,
confirmed twice — once through a standalone harness and once through
`pytest -m extraction_facts --run-model`, which checks precisions, quoted substrings and action
item counts as well as kinds:

| fixture | before | after |
|---|---|---|
| `explicit_request` | `{deadline: 2}` — the request filed by its date | `{deadline: 1, request: 1}` |
| `genuine_other` | `{statement: 1}` — the power cut as narration | `{other: 1}` subtype `Stromausfall` |

**Three attempts failed before one worked, and the reason is the entry's own lesson.** This entry
records that `payment` was fixed by *reordering* its definition so the concrete nouns came first,
because a `--explain` trace caught the model reading the opening clause and dropping the rest.

- **Appending an exclusion to `deadline` changed nothing.** "Carrying a date does not make an
  event a deadline" sat after an opening that read "a point in time by which something must be
  done" — which is *literally* what "please return it by the 12th" is.
- **Reordering `deadline` so the date-as-the-fact case led changed nothing either.** The model was
  not reading `deadline`'s definition for this event at all. It had already chosen.
- **Putting the rule in `request` — the kind that should win — worked.** "It stays a request when
  it names a date by which to do it." That is where `payment`'s fix put it, and the two earlier
  attempts had both put it in the kind that should lose.

**The last piece was not the vocabulary at all.** With the rule in `request`, the request stopped
being misclassified but stopped being emitted: the model had captured it as an *action item*
(every run produced exactly one) and, reading "Record distinct facts once", declined to record it
twice. Rule 5 now says an action item is recorded **in addition to** the event, never instead of
it. That ambiguity was real and had nothing to do with `kind`.

**One change was made, measured, and reverted.** A rule 4 clarification ("two facts in one
sentence are two events") was added to fix the forwarded-message failure below, did not move it,
and was removed rather than kept on plausibility — it would have cost ~40 tokens on every one of
397 messages for no measured effect.

**A defect introduced and caught in the same session, worth recording because it would have been
invisible:** an instruction to leave `subtype` null for kinds other than `other` made the model
write the literal string `"null"`, which `report` would have counted as a subtype and `render`
printed as one. `_clean_subtype` now maps the model's ways of writing "nothing" to empty,
independent of prompt wording.

**The prompt is now tuned for a configuration that is being abandoned.** Every iteration recorded
above — the source-language rule's placement, the participants example — was measured with
`llm.enable_thinking` on. The owner's run then forced it off, because on this backend deliberation
defeats xgrammar and the run was losing whole messages ([bug 49](llm.md)). Holding the schema
constant and varying only that setting costs, on the fact corpus: two groups that had passed,
`other` collapsing from 5.9% to 0.0%, and `statement` tripling from 5.9% to 17.6%.

That trade is still worth taking — a shifted distribution is recoverable, a message that produced
nothing at all is not — but it means the prompt work should be re-run under the new setting rather
than assumed to carry over. Take a fresh baseline before touching it.

**Prompt-shape sensitivity, measured 2026-08-18.** The fix holds under the shipped prompt, and
four benchmark runs that day showed it can be knocked out by edits elsewhere in the prompt that
have nothing to do with the vocabulary. Two distinct failures appeared, one for each half of this
entry's fix: `{deadline: 1}` — the request event skipped entirely, which is rule 5 ("recorded IN
ADDITION to the event") giving way — and `{deadline: 2}` — two events emitted with the request
typed as a deadline, which is the vocabulary tie-break giving way. The action item was found in
every run; only the event beside it moved.

Both were caused by unrelated edits: putting the source-language rule first in `<critical_rules>`,
and writing the schema-7 participants example as an eight-line block. Both were recovered by
changing the *shape* of the edit, not its content. The status stays Fixed — the shipped prompt
passes — but the fix should be read as holding rather than as settled, and
[`scripts/bench_prompt.py`](../../scripts/bench_prompt.py) is the gate for any prompt edit,
including ones that look unrelated to the vocabulary.
#### 16. Schema migration turns non-dict junk records into empty, *verified* events

**Severity:** Medium (was) · **Status:** Fixed, verified in current source

`_migrate_1_to_2` used to map a non-dict record to `{}`, and `event_from_dict` filled in defaults — including `verified=True` — so junk in a v1 file became verified records the renderer printed as `(no description)`.

Current source (`analysis/store.py:113`) now checks `isinstance(record, dict)` and skips (with a printed warning) any record that isn't one, rather than materialising an empty one. A non-list `events`/`action_items` value is likewise now caught and replaced with `[]` with a warning, rather than silently dropped.

```
v1 file events: ["just a string", 42]
-> both entries dropped with: "⚠️  Migration to schema 2: dropping a 'events' entry that is not an object."
-> no fabricated verified=True records
```

Verified by reading and by direct migration of a crafted v1 file.

#### 32. Model-authored text broke the Markdown structure and detached a record from its provenance

**Severity:** Medium (was) · **Status:** Fixed, verified in current source

`_quote_line` used to flatten only the quote; `description`, `actors`, `subtype`, and `date` were interpolated raw. A newline in a model-written description — which happens routinely — turned one bullet into several, or opened a new `##` section, and the following `- source:` line attached to whatever the injected text left behind rather than to the actual event. The same hole was reachable via the `date` field: a model-authored date containing `"2024-07-15\n\n# Fake Timeline Section"` produced a literal injected `#`-heading in `render_master_timeline`'s output too, via `_date_sort_key`'s raw pass-through.

Current source (`render.py:119`/`:127`, `_escaped`/`_code_span`) runs every model-authored field through one of two escaping helpers before interpolation: `_escaped`, for ordinary text, translates the characters that are dangerous anywhere on a line (`` \ ` | < > [ ] * _ ~ ``) and backslash-escapes a leading block-starter character or a leading `1.`/`1)`-style ordered-list marker; `_code_span`, for anything placed inside backticks, widens the fence past the longest backtick run already in the content instead of escaping, because a backslash is literal inside a code span. Nothing is deleted anywhere — the model's original text is recoverable by removing backslashes.

```
eight hostile strings (injected "## " heading, a table row, a fenced code block, an
unterminated backtick, injected bullet lines, an injected ordered list, a raw <script> tag,
and an embedded "# Fake Timeline Section") driven through every field of an Event, ActionItem,
Participant, and EmailAnalysis, then rendered via render_email_summary and render_master_timeline:
  headings present in the output: exactly the renderer's own five (Gist, Participants, Events,
    Action Items, Verification) in the per-message summary, and three (Timeline, Undated
    Events, Messages) in the master timeline - none injected
  ``` code-fence lines in the output: balanced (even count) in every case
```

Two things worth recording alongside this fix, both outside its scope and confirmed still true today:

- `_code_span`'s output still contains a literal `|` if the model wrote one — that's correct for a code span, where a pipe needs no escaping on its own. Harmless today because the renderer emits no Markdown tables anywhere; if one is ever added, its cells must be built with `_escaped`, not `_code_span`, or a pipe inside inline code within a table cell will split the row.
- The prose strategy (`render_email_summary`, taken when `analysis.strategy == "prose"`) still returns `analysis.gist` verbatim, with none of the above escaping applied. That is deliberate, not a gap this fix missed: a prose report has no typed records for structure to break, so there is no structure of the renderer's own for the text to corrupt against. It is pinned by `tests/test_analysis_render.py::test_prose_strategy_summary_is_the_model_text_verbatim` and should stay that way.

Probe: `probe-analysis/p8_render_store.py`.

#### 33. Non-ISO and full-datetime dates sorted to the front of the timeline

**Severity:** Medium (was) · **Status:** Fixed, verified in current source

Originally: unparseable date components became `0` rather than being rejected, so a German
`15.07.2024` sorted as year zero, and a full ISO datetime collapsed to `(2024, 7, 0)`, tying with
a bare month and sorting ahead of `2024-07-01`. A missing date also sorted to `(0, 0, 0)` — the
front of the timeline.

Current source (`schema.py:67`/`:83-117`, `_ISO_DATE`/`parse_date`; `render.py:63`, `_date_sort_key` — the parser moved to `schema.py` with entry 37's fix below, so there is one date rule rather than two) accepts strict ISO 8601 only — `YYYY[-MM[-DD[(T| )hh[:mm[:ss]]][zone]]]` — validated through `datetime.date` for the day component (so `2024-02-30` is rejected, not silently accepted), and refuses to guess at anything else. A date that can't be read this way, including the literal string `"None"`, is routed to the existing Undated Events section in `MASTER_TIMELINE.md` (or shown with the `⚠️ date not recognised` marker in a per-message summary) rather than being assigned a position in the chronology — but the model's original text is still printed, never dropped. Action-item `due` sorting goes through the same `_date_sort_key` now (`_action_item_sort_key`, `render.py:85`); it previously used a raw string compare that put `15.07.2024` ahead of every ISO date.

| value | before | after |
|---|---|---|
| `'2024-07-15T09:30:00+02:00'` | `(2024, 7, 0)` — collided with month-only | `(2024, 7, 15, 34200)` |
| `'2024-02-30'` | accepted | rejected as invalid → undated |
| `'15.07.2024'` | `(0, 0, 0)` — sorted ahead of every real date | undated, last |
| `'July 2024'` | `(0, 0, 0)` | undated, last |
| `'03/04/2024'` | `(0, 0, 0)` | undated, last |
| `'None'` (literal string) | `(0, 0, 0)` | undated, last |
| `'2024'` / `'2024-07'` / `'2024-07-15'` | unchanged | unchanged, now 4-tuples |
| missing / `""` | `(0, 0, 0)` | `(9999, 99, 99, 999999)` — undated, last |

Re-verified today by calling `parse_date`/`_date_sort_key` directly against current source for every value above; all match. Probe: `probe-analysis/p8_render_store.py`.

#### 46. `--redo-changed-prompt` could not see a JSON-schema change

**Severity:** Medium (was) · **Status:** Fixed, verified by test

`prompt_hash` digested the *rendered system prompt*, which captures the template, the kind
vocabulary and the capacity limits — all three are substituted into it. It did **not** cover
`EXTRACTION_JSON_SCHEMA`.

So a schema change that did not touch the vocabulary — adding a field, changing a `maxItems`,
loosening a `required` — left `prompt_hash` identical, and `--redo-changed-prompt` offered to redo
nothing. `SCHEMA_VERSION` exists but governs *migration* of stored files, not re-analysis. The
model was asked a different question and no staleness axis could tell.

[Feature 7](../features/07-externalise-prompts-and-templates.md) specified a fingerprint covering
"the template before substitution, the variable names, **and the JSON schema**", and the
implementation covered the first two. Found by auditing that page against what shipped, not by a
run — no run could have found it, which is the point: the symptom of this bug is a re-run that
does not happen.

**Fix** (`prompts.py`): `prompt_id` now digests the pair — `extraction_schema_id()` and the prompt
text — so the stored hash identifies the whole *question* rather than its prose half.

Three details are load-bearing:

- **The schema is serialised in declaration order, not sorted.** Under constrained decoding the
  order of properties is the order of emission, so reordering them is a real change to what the
  model produces and must move the hash. `json.dumps(..., sort_keys=False)` digests the schema as
  it will be sent.
- **The two halves are combined inside `prompt_id`, not at its three call sites.** This bug *was*
  a forgotten ingredient; an ingredient that has to be remembered in three places will be
  forgotten again.
- **No new `analysis.json` field, so no schema 6 and no migration.** The cost is that a stale
  hash cannot say *which* half changed. Worth it: the answer to either is the same re-run.

**This cost one forced re-analysis of the whole archive when it landed**, because every stored
hash was computed the old way and now mismatches. That is the same cost every prompt edit already
carries, and paying it once buys the axis being right from here on.

Verified by five tests that each make a schema edit while holding the prompt text constant — add a
field, change a `maxItems`, drop a `required`, reorder the properties, and the end-to-end one
through `_prompt_changed_since_analysis`. All five fail against the old one-line digest, which is
the check that matters: the suite was green *before* the fix too, because nothing tested the half
that was missing.

#### 74. `load_quietly` crashed on an ill-typed field instead of skipping the file

**Severity:** Medium · **Status:** Fixed, verified in current source

`load_quietly` caught `AnalysisStoreError`. `load()` already raised that family for bad JSON
and a future schema. A typed field that could not become the dataclass was a `TypeError` or
`ValueError` from `analysis_from_dict` — `participants[].overlap` as a list, `verification.total`
as a string — and escaped the wrapper. One such file killed `render`, `index`, or the
summarize top-up. Event overlap already coerced through `_as_float`; the participant field
used a bare `float()`.

Current source wraps `analysis_from_dict` in `load()` and raises `AnalysisReadError` on
`TypeError`/`ValueError`. `load_quietly` then skips. `load_for_update` returns `(None, False)`
so summarize does not overwrite (bug 23's shape). Pinned by
`test_ill_typed_overlap_is_skipped_not_crashed` and
`test_ill_typed_verification_count_is_skipped_not_crashed`. Closed as
[wave 45](../waves/45-the-skip-died-on-a-typed-overlap.md) (audit A4).

#### 78. A colliding Message-ID never named the folder that won

**Severity:** Medium · **Status:** Fixed, verified in current source

`_index_by_message_id` kept first-wins in `by_id` and listed only the later keys in
`duplicate_ids`. The report then printed `len(keys) + 1` and no survivor, so the collision
could not be acted on.

Current source puts the winner first in `duplicate_ids[id]` and prints `kept a; also b`.
First-wins is unchanged. Pinned by `test_duplicate_message_ids_are_reported_not_silently_merged`.
Closed as [wave 47](../waves/47-the-two-spellings-were-two-messages.md) (audit ACQ-7).

#### 79. A message citing its own Message-ID was dangling while nothing was missing

**Severity:** Medium · **Status:** Fixed, verified in current source

`resolve_parent` skipped a present parent that was this message (so it did not become its own
parent), then used the first `In-Reply-To` as the dangling target — which was that same id.
`missing_ancestors` correctly omitted it because the id is in the archive.

Current source treats "the only named ids are this message" as a root. A truly absent parent
is still dangling. Pinned by `test_a_message_citing_itself_is_a_root_not_a_dangling_gap`.
Closed as [wave 47](../waves/47-the-two-spellings-were-two-messages.md) (audit ACQ-8).

#### 87. `--redo-changed-sources` re-analysed every translated unit

**Severity:** Medium · **Status:** Fixed, verified by test · **Location:** `src/email_to_disk/analysis/pipeline.py`, `_sources_changed_since_analysis`

The check globbed every `*.md` in a unit folder, plus the body, and set aside only the analysis
stage's own file names. A translation is not one of those names, so it counted as a source.
`translate` always writes after the analysis it translates, so every translated unit
(`unit_summary_French.md`, `report.pdf_German.md`) looked changed. The next
`summarize --redo-changed-sources` re-analysed each of them although nothing it reads had moved.
A legacy `summary_*.md` counted the same way.

This is bug 46 turned around: that one was a re-run that did not happen, this one a re-run that
should not have. It is the same defect as [RV3](../AUDIT-2026-09-28.md#rv3), in a second place.
RV3 was the loader deciding what the model reads by name. This check never asked the loader at all.

**Fix:** the check takes the unit `load_unit` returned and looks only at its body and
`documents`, which are exactly what the analysis reads. There is one rule for "what is a source",
and it lives in the loader.

Found while checking the owner's run order ([wave 90](../waves/90-a-translation-made-its-unit-look-changed.md)),
which puts this flag after `convert` and the chat refresh. On the old code a recorded translation
and a translation known only by name both read as changed; now neither does, and a rewritten body
still does. Pinned by `test_a_translation_written_after_the_analysis_is_not_a_changed_source`,
`test_a_translation_from_before_the_record_is_not_a_changed_source`, and end to end by
`test_redo_changed_sources_does_not_redo_a_unit_for_its_translation`. On the old code the last of
these reports "1 redone because their sources changed".

#### 92. `unit_summary.md` escaped a participant's address and wrote the brackets around it bare, so an address could open an HTML tag

**Severity:** Medium · **Status:** Fixed ([wave 95](../waves/95-the-record-knew-who-sent-the-message-not-who-wrote-the-sentence.md), `e8292fe`) · **Location, as filed:** `src/email_to_disk/analysis/render.py`, `render_email_summary`, the Participants loop: `address = f" <{_escaped(participant.address)}>" if participant.address else ""` — found by the render agent for [feature 40](../features/40-who-said-it-and-when.md) while it wrote the `said:` line, which escapes the same brackets

**Mechanism.** `_escaped` makes the address's own characters safe. The f-string around it writes its own `<` and `>` bare. An address with no angle bracket of its own is therefore unchanged by `_escaped` and ends up between two bare ones. A document participant is model-authored (schema 7), so its address can be any text.

**Evidence.** `render.py` as of `e8292fe^`, loaded by path and called on an analysis whose only participant is `Participant("Anna", "img src=x onerror=alert(1)", "mentioned")`:

```
before:  - Anna <img src=x onerror=alert(1)> — mentioned
now:     - Anna \<img src=x onerror=alert(1)\> — mentioned
```

The first is an HTML tag in any Markdown viewer that renders HTML. An ordinary address was affected differently: bare brackets around `anna@example.test` are a CommonMark autolink, so the viewer made it a link; escaped, it is text.

**Not a regression.** `git log -S'address = f" <{_escaped(participant.address)}>"'` finds the line first in `37bf6ac` ("v2", 2026-08-10), in this same file. Two later hits (`ebf61a1`, `9f2b137`) are a build-output copy of the file under `out/production/` added and removed again. `e8292fe` is the only change to the line.

**What it contradicted.** [Bug 32](#32-model-authored-text-broke-the-markdown-structure-and-detached-a-record-from-its-provenance)'s fix: "every model-authored field through one of two escaping helpers before interpolation". It escaped the content and not the template's own brackets. `tests/test_analysis_render.py` had pinned the bare form (`- Anna <anna@example.test> — sender`), so the test encoded the hole.

**Fix.** The brackets are escaped with the address: `\<…\>`, as the `said:` line writes the same brackets. Pinned by `test_a_participant_address_cannot_open_an_html_tag`, which asserts no unescaped `<img` in the output and the exact escaped line, and by the changed expectation in `test_a_participant_read_from_the_text_is_marked_as_such`. Run `uv run pytest -q tests/test_analysis_render.py`.

**Existing archives.** A `unit_summary.md` written before the fix keeps the bare brackets until `corpus render` rewrites it from the stored analysis; no model call is involved.

### Low

#### 37. `Event.precision` is model-authored and can contradict the `date` string it describes

**Severity:** Low (was) · **Status:** Fixed, verified in current source

`precision` was a separate model-authored field alongside `date` with no cross-check between them:
nothing stopped a stored record carrying `date="2024-07"` with `precision="day"` — a day no text
ever named — or `date="2024-07-15"` with `precision="year"`, throwing away a day the model did
read. `DatePrecision.coerce` validated enum membership only.

Current source derives the value instead of trusting it. `precision_for(date)`
(`analysis/schema.py:120-139`) returns the precision the date string actually supports, and
`verify.py` replaces a disagreeing `precision` during the pass it already makes
(`_with_corrected_precision`, `:348-370`, called at `:305`). It cannot invent precision: an
unreadable or absent date yields `unknown`, which is exactly what `unknown` means.

Two structural notes worth keeping:

- **The date is the better witness, and that is the general rule this applies.** Verification's
  whole job is to prefer the checkable artifact to the model's claim about it; `precision` was the
  one field exempt from that. The fix is the existing rule extended, not a new mechanism.
- **`parse_date` and the strict-ISO rule moved from `render.py` to `schema.py`** (`:67`, `:83-117`),
  with `render.py` importing them (`render.py:27-34`, and the note at `:54`). What a date string may
  contain describes the *data*, not the renderer, and verification needed the same answer — one
  parser rather than a second one free to drift from it. This also makes entry 33's fix harder to
  regress, since the rule now has a single home.

Why this mattered even though nothing rendered wrongly: entry 33's fix had already made the
renderer independent of `precision`, so a contradictory value corrupted the *artifact* while the
view stayed correct. That is the worse of the two failures, because a future consumer trusting the
field at face value would reproduce entry 33's bug from the data rather than from the code. No
schema change was needed, so this costs no migration.

Because the correction runs inside `verify_analysis`, `reverify` picks it up: an existing archive
is repaired in seconds with no model call. That made `reverify`'s own docstring false — it claimed
nothing the model produced is touched, and `precision` is model-produced — so the claim was
narrowed rather than left reassuring (`ff018cc`). `precision` is the one model-authored field
verification may correct, and it qualifies because it is a claim *about* another field that can be
checked against it.

#### 14. Three of four JSON writers are not atomic

**Severity:** Low (was) · **Status:** Fixed, verified in current source

`save_export_state` used write-temp-then-`replace` and documented why; `save_history`,
`write_master_timeline` and `write_email_summary` called `write_text` directly, so an interrupt
truncated the file. The damage was bounded for conversion history (there is a disk-scan fallback),
but the asymmetry looked unintentional, and it was.

Current source factors the pattern out as `atomic_write_text` (`archive/units.py`) and
routes every artifact write through it: export state, conversion history, the timeline,
`email_summary.md`, `analysis/store.save`, and the attachment sidecars (`convert/sidecar.py`). Two of those were not
in the entry's count of four — `analysis.json` had its own inline copy of the same tmp-and-rename,
and the sidecar write had none at all, which mattered more than the three named here: a sidecar is
the OCR output an interrupted run cannot cheaply regenerate.

The docstring on `atomic_write_text` records the two things a reader would otherwise have to rediscover:
that an interrupted run is the normal case rather than the exceptional one in a pipeline that
takes hours over thousands of messages, and that the temp file is a *sibling* so the rename stays
on one filesystem, where it is atomic — `/tmp` would not be.

## Closed — not observed in practice

A separate status from Fixed, and the distinction matters: **nothing changed in the code.** These
entries recorded a risk that a later measurement refuted. The mechanism described is still real;
it simply does not happen at a rate that matters against actual data. If the model, the prompt or
the schema changes, the measurement is what would have to be redone — not the fix, because there
was none.

### Medium

#### 36. Strict ISO-only date parsing (entry 33's fix) may hollow out the timeline against a German mailbox

**Severity:** Medium · **Status:** Closed — not observed in practice · **Location:** `src/email_to_disk/analysis/render.py:47-64` (`_ISO_DATE`, entry 33's fix), `analysis/schema.py:109` (`Event.date` — free text, model-authored)

The concern as filed: entry 33's fix is correct on its own terms — guessing between day-month and month-day order is exactly the gamble the module's own docstring refuses to take. But `EXTRACTION_JSON_SCHEMA` only *asks* the model for ISO 8601; `date` is a free-text field, and constrained decoding pushes the model toward the requested format without enforcing it. If the model transcribed (or copied verbatim from source text) a `dd.mm.yyyy` date instead of ISO, the now-strict parser would correctly refuse to guess and route it to Undated Events — and if that happened often, `## Timeline` in `MASTER_TIMELINE.md`, the pipeline's primary deliverable, would end up thin while `## Undated Events` filled up instead.

The entry set a diagnostic; the owner's completed run over 419 analysed messages ran it. **The data refutes the concern**, across 1025 extracted events:

```
ISO 8601 (parseable)   1014
unparseable               1
missing / null           10
```

One event in a thousand carries a date the strict parser cannot read. The timeline is not hollowed out, the Undated section is not filling up, and no `dd.mm.yyyy` pattern is visible in the output at any rate worth acting on. The model favours the requested format closely enough on its own that the risk did not materialise.

**Why this is "not observed" rather than "fixed."** No code was changed in response to this entry. `render.py` still accepts strict ISO only and still refuses to guess, exactly as entry 33 left it. What closed the entry was a measurement, and the entry was speculative from the day it was written — it says so itself ("a plausible consequence of the entry 33 fix, not an observed defect"). Recording it as Fixed would credit a change that never happened and would suggest the mechanism is gone; it isn't.

**Consequence for the proposed fix:** the `language`-aware disambiguation idea it pointed at ([feature 6](../features/06-disambiguate-german-dates.md)) loses its motivation with it. That feature is now marked as unmotivated rather than pending.

## Closed — by decision

A fourth status, distinct from the one above it: here the code *was* examined against the entry's
recommendation and the recommendation was refused on the merits, with the reasoning written down at
the point where a future reader would look for it. The described behaviour is unchanged and is now
documented as intended. See also [entry 31](llm.md), the other entry holding this status, where the
recommendation was implemented, measured, and withdrawn.

### Medium

#### 30. `min_confidence` is applied to events but silently ignored for action items

**Severity:** Medium · **Status:** Closed by decision · **Location:** `src/email_to_disk/analysis/verify.py:303-330` (event loop at `:303-305` checks `min_confidence`, action-item loop at `:321-330` does not), `analysis/schema.py:255-263` (`ActionItem`, still no `confidence` field)

The behaviour is exactly as filed and is unchanged:

```
min_confidence=0.8, both records citing the same quote:
  event      verified=False reason='confidence' (confidence 0.10)
  actionitem verified=True  reason=''
```

The entry offered two fixes: add `confidence` to `ActionItem`, or document the setting as
event-only at its own definition. The second was taken and the first was refused, and the
refusal has a reason beyond cost. `AnalysisSettings.min_confidence` (`settings.py:214-230`) now
opens with `EVENTS ONLY`, states that the setting cannot filter action items and does not try,
and gives the argument: **`confidence` is the model's own opinion of its own output — precisely
the kind of claim this pipeline exists to distrust — while `overlap` is measured**, and since
schema 3 `overlap` is present on *both* record types. Action items are therefore not
unfilterable; they are filterable by the better of the two signals. Adding `confidence` to
`ActionItem` would spend a schema version and a slice of every extraction prompt to extend the
weaker one.

The same comment records why `min_confidence` sits at `0.0` and inert by default, which is the
part that makes the asymmetry cheap: `near_miss_threshold` cuts on measurement and costs one
`render` to retune, so it is the preferred instrument for both record types. Probe:
`probe-analysis/p7_merge_verify.py`.

#### 39. The vocabulary's catch-all moved rather than closed: `other` is 4x the experiment's figure, and `subtype` is being used where a real `kind` fits

**Severity:** Medium · **Status:** Closed by decision, 26 November (the goal changed: `other` is allowed to be common; see the end of this entry)

[Entry 38](analysis.md) fixed the case where `other` was 90% of events and `statement` was never emitted once, and a controlled single-month experiment measured `other` falling to **2.6%**. A partial run over the full corpus (222 of 434 messages, 1305 events) now measures it at **10.3%** — four times the experiment's figure — and `statement` at **609 events, 47% of the total**.

```
appointment 141   deadline 30   payment 59   decision 198
request     102   commitment 31 statement 609 other 135
other_share 0.103   other_subtypes: 72 distinct
```

**The `subtype` values are the evidence, and they point at a specific confusion.** The most common are labels for things the fixed vocabulary already covers — the top subtype (25 occurrences) names a scheduled consultation, which is precisely what `appointment` is defined as, and several others are institution-and-person labels attached to what are also scheduled meetings. The model is reaching for `other` plus a descriptive `subtype` where a vocabulary value fits, rather than for the value.

**Two things this is not.** It is not the entry-38 failure returning: the definitions do reach the model, and `statement` is now emitted freely rather than never. And it is not a schema problem — `kind` is a constrained enum and the model is choosing a legal value.

**Why the experiment missed it.** The single-month sample that measured 2.6% was 40 messages; this is 222. Either that month's correspondence was unrepresentative of the subtype-heavy material, or 40 messages was too small to see a 10% effect. Both are worth stating, because the experiment was the basis for calling entry 38 fixed and its sample size is the thing that was never justified.

**This is also a throughput problem, which is what makes it worth doing before the next full run.** The corpus now yields 6.6 records per message against 2.4 on the previous complete run. Every extra record is generated tokens, and generation is ~86% of each call's wall clock (measured: 63s of a 74s call, 73s of an 84s call). A vocabulary that emits fewer, better-classified records is directly faster, so the quality fix and the speed fix are the same change.

**Fix:** tighten rule 4 so `other` requires that no listed kind applies, rather than being available alongside them, and consider whether `statement` needs a narrower definition — at 47% it has inherited the catch-all role `other` used to hold. Measure the same way entry 38 was measured, but on a sample large enough to see a 10% effect, and record the sample size this time.

---

**What was done (2026-08-17), and what is deliberately not being claimed.**

The entry's prescribed fix was to tighten `other` and consider narrowing `statement`. Both were
done, and the mechanism it identified is demonstrably gone on the fact corpus:

| | before | after |
|---|---|---|
| `statement` share of corpus events | 5 of 18 (28%) | 3 of 17 (18%) |
| `other` emitted where it belongs (`genuine_other`) | never | yes |
| `other` emitted where a kind fits (`tempting_other`) | never | never |

The two changes that mattered, both following `payment`'s precedent of naming the confusion
inside the *winning* kind's definition:

- **`statement` no longer opens with the word "fact".** It read "a position or **fact** put on the
  record", and an incident report is a fact put on the record — so the exclusion two clauses later
  was never reached. The position/occurrence distinction now leads.
- **`other` gained a positive case.** It was defined entirely by discouragement ("last resort",
  "not a reason to choose it"), so nothing ever reached it. It now names what does belong there —
  an outage, a disruption, an incident — while keeping the label clause that stops it absorbing
  `appointment`. `tempting_other` is the guard that this did not go too far, and it holds.

**Why this is not marked Fixed.** The numbers in this entry — `other` at 10.3%, `statement` at 47%
— were measured over **222 real messages**. The fact corpus is **seven synthetic ones**. Declaring
the rate fixed on seven would repeat precisely the error this entry was written to record: the
40-message experiment that called [entry 38](analysis.md) fixed and whose sample size was never
justified. The mechanism is closed; the rate is a claim only the next full run can settle.

**How to settle it:** after the next run, `uv run email-pipeline report` prints `other_share` and
the kind distribution. The figures to beat are `other` 10.3% and `statement` 47%, over a sample of
comparable size — and record the sample size this time.

**How to re-measure it (set down in wave 117, before the run).** Wave 117 edited the prompt, so the
number comes from the one full re-run in
[`UPDATING_ARCHIVE.md`](../../UPDATING_ARCHIVE.md) step 7 and from nothing earlier.

- **After the full re-run only.** `report` does not split its counts by prompt, so before every
  analysis has been redone it mixes the old prompt's events with the new one's.
- **Mail alone is the comparable figure.** The 10.3% and 47% above were mail only, and the archive
  is now about 70% chat. `corpus report`'s "Event kinds" block gives the archive-wide shares; the
  per-source split comes from the index (counts only, no text):
  `sqlite3 -readonly "$ARCHIVE/.index.sqlite3" "SELECT u.source_kind, e.kind, count(*) FROM events e JOIN units u ON u.id = e.unit_id GROUP BY 1, 2 ORDER BY 1, 3 DESC;"`
- **How large.** About 865 independent events give ±2 percentage points at 95% confidence around
  10%. Events cluster by message, so multiply by a design effect of 2 to 3: roughly 1,700 to 2,600
  events.
- **A census, not a sample.** The full re-run covers every unit. Record the event count and the
  unit count beside the share, as this entry asks.
- **Not the bench.** The bench's 22 synthetic units are a regression signal for a prompt change,
  never a measurement of this rate.

**Decided:** a `statement` subtype was dropped by the owner. Tried, it regressed `other` on the
fixture corpus, and [feature 30](../features/30-time-of-day-on-records.md)'s prompt work then took
`other` from 6.2% to 4.8% with every fixture passing. Revisit only if a measurement says otherwise.

---

**Closed by the owner's decision, 26 November 2026, after the full archive re-run.**

The re-run was the measurement this entry asked for: a census, not a sample. Counts only, from the
index's `events` view; no message text was read.

| kind | all sources (8,837) | mail (6,295) | chat (2,542) |
|---|---|---|---|
| `request` | 2,343 (26.5%) | 24.2% | 32.2% |
| `appointment` | 1,977 (22.4%) | 23.9% | 18.5% |
| `other` | 1,938 (21.9%) | **23.6%** (1,484) | 17.9% (454) |
| `statement` | 1,074 (12.2%) | **10.3%** (649) | 16.7% |
| `payment` | 545 (6.2%) | 6.7% | 4.9% |
| `decision` | 471 (5.3%) | 6.3% | 3.0% |
| `commitment` | 329 (3.7%) | 2.9% | 5.8% |
| `deadline` | 160 (1.8%) | 2.1% | 1.0% |

Mail is the comparable figure (the August numbers were mail only). Against August's 1,305 events,
`other` 10.3% and `statement` 47%: `statement` fell to 10.3% and `other` rose to 23.6%. The sample-size
requirement above (1,700 to 2,600 events) is met by 6,295. The direction is the designed consequence
of the 17 August change: since then `EVENT_KIND_DEFINITIONS` (`analysis/schema.py`) says an occurrence
is not a statement and belongs in `other`, so what `statement` used to hold went to `other`. It is not
the model avoiding the listed kinds.

**What is in `other`.** The 25 most common mail `other` subtypes cover 559 of the 1,484 records.
Sorted by label alone (the session did not see the messages, and "event" can hide anything):

| group | records | share of the 559 | labels |
|---|---|---|---|
| an occurrence no kind fits | about 356 | 64% | Schließung 57, event 46, Speiseplan 38, Urlaub 26, report 22, incident 22, service occurrence 21, Geburt 17, Gesundheitszustand 16, document date 16, Putztag 14, Betreuungszeiten 13, Telefonat 13, Gespräch 13, closure 11, Abwesenheit 11 |
| the correspondence itself | 119 | 21% | correspondence 57, communication 34, document transmission 16, document receipt 12 |
| a record a listed kind fits | 53 to 84 | 9 to 15% | Termin 28, consultation 13, meeting 12 (appointments); possibly Absage 15, Umgang 16 |

**Decision (owner, 2026-11-26).** Option A: the goal changes from "`other` share below about 10%"
to "`other` holds no record a listed kind fits". Measured as above, the records a listed kind fits are
9 to 15% of the top 25 subtypes. The owner's reason: "this project should be able to process any
content/communication between humans, so `other` is quite common." So a high `other` share is no
longer a defect; only a misfiled `appointment`, `request` and so on is, and that is the small group in
the last row. Bug 39 is closed with that recorded and **no prompt change now**.

The two options not taken now are queued in [`DECISIONS.md`](../DECISIONS.md#batched-a-prompt-change-next):
B, a ninth kind for an occurrence (about 356 of the top-25 records), and C, the model no longer
recording the correspondence itself as an event (119 of them). Each changes `prompt_id`, so each means
a full archive re-run; they ride the next batch together and each is measured with the bench before
it touches the archive.

This entry's history above is kept as written. Its own *Fix* line (tighten `other`) is what the 17
August change did, and its target ("`other` below about 10%") is the figure the decision retires.
