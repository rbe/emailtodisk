# The suite could not see a seam

Wave 23: audit Phase 1. One end-to-end test per source kind, synthetic chat and
directory generators, people tests that go through the real chat importer, and
two mechanical checks (C3, L14). Part of the development log split described in
[`docs/waves/README.md`](README.md).

---

The 22 August audit's diagnosis was that every remaining data-loss class lived
on a boundary the suite never crossed. Stages were tested against hand-built
folders. Acquisition was tested by inspecting `unit_metadata.json`. Nothing
asked whether a file the importer just copied was still a fact after convert,
summarize, render, index and query. That is why L1, L11, L12 and EXT-2 survived
a green suite, and why every prompt measurement was a measurement about mail.

This wave is that boundary, in the order the audit asked for: L16, then L3,
then L2, then the cheap mechanical checks. It does not implement Phase 2.

## L16 — one run per source kind

[`tests/test_seams.py`](../../tests/test_seams.py). Real acquisition, then the
real convert → summarize → render → index → query path. The analyzer is a stub
that quotes every `SEAM-*` marker already in the source text. IMAP is an
in-memory fake. Nothing opens a socket.

- **Mail.** `export_emails` against `FakeIMAP`. Body marker and a `.txt`
  attachment marker both survive. Header participants are still on
  `analysis.participants` — mail has an envelope.
- **Directory.** `import` of a tree that includes a user's `summary_2021.md`
  (EXT-2). The acquisition record beats the `summary_*` filename rule;
  `load_unit` still hands the file to analysis; convert still extracts the
  sibling `.txt`.
- **Chat.** `import-chat` of a WhatsApp export. Metadata records
  `participants == ["Anna", "Ralf"]`. After [wave 24](24-the-export-already-knew-who-spoke.md)
  those names are on `analysis.participants` with `provenance=headers`. This
  wave asserted they were empty: that was L1, documented rather than papered
  over.

Event text is checked in `timeline/*.md`. `MASTER_TIMELINE.md` is the index
[feature 14](../features/14-scale-sqlite-state-and-sharding.md) made it; looking
only there would have passed a pipeline that dropped every event.

## L3 — generators, and a corpus that is not mail

[`tests/fixtures/chat.py`](../../tests/fixtures/chat.py) and
[`tests/fixtures/directory.py`](../../tests/fixtures/directory.py). iOS / Android
/ 12-hour clocks, 1:1 and group, system notes, media placeholders, Telegram
replies; a typical directory tree and the EXT-2 `summary_*` shape. Coverage
specs round-trip through the real parsers.

The fact corpus gained three groups — WhatsApp request/deadline, Telegram
payment, imported directory invoice — so `scripts/bench_prompt.py` and
`--run-model` are no longer a mail-only instrument.
[`tests/fixtures/corpus.py`](../../tests/fixtures/corpus.py) `materialise_fact_corpus`
runs the real importers. Sources sit *outside* the archive:
`list_unit_dirs` treats an underscore in a directory name as a unit.
`group_for_folder` takes the longest `SUBJECT_FOR` match, so `Chat_Unterlagen`
is not scored as mail `Unterlagen`.

The directory invoice is Markdown. Feature 12: an imported `.md` needs no
conversion. A later `.txt` group would need `convert` after import;
`materialise_fact_corpus` already runs it, as production does.

## L2 — `chat_unit()` goes through the importer

[`tests/test_index_people.py`](../../tests/test_index_people.py). The helper
writes a WhatsApp export under `archive/.exports/` (hidden, so
`list_unit_dirs` skips it) and runs `run_chat_import`. This wave copied the
importer's `participants` into `analysis.json` because the person model still
indexed analysis.json. [Wave 24](24-the-export-already-knew-who-spoke.md)
removed the copy: `index` reads the acquisition record. Speakers have to
appear in the export; they are not a parallel source of truth.

## C3 and L14

**C3.** `all --only pdf` parsed and did nothing: `run_all` called `export` and
`summarize` and dropped `args`. It now forwards into `run_convert` and
`run_summarize`. [`tests/test_cli.py`](../../tests/test_cli.py) enumerates
argparse dests from `COMMANDS` and fails when a flag is advertised and never
read.

**L14.** [`tests/test_bugs_tally.py`](../../tests/test_bugs_tally.py) recounts
`docs/bugs/*.md` from the `**Severity:**` / `**Status:**` lines and compares
the area table, the summary table, and the prose tally in
[`docs/bugs/README.md`](../bugs/README.md). It does not parse README as an
area file. Status often shares the Severity line; the recount reads it there.

## What it deliberately left alone

- **Phase 2.** L1/I7 and I1 landed as
  [wave 24](24-the-export-already-knew-who-spoke.md); L5 and I4/I5/I6 as
  [wave 26](26-a-task-is-not-an-obligation.md).
- **14b** and the [feature 29](../features/29-naming-what-this-became.md) CLI /
  artifact rename.
- **[Feature 34](../features/34-pdf-comment-anchoring.md)** — worth doing, and
  no longer waiting on L1/I7 and I1. Landed as
  [wave 27](27-a-comment-needs-the-text-it-was-written-about.md).
- **[`docs/AUDIT-2026-08-22.md`](../AUDIT-2026-08-22.md)** is a snapshot. This
  wave does not rewrite it and does not fold its findings into `docs/bugs/`.
  That fold is the last item of the audit's own plan.
- No mailbox is pointed at. No network. Convert/summarize in these tests are
  the stubbed, in-process path against synthetic fixtures.
