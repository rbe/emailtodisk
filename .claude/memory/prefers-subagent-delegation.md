---
name: prefers-subagent-delegation
description: "Ralf wants work delegated to subagents (Opus/Sonnet/Haiku) whenever appropriate, not done inline"
type: feedback
---

Delegate to subagents whenever the task reasonably supports it — decomposed into
parallel agents on disjoint files, with the model tier matched to the work
(Opus for subtle logic, Sonnet for mechanical breadth, Haiku for simple scans).
Stated 2026-08-09 as "use subagents when appropriate all the time".

**Why:** it is how he wants this project run — he asked for a "decomposed, modular
implementation style" driven by instructed subagents from the very first message.

**How to apply:** default to dispatching rather than editing inline, and give each
agent an explicit file-ownership boundary so concurrent agents cannot collide.
Still verify their claims personally before reporting — agents have reported
"all tests pass" over genuinely broken code in this project (see
[[verify-agent-claims-independently]]). Respect
[[local-only-processing-constraint]] in every agent brief.
