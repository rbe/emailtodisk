# The listing was not a people file

Wave 58: `people --draft` writes `people.json` stubs from unresolved mentions;
`summarize --only-repair` re-runs the quality tail. Part of the development log
split described in [`docs/waves/README.md`](README.md).

---

`query --unresolved-people` named the strings a person query cannot reach and
wrote nothing. That was the right listing and the wrong last step: turning the
list into `people.json` by hand is how a merge-shaped archive stays unmerged.
DECISIONS #9 had offered a `people merge` command and recommended hand-edit,
because a command that guessed which strings were the same human would be the
thing the person model exists to refuse.

The command that is safe is a **draft**, not a merge. Each *unknown* string
becomes `{name, aliases: [itself]}` so the operator can add the addresses that
make it a person. An *ambiguous* string already names more than one identity
and goes to `review`, never to `people`. `shared` names stay out. Names the
operator has rejected go in `ignore` and are not offered again.

A second, smaller hole sat next to it. The quality tail of a finished archive
— missing `analysis.json`, repeated records (bug 51), a 100% verification drop
— is tens of units, not thousands, and `--force` over the whole archive would
redo the 86% that already verify at 0% drop. `summarize --only-repair` is a
restriction in the `--only-kind` sense: it names which units may be touched,
it does not widen staleness, and everything it declines still reaches the
timeline. Units that simply extracted zero events are not in the set.

## What changed

- **`corpus people --draft`** writes `people.json` at the archive root from
  the current index. `--add` appends new unknown stubs without dropping hand
  edits. `--force` replaces the people list and keeps `ignore`. `--min-mentions`
  (default 2) skips one-offs. `query` still writes nothing.
- **`summarize --only-repair`** re-analyses units with no analysis, duplicate
  records, or a 100% drop. Missing analyses run without `--force`; the other
  two need it. Combining with `--only-kind` is refused.
- **DECISIONS #9 settled** on feature 17: draft then revise, never auto-merge.

## What it deliberately left alone

- **No fuzzy merge.** `"Mueller"` still does not match `"A. Müller"` unless
  both are listed. The draft does not guess that they are one human.
- **Ambiguous names are not stubs.** Putting `Anna` in `people` as one person
  would join two mailboxes. The operator has to add distinguishing aliases.
- **Zero-event units.** A quiet chat burst is not a failed extraction.
  `--only-repair` will not `--force` them.
- **`relate`.** Candidate quality is still the limiter; this wave does not
  spend inference on adjudication.
- **`statement` as the catch-all.** That is a prompt change and a bench, not a
  corpus re-run.
- **DECISIONS #11** (input/output split inside unit folders) remains open.
