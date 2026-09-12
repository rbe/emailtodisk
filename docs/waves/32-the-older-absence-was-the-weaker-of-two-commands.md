# The older absence was the weaker of two commands

Wave 32: `query --unanswered` is the absence surface; `threads --absence` is
gone. Part of the development log split described in
[`docs/waves/README.md`](README.md).

---

Two commands answered "what went unanswered". `threads --absence` subtracted
children in the reply graph from obligations in `analysis.json`: a header fact
about a *message*. `query --unanswered` subtracted outgoing relation edges from
the same four kinds: a fact about a *record*, already informed by reply-edge
pairing, structural candidates, and `relate` verdicts. The older command was
the coarser of the two. [Decision #8](../DECISIONS.md) had recommended folding
it; the owner accepted that recommendation.

Folding is not a rename. The index query already knew more about whether
something was answered. What it did not carry were feature 19's two refusals,
which lived only on the weaker command: a finding may not rest on an
unconfirmed quote (`--grade` defaults to `verified`), and a gap in the archive
is not silence (`⚠️ uncertain`, `--as-of` for overdue). Presence search still
shows unverified records and marks them; `--unanswered` is an absence claim, so
it does not.

`--grade` and `--as-of` move onto `query`. `threads` is a header scan again.
The message-level join in `analysis/conversations.py` stays as the library that
defined the refusals — tests still pin them — and `gap_reason` is what the
index stores so `query` does not rebuild the graph to mark a finding.

Index schema 6: `threads.uncertain_because` holds the load-bearing order
(dangling parent first, else a missing ancestor elsewhere in the thread). A
rebuild is required; the index is derived.

A side effect that is the actual reason to fold rather than to delete and
forget: `query --unanswered` already intersected with `--person` / `--from` /
`--to`. The older command had no person model. Absence-and-who is one command
now, not a second one to build.

## What changed

- `query --unanswered` defaults to verified records. `--grade near_miss` and
  `--grade unsupported` lower the floor the same way `--absence` did.
  `--as-of DATE` marks overdue; an unreadable date marks nothing and says so.
- A finding on a unit whose thread row carries `uncertain_because` is printed
  with `⚠️ uncertain` and the reason underneath. Overdue is `⏰ overdue`.
- Empty at the default grade says it is empty *at this grade*, not that
  nothing is outstanding.
- `threads --absence` / `--grade` / `--as-of` are gone. `threads` still
  reconstructs conversations from headers.
- `INDEX_VERSION` is 6.

## What it deliberately left alone

- **The message-level join.** `unanswered_obligations` still answers "no
  children in the reply graph". Nothing in the CLI calls it. Deleting it would
  throw away the tests that pin the two refusals; they now have a sibling on
  the index path instead of a second command.

- **Presence search.** `query` without `--unanswered` still shows unverified
  records and marks them `~`. `--verified-only` remains the presence flag.

- **Graded caveats on action items and participant markers** — a wave 30
  leftover, and the next product slice. Not this fold.

- **Feature 24** (`EXPLAIN.md` beside the unit) and **feature 22**
  (off-channel resolution notes). Off-channel notes are still the missing half
  of an unanswered report: an obligation settled by phone is listed here, and
  nothing can tell the tool otherwise.

- **§7.4** remains the audit-spine item before the local-only gate is treated
  as proven. It is not the next product slice.

- **Feature 29 rename / 14b** is not this wave.

- **Feature 35 (remote models)** is held — it amends a hard rule and is the
  owner's call.

- **The 22 August audit snapshot** still names four overlapping unanswered
  surfaces. That file is dated; this wave is the closure of the live overlap
  between `threads --absence` and `query --unanswered`.
