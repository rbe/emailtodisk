# docs

The board of the project, and the documents that answer one question each. `r-record` writes each id and each board document.

## Where to write

| path | what it holds |
|---|---|
| [`ROADMAP.md`](ROADMAP.md) | The things to do: one table row for each feature, defect, and open question. A row is deleted when its slice closes. |
| [`adr/`](adr/) | The architecture and development rules. An ADR with the status `Accepted` is a rule for each change. |
| [`proposals/`](proposals/) | The plan of one roadmap row. The file is deleted when its slice closes. |
| `history/` | One file for each started slice. The folder does not exist until the first slice starts. |
| `ids.yaml` | One counter for each kind of id. `make id` writes it. |

History stays in Git.

## Single documents

| file | what it is | when to read it |
|---|---|---|
| [`UPDATING_ARCHIVE.md`](../UPDATING_ARCHIVE.md) | In the repository root: the steps that an archive made by older code needs, each with its command, in order. | Before new code runs on an existing archive. |
| [`artifacts.md`](artifacts.md) | Each file that the pipeline reads or writes, the stage that owns it, and the cost of its loss. | When a file name in an archive is not known, and before a new file is added. |
| [`backends.md`](backends.md) | For a person who runs the pipeline: what constrained decoding is, and how to check it for each backend. | Before a long run, and when output is malformed or a run is slow. |
| [`REFACTORING.md`](REFACTORING.md) | The map of the package layout pass of 22 August 2026: what moved and which names to use. [ADR-0003](adr/ADR-0003.md) holds its rules. | Before a tree from before that pass is read. |
| [`AUDIT-2026-08-22.md`](AUDIT-2026-08-22.md) | A dated audit of the code and of the claims of the documents. | For the reasons of an older decision. |
| [`AUDIT-2026-09-28.md`](AUDIT-2026-09-28.md) | A dated review against the question that the archive answers: who said what, when, whether it happened, and where accounts differ. | Before the next product work is chosen. |
| [`AUDIT-2026-11-02.md`](AUDIT-2026-11-02.md) | A dated review of the agent instructions and of the documents against the code. | For the reasons of an older decision. |

Each dated audit is a snapshot. Its findings stay as they were written on that day.

## The old board

Until 26 November 2026 the board was `docs/waves/` (150 files), `docs/features/` (44 files), `docs/bugs/` (8 files), and `docs/DECISIONS.md`. The onboarding to RalfSkills v0.5.0 moved each fact that is still true to the roadmap, the ADRs, and the proposals, and then deleted these paths.

- The commit `b114953` is the last commit on `main` that holds the old board. `git show b114953:docs/waves/README.md` prints a file of it.
- Code comments, tests, the single documents above, and the dated audits still name old labels, such as "bug 42", "wave 110", "feature 38", and "DECISIONS #32". A link to one of the deleted paths has no target. The label names a file of the old board in that commit.
- A new roadmap row, ADR, or proposal names the old label of the fact that it holds.
