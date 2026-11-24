# A chat line is said at the second the export stated, not at its minute

Wave 139: `index` and `query` carry the second that [wave 136](136-a-line-is-told-from-its-neighbour-by-the-second-where-the-export-gave-one.md)
stored in `line_seconds`: a chat line's passages, the records quoted from it and a linked voice note's
transcript get `said_at` to the second, precision `second`, and `--said-since` / `--said-until` take a
time with seconds. `INDEX_VERSION` 17 to 18. Part of the development log split described in
[`docs/waves/README.md`](README.md).
Numbered 135 on its branch `feature-42-audio-converter`; renumbered when it was merged after main's waves 121–124 (23 November).

---

## What was true before

[Wave 136](136-a-line-is-told-from-its-neighbour-by-the-second-where-the-export-gave-one.md) stored
the second of each chat line whose export stated one (`line_seconds` in `unit_metadata.json`, read
back only through `carrying_line.line_seconds`) and deliberately left the index alone: a chat passage
still got the line's minute (`said_at`, precision `minute`) through `chat_spans` and `moment_columns`.
So two lines of one speaker in one minute could not be told apart by `query`, could not be ordered
by it, and a bound finer than a minute had nothing to compare with.

## The owner's instruction

On 22 November 2026 the owner said (translated from German): "Since we want to attribute statements
in conversations correctly and make them evaluable ... where possible, of course attribute to the
second!" The question the archive has to answer is theirs too: "Who said what, when and where, and
what exactly was said (in relation to what)?" Wave 136 applied it to the link of a voice file; this
wave applies it to the answer.

## What changed

- **A believed second is put on the line's own time where the body is cut.**
  `archive/chat_seconds.with_seconds(spans, metadata)` asks `carrying_line.line_seconds` which
  ordinals are believed and nothing else, so a malformed list reads as none. For a believed ordinal
  the span's own time becomes the stored second with precision `second` and evidence `headers`. A line
  the speaker wrote (or a `(system)` note) takes it in `said_at`; a forward takes it in
  `passed_on_at`, because `said_at` is empty where the original author wrote it is not stated. A
  reference-only span (the previous burst's context) and a line without a believed second are
  returned unchanged. It never raises. It is hooked in one place, the body cut in
  `analysis/attribution._cut_files`, which feeds passages, records and the voice-note link; so the
  same second reaches a chat passage, a record quoted from the line and a voice transcript linked to
  the line, exactly when each took the minute before.
- **`index` writes it through the code that was already there.** `index/record_roles.moment_columns`
  is unchanged: `said_at` is the declared zone's wall clock (`2024-03-12T14:41:05`),
  `said_at_original` the stamp, `said_at_precision` `second`, `said_at_instant` the UTC key. Days and
  times are the declared `time_zone`'s, never the machine's. `index` never writes the unit; a test
  pins every file of a unit byte-identical across an index.
- **A record whose lines share a minute keeps the minute.** `attribution._agreed_moment` replaces the
  "keep only if every span has the same stamp" rule of `_merged`: where the spans differ only below
  the minute (all second- or minute-precise, no offset, same first 16 characters), the record gets
  that minute at precision `minute` instead of nothing. Different minutes, an offset, a day-only or an
  unparsed time still give no time, as before.
- **Bounds compare by the period a time states** (`index/said_bounds.py`, `said_at_bounds`). A time
  matches a bound when any instant of the period it states could. The period is `[said_at, said_at +
  one unit of its precision)`: one day for `day`, one minute for `minute`, one second for `second` or
  an empty precision. `--said-since B` keeps a row whose period ends after the first instant of `B`
  (padded: `2024-12` is `2024-12-01T00:00:00`; `T` or a space separate date and time).
  `--said-until B` keeps a row whose period starts before `analysis.schema.exclusive_after(B)`, so a
  partial bound still includes the period it names. A time nothing dated (NULL `said_at`) matches
  neither and stays in the existing "no known said_at" count. A bound that does not parse falls back
  to the plain comparison, as an unreadable one always did. **The rule for a minute-precise passage
  against a bound with seconds:** `--said-since 14:41:30` keeps a passage stated as 14:41 (it may have
  been sent at 14:41:45), `--said-until 14:41:30` keeps it too, and `--said-since 14:42:00` or
  `--said-until 14:40:59` drop it as outside its minute. A day-precise time follows the same rule:
  `--said-since 2024-03-12T23:59:59` keeps a day-precise 2024-03-12. The clauses are SQL (`strftime`),
  shared by `statements.said_at` and `passages.said_at` through `query._said_at_clause`.
- **The flags accept the time on every operator path.** `date_refusal` in `index/query.py`, which the
  command line, the serve API (`serve/http.py`) and a saved query call, now accepts
  `YYYY[-MM[-DD[T or space HH[:MM[:SS]]]]]` for `said_since` and `said_until` only, each still a real
  moment (`T25:00`, minute 61, `2024-02-30`, a bare `14:41` and an offset suffix are refused).
  `since`, `until` and `as_of` stay day-only. The query page's `badQueryDate` in
  `serve/static/query.js` has the same rule, and the `--said-since` help text names the second.
- **Output shows the second where the precision is second.** Text: `... 2024-03-12 14:41:05 [headers]`.
  JSON: `said_at` `2024-03-12T14:41:05`, `said_at_shown` `2024-03-12 14:41:05`, `said_at_precision`
  `second`. A minute-precise line is unchanged (`2024-03-12 14:41`, precision `minute`). Ordering
  inside a minute follows the second with no code change: both parsers sort messages by the full
  `sent_at` and passages are listed by file and ordinal; a test pins it (it passed before the change,
  so it is a guard).
- **`INDEX_VERSION` 18.** The DDL did not change, only what is written (a comment in
  `index/schema.py` says so). A version 17 index is refused by `open_index` with "built by index
  version 17, this is version 18. Rebuild it: corpus index", and `index_unavailable` says "out of
  date", the mechanism of the bumps to 16 and 17. The schema comment that called `[:10]` the day
  `--said-since` compares is corrected.
- **`render` and the timeline also show the second** (a consequence, not a goal). They read the same
  envelopes, so the `said:` line under a record of a unit that has `line_seconds` reads `10:02:00`
  where it read `10:02`. Only such units change.

Files: new `archive/chat_seconds.py` and `index/said_bounds.py`; changed `analysis/attribution.py`,
`index/query.py`, `index/schema.py`, `cli.py`, `serve/static/query.js`. Tests: new
`tests/test_chat_second_in_index.py`, changed `test_query_date_refusal.py`,
`test_query_page_statements.py`, `test_render_attribution.py` (6 expectations now read `10:02:00`),
`test_voice_attribution.py` (the iOS fixture's voice note is `second`, not `minute`), and the
`INDEX_VERSION` assertions (17 to 18, three test names that still said seventeen renamed).

## What an old archive sees

The builder compared `git archive HEAD` with the tree after `index` on two WhatsApp chats without
seconds and a mail: every row of `passages`, `statements`, `record_roles`, `passage_roles`, `units`
and `meta`, and the text and JSON of six queries. Only `meta.built_at` and `meta.index_version`
(17 to 18, so `PRAGMA user_version` too) differ. The review measured it on the first build with
`line_seconds` stripped from every unit and 608 queries in each of two declared zones: the tables
`passages`, `statements` and `units` identical, `meta` differing only in `built_at` and the version;
the gate archive (10,251 units, none with `line_seconds`) gave identical `passages`, `statements`,
`record_roles`, `passage_roles`, `units` and `events`, the same size (54,808,576 bytes) and a build
time of 22.49 s at HEAD against 22.56 s (median of three alternating runs). A bound's meaning differs
for one family of queries even with no `line_seconds`: see the first item under "What it deliberately
left alone". Seconds appear in an archive only after `import-chat --refresh --from EXPORT` (wave 136),
which the owner runs.

## What the review found

An independent review of the first build (probes in a scratchpad outside the repository, the tree
snapshotted while measuring) refuted two of the builder's claims and measured the rest.

- **F1, important: bounds with seconds worked on no operator path.** `date_refusal` accepted only
  `YYYY`, `YYYY-MM` and `YYYY-MM-DD`, so `corpus query --said-since 2024-03-12T14:41:30` ended
  "is not a date this archive reads ... Nothing was asked." with exit 1, on the command line and in the
  serve API alike; the new bound logic and all 42 tests reached it only through `QuerySpec`. **Done:**
  `date_refusal`, the query page and the help text now take the time (above). Tests: a command-line
  test through `run_query` where `--said-since` with a second returns the 14:41:45 and 14:41:50
  lines, an HTTP test of the same with a 400 for a bad time and for a time given to `since`, the
  refusal matrix, and the page's JS rule. The command-line test calls `run_query`, not `cli.main`.
- **F2, important: a record lost a time it had at HEAD.** `_merged` kept a record's `said_at` only
  if every span holding the quote had the same stamp and precision. With seconds, two lines of one
  speaker in one minute no longer agree: a record quoting text the speaker wrote twice in one minute,
  or placed by citation in a one-speaker minute, had `14:41` (minute) at HEAD and NULL in the build,
  so it fell out of every `--said-since` / `--said-until`, was counted under "no known said_at", and
  `render` said "when unknown". **Done:** `_agreed_moment` (above). Tests: the same quote twice in
  one minute gives `14:41:00 / minute` (seen failing first), the same second twice keeps the second,
  two different minutes give none. The citation-located monologue shape goes through the same
  `_merged` code and has no test of its own; the review's `merge_probe.py` was not re-run after the
  fix.
- **F3, D1, for the owner: the period rule keeps a minute- or day-precise row in both of two
  complementary windows.** See the first item below.
- **F7, nit, fixed:** `floor()` padded a bound it had not validated (`2024-13-45`,
  `2024-03-12xyz`); it now also requires `parse_date`, and an invalid bound falls back to the plain
  comparison. Six tests, four failing first.
- **F6, nit, fixed:** three tests named "seventeen" that assert 18 are renamed.
- **F4 and F5, nits, not done** (see below). F8, the pages still saying 17, is this record.

What the review measured on the first build and found to hold, with `line_seconds` present on a
synthetic Telegram, a WhatsApp iOS and a WhatsApp Android archive: of 65 own lines 48 had a stored
second, and all 58 chat passages, 79 statements and 4 voice-note passages carried a second where one
was stored and the minute where not (0 wrong); a forward took its second in `passed_on_at`; body
order and time order agreed. An independent oracle of the period rule matched the build on 510
bounded queries in each of four arms (exact, one second either way, one minute either way, both DST
changes and New Year's Eve, Europe/Berlin and America/New_York), 0 mismatches. Machine zones UTC,
Pacific/Auckland and America/Los_Angeles changed nothing (608 of 608 queries identical). 33 tampered
`line_seconds` lists through a full index build (dict, string, int and None entries, bool, float,
string, huge and unhashable ordinals, duplicates, wrong minute or date, second 60, non-ASCII digits,
a 100,000-character time, a 200,000-entry list): 0 crashes, and the index carried exactly the
seconds the validated reader believed; the reader judges entry by entry, so good entries in a list
with a bad one are believed, and a well-formed but false list (swapped seconds) is believed too, the
limit wave 136 already recorded. A version 17 index is refused with the rebuild message and `index`
rebuilds it; HEAD on a version 18 index refuses with the mirror message. With a fabricated `:17`
second on 31,136 lines of the gate archive (cost, not correctness) the build took 21.68 s at HEAD and
23.13 s (+6.7%), and the index grew by 81,920 bytes. These figures are of the build before the review
fixes.

### The re-check of the fixed state

A second verify-agent, which had written neither the module nor the fix, re-checked the fixed tree.

- **F1 is fixed.** Through `cli.main`, with the declared zone Europe/Berlin and the machine zone
  Pacific/Auckland, `--said-since 2024-03-12T14:41:30`, `--said-until`, the form with a space and
  `T14:41` list the right passages. `T25:00`, `:61`, `2024-02-30T10:00`, a bare `14:41` and an
  offset are refused. `--since` with a time keeps its old refusal. The HTTP API behaves alike, and a
  saved query with a time bound gives the same result as the live one.
- **F2 is fixed.** Two lines of one speaker in one minute, and a record placed by citation, give the
  minute again (`2024-03-12T14:41:00`, precision `minute`), equal to `fd991ce` in every column.
- **F6 and F7 are fixed.** F4, F5 and F8's history pages stay open as named below.
- **Units without seconds against `fd991ce`:** 608 queries per archive, Berlin and New York. Every
  query without a bound (53), with a day bound (50) or with a `T` minute bound (62) is identical.
  Bounds with a space or with seconds differ by design (D1 and the padded bound); `fd991ce`'s CLI
  refused those bounds. The `passages`, `statements` and `units` tables are row-identical.
- **A defect the F1 fix introduced (N1), found by the re-check and closed by the main session.**
  Second 60 passed the check, because `parse_date` allows a leap second, and then crashed in
  `exclusive_after` (a traceback on the CLI, HTTP 500 on the page's API). `date_refusal` and the
  Query page's `isQueryTime` now refuse second 60. Three tests failed before the change and pass
  after it. No second agent checked this last change.
- **Open nits:** a merged minute-precise moment keeps one line's second in its `text` field, which
  is read only when the stamp does not parse (F2a); six new ruff findings, one of them a deliberate
  `except Exception` in `chat_seconds.py` (L1).
- **Not checked by anyone:** a real export or archive, the Query page in a browser, `render` output
  on the fixed tree, the gate-archive timing after the fixes.

The main session ran `make test` with `pipefail` on the final tree: 5738 passed, 31 skipped,
4 xfailed, exit code 0.

## What it deliberately left alone

- **The period rule departs from HEAD for a bound finer than the passage's precision (D1), and the
  owner has not decided it.** At HEAD `--said-since` compared the stored string, so a day-precise
  time was dropped by a bound with a time of day (`--said-since 2024-12-31T10:00` dropped a day-precise
  2024-12-31) and a minute-precise time by a bound with seconds, while `--said-until` kept both. This
  wave keeps them in both directions, reading "nothing may be silently dropped" as controlling. The
  price, measured: a minute- or day-precise row sits in both windows `--said-until X-1s` and
  `--said-since X` (345 of 19,817 row-window pairs on the archive with seconds, 399 of 15,960 with
  seconds stripped; HEAD put each row in exactly one, treating a time as its first instant); nothing
  falls in neither. A bound no finer than the passage's precision, which is every date-only bound,
  behaves as before. A second change the build also makes: a space-separated since-bound
  (`2024-03-12 14:41`) kept the whole day at HEAD (a space sorts before `T`) and now means 14:41.
  Since the command line accepts these bounds, a no-seconds archive gives byte-identical query output
  apart from the version bump only for bounds no finer than the passage's precision and not
  space-separated, not for every bound the command line now accepts. If the owner wants HEAD's rule for `--said-since`, the
  change is in `said_bounds.py` alone.
- **A context-only line shows the minute (F4).** `with_seconds` leaves a reference-only span (the
  previous burst's context) at the minute, so a record read from the context shows `14:41` where the
  same line in its own unit shows `14:41:30`. `tests/test_render_attribution.py` pins it ("Danke
  dir": `10:02:00` in burst one, `10:02 ... from the previous burst` in burst two). Looking the second
  up in the earlier unit is not small or safe; kept, for the owner to decide.
- **A forward's precision (F5).** The second goes only into `passed_on_at`, which has no precision
  column and is not printed in query text; a stated `...T02:30:31` and an unstated `...T15:02:00`
  look alike in JSON. `said_at` stays NULL for a forward, so `--said-since` / `--said-until` never
  match one, as at HEAD. A precision column would be a schema change.
- **The body, the conversation fingerprint and the message identity.** Still minute-precise, for the
  reason wave 136 gives; the second lives only in `line_seconds`.
- **Two lines in one second.** Ordered by file order only.
- **A zone or offset suffix on a bound** is not read: bounds are on the declared zone's wall clock,
  as `--since` always was.
- **Exports without seconds** (Android, the twelve-hour forms as the fixtures write them) and **a
  unit not refreshed** keep the minute; `--backfill-media-lines` cannot add seconds.
- **No prompt, schema or model change.** Nothing under `src/email_to_disk/prompts/`; no network.
- **Unverified:** a real Telegram or WhatsApp export, any real archive, `ruff`, the query page in a
  browser (the JS is covered by node-driven tests, which skip without `node`), a saved query with a
  time bound (no dedicated test), `cli.main` end to end, and `render` run on a unit with seconds (read
  in the diff and the changed expectations only).
