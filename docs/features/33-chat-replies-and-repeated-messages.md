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

---

## What was built

**The edge is read where it is stated and nowhere else.** `telegram.py` now keeps each message's
own `id` and, for a reply, the message it points at — normalising the two spellings the export uses
(`id="message42"` and `href="#go_to_message42"`) to one token, because comparing equal is the only
job this data has. `whatsapp.py` is unchanged and `ChatMessage.reply_to` stays empty for it;
`Conversation.states_replies` exists so a report can tell *"nobody replied"* from *"this format
cannot express a reply"*, and `import-chat` prints the difference.

**The edge leaves the importer in two shapes.** `reply_edges` in `unit_metadata.json` keeps every
message-level edge verbatim, including one whose target was never exported — a gap, marked, in the
same way `threads.py` keeps a dangling `In-Reply-To`. Beside it, `message_id` and `in_reply_to`
lift the edge to the *unit*, which is what makes the rest work: `threads.py` reads those two fields
generically, so a chat segment joined feature 18's reply graph — and with it relations tier 1 —
**without that module learning what a chat is**.

**The unit id is namespaced, never fabricated**: `chat:<conversation digest>:<first stated message
id>`. Anchored on a stated id rather than on the segment number, because appending to a conversation
changes `segments_total` and would otherwise move an edge onto a different unit; and a burst whose
messages carry no stated id gets no unit id at all rather than an invented one — the rule
`threads.py` applies to a missing `Message-ID`.

**Segmentation widens, and does not re-segment.** A reply whose target falls outside the burst pulls
that message into the marked context block, capped at `MAX_REPLY_CONTEXT`. Boundaries do not move:
moving one would move every unit identity after it, which is the cost the frozen threshold exists to
avoid. A self-reply inside one burst is dropped at the unit level — it is real, it is already visible
in the body, and as a unit edge it would make a segment its own parent.

**Repeated lines are counted and printed.** Same sender, identical text, within 90 seconds. Nothing
is removed and nothing is merged, exactly as [26](26-dedupe-exported-duplicates.md) settled.

### The cost that could not be avoided, stated plainly

A chat unit's identity is the digest of its rendered body, and marking a reply changes that body. So
re-importing a Telegram export against an archive imported before this **creates second copies** of
every burst that contains a reply. `import-chat --refresh` is the answer: it matches an already
imported burst on `(conversation, segment)` instead of on the digest, rewrites the body and metadata
in place, and leaves `analysis.json` alone — which moves the body's mtime and is precisely the signal
`summarize --redo-changed-sources` exists to read. Without `--refresh` the default is unchanged.

**`--refresh` will not overwrite a different conversation under the same folder name.** Wave 20
made that fail closed; wave 21 lets a pre-fingerprint archive prove sameness from its bodies.
`import-chat --backfill-fingerprints` stamps `conversation_fingerprint` in bulk (metadata only).
`--refresh` itself will also reconstruct the opening when the field is still empty, and still
refuses when the incoming export is a different conversation.

This is worth knowing about beyond this feature: `segments_total` is part of the rendered body, so
*any* append to a conversation already re-imports the whole conversation as new units. `--refresh` is
the first thing in the codebase that can repair that.

**Since [wave 88](../waves/88-a-re-import-copied-the-history-it-meant-to-correct.md)** (review RC6,
bug 86), neither paragraph above describes the importer:

- The header no longer carries the total.
- A stored burst is matched by the minute it begins, not by `(conversation, segment)`, and two
  bodies are the same burst when everything below the header agrees.
- A plain re-import therefore makes no second copies. A burst whose messages changed is counted
  and left for `--refresh`.
- A parser change that alters the opening messages is applied with `--refresh --reparse`, which
  prints its plan first.

### What it actually yielded, measured on the owner's archive

The refresh, run once over the one Telegram conversation (6,873 messages, 692 bursts at a 14.5h
frozen threshold):

| | |
|---|---|
| stated reply edges | **59** — 0.86% of messages |
| of those, crossing a burst boundary | **3** (5%) |
| bursts whose body changed | 36 (5.2%) |
| repeated lines reported | 19 |

**The value landed somewhere other than where this page predicted.** The argument for the feature
was tier 1: chat has no reply edges, so every obligation raised in a conversation can only be closed
by a guess. That argument survives — 3 unit-level edges will not move a relation count.

The reason is structural and is the segmentation working correctly. A burst averages 9.9 messages
over a 14.5h silence window, so a reply almost always lands in the **same** burst as the message it
answers: 56 of 59 edges are internal. An internal edge produces no `threads` row, because a chat unit
is the granularity — the graph already has both ends inside one node.

So what those 56 edges bought is the *other* half of the observation this page opened with: the model
reading burst 0386 now sees `(reply to 2018-11-21 16:14 R)` on the line that says "Ich auch nicht",
instead of four apparently unrelated messages three of which say the same words. That is an
extraction-quality change on 36 units, and it is measurable the ordinary way — re-summarise those 36
and compare, since nothing else about them moved.

**What this does not license.** A shorter threshold would convert internal edges into
cross-boundary ones and raise the tier-1 count. That would be optimising the boundary rule to make a
number go up, and it would move every unit identity in the conversation to do it. The number is not
the goal.

### Correction: the 3 edges did not reach the graph either

The section above says 3 edges crossed a burst boundary and reads that as the feature's yield. It was
not. The index says the graph gained **nothing**:

```
rows with a parent 146          # all of them mail
chat units with a message_id: 36 of 962
   dangling chat parent: chat:1fb30878:message4230, :message4714, :message7213
```

[Bug 57](../bugs/index-and-chat.md) is why: the importer wrote `message_id` in the same branch that
wrote the body, and the *target* of a cross-segment reply is the burst least likely to have a reply
in it — so it never changed, never got metadata, and all three edges resolved against nothing.

It was invisible because of [bug 56](../bugs/index-and-chat.md): the index report printed the row
count of `threads`, one per unit, under the label `reply edges`. The number equalled the unit count
in every run ever taken, so the advice to *"watch the reply edges line, expect +3"* was advice to
watch a number that cannot move.

Both are fixed. Re-running `import-chat --refresh` now writes metadata for the untouched bursts too,
at no inference cost, and `index` will then report the edges honestly.

### And the re-summarise was not the clean measurement it was claimed to be

Register entry 33 said "nothing about those units moved except the reply markers in their bodies".
That was wrong. Those 40 units were also **prompt-stale** — they had last been analysed before wave
18's batch — so re-running them applied the reply markers *and* four prompt and schema changes at
once. The deltas (events 6717 → 6802, name mentions 15548 → 15690, resolution 65.4% → 65.2%) are not
attributable to this feature, and no arrangement of these two runs makes them so.

Three of the 40 were mail units, re-analysed because their own sidecars had moved, and unrelated to
chat. One of them verified 13 of 30 records — a 57% drop rate, the worst in the run. That is worth
its own look and is **not** bug 54: the longest quote in that unit is 665 characters against a 2,000
cap, so nothing was clipped by the new bound.

### The measured result, after both bugs were fixed

The second refresh wrote metadata for 656 bursts and no bodies, so it cost nothing, and all 692
bursts of the Telegram conversation now carry a unit id. The index, verified against the database
rather than read off the report:

| | before | after |
|---|---|---|
| reply edges in the graph | 146 (all mail) | **149** — 3 of them chat |
| chat edges dangling | 3 | **0** |
| obligations answered by a stated edge | 163 | **168** |
| obligations with nothing after them | 1,124 | **1,119** |
| answers by guess (tier 2) | 386 | 386 — unchanged |

**Three edges answered five obligations, and the five came out of "nothing after" rather than out of
the guesses.** That is the whole of what this feature yields on this archive: five obligations in
1,673 that are now closed by something the export stated, where before they were closed by nothing
at all. It is small, and it is the only kind of answer chat could ever have without inference.

**The repeated-line count moved 19 → 274** in the same run, and that is a fix rather than a finding:
the counters used to run only for bursts that were written, so they described the *run*. They now run
before the write decision and describe the *export* — 274 repeated lines in 6,873 messages, 4%.
