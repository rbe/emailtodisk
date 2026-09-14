# The until excluded the month it named

Wave 44: Phase 4 query. `--until 2024-12` compared with `<=` on the prefix, so
December sorted after the cut and dropped out. Part of the development log split
described in [`docs/waves/README.md`](README.md).

---

`query` filters event dates as ISO text. `--since 2024-01` works: a full day
(`2024-01-15`) is lexicographically greater than the prefix, so it stays in.
`--until 2024-12` used `date <= "2024-12"`. A day in December (`2024-12-15`) is
greater than `"2024-12"`, so the comparison is false. The named month was
excluded. `--since 2024-01 --until 2024-12` therefore returned eleven months.
The same hole bit a day with a time: `--until 2024-12-15` dropped
`2024-12-15T09:30`.

## What changed

**Bug 73 (Medium, [audit I3](../AUDIT-2026-08-22.md#i3)): `--until` now includes
the period it names.** (`src/email_to_disk/analysis/schema.py`,
`src/email_to_disk/index/query.py`)

`exclusive_after` returns the first ISO prefix strictly after the named period:
`2024-12` → `2025-01`, `2024-12-15` → `2024-12-16`, `2024` → `2025`. `--until`
cuts with `date < that bound`. `--since` is unchanged (`date >=` still includes
the prefix). An unreadable `--until` keeps the old `<=` comparison rather than
guessing a calendar.

Pinned by `test_exclusive_after_is_the_start_of_the_next_period`,
`test_until_a_partial_month_includes_that_month`,
`test_until_a_day_includes_times_on_that_day`.

## What it deliberately left alone

**`--since`.** Prefix comparison already includes the named period. No change.

**A9 (first gist vs modal).** Left as first-non-empty. Events from both
documents are already kept; concatenating gists waits on a measured miss.

**A4, ACQ-4–ACQ-8, L8,** and the other callers of
`PipelineSettings.resolve()`. Not this wave.

**Heuristic relation window** (`HEURISTIC_WINDOW_DAYS` in `relations.py`) still
compares ISO prefixes as text. That is a duration after a date, not an
`--until` period, and is a named leftover.

**Feature 35 held.** Remote models on explicit request.

**14b and feature 29 still last.**

**`docs/AUDIT-2026-08-22.md` not rewritten.**

**Phase 4 is not finished.** Remaining: A4, ACQ-4–ACQ-8, L8, A9, and the
`resolve()` leftover callers.
