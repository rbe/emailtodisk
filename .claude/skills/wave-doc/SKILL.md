---
name: wave-doc
description: >-
  Record work in this project's own log, in the same change as the work: route
  it to the right page, then write it in house form. Use when a wave, bug fix,
  feature, decision, artifact or user-facing behaviour has just changed and the
  docs have not caught up — and before saying a change is finished, because a
  page describing a world the code no longer is counts as a defect here.
---

The docs are how this project tracks itself, so an undocumented change is
untracked work rather than tidy work. Update them **in the same change**, not
as a follow-up. [`docs/README.md`](../../../docs/README.md) is the read map;
this skill is the write map and the mechanics: where each change goes, where
the numbers come from, what shape each page takes, and what a test will
reject.

## Route first — the write map

This table is the one copy. Do not restate it elsewhere; point here.

| what you did | where it goes |
|---|---|
| A refactor, incident, or slice of work with a why | New `docs/waves/` file *and* an entry in `docs/waves/README.md`. Record what changed, why, and what it deliberately left alone. |
| Closed, reopened, or re-scoped a numbered bug | The area file under `docs/bugs/` (status first) *and* the counts in `docs/bugs/README.md`. Numbers stay stable. |
| Built, diverged from, or answered an idea | **What shipped** / **Decided:** on that `docs/features/` page. Add a row to the Built table in `docs/features/README.md` when it first ships. |
| Settled an open decision | Move it off `docs/DECISIONS.md` onto the feature (or wave) page. Leave no second copy. |
| Closed or partly closed a finding of a dated audit (`docs/AUDIT-*.md`) | The wave, bug or feature page that did it, *and* that audit's status banner, naming the wave. The findings themselves stay as written. |
| Added, renamed, or stopped writing an archive file | A row in `docs/artifacts.md`, with its owning stage and what losing it costs. |
| User-facing command or behaviour | `README.md`. |
| A step an existing archive now needs (a re-run, a re-index, a config key, a one-time fix) | `UPDATING_ARCHIVE.md`: the step, in run order, with its command. The wave says what changed; this page says what to run. |
| Agent-facing rule | `CLAUDE.md` (hard rules and style), or `.claude/memory/` for a rule whose *why* needs its history — not both for the same prose. |
| Agent-facing procedure or reference | `.claude/skills/` (pipeline facts: [`develop/reference.md`](../develop/reference.md)). A role's briefing and scope: `.claude/agents/`. Both point at a rule rather than restating it. |

**Do not**

- Invent a parallel log, or copy a settled decision into `DECISIONS.md`: it
  lives on the page that made it.
- Rewrite an old wave to match the present. Waves are history; write the next
  one.
- Rewrite a dated audit's findings. Each is a snapshot; a later audit gets its
  own file. The **status banner** is the one part kept current.
- Append a wave to `CLAUDE.md`, or restate the log in a skill,
  `docs/README.md` or `DECISIONS.md`. The Timeline in `docs/waves/README.md` is
  the one copy.
- Restate a count in prose that a table or a banner already holds. Count from
  the area files, not from the sentence above the table.

## Never guess a number — derive it

Numbers are stable identifiers, cited from commits and from other pages. Compute
them, every time:

```sh
ls docs/waves/    | grep -oE '^[0-9]+' | sort -n | tail -1   # last wave FILE number
grep -cE '^[0-9]+\. \[`' docs/waves/README.md                # last README ENTRY number
ls docs/features/ | grep -oE '^[0-9]+' | sort -n | tail -1   # last feature number
```

**The wave file number and its README entry number are not the same.** The list
begins at entry 1 for file `00-`, so a new file `NN-` is entry `NN+1`. And
neither is necessarily the project's own *Wave N* label: `docs/waves/README.md`
says file numbering is chronological order of episodes, and several files are a
proposal or an incident rather than a wave. The label lives in the page's opening
line, so `grep -rl "Wave 2c"` still finds it.

## A wave page

`docs/waves/NN-a-slug-from-the-title.md`:

```markdown
# The finding as a sentence

Wave N: one line on what this changed. Part of the development log split
described in [`docs/waves/README.md`](README.md).

---

<the body: what was true before, what the change was, and what it cost>

## What changed

## What it deliberately left alone
```

The title is a **claim, not a label** — "A task is not an obligation", "The
export already knew who spoke", "The owner was the instrument". Never "Wave 28"
as the heading; the label goes in the line beneath it.

**"What it deliberately left alone" is not optional.** It is the section a later
reader needs most, because it answers "why is it built this way" and stops the
next pass from re-litigating a decision that was already made on purpose. If a
change genuinely left nothing alone, say what you considered and rejected.

Then add the README entry at `NN+1`, in the same form as its neighbours: file
name as a link, an em-dash, and what it did in a few lines.

## A bug entry

Under the area file in `docs/bugs/` — `export.md`, `extraction.md`, `analysis.md`,
`llm.md`, `config-cli.md`, `translator.md`, `index-and-chat.md`. Status first
within the file.

```markdown
#### 42. What was wrong, as a sentence

**Severity:** High · **Status:** Fixed
```

`tests/test_bugs_tally.py` parses exactly this. Severity must be one of
Critical / High / Medium / Low. Status must begin with `Open`, `Partially fixed`,
`Fixed`, `Closed` — or contain `Closed by decision`; anything else raises. Both
tables in `docs/bugs/README.md` are recounted from the area files and compared,
so a wrong tally fails `make test`. The README has claimed a wrong total three
times; that test is why it cannot happen a fourth.

**Bug numbers never change.** A fixed bug keeps its number and moves status
within its file.

## A feature page

Built ideas keep their number and file and gain a **What shipped** section at the
end — never a rewrite of the original proposal, including where the proposal
turned out to be wrong. A design question closed inside the page gets a
**Decided:** paragraph there, *not* a copy in `DECISIONS.md`. When it first
ships, add a row to the Built table in `docs/features/README.md`.

A page written after the fact, with no prior proposal, says so in its first line
— see 26 and 36.

## Before you call it done

- Every index touched: adding a file without its directory README entry is the
  most common miss. The index is the summary; the file is the body.
- `make test` — the bug tally is asserted, so a miscount is a test failure rather
  than a reader's problem.
- Links resolve. Relative paths differ by directory: `../features/…` from a wave,
  `../bugs/…` from a feature.
- No present-tense "next", "unbuilt" or "open" on a page the change has just
  settled. That drift is what produced audit finding L10.
- If the change closes or partly closes an audit finding, that audit's status
  banner says so. Two banners went stale by eleven and seventy-nine waves before this
  was a rule.
