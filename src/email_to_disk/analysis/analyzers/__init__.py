"""Analyzer strategies and their registry.

``settings.analysis.strategy`` selects one by name, so the old prose behaviour
and the new typed extraction can be switched between without a code change.
"""

from __future__ import annotations

from email_to_disk.analysis.analyzers.base import Analyzer
from email_to_disk.analysis.analyzers.prose import ProseAnalyzer
from email_to_disk.analysis.analyzers.structured import StructuredAnalyzer

# Name -> analyzer class. Adding a strategy is one line here plus the class.
ANALYZER_REGISTRY: dict[str, type] = {
    ProseAnalyzer.name: ProseAnalyzer,
    StructuredAnalyzer.name: StructuredAnalyzer,
}

DEFAULT_STRATEGY = StructuredAnalyzer.name


class UnknownAnalyzerError(ValueError):
    pass


def get_analyzer(name: str) -> Analyzer:
    """Instantiate the named strategy, or raise with the available names."""
    analyzer_cls = ANALYZER_REGISTRY.get((name or "").strip().lower())
    if analyzer_cls is None:
        raise UnknownAnalyzerError(
            f"Unknown analysis strategy {name!r}. Available: {sorted(ANALYZER_REGISTRY)}"
        )
    return analyzer_cls()


__all__ = [
    "ANALYZER_REGISTRY",
    "Analyzer",
    "DEFAULT_STRATEGY",
    "ProseAnalyzer",
    "StructuredAnalyzer",
    "UnknownAnalyzerError",
    "get_analyzer",
]
