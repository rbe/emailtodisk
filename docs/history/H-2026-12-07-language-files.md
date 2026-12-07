---
id: H-2026-12-07-language-files
title: One TOML file per language for the words the readers compare
status: closed
adrs: [ADR-0003]
skills: [r-develop, r-review, r-python]
roadmap: [W-57]
proposals: [P-11]
---

# One TOML file per language for the words the readers compare

## Plan

P-11 planned the row. The owner chose on 7 December 2026 one file per language, as TOML read with `tomllib` ([ADR-0003](../adr/ADR-0003.md)), and asked to build it. W-57 is the last row of P-11, so the proposal file is deleted. Built on the branch of W-54.

## Develop

A Sonnet agent moved the words; the orchestrator checked them. `archive/languages/de.toml` and `en.toml` hold the tables `month_names`, `quote_dates`, `letter_cues`, `quoted_history` with the same keys. `archive/language_words.py` reads them once and merges them. `month_names.MONTH_NAMES`, `quote_dates.RANGE_WORDS`, 10 word sets and 4 regexes of `letter_cues`, and 3 word lists and 2 regexes of `quoted_history` read the files. A script under `build/` compared the constants before and after: every set and map is equal; 9 regex patterns differ only in the order of alternatives (longest first) or in escaped spaces. Left in code, because lifting them could change what they match: `_CLOSING`, `_PROXY`, `_TO_WHOM`, `_COMPANY_FORM`, `_DATE_FORMS`, `_GARBLED_DATE`, the zone names and the attribution parser's literals. Language skill: r-python.

## Review

`make gates TOOLS=host` passed on 7 December 2026: editorconfig, format, lint, test (6065 passed, 31 skipped, 4 xfailed), integration, and coverage. No gate was skipped. No existing test changed; `tests/test_language_files.py` adds 11. The orchestrator read the 4 riskiest changed patterns before and after and found them equal in what they match. python: follows r-python. security, privacy, observability, ux-ui: no change. performance: the files are read once per process. api-design: not HTTP; `archive.language_words` exports `words`, `mapping`, `alternation`. No finding.

## Release

Not invoked yet.
