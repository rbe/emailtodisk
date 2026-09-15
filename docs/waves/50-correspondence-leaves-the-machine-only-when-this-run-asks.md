# Correspondence leaves the machine only when this run asks

Wave 50: feature 35 — `--remote PROVIDER` opens the gate for one invocation.
Part of the development log split described in [`docs/waves/README.md`](README.md).

---

The pipeline processes sensitive correspondence. Until this wave the hard rule
was that none of it may leave the machine, and `create_provider` refused any
non-loopback host. `llm.allow_remote_providers` already existed, defaulting
false, and schema 6 already recorded `inference_provider` / `inference_host` /
`inference_local` on every analysis — [feature 25](../features/25-provider-capabilities-and-inference-provenance.md)
built those fields for exactly this moment. What was missing was the
deliberate way to open the gate.

The owner amended the rule: *"Connect frontier models, it's ok if the user
requests it."* [Feature 35](../features/35-remote-models-on-explicit-request.md)
designed that as five refusals rather than a flag. This wave is that design.

**Before this wave:** `config.json` could set `llm.allow_remote_providers`, and
`EMAIL_TO_DISK_LLM_ALLOW_REMOTE` could too. `OpenAIProvider` was a stub that
raised `NotImplementedError` even when the gate was open. `CLAUDE.md` said
the gate fails closed, do not weaken it.

**After this wave:** only `--remote PROVIDER` on this invocation opens the
gate. A config.json value and an environment variable cannot. Opening prints
the host, un-suppressibly. A local failure does not retry hosted. The hop
tests from [wave 36](36-the-gate-checked-the-name-not-the-hop.md) still refuse
a proxy and a redirect off the named host, including when that host is
remote. `OpenAIProvider` speaks the chat-completions protocol. Tests stay
hermetic and offline. `report` already counted analyses computed off-machine
(schema 6); it did not need a new field.

## What changed

**The only opener is `--remote`.** `_add_llm_options` grows `--remote PROVIDER`
(`choices` from `PROVIDER_REGISTRY`) and `--host`. Those flags sit on `all`,
`summarize`, `translate`, `relate`, and `budget` — the commands that would
send correspondence. `query` and friends do not advertise them. `build_overrides`
maps `remote` to `llm.provider` and, only when the dest is set, writes
`llm.allow_remote_providers=True` for this resolve. `LLMSettings` still
carries the field so the factory has a boolean; it is no longer in
`_default_layer`, so `corpus config` does not emit a slot for it.

**Config and env cannot open the gate.** `llm.allow_remote_providers` in
`config.json` is a known key so an older file is not "unknown", and it is
ignored with a warning that names `--remote`. `EMAIL_TO_DISK_LLM_ALLOW_REMOTE`
is the same: known, ignored, warned. Any spelling, including the old
deny-list bug where `off` enabled it, now leaves the gate closed.

**`--remote openai` against the Ollama default host means api.openai.com.**
A host the operator named (`--host`, config, env) is kept, including a
loopback proxy. `OpenAIProvider.is_local_for` is always false, even on
loopback, because a loopback proxy forwarding to a hosted API is the leak
`is_loopback_host` cannot see. oMLX stays a separate class so a local MLX
server still does not have to open this gate.

**Loud, naming the host.** `create_provider` prints `REMOTE INFERENCE` with
the provider and the URL the provider will call, which can differ from
`settings.host` when the Ollama default was rewritten. There is no quiet
flag. The refusal message now names `--remote`, not a config.json key.

**Never a fallback.** A local failure still raises. Call sites do not catch
`RemoteProviderNotAllowedError` and retry hosted. That is pinned as a source
test.

**A working hosted client.** `OpenAIProvider` subclasses `OMLXProvider` for
the chat-completions protocol, turns off `chat_template_kwargs`, requires
an API key (`OPENAI_API_KEY` then `EMAIL_TO_DISK_LLM_API_KEY` then Keychain)
before `check_health` opens anything, and cannot `--unload`. Constrained
decoding is `best_effort`. HTTP still goes through `transport.urlopen`.

**The hard rule is replaced, with the implementation.** `CLAUDE.md` and
`.claude/memory/local-only-processing-constraint.md` now say local by
default, remote only on an explicit per-run request; no cloud OCR and no
telemetry, ever; tests remain hermetic and offline unconditionally.

**Tests that pin it.** `tests/test_local_only_gate.py` (config naming openai
still refused; override opens and announces; a remote origin still cannot
redirect off the named host; pipeline modules do not catch the gate).
`tests/test_settings.py` (env cannot open; config cannot open; `--remote`
rewrites the Ollama default host and keeps a named one; generated config
has no slot). `tests/test_cli.py` (`--remote` only on model-calling
commands). `tests/test_openai.py` (protocol, no key means no request,
always-remote locality). `tests/test_llm.py` (construction with the per-run
flag, refusal without it).

## What it deliberately left alone

**The hop.** Wave 36's opener still ignores env proxies and refuses a
redirect whose target is not loopback and not the same host. Feature 35
said those tests stay; they did, and gained a sibling for a remote origin.

**`--redo-changed-model` still compares a name.** A hosted model's name
outlives its weights. Recording the provider's own version string would
need a schema field; schema 6 already records where the run happened, which
is the disclosure question. Left for a later schema bump if a measurement
says the name is not enough.

**No fallback, including on timeout.** If the local model is down, the run
fails. Escalating because something broke would send the archive off-machine
as a consequence of an error.

**No Anthropic-native protocol, no cloud OCR, no telemetry.** `--remote openai`
covers any OpenAI-compatible host (Together, Groq, a local proxy) via `--host`.
A different protocol is a different provider class.

**A9 remains a deliberate leave.** `docs/AUDIT-2026-08-22.md` is a dated
snapshot and is not rewritten. Old wave files that said Feature 35 is held
describe the world that was true then.

**DECISIONS #9 (`people.json` editing) and #11 (input/output split inside
unit folders)** — still open, unchanged by this wave.
