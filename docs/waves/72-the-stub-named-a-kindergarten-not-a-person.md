# The stub named a kindergarten, not a person

Wave 72: a place, role or building is a collective you can query, and
the workshop is two panes so the unit and the merge list sit next to the
list they came from. Part of the development log split described in
[`docs/waves/README.md`](README.md).

---

The people queue files every unresolved mention as if it named a person.
"Kindergarten" is a building (or a role, or a place) that several people
pass through. Ignoring it hid the messages; keeping it invented a person.
There was no bucket that meant "this string is a collective: show me who
appears on the units that mention it."

The workshop was one column. Opening a message or a merge list meant
scrolling past the query form. Clicking an address chip sometimes took
two clicks, because each re-render rebound the listeners.

## What changed

- **`people.json` `topics`.** Place, Role, Organisation and Building lift
  a spelling out of people / review / ignore / distinct. A topic has a
  name, aliases, a kind, and notes. It is not a person: `index` still
  reads only the `people` list. A later `--draft` does not re-offer it.
  Status on the list editor can move it back to a stub or a kept person.
- **`--person Kindergarten`.** The existing mention join already matched
  an unresolved string. When that string is a topic, the note says so
  instead of offering a merge, and the people on those messages stay on
  the hit as participants. The query picker lists topics next to people.
- **Address chips toggle once.** Click is delegated on the chip root and
  bound once. Pressed state is synced from `state.picked`, so a second
  listener cannot undo the first.
- **Sidebar and two panes.** Queue, List, Query and Redo share a left
  list and a right detail column. Merge into… and an opened unit land on
  the right. Below 640px the columns stack.
- **Files on an open unit.** `unit_detail` lists the files in the folder
  with `documents.role`. `/api/file` serves one archive-relative path
  inside a unit, inline, and refuses `..` and files that are not in a
  unit. Generated bookkeeping is omitted from the links.

## What it deliberately left alone

- **No React, no FastAPI, no second Python web stack.** `corpus serve`
  is still stdlib HTTP, JSON, and three static files. A TypeScript/React
  frontend belongs with the project this UI will merge into; this wave
  kept the JSON API stable so that move is a client, not a rewrite.
  Settled on [feature 17](../features/17-query-and-navigation-ui.md).
- **No topic table in the index.** Collectives live in the one file a
  rebuild reads back. Querying one is a mention join, not FTS, and not a
  person-to-place edge. People associated with Kindergarten are the
  participants on the units that mention it.
- **INDEX_VERSION is still 8.** Topics are not indexed; a rebuild after
  marking a place drops the stale person row that a previous stub had
  created.
- **Loopback bind, Host gate, no request log** are unchanged. Serving a
  PDF is the same gate as serving JSON.
- **Ignore is still ignore.** A scan that is garbage still goes on Redo
  ([wave 71](71-the-card-named-a-scan-not-a-person.md)); a name that is
  noise still goes to `ignore`. Topics are the third bucket, for strings
  that should remain askable.
