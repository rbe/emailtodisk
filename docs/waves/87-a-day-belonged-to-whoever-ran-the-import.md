# A day belonged to whoever ran the import

Wave 87: [DECISIONS #32](../DECISIONS.md) (a), built. The archive orders by the instant, files
every day in one declared zone, and keeps each mail's own offset. Part of the development log
split described in [`docs/waves/README.md`](README.md).

---

Every source time was converted to the importing machine's local clock and stored without an
offset ([audit L4](../AUDIT-2026-08-22.md#l4), [review RP2](../AUDIT-2026-09-28.md#rp2)):

- The same archive filed and ordered differently depending on whose laptop ran the import.
- A mail stamped `23:30 +0000` is `00:30` the next day in Berlin, yet a UTC machine filed it on
  the previous day, before the chat line it answered.
- Wave 86 pinned the suite to `TZ=Europe/Berlin`. That hid the cause; it did not fix it.

The owner settled one half on 28 September: keep each message's original offset. On 29 September
they chose (a) for the other half: one declared zone decides which day a moment belongs to.
Option (b), filing each message by its own offset, would have run day headings backwards
whenever a sender's clock is UTC. Chat carries no offset to file by in any case.

## What changed

**One module states the rules.** `archive/time_frame.py` is the only place they are spelled
out:

- A moment is an instant. Ordering compares `instant_key`, the UTC form to the second, never
  wall-clock digits.
- A day and a month belong to the declared zone (`day_of`, `month_of`, `stamp_in`).
- A reader sees the declared zone's clock, and the source's own where it differs:
  `2024-03-14 00:30:00 (sent 2024-03-13 23:30:00 +00:00)` (`shown`).
- A wall time a zone skips or repeats is read with `fold=0`: the earlier reading.

**A setting.** `time_zone` is a top-level key in `config.json`, default `Europe/Berlin`.

- It is validated when settings resolve. An unknown name is refused, naming the IANA form and
  the `tzdata` package for a system that knows no zones at all.
- Every production `ArchiveStorage(...)` states its zone. An AST test in
  `tests/test_time_frame.py` fails on one that does not.

**Mail** keeps its `Date` header's own offset in `unit_metadata.json`, e.g.
`2024-03-13T23:30:00+00:00`.

- `-0000` is Universal Time (RFC 5322 §3.3).
- A header with no zone, or a zone name nobody knows, is read in the declared zone.
  `policy.default` renders both as `-0000` too, so the header's raw text decides between them.
- Folder names are the declared zone's wall clock.
- A mail with no `Date` gets this instant in the declared zone, still marked
  `date_synthesised`.

**Files and pages.** An imported file's mtime and a fetched page's `Last-Modified` are stamped
in the declared zone, with its offset.

**Chat** is read in the zone the exporting phone showed and written in the declared one;
Telegram's stated offsets are kept. That is [wave 88](88-a-re-import-copied-the-history-it-meant-to-correct.md).

**Readers.**

- Threads and conversations sort by instant. A finding's printed day is its filing day.
- The timeline sorts `Messages` by instant and heads each with `shown`. Month shards are keyed
  on the filing month.
- The extraction prompt's `Message timestamp` shows the sender's own wall clock without an
  offset (`as_written`), which is what it always showed. `prompt_id` is unchanged, so no stored
  analysis goes stale, and "morgen" still means the writer's tomorrow.
- An `Event.date` is what the text says, in its writer's frame. It is never converted.

**The index** (`INDEX_VERSION` 10).

- `units.date` is the declared zone's wall clock, so its first ten characters are the filing
  day.
- `date_original` keeps the stamp exactly as recorded.
- `instant` (UTC) orders every query by send time, including the autumn's repeated hour.
- `meta.time_zone` records the zone the index filed in, so a reader shows times in that zone
  whatever its own settings say.
- `query` prints `sent 2024-03-13 23:30 +00:00 by the sender's clock` where the offset differs.
  JSON carries `date_original` and `date_shown`, and the workshop shows the same.

**One writer at a time in the workshop** ([RW4](../AUDIT-2026-09-28.md#rw4)). Measured before the
change, through `dispatch()` from eight threads, five runs each:

- Eight concurrent people saves: one landed, seven were lost, every run.
- Eight concurrent index builds: all eight failed, every run.

A process-wide lock now wraps every writing POST: eight of eight land, none fail. `query` and
`timeline` POSTs do not take the lock, so reads stay concurrent. A write button is disabled
while its request is in flight.

**The suite's pin is gone** ([RP2](../AUDIT-2026-09-28.md#rp2)). `tests/conftest.py` no longer
sets `TZ`. The suite passes on machines set to UTC, America/New_York, Asia/Kathmandu (+05:45),
Pacific/Chatham (+12:45/+13:45) and Europe/Berlin: 2,394 passed and 20 skipped under each. The
RP2 export tests and the chat import run under several machine zones on purpose.

## What it deliberately left alone

- **Folder names already on disk.** Nothing is renamed. A re-export finds a message's folder by
  identity, not by name, so an archive written on a UTC machine keeps its folders and only new
  ones file in the declared zone.
- **Stamps written before this wave** stay as they are: naive, and read in the declared zone,
  which is the zone this owner's imports ran in. There is no migration, and `summarize` has
  nothing to redo.
- **The pipeline's own clock.** `timestamps.now()` records when this machine did something.
  That is a fact about the machine, so it stays local.
- **Filters by send time.** None exist yet: `--since` and `--until` filter extracted event
  dates, which are never converted. Review Phase 1's `--said-since` / `--said-until` will filter
  on `units.date`, the filing day.
- **The sender's day as a filter.** "Which day did the sender consider this" is shown
  (`date_original`), not filtered on.
- **The workshop's chat import** has no `--zone` or `--reparse`. Both need the plan printed and
  read first, which the CLI does.
