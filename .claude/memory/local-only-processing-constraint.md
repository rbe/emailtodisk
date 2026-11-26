---
name: local-only-processing-constraint
description: Sensitive mail, on-device inference only; develop against synthetic fixtures
type: project
---

The mail this pipeline processes is sensitive personal correspondence.
**Local by default; remote only on an explicit, per-run request.** That is why
Ollama is the default backend, not a convenience, and why the provider layer's
local-only gate fails closed unless this run passed `--remote PROVIDER`.
The check is the hostname *and* the hop: env proxies are ignored, and a
redirect off the named host is refused
(old wave 36,
old wave 50).
Do not put `urllib.request.urlopen` back on a provider call site.
The rule is [ADR-0001](../../docs/adr/ADR-0001.md).
A config.json value or environment variable cannot open the gate. A local
failure must not retry hosted.

**Why:** real mailbox exports are deleted rather than left on disk. Shipping
bodies, attachments, or extracted facts to a hosted API is the operator's
call per run, recorded on every analysis (schema 6), never a sticky default.

**How to apply:**

- Do not add a config.json or env path that opens the gate. `--remote` is the
  only opener (old feature 35 /
  old wave 50).
- Real exports live outside the repo, so the rule of ADR-0002
  (never a real mailbox; `.bench/mailbox/` instead) is what keeps them there.
  `.bench/` also holds the prompt-benchmark records.
- Never run a command on the do-not-run list of ADR-0002 on the user's behalf without being
  asked: those commands hit live IMAP, the network, a local model, or real data. The list
  lives there only.
- Tests remain hermetic and offline unconditionally. `import-url` is an
  explicit GET the operator asked for; its tests inject the fetcher, or
  serve on 127.0.0.1 behind a resolver table and a guard that refuses any
  other connection. Nothing in the suite leaves the machine.
