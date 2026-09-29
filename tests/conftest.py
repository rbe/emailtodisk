"""Shared pytest fixtures.

Nothing in this file (or anything it depends on) touches the network,
IMAP, or Ollama - see tests/fixtures/documents.py and tests/fixtures/mailbox.py.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

# No time-zone pin. The suite once set TZ=Europe/Berlin here because the
# archive filed every timestamp on the importing machine's clock (audit L4,
# review RP2). It files in the declared `time_zone` now (DECISIONS #32), so the
# machine's zone must not matter, and the suite runs on whatever zone the
# machine has; `test_time_frame` and the RP2 tests pin other zones on purpose.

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
