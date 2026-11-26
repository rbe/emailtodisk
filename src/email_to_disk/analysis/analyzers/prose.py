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

from email_to_disk.archive import timestamps
from email_to_disk.analysis.progress import CallProgress
from email_to_disk.analysis.prompts import load_prompt, render_prompt
from email_to_disk.analysis.schema import SCHEMA_VERSION, EmailAnalysis
from email_to_disk.llm import compute_chunk_budget, split_text

if TYPE_CHECKING:
    from email_to_disk.llm import BaseLLMProvider
    from email_to_disk.settings import PipelineSettings
    from email_to_disk.archive.storage import AnalysisUnit


def get_system_prompt(
    target_language: str = "", *, prompt_dir: str | None = None
) -> str:
    """System prompt for the prose strategy.

    ``target_language`` is accepted and ignored - it exists only so the old
    call signature keeps working. Analysis is always produced in the source
    language; see the module docstring.

    ``prompt_dir`` is keyword-only precisely because ``target_language`` holds
    the first position: passing an override directory positionally would land
    it in the ignored argument and silently use the packaged prompt.
    """
    return load_prompt("prose_system", prompt_dir)


def build_analysis_prompt(
    ctx: "AnalysisUnit",
    budget_chars: int | None = None,
    prompt_dir: str | None = None,
) -> str:
    """The original prompt structure, minus the language-switching mandate.

    The attachment section is assembled here and passed in as one value: the
    prompt file describes a document, and "repeat this block per attachment" is
    control flow, not prose.
    """
    attachments = ""
    if ctx.documents:
        attachments = "\n--- ATTACHED DOCUMENTS (MARKDOWN EXTRACTS) ---\n"
        for filename, content in ctx.documents.items():
            attachments += (
                f"\n[Attachment: {filename}]\n{_fit(content, budget_chars)}\n"
            )

    return render_prompt(
        "prose_analysis",
        prompt_dir,
        folder=ctx.unit_name,
        timestamp=ctx.date_str,
        subject=ctx.subject,
        body=ctx.body_text if ctx.body_text else "[No Text Body]",
        attachments=attachments,
    )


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
        ctx: "AnalysisUnit",
        llm: "BaseLLMProvider",
        settings: "PipelineSettings",
    ) -> EmailAnalysis:
        prompt_dir = settings.analysis.prompt_dir or None
        system_prompt = get_system_prompt(prompt_dir=prompt_dir)
        budget_chars = _attachment_budget_chars(ctx, settings, system_prompt)
        prompt = build_analysis_prompt(
            ctx, budget_chars=budget_chars, prompt_dir=prompt_dir
        )
        # One call per unit by definition, so the plan is a count of one.
        with CallProgress(1, show_output=settings.show_output).call(llm):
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
            generated_at=timestamps.now(),
            strategy=self.name,
            folder=ctx.unit_name,
        )


def _attachment_budget_chars(
    ctx: "AnalysisUnit", settings: "PipelineSettings", system_prompt: str
) -> int | None:
    """Characters of attachment text this single call can afford, shared evenly.

    Returns None when everything fits, so the common case is untouched.
    """
    if not ctx.documents:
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
    return max(1000, budget_chars // len(ctx.documents))
