---
name: corpus-pipeline
description: States how corpus, its pipeline (acquire, convert, summarize, render) and its tools behave, and where the reference is. Use with r-develop for each change under src/email_to_disk/, tests/, scripts/, or the Makefile, and with r-review when an agent reports its work.
---

The general rules in `CLAUDE.md` apply. `r-develop` gives the steps. This skill adds the reference of this project.

<purpose>
`corpus-pipeline` describes how `corpus`, its pipeline, and its tools behave, and where the long reference is. The rules of the code and of the tests are ADRs.
</purpose>

<steps>
1. Read the section of [reference.md](reference.md) for the area of the change: acquisition, diagnostics, a long run, index and query, or prompts.
2. Before a change under `src/email_to_disk/llm/`, read [ADR-0001](../../../docs/adr/ADR-0001.md).
3. Before a change to a prompt, the extraction schema, the model, or a decoding setting, stop and invoke `corpus-measure`. The baseline is measured before the edit.
4. Before you add, rename, or remove a file that the pipeline reads or writes, read [docs/artifacts.md](../../../docs/artifacts.md).
</steps>

<rules>
- The rules of the code are in [ADR-0001](../../../docs/adr/ADR-0001.md), [ADR-0002](../../../docs/adr/ADR-0002.md), [ADR-0004](../../../docs/adr/ADR-0004.md), [ADR-0005](../../../docs/adr/ADR-0005.md), [ADR-0007](../../../docs/adr/ADR-0007.md), [ADR-0010](../../../docs/adr/ADR-0010.md), and [ADR-0012](../../../docs/adr/ADR-0012.md).
- The rules of the readers of `analysis.json` and of the tests are in [ADR-0017](../../../docs/adr/ADR-0017.md).
</rules>
