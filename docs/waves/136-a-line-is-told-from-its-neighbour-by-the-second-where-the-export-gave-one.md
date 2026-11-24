# A line is told from its neighbour by the second, where the export gave one

Wave 136: the reconstruction of a Telegram voice file's line (wave 127, 135) decides by the second
the export stated, stored beside the map, instead of by the minute alone. Part of the development
log split described in [`docs/waves/README.md`](README.md).
Numbered 132 on its branch `feature-42-audio-converter`; renumbered when it was merged after main's waves 121–124 (23 November).

---

## What was true before

[Wave 135](135-a-voice-file-is-no-longer-linked-to-a-line-from-another-minute.md) made a lone voice
file's link depend on the minute: the stamp in `audio_N@DD-MM-YYYY_HH-MM-SS.ogg` had to have the
line's date, hour and minute, and any other speaker's line in that minute refused the link, because
the body's lines carry the minute and nothing finer. Two costs followed and were measured by that
wave's verify agent over 3,000 generated one-unit exports: 318 of 827 possible correct links were
refused (140 of them avoidable: the only other line in the minute could not have carried a voice
file), and 48 links went to the wrong line of the right speaker (a captioned carrier plus the same
speaker's `<voice message>` line whose file the export lost), which no minute rule can tell apart.
The code comment said why: the line "has no second to compare with".

## The owner's decision

On 22 November 2026 the owner, shown those costs, decided (translated from German): "Since we want
to attribute statements in conversations correctly and make them evaluable, the comment in the code
is possibly wrong or comes from the past: where possible, of course attribute to the second!" and
noted that a Telegram voice file's name carries `HH-MM-SS`, the second included.

The comment was right about the body and wrong about the export. The body is minute-precise on
purpose (below), but Telegram's message title always states the second, and so does WhatsApp's iOS
form `[d.m.y, HH:MM:SS]`.

## What changed

- **The parser says whether the export gave a second.** `ChatMessage.second_stated` (default
  `False`, left out of equality) is set by `telegram.py` always (its title regex requires
  `HH:MM:SS`) and by `whatsapp.py` when the header's time has two colons. A header without seconds
  (Android, and the twelve-hour forms as the fixtures write them) gives `sent_at` a second of 0 that
  means nothing, so the flag, not `second == 0`, is what is tested. A real Android header that does
  carry seconds would set it.
- **The second is stored, not written into the body.** `unit_metadata.json` gains `line_seconds`:
  `[{"ordinal": 2, "time": "2024-03-12 14:41:20"}, ...]`, for exactly the own lines whose export
  stated a second. `ordinal` is the one `media_lines` uses, found by the same offset finder
  (`media_lines._placed`, which `link_messages` now also uses). `time` is the declared zone's wall
  clock, written as the body writes its minute (`importer._wall`). The key is written only when
  non-empty. `importer.second_lines_for` computes it on both import paths.
- **A validated reader.** `archive/carrying_line.line_seconds(metadata, spans)` believes an entry
  only if the list is a list of mappings, the ordinal is a real `int` (a `bool` is refused) naming an
  own span, named once, the time is exactly `YYYY-MM-DD HH:MM:SS` and a real moment, and its first 16
  characters equal the span prefix's minute. It never raises: anything odd is no second.
- **A refresh carries it as it carries `media_lines`.** A second the export states wins. A stored
  entry for an ordinal the new export did not restate (the same chat exported again from a phone that
  shows minutes) is kept if the body still supports it (`seconds_carried_forward`), and after a body
  rewrite only if no own line was added, removed or moved (`_same_lines`). `_write_metadata(seconds=None)`
  keeps what is stored. A refresh of a unit written before this wave, from an export that gives
  seconds, is a `metadata_refreshed`: the body bytes are untouched, the seconds are added, and a
  second refresh changes nothing. The conversation-fingerprint guard is passed first, so an unrelated
  conversation under the same name is refused and gains nothing.
- **`reconstruction_refused` decides by the second where the line has one**
  (`reconstruction_refused(file, minute, speaker, body, *, ordinal=, seconds=)`). With the line's
  stored second and a stamp whose second is readable, the file is refused unless the stamp equals that
  second exactly; then another line refuses only if its own stored second equals the stamp and it
  could have carried a voice file. Narrowing happens only where a second is stored for both lines
  compared: a voice line with no stored second is judged by wave 135's minute rule, unnarrowed (any
  line of another speaker in the minute refuses, whatever its kind, the same speaker's does not), and
  so is another line in the minute that has no stored second of its own (a mixed unit). A captioned carrier beside the same speaker's `<voice message>` line whose
  file was lost is now decided by the second and the ordinal: the wrong second is refused, the right
  one linked to the right line, the same second refused. An unreadable stamp second, a missing stored
  second or a tampered list falls back to wave 135 unchanged.
- **`carried_forward` uses the same function**, with the seconds the unit is being written with
  (`carried_forward(..., seconds=)`), so a stored reconstructed link is dropped by the second too.
- **The candidates are narrowed, where seconds are stored**, which is the avoidable refusals of wave
  135. A line is not a candidate for having carried a voice file only when its whole text is
  `<kind>` or `<kind, not included in the export>` with kind one of photo, video, animation, sticker,
  video message (`_could_have_carried_a_voice_file`), and only in the comparison of two lines that
  both have a stored second. Any text line (it may be a caption), a multi-line message, `<file>`,
  `<audio file>`, `<voice message>` and every `(system)` line stay candidates: the body cannot tell a
  service message from a message that had no sender (see "What the review found", F1). Another speaker's `<voice message, not included in the export>` is deliberately **not**
  excluded: the parser alone never writes it over a line with a file, but a refresh from an export
  made without media does, while the unit keeps the file, so an old unit without a map can hold the
  file under such a line.

## Why the body and the fingerprint stay minute-precise

`importer.conversation_fingerprint` hashes `(minute, sender, text)` and its docstring says why: a
digest rebuilt from the stored `message_body.txt` (minutes only) has to equal one computed from a
fresh export, or `--refresh` and `--backfill-fingerprints` disagree. Writing seconds into the body
would change every existing body, identity and fingerprint. So the second lives in `line_seconds`.
The builder ran all nine coverage-spec chats through `run_chat_import` at the commit before this
change and in the tree: `message_body.txt`, `conversation_fingerprint` and `message_identity` are
identical (those specs use whole-minute times); the verify agent repeated it with four further
exports whose lines carry seconds and found the same.

## What the verify agent measured

The figures are the verify agent's own runs, in a scratchpad outside the repository, on the tree
before the fixes of that review; the same 3,000 generated one-unit exports per arm, a second
generator added, and the commit before this change (`ceefa17`) run on the same inputs. The first
generator reproduces wave 135's table exactly.

| arm | generator | correct link | refused | wrong speaker | wrong line, same speaker | correct link refused / linkable |
|---|---|---|---|---|---|---|
| `ceefa17` | first | 509 | 2,443 | 0 | 48 | 318 / 827 |
| tree, seconds stored | first | 814 | 2,186 | 0 | 0 | 13 / 827 |
| tree, no seconds stored | first | 597 | 2,342 | 0 | 61 | 230 / 827 |
| `ceefa17` | second | 171 | 2,775 | 0 | 54 | 486 / 657 |
| tree, seconds stored | second | 427 | 2,573 | 0 | 0 | 230 / 657 |
| tree, no seconds stored | second | 321 | 2,592 | 0 | 87 | 336 / 657 |

Read with care: the generators never write a carrier whose line reads `(system)`, so "0 wrong
speaker" says nothing about that shape (it was the gap behind F1 below). With seconds stored, every
remaining refusal has another line that could have carried the file in the carrier's very second; the
cost is 3 and 32 links that `ceefa17` made correctly and the tree now refuses because a line shares
the second. The "no seconds stored" rows are the tree as it was before the review's fixes: there the
narrowing alone moved some refusals to the wrong line of the right speaker (48 to 61, 54 to 87), and
that arm is every existing archive until it is refreshed (F2 below).

Other runs of the verify agent: 241 lone voice notes, declared zone Europe/Berlin and America/New_York,
machine zones UTC, Pacific/Auckland and America/Los_Angeles: 241 of 241 linked, each equal to the
export's own link, each stored second equal to the stamp's second, maps byte-identical across machine
zones, with and without seconds. 30 malformed `line_seconds` lists (wrong length, ordinal 0, -1 or
10**100, minute or date disagreeing with the body, non-ASCII digits, second 60, a 100,000-character
time, bool, float, string or unhashable ordinals, a dict, nested lists, a trailing space, a `T`
separator, a newline): none crashed, none was believed. A well-formed but false list (ordinals
swapped) is believed; that is the limit of any reader of stored metadata. A **stamp one second off
the title** is refused wherever a second is stored: 0 of 241 linked at +1 s, -1 s and +59 s, against
158, 112 and 129 of 241 for `ceefa17` and for the tree without seconds; with no shift, 241 of 241.
`INDEX_VERSION` is 17; the index built over archives made with `ceefa17` and with the tree differs
only in paths; nothing under `src/email_to_disk/prompts/` changed. The builder's `make test`: 5438
passed, 31 skipped, 4 xfailed, exit 0; the verify agent's run on the tree: the same counts.

## What the review found

An independent review of the tree (probes in a scratchpad outside the repository) found two
important problems and one nit. The owner ranks the outcomes: a voice file linked to the **wrong
speaker** is worst, the wrong line of the right speaker is second, a refused correct link is third and
acceptable. The fixes follow that ranking.

- **F1, important: a captioned voice note could be linked to another speaker's line.**
  `_could_have_carried_a_voice_file` treated every `(system)` line whose text was not a media
  placeholder as unable to carry a file. But `importer._line` writes `message.sender or "(system)"`,
  and Telegram's parser gives an empty sender to a non-service `joined` message at the top of a new
  `messages2.html` page (`_last_sender` is reset per page), so a captioned voice note there reads
  `(system): <caption>`. With another speaker's `<voice message>` line in that second, the narrowing
  linked the file to the wrong speaker. **Done:** a `(system)` line is a possible carrier again,
  always. Proving a line is a service message would need the parser to change `message_body.txt`,
  `conversation_fingerprint` or message identity, which must stay byte-identical to `ceefa17`, so no
  proof is attempted. The only lines excluded are the bare placeholders of a photo, video, animation,
  sticker and video message. A test goes through the real Telegram parser and `run_chat_import` with
  a hand-built page that opens with such a `joined` captioned voice note, then rebuilds the map with
  `run_media_lines_backfill`; it failed before the fix (file linked to Bob's line) and passes now.
  Unverified: other real export layouts that give a page-top message no sender.
- **F2, important: without `line_seconds` the narrowing turned refusals into links to the wrong
  line.** In a unit with no stored seconds (every archive made before this wave), narrowing the
  candidates linked some files wave 135 refused, and some of those went to the wrong line of the
  right speaker: 48 to 61 (first generator) and 54 to 87 (second) per 3,000 exports, against 88 and
  150 correct links gained. **Done:** the narrowing applies only where a second is stored for both
  lines compared (rule under "What changed"). A unit without stored seconds, and a mixed unit, refuse
  exactly as `ceefa17` did. The owner's simplest acceptable rule was no narrowing at all without
  `line_seconds`; the finer rule was kept because no line is narrowed unless both seconds are known,
  so the wrong-line count cannot exceed `ceefa17`'s on those inputs by construction. The re-check
  measured it (table "After the fixes" below). Tests added: another speaker's photo, system note and sticker in
  the minute still refuse; a stored link beside a photo or system note is dropped; a nameless line in
  the stamp's own second refuses, in another second does not.
- **F3, nit: a stamp one second off the title's second is refused** wherever a second is stored.
  **Decision:** keep the rule second-exact and record it as a known cost; no code change. See "What
  it deliberately left alone".

The review's figures, before the fixes, per 3,000 generated exports (correct link, wrong line of the
same speaker, correct links refused of the linkable). Wrong speaker was 0 in every arm, but neither
generator writes a `(system)` carrier, so that 0 never tested F1.

| generator | `ceefa17` | tree, seconds stored | tree, no seconds stored (F2) |
|---|---|---|---|
| first | 509, 48, 318 of 827 | 814, 0, 13 of 827 | 597, 61, 230 of 827 |
| second | 171, 54, 486 of 657 | 427, 0, 230 of 657 | 321, 87, 336 of 657 |

### After the fixes

A second verify agent, which had not written the fix, re-measured the fixed tree against `ceefa17`
on the same inputs. Per 3,000 generated exports: correct link, refused, wrong line of the same
speaker. Wrong speaker was 0 in every arm.

| generator | `ceefa17` | fixed tree, seconds stored | fixed tree, no seconds stored |
|---|---|---|---|
| first | 509, 2443, 48 | 808, 2192, 0 | 509, 2443, 48 |
| second | 171, 2775, 54 | 377, 2623, 0 | 171, 2775, 54 |

- **F2 holds.** Without stored seconds the fixed tree equals `ceefa17` seed for seed: 0 of 3,000
  seeds differ in verdict or rebuilt map, in both generators. An old archive gains nothing and loses
  nothing until it is refreshed from its export.
- **The price with seconds stored:** 3 (first generator) and 32 (second) correct links that
  `ceefa17` made are now refused. In each, another line of the same speaker that could have carried
  the file sits in the stamp's own second.
- **F1 holds.** A new search wrote 3,000 Telegram exports split over `messages.html` and
  `messages2.html` at random message boundaries and read them with the production parser; 1,116 had
  a nameless `(system): ...` carrier. Wrong speaker: 0 on `ceefa17`, 0 on the fixed tree with and
  without seconds; a copy of the tree before the fixes gave 5 and 8.
- **The instrument sees the defects:** the pre-fix copy reproduces the first review's figures
  exactly (61 and 87 wrong lines without seconds, 814 and 427 correct with seconds).
- **Unchanged:** body, fingerprint and message identity equal `ceefa17`'s in 25 units of 13 exports;
  241 of 241 lone notes link at shift 0; 28 malformed `line_seconds` lists are ignored.
- **The new tests fail without the fix:** against the pre-fix copy exactly the seven tests the
  builder named fail.
- **A weakened check, found and undone:** the first pass had removed the case
  `(system): Anna joined the group` from
  `test_any_line_of_another_speaker_in_the_minute_refuses_the_link`. The main session restored it; it
  passes on the fixed tree and fails on the pre-fix copy.
- **A limit, recorded and not changed:** a `line_seconds` list that agrees with the body is
  believed. Someone who edits `unit_metadata.json` by hand and swaps two lines' seconds makes the
  backfill link a file to the other speaker. No reader of stored metadata can tell such a list from
  a real one.
- **Not checked by anyone:** a real Telegram or WhatsApp export, including whether a real multi-page
  export writes a page-top message without a sender; the twelve-hour WhatsApp form in the re-check's
  probe (its fixture produced no unit, cause not found).

The main session ran `make test` on the fixed tree with `pipefail`: 5446 passed, 31 skipped,
4 xfailed, exit code 0.

## What it deliberately left alone

- **The second in the index.** `index` still gives a chat passage the line's minute
  (`said_at`, precision `minute`) through `chat_spans` and `moment_columns`, and `query
  --said-since` / `--said-until` compare those strings. Using `line_seconds` there would change the
  `said_at` and `said_at_precision` of every chat passage, so `INDEX_VERSION` 17 to 18 (a full
  rebuild), and a minute bound against a second-precision value would need checking. `Moment`
  already supports precision `second`. The second serves ordering and filtering inside one minute
  and an event's time; not built, because this change is about which line carried a file.
- **Exports without seconds.** WhatsApp Android and the twelve-hour forms as the fixtures write
  them store none, and keep wave 135's minute rule. No real WhatsApp export was read; only the iOS
  form was established from the parser and its fixtures.
- **A unit imported earlier and not refreshed.** `--backfill-media-lines` cannot add seconds: the
  stored body has none (a test pins it). Only `import-chat --refresh --from EXPORT` can.
- **A stamp that is no date, and a stamp's clock.** Whose clock the stamp is on (wave 135 F2: an
  export made on another zone's clock loses every reconstructed link) is unchanged and unverified,
  and now also whether the stamp's second equals the title's second.
- **A stamp one second off (review F3), a known cost.** Where a second is stored the rule is exact,
  so a stamp off by one second is refused where wave 135 would have linked it: 0 of 241 lone voice
  notes linked at plus or minus one second (and +59 s), against 158, 112 and 129 of 241 for `ceefa17`.
  Kept on purpose: a refused correct link is the owner's acceptable outcome, and a tolerance would
  risk the neighbour's file. Unverified whether a real Telegram stamp equals the title's second.
- **Proving a `(system)` line is a service message** (F1). Not attempted: it would change the body,
  the fingerprint or the identity.
- **Two lines of one speaker in the very same second.** Identical-timestamp fixtures that wave 135
  linked now refuse where the second is stored: they cannot be told apart, and the refusal is the
  safe outcome. Tests that model a pre-seconds unit strip `line_seconds` (`as_older_unit`).
- **Another speaker's `<voice message, not included in the export>`** stays a candidate (above), so
  part of wave 135's 140 avoidable refusals remains; with seconds stored it matters little, since a
  different second no longer refuses.
- **No prompt, schema or model change.** Nothing under `src/email_to_disk/prompts/`.
- **No real export was read**, no end-to-end run, and no lint (`ruff` is not installed in the
  virtualenv).

Tests are in `tests/test_chat_line_seconds.py` (78 cases; 71 before the review's fixes);
`tests/test_chat_media_lines.py` and `tests/fixtures/chat.py` were adjusted (`second_stated` in
`as_messages`; `as_older_unit` strips `line_seconds`; the `(system): Anna joined` case refuses again,
as at `ceefa17`, and the narrowing tests give seconds).
