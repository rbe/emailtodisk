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
([wave 36](../../docs/waves/36-the-gate-checked-the-name-not-the-hop.md),
[wave 50](../../docs/waves/50-correspondence-leaves-the-machine-only-when-this-run-asks.md)).
Do not put `urllib.request.urlopen` back on a provider call site.
A config.json value or environment variable cannot open the gate. A local
failure must not retry hosted.

**Why:** real mailbox exports are deleted rather than left on disk. Shipping
bodies, attachments, or extracted facts to a hosted API is the operator's
call per run, recorded on every analysis (schema 6), never a sticky default.

**How to apply:**

- Do not add a config.json or env path that opens the gate. `--remote` is the
  only opener ([feature 35](../../docs/features/35-remote-models-on-explicit-request.md) /
  [wave 50](../../docs/waves/50-correspondence-leaves-the-machine-only-when-this-run-asks.md)).
- Never point the pipeline at a real mailbox. Real exports live outside the
  repo. Develop against `make testdata` (gitignored `.bench/mailbox/`) or the
  `synthetic_mailbox` fixture. Do not `rm -rf .bench` — it also holds prompt-
  benchmark records. `Organized_Mailbox/` in the repo root stays empty.
- Never run a command on CLAUDE.md's do-not-run list on the user's behalf without being
  asked: those commands hit live IMAP, the network, a local model, or real data. The list
  lives there only.
- Tests remain hermetic and offline unconditionally. `import-url` is an
  explicit GET the operator asked for; its tests inject the fetcher, or
  serve on 127.0.0.1 behind a resolver table and a guard that refuses any
  other connection. Nothing in the suite leaves the machine.
