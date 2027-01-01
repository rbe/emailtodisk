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

`import-chat` reads the folder through `messages_app.py` and `vcard.py`. README, `UPDATING_ARCHIVE.md`, and `docs/artifacts.md` describe it. The version is 0.14.0. Language skills: `r-python` and `r-node`. The gates run in `r-review`.

- Decided: the names come from an exported file with contacts, because the database has only numbers. If wrong: the owner has one more step.
- Decided: a person with a number and a mail address has two chats. If wrong: one conversation is in two places.
- Decided: reactions are not imported, as for the other chats. If wrong: a thumbs-up as an answer is not in the timeline.

## Review

Not invoked yet.
