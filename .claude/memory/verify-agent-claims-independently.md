---
name: verify-agent-claims-independently
description: "Subagent \"all tests pass\" reports have hidden real breakage in this project — always re-verify by hand"
type: feedback
---

Subagent completion reports in this project have twice been green over genuinely
broken code. The clearest case: `html_text.html_to_text()` returned `""` for any
document containing `<meta>` or `<link>` (void elements wrongly placed in the
skip-container set), which silently killed the HTML-body fallback — while the full
suite passed, because every HTML test fixture omitted `<meta>`. It surfaced only
because a second agent reported a bug in the first agent's file.

**Why:** a passing suite proves the tests pass, not that the feature works; agents
tend to test the code they wrote rather than the behaviour the user needs.

**How to apply:** after any agent reports, run the suite personally, exercise the
actual behaviour end-to-end (not just the unit under test), and cross-check
agents' reports against each other — contradictions between two agents are the
highest-value signal available. The steps are in the `r-plan` skill and the `r-review` skill; the rule is in the [`emailtodisk-develop`](../skills/emailtodisk-develop/SKILL.md) skill.
