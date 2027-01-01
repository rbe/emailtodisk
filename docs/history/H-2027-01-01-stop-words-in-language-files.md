---
id: H-2027-01-01-stop-words-in-language-files
title: The word lists of the search and of the speech are in the language files
adrs: [ADR-0003, ADR-0008]
skills: [r-plan, r-develop, r-review, r-python]
roadmap: [W-2027-01-01-5e9]
proposals: []
---

# The word lists of the search and of the speech are in the language files

## Plan

The stop words of `query --text`, the closed word classes of `index/compound.py`, and the phantom phrases of Whisper move from three modules into `de.toml` and `en.toml`. Out of scope: each change of a word, and regular expressions that hold words, such as those of `attachment_claim` and of the WhatsApp reader.

The owner answered the question of the row W-2027-01-01-5e9 on 1 January 2027: "Move to TOML, change ADR-3 if needed. In this project we clearly need language guidance, should be no exception." The row names only the stop words. "No exception" covers the two other modules with a plain word list, which a scan of each module constant found.

- size: normal, because the change touches more than 3 files.
- boundary: `archive/language_words.py` reads the language files. A module asks it for its words by table and key, and holds only the rule for them.
- security: no listener, no secret. privacy: no personal data. ux-ui-design: no screen. api-design: no route changes. observability: a missing table raises at import, as for the other tables. performance: the files are read once, as before.

## Develop

- `de.toml` and `en.toml` have the tables `stop_words`, `compounds`, and `phantoms`. English has empty lists in `compounds`, because each language file has the same keys.
- The merged sets are equal before and after the move: a script printed the nine sets on the old and on the new code, and the two outputs are equal.
- `r-python` applied. README, [ADR-0003](../adr/ADR-0003.md) under "Why", and the reference of `corpus-pipeline` name the new place.
- Decided: nothing without the owner.

## Review

Not invoked yet.
