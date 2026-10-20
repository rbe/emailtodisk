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

---

## What shipped

`email-pipeline import-chat --from PATH`, with `--dry-run`, `--overlap`, `--refresh`, and
`--backfill-fingerprints`. WhatsApp
(`_chat.txt`) and Telegram (a directory of `messages*.html`) are recognised by **structure rather
than by being told which is which**; Signal and the rest are a parser each, against the same
`ChatMessage` record.

**Every decision on this page was implemented as decided**, and one of them earned itself with a
number.

**The frozen threshold is not a nicety.** On the test conversation the threshold derived from the
first import is 3 hours. Append forty messages three minutes apart — an ordinary busy evening — and
re-deriving gives **20 minutes**, because the 90th-percentile gap collapses. That would re-cut
every earlier segment, so every `analysis.json` already computed would describe a unit that no
longer exists. Frozen on first import, reused thereafter, and a test asserts the fixture actually
makes the two diverge so the guard cannot quietly stop testing anything.

**The materialised segment is the constraint this page said it was.** Each burst is written as the
unit's body before anything reads it, so `verify_analysis` has a file to check quotes against.
Participants come from the export and are recorded as ground truth in the schema-7 sense — the
export states who sent each line, so they are never asked of the model. [Wave 24](../waves/24-the-export-already-knew-who-spoke.md)
is the reader: `header_participants()` and `index` take that list as `provenance=headers`, and a
verified quote citing `message_body.txt` is attributed to the speaker on its rendered line.
`date_synthesised` is **false**, unlike an imported document's, because a chat export really does
say when each line was sent.

**Two things the page did not anticipate**, both found by writing the parsers:

- A WhatsApp line with no timestamp is a **continuation** of the message above. Getting that wrong
  truncates every multi-line message in an export to its first line, with nothing to show for it.
- Telegram's pages must be ordered **numerically**. A lexical sort puts `messages10.html` before
  `messages2.html`, which reorders a year of conversation and makes every gap measurement — and so
  every segment boundary — nonsense.

Telegram is parsed with the standard library's `HTMLParser`, not `lxml` or BeautifulSoup, for the
reason [bug 18](../bugs/export.md) records about `html_text.py`.

**`--refresh` checks which conversation a unit holds, not just the folder name.** Each chat unit
carries a `conversation_fingerprint`; a refresh that cannot show the incoming export is the same
conversation writes nothing. An archive imported before that field existed can still prove sameness:
`--refresh` reconstructs the opening from stored bodies, and
`import-chat --backfill-fingerprints` stamps the field in bulk so a later refresh does not have to.
Neither path overwrites on a maybe. See
[wave 21](../waves/21-the-archive-could-not-prove-it-was-itself.md).

**Two conversations under one name are two** ([wave 100](../waves/100-two-chats-called-anna-were-one-conversation-to-the-importer.md)).
A burst recording another messenger, or another fingerprint this export begins none of, is another
conversation's. It is not paired, counted or checked, and `chat_state.json` keeps a threshold per
conversation rather than per name.

**Decided:** a parser correction is applied on request, not guessed at (DECISIONS #33 (a), built as
[wave 88](../waves/88-a-re-import-copied-the-history-it-meant-to-correct.md)).

- A fix that changes the opening messages changes the fingerprint, and the refusal cannot tell
  that from another conversation. So `--refresh --reparse` is the operator saying which it is.
- It prints both digests and each burst's fate, rewrites in place, and moves what the new parse
  no longer has aside, analyses included. It is the one path that replaces a stored digest.
- A burst is found by the minute it begins, so neither a grown conversation nor a moved boundary
  makes a second copy.
- Rejected: fingerprinting the raw opening lines (option b), because pre-fingerprint archives
  could not reconstruct it; and accepting a partial match (option c), because it is fuzzy.

**Times** ([wave 87](../waves/87-a-day-belonged-to-whoever-ran-the-import.md)). A WhatsApp line is
read in the zone the exporting phone showed: the archive's `time_zone`, or `--zone` for an export
made abroad. Telegram's stated offsets are kept. Everything is written in the archive's zone.

## Closed: overlap can duplicate a record

This page proposed overlap to rescue the backward reference — "wie besprochen", answering a
question asked yesterday — and that is what shipped: the previous burst's tail is carried into the
next unit and clearly marked.

**The marking is currently advisory, and that is a real gap.** `build_extraction_prompt` wraps the
*whole* document in the BEGIN/END markers that rule 1 restricts extraction to, so a model may take
a record from the context block — and the same event then appears in the timeline twice, once from
each side of the boundary. Nothing dedupes across units: `merge_results` dedupes within one, and
`dedupe` is about duplicated *messages*.

The fix is to put the context **outside** those markers, which means changing
`build_extraction_prompt` — a prompt change, and therefore one that invalidates stored analyses and
wants its own benchmark run. It was deliberately not done on the way past, mid-run on the owner's
archive. Until it is, `--overlap 0` turns the behaviour off and trades the backward reference for
certainty.

### Fixed: the context is now outside the extraction boundary

`context_block.py` gives the convention a home — two exact marker strings and a `split_context`
that lifts a leading marked block out of a document. It lives there rather than in `chat/` because
it is a property of a **document**, not of chat: any acquisition stage can hand the model background
it must not extract from, and the analyzer honours it without knowing where it came from.

The block **stays in the file**. Only its position in the prompt changes. Removing it would break
the quote check for anything that legitimately cites it and throw away readable history for a human
opening the folder; what had to change is which text the model is told it may extract from.

Two things the fix had to get right beyond the obvious:

- **Split before chunking.** `split_text` would otherwise cut the block in two, and a later chunk
  would arrive holding the tail of the context with no marker on it — unextractable text promoted to
  extractable by a chunk boundary. `chunk_prompts` splits first and hands the context to *every*
  chunk, because dropping it for later chunks reintroduces the unreadable backward reference the
  overlap exists to resolve.
- **An unclosed marker is left entirely alone.** Treating everything after an unmatched marker as
  unextractable would silently drop real records, which is worse than the duplicate it prevents.

**Measured: no collateral damage.** The eight-fixture corpus produced byte-identical results —
21 events, the same distribution, no failing fixtures. The chat side is not measurable here (the
corpus has no chat fixture), so what this run establishes is the thing worth establishing: a prompt
change aimed at chat cost mail nothing.

**And it found [bug 55](../bugs/analysis.md).** The benchmark reported "nothing in the stamp
differs" for a change that plainly differed — because `prompt_id` covered the system prompt and the
JSON schema and not the template between them. So this change would have marked no analysis stale.
Fixed centrally, and the reason it is worth recording here: the instrument said "no change" about a
change, which is the only way a missing ingredient in a fingerprint can ever be noticed.
