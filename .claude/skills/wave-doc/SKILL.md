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
untracked work rather than tidy work. This skill is the *mechanics*: where the
numbers come from, what shape each page takes, and what a test will reject.

**Route first.** [`.claude/memory/update-docs-after-work.md`](../../memory/update-docs-after-work.md)
is the write map — which file for which kind of change. Read it and pick the
destination before writing anything. Do not restate its table here or anywhere
else; one copy is the rule.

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
— see 19, 26 and 36.

## The rest of the map

- **A new or renamed file the pipeline reads or writes** → a row in
  `docs/artifacts.md`, with its owning stage and what losing it costs. A new
  artifact without a row is an incomplete change.
- **User-facing command or behaviour** → `README.md`.
- **A decision that is now settled** → move it off `docs/DECISIONS.md` onto the
  page that settled it. Leave no second copy.
- **Do not append a wave to `CLAUDE.md`**, nor restate the log in
  `pipeline-orientation.md`, `docs/README.md`, or `DECISIONS.md`. The
  Timeline in `docs/waves/README.md` is the one copy. The kernel changes
  only when a hard rule or the style section does.
- **Never rewrite a dated audit's findings** (`docs/AUDIT-*.md`). Each is a
  snapshot; a later audit gets its own file. Record closures in waves, bugs or
  features — and move the finding on that audit's **status banner**, naming the
  wave, in the same change. The banner is the one part of an audit kept current.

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
