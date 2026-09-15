# The citation landed on a directory listing

Wave 51: `message:` points at `unit_summary.md`; `query --says-attached` compares a claim
to the recorded list; `query --unresolved-people` names the strings behind the unreachable
count. INDEX_VERSION 8. Part of the development log described in
[`docs/waves/README.md`](README.md).

---

Three surfaces that let the archive answer questions it already held, landed together because
they are one "answer my questions" slice.

Before this wave, the `- message:` line in a timeline entry linked to the unit *folder* — a
directory listing rather than anything readable. `query` could report how many mentions were
unresolved but not name them. And the "says attached, nothing attached" gap in
[feature 17](../features/17-query-and-navigation-ui.md) remained unbuilt: mail
`unit_metadata.json` already recorded an `attachments` list, and nothing compared a claim
in the body or subject to that list.

## What changed

### Citation-to-summary

`UnitLinks.summary(folder)` in `src/email_to_disk/analysis/links.py` is `unit()` plus
`/unit_summary.md` (constant `EMAIL_SUMMARY_FILENAME`). `_timeline_entry` now uses it for
the `- message:` line. `source:` still points at the cited document; `message:` now points
at `unit_summary.md` inside the folder rather than at the folder itself. The **Folder:**
line in the Messages section still points at the folder.

Ambiguous folder names (two units claiming the same name) and units missing from the tree
are still left unlinked, as before. The canonical `unit_summary.md` is always chosen — even
when a leftover `email_summary.md` exists in the folder. No schema change.

Closes the "Also worth doing" bullet in [feature 31](../features/31-linked-citations-in-the-timeline.md)
and settles DECISIONS #19 ("Link the *message* to its summary rather than its folder").

### Says attached, nothing attached

INDEX_VERSION bumps to **8**. Three new columns on the `units` table:

- `attachment_count` — `NULL` when the metadata recorded no attachment list (chat and
  import-files units, where no `attachments` key exists); `0` when the list was recorded
  and is empty; `N` when N filenames were recorded.
- `claims_attachment` — `1` when the body or the subject contains a lexical attachment
  claim; `0` otherwise.
- `attachment_claim` — the matched span as written, or `''` (the column is `NOT NULL`).

Matching is in `src/email_to_disk/index/attachment_claim.py`: lexical, German and English,
no model call. Bare `Anlage`/`Anlagen`/`Anhang` are deliberately excluded — they appear
in ordinary German prose without implying an attachment. Only contextualised forms match:
`im Anhang`, `als Anhang`, `in der Anlage`, `als Anlage`, `Anlagen:`, `Anhang:`. English
matches `attached`/`attachment(s)`, `enclosed`, `enclosing`.

Finding: `claims_attachment = 1 AND attachment_count = 0`. Units where `attachment_count`
is `NULL` (unknown — no list was recorded) are excluded from the finding and counted in a
separate note. Chat and import-files units are always in the unknown bucket, by construction.

`corpus query --says-attached` surfaces this. Unit-level; intersects with other `query`
filters. The denominator notes every time how many units recorded a list, how many of
those claim, how many of those recorded none, and how many are unknown. `--json`
carries those four counts as `units_with_a_recorded_list`, `claiming`, `findings`, and
`unknown`. Combining `--says-attached` with `--unanswered` or `--unresolved-people` is
refused — separate questions have separate denominators.

Closes the "says attached, nothing attached" gap in
[feature 17](../features/17-query-and-navigation-ui.md).

### Unresolved people listing

`corpus query --unresolved-people` lists the mention strings whose resolution is `unknown`
or `ambiguous`, grouped by string, counted, and ordered by count descending. It writes
nothing.

Strings that resolve to `shared` (naming an organisation or a role) are counted in a note
and **not listed** — they name no individual, and the count is the useful thing.

`index` continues to print the resolution breakdown as counts and never prints names.

DECISIONS #9 (`people.json` editing) **remains open**. Its recommendation is updated:
`--unresolved-people` is now how you determine whether the unreachable count is
merge-shaped (a small number of strings each responsible for many unresolved mentions,
actionable in an afternoon) or noise-shaped (many unique strings each appearing once, where
a merge pass would cost more than it is worth).

## What it deliberately left alone

- **Chat and import-files attachment status.** Those units have no `attachments` key in
  their metadata — `attachment_count` is `NULL` by construction, so they are always in the
  unknown bucket and never in the finding. This is correct: neither source records whether
  the sender intended an attachment.
- **`people.json` writer.** `--unresolved-people` lists; it does not merge. DECISIONS #9
  stays open.
- **Embeddings and the UI.** [Feature 17](../features/17-query-and-navigation-ui.md)'s
  browser interface, FTS5 semantic layer, and per-person absence are unchanged.
- **Per-person absence.** *Who went quiet* in the per-person sense still waits on the
  entity model; `--unresolved-people` names the strings behind the unreachable count but
  does not answer the absence question.
- **`EmailAnalysis.folder` field.** Still stores only the directory name, not the
  mailbox-relative path. The resolver makes the distinction moot for every reader that
  matters; correcting the field is a schema version for something derivable.
- **Leftover `email_summary.md`.** When both filenames exist in a folder, `unit_summary.md`
  is always chosen as the link target; the leftover is never preferred.
