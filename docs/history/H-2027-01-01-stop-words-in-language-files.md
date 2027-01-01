---
id: H-2027-01-01-stop-words-in-language-files
title: The word lists of the code are in the language files
adrs: [ADR-0003, ADR-0008]
skills: [r-plan, r-develop, r-review, r-python]
roadmap: [W-2027-01-01-5e9]
proposals: []
---

# The word lists of the code are in the language files

## Plan

The word lists that six modules still hold move into `de.toml` and `en.toml`: the stop words of `query --text`, the word classes of `index/compound.py`, the phantom phrases of Whisper, the claims of an attachment, the phrases of a WhatsApp export, and the connectors of a date line in `letter_cues`. Out of scope: each change of what a word matches, and the three exceptions that [ADR-0003](../adr/ADR-0003.md) already names.

The owner answered the question of the row W-2027-01-01-5e9 on 1 January 2027: "Move to TOML, change ADR-3 if needed. In this project we clearly need language guidance, should be no exception." The row names only the stop words. "No exception" covers the other modules, which a scan of the constants and the review found.

- size: normal, because the change touches more than 3 files.
- boundary: `archive/language_words.py` reads the language files. A module asks it for its words by table and key, and holds only the rule for them.
- security: no listener, no secret. privacy: no personal data. ux-ui-design: no screen. api-design: no route changes. observability: a missing table raises at import, as for the other tables. performance: the files are read once, as before.

## Develop

- `de.toml` and `en.toml` have the new tables `stop_words`, `compounds`, `phantoms`, `attachment_claim`, and `whatsapp`, and two new keys in `letter_cues`. Each file has the same keys, so a list can be empty.
- Nothing matches differently. A script compared the old and the new code: the sets of stop words, compounds, phantoms, and system notes are equal, 54,834 generated texts give the same attachment claim, and 48 texts give the same match for the three WhatsApp expressions.
- `r-python` applied. README, [ADR-0003](../adr/ADR-0003.md) under "Why", and the reference of `corpus-pipeline` name the new place.
- Decided: the endings that one step of `index/compound.py` tests stay in the code, because they are part of its rule. If wrong: a new language needs a change to that module, which it needs for its rule too.

## Review

Not invoked yet.
