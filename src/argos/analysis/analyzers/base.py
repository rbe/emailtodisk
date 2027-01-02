"""The contract of an analyzer.

``StructuredAnalyzer`` is the only one. An analyzer returns an ``EmailAnalysis``, so
storage, verification and rendering downstream do not care how it was made.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, runtime_checkable

from argos.analysis.schema import EmailAnalysis

if TYPE_CHECKING:
    from argos.llm import BaseLLMProvider
    from argos.settings import PipelineSettings
    from argos.archive.storage import AnalysisUnit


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
