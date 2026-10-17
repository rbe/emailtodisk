# A correction lives beside the analysis it corrects

Wave 97: [feature 41](../features/41-a-correction-a-re-run-cannot-erase.md) is built. A
hand-corrected sidecar survives `convert --force`, records are corrected in a per-unit
`corrections.json` that every view applies and no writer reads, and `INDEX_VERSION` 12 keeps
hidden records flagged. Part of the development log split described in
[`docs/waves/README.md`](README.md).

---

The owner asked whether the workshop could not only show the extracted, converted and summarised
data but also fix it. It could show it. There was nowhere to put a fix that the next run would
respect. And for one kind of fix, the obvious one, the pipeline destroyed it without a word:

- **A sidecar corrected by hand was overwritten by `convert --force` and by Redo → convert.**
  `convert_file` writes whenever the fresh text differs from the file, and a corrected file always
  differs. Nothing in `.sidecars.json` said what `convert` had written, so nothing could tell.
- **A record corrected in `analysis.json` was overwritten by the next re-summarise**, and nothing
  recorded that it had been corrected.

The owner accepted the seven recommendations on the feature page (17 October), and all six steps
of its order of work are built here.

## What changed

- **A sidecar knows what `convert` wrote** (`archive/provenance.py`, `convert/sidecar.py`,
  `convert/driver.py`).
  - `SidecarRecord` gains `sha256`, the digest of the bytes `convert` left, taken in the worker
    straight after the write, and `hand_edited`.
  - A sidecar whose bytes no longer match is **kept**:
    - by a plain run, `--force`, `--retry-failed` and the workshop's Redo;
    - before extraction, so no OCR is spent on it;
    - and named (`Kept hand-edited: report.pdf.md (pass --discard-edits to replace it)`,
      `Kept (Hand-Edited): N`).
  - `--discard-edits` first moves the owner's version to a hidden
    `.report.pdf.md.edited-<stamp>`, and moves it back if the fresh extraction fails.
  - A row with no digest gets the bytes found as its baseline (decision 6), and
    `--mark-edited PATH` protects a file corrected before that.
  - The Redo response names the kept files.
- **Records are corrected beside `analysis.json`** (`archive/corrections.py`,
  `analysis/review.py`, `analysis/correct.py`).
  - `corrections.json` holds `amend`, `hide` and `add` entries keyed on
    `(record, source_file, quote)` and narrowed by `was`.
  - `review.apply` returns the analysis a reader sees and one of five states per correction:
    `applied`, `agrees`, `changed` (still applied: decision 2), `ambiguous`, `dangling`.
  - `corpus correct` writes, `--list`s and `--withdraw`s, and fills `was` itself.
  - `--pick N` chooses between two records that cite one sentence.
- **What shows records reads them reviewed; what writes `analysis.json` reads them raw.**
  - Reviewed: `render`, the timeline `summarize` writes, `index`, the workshop's unit view,
    `report` and the absence join in `analysis/conversations.py`.
  - Raw: `summarize`'s reuse path, `reverify`, `refile`, and the two places that write
    corrections.
  - `store.save` refuses an analysis that carries a review mark.
  - `tests/test_review.py` lists every module that loads `analysis.json`, and on which side
    each one sits.
- **The index, version 12** (`index/schema.py`, `index/build.py`, `index/query.py`).
  - Records live in `all_events`, `all_action_items` and `all_participants`; `events`,
    `action_items` and `participants` are views without the hidden ones. Every existing query
    leaves hidden records out without being rewritten.
  - `query --include-hidden` shows them through TEMP views of the same names.
  - A `corrections` table holds each correction's state, and `documents.edited` marks hand-edited
    sidecars.
  - `index` prints `review: N correction(s) — …`, the hidden count, and a re-check list.
  - `query --corrections` lists every correction.
  - Amended, added and hidden records carry their marks in `query`, its JSON, the timeline and
    `unit_summary.md`, and so does a record from hand-corrected text.
- **The workshop** (`serve/corrections.py`, `POST /api/correct`, `serve/static/corrections.js`).
  - The unit view's records, its new action-item section and the gist get Correct, Hide, Restore,
    Undo and Withdraw.
  - Hidden records fold into an "N hidden by review" group.
  - Badges say *amended by review* with what was replaced, *added by review*, and *from
    hand-corrected text*. A file edited by hand says so under Contents.
  - A Corrections list shows each entry's state; dangling, ambiguous and changed entries are
    tinted.
  - The timeline's cards get the badges, Correct and Hide.
  - Redo → convert shows which hand-edited files it kept.
  - A write goes through the same `build_correction` as the command line and rebuilds the
    index; the page then shows the server's note that the Markdown files change at the next
    `render`.
  - Checked in headless Chromium against a synthetic archive (hide, restore, a refused and an
    accepted date, undo, two amends on one record, an action item, the gist, an added record,
    a prose unit, the timeline), and by `tests/test_serve_corrections_ui.py`, which runs the
    module under node.
- **Who said it, and what the model missed.**
  - `said_by` / `said_to` replace the parties the text gave, for every record citing that
    sentence, with the new evidence `review`.
  - `add` puts in a record whose quote passed the verifier's matcher when written, and is
    checked again wherever the text is read. It is `dangling` once the quote has left the text.

## What it deliberately left alone

- **`analysis.json`.** Not one write. Its stored shape is unchanged (`schema_version` 7), so no
  stored analysis is stale and no model call is needed. The review marks are dataclass fields
  that the storage schema leaves out by name, and `store.save` refuses to write one.
- **The verification rate.** `report` keeps every model figure raw: a hidden record still counts
  against it, and an amended one keeps its model values there. Corrections are a block of their
  own. Folding them in would let a human's fix flatter the model.
- **Received text.** `message_body.txt`, `email.eml`, a chat body and the attachments cannot be
  corrected. A misreading there is corrected on the record.
- **Identity.** A participant read off the envelope cannot be corrected, and a misspelt or merged
  name stays `people.json`'s. Only a record's `said_by` and `said_to` are overridable.
- **`add` in the browser.** The workshop cannot check a quote as it is typed, so adding a record
  is `corpus correct --add` only.
- **Sidecar editing in the browser** (decision 7). The workshop says a file was edited by hand.
  A sidecar can be 100,000 characters of OCR, and the owner's editor handles that better than a
  text box.
- **Translations** made before a sidecar was corrected still hold the old text. Nothing tracks
  that.
- **Who said an action item, in the unit view.** The page shows who said each event, from the
  index, as before. Action items had no section there until now, and their roles are not joined
  in yet, so the Said by / Said to fields of their Correct form start empty. A hidden record shows
  no `said:` line at all, because a hidden record gets no roles.
- **Setting a value back to the model's own** is refused ("The model's record already says
  that"). Undo, which withdraws the correction, is the way back. A second correction that only
  restates the model would be noise in the file.
- **`corrections.json` as training data.** It is, as a side effect, a labelled set of the model's
  mistakes. Feeding it to the fact corpus is a later idea, not built.
- **Running it on the owner's archive.** Only the owner does that. One step matters before their
  next `convert --force`: a sidecar they corrected before this wave has no digest, so it must be
  marked first (`convert --mark-edited`). The [Next queue](../DECISIONS.md#next) says so.
