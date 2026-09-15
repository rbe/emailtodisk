# 18. A conversation graph from threading headers

One design idea, part of the set indexed in [`docs/features/README.md`](README.md) — read that first for how these ideas rank against each other and what they have in common.

---

**Status: BUILT** (`422ad17`) — the `threads` command. The proposal below is kept as written; what was actually built, and where it diverges, is in *What shipped* at the end.

**Original status: the capture has landed; nothing reads it yet.** `write_export_metadata`
(`mail_exporter.py`) now writes `message_id`, `in_reply_to` and `references` alongside uid,
uidvalidity, folder, subject, date, `date_synthesised`, the HTML-body flags and the attachment
list, parsed by `read_threading_headers` and normalised with the angle brackets stripped so a
stored `message_id` and an entry in another message's `references` compare equal as plain strings —
they exist to be join keys. This entry is about the **capability that capture unlocks**, which is
still entirely unbuilt: no stage consumes those three fields today.

**What the headers buy.** Once three strings per message are on disk, the corpus stops being a flat
list of messages and becomes a graph:

- **Conversation reconstruction.** Real reply structure rather than "messages whose subject starts
  with `Re:`".
- **Request-and-response pairing.** The deterministic tier of the relation inference in
  [feature 17](17-query-and-navigation-ui.md): where a reply edge exists, "did this get answered"
  needs no model at all.
- **Reply latency.** Per person, per thread, over time — the first genuinely quantitative measure
  the corpus can produce, and one that needs no new extraction.
- **Who went quiet, and when.** A thread with a last message and no reply is a row in a query, not
  a judgement call.
- **Thread grouping that survives a subject-line change.** Subjects get edited, prefixed,
  translated and truncated; `References` does not care.

**Deterministic, and that is the point.** No inference, no model call, no confidence score. This is
the cheapest tier in [feature 17](17-query-and-navigation-ui.md)'s three-tier relation design, and
it is what keeps the expensive tier small: every pair the headers resolve is a pair no heuristic
has to guess at and no model has to adjudicate.

**Real mail is not a clean tree, and reconstruction must degrade gracefully.** `In-Reply-To` is
frequently absent; `References` is truncated by some clients and rewritten by others; mailing lists
and forwarding gateways rewrite `Message-ID`; a reply may point at a message that was never
exported, or at one in a folder this pipeline does not have. So the reconstruction has to tolerate
**dangling parents, forests rather than trees, and cycles** — treating a broken link as an unknown
parent and a visible gap, not as an error and not by silently inventing a root. The same rule the
rest of the pipeline follows for unverified records applies here: keep it, mark it, count it.

**A missing `Message-ID` must never be fabricated.** This is deliberate and load-bearing, and the
capture already honours it — an absent header stays `""` or `[]` all the way to
`export_metadata.json` rather than acquiring a synthetic value.
[Feature 5](05-content-addressed-message-identity.md) covers message identity — `Message-ID` where
present, a hash of the raw bytes where not — and that is the one place that decision belongs.
Threading code that synthesised an identifier of its own would create a second, incompatible notion
of "the same message" and quietly undo 5 before it is even built. Absent header, absent edge.

**An existing export can be backfilled without touching IMAP.** Every exported message folder
already holds the full `email.eml` (`mail_exporter.py` writes the raw bytes), and `storage.py`
already parses that file for sender and recipients. The three headers are readable from the same
bytes, so the whole corpus can gain a conversation graph from a local scan — no network, no
re-export, no server round trip. That fits the rebuild path
[feature 14](14-scale-sqlite-state-and-sharding.md) makes a hard requirement, and it means this
feature is not gated on re-running anything expensive.

**Cost.** Small, and the export-time half is already paid. What remains is a `threads` table in the
derived store, a reconstruction that tolerates the mess described above, and a backfill that walks
existing folders. The value is disproportionate to that: it is the substrate
[feature 17](17-query-and-navigation-ui.md)'s absence queries run on.

---

## What shipped

`src/email_to_disk/threads.py` plus an `email-pipeline threads` command
(`--json` for the machine-readable form). No LLM calls, writes nothing — it
joins `report` and `reverify` in the pure tier.

**Everything the page asked for, except one thing it did not ask for.** Reply
structure, thread grouping that survives subject drift, reply latency, and
"who went quiet" are all there. The addition is **provenance on every edge**:
each resolved parent records *why* it was chosen — `in-reply-to`, `references`,
`dangling`, `cycle`, or `root`. That was not in the proposal and turned out to
matter, because "how many of these edges came from a truncated `References`
chain rather than a real `In-Reply-To`" is a data-quality question about the
reconstruction itself, and it is unanswerable once the provenance is discarded.

**How the degradation requirements were met.** The page demanded dangling
parents, forests, and cycle tolerance. Each got a concrete mechanism:

- A reply whose parent is absent keeps the id it pointed at and is marked
  `dangling` with `present=False`. It is explicitly *not* a root — "this
  reply's parent is missing from the archive" and "this message started a
  conversation" are different facts, and collapsing them is exactly the
  silent root-invention the page forbade.
- Grouping unions on the identifiers a message **names**, not on the edges that
  resolved. This is the load-bearing choice: two replies to a message this
  archive never exported still form one conversation, joined *through* the
  absent id, and the id is recorded as a `missing_ancestor` on the thread. The
  same mechanism is what makes a truncated `References` harmless — `References`
  is one thread's ancestor chain by definition, so everything named in it
  belongs to the same conversation whether or not it is present.
- Cycles are cut at the node the upward walk revisits and marked `cycle`.
  Confirmed load-bearing by removing the pass: a two-message cycle then leaves
  its conversation with **no root at all** — no entry point, and any future
  ancestor walk would not terminate.

**The identity rule held, and was cheap.** Nodes are keyed by folder (unique on
disk); `message_id` stays a separate field and may be `""`. A message with no
`Message-ID` can still be a *child* — it is resolved by what it points at — and
simply cannot be anyone's parent. Nothing needed to be invented to make that
work, which is some evidence the rule was the right one. Duplicate ids resolve
first-wins, deterministically, and are reported rather than merged: an id that
identifies two messages breaks the assumption every edge rests on.

**Backfill needs no re-export, as predicted.** `export_metadata.json` wins where
it exists; the stored `email.eml` is the fallback, parsed with the exporter's
own `extract_threading_headers` and `MESSAGE_POLICY` so a backfilled identifier
is byte-identical to a captured one. Two spellings of the same id would not
compare equal, and comparing equal is this data's only job.

**Where the proposal was thin.** It said "a `threads` table in the derived
store". 14a (the read index) later stored reply edges; `threads` itself still
computes on demand from a local scan so it cannot go stale. 14b (state store /
`reorganize`) shipped as [wave 48](../waves/48-every-message-rewrote-the-map.md)
and did not persist a second copy of the graph — `threads` still walks. At the
owner's corpus size the on-demand walk is fast; persisting a second copy is
worthwhile when something other than `query` needs it, not before.

**Measured on the fixture mailbox** (24 messages): 21 conversations, one of
them a 4-message chain reconstructed across two month folders with the subject
drifting `Vertragsverhandlung` → `Re:` → `AW:` → `Re: AW:` and `References`
truncated to the root on two of the four. Reply latencies 25.2h / 70.2h / 80.2h,
matching the fixture dates exactly. Subject-based grouping would have produced
either four threads or one wrong one.

**What is still not built.** Request-and-response *pairing* was listed here and
later shipped as [feature 17](17-query-and-navigation-ui.md)'s relation tiers
sitting on top of these edges. Contradiction, "says attached, nothing attached",
and a UI were never this page's job.

**The join to `analysis.json` landed immediately afterwards** (`b197c17`), so
"this deadline was never acknowledged" is now a query rather than two halves
waiting to be brought together: `analysis/conversations.py` attaches each
message's stored facts to its thread. `threads --absence` was the first command that reported
the obligations with no children in the reply graph; [wave 32](../waves/32-the-older-absence-was-the-weaker-of-two-commands.md)
folded that surface onto `query --unanswered`. It is written up as
[feature 19](19-absence-queries.md). Two things this page's design turned out to
determine there, worth noting because they were not obvious in advance: the
per-edge `present=False` marking makes "the archive has a gap here" a reportable
state rather than an invisible one, which is what lets an absence finding be
marked uncertain instead of asserted; and the union-on-named-identifiers
grouping means a dangling parent is *always* also a missing ancestor of its
thread — which made one of the join's two uncertainty reasons unreachable until
the checks were reordered.
