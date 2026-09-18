# The stubs were still people after the file was gone

Wave 60: `--counts` / `--ignore-below` count indexed stubs; `--draft` writes
nothing against a stale index. Part of the development log split described in
[`docs/waves/README.md`](README.md).

---

First usage drafted `people.json`, indexed it, then deleted the file and drafted
again. The second draft wrote 0 people. `--ignore-below 5` had moved only the
names still sitting in `review`. That was not a successful reset. Indexing a
stub makes that string a person (`mentions.resolution = 'manual'`).
`--unresolved-people` correctly stops listing it. Wave 59 had taken its
mention counts from that listing, so once the draft was indexed the junk tail
was invisible, and a new draft saw nothing unknown left to stub. Deleting
`people.json` does not rebuild `.index.sqlite3`.

## What changed

- **`--counts` and `--ignore-below`** read mention counts from the table,
  including strings this index already resolved. Shared names stay out. A stub
  that does not occur at all is still left alone.
- **`--draft`** writes nothing when that would produce an empty people list
  while the index still has `resolution = 'manual'` aliases from a previous
  file. The message is to rebuild, then draft. It does not invent a people
  list from the old aliases.

## What it deliberately left alone

- **`--draft` still starts from the unresolved listing.** Unknown strings
  become stubs; ambiguous names go to `review`; `shared` stays out. The index
  is not a second source of stubs.
- **No automatic `index`.** Rebuilding is still the operator's next command.
  The warning names it.
- **`corpus serve` and the people queue** remain unbuilt.

Later: [wave 61](61-the-workshop-bound-only-this-machine.md) is that socket.
- **DECISIONS #11** remains open.

[Bug 84](../bugs/index-and-chat.md).
