# The backends differed in more places than the table

Wave 37: §7.4's Ollama/oMLX parity inventory. The differences that had
already hurt were on [feature 25](../features/25-provider-capabilities-and-inference-provenance.md);
three accidental ones were not. Part of the development log split described in
[`docs/waves/README.md`](README.md).

---

The 22 August audit left "Ollama/oMLX parity — the feature-25 asymmetry
inventory" as unknown, not clean
([§7.4](../AUDIT-2026-08-22.md#74-not-audited--treat-as-unknown-not-clean)).
Feature 25 already named the differences that had cost a run: constrained
decoding, where deliberation lands, what `enable_thinking` means, truncation
signals, whether the server honours `num_ctx`. That table is not a checklist
of the two files. This wave walked both.

This wave does not rewrite the audit snapshot.

## What changed

The inventory lives on [feature 25](../features/25-provider-capabilities-and-inference-provenance.md),
under **Asymmetry inventory**. Protocol differences stay declared and are
not "fixed" into sameness. Three accidental ones closed:

- **`llm.top_k`.** Ollama sends it. OpenAI chat-completions has no such field,
  so oMLX dropped it and said nothing. Default `0` is "no cutoff" on both;
  a non-zero value was a second, silent configuration when the provider
  changed. `OMLXProvider.unsupported_settings` now reports it, the same way
  Ollama already reports `enable_thinking`. [Bug 59](../bugs/llm.md).

- **The shared fence-stripper blamed Ollama.** `_lenient_json_parse` hard-coded
  `backend="Ollama"`. oMLX's free-form tier calls it; a wrong-shape answer
  named the other provider. It now takes `backend=` (the host, on oMLX).

- **Ollama re-probed a rejected schema on every chunk.** oMLX already remembers
  `_send_schema = False` for the session, because re-learning a 400 costs one
  request per chunk. Ollama did not. It does now. [Bug 60](../bugs/llm.md).

[Bug 29](../bugs/llm.md)'s survivor is enumerated rather than left as a rumour:
`generate_structured` is called from `analyzers/structured.py` (raises) and
`index/adjudicate.py` (counts `failed`; does not swallow). `OpenAIProvider`
raises `NotImplementedError`. `parse_object` is the boundary. No remaining
silent `{}`.

## What it deliberately left alone

- **The protocol differences on the feature-25 table.** GBNF vs `json_schema`,
  a separate `thinking` field vs deliberation in `content`, `think: false` vs
  `chat_template_kwargs`, `done_reason`/`eval_count` vs
  `finish_reason`/`completion_tokens`, `num_ctx` sent to Ollama and used only
  for *our* chunking on oMLX, `--explain` re-filing `content` as reasoning.
  Making those the same would mean pretending the servers are the same.

- **Repetition penalties on oMLX.** Ollama pins them because a Modelfile fills
  anything omitted ([bug 41](../bugs/llm.md)). The OpenAI protocol defaults
  `presence_penalty` / `frequency_penalty` to 0 and has no `repeat_penalty`.
  Sending Ollama's extras would be a new 400-ordering trap. If an oMLX server
  ever ships a chat-tuned default, that is bug 41's shape on a new protocol.

- **`enable_thinking` still defaults off on both.** Feature 25 suggested
  defaulting it on where the grammar is real and deliberation is in `content`.
  That is a measurement, not a parity fix. Not this wave.

- **Constructor `num_predict` defaults (8192 vs 4096).** `from_settings` uses
  the setting. Direct construction in tests is not a run.

- **[Feature 35](../features/35-remote-models-on-explicit-request.md)** stays
  held. `allow_remote_providers` is untouched.

- **The rest of [§7.4](../AUDIT-2026-08-22.md#74-not-audited--treat-as-unknown-not-clean):**
  `chunking.py` overlap vs budget, `translator.py` (idempotency,
  translation-of-a-translation, pointing at its own output), OCR provenance,
  `.sidecars.json` merge under concurrency, macOS case-folding / NFC-NFD.

- **14b / [feature 29](../features/29-naming-what-this-became.md)** stay last.

- **[`docs/AUDIT-2026-08-22.md`](../AUDIT-2026-08-22.md)** stays a snapshot.

There is no queued next product slice. Remaining unbuilt product is 14b, then
[feature 29](../features/29-naming-what-this-became.md) (last). Feature 35 is
held. Remaining §7.4 items are still the audit-spine; the gate and the parity
inventory are waves 36 and 37.
