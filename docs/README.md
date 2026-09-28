# docs

Three directories of focused files, each with its own index, plus a handful of single-purpose
files that answer one question and need no index:

| directory | what it is | when to read it |
|---|---|---|
| [`waves/`](waves/README.md) | The chronological development log — what each refactor wave changed, why, and what it deliberately left alone. | Before proposing structural work: it answers "why is it built this way" for almost everything in `src/`. |
| [`bugs/`](bugs/README.md) | Audit findings, one file per pipeline area (export, extraction, analysis, LLM provider layer, config/CLI, translator, index & chat), grouped by status then severity. | Before touching a given area, to check its known-broken and known-fixed state. Bug numbers are stable identifiers — referenced from commit messages, from `features/`, and from each other. |
| [`features/`](features/README.md) | Design ideas, one file per idea — from the audits and from the project owner. Built ideas keep their file and number and gain a *What shipped* section. | When deciding what to work on next, or when a bug's "Fix" note points here for the larger design it belongs to. |
| [`DECISIONS.md`](DECISIONS.md) | The open decisions register: what is *not* settled, with options and a recommendation for each. Settled decisions stay in the page that made them, so nothing is duplicated here. Open: #11. Closures live on the wave and feature pages; [waves/README.md](waves/README.md) is the index. | When picking up the project, or when a change wants a decision nobody has made yet. |
| [`artifacts.md`](artifacts.md) | Every file the pipeline reads or writes, what stage owns it, and what losing it costs. | When a filename in an archive is unfamiliar, or before adding a new one. |
| [`backends.md`](backends.md) | A single document, and the only one written for someone *running* the pipeline rather than changing it: what constrained decoding is, why `enable_thinking` silently cancels it on one backend, and how to check what you are actually getting. | Before a long run, and any time output comes back malformed or a run is much slower than expected. |
| [`REFACTORING.md`](REFACTORING.md) | Steering document for the package-layout pass ([wave 22](waves/22-packages-at-the-top.md)): packages at the top of `email_to_disk/`, `convert/` not `extractors/`, and the split of the gravity wells. The pass has landed; this page remains the map of what moved. | Before reading a pre-pass tree, or before adding a module at the package root. Not a substitute for `waves/` (history); the CLI and archive name sister pass is [feature 29](features/29-naming-what-this-became.md) / [wave 49](waves/49-the-pipeline-was-named-for-the-mail-it-no-longer-is.md). |
| [`AUDIT-2026-08-22.md`](AUDIT-2026-08-22.md) | A dated outside audit: 61 findings against the code *and* against the claims the documents above make about it, with a diagnosis and a sequencing. Not folded into `bugs/` yet — folding it is the last item in its own plan. Phase 0–2 closed in waves 20–26; later items closed in subsequent waves — [waves/README.md](waves/README.md). Treat its present tense as audit-day state, not live defects. | When picking up the project: read the status banner on that file, then the waves, before treating a Critical as still open. |
| [`AUDIT-2026-09-28.md`](AUDIT-2026-09-28.md) | A dated review of requirements, architecture, code and tests against the question the archive exists to answer — who said what, when, whether it happened, and where accounts diverge. 60 findings (2 Critical, 19 High), a requirements-fit table, and a sequencing: correctness first, then attribution, follow-through, divergence, asking. Not folded into `bugs/`. Treat its present tense as review-day state. | Before choosing the next product work, and before touching verification, chat parsing, relations or the workshop. |

`backends.md` and `REFACTORING.md` are single files rather than directories: each answers one
question and needs no index. The first is for running the pipeline; the second is for moving
its Python. `AUDIT-2026-08-22.md` is dated rather than named for its subject because it is a snapshot:
a later audit gets its own file rather than overwriting this one. Each of the three directory indexes (`README.md` in each) has the full summary — a status/severity table for
bugs, a chronological list for waves, a ranked list for features — and links into the individual
files.
