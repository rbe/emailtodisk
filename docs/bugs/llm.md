# Bugs — LLM provider layer

Findings scoped to the local LLM provider layer — the `llm/` package (`ollama.py`, `omlx.py`, `transport.py`, `chunking.py`, `openai_provider.py`, the local-only gate, retry policy, and structured-generation interface). Part of the bug tracker split described in
[`docs/bugs/README.md`](README.md) — see that index for the full status/severity summary
across all areas and for the cross-area "Recurring patterns", "Suspected but unproven",
and "Cleared" sections. Bug numbers are preserved from the original audits and are not
renumbered here; within a status/severity group they appear in numeric order.

**In this file:** Fixed: 13 · Closed by decision: 1 · **Total: 14**

---

## Fixed

### High

#### 94. `relate --remote` and `translate --remote` leave no record of where they ran

**Severity:** High · **Status:** Fixed ([wave 103](../waves/103-a-verdict-and-a-translation-did-not-say-where-they-were-made.md)) · **Location:** `src/email_to_disk/index/adjudicate.py` — `Verdict` (line 68), built in `adjudicate` (line ~364) and stored by `write_verdicts` (line 187); `src/email_to_disk/archive/translation_record.py` — `Provenance` (line 41), built in `analysis/translator.py` `write_translation` (line ~500); `src/email_to_disk/analysis/report.py` (line ~453), which counts only `analysis.inference_local` — found by the [2 November review](../AUDIT-2026-11-02.md#n8)

**Mechanism.** `create_provider` stamps every provider with `inference_provider`, `inference_host` and `inference_local` (`llm/factory.py:79-81`), and `summarize` copies them into each `analysis.json` (schema 6). The two other commands that take `--remote` drop them. A relation verdict stores `"model": v.model` and nothing about where the model ran; a translation's front matter is `Provenance(source_file, source_language, target_language, generated_at, generated_by)`. `report`'s Inference section reads `analysis.inference_local` only.

**Evidence.** A hermetic probe (no socket; `scripts/probe`) prints:

```
Verdict fields:    ['from_key', 'to_key', 'answers', 'reason', 'model', 'decided_at', 'prompt', 'from_kind', 'from_quote', 'to_kind', 'to_quote']
Provenance fields: ['source_file', 'source_language', 'target_language', 'generated_at', 'generated_by']
EmailAnalysis has: ['inference_provider', 'inference_host', 'inference_local']
relations.json row keys: ['answers', 'decided_at', 'from', 'from_kind', 'from_quote', 'model', 'prompt', 'reason', 'to', 'to_kind', 'to_quote']
```

So after `corpus relate --remote openai`, `relations.json` holds verdicts whose `from_quote` and `to_quote` were sent to a hosted model, and no field says so; after `corpus translate --remote openai`, a translated document left the machine whole and its front matter says only `generated_by: email-to-disk.translate`. The run's own banner says "Every analysis.json records inference_local=false for this run" (`llm/factory.py:95`), which is true and beside the point: neither command writes an `analysis.json`.

**Not a regression.** [Wave 50](../waves/50-correspondence-leaves-the-machine-only-when-this-run-asks.md) put `--remote` on `relate` and `translate`, and neither record has carried an inference field since. The clone's history starts at `b99abb5` (28 September), after wave 50; at that commit `adjudicate.py` mentions "inference" only in prose and `translation_record.py` not at all. [Feature 35](../features/35-remote-models-on-explicit-request.md)'s *What shipped* records "`report` already answered 'how many left the machine'" for analyses and says nothing of the other two.

**What it contradicts.** `CLAUDE.md`'s hard rule: "Every analysis records where it was computed (schema 6), so the archive can always answer which of its contents left the machine." [Feature 35](../features/35-remote-models-on-explicit-request.md): "local by default, and the archive records every exception". `README.md`: "Every `analysis.json` records where it was computed, so `report` can answer which of the archive left the machine."

**Decided** (owner, 8 November 2026): **record it**, rather than narrowing the rule's wording.

**Fix, as options.**

- **Stamp both records from the provider**, as `summarize` does: `inference_provider`, `inference_host` and `inference_local` on `Verdict` (and its `relations.json` row) and on `Provenance` (and its front matter). Missing on an older row or file means *unrecorded*, as schema 6 treats an older analysis — never `true`. Then `report` counts verdicts and translations computed off-machine beside analyses. This is the decided direction.
- Whether `relations.json`'s `FILE_VERSION` moves: a reader that ignores unknown keys does not need it; one that validates keys does. `read_verdicts` reads by key (`row.get("model")`), so adding fields is compatible.
- Must not change: a decided pair is never re-asked, so an existing verdict keeps its decision and simply reads as unrecorded; the translation's `generated_by` marker, which `parse_front_matter` requires before it treats a file as the translator's own output rather than a user's.

**Acceptance check.** Two tests with a stubbed remote provider (`inference_local=False`, no socket): one runs `adjudicate` and asserts the written `relations.json` row carries `"inference_local": false` and the provider name; one runs `write_translation` and asserts `read_provenance` returns `inference_local is False`. Then `report` over a fixture holding one remote verdict prints it as off-machine. `make test` stays green.

**Pages to update when it is fixed.** This entry and the counts in [`README.md`](README.md); a wave; [feature 35](../features/35-remote-models-on-explicit-request.md)'s *What shipped*; the `relations.json` and translation rows of [`artifacts.md`](../artifacts.md); `README.md`'s sentence about `report`; and finding N8 on the [2 November review](../AUDIT-2026-11-02.md)'s status banner.

**Guardrail.** Do not run `relate`, `translate` or anything with `--remote` to reproduce this; the probe above and stubbed providers are enough. Never point anything at a real mailbox.

**Fixed.** The first option, as decided. `Verdict` carries `inference_provider`, `inference_host` and `inference_local`, copied from the provider `adjudicate` was given, and every `relations.json` row writes them; a row from before reads as unrecorded (`null`), and only a real boolean counts. A translation's front matter gains `inference_provider:`, `inference_host:` and `inference_local: true|false` lines, written only when known, so `generated_by` still comes first and an older file reads as unrecorded. `report`'s Inference section adds a line each for relation verdicts and translations (local, unrecorded, and `OFF THIS MACHINE ⚠️` when any), and `--json` carries them under `provenance.inference.verdicts` and `.translations`. `FILE_VERSION` did not move: `read_verdicts` reads by key. Pinned by `tests/test_remote_provenance_records.py`. The owner's 100 existing verdicts keep their decisions and count as unrecorded.

### Medium

#### 49. `enable_thinking` merges two facts into one event, and the amount lands on the wrong record

**Resolved by the owner's run of 2026-08-18, and it is worse than this entry recorded.** The entry
treats `enable_thinking` as a recall trade — better on one message, worse on another. On a real
423-message archive it is not a trade at all, because of a fact recorded a few lines away in
`omlx.py` and never joined to this entry: **on this backend deliberation defeats xgrammar**, so
`response_format` is accepted and silently not applied. With thinking on, the run had no
constrained decoding whatever, and the top-level shape was unconstrained along with everything
else.

Three failures in the first 41 messages, all of it downstream of that:

- **two** responses were a bare JSON array - the participants list, finished and ended as if it
  were the whole answer. Valid JSON, wrong shape, nothing extracted. Structurally impossible under
  a grammar.
- **one** response spent the entire 8192-token budget without completing its JSON.
- each of the three cost 450-570s, so roughly 25 of the run's first 64 minutes bought nothing.

The remedy is `llm.enable_thinking: false`, which this entry already pointed at for a smaller
reason. Two things were changed alongside it rather than left for the next reader to rediscover:
`budget` now reports the constraint **in force** rather than the provider class's declared
capability - it had printed "constrained decoding: grammar" throughout a run that had none - and
schema 7's participant quote was flattened, since an array of nested objects is exactly what an
unconstrained model mistook for a whole document.

**Severity:** High · **Status:** Fixed · **Location:** `src/email_to_disk/settings.py` (`LLMSettings.enable_thinking`), `src/email_to_disk/llm/omlx.py`, `src/email_to_disk/llm/budget.py` — measured on the `forwarded_message` fact fixture and on the owner's 423-message run

Deliberation was enabled because it was measured to *raise* recall: [bug 42](analysis.md) records
1 event against 3 on one message with the grammar held constant. On another message it does the
opposite. Same model (Qwen3.5-9B-4bit via oMLX), same schema, temperature 0, one variable changed:

```
enable_thinking=True   28.8s  events=1  kinds=['appointment']            amounts=[1840.0]
enable_thinking=False  39.7s  events=2  kinds=['appointment', 'payment'] amounts=[1840.0, 1840.0]
```

The fixture text is two facts in one paragraph — "der Ortstermin ... findet am 11.03.2024 ... statt.
Die Gutachtenkosten betragen 1.840,00 EUR." With deliberation on, the model returns **one** event:
the appointment, carrying the payment's amount.

**Nothing is lost from the JSON, which is what makes this easy to miss.** `1840.0` is present
either way, so a check on amounts passes. What is wrong is which record carries it: the timeline
gets an appointment with a price instead of an appointment and a payment, and `report`'s payment
statistics never see it. Only a check on `kind` catches this, which is why the fact corpus asserts
kinds rather than field values alone.

**Why it matters beyond the fixture.** The setting is on for the next full run, and the assumption
behind that decision — "deliberation raises recall" — is now known to be message-dependent rather
than general. Two messages, two directions. Neither measurement is wrong; the generalisation was.

**Not caused by the vocabulary work.** It reproduces identically before and after
[bugs 39 and 42](analysis.md)'s fix, and a rule 4 clarification aimed at it ("two facts in one
sentence are two events") was measured, moved nothing, and was reverted rather than kept on
plausibility.

**Fix (unattempted):** unknown. The honest options are to measure the setting across a real sample
rather than two messages before trusting either direction, or to treat the merge as a rendering
problem and split an event that carries an amount but is not a `payment`. The first is the one
this tracker's own history argues for — [bug 39](analysis.md) is an entry about a 40-message
sample that was never justified.

### Critical

#### 21. An unclosed code fence or a large Markdown table bypassed chunking entirely; the prompt exceeded `num_ctx`

**Severity:** Critical (was) · **Status:** Fixed, verified in current source

Atomic blocks (fenced code, tables) used to be appended whole under an "integrity wins over strict budget" rule and never split afterward, even though `_split_oversized_block` already had a line-by-line branch for exactly this case — the caller's `is_atomic` short-circuit made it dead code.

Current source (`llm/chunking.py:158`, `_segments_within_budget`) drops that short-circuit: an oversized block is unconditionally passed to `_split_oversized_block` (`:122`), and `_enforce_budget` (`:177`) is now a hard post-condition applied to every chunk `split_text` (`:218`) returns.

```
unterminated fence:  input=31,777 chars, budget=2,000 -> 20 chunks, max chunk = 1,657 chars
large table:          input=20,215 chars, budget=2,000 -> 12 chunks, max chunk = 2,000 chars
```

No chunk exceeds budget in either case (previously the fence case produced a single 31,741-char chunk — 15.9x budget). Note `split_text`'s signature changed since the original audit: `split_text(text, budget_tokens, overlap_tokens=0, *, chars_per_token=...)`. Probe: `probe-analysis/p5_chunking.py`, `p6_e2e.py`, `p6b_table.py` (adapted).

#### 40. A thinking model spends the whole `num_predict` budget reasoning and returns zero characters

**Severity:** Critical (was) · **Status:** Fixed · **Location:** `src/email_to_disk/llm/ollama.py` (`_call`, `_refuse_if_truncated`)

Found on qwen3.5:9b, and it stops the summarize stage dead rather than degrading it. Ollama's
per-model parser splits a thinking model's output into two fields: chain-of-thought goes to
`thinking`, the answer to `response`. `_post` reads `response` and nothing else. qwen3.5 thinks by
default, so a call could burn all 4096 tokens deliberating and hand back an empty string:

```
❌ Error processing 2021-06-23_1658_Umgang_31: Ollama stopped at the num_predict limit
   (4096 tokens) with 0 characters of partial JSON
```

The "0 characters" is the tell, and it distinguishes this from the runaway that
[the truncation guard](../waves/README.md) was built for. A runaway produces thousands of
characters of repeating JSON; this produces none, because the answer never started.

[wave 62](../waves/62-the-cap-named-a-count-not-the-text.md) prints the thinking
channel's length (and a bounded copy when it is non-empty) on the same error, so
the same split on oMLX's `reasoning_content` is visible without a second run.
[Wave 64](../waves/64-the-unread-keys-had-no-length.md) adds every *other* key's
length and every token-count the server sent, so a name we do not copy cannot
hide the missing tokens.

Probed directly against the running server (`probe.py`, `probe2.py`, synthetic prompts), which
found **two** mechanisms behind the same empty `response`, not one:

```
with format (grammar), think unset : eval_count=40   response=0 chars   thinking=78 chars (the JSON)
with format (grammar), think=false : eval_count=40   response=78 chars  thinking=0 chars
no format,             think unset : eval_count=300  response=0 chars   thinking=1196 chars, done='length'
```

The first pair is a *labelling* fault: identical 40 tokens, identical content, but with the
grammar in force the model never emits the token that closes a thinking block, so Ollama's
qwen3.5 parser files the whole answer under `thinking` and `response` comes back empty. Nothing
was wasted — it was posted to a field we do not read.

The third line is the expensive one, and it is the free-form tier of the fallback ladder: with no
grammar the model genuinely deliberates, 1196 characters of "Thinking Process" for a question
that asked for one word, hitting the token cap before reaching an answer. That is the 4096-token,
zero-character failure above.

So tier 1 failed silently on a mislabelled field, and the ladder then climbed into the one tier
where the model was free to think until the budget ran out.

The cost was worse than one wasted call. In the server log, one message showed three generations
against a byte-identical 951-token prompt (`f_sim = 1.000`, `lcp = 951` — the whole prompt matched
the cache, so it was the same message, not the next one): 1706 tokens, then 227, then a third still
climbing past 3625. That is the fallback ladder, climbed for a cause no tier can fix — the same
mistake the truncation guard closed, arriving through a different door. Roughly seven minutes for
one short email, ending in a failure.

Fixed by sending `"think": false` on every request. A model with no thinking mode answers 400; the
handler recognises that body, drops the field for the rest of the session, and retries in place.
That check runs **before** the schema-400 branch, because otherwise a rejected `think` reads as a
rejected schema and sends the whole ladder after a problem that does not exist —
`test_rejected_think_does_not_read_as_a_rejected_schema` guards the ordering, as
`test_read_phase_timeout_is_not_retried` guards the `TimeoutError`/`OSError` ordering above it.

`_refuse_if_truncated` now branches on length: an empty response names thinking as the cause
instead of advising a lower `num_predict`, which would have been exactly the wrong move. Its
message also carried a literal `\n` — an escaped backslash in a non-raw f-string — visible in the
error above.

Two lessons, both about the same blind spot: we read one field of the response and assumed it held
everything, and the ladder was silent, so three generations per message left no trace in our own
output. `generate_structured` now prints why it climbs.

### High

#### 29. `generate_structured` can return a non-dict, and the chunk's records vanish without an error or a counter

**Severity:** High (was) · **Status:** Fixed, verified by test · **Location (was):** `src/email_to_disk/analysis/analyzers/structured.py` (`parse_extraction`) · **Location (was):** `src/email_to_disk/llm/ollama.py` (`_parsed_or_refuse`, `_lenient_json_parse`), `src/email_to_disk/llm/omlx.py` (`_parsed_or_refuse`) — not `openai_provider.py`, see below

Originally: all three tiers of the JSON-parsing fallback chain returned `json.loads(...)` unchecked, though the type signature promises `dict`. A top-level array, string, number, or `null` passed through silently; `parse_extraction` used to do `payload if isinstance(payload, dict) else {}`, so the chunk contributed nothing — no exception, warning, or counter.

**What's fixed:** `parse_extraction` now does `if not isinstance(payload, dict): raise TypeError(...)` instead of swallowing the mismatch. This propagates up through `map_reduce`/`extract` (uncaught there) to `analysis/pipeline.py`'s `_analyze_one`, which has a broad `except Exception` and counts the chunk in `failed` rather than losing it silently.

```
generate_structured returns a list -> parse_extraction -> RAISED TypeError: Model returned a
  JSON list for a.md, expected an object with the extraction keys.
same for a bare string / number / null -> all four now raise instead of returning {}
```

**Callers, enumerated ([wave 37](../waves/37-the-backends-differed-in-more-places-than-the-table.md)):**
the 22 August audit asked whether any still swallow a bad payload into `{}`. None do.
`analyzers/structured.py` raises; `index/adjudicate.py` counts `failed` and continues so a
provider error cannot lose the decided pairs; `OpenAIProvider.generate_structured` raises
`NotImplementedError`. `parse_object` is the boundary.

**Fix:** have `generate_structured` itself raise (or unwrap a single-element array) when the
parsed payload isn't a dict, so the contract holds at the boundary and not just at today's one
caller. Probe: `probe-analysis/p9_llm.py`.

---

**Closed (2026-08-18).** `parse_object` in `llm/base.py` is now the single place that turns a
response into the object `generate_structured`'s annotation promises, and all three parse sites
call it: `OllamaProvider._parsed_or_refuse`, the free-form tier's `_lenient_json_parse`, and
`OMLXProvider._parsed_or_refuse` — which did not exist when this entry was written and arrived
carrying the same gap.

**It raises `TypeError`, not `JSONDecodeError`, and the difference is behaviour rather than
taste.** A decode error means the server did not honour the format it was asked for, which is the
one failure the three-tier ladder exists to retry under a looser one. Well-formed JSON of the
wrong shape is not that: the format *was* honoured and the model answered the wrong shape, so
retrying under a looser format makes the wrong shape likelier rather than less. That is the same
argument [entry 31](#) settled for `ResponseTruncated`, which is why the ladder does not climb
here either. The `TypeError` reaches `_analyze_one`'s broad handler and the chunk is counted in
`failed` — the outcome `parse_extraction` already produced, now guaranteed one layer lower.

**One claim in this entry was wrong and is corrected rather than quietly dropped.** It named
`openai_provider.py` as having "the same interface, same gap". It does not: its
`generate_structured` raises `NotImplementedError`, so there is no parse to get wrong. The entry
was written from the interface rather than from the file.

Verified by six tests: an object passes through; a list, a string, a number, `null` and `true` are
each refused; the refusal is a `TypeError` while malformed text still raises `JSONDecodeError`;
the message names the backend and shows what came back, truncated.


#### 43. The truncation guard discarded complete answers

**Severity:** High (was) · **Status:** Fixed · **Location:** `src/email_to_disk/llm/ollama.py`, `omlx.py` (`_parsed_or_refuse`)

A message failed after 2257 seconds with "8192 tokens ... 1277 characters of partial JSON". Those
numbers do not describe truncated JSON: 1277 characters from 8192 tokens is 6.4 tokens per
character, against the ~0.3 that JSON costs. The model closed its object and then padded to the
cap, and `_post` strips that padding — so the text was **complete and parseable**, and the guard
threw it away because `eval_count` said the budget had run out.

The guard exists to stop the fallback ladder being climbed for a reason no retry can fix. Ordering
it before the parse made it discard a finished answer instead, at 37 minutes a time, on precisely
the long messages that are most expensive to redo. `_parsed_or_refuse` now parses first; only when
that fails does truncation decide between refusing and climbing. The three cases that mattered
before are unchanged and each has a test.

Introduced by the fix for [bug 40](#), which is the point worth carrying: a guard added against one
failure became a new way to lose work, and the arithmetic in its own error message was what
revealed it.

### High

#### 41. Sampling penalties were inherited from the model's Modelfile, not set by us

**Severity:** High (was) · **Status:** Fixed · **Location:** `src/email_to_disk/llm/ollama.py` (`_call`)

`options` carried `num_ctx`, `temperature`, `top_p`, `top_k`, `num_predict` and `seed`. Anything
omitted is filled in by Ollama from the model's own Modelfile, so the sampler that actually ran was
partly ours and partly the model author's. On qwen3.5:9b the server log shows what we inherited:

```
repeat_last_n = 64, repeat_penalty = 1.100, frequency_penalty = 0.000, presence_penalty = 1.500
top_k = 0, top_p = 1.000, min_p = 0.000, ... temp = 0.000
```

`temp` and `top_p` are ours. `presence_penalty = 1.5` is not, and it is a large flat penalty on
every token already used anywhere in the generation. Those settings are tuned for chat prose, where
repeating yourself is a flaw. We ask for grammar-constrained JSON, where repetition *is* the
format: every record repeats the same keys, and the closing braces are the most-repeated tokens in
the document. Penalising them pushes probability away from the structure the grammar demands, and
away from terminating.

Now pinned at neutral (`repeat_penalty` 1.0, `presence_penalty` 0.0, `frequency_penalty` 0.0) and
always sent, so a future model's defaults cannot leak in either.
`test_repetition_penalties_are_pinned_not_inherited` guards it.

**The effect on output is unmeasured.** The mechanism is clear and the fix is right on principle —
sampling belongs to the provider — but no before/after run has been done, so this must not be
credited with any share of [bug 39](analysis.md)'s over-extraction until one has. It is a plausible
contributor and nothing more.

#### 58. A loopback POST still left through `HTTP_PROXY`, and a 302 could leave the machine

**Severity:** High · **Status:** Fixed · **Location:** `src/email_to_disk/llm/transport.py` (`urlopen`, `_SameHostOrLoopbackRedirectHandler`)

`is_loopback_host` answers whether a *name* is loopback. The providers then called
`urllib.request.urlopen`, whose default opener honours `HTTP_PROXY` / `http_proxy` and follows a
302. A factory that had allowed `http://127.0.0.1:11434` would POST the prompt — the mail — to the
proxy, intact. The same opener following a redirect off-machine is a hop the gate did not name
(POST becomes GET and the body is dropped, but the hop still happened).

The 22 August audit listed proxy env vars and redirects as the re-attack that was not run
([§7.4](../AUDIT-2026-08-22.md#74-not-audited--treat-as-unknown-not-clean)). The "31 crafted
bypass attempts, all blocked" line in this directory's README was the hostname check.

Fixed by a private opener: `ProxyHandler({})` replaces the env-proxy handler (an empty map is not
registered, which is the point — no proxy hop), and `_SameHostOrLoopbackRedirectHandler` refuses a
target that is neither loopback nor the same host the request already named. Ollama and oMLX call
`transport.urlopen`. No `install_opener`.

`OLLAMA_HOST` is not a setting; `EMAIL_TO_DISK_LLM_HOST` still is, and is still gated. `openai` is
selectable from `config.json` and still refused without `allow_remote_providers`. Host forms the
audit named fail closed (decimal/octal/hex/short IPv4, `0.0.0.0`, trailing dot, punycode, DNS names
never resolved).

Verified by `tests/test_local_only_gate.py`: a loopback POST with `HTTP_PROXY` pointing at a closed
port still delivers the body to a local server; a 302 to `example.invalid` raises `HTTPError`
matching `refusing redirect`; a default `build_opener()` under the same env would have routed
`http` through that proxy. [Wave 36](../waves/36-the-gate-checked-the-name-not-the-hop.md).

### Medium

#### 59. A non-zero `top_k` was a second, silent configuration on oMLX

**Severity:** Medium · **Status:** Fixed · **Location:** `src/email_to_disk/llm/omlx.py` (`unsupported_settings`)

`llm.top_k` is a real setting. Ollama sends it. The OpenAI chat-completions protocol has no such
field, so `OMLXProvider._call` never put it on the payload. Default `0` is "no cutoff" on Ollama,
so a quiet default was the same on both. A non-zero value was a knob only one backend turned, and
`unsupported_settings` did not say so — the failure class [feature 25](../features/25-provider-capabilities-and-inference-provenance.md)
exists to stop: a setting that silently does nothing, selected by a provider the user did change.

`OMLXProvider.unsupported_settings` now reports a non-zero `top_k`. `budget` and `summarize`
already print that list. Default `0` stays quiet. The payload still has no `top_k` field — the
protocol has none to send. [Wave 37](../waves/37-the-backends-differed-in-more-places-than-the-table.md).

#### 89. `budget` answered every failed probe with "is the server reachable?"

**Severity:** Medium · **Status:** Fixed · **Location:** `src/email_to_disk/llm/budget.py` (`measure_throughput`, `report_budget`)

`measure_throughput` returned `None` for four different failures, and `report_budget` printed
one guess for all of them: the health check refused, the probe call raised, no measurable time
passed, or no tokens came back. The health check had already written the answer the operator
needed, and the probe dropped it. On oMLX that answer is "Model 'X' is not served by H.
Available: …". The match there is exact, so a model name that differs only in case fails. On
Ollama the answer is "Model 'X' not found … run 'ollama pull X'".

Reported as "`budget --model X` never measures, the same model in `config.json` does". Both
routes resolve the same `LLMSettings` and send the same requests to a fake oMLX server and a fake
Ollama server, so the difference was not in how `--model` is read. What made it undiagnosable was
the dropped reason.

The probe now returns `Unmeasured(reason)` in the provider's own words. That is falsy, so every
caller that asked "did it measure?" reads the same answer. The report prints the reason under
"could not be measured:", and its first line names the host it asked as well as the provider and
model. Pinned by `test_a_model_the_server_does_not_serve_is_named_not_guessed` and
`test_a_probe_call_that_fails_after_the_health_check_says_so`.

### Low

#### 15. `is_loopback_host` raises `ValueError` instead of returning `False`

**Severity:** Low (was) · **Status:** Fixed, verified in current source

The `try/except ValueError` covered `ipaddress.ip_address` but not the `urlparse` call above it, so
a malformed bracketed host made `urlsplit` raise and that escaped the privacy gate's careful error
message as a raw `urllib` traceback — from the one component whose entire job is to answer a yes/no
question and explain itself when the answer is no.

Current source (`llm/transport.py`, `is_loopback_host`) opens the `try` before the `urlparse` call
rather than after it, so both failure modes return the same answer. The comment on that `try`
records the safety argument: unparseable is not loopback, so the gate still fails closed. Verified
by calling `is_loopback_host` directly:

```
'http://[::1'            -> False   (was: RAISED ValueError: Invalid IPv6 URL)
'http://[::1]:11434'     -> True    (a genuine bracketed loopback is unaffected)
'http://localhost:11434' -> True
'http://example.com'     -> False
```

Probe: `probe-analysis/p9_llm.py`.

#### 35. No sampling parameters were sent to Ollama, so `temperature=1` applied to a verbatim-quote transcription task

**Severity:** Low (was) · **Status:** Fixed, verified in current source

`generate_structured`/`generate` sent no `options` to Ollama, so the model's own defaults (`temperature=1, top_k=64, top_p=0.95`) governed a task whose entire value proposition is exact, checkable transcription of quotes from source text.

Current source (`llm/ollama.py`) sends `temperature=0.0, top_p=1.0, top_k=0, seed=0` by default, configurable via `LLMSettings`. The same `options` dict now also carries `num_predict`
and the repetition penalties — see entry 31 below, which is where the reason for the cap lives.

#### 60. Ollama re-probed a rejected JSON schema on every chunk

**Severity:** Low · **Status:** Fixed · **Location:** `src/email_to_disk/llm/ollama.py` (`_send_schema`)

oMLX remembers `_send_schema = False` for the session after a 400 that means "this server has no
`json_schema`". Ollama did not: every `generate_structured` started at tier 1, paid for a 400, and
fell back. On a modern Ollama that accepts a schema this never fires. On an older one it was one
wasted request per chunk, which is why the oMLX comment exists.

Ollama now drops the schema tier for the rest of the session the same way. A `JSONDecodeError` on
tier 1 still climbs — that is "grammar not applied", not "server cannot take a schema", and must
not be remembered. [Wave 37](../waves/37-the-backends-differed-in-more-places-than-the-table.md).

## Closed — by decision

A third distinct status, and the distinction is the entry. **Fixed** means the reported behaviour
changed for the better. **[Closed, not observed](analysis.md)** means nothing changed and a
measurement refuted the risk. **Closed by decision** means the entry's recommended fix *was*
implemented, was measured in production, made things worse, and was deliberately withdrawn. The
mechanism the entry describes is still exactly what the code does — and is now the intended
behaviour rather than an oversight, which is why leaving the entry Open would be actively
misleading: a future reader would implement the advice again.

### Medium

#### 31. Read-phase timeouts and connection resets are not retried and escape as bare exceptions

**Severity:** Medium · **Status:** Closed by decision · **Location:** `src/email_to_disk/llm/ollama.py:232-242` (the `TimeoutError` clause, deliberately not retried), `:243-257` (the `OSError` clause, still retried)

**As filed.** `_call` caught `HTTPError`/`URLError` only. `urllib` wraps connect-phase `OSError`s
in `URLError`, but an error raised while reading the response body is not wrapped — it propagated
as a bare `TimeoutError` or `ConnectionResetError` after exactly one attempt. The entry's
recommendation was to add `except (TimeoutError, OSError)` to the retry ladder.

**What happened when that was done.** The clause was added in commit `75ef5fb`, exactly as
recommended, and it turned a single slow generation into `max_retries + 1` full timeouts of
wall-clock silence. At the settings in `config.json` — `timeout: 1800`, `max_retries: 3` — that is
4 × 1800s = **two hours spent on one message**, with no output, four times over the same work. It
is how a real 434-message run appeared to hang at message 166 of 434. Commit `a6ce709` split the
clause back apart:

- A `TimeoutError` now **raises immediately** (`:232-242`), with a message naming the three levers
  that actually apply: `raise llm.timeout, lower llm.num_ctx, or lower llm.num_predict`.
- A `ConnectionResetError` or other read-phase `OSError` **is still retried** (`:243-257`) — that
  half of the entry's recommendation stands, because a reset mid-body genuinely is transient.

`TimeoutError` is a subclass of `OSError`, so the two clauses are separated purely by their order:
the narrower one at `:232` must precede the broader one at `:243`, and moving them would silently
restore the two-hour behaviour.

**The reasoning to keep, because the entry got it wrong from a sound-looking premise.** The entry
argued from general network-retry principles — a timeout is transient, transient failures are
retried — which is correct against a remote API where the timeout usually means congestion
somewhere between two machines. It does not hold here. A timeout against a *local* model is not a
network fault at all: the same prompt, the same weights and the same machine will take the same
time again, so retrying multiplies the cost of a failure instead of recovering from it. This is a
consequence of the project's local-only architecture that reasoning from remote-API habits misses,
and it is the second time that architecture has inverted a piece of conventional advice (see the
local-only gate's refusal to do DNS resolution).

**The other half of the same production incident, and the reason the timeout was reached at all.**
No `num_predict` was ever sent, so generation was unbounded. Constrained decoding bounds the
*shape* of the output, not its length — a JSON schema whose arrays carry no upper bound lets a
repeating model emit records until something else stops it, and the only thing that stopped it was
the timeout. `num_predict` now defaults to 8192 (`ollama.py:102`, `settings.py:187`), is sent
whenever non-zero (`ollama.py:193-194`), and `0` still means uncapped for anyone who wants the old
behaviour. The two defects compounded: unbounded generation produced the slow message, and the
retry then multiplied it by four.

**What this entry no longer recommends.** Do not add `except (TimeoutError, OSError)` to the retry
ladder. If timeouts are frequent, the levers are `llm.num_predict`, `llm.num_ctx` and
`llm.timeout`, in that order.
