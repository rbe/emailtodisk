# Two chats called Anna were one conversation to the importer

Wave 100: `import-chat` tells two conversations that share a name apart, by fingerprint and
platform, wherever it reads its own past. [Bug 93](../bugs/index-and-chat.md) and
[wave 99](99-a-chat-a-scanned-letter-and-a-web-page-shared-one-day-folder.md)'s limit 2 close, and
DECISIONS #36 is settled here. Part of the development log split described in
[`docs/waves/README.md`](README.md).

---

`read_conversation` names a conversation after the directory it was handed. A WhatsApp chat
"Anna" and a Telegram chat "Anna" therefore both arrive as `Anna`. Wave 99 files them apart, in
`whatsapp/Anna/` and `telegram/Anna/`, but the importer still read its own past by name:

- `chat_state.json` had one entry per name. The second "Anna" was cut at the first one's frozen
  threshold ("frozen on an earlier import"), derived from someone else's silences.
- `stored_bursts` walked every unit whose `conversation` is `Anna`, so the `--refresh` guard saw
  both fingerprints and refused either export as "a different conversation", listing the other's
  digest.
- A plain re-import of either counted the other's units as "match no burst of this export" and
  pointed at `--refresh --reparse --dry-run`. The re-parse was then refused, correctly, by its
  fingerprint guard. Its advice was "re-import this export from a directory with a distinct name",
  which for a conversation already in the archive files a second copy under the new name.

It failed in the safe direction: nothing was written. `main` behaves the same way with both chats
at the archive root, so it is older than the layout.

Measured on synthetic exports (a WhatsApp and a Telegram "Anna", three bursts each), before and
after:

| step | before | after |
|---|---|---|
| import the Telegram "Anna" second | threshold "frozen on an earlier import" | "derived from this conversation" |
| `--refresh` of either | refused, 6 units, both digests listed | 0 refused, 3 already present |
| plain re-import of either | 3 units "match no burst" | 0 |

## What changed

**A conversation is its name, its fingerprint and its platform.** A burst under the name is
another conversation's when:

- it records another messenger and not this export's fingerprint (`another_messenger`); or
- it records another fingerprint and this export begins none of the bursts recording it
  (`this_conversation`).

Another conversation's bursts are not paired, not counted as unmatched, not checked by the
`--refresh` guard and not offered to settling. Any other burst is this conversation's:

- One recording this export's fingerprint.
- One recording none, which stays ambiguous as before: counted, reconstructed, and left
  `unproven` by settling.
- One of a group this export begins: the same conversation read differently since, by a parser
  fix ([bug 86](../bugs/index-and-chat.md)) or because a short conversation grew. `--refresh`
  still refuses it until `--reparse`.

A burst recording this fingerprint and the other messenger stays this conversation's, so settling
still refuses over the contradiction.

**`chat_state.json` keeps an entry per conversation** (`acquire/chat/state.py`). An entry records
`conversation`, `conversation_fingerprint` and now `platform`. An import finds its own by
evidence, strongest first (`conversation_entry`):

1. the entry recording its fingerprint;
2. one whose bursts it begins, cut at that entry's threshold;
3. one none of whose bursts are left, which the name decides as before. That is bug 86's
   "digest that outlived its units";
4. a copy of the threshold under `<name>`, when its bursts are in the archive and it has no entry;
5. for `--reparse`, the one entry that could be;
6. otherwise a new entry.

An entry that records another messenger, or whose bursts do, is never a candidate.

**A name-keyed file is read, not migrated.** The first conversation under a name keeps the key
`<name>` and the flat shape every version wrote. Another conversation goes under
`<name>#<first 8 of its fingerprint>`, the id `corpus nest --platform` lists it by, with
`conversation` naming it. Until now every conversation under a name was cut at the one threshold
there. So one with bursts in the archive and no entry of its own takes a copy (`threshold_from`)
rather than deriving another, which would move the boundaries its bursts were cut at. The entry it
copies from is not overwritten. `--backfill-fingerprints` fills a name's blank entry only when no
entry for the name already records that fingerprint.

**The `--refresh` guard reads this conversation's bursts** (`refresh_agrees`). Where a burst
recording this fingerprint and one recording none claim the same segment, the opening is read from
the first. Path order alone read a same-named conversation's burst under `chat/` before this one's
under `whatsapp/`. A `--refresh` of an export none of whose bursts are in the archive is still
refused while another conversation holds the name. Its advice to import without `--refresh` now
works, and the refresh goes through after that.

**`--reparse` no longer sees another messenger's bursts.** It still sees every burst of its own
messenger, since it states that the export is the conversation under its name. It still refuses one
whose fingerprint it begins none of. The refusal now says that a plain import or `--refresh` of
either export leaves the other alone, instead of recommending a re-import under another name.

**Decided:** DECISIONS #36 as recommended, (a): the fingerprint identifies the entry and the
name sits inside it, with one change to the key and one to the migration.

- The first conversation under a name keeps the key `<name>` rather than a fingerprint key. Every
  earlier version reads and writes that shape, and `--reparse` replaces the fingerprint, so a
  fingerprint key would have to move on every re-parse. Entries are found by their fields, never
  by their key, so the key only has to be unique.
- A name-keyed entry is read where it is, not migrated to one fingerprint on first read. Its
  threshold was shared by every conversation imported under the name, so migrating it would take
  it from all but one of them. Each of the others takes a copy (`threshold_from`) when its bursts
  are found.
- The re-parse caveat holds: a re-parse finds its entry by the bursts it begins, and
  `replace_fingerprint` rewrites that entry, so the entry follows the fingerprint.
- `platform` is recorded on the entry too, from option (b), and used where it is known. Old
  bursts that record none still fall back to the fingerprint.
- The register's blocker, whether the owner's archive holds such a pair, was not measured. The fix
  was built on request and does not depend on the answer.

`tests/test_chat_same_name.py` walks the four reported steps for two messengers and for one. It
also covers the state entries, the guards that stay, a burst with no fingerprint, the segment the
guard reads, and both name-keyed migrations. Removing the segment preference, the threshold copy or
the fingerprint rule each fails a test there. Every existing test in `tests/test_chat_*.py` and
`tests/test_nest_*.py` passes unchanged.

## What it deliberately left alone

- **Another fingerprint is not on its own another conversation.** The report's rule, taken
  literally, would make a parser-fixed export (bug 86) or a grown short chat a new conversation.
  A plain import would then file a second copy of every burst whose body changed: RC6's duplicate,
  back. A group this export begins stays this conversation's, and the existing refusal stays.
- **An export read without the `--zone` it needs.** Every anchor and the fingerprint move, so it is
  now another conversation to a plain import. That import files a shifted copy, as it did before,
  but no longer prints the "match no burst" hint. `--refresh` still refuses it
  (`test_the_zone_is_not_remembered`).
- **A burst that records no fingerprint** stays ambiguous, as asked: two fingerprintless
  conversations under one name are still counted against each other.
- **`--reparse` with two conversations of one messenger** still refuses
  (`test_a_stored_parse_it_begins_none_of`). A re-parse that begins none of the stored bursts, a
  `--zone` correction, still moves aside every burst of its messenger under the name, as before.
- **The backfill** still groups by name and skips a name that two conversations' bursts share as a
  segment collision. That is its own check, and the advice a re-import gives about it is judged by
  it.
- **The reply graph's unit id** is still `chat:<digest of the name>:<stated message id>`
  (`unit_message_id`). Two Telegram chats called "Anna" whose exports state the same message id
  would share a unit id. How often real exports overlap was not checked. Changing the id rewrites
  every chat unit's `message_id`, so it is left for its own change.
- **Wave 99's other limits.** Only limit 2 closes here. The move journal (#37) and the rest of
  [`DECISIONS.md` → Next](../DECISIONS.md#next) item 8 are as wave 99 left them.
