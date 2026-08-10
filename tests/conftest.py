"""Shared pytest fixtures.

Nothing in this file (or anything it depends on) touches the network,
IMAP, or Ollama - see tests/fixtures/documents.py and tests/fixtures/mailbox.py.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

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
