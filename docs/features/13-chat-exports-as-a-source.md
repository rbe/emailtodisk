# 13. Chat exports as a source, and how to segment them

One design idea proposed by the project owner, part of the set indexed in [`docs/features/README.md`](README.md) — read that first for how these ideas rank against each other and what they have in common.

---

**What it is.** Analyse WhatsApp, Telegram and Signal exports. Mechanically this is one more
`Source` ([feature 9](09-source-abstraction.md)) plus a parser per export format — and the
parser is the easy part. The real content of this feature is a **segmentation policy**: what is
one analysis unit in a stream of 40,000 messages with no natural document boundary?

**Why per-message and per-day both fail.**

- **Per message** is hopeless. One LLM call per line, and no context: `Ja, heute Abend` carries
  no extractable fact on its own, and every record's quote would be the whole message.
- **Per day** is arbitrary. It splits a conversation at midnight and merges two unrelated ones
  that happened to share a Tuesday. Its only virtue is that it is easy to name.

**Burst-based segmentation.** Group consecutive messages until the gap to the next one exceeds a
threshold — on the order of three hours. Silence is the one topic boundary a chat actually
provides, and the rule self-scales with activity: a busy exchange produces one dense unit, a
quiet week produces small ones, without either being configured for.

It needs two caps to be safe:

- a **size cap**, so a very busy day cannot produce a unit larger than the context window;
- a **span cap**, so a slow trickle never accumulates into one unit covering three weeks.

Its weakness is the reference that points backwards across a boundary — "wie besprochen",
answering a question asked yesterday. The mitigation is **overlap**: prepend the previous burst's
tail to the next unit. `llm/chunking.py` already implements exactly this for documents
(`split_text`'s `overlap_tokens`, and `_tail_overlap`, which snaps the repeated slice forward to
a paragraph, sentence or word boundary so it never starts mid-word), and the same mechanism
transfers directly.

The threshold itself is derived per conversation rather than fixed globally — see **Decided**
below for how and when.

**Verification needs the segment to be a real document.** `verify_analysis(analysis, sources)`
takes a mapping of *filename to text* and checks each quote against the file it cites; a record
naming a file that is not in that mapping is marked unverified. So a burst cannot be an ephemeral
in-memory slice — it has to be materialised and retained as a named document, or every quote in a
chat analysis fails verification for the wrong reason. That is a constraint on the design, not a
detail of it.

**Cost.** Moderate. Parsers are small and per-format. Participants and timestamps come free from
the export, the way `header_participants()` gets them free from `email.eml`. The segmentation
policy plus the materialised-segment requirement is the real work.

**Decided: burst, with the threshold adaptive on first import and then frozen.** Bursts, not
days, are the unit. The threshold that decides where one burst ends and the next begins is
computed adaptively per conversation the first time it is imported, from that conversation's own
gap distribution — a group chat that talks all day and a contact messaged twice a month have
different natural silences, and a single global constant is wrong for one of them — and is then
**frozen in the state store**. Later imports reuse the frozen value instead of recomputing it
against the new, larger gap distribution, so appending new messages never re-segments history and
never invalidates an `analysis.json` already paid for.

(For clarity, since it has caused confusion before: what "adaptive" adapts to is the gap between
consecutive chat messages, not model or pipeline latency — that is `llm.timeout` and chunk sizing,
an unrelated concern.)
