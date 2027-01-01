---
id: H-2027-01-01-messages-import
title: Import SMS and iMessage from the app Messages
adrs: [ADR-2027-01-01-8j2, ADR-2027-01-01-wxp, ADR-0005]
skills: [r-plan, r-security, r-privacy, r-ux-ui-design, r-api-design, r-observability, r-performance, r-develop, r-python, r-node, r-review]
roadmap: [W-2027-01-01-fru]
proposals: []
---

# Import SMS and iMessage from the app Messages

## Plan

`corpus import-chat` and the page Import read a copy of `~/Library/Messages`, and each number or group becomes a conversation under `messages/`. Out of scope: an iPhone backup, Android, reactions, `.msg`, and mbox.

- Question: where are the SMS? Answer of the owner, 1 January 2027: on the iPhone, and the app Messages on the Mac has them.
- Result: the lines and the sums of the Signal import. Empty case: a database with no message says that there is nothing to import. Error case: a database that cannot be read is refused with the reason, and nothing is written.
- The same import twice writes nothing. A stop keeps the written bursts. Two equal times keep the order of the database.
- size: large, because the change adds a source and a tree of the archive.
- boundary: `acquire/chat/messages_app.py` only turns the database into conversations, and `vcard.py` only gives names. `account_import.py` owns what is new and what is written, as for Signal. What both parsers share is in `account_export.py`.
- plan review: the plan of the Signal import was reviewed, and this slice uses its design unchanged. I read the plan myself. Changed: the import reads `chat.db-wal` from a temporary copy, because SQLite would write beside the copy of the owner.
- security: the input is a folder that the owner names. The database is opened read only. A path in it counts only from `Attachments/` on, and a link out of the folder is refused by the writer.
- privacy: stored in the archive of the owner only. Numbers are stored as digests where only a comparison needs them. The temporary copy is removed. Each fixture is invented.
- ux-ui: the sentence on the page Import names the new source, in German and English. No new control.
- api: no route changes. Not a module of another repository.
- observability: a missing file with contacts is named before the import, and a row that cannot be read is named by its number.
- performance: 500,000 messages are read in one pass over each table.

## Develop

`import-chat` reads the folder through `messages_app.py`, `attributed_text.py`, and `vcard.py`. README, `UPDATING_ARCHIVE.md`, and `docs/artifacts.md` describe it. The version is 0.14.0. Language skills: `r-python` and `r-node`. The gates run in `r-review`.

- Decided: the names come from an exported file with contacts, because the database has only numbers. If wrong: the owner has one more step.
- Decided: a person with a number and a mail address has two chats. If wrong: one conversation is in two places.
- Decided: reactions are not imported, as for the other chats. If wrong: a thumbs-up as an answer is not in the timeline.

## Review

Six check agents and one agent for the whole diff read it. Each finding was checked and fixed in this change.

- security: a sender with letters, as `A4915123456789`, gets no name of a contact; a stranger with another country code gets none either; a path that leaves `Attachments/` is not read; the temporary copy is removed.
- privacy: no finding. Fixtures are invented, and errors hold no message text. Without contacts, the name of a chat is its number.
- ux-ui: the README names the right folder to copy, and the page Import names the contacts. Messages in the bin, messages that wait, and missing files each have their own line.
- api-design: no finding. No route changes.
- observability: a text that cannot be read and a file that is missing are counted and named; an error of SQLite has its name; a full disk is told apart from a folder that cannot be read.
- performance: no finding. Measured with invented data: 500,000 messages were read in 9 seconds.
- finding, fixed: the id of a message counted the rows of one time, so a later import could store a part of a long SMS twice or lose it. The id now has a digest of the `guid`.
- finding, fixed: a group with two identifiers was two chats, and a later import could swap them.
- finding, fixed: the last nine digits joined numbers of two countries, and a number with an own country code could get the name of another person.
- finding, fixed: an edited message without a readable text was stored as deleted. Its last version is now read.
- finding, stated in the ADR: a reply to a message that was deleted in the app has no edge, and a number in two forms gives two chats.
- plan: proven: each number or group is a conversation under `messages/`, `test_sms_and_imessage_with_one_number_are_one_chat` and `test_a_group_has_its_own_name_or_those_of_its_members`.
- plan: proven: the page Import reads the folder, `test_the_page_import_reads_the_folder`.
- plan: proven: the empty case says that there is nothing to import, `test_an_empty_database_says_so`.
- plan: proven: a database that cannot be read is refused and nothing is written, `test_a_database_that_was_copied_badly_is_refused`.
- plan: proven: the same import twice writes nothing, `test_a_second_import_writes_only_the_new_messages`.
- plan: proven: a stop keeps the written bursts, `test_a_stop_ends_the_import_and_the_next_one_goes_on`, in the code that Signal shares.
- plan: proven: equal times keep the order of the database, `test_messages_of_one_time_keep_their_place_and_are_told_apart_later`.
- plan: proven: the copy of the owner stays as it is, `test_what_the_app_has_not_written_into_the_database_is_read_too`.
- plan: proven: a link out of the folder is not followed, `test_a_link_below_the_attachments_is_not_followed`.
- plan: proven: missing contacts and unreadable rows are named, `test_a_sender_with_a_name_and_a_short_number_stay_as_they_are` and `test_a_row_that_cannot_be_read_costs_that_row`.
- regression: none, this change fixes no fault.
- gates: `make gates` passed with the tools of the cloud machine instead of Podman: 6701 tests passed. 33 were skipped, because they need a program or a model that this machine does not have: the data of Tesseract, ffmpeg, whisper.cpp, or a local model. Each changed file has more than 96 percent of its lines tested.
