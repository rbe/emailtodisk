# The pipeline was named for the mail it no longer is

Wave 49: feature 29 — `corpus`, the import-* family, `--archive-dir`, `unit_summary.md`.
Part of the development log split described in [`docs/waves/README.md`](README.md).

---

A WhatsApp conversation had been summarised into `email_summary.md`. A folder of
scanned invoices was imported with `--dir`, described in help as *"Override output
mailbox directory"*. The acquisition command was called `export` — the mail server's
word for the operation, not this pipeline's. None of those names described what the
tool had become: a general-purpose pipeline for correspondence and documents from
several sources, producing a searchable, provenance-carrying *corpus*.

[Feature 29](../features/29-naming-what-this-became.md) named all of this and made
a recommendation. Four decisions settled on reading the page (the tool becomes
`corpus`, the CLI entry point is renamed while the Python package keeps its name,
`export` becomes `import-imap`, `import` becomes `import-files`). `unit_summary.md`
was recommended but its open-decision entry (#1 in
[`docs/DECISIONS.md`](../DECISIONS.md)) waited on the feature-29 rename pass to
run. The `--archive-dir` flag rename was the breaking half that the page said should
ride with the command renames rather than arrive on its own. Feature 14b shipped as
[wave 48](48-every-message-rewrote-the-map.md) and the artifact name question
settled (`.acquisition.sqlite3`). This wave is the one coordinated commit the page
called for.

**Before this wave:** the console script was `email-pipeline`; acquisition was
`export`, `import`, and `import-chat`; the flag was `--dir`; the per-unit summary
was `email_summary.md`.

**After this wave:** the console script is `corpus` (`email-pipeline` stays as a
hidden alias for one release); acquisition is `import-imap`, `import-files`, and
`import-chat` (`export` and `import` stay as hidden aliases for one release);
the flag is `--archive-dir` (`--dir` stays as alias; `dest` is unchanged); the
per-unit summary is `unit_summary.md` (`email_summary.md` stays in
`ANALYSIS_OUTPUT_NAMES`, read never written — the same read-old/write-new
migration `export_metadata.json` got).

## What changed

**Console script.** `pyproject.toml` gains `corpus = email_to_disk.cli:main`.
`email-pipeline = email_to_disk.cli:main` is kept for one release. The parser is
built with `prog="corpus"`. Old shims (`email-to-disk`, `convert-pdfs`,
`summarize-timeline`, `translate-markdown`) are unchanged.

**Acquisition family.** `COMMANDS` has:
- `Command("import-imap", …, aliases=("export",))` — IMAP acquisition, was `export`
- `Command("import-files", …, aliases=("import",))` — directory acquisition, was `import`
- `Command("import-chat", …)` — chat acquisition, unchanged

Aliases are not in `COMMANDS`, so `corpus --help` lists the real name once.
`COMMANDS_BY_NAME` holds both spellings for every command, so `export` and `import`
still dispatch. `args.command` reports whichever spelling was typed.

**`--archive-dir`.** `_add_output_dir` registers `--archive-dir` / `--dir` (both
spellings), `dest="dir"`, with help *"The archive this pipeline owns: where units
are written and analysed"*. `CLI_ARG_MAPPING` and every `args.dir` caller are
untouched because `dest` did not change.

**`unit_summary.md`.** `EMAIL_SUMMARY_FILENAME = "unit_summary.md"` in
`archive/units.py`. `LEGACY_EMAIL_SUMMARY_FILENAME = "email_summary.md"` stays in
`ANALYSIS_OUTPUT_NAMES` so an existing archive's leftover is never offered to the
model as a source document. `write_email_summary` writes the new name and does not
delete a leftover — the same contract `export_metadata.json` set. `ANALYSIS_OUTPUT_NAMES`
therefore holds both names, plus the older `summary.md`, which was on the list for
the same reason before this wave ran. Both names appear in `.gitignore`.

**`make` and user-facing `print()`.** `Makefile` uses `uv run corpus`. User-facing
`print()` calls say `corpus`.

**DECISIONS #1 closed.** `email_summary.md` → `unit_summary.md`. `summary.md`
stays in `ANALYSIS_OUTPUT_NAMES` only, and the reasoning stands: re-adopting it
would collide with the rule that exists to prevent "the summarizer summarised its
own summary".

**Tests that pin it.** `tests/test_cli.py` covers: family names and aliases in
`COMMANDS_BY_NAME`; `--archive-dir` accepted, `args.dir` set; both console-script
names declared in `pyproject.toml`; `corpus --help` does not say `email-pipeline`.
`tests/test_storage.py` covers: `write_email_summary` writes `unit_summary.md`; a
leftover `email_summary.md` is left alone; both names are in `ANALYSIS_OUTPUT_NAMES`.

## What it deliberately left alone

**Python package `email_to_disk` and git history** — [feature 29's own
Decided](../features/29-naming-what-this-became.md) paragraph: renaming the package
rewrites every path in `docs/waves/` and `docs/bugs/`, which is the project's
record of itself. The history is *true* — the tool was called `email-pipeline` then.
A rename is a commit, not a lie.

**Python identifiers** — `run_export`, `write_email_summary`, `export_emails`,
`EmailAnalysis`, `process_mailbox_timeline` and all others are unchanged. Renaming
`EmailAnalysis` waits on the next schema or prompt batch, which has its own
staleness cost.

**`settings.py` dual flat/nested merge** — wave 48's "What it deliberately left
alone" section named this as feature 29's job or a third dedicated pass. It did
**not** ride: this is archive-format migration layering, not a name, and stuffing
it into the rename commit would be the "also quickly" the
[REFACTORING.md](../REFACTORING.md) steering document forbids. Still open; no third
pass of the CLI rename is implied.

**Hidden aliases last one release** — `email-pipeline`, `export`, `import`, `--dir`
all continue to dispatch correctly. No removal date is promised from this wave.

**`MASTER_TIMELINE.md`, `.acquisition.sqlite3`, `chat_state.json`, timeline month
shards, `export_state.json`** — none of these were renamed here and none were claimed
to need renaming by feature 29. The naming table in feature 29 showed three of eight
artifact names already correct; `export_state.json` was settled as folding into
`.acquisition.sqlite3` by wave 48 (DECISIONS #5). These names are settled where
they stand.

**DECISIONS #9 (`people.json` editing) and #11 (input/output split inside unit
folders)** — still open, unchanged by this wave.

**Feature 35 held. A9 remains a deliberate leave.** `docs/AUDIT-2026-08-22.md` is
a dated snapshot and is not rewritten. Old wave files correctly said `email-pipeline`
for the world that was true then — they are not rewritten either.
