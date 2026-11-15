# A stop sent to a paused run could read as a resume

Wave 109: `control` writes `.run-control.json` atomically, so a paused run polling the file can no
longer catch it half-written and read `running`. The 2 November review's
[N14](../AUDIT-2026-11-02.md#n14), the test that failed about once in a dozen runs, closes on its
most likely cause. Part of the development log split described in [`docs/waves/README.md`](README.md).

---

`write_state` wrote the control file with a bare `write_text`: truncate, then write. `read_state`
fails open by design ([feature 28](../features/28-pausing-a-long-run.md)): an empty or partial file
reads as `running`. A paused run re-reads the file every poll, so a poll that landed between the
truncate and the write ended the pause as a resume. A `corpus control --stop` sent to a paused run
could resume it instead, and the run went on spending inference. The comment beside the write
had weighed the torn read as harmless because it "fails open to `running`". That is harmless for
a run that was already running, but not for one that is paused.

Measured on 15 November with two scratch scripts against the real module, before and after:

| probe | before | after |
|---|---|---|
| a writer alternating `paused` / `stopping` for 3 s, a reader counting `running` | 33,787 of 54,105 reads | 0 of 47,631 |
| `test_stopping_also_ends_the_wait`'s scenario, 2000 times, 0.1 ms poll | 903 ended as `running` | 0 |

That test writes `stopping` while `wait_while_paused` polls every 20 ms, and asserts the wait ended
on `stopping`. A poll that catches the truncate fails it, rarely, which fits the review's one failure
in six runs and three clean re-runs. The review did not record the failing test's name, so this is
the most likely cause, not a proven one. Before the fix, eight full runs with `PYTHONHASHSEED` 1–8
and 27 loops over the timing-sensitive files passed. None of them caught it.

## What changed

- **`archive/control.py`**: `write_state` goes through `archive.units.atomic_write_text`, a
  sibling temp file renamed over the old one, as every other artifact is written. The temp
  file's name starts with the control file's dot, so archive scans skip it. The module still
  imports first in a fresh interpreter.
- **`tests/test_control.py`**: `test_a_reader_never_sees_a_state_nobody_wrote` writes `paused` and
  `stopping` 300 times on one thread while the test reads on another, and asserts no read returns
  `running`. Failed 3 of 3 before the fix; with it, `test_control.py` passed 5 of 5 and `make test`
  passes (3942 passed, 20 skipped, 4 xfailed).
- **The record**: N14 moves to Closed on the review's banner, so the banner lists no open finding.
  Module 7 of `DECISIONS.md` → Next marks it done. Feature 28 says that writes are atomic.

## What it deliberately left alone

- **Failing open.** A corrupt or unknown file still reads as `running`. What changed is that the
  writer no longer produces one.
- **`clear`.** Unlinking the file is atomic already: a reader sees the old file or none, and none is
  `running`, which is what a clear means.
- **The other timing-based tests.** `test_control`'s sleeps, the mtime tests in `test_extractors`
  and `test_analysis_render`, and the loopback servers on port 0 were read and looped. None showed
  a failure, and none was changed.
