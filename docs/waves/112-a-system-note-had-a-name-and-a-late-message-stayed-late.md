# A system note had a name, and a late message stayed late

Wave 112: the rest of module 3, two owner decisions of 15 November. An iOS WhatsApp note filed
under a name is a note, and WhatsApp messages are sorted by time. Closes
[bug 116](../bugs/index-and-chat.md) (the 22 August audit's A4-chat) and completes
[bug 117](../bugs/index-and-chat.md) for iOS. Part of the development log split described in
[`docs/waves/README.md`](README.md).

---

[Wave 111](111-the-text-the-model-read-was-not-the-text-that-was-there.md) stopped a WhatsApp
system note with a colon from inventing a sender, by recognising the note's words before the
first ": ". An iOS export writes some notes differently: under the group's name
(`[…] Projektgruppe: <U+200E>Anna hat die Gruppe erstellt`), and, in a one-to-one chat, the end-to-end
encryption note under the contact's name. The words before the colon are a real name, so those
notes still read as messages from "Projektgruppe" or from the contact. Wave 111 left them to the
owner, because recognising them changes the fingerprint of nearly every iOS export, whose first
line is that encryption note. The owner decided to recognise them.

WhatsApp messages were kept in the order the file had them. A message that arrived late in the
file (a phone's clock, an export merged by hand) stood where it arrived: in the body the model
reads, in the burst it fell into, and in the conversation's opening that `--refresh` recognises
it by. Wave 86 had fixed half of A4-chat, deciding day-first or month-first once per file; the
other half waited for a decision, which the owner made on 15 November: sort by time, ties in
file order.

## What changed

- **iOS notes.** `whatsapp._note_under_a_name` reads a line as a note when three things hold:
  the export's own U+200E mark straight after *that sender's* colon, checked in the line as the
  file has it, before invisible marks are stripped; a note's words (`SYSTEM_NOTE_PHRASES`, which
  gains "wurde(st|n) … hinzugefügt/entfernt"); and neither an attachment nor a deleted message,
  which iOS marks too and which stay their sender's. The note keeps its text and no speaker. A
  person who types a note's words has no mark and stays the sender, and a mark after a colon
  typed later in a message does not count.
- **Time order.** `whatsapp._in_time_order` sorts by the instant with Python's stable sort, so
  ties keep file order and an export already in order comes back exactly as it was. The autumn's
  repeated hour has its own rule (`_second_pass`): a WhatsApp time states no offset, so inside
  that hour a time earlier than one already seen marks it, and every later time in the hour, as
  the second pass. Without it, sorting would put 02:05 after the clocks went back before 02:50
  before they did.

Built by the agent that built wave 111's chat changes, read by hand, and probed with a fresh
export: an iOS group note became a note, a marked attachment and a deleted message stayed
Anna's, Bob's typed "Anna hat Bob hinzugefügt, danke" stayed Bob's, a late line moved into
place, and 02:05 after the change sorted after 02:50 before it (`+01:00` after `+02:00`). Pinned
in `tests/test_chat_ios_notes_and_order.py`, which also pins the old and new fingerprints and
segment identities of an iOS group, an iOS one-to-one chat and an out-of-order export, and shows
an archive imported before healed by one `--refresh --reparse` (same folder, analysis kept,
nothing moved aside). Wave 111's eight pinned exports keep their fingerprints.
`test_chat_whatsapp.py::test_a_german_export_reads_exactly_as_before`, whose input is out of order
on purpose, now expects time order; every stamp, sender and text it pinned is unchanged.

## What an archive needs

One `import-chat --from <export> --refresh --reparse` per WhatsApp conversation that is an iOS
export or was out of order, the same re-parse wave 111 already asks for, and then
`summarize --redo-changed-sources` for the bursts whose bodies moved. Until it runs,
`nest --exports` does not match those conversations by fingerprint. Telegram is unaffected: it
was already sorted by instant. The owner's archive run in
[`DECISIONS.md` → Next](../DECISIONS.md#next) says so.

## What it deliberately left alone

- **A message written out of order inside the repeated hour** is read as the second pass, an
  hour later. File order is the only evidence in that hour, and the rule that reads it cannot
  tell a late message from the clocks going back.
- **Notes without the mark.** An Android note, and any note a phone writes without U+200E, is
  recognised only by its words before the first ": ", as wave 111 left it. Nothing guesses from
  wording alone that a named line is not its sender's.
- **Other locales.** Only German and English wording is listed, and whether every iOS locale puts
  U+200E after the colon was not checked: no real export was used.
