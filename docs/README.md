# docs

Three kinds of project documentation, each split into a directory of focused files with its own
index:

| directory | what it is | when to read it |
|---|---|---|
| [`waves/`](waves/README.md) | The chronological development log — what each refactor wave changed, why, and what it deliberately left alone. | Before proposing structural work: it answers "why is it built this way" for almost everything in `src/`. |
| [`bugs/`](bugs/README.md) | Audit findings, one file per pipeline area (export, extraction, analysis, LLM provider layer, config/CLI, translator), grouped by status then severity. | Before touching a given area, to check its known-broken and known-fixed state. Bug numbers are stable identifiers — referenced from commit messages, from `features/`, and from each other. |
| [`features/`](features/README.md) | Design ideas, one file per idea — from the audits and from the project owner. Built ideas keep their file and number and gain a *What shipped* section. | When deciding what to work on next, or when a bug's "Fix" note points here for the larger design it belongs to. |

Each index (`README.md` in each subdirectory) has the full summary — a status/severity table for
bugs, a chronological list for waves, a ranked list for features — and links into the individual
files.
