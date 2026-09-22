# The orientation named every wave

Wave 81: the kernel and the read map no longer restate the wave log.
Part of the development log split described in
[`docs/waves/README.md`](README.md).

---

`CLAUDE.md` Orientation was a running paragraph of every wave from 22
onwards, plus the command cheat-sheet, the `make` targets, and where
prompts live. The same paragraph sat in
[pipeline-orientation](../../.claude/memory/pipeline-orientation.md),
in the `DECISIONS.md` and `AUDIT-*.md` cells of
[`docs/README.md`](../README.md), in `DECISIONS.md` §Next, and again
under See also on this index. Each new wave appended all five. The
write map already said not both for the same prose.

## What changed

- **`CLAUDE.md` is the kernel.** Hard rules, style, pointers. The log
  is this directory's Timeline. Commands, tests, staleness and prompts
  are [pipeline-orientation](../../.claude/memory/pipeline-orientation.md)
  only.
- **`docs/README.md` is a map**, not a second log. `DECISIONS.md` §Next
  names the open row. See also here points at bugs, features and
  refactoring.
- **`wave-doc` and the write map** say a wave does not belong in
  `CLAUDE.md`.

## What it deliberately left alone

- **The Timeline on this page.** That is the one copy.
- **The settled table in `DECISIONS.md`.** Outcomes stay with the
  decision that closed; they are not a wave recap.
- **The audit file.** Still a snapshot. Its present tense is still
  audit-day state.
