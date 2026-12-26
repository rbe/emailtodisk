---
id: H-2026-12-26-thinking-switch
title: The thinking switch works the same on Ollama and on oMLX
status: open
adrs: [ADR-0010, ADR-0011]
skills: [corpus-pipeline, r-develop, r-python, r-record, r-review]
roadmap: []
proposals: []
---

# The thinking switch works the same on Ollama and on oMLX

## Plan

`r-plan` was not invoked: on 2026-12-26 the owner asked that thinking works the same on Ollama and on oMLX and is switched in `config.json`. The setting `llm.enable_thinking` existed. Ollama ignored it, and on oMLX it was documented as switching the grammar off.

## Develop

python: the language skill. `llm/thinking.py` holds the rule for both providers: the switch goes into each request, a small question before a run shows that the server reasons and then answers under the schema, and a question whose reasoning used up `llm.num_predict` is asked once more with thinking off. oMLX gets the switch in both states, because Gemma reasons only when told to. The check of `budget` that read the switch as a lost grammar is gone. `r-review` runs the gates.

## Review

`make gates TOOLS=host` passed on the commit of the change, with no gate skipped. The check agents and `r-reviewer` were not started: the author read the diff alone.

Tried on real servers with synthetic text. Ollama 0.40.9 with Gemma 4 E4B, and oMLX 0.8.9 with Qwen 3.5 0.8B and the parser `qwen_3_5`: both reasoned and then answered with the right JSON. oMLX without the parser: the run was refused with the message that names the setting. Not tried: Gemma 4 on oMLX, Qwen on Ollama with the new check, and a Mac.

security: no new address and no new secret. privacy: the check sends a fixed text and no content of the archive. ux-ui-design: does not apply, no screen. api-design: does not apply, no route. observability: a refused run says what to change, and a question asked again prints a line. performance: with the switch off, nothing changes. With it on, a run asks one more question, and each answer takes more tokens.
