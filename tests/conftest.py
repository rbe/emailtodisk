"""Shared pytest fixtures.

Nothing in this file (or anything it depends on) touches the network,
IMAP, or Ollama - see tests/fixtures/documents.py and tests/fixtures/mailbox.py.
"""

from __future__ import annotations

import os
from pathlib import Path
import time
from typing import Any, Callable

# The archive still files every timestamp in the importing machine's local time
# (audit L4, docs/AUDIT-2026-09-28.md RP2), and the fixtures were written on a
# Europe/Berlin machine: two export tests expected a 10:00 folder for a
# `+0100` 10:00 Date header and got 09:00 on a UTC runner. Pinned here, before
# any test module is imported, so the suite gives one answer on every machine
# until timestamps stop depending on the clock of whoever ran the import.
os.environ["TZ"] = "Europe/Berlin"
if hasattr(time, "tzset"):  # POSIX only; Windows has no tzset
    time.tzset()

import pytest

from email_to_disk.settings import PipelineSettings
from tests.fixtures import MailboxSpec, build_mailbox

SettingsFactory = Callable[..., PipelineSettings]


@pytest.fixture
def synthetic_mailbox(tmp_path: Path) -> Path:
    """The default synthetic mailbox corpus, exported into tmp_path."""
    return build_mailbox(tmp_path / "mailbox", MailboxSpec())


@pytest.fixture
def settings_for() -> SettingsFactory:
    """Factory returning a PipelineSettings pointing at a given root.

    Hermetic by construction: ``config_file=None`` and an explicit empty
    ``env`` mapping mean this can never pick up the user's real
    config.json (which lives at the project root and holds real IMAP
    settings) or the real process environment, regardless of the test's
    current working directory. Pass keyword overrides using the same
    dotted keys as ``PipelineSettings.resolve``'s ``overrides`` mapping
    (e.g. ``settings_for(root, **{"llm.model": "x"})``).
    """

    def _factory(root: Path, **overrides: Any) -> PipelineSettings:
        merged: dict[str, Any] = {"output_dir": str(root), **overrides}
        return PipelineSettings.resolve(config_file=None, env={}, overrides=merged)

    return _factory


def pytest_addoption(parser):
    parser.addoption(
        "--run-model",
        action="store_true",
        default=False,
        help="Run tests that need a local model (see the extraction_facts marker).",
    )
    parser.addoption(
        "--run-ocr",
        action="store_true",
        default=False,
        help="Run tests that shell out to Tesseract (see the ocr marker).",
    )


def pytest_collection_modifyitems(config, items):
    """Skip model-backed tests unless asked for.

    The suite is hermetic by design and runs in seconds; a test that needs
    inference cannot live in it without destroying both properties. Opt-in
    rather than auto-detected, because "the server happens to be up" is not a
    decision anyone made.
    """
    if not config.getoption("--run-model"):
        skip_model = pytest.mark.skip(reason="needs a local model: pass --run-model")
        for item in items:
            if "extraction_facts" in item.keywords or "relation_facts" in item.keywords:
                item.add_marker(skip_model)

    # Same argument, different dependency: OCR of a full page costs about a
    # second, and Tesseract's `osd` data is not on every machine.
    if not config.getoption("--run-ocr"):
        skip_ocr = pytest.mark.skip(reason="needs tesseract + osd data: pass --run-ocr")
        for item in items:
            if "ocr" in item.keywords:
                item.add_marker(skip_ocr)
