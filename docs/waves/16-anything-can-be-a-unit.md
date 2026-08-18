# Anything can be a unit, and every fix tried to break something

Eleven commits that stop this being a mail pipeline — a directory, a Markdown note and a WhatsApp conversation are now units like any other — and, running underneath, the first sustained contact with the owner's real archive. Part of the development log split described in [`docs/waves/README.md`](README.md); see that index for the full timeline.

---

## The thread worth carrying out of this one

[Wave 14](14-the-instrument-was-wrong.md) found that the instrument was wrong six times over.
[Wave 15](15-writing-down-what-we-already-knew.md) wrote down the facts nobody had recorded. This
episode is what happens next: **the fixes became the largest source of new defects**, and the
instruments built in the two previous waves are what caught them.

| the fix | what it broke | what caught it |
|---|---|---|
| [feature 2](../features/02-sidecar-provenance-tracking.md)'s sidecar manifest | dropped **every converted attachment** from analysis | an end-to-end `import → convert → read` |
| [feature 8](../features/08-output-language-evidence-vs-presentation.md)'s language rule, placed first | lost the `request` event [bug 42](../bugs/analysis.md) had just won | `scripts/bench_prompt.py` |
| schema 7's participants, with a verbose prompt | lost the same event again, and tripled `statement` | the benchmark, second time |
| schema 7's participants, in `budget` | the token ceiling silently under-reported | reading the ceiling against the change |

Four for eleven. The suite was **green through the first one** — the unit test asserted the wrong
behaviour, because the test and the code came from the same wrong belief — and only running the
thing end to end and looking at the output found it. That is the lesson to keep: a green suite is
not evidence when the test was written from the same assumption as the code.

## The pipeline stops being about email

Five features, one shape. [Feature 9](../features/09-source-abstraction.md) said four proposals
were one feature wearing four hats, and that turned out to be true — with one correction.

**The page's cost estimate was wrong, and its own decisions are why.** It says the work touches
`storage.py`, `analysis/pipeline.py` and the state layer. Follow the two things it settles — every
Source writes into a tree the pipeline owns, and a Source is thin — and the middle one drops out:
**by the time analysis runs there is no Source left.** `list_unit_dirs` plus `load_unit` already
*was* the universal reader. `analysis/pipeline.py` needed no change at all.

What actually had to generalise is the thing the page does not name: `export_metadata.json` is
mail-shaped in a way nothing else can fill. It became `unit_metadata.json` with a `kind`, and the
old name is **read, never written** — renaming files across an existing archive is a migration
whose only product is a tidier name.

The rest was a rename: `EmailContext` → `AnalysisUnit`, `MailboxStorage` → `ArchiveStorage`,
`attachment_texts` → `documents`, ~180 references, no behaviour change.

Then the three acquisition stages that seam supports:

- **[`import`](../features/11-directory-as-input-source.md)** — a directory of documents. The unit
  rules are the page's and no flag chooses between them: a subdirectory is one unit however many
  files it holds, a loose file is its own unit, and the user expresses the intent by how they lay
  the input out. Re-import identity is [feature 5](../features/05-content-addressed-message-identity.md)'s
  mechanism rather than a second one, exactly as that page predicted it should be.
- **[`.md` as input](../features/12-text-and-markdown-as-input.md)** — the blocker was never the
  extractor. `import` records the files it brought in, and a name on that list is an input whatever
  it looks like, including `Angebot_final.md` beside `Angebot.md`, which is
  [bug 19](../bugs/extraction.md)'s exact shape.
- **[`import-chat`](../features/13-chat-exports-as-a-source.md)** — WhatsApp and Telegram,
  recognised by structure rather than by being told. The parser was the easy part, as the page
  said; the feature is the segmentation.

And [feature 10](../features/10-multiple-accounts-and-folders.md) underneath all of it: several
accounts and several folders, where **one account with one folder writes exactly where it always
did**. Each stream keeps its own `export_state.json` in its own tree, which separates the UID
namespaces by directory rather than by key — so no schema bump and no forced re-export, which a
composite key in the state file would have cost. Its open question dissolved rather than being
answered: `output_dir` was always above the per-account trees, and `list_unit_dirs` already walks
the whole tree, so the merged timeline stays where it is.

## Two numbers that decided designs

**Chat segmentation, and why the threshold is frozen.** On the test conversation the first import
derives a 3-hour silence threshold. Append forty messages three minutes apart — an ordinary busy
evening — and re-deriving gives **20 minutes**, because the 90th-percentile gap collapses. Every
earlier segment would be re-cut and every `analysis.json` already computed would describe a unit
that no longer exists. The page had decided "frozen" on reasoning; this is the measurement that
shows what it costs to get wrong, and a test now asserts the fixture really does make the two
diverge.

**Reading a sideways page.** Tesseract's own orientation confidence cannot decide whether to act on
its proposal: a *correct* detection on a sparse page scored 3.77 and an *incorrect* one on a
downscaled page scored 4.91. What separates them is the OCR itself — mean per-word confidence
measured **95 upright against 40 rotated**, at both text densities tried. So the page is read both
ways and the turned reading kept only if it measurably improved. A wrong proposal costs time and
changes nothing ([bug 50](../bugs/extraction.md)).

## What the owner's run found that no test could

The first sustained run over the real archive produced four findings in its first hour, and three
of them were about this project rather than about the model.

**[Bug 49](../bugs/llm.md), and it was worse than the entry said.** `enable_thinking` reads there
as a recall trade between two fixtures. On the real archive it was not a trade at all: on oMLX,
deliberation **defeats xgrammar**, so `response_format` is accepted and silently not applied — a
fact recorded in `omlx.py` for months and never joined to the entry. The run therefore had no
constrained decoding whatever. Two messages came back as bare JSON arrays, structurally impossible
under a grammar; one spent its entire token budget without finishing; each cost 450–570 seconds, so
about 25 of the run's first 64 minutes bought nothing.

**`budget` was vouching for a grammar that was off.** It printed the provider class's *declared*
capability rather than what the settings deliver. There is now
`effective_constrained_decoding(settings)` and a failing check with a remedy. That is wave 14's
finding one level up: reporting a declaration instead of a state.

**An error message was printing the correspondence.** `parse_object` quoted the model's first 200
characters back into its exception, which on real mail put a person's name, postal address and
phone number on the terminal and into the run's log — out of a pipeline whose whole premise is that
this material stays on one machine. It now reports the *shape*: type, length, and the field names,
with any key that is not a lowercase identifier counted rather than shown, because an unconstrained
model can put message text in a key.

**And a `git add -A` swept a real message folder into a commit.** No remote, so nothing left the
machine; the commit was reset and re-made from explicit paths, and the objects were expired and
pruned at the owner's instruction. `.gitignore` now excludes mail by the filenames the export stage
writes, which is a backstop rather than a licence: a new artifact name would slip straight through
it, so the rule remains to stage explicit paths in this working copy.

## Schema 7, and a question the owner reframed

[Feature 11](../features/11-directory-as-input-source.md) argued that a directory has no ground
truth to offer, so the choice for an imported unit is an empty participant list or a different
quality regime. The owner rejected the framing: a folder holds documents that **name their own
participants** — an issuer block, a letterhead, a signature — and discarding those is a worse
answer than the documents already contain.

Schema 7 takes the third option neither had considered. The model may name a participant **only by
quoting the text that names them**, enforced by the extraction schema rather than by the prompt,
and that quote is verified exactly like an event's. Not a softer regime — a citation, failing the
way an unverifiable event fails. Headers keep their standing as ground truth, and `unrecorded` is
the third state for everything written before the field existed, because a schema-6 file merged both
kinds into one list and nothing can now say which an entry was.

## Measurement as the gate on prompt work

Five benchmark runs this episode, and two of them reverted a change.

The pattern worth recording: **placement mattered more than wording, both times.** The
source-language rule stated first in `<critical_rules>` cost an event; moved to the end of the same
block, nothing else changed, it came back and the `statement` share fell further. Schema 7's
participants written as an eight-line block cost the same event; collapsed to one line, schema
unchanged, all seven fixture groups passed for the first time.

That isolation is only possible because a record stamps `prompt_id` and `extraction_schema_id`
separately, so a run can move one and hold the other. When the owner's config change moved
`enable_thinking` as well, the diff said so and the attribution was taken by running a fourth
measurement that held two of the three constant.

**A caveat that follows from all of it:** every prompt iteration here was measured with thinking
*on*, and the run forced it off. The prompt is now tuned for a configuration being abandoned, and
that work wants re-running under the new setting rather than assumed to carry over. Recorded against
[bug 42](../bugs/analysis.md).

## What this episode deliberately left

- **A formal `Source` interface.** Feature 9's seam now carries three implementations, which is the
  first point at which the question is answerable from evidence rather than guessed at. The reading
  after building all three: the shared surface is thin — enumerate, identify, materialise into the
  owned tree — and the enumeration differs enough per source that a base class would mostly be a
  place to put the docstring. Left as three functions and one unit record until a fourth source
  argues otherwise.
- **Overlap can duplicate a record.** A chat segment carries the previous burst's tail for the
  reference that points backwards, marked — but `build_extraction_prompt` wraps the whole document
  in the markers rule 1 restricts extraction to, so a model can take a record from the context block
  and produce a row that also appears in the previous unit. The fix is a prompt change and wants its
  own measurement; `--overlap 0` turns it off meanwhile.
- **`source.file` is still asked of the model and always discarded** for events and action items, as
  it was for participants until schema 7. Fixing it is a schema and prompt change on the two record
  types that matter most, so it was not done on the way past.
- **[Feature 4](../features/04-extraction-coverage-reporting.md)(b)**, the per-chunk counters,
  unchanged from wave 15.
