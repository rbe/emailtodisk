# docs

The documents of the project that answer one question each. The `r-record` skill says where a board entry goes.

## Single documents

| file | what it is | when to read it |
|---|---|---|
| [`UPDATING_ARCHIVE.md`](../UPDATING_ARCHIVE.md) | In the repository root: the steps that an archive made by older code needs, each with its command, in order. | Before new code runs on an existing archive. |
| [`artifacts.md`](artifacts.md) | Each file that the pipeline reads or writes, the stage that owns it, and the cost of its loss. | When a file name in an archive is not known, and before a new file is added. |
| [`glossary.md`](glossary.md) | One row for each term that the owner and the agents use for one thing. `r-record` writes each row. | Before a text names a thing of the project, and before a new name is chosen. |
| [`groups-guide.de.md`](groups-guide.de.md) | In German, for a person who uses the browser UI: how to set up groups of people for a large conflict, with an invented example of 16 people and 11 groups. | Before the first group is created, and in each change to groups, which updates it. |
| [`backends.md`](backends.md) | For a person who runs the pipeline: what constrained decoding is, and how to check it for each backend. | Before a long run, and when output is malformed or a run is slow. |
| [`ocr-engines.md`](ocr-engines.md) | A comparison of the OCR of `convert` with Unlimited-OCR, Surya, and Docling, from December 2026, with a result and a next step. | Before a change to how `convert` reads scanned pages or images. |

## The old board

Until 26 November 2026 the board was `docs/waves/` (150 files), `docs/features/` (44 files), `docs/bugs/` (8 files), and `docs/DECISIONS.md`. The onboarding to RalfSkills v0.5.0 moved each fact that is still true to the roadmap, the ADRs, and the proposals, and then deleted these paths.

- The commit `b114953` is the last commit on `main` that holds the old board. `git show b114953:docs/waves/README.md` prints a file of it.
- Code comments, tests, and the single documents above still name old labels, such as "bug 42", "wave 110", "feature 38", and "DECISIONS #32". A link to one of the deleted paths has no target. The label names a file of the old board in that commit.
- A new roadmap row, ADR, or proposal names the old label of the fact that it holds.

On 27 November 2026 the owner deleted the three dated audits `docs/AUDIT-2026-08-22.md`, `docs/AUDIT-2026-09-28.md`, and `docs/AUDIT-2026-11-02.md`, and `docs/REFACTORING.md`. No finding of an audit was open: the last one, RQ12 of the review of 28 September 2026, closed with W-2 on 27 November 2026. Phase 4 of the review of 28 September 2026 is [W-16](roadmap/W-16.md), [W-17](roadmap/W-17.md), and [W-25](roadmap/W-25.md). Phase 3 of `REFACTORING.md` is [W-29](roadmap/W-29.md), [W-30](roadmap/W-30.md), and [W-31](roadmap/W-31.md). Its rules are [ADR-0003](adr/ADR-0003.md).

- The commit `ea125e7` is the last commit on `main` that holds these four files. `git show ea125e7:docs/AUDIT-2026-09-28.md` prints one of them.
- A code comment or a test that names a finding, such as "review RC8", "audit L4", or "old audit finding A5", names a row of that file in that commit.
