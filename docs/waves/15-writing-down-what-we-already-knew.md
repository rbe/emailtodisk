# Writing down what we already knew

Fifteen commits, and almost all of them do the same thing: take a fact the pipeline **already had at the moment it mattered** and write it down, instead of leaving a later reader to reconstruct it from names, mtimes and file contents. Part of the development log split described in [`docs/waves/README.md`](README.md); see that index for the full timeline.

---

## The shape of almost everything here

[Wave 14](14-the-instrument-was-wrong.md) ended on a finding no run could have produced: a
staleness check blind to the JSON schema, answering "nothing to redo" to the wrong question. This
episode is what that finding generalises to.

| the question asked afterwards | what answered it before | what answers it now |
|---|---|---|
| which question was this analysis given? | the prompt prose alone | `prompt_id`, prose **and** schema ([bug 46](../bugs/analysis.md)) |
| where was this fact computed? | nothing | `inference_local` / `inference_host`, schema 6 |
| is this folder the message I already have? | the UID, and the folder name it produced | a recorded identity ([feature 5](../features/05-content-addressed-message-identity.md)) |
| did this message's text survive export? | nothing | `body_outcome` ([feature 4](../features/04-extraction-coverage-reporting.md)) |
| why does this `.md` file exist? | its filename | `.sidecars.json` ([feature 2](../features/02-sidecar-provenance-tracking.md)) |
| did OCR produce this text? | scanning the sidecar for markers | the extractor's own `used_ocr`, recorded |
| how fast is this machine? | an unwired constant, timed cold | a measured probe that names the power state |

Seven questions, each of which the pipeline could answer perfectly at the instant it acted, and
none of which anything wrote down. The reconstructions were not merely inconvenient: three of them
were **wrong** in ways that had already cost bugs, and one of them silently answered the wrong
question for the entire life of the feature.

## The one that could not be found by running anything

`prompt_hash` covered the rendered prompt and not `EXTRACTION_JSON_SCHEMA`, so a schema edit that
did not touch the kind vocabulary — a new field, a changed `maxItems`, a loosened `required` —
left every stored hash identical and `--redo-changed-prompt` offered nothing.
[Bug 46](../bugs/analysis.md).

The symptom of a staleness axis that cannot see a change is **a re-run that silently does not
happen**, which no test observes and no run reports. It was found by reading
[feature 7](../features/07-externalise-prompts-and-templates.md)'s specification against the code
it produced: the page had decided the fingerprint should cover "the template, the variable names,
and the JSON schema", and what shipped covered two of the three. The lesson is cheap and
repeatable — a proposal page is worth auditing against its implementation, because the divergence
that matters is the one nobody wrote a test for.

The fix folds both halves *inside* `prompt_id` rather than at its three call sites, since a
forgotten ingredient is precisely what this was. A one-off
[`scripts/restamp_prompt_hash.py`](../../scripts/restamp_prompt_hash.py) then translated the
existing archive's prose-only digests, so the correction cost no inference.

## An instrument for prompts, because five rounds of squinting was the alternative

Fixing [bugs 39 and 42](../bugs/analysis.md) took five measured iterations, and the reason is that
the tests report **pass/fail** while the question is about **distribution**. Three of the five
attempts failed the same way: they stated the tie-break in the kind that should *lose*. What worked
was stating it in the kind that should **win** — "a request stays a request when it names a date" —
which is where `payment`'s earlier fix had already put it. The last piece was not the vocabulary at
all: the request had become an *action item*, and "record distinct facts once" was reading as
permission to skip the event. Rule 5 now says an action item is recorded **in addition to** the
event, never instead of it.

[`scripts/bench_prompt.py`](../../scripts/bench_prompt.py) exists so the next one costs less. It
runs the fact corpus ([feature 23](../features/23-fixtures-covering-every-fact.md)), reports the
distribution rather than a verdict, and — the part that is not a nicety — **stamps every record
with the prompt id, the schema id and the eight settings that move a result**. Two records under an
identical stamp that disagree are reporting nondeterminism, and it says so instead of letting the
difference read as an effect. Wave 14 lost a day to a `temperature: 0.1` nobody noticed; this is
the instrument that makes that finding automatic.

It earned itself immediately. Two runs an hour apart, at `temperature 0.0, seed 0`, came back
**byte-identical across all seven groups** — which is what licenses reading any later difference as
a real effect rather than noise.

## Three instruments corrected, one of them by the owner

`budget` was unusable and said so confidently. `PROBE_TOKENS` was never wired into the request, so
the probe generated whatever it liked; the throughput numerator counted the wrong tokens; and the
first call to a cold model was timed as decoding, charging weight-loading to tokens per second.
Then the owner said the machine was in energy-save mode — after two rounds of blaming contention
and thermals — so `budget` now **names the power state before it reports a number**.

That is the wave 14 pattern again, with a twist worth recording: the instrument was wrong three
times over, and the fourth reading was still misleading for a reason no code could see. A
measurement that does not say what state the machine was in is not a measurement.

## Records that make an archive answer for itself

Four features landed, and they share a shape: a fact recorded at write time, plus a *derivation*
for the archive that already exists, plus an explicit rule about which of the two wins.

**[Feature 5](../features/05-content-addressed-message-identity.md), message identity.** Folder
names stay as they are; identity goes into metadata and an index that export consults before it
derives a name. Two signals, because a `Message-ID` is trivially forgeable and some mailers reuse
it. The near-miss is the part worth carrying: the fallback digest first hashed the **body alone**,
and the export tests failed instantly because several fixtures share one. That is not a fixture
artefact — "Danke", "OK", and an identical notification under two subjects are whole messages in a
real archive. The two failure directions are not symmetric: under-merging costs a duplicate
`dedupe` can find later, **over-merging destroys a message silently**. The fallback now digests
subject, date header, sender and body, using the date *as sent*, never a synthesised one.

**Schema 6, inference provenance** ([feature 25](../features/25-provider-capabilities-and-inference-provenance.md)).
`analysis.json` recorded `model` and `prompt_hash` but not *where* the inference happened, so the
question "which of my correspondence left this machine" had no answer on disk. It is stamped by
`create_provider` — the gate's own verdict at construction — rather than recomputed from settings,
because configuration changes and an artifact does not. **Unknown is a third state, never False:**
folding "written before schema 6" into "local" would let an archive claim a guarantee it has no
evidence for.

**[Feature 4](../features/04-extraction-coverage-reporting.md)(a), what the export recovered.** Its
page worried that a zero-body count would be ignored as noise, and it was right, so the answer is
to **classify rather than count**. Four outcomes have a legitimate non-zero count in real mail; one
— an HTML body that produced no text — has a floor of zero and is therefore the only one stated as
a fault. That is the shape of the `<meta>` regression and of [bug 18](../bugs/export.md), both
found by accident. `report` derives the same verdict from the files already on disk, so the
existing archive became auditable without re-exporting anything, and it carries a count nothing was
keeping: messages with **no analysable text at all**, which `load_email_context` drops and every
later stage then passes over without a word.

**[Feature 2](../features/02-sidecar-provenance-tracking.md), why a `.md` file exists.** Both
options the page proposed turned out to be wrong here, for reasons that are properties of this
pipeline rather than preferences: a sidecar's bytes **are the model's input**, so front matter
would sit in front of every quote verification checks against; and a sidecar's mtime is the whole
signal behind `--redo-changed-sources`, so rewriting every sidecar to add a header would announce
that the entire corpus needs re-analysing. `conversion_history.json` is rebuilt each run and so
cannot answer a question about a past extraction at all. The record is a merged `.sidecars.json`
per folder, written **for skips as well as conversions** — which turns the migration the page
called expensive into a `convert` the user was going to run anyway.

## Two closures and a rule that had gone missing

[Bug 29](../bugs/llm.md) is closed by routing all three parse sites through one `parse_object`
that raises `TypeError`, not `JSONDecodeError` — and the distinction decides behaviour. A decode
error means the server ignored the format, so climbing the fallback ladder is right; well-formed
JSON of the wrong shape means the model answered wrongly, and a *looser* format makes that more
likely, not less. The entry's claim that `openai_provider.py` shared the gap was wrong, and was
corrected in place rather than quietly dropped.

[Feature 8](../features/08-output-language-evidence-vs-presentation.md) was documented as
wording-only and was not. Commit `41581bf` had replaced the structured prompt's explicit
source-language rule with an inline hint on `gist` alone, so `description` and `subtype` carried no
language instruction at all — against the page's decided rule that *every* field stays in the
source language. The fix is stronger than the page asked for: the rule is **one file**
(`prompts/shared_language_rule.md`) substituted into both analyzer prompts, so they cannot be
reworded apart the way they already had been. The `language` field keeps its carve-out, because it
is a tag and a model obeying the rule without the exception writes `Deutsch` where the schema wants
`de`.

## What this episode deliberately left

- **[Feature 4](../features/04-extraction-coverage-reporting.md)(b), per-chunk counters.**
  `map_reduce` is generic over its reduced type and discards per-chunk provenance by design, so
  threading counters through it either specialises the abstraction or pushes them into every
  `reduce_fn`. That is a design question, and half (a) does not settle it — though it does supply
  the answer it should start from: a chunk that returned nothing, a chunk that overflowed `num_ctx`
  ([bug 21](../bugs/llm.md)) and a chunk with genuinely nothing in it are three findings, not one
  number.
- **Proving a file is *not* ours.** Feature 2's manifest can currently only add certainty. Using
  the absence of an entry as proof needs a completeness argument, and it belongs to
  [feature 12](../features/12-text-and-markdown-as-input.md) — the reader that needs it, and the
  one that should own being wrong about it.
- **[Bug 39](../bugs/analysis.md)'s numbers and [bug 49](../bugs/llm.md).** Both need the owner's
  own corpus. The fact corpus is seven synthetic messages; bug 39's figures came from 222 real
  ones, and calling it fixed on the strength of the smaller sample would repeat the exact error the
  entry exists to record.

## What comes next, and what this episode changed about it

[Features 9–13](../features/09-source-abstraction.md) — the `Source` abstraction and what falls out
of it — are next, and two of their open questions were closed here without being aimed at:
[feature 11](../features/11-directory-as-input-source.md)'s re-import identity is feature 5's
content hash, already built and already tested against the over-merging trap; and
[feature 12](../features/12-text-and-markdown-as-input.md)'s blocker was feature 2, which now
exists.
