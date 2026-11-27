---
name: corpus-pipeline
description: States how corpus, its pipeline (acquire, convert, summarize, render) and its tools behave, and the rules a change breaks without a failing gate. Use with r-develop for each change under src/email_to_disk/, tests/, scripts/, or the Makefile, and with r-review when an agent reports its work.
---

The general rules in `CLAUDE.md` apply. `r-develop` gives the steps. This skill adds the rules of this project.

<purpose>
`corpus-pipeline` describes how `corpus`, its pipeline, and its tools behave. It names what a change must keep, and where the long reference is.
</purpose>

<steps>
1. Read the section of [reference.md](reference.md) for the area of the change: acquisition, diagnostics, a long run, index and query, or prompts.
2. Before a change under `src/email_to_disk/llm/`, read [ADR-0001](../../../docs/adr/ADR-0001.md).
3. Before a change to a prompt, the extraction schema, the model, or a decoding setting, stop and invoke `corpus-measure`. The baseline is measured before the edit.
4. Before you add, rename, or remove a file that the pipeline reads or writes, read [docs/artifacts.md](../../../docs/artifacts.md).
</steps>

<rules>
Code:

- A stage takes the one frozen `PipelineSettings`. Do not pass a parameter beside it. ([ADR-0010](../../../docs/adr/ADR-0010.md))
- A command is an entry of `cli.COMMANDS` in `cli.py`. A flag that parses and does nothing is a defect. ([ADR-0010](../../../docs/adr/ADR-0010.md))
- Acquisition writes an analysis unit: a folder with `unit_metadata.json`. `import-imap`, `import-files`, `import-chat`, and `import-url` write the same shape. ([ADR-0005](../../../docs/adr/ADR-0005.md))
- The staleness axes are `--redo-before`, `--redo-changed-sources`, `--redo-changed-prompt`, and `--redo-changed-model`. `--only-kind` is not a fifth axis. It narrows what `--force` touches. ([ADR-0007](../../../docs/adr/ADR-0007.md))
- A changed byte in a file under `src/email_to_disk/prompts/` changes `prompt_id`. Each stored analysis is then stale. ([ADR-0007](../../../docs/adr/ADR-0007.md))
- Code that writes `analysis.json` reads it raw. Code that shows records reads it reviewed. A new reader takes one side in `tests/test_review.py`.
- A day belongs to the declared `time_zone`, never to the zone of the machine. ([ADR-0012](../../../docs/adr/ADR-0012.md))
- A provider call site does not call `urllib.request.urlopen`. The gate checks the host and each hop. A failure of the local model starts no hosted call. ([ADR-0001](../../../docs/adr/ADR-0001.md))
- A path that the operator sees goes through `archive.display.shown_path(path, archive_root)`. A path that is stored goes through `ArchiveStorage.relative_to_root`.
- Names, docstrings, and defaults use no word of one domain, such as "legal", "case", or "court".

Tests:

- A test uses no network, no IMAP, no model, no Keychain, and no real config. Use `settings_for(root, **overrides)` of `tests/conftest.py`, the fixture `synthetic_mailbox`, or a generator in `tests/fixtures/`. A fetch is injected, or served on 127.0.0.1 behind a guard, as in `tests/test_import_url_hosts.py`.
- Write the test first and see it fail without the change. Say in the report that you saw it fail.
- Test the behaviour that the owner needs. Give a fixture the shape of the real input. An HTML fixture without `<meta>` once hid a converter that returned no text.
- A test does not depend on the zone of the machine. Set a zone in the test when the test is about zones.
- A test with a model or with OCR is marked `extraction_facts`, `relation_facts`, or `ocr`. It runs only with `--run-model` or `--run-ocr`.
- `tests/test_cli.py` compares the documented commands with `cli.COMMANDS`. A new command changes both.

Work:

- Edit a file of the project with Edit or Write. A RalfSkills hook refuses an inline Python script that writes one outside `build/`.
- Develop against `.bench/mailbox/` or the fixtures, never against a real mailbox. ([ADR-0002](../../../docs/adr/ADR-0002.md))
- Stage each path by name. Do not type `git add -A`, `git add .`, or `git add -u` without a path. The working copy can hold real mail, and a hook refuses these forms. On 18 August 2026 a command that staged the whole working copy put a real message into a commit.
- Check each report of an agent by hand. Run the gates yourself, use the behaviour from end to end, and compare the reports of two agents. Twice a report said that all tests passed while the code was broken: `html_to_text()` returned `""` for each document with `<meta>`, and no fixture had `<meta>`.
- Run `make test` alone, not in one command line with another program.
</rules>
