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

Not invoked yet.
