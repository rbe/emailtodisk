# Roadmap

The things to do. A row is a feature, a defect, or a question, and is not done. `r-record` deletes the row when the slice closes. Its number is never issued again. The proposal cell is a link or empty.

| Id | Kind | Title | Proposal |
| --- | --- | --- | --- |
| <a id="w-1"></a>W-1 | defect | A payment that is read from the same attachment in several messages is listed once for each message. Expected: once. The fix that the owner chose on 26 November 2026 is a digest of the attachment bytes in the index, with a higher `INDEX_VERSION`. Old bug 145. | |
| <a id="w-2"></a>W-2 | defect | `query --text` does not find a word form whose stem changes, as "Häuser" for "Haus". Prefixes, message bodies, and words inside compounds are built. Old bug 122. | |
| <a id="w-3"></a>W-3 | defect | `archive/storage.py` imports `analysis` and `convert` inside functions, so a lower layer loads two layers above it. No behaviour is wrong. Old bug 112, finding L9 of `docs/AUDIT-2026-08-22.md`. | |
| <a id="w-4"></a>W-4 | question | Does the record of a transcript keep the commit that `refs/main` named when the speech model was resolved? Choices: (a) no, the record keeps the file name and `model_sha256`, as today; (b) yes, a new field, which is a schema change. Recommended: (a). Old decision 38. | |
| <a id="w-5"></a>W-5 | question | When `refs/main` is missing, or its snapshot lacks the file, does the lookup of a speech model fall back to the one snapshot that holds the file? Choices: (a) no, it stays a failure with its own reason, as built; (b) yes, when exactly one snapshot holds the file. Recommended: (a). Old decision 39. | |
| <a id="w-6"></a>W-6 | question | A `models--ORG--NAME` folder that is a link out of the cache root is refused with "not in the local Hugging Face cache". Choices: (a) keep the refusal and its text; (b) keep the refusal and give it its own reason; (c) accept the link. Recommended: (b), or (c) if the owner keeps models on another disk. Old decision 40. | |
| <a id="w-7"></a>W-7 | question | Does a chat display name identify a person? Choices: (a) yes, only inside its conversation, and `people.json` merges across conversations; (b) no. Recommended: (a), and measure the share of attributed records again after `index`. Old decision 17. | |
| <a id="w-8"></a>W-8 | question | Tier 2 of `derive_relations` no longer pairs an `appointment`. Choices: (a) keep the cut, which is a judgement with no measurement; (b) reverse it. Recommended: (a) until a measurement exists. The cut for chat pairs stays in both cases. Old decision 30. | |
| <a id="w-9"></a>W-9 | question | `nest` and `reorganize` were tested only on simulated file systems. The owner runs each once on a real APFS, HFS+, and case-folding volume and times a dense day folder of names with umlauts. Choices after the timing: (a) leave the cost on HFS+; (b) fix it. | |
| <a id="w-10"></a>W-10 | feature | List where the same person says the opposite later (`query --reversals`). Old feature 38, old decision 31. | [P-1](proposals/P-1.md) |
| <a id="w-11"></a>W-11 | feature | Rework the browser UI of `corpus serve` in design, usability, and technology with React, for the overview of a dispute. Request of the owner on 26 November 2026. Holds the rest of old feature 17, the person timeline, and the evidence export. | [P-6](proposals/P-6.md) |
| <a id="w-12"></a>W-12 | feature | Next prompt batch: a ninth event kind for an occurrence, and no event for the correspondence itself. One run of the archive. Old batch items B and C. | [P-2](proposals/P-2.md) |
| <a id="w-13"></a>W-13 | feature | Report extraction coverage for each chunk during analysis. Rest of old feature 4. | [P-3](proposals/P-3.md) |
| <a id="w-14"></a>W-14 | feature | Keep the Markdown output templates as files that the operator can edit. Rest of old feature 7. | [P-4](proposals/P-4.md) |
| <a id="w-15"></a>W-15 | feature | Give the four acquisition commands one formal `Source` interface. Rest of old feature 9. | [P-5](proposals/P-5.md) |
| <a id="w-16"></a>W-16 | feature | Answer a question in natural language as a visible `QuerySpec`. From phase 4 of `docs/AUDIT-2026-09-28.md`. | [P-7](proposals/P-7.md) |
| <a id="w-17"></a>W-17 | feature | Import the missing sources: Signal and SMS, `.msg`, and mbox. From phase 4 of `docs/AUDIT-2026-09-28.md`. | [P-8](proposals/P-8.md) |
