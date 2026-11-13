# 35. Remote models, when the user asks for one

Raised by the project owner: *"Connect frontier models, it's ok if the user requests it."* One file
per idea, indexed in [`docs/features/README.md`](README.md).

---

**This amends a hard rule, and that is the owner's call to make.** The constraint in `CLAUDE.md`
reads "no cloud OCR, no hosted LLM, no telemetry" and "the provider layer's local-only gate fails
closed — do not weaken it." What follows is not an argument against the change; it is the design
that keeps what the rule was protecting once the rule is relaxed.

## Most of it already exists, and that is not an accident

- **`llm.allow_remote_providers`** is already a setting, defaulting to `False`, and
  `llm/factory.py::create_provider` raises `RemoteProviderNotAllowedError` rather than proceeding.
  The mechanism is built; what is missing is the deliberate way to open it.
- **Schema 6 already records where each analysis was computed** — `inference_provider`,
  `inference_host`, and `inference_local` as the gate's own verdict, with `None` meaning
  *unrecorded* rather than False. [Feature 25](25-provider-capabilities-and-inference-provenance.md)
  built that for precisely this moment, and said so: the question *"which of my correspondence left
  this machine"* is asked once, afterwards, and only a field written at the time can answer it.

So the archive is already able to tell the truth about this. The work is in making the opening
deliberate, visible, and impossible to arrive at by accident.

## The design, as five refusals

1. **Never a default, never sticky.** An explicit flag per invocation — `--remote <provider>` — not
   a `config.json` value. A setting turned on once is a setting nobody remembers turning on, and the
   thing being decided here is where personal correspondence goes.
2. **Never a fallback.** If the local model times out, crashes, or the server is down, the run
   fails. Escalating to a hosted model because something broke would send the archive off-machine
   as a *consequence of an error*, which is the worst possible trigger.
3. **Loud, naming the host, un-suppressible.** The same shape as the existing gate's refusal, which
   states outright that "localhost is not a convenience default, it is a requirement". Opening it
   should be at least as legible as refusing.
4. **Scoped, in practice.** `summarize --remote` over the whole archive sends everything. The useful
   granularity already exists — `--dir` for one folder, `--only-kind` for the units holding a given
   kind — and the page should recommend them rather than pretend a whole-archive switch is the
   normal use.
5. **The test suite stays hermetic and offline, unconditionally.** "No network in code or tests"
   splits into two rules here, and only the first one is being amended. The hostname check and
   the hop tests in `tests/test_local_only_gate.py` stay
   ([wave 36](../waves/36-the-gate-checked-the-name-not-the-hop.md)), and gain a sibling: the
   gate must open *only* on the explicit path and on nothing else. Env proxies and off-machine
   redirects remain refused even when the named host is remote.

## What it buys, honestly

- **Hard documents.** A scan the local model reads poorly is the clearest case, and the one where a
  single opt-in run over one folder is obviously worth it.
- **A second opinion on the vocabulary problem.** [Bug 39](../bugs/analysis.md) is about `other` and
  `statement` absorbing records that deserve a real kind. Whether that is the prompt or the model is
  currently unanswerable with one model; two models disagreeing on the same corpus is a measurement.
- **Relations tier 3.** [Feature 17](17-query-and-navigation-ui.md)'s adjudication step — *"does B
  answer A?"* — runs over a small candidate set rather than the corpus, which makes it the cheapest
  place a stronger model would pay for itself.

## What it costs beyond the obvious

- **Reproducibility.** `--redo-changed-model` compares the model *name*. A hosted model's name stays
  the same while the weights move underneath it, so an archive analysed remotely cannot be
  re-derived, and the staleness axis that exists to catch a model change will not catch this one.
  Worth recording the provider's own version string alongside the name, if it offers one.
- **The README's claim becomes conditional.** "Local, auditable processing" is currently
  unconditional. It would become "local by default, and the archive records every exception" — which
  is a weaker but still checkable claim, and only because schema 6 exists.
- **A per-unit answer, not a per-run one.** `report` should learn to say how many analyses in an
  archive were computed off-machine, so the answer is a number rather than a memory. That is a small
  addition to a command that already reads the field.

## When this is built, `CLAUDE.md` changes

The hard rule needs replacing, not deleting. Proposed wording, to be applied *with* the
implementation and not before:

> **Local by default; remote only on an explicit, per-run request.** No cloud OCR and no telemetry,
> ever. A hosted model may be used when the operator asks for it by flag, never as a fallback and
> never from a config default. Every analysis records where it was computed (schema 6), so the
> archive can always answer which of its contents left the machine. Tests remain hermetic and
> offline unconditionally.

---

## What shipped

Wave 50. The five refusals, as written.

**Never a default, never sticky.** `--remote PROVIDER` on `all`, `summarize`, `translate`,
`relate`, and `budget`. `config.json` and `EMAIL_TO_DISK_LLM_ALLOW_REMOTE` cannot open the
gate; both warn and are ignored. `corpus config` does not emit a slot for
`allow_remote_providers`.

**Never a fallback.** A local failure still raises. Call sites do not catch
`RemoteProviderNotAllowedError` and retry hosted.

**Loud, naming the host, un-suppressible.** `create_provider` prints `REMOTE INFERENCE` with
the provider and the URL it will call. No quiet flag.

**Scoped in practice.** Help text names `--archive-dir` and `--only-kind`. No new granularity.

**The test suite stays hermetic.** Wave 36's hop tests stay, and gain a sibling: a remote
origin still cannot redirect off the named host. HTTP in the new client is mocked.

**The hosted client.** `OpenAIProvider` speaks chat-completions (subclassing the oMLX
protocol class, not bending locality). `--remote openai` against the Ollama default host
rewrites to `https://api.openai.com/v1`; `--host` keeps a named endpoint. API key from
`OPENAI_API_KEY`, then `EMAIL_TO_DISK_LLM_API_KEY`, then Keychain — never config.json.
`is_local_for` is always false, even on loopback.

**`report` already answered "how many left the machine".** Schema 6 / the Inference section.
No new field. `--redo-changed-model` still compares a name; recording a hosted snapshot id
was deliberately left for a later schema bump. *Since [wave 103](../waves/103-a-verdict-and-a-translation-did-not-say-where-they-were-made.md)
this was only true for analyses: `relate --remote` and `translate --remote` wrote records that said
nothing ([bug 94](../bugs/llm.md)). Relation verdicts and translations now carry the same three
fields, and `report` counts them beside analyses.*

**`CLAUDE.md` replaced with the wording above**, in the same change.

**Decided:** `--remote` is the only opener, including over a config that names `openai`.
A sticky setting is how correspondence leaves the machine by accident. That is why the
pre-existing `allow_remote_providers` config/env path was closed rather than kept as a
second door.
