# 41. A correction a re-run cannot erase

One design idea proposed by the project owner, part of the set indexed in
[`docs/features/README.md`](README.md) — read that first for how these ideas rank against each
other.

**Status: BUILT** ([wave 97](../waves/97-a-correction-lives-beside-the-analysis-it-corrects.md)).
The owner accepted all seven recommendations (17 October); the proposal below is kept as it was
written, and [What shipped](#what-shipped) records what was built and where it differs.

---

## What was asked for

> Do we have a viewer so I can see extracted, converted and summarized data? Even tweak/modify
> it, when I see mistakes?

The viewer exists: `corpus serve` shows every unit's records, `said:` lines, converted text and
original files. The second half does not. A human who sees a wrong date, a record that should not
exist, or an OCR misreading has nowhere to write the fix that the next run will respect.

## What already exists

Some mistakes already have a durable home. Each was built as its own feature, and each keeps the
human's input in a file that a rebuild reads back rather than regenerates — the exception
[feature 17](17-query-and-navigation-ui.md#shape-relational-tables-plus-an-fts-index-do-not-reach-for-a-graph-database) made to "the index is
derived".

| mistake | where the fix lives today | survives a re-run? |
|---|---|---|
| one person split in two, or two merged | `people.json`, the People page | yes |
| an obligation settled by phone | `annotations.json` ([feature 22](22-off-channel-resolution.md)) | yes |
| a web page filed as correspondence | `register` in `unit_metadata.json` (`refile`, [feature 37](37-a-page-is-not-a-conversation.md)) | yes |
| a unit read by an older converter or prompt | Redo, `--redo-changed-*` | — it *is* the re-run |
| an OCR misreading in a converted file | hand-edit the `.md` sidecar | **only until** `convert --force` or the workshop's Redo → convert, which overwrite it without a word |
| a wrong date, kind, amount, owner or due date on a record | nowhere; editing `analysis.json` | **no** — any re-summarise of the unit replaces it, and nothing records that it was edited |
| a record that should not exist | nowhere | — |
| a record the model missed | nowhere | — |
| a wrong gist | nowhere; editing `analysis.json` | **no** |

The last five rows are this page.

The sidecar row is a hazard today, not only a gap. `convert_file` re-extracts on `--force` and
writes whenever the new text differs from the file on disk (`convert/sidecar.py`, the
`_unchanged_on_disk` check). A hand-corrected sidecar always differs from a fresh extraction, so
the correction is exactly what gets overwritten. The workshop's Redo → convert runs with
`force=True` (`serve/http.py`, `_handle_reanalyze_job`). Nothing in `.sidecars.json` can tell that
a sidecar was edited: it records the extractor, OCR, status and page count, not what was written.

## Two kinds of mistake, two kinds of fix

**A reading can be corrected; what was received cannot.** A PDF sidecar is the pipeline's
*reading* of a file that stays on disk beside it, and anyone can check the correction against the
original. `message_body.txt`, `email.eml`, a chat body and the attachments are what was *received*.
Editing them would change the evidence itself, and every quote verified against them would then
rest on text nobody sent. So:

- **Converted text** (sidecars only) is corrected in place, and protected — [Design §1](#1-converted-text-corrected-in-place-and-protected).
- **Records** (events, action items, participants, the gist) are corrected by an overlay beside
  `analysis.json`, never in it — [Design §2](#2-records-an-overlay-beside-analysisjson).

A misreading in a received text (a mail whose HTML became poor plain text) is corrected at the
record level, not by editing the body.

## What it must refuse

- **It never writes `analysis.json`.** [Feature 22](22-off-channel-resolution.md#where-the-data-lives)'s
  argument holds unchanged: every `--force`, `--redo-changed-prompt` and `--redo-changed-model`
  rewrites that file, and a correction destroyed by a re-run is worse than none, because nobody
  notices until it is needed.
- **A correction never makes a record verified.** *Verified* stays what `verify.py` checks: the
  quote occurs in the cited file. An amended record keeps its own grade and is marked
  `amended by review` everywhere it appears: in `unit_summary.md`, the timeline shards, `query`
  (and its JSON), the workshop and `report`. `report` counts reviewed records apart, so the
  verification rate keeps its meaning (the answer [feature 22](22-off-channel-resolution.md#open-questions)
  gave for human evidence, reused).
- **It never deletes a record.** Hiding one keeps it in `analysis.json` and in the index, flagged.
  Restoring it is one action.
- **It never drops a correction silently.** A correction whose record cannot be found after a
  re-analysis, or that matches more than one, is applied to none, and `index` reports it.
- **It never edits received text**, as above.
- **No model call**, anywhere in this feature.

## Design

### 1. Converted text: corrected in place, and protected

The human edits `report.pdf.md` in their own editor. Everything that reads converted text — the
loader, `verify`, `index`, the translator — already reads that one name. A second file read in
its place would be a new name rule, and name rules have cost this project bugs in both directions
([bugs 1, 2](../bugs/translator.md) and [19](../bugs/extraction.md); the reasoning is at the top of
`archive/provenance.py`).

What changes is that `convert` can tell an edited sidecar from its own output:

- **`SidecarRecord` gains `sha256`**: the digest of the text `convert` wrote, recorded on every
  write and on the "unchanged" path.
- **A sidecar whose bytes no longer match its digest was edited by hand.** A plain `convert`
  already skips it and now counts it ("kept 2 hand-edited files"). `convert --force` and the
  workshop's Redo → convert **keep it** and name it, instead of overwriting it.
- **`convert --discard-edits`** is the one way to replace an edited sidecar. It first moves the
  human's version to a hidden `.<name>.md.edited-<timestamp>` beside it. `is_pipeline_output`
  already treats every dotfile as the pipeline's own, so the copy can never become an input.
- **`index` records it** (`documents.edited`). A record whose quote comes from a corrected text
  says so (*from hand-corrected text*), because its verification is now against the human's
  reading of the original, not the extractor's.

After an edit, `summarize --unit <folder> --redo-changed-sources` re-analyses that unit from the
corrected text. The mtime signal it runs on is unchanged. Corrections keyed on quotes from the old
text will then not be found, and are reported (§2), which is why the order of work is: **text
first, records second.**

### 2. Records: an overlay beside `analysis.json`

A per-unit `corrections.json`, a sibling of `annotations.json` and on `PIPELINE_OUTPUT_NAMES` in
the same way, so it is never read as an input:

```json
{
  "schema_version": 1,
  "corrections": [
    {
      "record": "event",
      "source_file": "Rechnung.pdf.md",
      "quote": "zahlbar bis 15.03.2026",
      "was": {"kind": "deadline", "date": "2026-05-15"},
      "action": "amend",
      "set": {"date": "2026-03-15", "precision": "day"},
      "reason": "OCR read 03 as 05; fixed in the sidecar too",
      "created_at": "2026-10-17T10:12:00+02:00"
    }
  ]
}
```

- **`record`** is `event`, `action_item`, `participant` or `gist`.
- **`action`** is `amend`, `hide` or `add` (the last only if [decision 4](#4-records-the-model-missed) says yes).
- **What `amend` can set:**
  - on an event: `date`, `precision`, `kind`, `subtype`, `description`, `amount`, `currency`, `actors`;
    since [wave 118](../waves/118-the-leftovers-had-answers.md), also `payment_direction`
    (`sender_receives`, `sender_pays`, `unstated`; `to_sender`/`from_sender` until
    [wave 122](../waves/122-the-model-read-the-direction-backwards.md)) and `payment_state` (`due`, `paid`, `unstated`) on a
    payment, and `decision_outcome` (`accepted`, `refused`, `unstated`) on a decision. Set on an
    event of another kind, it is refused, naming the kind: the kind that counts is the one the same
    correction sets, else the one the reader sees with the unit's corrections applied. A later
    correction that changes the kind away leaves the earlier one in force without effect, because
    off its kind the field reads `unstated`;
  - on an action item: `description`, `owner`, `due`;
  - on a gist: its text.

  A participant can only be hidden. A misspelt name is an identity question, and `people.json`
  already answers it.
- **`set` can also name `said_by` and `said_to`**, for the case where
  [feature 40](40-who-said-it-and-when.md)'s letter cues read a document's author wrong. Such a
  name is resolved through the person model like any other, with evidence `review`. This is a
  separate step in the [order of work](#order-of-work-in-small-modules), so it can be cut.
- **A correction is withdrawn, not erased.** It gains `withdrawn_at` and stops applying, so the
  file keeps a record of who hid what and when.

**Finding the record.** The key is `(record, source_file, quote)`: the identity
[feature 22](22-off-channel-resolution.md#what-an-annotation-attaches-to) chose because a quote is
verbatim source text and survives a reworded description. Two records of the same kind can cite
the same sentence, for example a date and an amount from one line. When they do, `was` narrows the
match. `relations.json` already does the same: it stores each record's kind and quote "so a
re-summarise cannot silently re-attach a `yes` to a different obligation" ([`docs/artifacts.md`](../artifacts.md)).
Each correction ends in one of five states, which `index` counts:

| state | meaning | applied? |
|---|---|---|
| `applied` | one record matches, and its fields still equal `was` | yes |
| `agrees` | one record matches, and the model now says what the human said | no need: it reports that the correction can be withdrawn |
| `changed` | one record matches, but a re-analysis moved its fields away from `was` | see [decision 2](#2-when-a-re-analysis-moves-the-record) |
| `ambiguous` | more than one record matches, even with `was` | no |
| `dangling` | nothing matches: the quote changed, or the model no longer extracts it | no |

**One function applies it.** `analysis/review.py`:
`apply(analysis, corrections) -> (reviewed analysis, outcomes)`. The rule is: **what writes
`analysis.json` reads it raw, and what shows it reads it reviewed.**

- **Raw:** `summarize`'s reuse path (`store.load_for_update`), `reverify`, `refile`'s knowledge
  re-summarise.
- **Reviewed:** `render`, the timeline `summarize` writes at the end of a run, `index`, the
  workshop's unit view and `report`.

A test asserts the split, so a reader added later cannot show unreviewed records by accident.

A hidden event takes its relations with it from every view. `relations.json` keeps its verdicts,
and they come back on restore.

### 3. In the index (`INDEX_VERSION` 12)

- **`events`, `action_items` and `participants` gain `review`** (`''`, `amended`, `added`, `hidden`)
  and `review_was`: the replaced values as JSON, so the workshop can show "was 15.05., corrected to
  15.03.".
- **A `corrections` table**: one row per correction, with its state.
- **`documents.edited`**, from §1.
- **`query`** leaves hidden records out by default; `--include-hidden` shows them; `--corrections`
  lists every correction with its state. `--unanswered` leaves out a hidden obligation. That is a
  different outcome from an annotation: a note says the obligation was settled elsewhere, a hidden
  record says there was never an obligation.
- **The `index` coverage block** gains one line:
  `review: 12 corrections — 9 applied, 1 agrees, 1 changed, 1 dangling`.

### 4. Surfaces

- **CLI first**, as for `annotate`:
  - `corpus correct <unit> --file F --quote Q [--record event] --set date=2026-03-15 [--reason …]`
  - `--hide`, `--list`, `--withdraw N`.

  It refuses a quote that is not in the cited file, and refuses to overwrite a corrupt
  `corrections.json`, as `annotations.add` does.
- **The workshop writes the same file.**
  - The record card on the unit view and the timeline gets **Correct** (a form with the record's
    own fields), **Hide** and, on a hidden record, **Restore**.
  - A reviewed record and a record from hand-corrected text each carry a badge.
  - A file row in the unit view says *edited by hand*.
  - Writes take `_WRITE_LOCK` and rebuild the index, as People and Refile do.
  - The Markdown views update on the next `render`, and the workshop says so.

## Decisions for the owner

### 1. Where record corrections live

- **(a)** A per-unit `corrections.json` beside `annotations.json`.
- **(b)** One file at the archive root, like `people.json`.
- **(c)** A new section in `annotations.json`.

**Recommendation: (a).** It travels with the unit when `nest-mail`, `reorganize` or a re-parse
moves the folder, and losing one unit's file loses one unit's corrections. (c) would mix two
different claims in one file: "this happened elsewhere" and "the extraction is wrong".

### 2. When a re-analysis moves the record

The `changed` state: the human set a date, and a later re-analysis now extracts a third date.

- **(a)** Apply the human's values and list the record under "re-check" in `index`.
- **(b)** Stop applying and report.
- **(c)** Hide the record until the human looks.

**Recommendation: (a).** The human read the source sentence. A new prompt does not change what
that sentence says. The cost is a stale correction that keeps winning, and the re-check list is
what makes that visible.

### 3. Hidden records

- **(a)** Kept in the index, flagged, and left out by default.
- **(b)** Left out of the index entirely.

**Recommendation: (a).** `--include-hidden` and Restore need the rows, and a reader can always ask
what was hidden.

### 4. Records the model missed

- **(a)** Allow `add`. The quote must occur in the cited file (the same matcher `verify.py` uses,
  checked at write time). The record carries `added by review`, and `report` counts it apart.
- **(b)** Not in the first build.

**Recommendation: (a), as the last step**, after hiding and amending have been used on real
mistakes. It is the one action that puts a human-authored record into the timeline. That is what
[feature 22](22-off-channel-resolution.md#what-shipped) deferred for annotations, and here it is
safer only because the quote is still checked mechanically.

### 5. How converted text is corrected

- **(a)** In place, protected by a digest in `.sidecars.json` ([§1](#1-converted-text-corrected-in-place-and-protected)).
- **(b)** A separate `<name>.<ext>.edited.md` that every reader prefers over the sidecar.

**Recommendation: (a).** (b) keeps both texts side by side, but every reader has to learn a
second name, and a name rule is how bugs 1, 2 and 19 happened.

### 6. Sidecars written before the digest existed

There is no digest, so `convert` cannot tell whether such a file was edited.

- **(a)** Record the current bytes as the baseline the first time the new `convert` sees the
  file, and let `convert --mark-edited <path>` mark one the owner already corrected.
- **(b)** Treat every file without a digest as edited.

**Recommendation: (a).** (b) would make `convert --force` refuse the whole archive, including
the `convert --force --only pdf` step the [Next queue](../DECISIONS.md#next) asks for. The owner
is the only one who knows which files they edited before this shipped.

### 7. Editing in the workshop

- **(a)** Record corrections in the browser; converted text in the owner's editor.
- **(b)** Both in the browser.

**Recommendation: (a)** for the first build. A record correction is a short form. A sidecar can
run to 100,000 characters of OCR. An editor handles that better than a text box, and the workshop
only needs to show that the file was edited and offer Redo → summarize.

## What it deliberately leaves alone

- **Identity.** A wrong merge or a misspelt name is `people.json`'s, and stays there. Only a
  record's `said_by` and `said_to` are overridable here.
- **Off-channel facts.** Those are `annotations.json`'s. A correction says the extraction is
  wrong. A note says something happened that the archive does not hold.
- **The prompt.** A correction fixes one record. When the same mistake comes back across units,
  the cause is in the prompt or the schema, and that change goes through `bench-a-change`.
  `corrections.json` is, as a side effect, a labelled set of the model's mistakes. Feeding it to
  the fact corpus is a later idea and is not proposed here.
- **Rendered Markdown.** `unit_summary.md` and the timeline shards are never hand-edited.
  `render` rewrites them. They show corrections because `render` reads the reviewed analysis.
- **Translations.** A translation made before a sidecar was corrected still holds the old text.
  This feature does not track that.
- **Received text**, as [above](#two-kinds-of-mistake-two-kinds-of-fix).

## Measuring it

No model is involved, so there is nothing to benchmark. One number on the owner's archive decides
how much `was` matters. The question is how often a single sentence is cited by more than one
record of the same kind:

```sql
SELECT COUNT(*) FROM (
  SELECT unit_id, source_file, quote, kind FROM events
  WHERE quote <> ''
  GROUP BY unit_id, source_file, quote, kind HAVING COUNT(*) > 1
);
```

If that count is a handful, an `ambiguous` correction will be rare. If it is large, the workshop
should always fill `was` from the record the human clicked on, which it can do anyway.

Acceptance checks, one per step, all hermetic:

- A hand-edited sidecar survives `convert --force` and Redo → convert, and the run names it.
- `--discard-edits` leaves the hidden copy.
- A hidden record stays hidden after `summarize --force` with the stub provider, followed by
  `index`.
- A correction whose quote is gone is `dangling` in the index and in `query --corrections`.

## Order of work, in small modules

1. **Protect hand-edited sidecars.**
   - `SidecarRecord.sha256`, the edited check in `convert/sidecar.py` and the driver,
     `--discard-edits`, `--mark-edited`, and the workshop's Redo message.
   - It stands alone, and it closes the one silent overwrite that exists today.
2. **`archive/corrections.py` and `corpus correct`.** Write, list and withdraw, modelled on
   `archive/annotations.py`.
3. **`analysis/review.py`**, wired into `render`, the end-of-run timeline, the unit view and
   `report`, with the raw/reviewed test.
4. **Index version 12.**
   - `review` columns, the `corrections` table and `documents.edited`.
   - The coverage line, `--include-hidden` and `--corrections`.
5. **The workshop.** Correct, Hide and Restore, plus the badges.
6. **`said_by` / `said_to` overrides**, then **`add`**, if decisions 2 and 4 keep them.

Each step brings its own docs:

- `docs/artifacts.md` rows for `corrections.json`, the hidden copy and the `.sidecars.json`
  digest.
- The sidecar row's *derived?* column: an edited sidecar is no longer rebuildable by
  `convert --force`.
- The README's commands.

## What shipped

All six steps are built ([wave 97](../waves/97-a-correction-lives-beside-the-analysis-it-corrects.md)).

**Decided** (17 October): the owner accepted every recommendation.

1. Corrections live in a per-unit `corrections.json`.
2. When a re-analysis moves a record, the human's values still win, and `index` lists the record
   for re-check.
3. Hidden records stay in the index, flagged.
4. `add` is built, last, with a quote checked mechanically.
5. Sidecars are edited in place and protected by a digest.
6. A sidecar with no digest gets a baseline on first sight, and `--mark-edited` exists.
7. Records are corrected in the browser; converted text in the owner's editor.

No model call, no prompt change, and no change to the stored shape of `analysis.json`:
`schema_version` stays 7, `prompt_id` does not move, and no stored analysis is stale. An existing
archive rebuilds its index once (`corpus index`), because `INDEX_VERSION` is now 12 and `query`
refuses an older one.

| module | what it is |
|---|---|
| `archive/provenance.py` | `SidecarRecord.sha256` and `hand_edited`; `sidecar_digest`, `is_hand_edited`, `hand_edited_sidecars` |
| `convert/sidecar.py`, `convert/driver.py` | the edited check before extraction, `kept_edited`, `--discard-edits` with its hidden copy, `--mark-edited` |
| `archive/corrections.py` | the file: read, write, append, withdraw. Nothing about what a correction means |
| `analysis/review.py` | `apply(analysis, corrections) -> Review`: the five states, the review marks, `with_said` |
| `analysis/correct.py` | `build_correction`, which the CLI and the workshop share; `corpus correct` |
| `analysis/store.py` | `save` refuses an analysis carrying a review mark (`ReviewedAnalysisError`) |
| `analysis/render.py`, `pipeline.py`, `report.py`, `conversations.py` | the reviewed readers |
| `index/schema.py`, `index/build.py`, `index/query.py`, `index/corrections_view.py`, `index/timeline.py`, `index/unit_view.py` | `INDEX_VERSION` 12, the `corrections` table, `documents.edited`, `--include-hidden`, `--corrections` |
| `serve/corrections.py`, `serve/http.py` | `POST /api/correct`: correct, hide, or withdraw, by a record's position |
| `serve/static/corrections.js`, `query.js`, `timeline.js`, `redo.js` | Correct, Hide, Restore, Undo and Withdraw on the record cards, the badges, the Corrections list, and what Redo → convert kept |

The tests are `tests/test_sidecar_edits.py` (step 1), `tests/test_review.py` (steps 2–6) and
`tests/test_serve_corrections_ui.py` (the page's module, run under node). The
latter includes the test that lists every reader of `analysis.json` and which side of the split it
is on: a reader added later fails it until it is listed.

### Where the build differs from the page

- **A reviewed record carries its marks on the record itself.** `Event`, `ActionItem` and
  `Participant` gained `review`, `review_was` and `review_said`; `EmailAnalysis` gained
  `gist_review` and `gist_was`. None of these is stored: the storage schema leaves them out, and
  `store.save` refuses an analysis that carries any of them. Serialising one would have dropped the
  marks and kept the corrected values, storing a human's date as the model's.
- **Hidden records stay in place in the reviewed analysis.** The index numbers a unit's records by
  position (`relations.json` keys `<unit>#<ordinal>`), so dropping one would hand its verdicts to
  its neighbour. Every view filters with `review.is_hidden`.
- **In the index, hidden records are left out by views, not by each query.** The records live in
  `all_events`, `all_action_items` and `all_participants`. `events`, `action_items` and
  `participants` are views without the hidden ones, so every existing query leaves them out
  without being rewritten. `query --include-hidden` puts them back for one connection by creating
  TEMP views of the same names, which SQLite resolves before `main`'s. A hidden record gets its row
  and nothing else: no actor mentions, no full-text rows, no roles. No person or text query can
  reach it by another route, and `--include-hidden` shows it without who said it.
- **`was` is filled by `corpus correct` and the workshop, not typed.** It holds the values being
  replaced. When two records cite one sentence, it is widened (kind, date, amount, description …)
  until it tells them apart. `--pick N` chooses between them on the command line; the workshop
  names a record by position. `review_was` lists only fields whose value changed: a date set
  together with the precision it already had replaced the date, not the precision.
- **`said_by` / `said_to` are keyed by the sentence, not the record.** Who said a sentence is one
  answer for every record citing it, so an override applies to each of them. It replaces the
  parties the text gave, never merges with them. They carry the new evidence value `review`,
  listed first in `Evidence` because it is applied over everything else. The index resolves them
  through the person model like any other party. Where the quote lies (`location`) is not changed,
  but `render` shows a corrected `said:` line even where the quote could not be placed.
- **An added record is `verified`.** Its quote passed the matcher `verify.py` uses, when it was
  written and again at `render`, `index` and `report`, where the unit's text is read. That is all *verified*
  has ever meant. "A correction never makes a record verified" holds for `amend`: an unsupported
  record stays unsupported however it is corrected. An added record whose quote has left the text
  is `dangling` and appears nowhere. The workshop does not offer `add`, because the page cannot
  check a quote as it is typed; it is `corpus correct --add`.
- **`report` keeps every model figure raw** and prints a separate *Review* block: corrections by
  state, withdrawn ones, and records amended, hidden and added. A hidden record still counts
  against the verification rate, because that rate measures the model.
- **`--discard-edits` works without `--force`.** Alone it re-extracts only the hand-edited
  sidecars; with `--force`, everything. If the fresh extraction fails, the human's copy is moved
  back and the run says so. A failed re-extraction keeps the old digest. `--mark-edited` converts
  nothing and is refused beside any option that would.
- **A gist on a `prose` analysis cannot be corrected.** There the gist is the whole report.
- **Received text stays read-only, and a participant read off the envelope is not correctable.**
  It was never an extraction; a wrong name is `people.json`'s.
