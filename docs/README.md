# docs

Three kinds of project documentation, each split into a directory of focused files with its own
index:

| directory | what it is | when to read it |
|---|---|---|
| [`waves/`](waves/README.md) | The chronological development log — what each refactor wave changed, why, and what it deliberately left alone. | Before proposing structural work: it answers "why is it built this way" for almost everything in `src/`. |
| [`bugs/`](bugs/README.md) | Audit findings, one file per pipeline area (export, extraction, analysis, LLM provider layer, config/CLI, translator), grouped by status then severity. | Before touching a given area, to check its known-broken and known-fixed state. Bug numbers are stable identifiers — referenced from commit messages, from `features/`, and from each other. |
| [`features/`](features/README.md) | Design ideas, one file per idea — from the audits and from the project owner. Built ideas keep their file and number and gain a *What shipped* section. | When deciding what to work on next, or when a bug's "Fix" note points here for the larger design it belongs to. |
| [`DECISIONS.md`](DECISIONS.md) | The open decisions register: what is *not* settled, with options and a recommendation for each. Settled decisions stay in the page that made them, so nothing is duplicated here. | When picking up the project, or when a change wants a decision nobody has made yet. |
| [`artifacts.md`](artifacts.md) | Every file the pipeline reads or writes, what stage owns it, and what losing it costs. | When a filename in an archive is unfamiliar, or before adding a new one. |
| [`backends.md`](backends.md) | A single document, and the only one written for someone *running* the pipeline rather than changing it: what constrained decoding is, why `enable_thinking` silently cancels it on one backend, and how to check what you are actually getting. | Before a long run, and any time output comes back malformed or a run is much slower than expected. |
| [`AUDIT-2026-08-22.md`](AUDIT-2026-08-22.md) | A dated outside audit: 61 findings against the code *and* against the claims the documents above make about it, with a diagnosis and a sequencing. Not folded into `bugs/` yet — folding it is the last item in its own plan. | When picking up the project, and before starting anything: it says which of the documents above are currently telling you something untrue. |

`backends.md` is a single file rather than a directory: it answers one question and needs no
index. `AUDIT-2026-08-22.md` is dated rather than named for its subject because it is a snapshot:
a later audit gets its own file rather than overwriting this one. Each of the three directory indexes (`README.md` in each) has the full summary — a status/severity table for
bugs, a chronological list for waves, a ranked list for features — and links into the individual
files.
