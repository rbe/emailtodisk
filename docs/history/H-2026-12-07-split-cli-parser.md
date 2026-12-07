---
id: H-2026-12-07-split-cli-parser
title: build_parser split into one function per command
status: closed
adrs: [ADR-0010]
skills: [r-develop, r-review, r-python]
roadmap: [W-49]
proposals: []
---

# build_parser split into one function per command

## Plan

`r-plan` was not invoked. The owner wrote "Continue" on 7 December 2026 after the merge of W-41. That starts the medium refactors of the simplify review of 6 December 2026. Refactor 5 splits large modules and functions in four pull requests. This is the second: `build_parser` in `cli.py` was one function of about 1,064 lines.

## Develop

The new module `src/email_to_disk/cli_options.py` now holds the eleven shared option helpers (`_add_llm_options`, `_add_force` and the others) and one `_wire_<command>` function for each of the 26 commands. The mapping `_COMMAND_OPTIONS` names the function for each command. The two `query` blocks, which sat before and after `relate`, are now one function `_wire_query`. `build_parser` stays in `cli.py` and went from 1,064 lines to 62: it creates the parser and the subparsers, adds `--dir` and `-v` as before, and then calls each wire function in turn. `cli.py` went from 2,430 to 1,082 lines, and `cli_options.py` has 1,456 lines. No import cycle exists, because `cli_options.py` imports nothing from `cli.py`. A read-only script compared the old and the new parser: the help text at 100 columns and every action (option strings, dest, default, choices, nargs, type, required, const, metavar) of the top parser and 32 command spellings matched with no difference. `ruff format` and `ruff check` pass.

## Review

See the pull request.

## Release

Not invoked yet.
