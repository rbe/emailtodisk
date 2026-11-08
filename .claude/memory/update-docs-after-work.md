---
name: update-docs-after-work
description: Same change as the code — update the page that tracks that work
type: project
---

The docs are how the project tracks itself. Code that ships without them is
untracked work. Update them **in the same change**, not as a follow-up.

[docs/README.md](../../docs/README.md) is the read map. This file is the write
map. Do not invent a parallel log, and do not duplicate: a settled decision
lives on the page that made it, not copied into `DECISIONS.md`.

**Which file**

| what you did | where it goes |
|---|---|
| A refactor, incident, or slice of work with a why | New `docs/waves/` file *and* a row in `docs/waves/README.md`. Record what changed, why, and what it deliberately left alone. |
| Closed, reopened, or re-scoped a numbered bug | The area file under `docs/bugs/` (status first) *and* the counts in `docs/bugs/README.md`. Numbers stay stable. |
| Built, diverged from, or answered an idea | **What shipped** / **Decided:** on that `docs/features/` page. Built ideas keep their number and file. Add a row to the Built table in `docs/features/README.md` when it first ships. |
| Settled an open decision | Move it off `docs/DECISIONS.md` onto the feature (or wave) page. Leave no second copy. |
| Closed or partly closed a finding of a dated audit (`docs/AUDIT-*.md`) | The wave, bug or feature page that did it, *and* that audit's status banner, naming the wave. The findings themselves stay as written. |
| Added, renamed, or stopped writing an archive file | `docs/artifacts.md`. |
| User-facing command or behaviour | `README.md`. |
| Agent-facing rule or orientation | `CLAUDE.md` kernel (hard rules and style), or `.claude/memory/` — not both for the same prose. A wave does not belong in `CLAUDE.md`. Commands, tests and prompts live in `pipeline-orientation.md`. A role's briefing and scope go in `.claude/agents/`, a procedure in `.claude/skills/`; both point at a rule rather than restating it. |

**Do not**

- Rewrite a dated audit's findings (`docs/AUDIT-*.md`). Each is a snapshot; a later audit gets its own file. Note closures in waves/bugs/features, and move the finding on that audit's status banner — the one part that is kept current.
- Leave present-tense "next" / "unbuilt" / "open" on a page the code has already settled — that is how L10 happened.
- Skip the directory index when you add a file. The index is the summary; the file is the body.
