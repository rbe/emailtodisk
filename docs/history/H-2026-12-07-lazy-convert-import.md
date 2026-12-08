---
id: H-2026-12-07-lazy-convert-import
title: The command line loads the converters only when a command converts
status: closed
adrs: [ADR-0003]
skills: [r-develop, r-review, r-python, r-performance]
roadmap: [W-59]
proposals: []
---

# The command line loads the converters only when a command converts

## Plan

The /simplify review of 6 December 2026 listed 10 efficiency items. The owner asked on 7 December 2026 to measure them first, then chose "Startup and note save". This row is the startup item. Measured on the branch of W-57: `python -X importtime -c "import email_to_disk.cli"` took 647 to 776 ms, of which the `convert` package took about 460 ms, because `convert/__init__.py` imported every converter and with them MarkItDown, pytesseract (with pandas and numpy) and pdf2image. Every `corpus` command paid this, also `query` and `serve`.

## Develop

`convert/__init__.py` imports nothing at load time; a module `__getattr__` (PEP 562) imports each public name from its module on first use, so `from email_to_disk.convert import run_extraction` still works. `add_edit_options` and its two help texts moved from `convert/driver.py` to the new `convert/edit_options.py`, because `cli_options.py` needs them to build the parser. `cli.py` imports the convert driver inside `run_convert` and `run_stats`; `process_new_units` and `run_extraction` stay names of `cli.py` as small functions that import when called, because tests patch them there. The converter modules keep their module-level imports, because tests patch names in them. Language skill: r-python.

## Review

After the change the same command took 216 to 247 ms (3 runs each), and no module of markitdown, pytesseract, pdf2image, pandas or numpy was loaded. `tests/test_m7c_layering.py` adds 2 tests: a fresh interpreter that imports `email_to_disk.cli` loads none of those modules, and every name in `convert.__all__` still resolves. `make gates TOOLS=host` passed on 7 December 2026: see the pull request. performance: measured as above. security, privacy, observability, ux-ui, api-design: no change; `email_to_disk.convert` exports the same names.

## Release

Not invoked yet.
