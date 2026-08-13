# Closing the tracker, and joining the graph to the facts

Fourteen code commits (plus five documentation ones) that take the bug tracker down to a single open entry, build the thing all of it was for — the conversation graph, and the join between that graph and the extracted facts that makes questions about *absence* answerable — and end by making re-extraction selective and concurrent. Five of the findings along the way are about this project's own verification habits rather than about its code — including the discovery that the "confirm the test fails without the fix" discipline the whole log rests on was itself unsound for one class of check. Part of the development log split described in
[`docs/waves/README.md`](README.md); see that index for the full timeline.

---

## The silent-loss batch, and one crash in the gate

`4f6cf12` closed five audit entries that share one shape: something goes missing and nothing says
so.

**Atomic writes everywhere.** `save_export_state` was the only one of the pipeline's writers that
wrote temp-then-rename; `save_history`, `write_master_timeline`, `write_email_summary`, the
attachment sidecars and `analysis/store.save` all wrote in place. A run over thousands of messages
is interrupted routinely — a timeout, a lid closing, a Ctrl-C on a generation that is taking too
long — and an in-place write cut halfway leaves a truncated file the next run reads back as
corrupt. The temp-and-rename is now `storage.atomic_write_text` (`storage.py:190`), used by
`save_export_state` (`storage.py:559`), `save_history` (`:944`), `write_master_timeline` (`:952`),
`write_email_summary` (`:957`), the sidecar write in `extractors/driver.py`, and
`analysis/store.save` (`store.py:201`). The temp file is a sibling, deliberately, so the rename
stays on one filesystem where it is atomic. That closes [bug 14](../bugs/analysis.md).

**Broken symlinks are counted rather than vanishing.** `Path.is_file()` follows a symlink and
answers `False` for a dangling one, so a broken attachment link was dropped by discovery before any
extractor saw it: not converted, not counted in `total_found`, and — unlike every other failure in
this pipeline, which produces a failed `ConversionRecord` — not reported either. It was the one way
an attachment could go missing in complete silence. `is_broken_symlink` (`storage.py:210`) and
`_is_convertible_entry` (`storage.py:215`) now let it travel the normal path, and it is recorded as
the failure it is, named by the link rather than by the target that exists nowhere
([bug 11](../bugs/extraction.md)).

**Extension-only filenames keep their suffix.** The leading-dot strip that guards against hidden
files and `..`-traversal also ate the dot that makes a name an extension, so `.pdf` became the
extensionless `pdf` — and since discovery dispatches on `Path.suffix`, that attachment was never
handed to an extractor at all. Such names now get a stem instead of losing a suffix
(`email_tools.py:71-77`, [bug 9](../bugs/extraction.md)).

**Nested `<pre>`** ([bug 12](../bugs/export.md), second half). The indentation half was fixed a wave
earlier with sentinels; a nested `<pre>` still emitted a paragraph break on both its start and end
tag, and inside a sentinel-protected region those breaks were preserved verbatim, putting blank
lines into a block the source never had (`html_text.py:172-175`, `:219-226`). Worth noting because
the second pass existed *because* the first one was mechanical rather than narrow — the
`docs/bugs/README.md` "Cleared" section had used this entry as its standing counter-example and now
records the opposite.

**The privacy gate stopped crashing.** `urlparse` raises on a malformed bracketed host
(`http://[::1`), and that `ValueError` escaped as a raw urllib traceback out of the one component
whose entire job is to answer a yes/no question and explain a "no". Unparseable now reads as *not
loopback*, so the gate still fails closed; a genuine `[::1]` is unaffected
(`llm/ollama.py:36-46`, [bug 15](../bugs/llm.md)). 712 tests.

## A date's precision is derived, not trusted

`7050224`. `Event.precision` and `Event.date` are two separate model-authored fields, and
`DatePrecision.coerce` only ever checked that `precision` is one of the four enum members — never
that it agrees with the date sitting beside it. A stored record could carry `date="2024-07"` with
`precision="day"` (a day no text ever named) or `date="2024-07-15"` with `precision="year"`
(throwing away a day the model did read).

The interesting part is *why this was invisible*: `render.py` had been made independent of
`precision` when [bug 33](../bugs/analysis.md) was fixed, so the contradiction produced no visibly
wrong timeline. It corrupted the artifact rather than the view — which is worse, because any future
consumer that trusts the field at face value reproduces bug 33 from the data instead of from the
code.

Verification now derives precision from the date string and replaces a value the string does not
support (`precision_for`, `schema.py:120`; `_with_corrected_precision`, `verify.py:348`, called from
`verify.py:305`). The date is the better witness of the two — it is what the renderer sorts by, what
the timeline prints, and what a reader sees — and this is the move verification already makes
everywhere else, prefer the checkable artifact to the model's claim about it, applied to the one
field that had been exempt. It cannot invent precision: an unreadable or missing date yields
`unknown`.

`parse_date` and the strict-ISO rule moved from `render.py` to `schema.py:83`, so there is **one**
date parser rather than a second one that could drift from it. What a date string may contain
describes the data, not the renderer, and verification needs the same answer. That move is what
made feature 19's `--as-of` comparison free three commits later.

**[Bug 30](../bugs/analysis.md) closed by decision in the same commit**, and the decision is the
point: `confidence` was deliberately **not** added to `ActionItem`. `min_confidence` applies to
events only because `ActionItem` has no such field, and the asymmetry is now documented at the
setting's own definition rather than only in `verify.py`'s module docstring. Confidence is the
model's opinion of its own output — exactly the kind of claim this pipeline exists to distrust —
while `overlap` is measured and already present on both record types. Action items are therefore
not unfilterable; they are filterable by the better of the two signals. No schema change, so no
migration. 719 tests.

`ff018cc` followed immediately, and is a documentation fix that had to be proved: the precision
correction runs inside `verify_analysis`, so **`reverify` picks it up and repairs an existing
archive with no model call** — exactly what `reverify` was built for. That made `reverify`'s own
docstring false, because it claimed "nothing the model produced is touched" and `precision` is
model-produced. The claim is now accurate rather than reassuring: precision is the one
model-authored field verification may correct, and it qualifies because it is a claim *about*
another field that can be checked against it. Descriptions, dates, quotes, kinds and amounts still
come back exactly as written, and a test saves a contradictory record, reverifies with a provider
that raises if called at all, and asserts both the repair and that the substance survived it.
724 tests.

## `config.json` is generated, because a hand-written template drifts

`c25c0da`. The project rule is that every configurable value appears in `config.json` with its
default. The hand-maintained `make config` template named **5 of the 29 settings that existed then**,
emitted the legacy flat shape (`IMAP_SERVER`, `USERNAME`, …) rather than the nested one the
resolver documents, and still offered a `PASSWORD` field long after passwords moved to the
Keychain — a slot for a secret is what invites one to be typed in plaintext. Two settings added
after the rule was set (`llm.num_predict`, `analysis.near_miss_threshold`) were simply missing.

`settings.default_config_document()` (`settings.py:335`) now renders the file from `_default_layer()`
and `email-pipeline config` writes it out; the Makefile target calls the command. A setting added to
the resolver appears in the generated file automatically, and a test asserts the two agree — so the
*class* of drift is closed, not the instance. A second test asserts the generated file resolves to
exactly the defaults, because a template that does not is lying about what it contains. `config`
refuses to overwrite an existing file without `--force`, printing the defaults instead: a real
config holds a server, folder and output path that took effort to get right. 723 tests.

## 8-bit filenames, and a fix the entry itself got wrong

`adb57ec` closed [bug 8](../bugs/export.md), the last cheap entry in the tracker. An attachment
filename sent as raw 8-bit bytes rather than as an RFC 2047 encoded word — routine from older and
misconfigured clients — arrived already mangled, because the message was parsed with the email
package's default `Compat32` policy. `MESSAGE_POLICY = email.policy.default`
(`mail_exporter.py:58`) is now used at both parse sites (`:708`, `:951`). `Résumé.pdf` exports as
`Résumé.pdf` rather than `R??sum??.pdf`, which matters well past cosmetics: the attachment name is
what `SourceRef.file` cites, so an extracted fact pointed at a filename that existed nowhere and
verification loading that record's source could not find the file.

**The entry's own suggested fallback was impossible, and that is worth recording.** Bug 8 offered
two options; the second was to re-encode via `latin-1`/`surrogateescape` after the fact. That cannot
work. `Compat32` substitutes U+FFFD, which is *lossy* — the original bytes are gone before
`get_filename()` returns, so there is nothing left for any downstream repair to work from. Parsing
differently was the only route, confirmed by experiment rather than assumed.

Because a stricter parser must not become a new way to lose a message, both policies were checked
against the malformed shapes this pipeline has to survive — no headers, unterminated boundary,
unknown charset, null bytes, empty input — before the switch. Neither raises, and subjects, dates,
addresses, threading headers and decoded payloads come back identical under both. The one genuine
difference was in `Message-ID`: `Compat32` drops undecodable bytes where `policy.default` replaces
them with U+FFFD. That is handled at the identifier normaliser rather than at the parse site
(`_strip_id_brackets`, `mail_exporter.py:552`), so `Message-ID`, `In-Reply-To` and `References` are normalised the same
way and threading still matches — a message identifier is opaque, so a replacement character in one
carries no information worth keeping. 726 tests.

## `--only` shipped unwired, and the reason is the finding

`918a20b`. `--only` existed on `run_extraction` and on the standalone `convert-pdfs` entry point,
but was never added to the main CLI, so `email-pipeline convert --only pdf` failed with
"unrecognized arguments".

The flag matters most with `--force`, which is the only way to pick up an extractor improvement on
already-converted attachments: without `--only`, redoing the archive for a PDF-only change re-runs
OCR over every scan in it for nothing. So this was not a cosmetic gap.

**Root cause of it shipping unwired: the parser was built inline inside `main()`, so no test could
reach the wiring.** It is now `cli.build_parser()`, and the regression test parses real
argv and drives `run_convert` — confirmed to fail when the argument registration is removed. This
is the first of three findings in this arc that are about the project's verification habits rather
than about the code: an untestable seam is not a style problem, it is where defects live, and this
one had been live in a shipped command.

The commit also prints what `--only` excluded (`extractors/driver.py`, in `run_extraction`), because
narrowing the run narrows `conversion_history.json` to the selected formats and `stats` then
under-reports until a full `convert` rebuilds it. That was already true and silent; recommending
`--only` made it worth saying out loud. 729 tests.

## Feature 18: the conversation graph

`422ad17` built `src/email_to_disk/threads.py` and the `threads` command — the capability the
`Message-ID` / `In-Reply-To` / `References` capture had been sitting there for. Deterministic,
model-free, writes nothing; it joins `report` and `reverify` in the pure tier. It is documented in
full on its own page ([feature 18](../features/18-conversation-graph-from-threading-headers.md),
recorded as built in `9c3375b`) and is not repeated here. 754 tests.

The one number worth carrying forward into the next section: on the fixture mailbox it reconstructs
21 conversations from 24 messages, one of them a 4-message chain across two month folders with the
subject drifting `Vertragsverhandlung` → `Re:` → `AW:` → `Re: AW:`.

## The absence join, and a piece of dead code that was always true

`b197c17` is the piece this whole arc was building toward. `threads.py` answers *who replied to
whom*; `analysis.json` answers *what was said*; neither alone answers a question anyone asks. The
join is `src/email_to_disk/analysis/conversations.py`, exposed as
`threads --absence [--grade G] [--as-of DATE]`, and it is written up as
[feature 19](../features/19-absence-queries.md).

The mechanism is one line of the module's own reasoning: *"nothing answers it" is precisely "the
message has no children in the reply graph"* — a fact about headers, not an inference about intent,
which is what keeps this on the deterministic tier. The two refusals that make the output worth
reading are on feature 19's page: a finding may not rest on a record whose quote was never
confirmed (`--grade` defaults to `verified`; on the fixture that is **1 finding versus 41** at the
lowest grade, measured), and a gap in the archive is not silence (a thread whose later messages were
never exported is indistinguishable from one that went quiet, so the finding is marked uncertain and
counted separately, never dropped and never asserted). 777 tests.

**The second habit finding is here.** The message-level uncertainty reason — *"this message replies
to something outside the archive"* — was **dead code as first written**. `_uncertainty` checked the
thread-level condition first, and a dangling parent is *always* also a missing ancestor of its own
thread, because feature 18 groups by the identifiers a message *names* rather than by the edges that
resolved. So the more specific of two simultaneously-true statements could never be reached, and the
vaguer one always won. Nothing failed. The output was correct, just less informative than the code
claimed, and only a test written for the specific branch exposed it. Reordered
(`conversations.py:144-156`), with a test on each branch that fails without the ordering.

The general shape is one this log has hit before from a different angle: a condition that is
*implied* by another condition is unreachable behind it, and no amount of testing the *outcome*
finds that — only testing the *reason* does.

## The third habit finding: `cp` restored the source, not the bytecode

The discipline this project leans on hardest is the one in commit after commit above: *confirm the
new test fails against the pre-fix code, rather than merely passes against the new code.* Two of
the checks in this arc were performed by editing a source file, running the test, and restoring the
original with `cp`.

`cp` restores the file's contents but not its mtime relationship to `__pycache__`, and the stale
`.pyc` was reused by the subsequent `uv run`. The consequence is asymmetric, and the asymmetry is
what makes this recoverable rather than a wholesale invalidation:

- **Checks that reported a *failure* remain valid.** The test failed, which is direct evidence the
  edit took effect — a stale bytecode cache cannot produce a failure that the edited source
  explains.
- **Checks that reported a *pass* do not.** A pass is exactly what a stale `.pyc` would also
  produce, so the observation does not distinguish "the code is correct" from "the code that ran
  was not the code on disk."

Exactly one claim rested on observing a pass: the check that the uncertainty marking in
`conversations.py` was load-bearing. It reported that the test still passed with the marking
removed — which is what sent the investigation into *why*, and turned up the genuine dead-branch
bug recorded above. So the conclusion was right and the evidence for it was not. The other check
in that pair (the `--grade` filter) reported failures and was always sound. Both were re-run with
`__pycache__` cleared and both held; nothing in this arc's record changed as a result. It is recorded here anyway, plainly, because it is a lesson about the
method rather than a confession about a result: a verification procedure is itself something that
can be wrong, and this one was wrong in a direction that only ever produces false *confirmations*.
The Makefile already has a `clean` target that removes `__pycache__` trees
(`Makefile:46`); using `git checkout` or `git stash` rather than `cp` also avoids the problem, since
both update mtimes the way the import system expects.

## Re-analysing only what actually changed

The owner decided mid-run that PDF review comments were worth having after all — the annotations
in their corpus carry *statements*, not marginalia. That posed a question the pipeline could not
answer cheaply: `convert --force --only pdf` improves extraction on a handful of documents, and
the only ways to pick that up in the analysis were `summarize --force`, which re-runs the model
over the whole archive, or nothing.

`summarize --redo-changed-sources` (`201b11b`) re-analyses a message when one of its source files
is newer than the analysis built from it, and reuses the rest. It is the complement of
`--redo-before`: that one asks "was this made before an instant", which is right for resuming an
interrupted run; this asks "have the inputs moved since", which is right after an extractor change.

For that to be *selective*, `convert` had to stop rewriting sidecars whose text did not change. A
rewrite refreshes mtime and destroys the only cheap signal for "this message's inputs actually
changed", so a re-extraction producing byte-identical text now leaves the file alone. The two
halves together are what make the targeting surgical: only the PDFs that genuinely gained
annotation text get new mtimes, and only their messages cost inference.

Note the asymmetry with `--redo-before`, which deliberately refuses to use mtime. Both are correct.
mtime is untrustworthy for *analysis.json*, because reading a file of an older schema migrates and
rewrites it, so its mtime means "touched" rather than "analysed". It is trustworthy for a
*sidecar*, because the analysis stage only ever reads one.

**A bug that only an end-to-end probe could find.** `utc_timestamp` records whole seconds on
purpose, so an analysis made at `10.9s` is stored as `10.0s` — and a sidecar written at `10.1s`,
genuinely *earlier*, reads as newer. Every message whose extraction and analysis landed in the
same second was flagged, which made the flag equivalent to `--force`: the first probe re-analysed
2 of 2 messages instead of 1. A source must now be newer than the *end* of the recorded second.

Two details of that fix are worth keeping. The timestamp format was deliberately **not** made more
precise, even though that is the tidier repair: a `summarize` run was in flight against the
owner's real archive, and changing the artifact format mid-run would have left it mixed. And the
unit tests passed throughout — they exercised the predicate against hand-set timestamps, which is
exactly the case where the truncation does not bite. Only running the real two-message scenario
exposed it, which is the third time in this project's history that a green suite has coexisted
with a broken feature, after the `<meta>` regression and the production stall.


## One malformed annotation cost a whole document's comments

`cfad753`. Reported from the owner's own run, mid-arc:

```
⚠️ Could not read annotations from <file>.pdf: 'utf-16-le' codec can't decode
byte 0xa0 in position 36: truncated data
```

The message understates the damage by two orders of magnitude. pdfplumber's `page.annots` property
decodes every annotation value as UTF-8, then as UTF-16, and **raises when both fail** — so one
malformed string lost every annotation on that page, and the `try` wrapping the whole document lost
every annotation in the file. Reproduced with a crafted PDF carrying one damaged `/Contents` (a
UTF-16 payload with an odd trailing byte) and one intact one: **0 of 2 comments recovered**,
including the perfectly good one.

Annotations are now read from the raw dictionaries via `page.page_obj.annots` and decoded here —
UTF-16 by byte-order mark, PDFDocEncoding otherwise, always `errors="replace"`. A damaged comment
keeps its readable part (`Ein Hinweis�`) rather than being discarded, which is the same trade the
body-text decoding already makes and matters more here: a comment is usually one sentence, so
losing it loses the whole observation. Failure is confined at three levels now — a bad annotation
costs itself, a bad page costs its own annotations, and only an unopenable document costs all of
them.

Worth noting *why* this was worth fixing rather than tolerating. The owner had already decided to
skip PDF comments as not worth the re-OCR, then reversed that decision on the grounds that the
annotations in their corpus carry **statements** rather than marginalia. A failure mode that
silently drops every comment in a document is exactly wrong for that use. 791 tests.

## Conversion runs concurrently, and the measurement is the finding

`394c472`. `convert` gains `--workers N` (or `auto`), settings-backed as `extraction.workers`.
Threads rather than processes: the expensive part runs in Tesseract and Poppler as subprocesses, so
workers wait on those rather than needing settings and registries pickled across a process
boundary.

The numbers are the point, because this is not a blanket win. Same corpus each time:

| workload | 1 worker | 2 | 4 |
|---|---|---|---|
| 8 scanned PDFs (OCR path) | 27.1s | 17.7s | **14.7s** |
| 19 mixed attachments (text layer) | **8.3s** | 11.0s | 10.3s |

Concurrency is worth **1.8x on OCR** and **costs about 25% on text-layer work**. The split is the
GIL: OCR waits on subprocesses, while a text-layer extraction is MarkItDown running Python, where
extra threads only contend. So the default stays 1, `auto` is capped at 4, and the guidance is to
raise it for a scan-heavy archive and leave it alone otherwise. Reporting a speedup without the
second row would have been true and misleading.

Analysis is deliberately excluded, for a reason worth recording since the question will come back:
a local model serialises generation anyway, and a second concurrent slot needs its own KV cache,
which at `num_ctx: 32768` on a 16 GB machine buys swapping rather than throughput.

Two preconditions had to hold first. **OCR now rasterises one page at a time** — it previously asked
`convert_from_path` for the whole document, holding every page as a decoded bitmap at once, which
was already a memory risk on a long scan and which N workers would have multiplied. And **output is
one atomic write under a lock**: `print` emits text and newline separately, so two workers
interleaved *within* a line — `Converted: a.txt -> a.txt.md Converted: b.txt -> b.txt.md` with the
newlines trailing. Observed, not anticipated.

### The tests were wrong before the code was

The concurrency tests are the fourth habit finding in this arc, and the sharpest. The first
determinism tests **passed with result ordering deliberately broken**. Every attachment in the test
mailbox converted successfully, so a record attached to the wrong file was indistinguishable from a
record attached to the right one: the fingerprint took the filename from the read-back loop, and
every result carried the same status, extractor and error. Aggregate counts stayed correct
throughout the misalignment — which is the whole lesson, because counting is not checking.

The mailbox now alternates convertible attachments with broken symlinks, so an off-by-one in the
collection order shows up as a `converted` record on a file that cannot be read. That test fails
against completion-order collection, as it should.

It also found a bug that has nothing to do with concurrency: the driver rebuilt each history record
with `path.resolve()`, and resolving a broken symlink yields the missing *target*, so the failed
record named a file that exists nowhere — undoing [bug 11](../bugs/extraction.md)'s fix at the
record level while discovery's half of it still worked. 798 tests.


## A runaway, and the retry ladder that tripled it

The owner's archive run was moving at four messages an hour. Three findings came
out of the Ollama log, in increasing order of how much they cost.

**The output was unbounded.** `EXTRACTION_JSON_SCHEMA`'s arrays carried no
`maxItems`, so the compiled sampling grammar permitted an array to grow without
limit. Nothing stopped a model that had started repeating itself until
`num_predict` truncated the JSON — which discards the whole chunk, having spent
the entire token budget producing it. The log caught one call decoding the full
8192-token budget at 6.5 tokens/s: **22 minutes, for output that was thrown
away**, against a corpus average of 2.4 events per message measured over the
previous complete run.

**The fallback ladder then ran it twice more.** `generate_structured` has three
tiers for one failure: the server not understanding the `format` asked for. Each
tier re-runs the entire generation. A truncated response raised
`JSONDecodeError`, the ladder read that as "this server dislikes my schema", and
the same prompt ran again under a *looser* format — which constrains a runaway
less, not more. The log shows it exactly: task 296112 ran 22m10s, then task
304314 began with a byte-identical prompt (`f_sim = 1.000, 4839/4839`). One
chunk, three runaways, over an hour.

`_post` now surfaces `done_reason`, and a `"length"` stop raises
`ResponseTruncated` instead of climbing. The distinction is the whole fix:
malformed-but-complete output *may* be a format the server mishandled, and
another tier can fix it; truncated output cannot be, because the prompt and the
model are unchanged.

**And `llm.num_predict` in `config.json` was silently ignored.** `_config_layer`
never read it, so the value sat in the file doing nothing while the run used the
built-in default. This is the third instance in this arc of the same shape,
after `--only` and `--as-of`: something documented as configurable that quietly
was not.

It was found by perturbing every key in the generated config and checking which
ones survive the round trip. That check is worth more than the fix, because the
*existing* round-trip test could not have caught it: it compares a
defaults-derived document against the defaults, so a key that is written but
never parsed still round-trips perfectly. The new test writes a different legal
value for every key, and a table that must cover every generated key means the
next setting added cannot repeat this.

### What the numbers became

Bounds chosen against the measured speed, because at 6.5 tokens/s bounding
output *is* bounding wall clock — every 1000 tokens is about 2.5 minutes:

| | before | after |
|---|---|---|
| `num_predict` | 8192 (~21 min) | 4096 (~10 min) |
| events per extraction | unbounded | 25 (~8 min worst case) |
| generations per truncated chunk | 3 | 1 |

The bounds still sit ten times above the corpus average, so they cannot bite on
real output.

**Measured after the change: 6.4 tokens/s became 11.5–12.** More than bounding
alone predicts, and the log explains why. Decode slows as a sequence grows —
within the old 8192-token call, `tg` decayed from 7.53 to 6.54 as `n_decoded`
climbed toward a ~13,000-token total. Shorter generations keep the rate near the
top of that curve instead of sliding down it, and they produce smaller prompt-cache
entries, which on a 16 GB machine holding a 7 GB model matters on its own.


## What this arc did not do

[Bug 7](../bugs/export.md) — a `--full` re-export of a message with no `Date` header creating a
second folder for the same UID — is now the **only** open entry in the tracker, and nothing here
touched it. [Bug 29](../bugs/llm.md) remains partially fixed: `generate_structured` still hands back
an unchecked payload at the provider boundary even though the one real call site now raises and
counts it, so the silent-loss shape survives there.

On the feature side, the absence join is one question class out of several. Request→response
*pairing* ("did the reply actually answer the question") is
[feature 17](../features/17-query-and-navigation-ui.md)'s adjudicated tier and is untouched; so are
"says attached, nothing attached", contradiction and consistency, and the entity resolution that
would make "who went quiet" a question about a *person* rather than about a message. Nothing is
persisted — there is still no derived store ([feature 14](../features/14-scale-sqlite-state-and-sharding.md)
is unbuilt), so both `threads` and `--absence` are computed on demand from a local scan.

One rough edge shipped and was closed the same day: **`--as-of` did not reach the text
report.** `summarise_absence` computed the overdue count and `--json` carried it, but
`format_absence` never saw it, so `threads --absence --as-of DATE` printed exactly what
`threads --absence` printed. It was found by writing
[feature 19](../features/19-absence-queries.md)'s page against the fixture mailbox, not by a
test: the tests covered `overdue_obligations` directly *and* the CLI wiring around it, so both
halves worked and only the wire between them was missing. Fixed in `5398a5f`; the text report now
counts and marks the overdue findings. Worth keeping in the record as the same shape as the
`--only` bug at the top of this arc — a documented flag that silently did nothing, caught by
someone using it rather than by the suite.
