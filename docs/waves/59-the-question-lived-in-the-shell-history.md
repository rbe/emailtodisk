# The question lived in the shell history

Wave 59: `query --save` / `--load` write `queries.json`; `people --counts` and
`--ignore-below` trim junk stubs. The files a people queue will write. Part of
the development log split described in [`docs/waves/README.md`](README.md).

---

A drafted `people.json` of several hundred stubs is a mixture: some are
people, some are roles, some are abstract labels the model treated as actors
(`family`, a menu heading). Turning each into a person and indexing would
make person queries worse, not better. The verbs are different: **ignore**
means this string is not a person and should not come back; **merge** means
two strings are one human; **keep** means this string is a person (usually
once it has an address). First usage is mostly ignore on the long tail.

`query` already answered a structured question and forgot it when the process
exited. A UI that wants clickable, saveable, reusable questions needs those
questions on disk in the same shape the command uses. That file is
`queries.json`, next to `people.json`.

## What changed

- **`corpus query --save NAME`** writes the current filters to `queries.json`
  and still runs them. **`--load NAME`** asks that question again (`--limit`
  and `--json` still apply; other filters are refused). **`--list`** prints
  names and does not need an index. A name is lowercase letters, digits and
  hyphens. Limit and `near_miss_threshold` stay invocation settings, not part
  of the saved question. Two absence flags still cannot be saved as one
  question.
- **`corpus people --counts`** prints how the current stubs sit against
  mention counts, so `--ignore-below` has a number. Writes nothing.
- **`corpus people --ignore-below N`** moves unedited stubs (aliases only
  themselves, no address) and review rows with fewer than N mentions into
  `ignore`. Rows the operator has already edited stay. A stub that is no
  longer unresolved is left alone.

## What it deliberately left alone

- **`corpus serve` and the people queue.** This wave is the files those
  screens will read and write, not the socket.
- **No fuzzy merge.** Ignore-below does not guess that two strings are one
  human. Merge stays a hand (or later UI) action that names both.
- **No prompt change** for labels the model extracted as actors. Ignore is
  the operator verb until a bench says otherwise; a schema edit would
  stale-mark every analysis.
- **Indexing the raw draft.** `--ignore-below` writes `people.json`; `index`
  is still the operator's next command, on purpose.
- **DECISIONS #11** remains open.

Later: [wave 60](60-the-stubs-were-still-people-after-the-file-was-gone.md)
counted mentions including names this index already resolved
([bug 84](../bugs/index-and-chat.md)). A re-draft against a stale index
writes nothing.
