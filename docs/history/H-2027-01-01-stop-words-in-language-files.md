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

- security: does not apply, no listener, input, or secret changes.
- privacy: does not apply, no personal data is stored, logged, or shown in a new place.
- ux-ui-design: does not apply, no screen changes.
- api-design: does not apply, no route changes.
- observability: does not apply, no message changes.
- performance: the files are read once at import, as before, and no gain is claimed.
- rules: each new test names [ADR-0003](../adr/ADR-0003.md). The modules ask `archive/language_words.py` for their words, as the boundary says.
- gates: `editorconfig`, `format`, `lint`, `test`, and `coverage` passed with `TOOLS=host`. `integration` passed with `Skipped tests: unknown`, because no runner named a result.
- skipped tests: 33 of `test`, and none proves an id of this change. 27 need a local model (`--run-model`), 4 need Tesseract (`--run-ocr`), 1 needs whisper.cpp (`--run-asr`), and 1 finds no flat shape in the prompt example (`tests/test_verify_strict.py`).
- tests of ADRs: [ADR-0015](../adr/ADR-0015.md) and [ADR-0017](../adr/ADR-0017.md) have no test. Both are rules about how to work.
- finding, fixed: `letter_cues` held the connectors of a date line in a function.
- finding, fixed: the first version added two exceptions to [ADR-0003](../adr/ADR-0003.md). The phrases of `attachment_claim` and of the WhatsApp reader moved in place of that.
- finding, fixed: the description of `acquire/chat/whatsapp.py` named the old place of the phrases.
- plan: proven: the word lists are in `de.toml` and `en.toml`, `test_each_word_list_holds_words_of_its_languages` and `test_every_language_file_has_the_same_tables_and_keys`.
- plan: proven: nothing matches differently, the comparison of the old and the new code in the Develop section, and `tests/test_query_inside_words.py`, `tests/test_speech.py`, and `tests/test_chat_text_integrity.py`.
- plan: proven: the documents name the new place, `README.md`, `docs/adr/ADR-0003.md`, and `.claude/skills/corpus-pipeline/reference.md`.
- same rule: [ADR-0003](../adr/ADR-0003.md): only the text under "Why" changed.
- regression: none, this change fixes no fault.
- left alone: the word endings in one step of `index/compound.py`, and the exceptions that [ADR-0003](../adr/ADR-0003.md) named before.
