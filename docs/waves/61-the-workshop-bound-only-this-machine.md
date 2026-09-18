# The workshop bound only this machine

Wave 61: `corpus serve` is a loopback people queue and a clickable QuerySpec.
Part of the development log split described in [`docs/waves/README.md`](README.md).

---

Feature 17 shipped a command because the search was the small part. First usage
of `people --draft` was five hundred stubs, which is not a search problem. The
remaining gap was sitting with names: keep, ignore, or merge, one at a time,
with evidence, without a fuzzy guess. The files that workshop writes were
already on disk ([wave 59](59-the-question-lived-in-the-shell-history.md)).
This wave is the socket.

A UI is the project's first network-facing surface. The corpus never leaves
the machine, so the listen address is the same class of gate as the LLM
provider check: loopback, or a refusal that names what was asked and why —
never a warning above a server that started anyway. There is no override
flag. The Host header must also name loopback (DNS rebinding), and a
cross-origin POST is refused. The handler does not log paths or bodies, so
names do not become a second copy in a server log.

## What changed

- **`corpus serve`** listens on `127.0.0.1:8765` by default (`--bind` /
  `--port`). `--bind` is `bind_host`, not `host`, so it cannot clobber
  `llm.host`. Any non-loopback address is refused.
- **People workshop at `/`.** Unedited stubs and review rows, frequent names
  first. J keep, K ignore, M merge into a name already in `people.json`. Keep
  sets `kept` on the stub (ignore-below leaves it). Merge names both strings.
  Ambiguous review rows can only be ignored, not kept or merged.
- **Query at `/query`.** The same fields as `QuerySpec`, not a search box.
  Saved questions from `queries.json` load and save through the same file
  `--save` / `--load` use.
- Mutations write `people.json` immediately. Rebuilding the index is a
  separate action (`I` / `POST /api/index`).

## What it deliberately left alone

- **No bind override.** Feature 17 allowed an explicit non-loopback with a
  loud refusal unless overridden. First usage does not need the archive on
  the LAN. A later wave can add the opt-in; this one has none.
- **No auto-reindex after every key.** Ignore and keep are honest in the file
  before the index catches up. Quotes on the next card still come from the
  current index.
- **No fuzzy merge, no embeddings, no `corpus serve` log of names.**
- **Unit pages** (open `unit_summary.md` from a hit) remain unbuilt. The query
  screen shows the archive-relative path.
- **DECISIONS #11** remains open.
