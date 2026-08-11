# 18. A conversation graph from threading headers

One design idea, part of the set indexed in [`docs/features/README.md`](README.md) — read that first for how these ideas rank against each other and what they have in common.

---

**Status: the capture has landed; nothing reads it yet.** `write_export_metadata`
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
