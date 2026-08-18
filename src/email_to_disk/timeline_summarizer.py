"""Thin shim over ``email_to_disk.analysis``.

The analysis stage now lives in its own package. This module stays because
``summarize-timeline`` is a console script and ``cli.py`` imports
``process_mailbox_timeline`` from here; everything below is a re-export or a
compatibility wrapper.
"""

from __future__ import annotations

import argparse

from email_to_disk.analysis.analyzers.prose import build_analysis_prompt, get_system_prompt
from email_to_disk.analysis.pipeline import process_mailbox_timeline, render_mailbox
from email_to_disk.analysis.render import render_master_timeline
from email_to_disk.analysis.schema import EmailAnalysis
from email_to_disk.settings import PipelineSettings, build_overrides
from email_to_disk.storage import AnalysisUnit, ArchiveStorage

__all__ = [
    "AnalysisUnit",
    "ArchiveStorage",
    "build_analysis_prompt",
    "generate_master_timeline",
    "get_system_prompt",
    "main",
    "process_mailbox_timeline",
    "render_mailbox",
]


def generate_master_timeline(
        storage: ArchiveStorage,
        analyses: list[EmailAnalysis],
        target_language: str = "",
) -> None:
    """Write ``MASTER_TIMELINE.md`` from a list of analyses.

    ``target_language`` is accepted and ignored: the timeline is rendered in
    the source language of each message, and translation is a separate pass.
    """
    storage.write_master_timeline(render_master_timeline(analyses))


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Extract typed records and a timeline from exported emails, locally."
    )
    parser.add_argument("--dir", type=str, default=None)
    parser.add_argument("--model", type=str, default=None)
    parser.add_argument(
        "--strategy",
        type=str,
        default=None,
        choices=["structured", "prose"],
        help="Analysis strategy (default: structured)",
    )
    parser.add_argument(
        "--min-confidence",
        type=float,
        default=None,
        help="Drop records the model scored below this confidence",
    )
    parser.add_argument(
        "--keep-unverified",
        action="store_false",
        dest="drop_unverified",
        default=None,
        help="Keep records whose quote is absent from the source, flagged instead of dropped",
    )
    parser.add_argument(
        "--lang",
        type=str,
        default=None,
        help="Target language for a later translation pass (analysis stays in the source language)",
    )
    parser.add_argument("--force", action="store_true", default=None)
    args = parser.parse_args()

    settings = PipelineSettings.resolve(overrides=build_overrides(args))
    process_mailbox_timeline(settings)


if __name__ == "__main__":
    main()
