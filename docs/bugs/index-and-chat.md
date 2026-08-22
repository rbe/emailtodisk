# Bugs — Index & chat acquisition

Findings scoped to the derived SQLite index (`index/`) and the chat importer (`acquire/chat/`) — the two
areas that did not exist when the original audits ran. Part of the bug tracker split described in
[`docs/bugs/README.md`](README.md). Both entries here were found the same way: by running a feature
on the owner's archive and finding that the number that should have moved could not.

**In this file:** Fixed: 2 · **Total: 2**

---

## Fixed

### High

#### 57. `import-chat --refresh` gave a burst its `message_id` only when its body happened to change

**Severity:** High · **Status:** Fixed · **Location:** `src/email_to_disk/acquire/chat/importer.py` (`import_segment`) — found by running [feature 33](../features/33-chat-replies-and-repeated-messages.md) on the owner's archive

A chat unit joins the reply graph through two metadata fields, `message_id` and `in_reply_to`, and
`threads.py` resolves an edge only when it can find a unit *owning* the id being pointed at. The
importer wrote both fields at the same moment it wrote the body — inside the branch that runs when
the body has changed.

**The target of a cross-segment reply is exactly the burst least likely to change.** It contains the
message being answered, not the reply, so nothing in its rendering moves, so it was returned as
`already_present` before any metadata was written. Every edge pointing at it then resolved against
nothing and was recorded as *dangling*.

Measured on the owner's archive, after the refresh that was supposed to deliver the feature:

```
rows with a parent 146          # all mail
   in-reply-to 134   references 12   dangling 36   root 1202
chat units with a message_id: 36 of 962
   dangling chat parent: chat:1fb30878:message4230
   dangling chat parent: chat:1fb30878:message4714
   dangling chat parent: chat:1fb30878:message7213
```

Three cross-segment edges, three dangling, **zero** chat edges in the graph. The feature reported
success and delivered nothing to the thing it was built for.

**The fix separates the two writes, and the separation is free.** `_sources_changed_since_analysis`
stats `*.md` and the body file — `unit_metadata.json` is not among them. So a burst whose body is
already correct can have its metadata brought up to date at no cost: nothing is re-analysed, and
`--refresh` now reports the two kinds of write separately. `_metadata_needs_update` keeps a refresh
over an already-current archive from rewriting 962 identical files and calling it work, and the
metadata-only path keeps the stored `documents` list rather than regenerating it from a segment that
copied no media — which would have dropped every attachment the first import brought in.

**Confirmed fixed against the owner's archive.** The second refresh: 0 bodies rewritten, 656
metadata-only, and all 692 bursts of the conversation now carry a unit id. `threads` went from 3
dangling chat rows and 0 chat edges to 3 chat `in-reply-to` edges and 0 dangling — and 5 obligations
moved from "nothing after" to answered by a stated edge.

**What it cost to find.** The run that exposed it was read as a *result*: 3 cross-segment edges,
therefore 3 graph edges, therefore a tiny but real gain. The graph had none. Entry 56 below is why
that was not visible.

---

### Medium

#### 56. The index report printed the unit count under the label "reply edges"

**Severity:** Medium · **Status:** Fixed · **Location:** `src/email_to_disk/index/build.py` (`_insert_threads`, `format_report`)

`threads` holds **one row per unit** — every unit gets one, parent or not, because a root is a fact
worth storing. `_insert_threads` returned the number of rows it wrote, and the report printed that
number as `reply edges`.

So the line was the unit count, exactly, in every run that has ever been taken:

```
  units              1384
  reply edges        1384      # 146 units actually have a parent
```

It has been wrong since the index shipped in wave 17, and it is the reason bug 57 was invisible:
the count cannot move when a reply edge is added, because it never counted edges. The advice given
to the owner alongside the refresh — *"watch the reply edges line, expect +3"* — was advice to watch
a number that is structurally incapable of changing.

**Fixed** by counting the three populations separately: rows, resolved edges, and dangling ones. The
report now reads `reply edges 146 (of 1384 unit(s))` with the dangling count on its own line, so a
stated reply whose parent this archive does not hold is neither counted as an edge nor silently
folded into the roots.

**Confirmed fixed against the owner's archive:** `reply edges 149 (of 1384 unit(s))` with
`dangling 33` on its own line — numbers that moved when edges were added, which is the entire point.

**The pattern.** [Wave 18](../waves/18-the-batch-and-the-judge.md) is a wave-long argument about
instruments that measure something other than what they appear to. This is one more, and the
cheapest kind: a correct number under a wrong label.
