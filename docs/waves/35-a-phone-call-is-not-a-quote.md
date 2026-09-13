# A phone call is not a quote

Wave 35: `annotate` writes a human off-channel note beside the unit so
`query --unanswered` no longer lists a phone-call closure as silence. Part of
the development log split described in
[`docs/waves/README.md`](README.md).

---

[Feature 22](../features/22-off-channel-resolution.md) named the gap:
`query --unanswered` reports an obligation that received no reply in the
archive. An obligation settled in a phone call, a meeting, a letter that never
arrived here, or a decision taken in person was listed as unanswered, and
nothing could tell the tool otherwise. That was feature 19's missing half, not
a new search.

Every extracted record rests on a verbatim quote from a source document.
`verify.py` throws away anything the cited file does not actually say. A note
about a phone call has no quote and no source file. It is a claim by a person
— true in a way nothing else in the archive is — and mixing the two would
launder a human assertion into the verified set. The title is the refusal:
the note is admitted as a second class of evidence, labelled so it cannot be
read as a cited source, and it never becomes an event.

## What changed

**On disk**, a sibling `annotations.json` in the unit folder (`schema_version`
1). Not in `analysis.json`: a re-analysis rewrites that file and must not
destroy the note. `ANNOTATIONS_FILENAME` is in `PIPELINE_OUTPUT_NAMES` (and
therefore excluded as an attachment / model input) and *not* in
`ANALYSIS_OUTPUT_NAMES`, so it is not analysis output — `summarize` does not
write it, and `store.save` / `_write_rendered` leave its bytes identical.
`index` treats the name as bookkeeping (`_BOOKKEEPING` in `index/build.py`),
not evidence.

Each note is keyed on `(source_file, quote)` — the same identity `verify.py`
uses — so a reworded description does not orphan it. A note whose quote
matches nothing in the stored analysis is stored anyway and reported as
dangling. Identity for *duplicates* is `(source_file, quote, on, note)`: the
same quote with a different note is a second entry; repeating the same four
fields is a no-op. Empty quote or note is refused. A corrupt file: `load`
warns and returns empty so index and render never crash on a hand edit;
`add` / `save` refuse rather than overwrite.

**CLI.** `email-pipeline annotate UNIT --quote '...' --note '...'` writes the
file and makes no model calls. `UNIT` is a folder name or an archive-relative
path when the name is not unique. `--file` is the source filename inside the
unit (default `message_body.txt`). `--on` is the date of the resolution.
`--medium` is stored as given (default `phone`; help names phone, meeting,
letter, in-person). `--with NAME` is repeatable. The command prints that
`query --unanswered` will see the note after `index`; it does not touch
SQLite. It never migrates `analysis.json`.

**Index.** `INDEX_VERSION` is 7 (it was 6). `index` reads `annotations.json`
into an `annotations` table. `query --unanswered` excludes an obligation
whose `(source_file, quote)` matches a note on the same unit (`NOT EXISTS`);
it reports how many obligations were closed that way (`off_channel`) instead
of listing them. A dangling note closes nothing.

**Render.** `_write_rendered` loads the notes and passes them into
`render_email_summary`. A matching event or action item in `email_summary.md`
gains ` — *human / off-channel*` plus medium, date, participants, and the
note text. Notes that match no shown record get a trailing `## Off-channel
notes` section. A prose-strategy summary stays the gist, byte for byte; notes
are not wrapped around it.

**Tests** in `tests/test_annotations.py` pin the filename split, index
version 7, CLI write-without-SQLite, the unanswered exclusion, action items
staying out of `--unanswered`, the render caption and dangling section, and
that summarize/render leave the file untouched.

The cost is an index rebuild (`INDEX_VERSION` 7; the database is derived) and
the usual one for a human-authored file: losing `annotations.json` loses the
closures; `query --unanswered` would list them again. No model calls. No
`analysis.json` rewrite.

## What it deliberately left alone

- **The timeline does not show off-channel notes.** `_timeline_entry` still
  calls `format_event` without annotations; shards and `MASTER_TIMELINE.md`
  are unchanged. The caption lives on `email_summary.md`.

- **Action items are still not in `query --unanswered`.** Wave 26's refusal
  holds: an `ActionItem` is the per-unit task list, not a graph obligation.
  A note whose quote matches only an action item is not dangling (render will
  caption it) and still does not close an unanswered row, because unanswered
  is events of the four obligation kinds only.

- **Annotations do not create events.** A phone call that agreed a new
  deadline is still a note on someone else's quote, not a timeline entry.
  `provenance: human` on an event is deferred: if a note ever rendered as an
  event it would have to carry that stamp everywhere, and `report` would have
  to count the two classes separately, or the verification rate would become
  meaningless.

- **`annotate` does not dual-write SQLite.** The user rebuilds with `index`.
  Auto-running `index` after a write was already refused for `summarize`
  (DECISIONS: an expensive command should not grow a second side effect; a
  stale index is visible). `annotate` is cheap, and the same visibility is
  the point: the CLI says so.

- **No UI.** CLI first. [Feature 17](../features/17-query-and-navigation-ui.md)
  is still the UI page; a later UI is a view over `annotations.json`, not the
  only way in.

- **[Feature 35](../features/35-remote-models-on-explicit-request.md)**
  (remote models) is held — it amends a hard rule; the owner's call.

- **14b / [feature 29](../features/29-naming-what-this-became.md)** stay last.
  The rename pass migrates a live archive; this wave added a filename, not a
  rename.

- **[§7.4](../AUDIT-2026-08-22.md#74-not-audited--treat-as-unknown-not-clean)**
  remains the audit-spine item before the local-only gate is treated as
  proven. It is not a product slice.

There is no queued next product slice. Remaining unbuilt product is 14b, then
[feature 29](../features/29-naming-what-this-became.md) (last). Feature 35 is
held.
