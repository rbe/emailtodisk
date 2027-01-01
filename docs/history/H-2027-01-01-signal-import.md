---
id: H-2027-01-01-signal-import
title: Import the chats of a Signal export
adrs: [ADR-2027-01-01-wxp, ADR-0005]
skills: [r-plan, r-security, r-privacy, r-ux-ui-design, r-api-design, r-observability, r-performance, r-develop, r-python, r-node, r-review]
roadmap: [W-2027-01-01-tex]
proposals: []
---

# Import the chats of a Signal export

## Plan

`corpus import-chat` and the page Import read the folder that Signal writes with "Export chat history", and each chat in it becomes a conversation of the archive under `signal/`. Out of scope: SMS and iMessage (a question to the owner is open), `.msg`, mbox, reactions, and a choice of single chats.

- Result: for each chat the lines that an import of a WhatsApp chat prints, and at the end one line with the sums. Empty case: an export with no message says that there is nothing to import. Error case: a version other than 1, and a folder with no readable first line, are refused with the reason, and nothing is written.
- The same import twice: nothing is written. A stop in the middle: the written bursts stay, and the same import does the rest. Two equal times in one chat keep the order of the file.
- size: large, because the change adds a source and a field of the stored metadata.
- boundary: `acquire/chat/signal_app.py` only turns the folder into conversations. `acquire/chat/account_import.py` owns which messages are new, the names, and the order of the writes, and it reads the archive once for all chats. It calls `import_segment` of `importer.py`, which writes one burst as for each other chat.
- security: the input is a folder that the owner names. Only files below it are copied, as `reference_outside` checks. The page Import still reads only below `CORPUS_IMPORT_DIR`. One line is read at a time.
- privacy: stored in the archive of the owner only. The chat is known by a digest. An error names the line number and no content. Each fixture is invented.
- ux-ui: the page Import gets one sentence that names what each app gives, in German and English. No new control.
- api: no route changes. Not a module of another repository.
- observability: each failed burst and each line that cannot be read is named, and the sums are printed.
- performance: an account with 200 chats and 500,000 messages. The file is read once, and the archive is read once and not once for each chat.
- plan review: `r-reviewer` read the plan and had 8 findings. The main change: a later import adds only new messages and rewrites nothing, because an export loses the messages that disappear. Also changed: names cannot forge a speaker line, two chats or speakers with one name are told apart, and stored files get readable names.

## Develop

`import-chat` reads the folder of Signal through `signal_app.py`, `account_import.py`, and `account_match.py`. The page Import says what each chat app gives, in both languages. README, `UPDATING_ARCHIVE.md`, and `docs/artifacts.md` describe it. The version is 0.13.0. Language skills: `r-python` and `r-node`. The gates run in `r-review`.

- Decided: a stored message is never rewritten, because a disappearing message is missing in a later export. If wrong: an edit after the first import is not in the archive.
- Decided: a file that the first export did not hold is not added later, because that would rewrite a stored unit. If wrong: a first export without media leaves those photos out.
- Decided: reactions are not imported, because the other chat imports do not have them either. If wrong: a thumbs-up as an answer is not in the timeline.
- Decided: notices of the app are counted only. If wrong: a change of a group is not in the timeline.
- Decided: a speaker keeps the name of the first import in a chat, because two people with one name must not swap. If wrong: a new name of a contact is not in the archive.
- Decided: a refused export is a failed import on the page Import with the reason, and no failed unit, because another try cannot help.
- Decided: a file to which the sender gave no name is stored as `signal-<kind>-<date>-<time>`. In the export its name is its digest, so the rule of [ADR-0005](../adr/ADR-0005.md) for an attachment without a file name does not apply. If wrong: the name is another one than `attachment_<n>`.
- Decided: a chat whose keys all changed is found by its messages, and a phone number decides last, because a number can go to another person. If wrong: a chat is in the archive under two names.

## Review

Two rounds of agents read the diff. Each finding was checked and fixed in this change.

- security: a strange name or text cannot forge a speaker, a forward, or a reply; a link in the export is not followed; half of a surrogate pair ends no import; no secret in the diff.
- privacy: fixtures are invented; errors hold no message text; keys are stored as digests. The name of a chat and a path can hold a phone number when Signal states no name, and the ADR says so.
- ux-ui: the page Import shows the reason of a refused export, and the command names the chat of a failed burst.
- api-design: no route changes; no private name is imported from another module.
- observability: a file of the export that cannot be read is named with its cause.
- performance: no finding. Measured with invented data: 50,000 messages in 50 chats take 3 seconds, and the same import again takes 1 second. 500,000 messages were read in 4.5 seconds.
- finding, fixed: the desktop app names the owner as the author of each call. The direction now decides.
- finding, fixed: mentions lost the name, and equal names of two speakers could swap in a later import.
- finding, fixed: a changed or a reused phone number could double a chat or mix two people.
- finding, fixed: `--backfill-fingerprints` refused a WhatsApp chat with the name of a Signal chat.
- plan: proven: each chat becomes a conversation under `signal/`, `test_each_chat_of_the_export_is_a_conversation_of_its_own`.
- plan: proven: an empty export and a refused version write nothing, `test_an_export_with_no_message_says_so` and `test_another_version_or_format_is_refused_and_writes_nothing`.
- plan: proven: the same import twice writes nothing, `test_a_second_import_writes_only_the_new_messages`.
- plan: proven: a stop keeps the written bursts, `test_a_stop_ends_the_import_and_the_next_one_goes_on`.
- plan: proven: two messages with one time stay two messages, `test_two_messages_of_one_millisecond_are_told_apart_by_their_author`.
- plan: proven: only files of the export are read, `test_a_linked_media_folder_is_not_read` and `test_a_link_in_the_folder_is_not_followed`.
- plan: proven: errors name the line number and no content, `test_notices_and_lines_that_cannot_be_read_are_counted_and_quoted_nowhere`.
- plan: proven: a failed burst is named and costs only itself, `test_a_burst_that_cannot_be_written_costs_that_burst_only`.
- plan: proven: the page names what each app gives in both languages, `says what each chat app gives` in `ui/src/import/ImportPage.test.tsx`.
- plan: proven: a later import changes no stored unit, `test_what_changed_in_signal_after_the_import_changes_no_stored_unit`.
- regression: none, this change fixes no fault.
- gates: `make gates` passed with the tools of the cloud machine instead of Podman: 6645 tests passed. 33 were skipped, because they need a program or a model that this machine does not have: the data of Tesseract, ffmpeg, whisper.cpp, or a local model. One of them waits for an old form of the prompt. Each changed file has more than 96 percent of its lines tested.
