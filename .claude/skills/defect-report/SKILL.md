---
name: defect-report
description: >-
  Write up a defect so someone else can act on it without the conversation that
  found it: exact location, the mechanism, proof it is not a regression, fix
  options, and a named acceptance check. Use when handing a bug to another agent
  or to a later session, when filing into docs/bugs/, and whenever the finding
  would otherwise live only in a paragraph of chat.
---

This template is not invented. It is the owner's, reconstructed from the two
longest messages in the session history — both of which are defect reports
written **by hand**, because the investigation had not been done for them. The
point of the skill is that an agent produces this, so the owner does not have to.

A report is finished when someone who was not in the conversation can act on it.

## The eight parts

**1. Location, precise enough to open.** Repository-relative path and the line or
symbol. `src/email_to_disk/analysis/conversations.py:235`, or
`.fd-cat-settings-row__top` (around line 1772). Not "the absence code".

**2. The mechanism, quoted.** What the code actually does, in its own characters
— not a paraphrase of what it seems to do. Name the function that computes the
value and the function that fails to use it. If it is a definition, paste it.

**3. Evidence, with the conditions that produce it.** What you ran and what came
back. Concrete inputs, concrete output:

> `threads --absence --as-of 2026-08-13` prints output byte-identical to the
> same command without `--as-of`, while `--json` reports `"overdue": {"total": 41}`.

(That is the owner's report as written, from before [wave 32](../../../docs/waves/32-the-older-absence-was-the-weaker-of-two-commands.md)
folded `threads --absence` into `query --unanswered`. Quote the shape, not the flags.)

A symptom with no reproduction is a suspicion. Say which fixture, which flags,
which viewport — whatever makes it reappear.

**4. Proof it is not a regression.** *This is the part that is usually missing,
and the part the owner wrote by hand.* Before reporting, establish whether the
defect pre-dates recent work, and say how you established it:

> Confirmed via `git stash` comparison that this pre-dates the cleanup session —
> it reproduces identically with that session's changes reverted.

`git stash`, `git worktree` at an older commit, or `git log -S` on the symptom.
If you could not determine it, say that explicitly rather than leaving it open —
"not established" is information; silence reads as "not a regression".

**5. The rule or record it contradicts.** Cite the page that says otherwise, with
its path: a `docs/bugs/` entry, a feature page's **Decided:** paragraph, an
invariant in `CLAUDE.md`, a wave's "deliberately left alone". A defect that
contradicts nothing may be a design decision you have not found yet — go and
look before filing.

**6. Fix, as options rather than an instruction.** Say what you would do and what
the alternative is, and point at a precedent already in the tree — "similar to
how `.fd-tx-row` reflows elsewhere in the same file". Note what must not change:
the guard, the refusal, the existing behaviour that is load-bearing.

**7. A named acceptance check.** One command or one action, stated so it can be
run without interpretation:

> Verify with `make testdata`, `uv run corpus index --archive-dir .bench/mailbox`, then
> `uv run corpus query --archive-dir .bench/mailbox --unanswered --as-of 2026-08-13`,
> and add a test that fails without the fix.

Run the check you name before you file it. The example here once named a flag
that had been gone for sixty-eight waves.

"Add a test" alone is not an acceptance check. Name what it asserts.

**8. Which pages to update, conditionally.** Route with
[`wave-doc`](../wave-doc/SKILL.md). Name the pages that already mention this as a
known gap — they exist more often than not — and say when the update applies:
"update ADR-0010 only if the decision changes documented rules."

## Guardrails to state, every time

A report is a task prompt, and a task prompt in this repository carries its own
constraints or the next agent rebuilds them:

> Do **not** run `all`, `import-imap` (`export`), `import-files` (`import`),
> `import-chat`, `import-url`, `convert`, `summarize`, `translate` or `relate`, nor
> any import with `--process`. Use `make testdata` → `.bench/mailbox/` and
> `make test`. Never point anything at a real mailbox.

That list is CLAUDE.md's do-not-run rule, copied because a report must carry its
own constraints. When the rule changes, change this quote in the same commit.

Free commands — no model call, no network — are usually enough to demonstrate a
defect. `report`, `threads` and `query` (without `--save`) write nothing;
`index`, `render`, `reverify` and `diag` write derived files (CLAUDE.md says
which), so point them at `.bench/`. `budget` is not free: it makes one short
model call.

## Filing it

A defect that is real and not already tracked becomes a numbered entry in the
right `docs/bugs/` area file — heading, `**Severity:**`, `**Status:**`, and both
README tables recounted, all of which `tests/test_bugs_tally.py` checks. See
[`wave-doc`](../wave-doc/SKILL.md) for the exact form.

Numbers are stable and cited from commits: a fixed bug keeps its number and moves
status. Never renumber, and never delete an entry that turned out to be a
decision — mark it `Closed by decision` and say whose.
