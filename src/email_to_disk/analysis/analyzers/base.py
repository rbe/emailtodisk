"""The Analyzer strategy contract.

Two strategies exist: ``prose`` (the pipeline's original single-call
behaviour, preserved so it can be switched back to) and ``structured`` (typed
record extraction). Both return an ``EmailAnalysis``, so storage, verification
and rendering downstream do not care which one ran.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, runtime_checkable

from email_to_disk.analysis.schema import EmailAnalysis

if TYPE_CHECKING:
    from email_to_disk.llm import BaseLLMProvider
    from email_to_disk.settings import PipelineSettings
    from email_to_disk.storage import AnalysisUnit


@runtime_checkable
class Analyzer(Protocol):
    """Turns one email's context into an ``EmailAnalysis``."""

    name: str

    def analyze(
        self,
        ctx: "AnalysisUnit",
        llm: "BaseLLMProvider",
        settings: "PipelineSettings",
    ) -> EmailAnalysis:
        ...


def utc_timestamp() -> str:
    """Generation timestamp for an analysis, in UTC and second precision."""
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()
