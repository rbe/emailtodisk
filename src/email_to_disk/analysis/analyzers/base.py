"""The contract of an analyzer.

``StructuredAnalyzer`` is the only one. An analyzer returns an ``EmailAnalysis``, so
storage, verification and rendering downstream do not care how it was made.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, runtime_checkable

from email_to_disk.analysis.schema import EmailAnalysis

if TYPE_CHECKING:
    from email_to_disk.llm import BaseLLMProvider
    from email_to_disk.settings import PipelineSettings
    from email_to_disk.archive.storage import AnalysisUnit


@runtime_checkable
class Analyzer(Protocol):
    """Turns one email's context into an ``EmailAnalysis``."""

    name: str

    def analyze(
        self,
        ctx: "AnalysisUnit",
        llm: "BaseLLMProvider",
        settings: "PipelineSettings",
    ) -> EmailAnalysis: ...
