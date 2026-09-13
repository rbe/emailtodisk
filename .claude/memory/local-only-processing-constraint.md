---
name: local-only-processing-constraint
description: Sensitive mail, on-device inference only; develop against synthetic fixtures
type: project
---

The mail this pipeline processes is sensitive personal correspondence.
**No content may leave the machine.** That is why Ollama is the default backend,
not a convenience, and why the provider layer's local-only gate fails closed.
The check is the hostname *and* the hop: env proxies are ignored, and a
redirect off this machine is refused
([wave 36](../../docs/waves/36-the-gate-checked-the-name-not-the-hop.md)).
Do not put `urllib.request.urlopen` back on a provider call site.

**Why:** real mailbox exports are deleted rather than left on disk. Shipping
bodies, attachments, or extracted facts to a hosted API defeats the tool.

**How to apply:**

- Keep remote providers pluggable but disabled; do not weaken the gate.
  (Feature 35 may open them on an explicit per-run flag — *with* that
  implementation, not before.)
- Never point the pipeline at a real mailbox. Real exports live outside the
  repo. Develop against `make testdata` (gitignored `.bench/mailbox/`) or the
  `synthetic_mailbox` fixture. Do not `rm -rf .bench` — it also holds prompt-
  benchmark records. `Organized_Mailbox/` in the repo root stays empty.
- Never run `export`, `convert`, `summarize`, or `translate` on the user's
  behalf without being asked: they hit live IMAP, a local Ollama, or real data.
- No network in code or tests. No cloud OCR, no hosted LLM, no telemetry.
