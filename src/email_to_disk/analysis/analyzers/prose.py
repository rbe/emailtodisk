"""The original single-call, free-prose analyzer, preserved as a strategy.

Kept so the old behaviour remains switchable (``analysis.strategy = "prose"``),
not because it is recommended: it produces text nothing downstream can filter,
dedupe, or verify against the source. Two things were fixed on the way in:

- the system prompt no longer claims to be a "legal and corporate" analyst -
  that was a leftover from where this project started, and the vocabulary is
  domain-neutral everywhere else;
- the prompt no longer orders the model to answer in a *target* language.
  Extraction happens in the source language so quotes stay verbatim and
  verifiable; translation is a separate, later pass (``translate``).

The old hardcoded ``content[:4000]`` attachment truncation is gone. This
strategy is still one call per email by definition, so it cannot cover an
arbitrarily large attachment; instead of an arbitrary constant it now keeps
whatever fits the model's real context budget, computed the same way the
chunking layer computes it. Use the ``structured`` strategy for full coverage.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from email_to_disk.analysis.analyzers.base import utc_timestamp
from email_to_disk.analysis.schema import SCHEMA_VERSION, EmailAnalysis
from email_to_disk.llm import compute_chunk_budget, split_text

if TYPE_CHECKING:
    from email_to_disk.llm import BaseLLMProvider
    from email_to_disk.settings import PipelineSettings
    from email_to_disk.storage import EmailContext


def get_system_prompt(target_language: str = "") -> str:
    """System prompt for the prose strategy.

    ``target_language`` is accepted and ignored - it exists only so the old
    call signature keeps working. Analysis is always produced in the source
    language; see the module docstring.
    """
    return (
        "You are a meticulous communications analyst.\n"
        "Your task is to analyze email communications and attached document contents to "
        "extract precise facts, sender/recipient interactions, and timeline events.\n"
        "CRITICAL MANDATE: Write your ENTIRE response in the same language as the input. "
        "Do not translate anything.\n"
        "Be objective, concise, and highlight verifiable facts, decisions, payments, dates, "
        "and action items."
    )


def build_analysis_prompt(ctx: "EmailContext", budget_chars: int | None = None) -> str:
    """The original prompt structure, minus the language-switching mandate."""
    prompt = f"""ANALYZE THE FOLLOWING EMAIL COMMUNICATION IN ITS ORIGINAL LANGUAGE:

Folder / ID: {ctx.folder_name}
Timestamp: {ctx.date_str}
Subject: {ctx.subject}

--- EMAIL MESSAGE BODY ---
{ctx.body_text if ctx.body_text else "[No Text Body]"}
"""

    if ctx.attachment_texts:
        prompt += "\n--- ATTACHED DOCUMENTS (MARKDOWN EXTRACTS) ---\n"
        for filename, content in ctx.attachment_texts.items():
            prompt += f"\n[Attachment: {filename}]\n{_fit(content, budget_chars)}\n"

    prompt += """
--- INSTRUCTIONS ---
Provide a structured analysis in Markdown using the exact headers below:

### 1. Who Wrote What to Whom
- **Sender:** [Name / Email if identified]
- **Recipient(s):** [Name / Email if identified]
- **Core Message:** [1-2 sentences summarizing key intent]

### 2. Key Facts & Decisions
- [Fact/Decision 1]
- [Fact/Decision 2]

### 3. Chronological Events / Mentioned Dates
- **[YYYY-MM-DD / Date mentioned]**: [Event description]
"""
    return prompt


def _fit(content: str, budget_chars: int | None) -> str:
    """Keep as much of ``content`` as the context budget allows, on a clean boundary."""
    if budget_chars is None or len(content) <= budget_chars:
        return content
    pieces = split_text(content, budget_tokens=max(1, budget_chars // 4))
    return pieces[0] if pieces else content[:budget_chars]


class ProseAnalyzer:
    """One LLM call per email, free-form Markdown out."""

    name = "prose"

    def analyze(
        self,
        ctx: "EmailContext",
        llm: "BaseLLMProvider",
        settings: "PipelineSettings",
    ) -> EmailAnalysis:
        system_prompt = get_system_prompt()
        budget_chars = _attachment_budget_chars(ctx, settings, system_prompt)
        prompt = build_analysis_prompt(ctx, budget_chars=budget_chars)
        text = llm.generate(prompt, system_prompt=system_prompt)

        return EmailAnalysis(
            schema_version=SCHEMA_VERSION,
            message_uid=ctx.uid,
            sent_at=ctx.sent_at or ctx.date_str,
            subject=ctx.subject,
            language="",
            participants=ctx.header_participants(),
            gist=text,
            events=(),
            action_items=(),
            model=settings.llm.model,
            generated_at=utc_timestamp(),
            strategy=self.name,
            folder=ctx.folder_name,
        )


def _attachment_budget_chars(
    ctx: "EmailContext", settings: "PipelineSettings", system_prompt: str
) -> int | None:
    """Characters of attachment text this single call can afford, shared evenly.

    Returns None when everything fits, so the common case is untouched.
    """
    if not ctx.attachment_texts:
        return None
    analysis = settings.analysis
    try:
        budget_tokens = compute_chunk_budget(
            settings.llm.num_ctx,
            system_prompt=system_prompt,
            prompt_overhead_tokens=analysis.prompt_overhead_tokens,
            response_reserve_tokens=analysis.response_reserve_tokens,
        )
    except ValueError:
        return None
    budget_chars = int(budget_tokens * 4) - len(ctx.body_text or "")
    return max(1000, budget_chars // len(ctx.attachment_texts))
