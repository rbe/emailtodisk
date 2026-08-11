# Bugs — Analysis

Findings scoped to the typed fact-extraction stage — the `analysis/` package (`schema.py`, `store.py`, `verify.py`, `render.py`, `analyzers/`) that produces and renders `analysis.json`. Part of the bug tracker split described in
[`docs/bugs/README.md`](README.md) — see that index for the full status/severity summary
across all areas and for the cross-area "Recurring patterns", "Suspected but unproven",
and "Cleared" sections. Bug numbers are preserved from the original audits and are not
renumbered here; within a status/severity group they appear in numeric order.

**In this file:** Open: 4 · Fixed: 7 · Closed, not observed: 1 · **Total: 12**

---

## Open

### High

#### 38. The `kind` vocabulary is not being used: 90% of events are `other` and `statement` is never emitted

**Severity:** High · **Location:** `src/email_to_disk/analysis/schema.py:384` (`"kind": {"type": "string", "enum": [m.value for m in EventKind]}` — a bare enum, no per-value descriptions), `analysis/analyzers/structured.py:72-73` (`SYSTEM_PROMPT` rule 4, the only instruction about the vocabulary anywhere), `analysis/schema.py:41-62` (`EventKind`)

Measured over the owner's most recent completed run, 419 analysed messages and 1025 extracted events:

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

Nine out of ten events carry the escape hatch, and one member of the vocabulary has never been emitted at all. `schema.py`'s own module docstring states the design intent this violates: "``EventKind`` is a small fixed enum - a controlled vocabulary is what makes filtering, dedupe, and constrained decoding reliable - with ``OTHER`` plus a free-text ``subtype`` as the escape hatch that keeps it general." An escape hatch taken 90% of the time is not an escape hatch; it is the default.

**Cause, verified by reading both sites.** The model is told what `other` is for and nothing else about the vocabulary. The JSON schema exposes `kind` as a bare enum — a list of eight strings with no `description` on the property and no per-value descriptions, in a file where neighbouring properties *do* carry descriptions (`date`: "ISO 8601 date, possibly partial…"; `subtype`: "Free-text refinement; only meaningful when kind is 'other'."). The single instruction about the vocabulary is rule 4 of `SYSTEM_PROMPT`, quoted verbatim:

> 4. Use the fixed 'kind' vocabulary. Use 'other' with a short free-text 'subtype' only when nothing else fits.

That sentence names exactly one member and explains exactly one member. `appointment`, `deadline`, `payment`, `decision`, `request`, `commitment` and `statement` are never defined, never exemplified, and never distinguished from one another anywhere the model can see. Constrained decoding guarantees the emitted string is a *valid* enum member; it does not make it a *considered* one. Given eight labels of which one is documented and defined, the model takes the one documented path — which is the behaviour observed.

Note this is not a verification failure and does not show up in the drop rate: these events are correctly quoted and largely verified. The record is right about *what happened*; it is uninformative about *what sort of thing happened*.

**Consequences.**

- **`render --kinds` becomes nearly useless.** The filter exists to answer "show me only the payments and deadlines" (`cli.py:257-260`, `render.py:334-346`, `_normalise_kinds` at `:418`). Across the whole corpus that query returns **13 events out of 1025**. A user who runs it and sees almost nothing will reasonably conclude the mailbox contains almost no payments or deadlines, which is the confident-incompleteness failure this project keeps designing against.
- **The merge/dedupe key loses discriminating power.** `_event_key` (`analyzers/structured.py:155-180`) is `(date, precision, kind, subtype, normalised description, source file, quote)`. When `kind` is effectively constant it contributes nothing, so the key is one field narrower than it looks. Entry 22 widened this key precisely because a too-narrow key destroyed records silently; the quote is still in the key so nothing is being destroyed today, but the margin is thinner than the design assumes.

**Proposed fix, not yet decided.** Two parts, both cheap:

- **Per-value descriptions in the schema**, so the definitions actually reach the model. JSON Schema's `oneOf`-with-`const`-and-`description` form carries a description per enum value, unlike a bare `enum` list. This is where the fix belongs: it travels with the constrained-decoding contract rather than depending on the model reading a prose rule.
- **Prompt wording that does not single out `other`.** Rule 4 currently reads as a rule *about* `other`. It should describe the vocabulary as a whole and treat `other` as the last resort it was designed to be.

**Open question: does the vocabulary itself need extending?** Answerable from data already on disk, with no re-inference: tabulate the `subtype` values on the 921 existing `other` events. A *clustered* distribution — a few hundred events sharing a handful of subtypes — means real event kinds are missing from the enum and should be added. A *scattered* one means the enum is adequate and better definitions alone will fix the distribution. Do this before changing the enum; adding members to a vocabulary the model already cannot navigate would make the problem worse.

**This is a strong argument for [feature 7](../features/07-externalise-prompts-and-templates.md).** Improving the wording above currently means editing a Python string constant in `analyzers/structured.py`, re-running inference over the corpus, and having no record on `analysis.json` of which wording produced which analysis. That is precisely the iteration loop feature 7's externalised prompts and `prompt_version` fingerprint exist to make survivable — and the fingerprint is decided to cover the JSON schema as well as the prompt text, which matters here because the primary half of this fix is a schema change, not a prose change.

### Medium

#### 30. `min_confidence` is applied to events but silently ignored for action items

**Severity:** Medium · **Location:** `src/email_to_disk/analysis/verify.py:284-303` (event loop at `:285-286` checks `min_confidence`, action-item loop at `:296-303` does not), `analysis/schema.py:134-140` (`ActionItem` has no `confidence` field)

The event loop applies the `min_confidence` check; the action-item loop doesn't, because `ActionItem` has no `confidence` field at all.

```
min_confidence=0.8, both records citing the same quote:
  event      verified=False reason='confidence' (confidence 0.10)
  actionitem verified=True  reason=''
```

**Re-verified today** — behaviour is byte-for-byte identical to the original report. What changed is documentation, not function: the module docstring (`verify.py:40-44`) now states outright that "`min_confidence` applies to events only, because `ActionItem` carries no confidence field to compare." That converts this from a silent gap into an acknowledged, named limitation, which is worth something, but the setting itself is still not documented at its own definition site (`AnalysisSettings.min_confidence`) as event-only, and `ActionItem` still cannot express low confidence at all.

**Fix:** add `confidence` to `ActionItem` (the schema drift guard will enforce it), or document the setting as event-only at its own definition, not just in `verify.py`'s module docstring. Probe: `probe-analysis/p7_merge_verify.py`.

### Low

#### 14. Three of four JSON writers are not atomic

**Severity:** Low · **Location:** `src/email_to_disk/storage.py:464-471` (`save_export_state`, atomic tmp+`replace`) vs `:848-852` (`save_history`), `:858-861` (`write_master_timeline`), `:863-867` (`write_email_summary`)

`save_export_state` uses write-temp-then-`replace` and documents why; `save_history`, `write_master_timeline`, and `write_email_summary` still call `write_text` directly, so an interrupt truncates the file. Bounded damage for conversion history (there's a disk-scan fallback), but the asymmetry looks unintentional.

**Re-verified today** by reading all four functions — the three non-atomic writers are unchanged, no `.tmp`/`replace()` was added to any of them.

**Fix:** factor the temp-file-and-`replace` pattern out of `save_export_state` and reuse it in all four writers.

#### 37. `Event.precision` is model-authored and can contradict the `date` string it describes

**Severity:** Low · **Location:** `src/email_to_disk/analysis/schema.py:110` (`Event.precision: str  # day | month | year | unknown`), `:65-77` (`DatePrecision.coerce`, validates only that the value is one of the four enum members, not that it matches `date`), contrasted with `analysis/render.py:104-112` (`_date_sort_key`, which derives precision-like behaviour from parsing `date` itself)

`precision` is a separate free-text field the model fills in alongside `date`, with no cross-check against what `date` actually contains — nothing stops a stored record with `date="2024-07"` and `precision="day"`, or `date="2024-07-15"` and `precision="year"`. The extraction prompt asks the model to keep them consistent (`analyzers/structured.py:74`), but nothing enforces it, and `DatePrecision.coerce` only validates enum membership.

This surfaced while re-verifying entries 32/33: the render fix deliberately made the renderer *independent* of `precision` — sort order, dated-vs-undated placement, and the `⚠️ date not recognised` marker are all derived by parsing `date` itself (`parse_date`), never by reading `precision` — so a contradictory `precision` can no longer produce wrong rendered output. The contradiction in the stored data itself is unresolved, though, and lives in `schema.py`, not `render.py`. Any future direct consumer of `analysis.json` that trusts `precision` at face value (rather than re-deriving it from `date`, the way `render.py` now does) would reproduce a version of entry 33's original bug.

**Fix:** either drop `precision` as a stored field and derive it from `date` on read (a schema 3 change), or validate it against the parsed `date` at verification/storage time and downgrade or flag records where they disagree.

## Fixed

### Critical

#### 20. The fuzzy quote-verification fallback accepted fabricated quotes, including flipped negations and altered amounts

**Severity:** Critical (was) · **Status:** Fixed, verified in current source

The old fallback (`_fuzzy_contains`) scored scattered character coverage against a window three times the quote's width, accepting at ≥0.92 — small enough that inserting "nicht", changing `1.250,00` to `9.250,00`, or stitching two unrelated words together all cleared the bar.

Current source (`analysis/verify.py`) replaces this entirely with a word-alignment near-miss check: `quote_occurs` (`:99`) → `_near_miss_contains` (`:118`) → `_words_align` (`:184`, same word count and order required) → `_within_one_edit` (`:200`, at most one word may differ, by at most one character, with digits matched exactly). All four original false-positive cases are now rejected:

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

Current source (`analysis/analyzers/structured.py:155-180`, `_event_key`) now includes the source file and the normalised quote (`normalise_for_matching(event.source.quote)`) in the key, plus `subtype`.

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

Current source adds `load_for_update` (`analysis/store.py:226-244`), returning `(analysis, writable)` so "absent" and "present but unreadable" are distinguishable. `analysis/pipeline.py:89-93` now checks `writable` and leaves the file untouched (counted as `skipped`, not re-analysed) when it's `False`; `load_quietly` (still `None`-collapsing) is only used by the read-only `render_mailbox` path now, never before a `save()`.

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

Current source (`analysis/verify.py`) ranks candidate anchors by **rarity** in the source rather than length (`_anchor_indices`, `:221-238`, `sorted((len(positions[token]), ...))`), and the `_MAX_ALIGNMENTS = 1000` budget (`:81`) is a local counter reset per `_near_miss_contains` call rather than a single global budget shared across all anchors.

```
95,659-char fixture, quote correct except one dropped character:
  verified against ONLY its own paragraph : True
  verified against the FULL document      : True   (was: False)
```

Same near-miss quote, same verdict regardless of document length. Probe: `probe-analysis/p4_anchor_budget.py`, `p4b_anchor_budget.py` (adapted).

### Medium

#### 16. Schema migration turns non-dict junk records into empty, *verified* events

**Severity:** Medium (was) · **Status:** Fixed, verified in current source

`_migrate_1_to_2` used to map a non-dict record to `{}`, and `event_from_dict` filled in defaults — including `verified=True` — so junk in a v1 file became verified records the renderer printed as `(no description)`.

Current source (`analysis/store.py:110-117`) now checks `isinstance(record, dict)` and skips (with a printed warning) any record that isn't one, rather than materialising an empty one. A non-list `events`/`action_items` value is likewise now caught and replaced with `[]` with a warning (`:105-107`), rather than silently dropped.

```
v1 file events: ["just a string", 42]
-> both entries dropped with: "⚠️  Migration to schema 2: dropping a 'events' entry that is not an object."
-> no fabricated verified=True records
```

Verified by reading and by direct migration of a crafted v1 file.

#### 32. Model-authored text broke the Markdown structure and detached a record from its provenance

**Severity:** Medium (was) · **Status:** Fixed, verified in current source

`_quote_line` used to flatten only the quote; `description`, `actors`, `subtype`, and `date` were interpolated raw. A newline in a model-written description — which happens routinely — turned one bullet into several, or opened a new `##` section, and the following `- source:` line attached to whatever the injected text left behind rather than to the actual event. The same hole was reachable via the `date` field: a model-authored date containing `"2024-07-15\n\n# Fake Timeline Section"` produced a literal injected `#`-heading in `render_master_timeline`'s output too, via `_date_sort_key`'s raw pass-through.

Current source (`render.py:151-183`, `_escaped`/`_code_span`) runs every model-authored field through one of two escaping helpers before interpolation: `_escaped`, for ordinary text, translates the characters that are dangerous anywhere on a line (`` \ ` | < > [ ] * _ ~ ``) and backslash-escapes a leading block-starter character or a leading `1.`/`1)`-style ordered-list marker; `_code_span`, for anything placed inside backticks, widens the fence past the longest backtick run already in the content instead of escaping, because a backslash is literal inside a code span. Nothing is deleted anywhere — the model's original text is recoverable by removing backslashes.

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

Current source (`render.py:47-112`, `_ISO_DATE`/`parse_date`/`_date_sort_key`) accepts strict ISO 8601 only — `YYYY[-MM[-DD[(T| )hh[:mm[:ss]]][zone]]]` — validated through `datetime.date` for the day component (so `2024-02-30` is rejected, not silently accepted), and refuses to guess at anything else. A date that can't be read this way, including the literal string `"None"`, is routed to the existing Undated Events section in `MASTER_TIMELINE.md` (or shown with the `⚠️ date not recognised` marker in a per-message summary) rather than being assigned a position in the chronology — but the model's original text is still printed, never dropped. Action-item `due` sorting goes through the same `_date_sort_key` now (`_action_item_sort_key`, `render.py:126-127`); it previously used a raw string compare that put `15.07.2024` ahead of every ISO date.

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
