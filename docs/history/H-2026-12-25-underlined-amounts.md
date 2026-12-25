---
id: H-2026-12-25-underlined-amounts
title: Underlined amounts in a PDF are read without underscores
adrs: [ADR-0006]
skills: [r-develop, r-review, r-python, corpus-pipeline]
roadmap: [W-2026-12-25-z75]
proposals: []
---

# Underlined amounts in a PDF are read without underscores

## Plan

The owner reported a defect with a clear expected result, so `r-plan` was not invoked.

## Develop

A PDF can underline an amount with underscore characters at the same place. MarkItDown reads a page with columns through pdfplumber, which sorts the characters of a line from left to right, so `1.299,50` became `1_._2_9_9_,_5_0_`. This was reproduced with a generated invoice. The document of the owner was not seen, so it is an assumption that it has this form.

python: the new module `convert/underline.py` removes an underscore line when another character lies over it. An underscore with a place of its own stays, as in `Konto_Nr: ______`. The words that a PDF comment marks are cleaned in the same way. A PDF is opened a second time only when its text has an underscore beside another character. No prompt changed. [ADR-0006](../adr/ADR-0006.md) states the behaviour, and `README.md` names the commands for an archive converted earlier.

## Review

`make gates TOOLS=host` passed: `editorconfig`, `format`, `lint`, `test`, `integration`, and `coverage`. The new tests ran against the old `pdf.py`, and 8 of 10 failed. The other two state what must not change.

security: no listener, no secret, and the document text enters the search pattern only through `re.escape`. privacy: invented invoices, no network, and the message names the file as the other messages do. ux-ui-design: no screen. api-design: no route. observability: a failed check prints one line and keeps the text layer. performance: 60 generated pages with an underline on each took 3.1 s more after the 2.5 s of MarkItDown. A PDF without such an underscore costs one text search, 4 ms for the same length.

The checks were made in the session that wrote the change, without the check agents. Left alone: an underline that Tesseract reads as underscores in a scan, and a line of underscores in a row of its own. Not run: `convert` on a real archive.
