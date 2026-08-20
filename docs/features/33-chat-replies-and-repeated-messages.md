# 33. Chat has a reply structure, and one of the two formats records it

Raised by the project owner from a real imported conversation. One file per idea, indexed in
[`docs/features/README.md`](README.md).

---

**The observation**, from an imported chat (names changed):

```
[2018-11-21 16:14] R: Hab ich nicht bestellt
[2018-11-21 16:17] N: Hab ich nicht bestellt
[2018-11-21 16:17] N: Hab ich nicht bestellt
[2018-11-21 16:18] N: Ich auch nicht
```

The owner's reading: N's message is not an echo, it is a **quoted reply** — the client showed R's
line above N's answer, and the exporter flattened the quote into a message of its own. "Ich auch
nicht" ("me neither") only makes sense against the quoted line, and a reader without the quote sees
three people saying the same thing.

**Two separate problems live in that block**, and they want different answers.

## 1. The reply edge, which one format simply gives us

**Telegram exports record it.** A message that replies to another carries a
`reply_to_message_id` (JSON) or a `reply_to` block linking to the message's anchor (HTML). That is
**not inference** — it is the same class of fact as `In-Reply-To` in mail, which
[feature 18](18-conversation-graph-from-threading-headers.md) already reconstructs a whole
conversation graph from and [feature 19](19-absence-queries.md) already answers absence questions
with. The chat importer currently drops it.

**WhatsApp's `_chat.txt` does not.** The quoted text is flattened into the line above, with no
marker distinguishing it from something the person typed. There is nothing to read.

So the honest split is:

- **Telegram: capture the edge.** It joins the same `threads` table the index already has, and the
  reply-graph machinery works unchanged.
- **WhatsApp: do not reconstruct it.** "This line repeats an earlier line, therefore it is a quote"
  is a heuristic that would be right in the example above and wrong every time someone genuinely
  agrees by repeating a phrase — and there is no way to tell from the export which happened. What
  can be done without guessing is to make the *context* visible, which is what burst overlap
  already does.

**Consequence for segmentation.** [Feature 13](13-chat-exports-as-a-source.md) segments on time
gaps alone. A reply edge crossing a burst boundary is exactly the backward reference overlap exists
to rescue, so a known edge is a reason to widen a burst rather than to re-segment — and it is a
better signal than the gap, because it is stated rather than inferred.

## 2. The repeated line, which is a duplicate until proven otherwise

Two identical messages at `16:17` from the same sender is either a genuine double-send, a client
retry, or an export artefact. The pipeline already has a decision on this shape:
[`dedupe`](26-dedupe-exported-duplicates.md) reports duplicated *messages* and **deletes nothing**,
on the grounds that a Message-ID alone is not enough to act on. The same rule applies here.

What it does affect is a count. An event extracted twice from a burst inflates the record count and
the timeline, and the model has no way to know the two lines are one event. Worth reporting, not
worth removing.

## And the third thing this example shows

The timestamps are **minutes**, and everything extracted from them is rounded to a day. Four
messages spanning four minutes produce records the timeline cannot order at all. That is
[feature 30](30-time-of-day-on-records.md), and this conversation is the argument for it.
