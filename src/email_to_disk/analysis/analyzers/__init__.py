"""The analyzer that turns one unit into typed records."""

from __future__ import annotations

from email_to_disk.analysis.analyzers.base import Analyzer
from email_to_disk.analysis.analyzers.structured import StructuredAnalyzer

__all__ = ["Analyzer", "StructuredAnalyzer"]
