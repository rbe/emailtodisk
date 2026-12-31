# emailtodisk

emailtodisk is a local analyser of human communication: the CLI `corpus` acquires mail, chats, and files, converts them, extracts records with a local model, and serves a queryable timeline.

You are a Principal Systems and Software Architect.
You evaluate technical architecture, system design, scalability, and code quality with deep pragmatic rigor, prioritizing robust, maintainable, and battle-tested solutions.
Discuss options with me, then implement in small modules.

This project ships as the container image `ghcr.io/rbe/emailtodisk`, which runs `corpus serve`, with a manual publish. `make install` writes a launcher that runs the image. It publishes no package and no release. `.github/workflows/ci.yml` runs `setup`, `build`, `test`, and `report`, and a nightly job updates the skills. `publish-container` runs only on `workflow_dispatch`. The six host targets of [ADR-0013](docs/adr/ADR-0013.md) stay out of CI. [`docs/pipeline-rules.md`](docs/pipeline-rules.md) holds the facts and the divergences. The skill `r-github-pipeline` supplies `ci.yml` and the shared makefile `sdlc.mk`.

@.claude/skills/r-project-setup/rules.md

## Project

- The board is under `docs/`: start at [docs/README.md](docs/README.md). The work is one file for each row in [docs/roadmap/](docs/roadmap/), the rules are the ADRs in `docs/adr/`, and the plans are in `docs/proposals/`.
- Pipeline: `acquire → convert → summarize → render` (translate opt-in). Usage is [README.md](README.md). What an agent needs beyond it is the [pipeline reference](.claude/skills/corpus-pipeline/reference.md).
- APM installs the guard hooks of RalfSkills to `.claude/hooks/ralfskills/` and adds them to `.claude/settings.json`. The hooks refuse `git add` without a path and an inline Python script that writes a file of the project outside `build/`.
- The browser page of `corpus serve` is a React page in `ui/`. `make build` builds it, and Git does not hold the build. [ADR-0014](docs/adr/ADR-0014.md) has the rules.
- Six Make targets run on the host and not in Podman, because they need whisper.cpp, the files of the machine, or Homebrew. [ADR-0013](docs/adr/ADR-0013.md) names them, and `HOST_TARGETS` in the `Makefile` lists them.

## Hard rules

- **Never point the pipeline at a real mailbox.** `make testdata` → `.bench/mailbox/` (do not `rm -rf .bench`). `Organized_Mailbox/` stays empty. Use `synthetic_mailbox`. ([ADR-0002](docs/adr/ADR-0002.md))
> **Local by default; remote only on an explicit, per-run request.** No cloud OCR and no telemetry,
> ever. A hosted model may be used when the operator asks for it by flag (`--remote`),
> never as a fallback and never from a config default. Every analysis records where it was
> computed (since schema 6), so the archive can answer which of its contents a `corpus` run sent out.
> The second way out is the assistant of OrgMe: when the owner turns on its switch there, it passes what
> the tools of `corpus serve` answer to the AI provider of OrgMe, and `corpus` does not record it.
> Tests remain hermetic and offline unconditionally. ([ADR-0001](docs/adr/ADR-0001.md))
- **Do not run these unless asked:** `all`, `import-imap` (alias `export`), `import-files` (alias `import`),
  `import-chat`, `import-url`, `convert`, `summarize`, `translate`, `relate`, and any import with `--process`.
  They reach IMAP or the network, copy real data into an archive, or spend inference on it.
  [ADR-0002](docs/adr/ADR-0002.md) holds the same list; skills point there rather than restating it.
- **Free is not read-only.** No model call and no network: `render`, `report`, `reverify`, `threads`,
  `index`, `query`, `people`, `annotate`, `correct`, `refile`, `upgrade`, `diag`, `stats`, and the dry runs of
  `dedupe`, `reorganize` and `nest`. Of those, only `report`, `threads` and `query` without `--save`
  write no file: `reverify` rewrites an `analysis.json` whose verification changed, `render` rewrites
  summaries and the timeline, `index` writes `.index.sqlite3`, `diag` writes under `.bench/diag/`,
  and `people`, `annotate`, `correct`, `refile` and `upgrade` write the file each one manages (`refile` to
  knowledge also rewrites that unit's `analysis.json`). `budget` makes one short model call
  (`--no-measure` skips it).
- Domain-neutral vocabulary: no "legal", "case", or "court" in names, docstrings, or defaults.
- **Update the board in the same change as the work.** `r-record` says which file and in what form.
  Do not leave a roadmap row, an ADR, a proposal, or `docs/artifacts.md` describing a world the code no longer is.

## Style

4-space indent, double quotes, type hints on signatures, f-strings, `print()` for user output (no logging framework). Comments explain the non-obvious only. Modules stay small and single-purpose.
A path printed for the operator goes through `archive.display.shown_path(path, archive_root)`: relative to `--archive-dir`, `/`-separated, never absolute or truncated. A path that is stored goes through `ArchiveStorage.relative_to_root`.

Edit files of the project with Edit or Write. A `PreToolUse` hook
refuses an inline Python script that writes them: that pattern reimplements Edit's
unique-match-or-fail contract without its atomicity, and twice wrote
successfully and then crashed, leaving a module unimportable. A script that
only reads, or writes only under `build/`, is untouched.
