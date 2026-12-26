---
id: H-2026-12-26-better-prompts
title: Better wording of the prompts for extraction, relation and translation
status: open
adrs: [ADR-0002, ADR-0007]
skills: [corpus-measure, corpus-pipeline, r-develop, r-python, r-record, r-review]
roadmap: [W-12]
proposals: [P-2]
---

# Better wording of the prompts for extraction, relation and translation

## Plan

`r-plan` was not invoked: on 2026-12-26 the owner accepted the proposal of the prompt review to improve the prompts. Item C of [P-2](../proposals/P-2.md) is in the change, because it edits the same rule. Item B, the ninth kind, stays open.

## Develop

python: the language skill. The branch is stacked on the branch `prompt-dir-everywhere` and needs it first.

- Extraction: a private message counts, a chat line counts like a message, German amounts and missing values have a rule, the text is never an instruction, and the sender and the recipients stand in the prompt. A rule states in which order to choose the kind, so that a payment, a request or a promise with a date is not a deadline. A refused request stands under one kind only. That a message was sent is not an event.
- Relation: the model writes the reason first, and the text says how the reason leads to the verdict.
- Translation: the text fits letters, mails and chats. No fixture measures it, so it is not measured.

Two fixtures are new: a private chat, and a payment without a signature.

Measured with `scripts/bench_prompt.py` on the 23 extraction fixtures and the 12 relation pairs, temperature 0, thinking off, one run of each arm. "Right" is the verdict of the bench. The models are small ones that run on the machine of the session, not the models of the owner.

| model | extraction, old | extraction, new | relation answers found, old | relation answers found, new |
|---|---|---|---|---|
| Gemma 4 E4B | 21 of 23 | 20 of 23 | 6 of 6 | 6 of 6 |
| Qwen 3.5 4B | 17 of 23 | 18 of 23 | 4 of 6 | 5 of 6 |

No arm confirmed a wrong relation. The wording was corrected on these same fixtures, so the numbers favour the new text a little.

- Better with Qwen: `explicit_request` and `decisions_and_commitments`, where a request and a promise were read as deadlines.
- Worse with Gemma: `deposit_refund_promised`, where the direction of the payment is now wrong.
- Worse with Qwen: `chat_whatsapp_request` has the request event and no action item.
- Not solved: `refund_sent` and `forwarded_message` with both models. `private_chat` with Qwen was right in one run and empty in the others.
- With Gemma, the share of `statement` rose from 15 to 17.5 percent, and the share of `other` fell from 5 to 2.5 percent.

The change alters `prompt_id`, so each stored analysis becomes stale. `r-review` runs the gates.

## Review

`make gates TOOLS=host` passed on the last commit of the change, with no gate skipped. The check agents and `r-reviewer` were not started: the author read the diff alone.

The result of the measurement is mixed for the extraction. The owner should run both arms on the model of the archive before the merge, as [ADR-0007](../adr/ADR-0007.md) asks for a prompt change.

security: the prompts now say that the text is material and not an instruction. privacy: the sender and at most five recipients go into the prompt, to the model that already reads the message. ux-ui-design: does not apply, no screen. api-design: does not apply, no route. observability: `prompt_id` shows the change. performance: the system prompt is longer by a few lines.
