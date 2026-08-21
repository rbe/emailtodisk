# The edge the export already knew

One feature, and the reason it was worth doing before anything that costs inference: two thirds of
this archive is chat, and until now **not one chat unit had a reply edge** — so every obligation
raised in a conversation could only ever be closed by a guess. Telegram had been stating the answer
in every export all along, and the importer was dropping it. Part of the development log split
described in [`docs/waves/README.md`](README.md).

---

## The thread worth carrying out of this one

[Wave 18](18-the-batch-and-the-judge.md) ended by separating "the machinery cannot see answers" from
"there are few answers here", and concluded the candidates were the problem rather than the judge.
This wave is the first response to that finding, and it is not a better heuristic — it is **reading
a fact that was already on disk**.

That framing decided every question in it:

| question | answer, and why |
|---|---|
| Reconstruct WhatsApp's flattened quotes? | **No.** "This line repeats an earlier one, therefore it quotes it" is right in the block that raised [feature 33](../features/33-chat-replies-and-repeated-messages.md) and wrong every time someone agrees by repeating a phrase — and the export cannot tell you which happened |
| Re-segment around a reply edge? | **No — widen.** A boundary that moves moves every unit identity after it. The target message is pulled into the marked context block instead, capped at six |
| Invent an id for a message that has none? | **No.** The rule `threads.py` already applies to a missing `Message-ID`: a burst with no stated id gets no unit id and therefore no edges |
| Report the duplicated line? | **Count it, change nothing** — the rule [feature 26](../features/26-dedupe-exported-duplicates.md) set for mail |

## The part that needed no new code

The unit-level edge is written into `unit_metadata.json` as `message_id` and `in_reply_to`, which is
what mail has carried since [feature 18](../features/18-conversation-graph-from-threading-headers.md).
`threads.py` reads those two fields generically and has no idea what a chat is — so a chat segment
became an ordinary node in the reply graph, and relations **tier 1** started applying to
conversations, with *zero* lines changed in either module. The id is namespaced
`chat:<conversation digest>:<first stated message id>`, anchored on a stated id rather than a segment
number because appending to a conversation changes `segments_total` and would otherwise slide an edge
onto a different unit.

Beside it, `reply_edges` keeps the message-level evidence verbatim, including an edge whose target
was never exported — a marked gap, exactly as a dangling `In-Reply-To` is kept rather than dropped.

## The cost it could not avoid, and the thing that found it

A chat unit's identity is the digest of its rendered body, and marking a reply changes that body. So
a re-import against an existing archive makes **second copies** of every burst containing a reply.
That is stated in a test rather than discovered later
(`test_by_default_a_changed_rendering_makes_a_second_unit`), and `import-chat --refresh` is the way
out: match an already-imported burst on `(conversation, segment)` instead of on the digest, rewrite
body and metadata in place, leave `analysis.json` alone — which moves the body's mtime, which is
precisely what `summarize --redo-changed-sources` reads.

Writing that flag surfaced something older and larger: **`segments_total` is part of the rendered
body**, so *any* append to a conversation has always re-imported the entire conversation as new
units. Nothing in the codebase could repair that before this. `--refresh` is the first thing that
can, and it was not built for that case.

## What is now true that was not

- Telegram reply structure is captured, normalised across the two spellings the export uses, and a
  self-reply is dropped as malformed rather than becoming a one-node cycle downstream.
- `import-chat` reports how many edges the format *stated*, and says so explicitly when the format
  cannot express one at all — a different claim from "nobody replied".
- Repeated lines from one sender within 90 seconds are counted and printed. Nothing is merged.
- 37 tests, and the one that matters is a negative: with the stated edge removed from the same
  fixture, the graph has no edge at all.

## And then it was run, which changed the reading

The refresh over the one Telegram conversation: 6,873 messages, **59 stated reply edges**, and
**3** of them crossing a burst boundary. 36 of 692 bursts changed.

The wave's own argument was about tier 1, and 3 edges do not move a relation count — so on this
corpus the feature did not fix what it was built to fix. The reason is not a defect: a burst averages
9.9 messages inside a 14.5h silence window, so a reply almost always lands in the same burst as the
message it answers, and an internal edge produces no graph row because the unit already contains both
ends. Segmentation was doing its job, and doing its job is what made the edge redundant to the graph.

What the other 56 edges bought is the half of the observation the feature page opened with and the
wave then stopped talking about: the model now sees which line "Ich auch nicht" answers. That is an
extraction change on 36 units, not a graph change on 3 — and it is checkable, because nothing else
about those 36 units moved.

The pattern is [wave 18](18-the-batch-and-the-judge.md)'s again, one turn milder: a number was
predicted from the shape of the data and came out small for a reason nobody had modelled. The
difference is that this time it was measured before anything was spent on it.

## And then it was run again, and the 3 were 0

The reading above — "3 edges, which do not move a relation count" — was still one level too
generous. The index says the graph gained **nothing**: all three cross-segment edges are recorded as
*dangling*, and 36 of 962 chat units carry a `message_id`.

Two bugs, and they compound in a way worth naming.

[Bug 57](../bugs/index-and-chat.md) is the substantive one, and it is a bug in the thing this wave
was proud of. The unit-level id was written in the same branch as the body — and the *target* of a
cross-segment reply is precisely the burst least likely to contain a reply, so its rendering never
changed, so `--refresh` skipped it entirely and every edge pointing at it resolved against nothing.
The feature reported success and delivered nothing to the graph it was built for.

[Bug 56](../bugs/index-and-chat.md) is why nobody saw it. `threads` holds one row per unit, and the
index report printed that row count under the label `reply edges` — a number identical to the unit
count in every run ever taken. The instruction issued alongside the refresh was *"watch the reply
edges line, expect +3"*: watch a number that is structurally incapable of moving.

So this wave ends where [wave 18](18-the-batch-and-the-judge.md) did, on the same lesson and one
turn worse. Wave 18 withdrew three conclusions drawn from instruments pointed at the wrong thing.
This one drew a fourth — *"the value landed in extraction rather than the graph"* — from a report
line that was counting nodes, and then a fifth, in the register: that re-summarising those 36 units
would isolate the reply markers, when those units were prompt-stale from wave 18's own batch and the
re-run applied five changes at once.

The honest summary of the wave is therefore: **the feature is right, both bugs it hid are now fixed
and tested, and what it yields on this archive is still unmeasured.** The next refresh is free and
will say.

## What it said

3 chat edges in the graph, 0 dangling, and **5 obligations moved from "nothing after" to answered by
a stated edge** — 163 → 168, with the tier-2 guess count unchanged at 386, so the five came out of
the unanswered pile rather than out of the guesses. Five in 1,673.

That is the number this wave was worth. It is small enough that nobody would have built the feature
for it, and it is the only kind of answer a conversation can produce without inference — which is
the argument that was made for it before any of it was measured, and it survived being measured. The
prediction that was wrong was the *size*, twice, in both directions: "chat is two thirds of the
corpus, so this is where the obligations are" was too generous, and "3 edges, therefore nothing" was
too harsh, because one edge can answer more than one obligation.

The repeated-line count moved 19 → 274 in the same run. Not a finding: the counters used to run only
for bursts that were written, so they described the run rather than the export. 274 in 6,873 is 4%.

## What this wave deliberately did not do

It did not re-import the owner's archive, and it did not spend a single model call. Both are the
owner's to schedule: the refresh costs a re-summarise of the bursts it touches, and the archive is
already stale under `--redo-changed-prompt` from wave 18's batch.
