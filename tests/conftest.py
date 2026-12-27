"""Shared pytest fixtures.

Nothing in this file (or anything it depends on) touches the network,
IMAP, or Ollama - see tests/fixtures/documents.py and tests/fixtures/mailbox.py.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

# No time-zone pin. The suite once set TZ=Europe/Berlin here because the
# archive filed every timestamp on the importing machine's clock (audit L4,
# review RP2). It files in the declared `time_zone` now (ADR-0012), so the
# machine's zone must not matter, and the suite runs on whatever zone the
# machine has; `test_time_frame` and the RP2 tests pin other zones on purpose.

import pytest

from email_to_disk.settings import PipelineSettings
from tests.fixtures import MailboxSpec, build_mailbox

SettingsFactory = Callable[..., PipelineSettings]


@pytest.fixture(autouse=True)
def _no_speech_engine_on_this_machine(request, monkeypatch):
    """No test finds a transcriber or ffmpeg the machine happens to have.

    The audio converter looks its programs up on PATH. Left alone, a failure
    reason - which a ZIP writes into its sidecar - would differ between a
    machine with whisper.cpp and one without, and a test could start a real
    transcription. A test that wants an engine replaces ``state.which`` itself;
    the opt-in ``asr`` tests are the ones that use the real PATH.
    """
    from email_to_disk.convert.speech import state

    state.reset_checks()
    if "asr" not in request.keywords:
        monkeypatch.setattr(state, "which", lambda name: None)
    yield
    state.reset_checks()


@pytest.fixture(autouse=True)
def _hub_cache_is_empty(request, monkeypatch, tmp_path_factory):
    """An ``hf:`` model setting never reads the developer's real Hugging Face cache.

    Settings carry no environment, so ``hf:`` values are resolved from
    ``os.environ`` at use time; a test that wants a cache sets its own.
    The opt-in ``asr`` tests are the exception: they exist to run the real
    engine with the real model, which an ``hf:`` reference names in the real cache.
    """
    if "asr" in request.keywords:
        return
    monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path_factory.mktemp("empty-hub-cache")))


@pytest.fixture(autouse=True)
def _model_server_of_the_host_is_out_of_reach(request, monkeypatch, tmp_path_factory):
    """``make test`` runs in Podman, where the gate would point localhost at the host.

    A test that wants the container sets the marker itself. The opt-in model
    tests are the exception: they call the model server of the host.
    """
    if {"extraction_facts", "relation_facts"} & set(request.keywords):
        return
    from email_to_disk.llm import podman_host

    absent = tmp_path_factory.mktemp("no-podman") / "containerenv"
    monkeypatch.setattr(podman_host, "CONTAINER_MARKER", absent)


@pytest.fixture
def synthetic_mailbox(tmp_path: Path) -> Path:
    """The default synthetic mailbox corpus, exported into tmp_path."""
    return build_mailbox(tmp_path / "mailbox", MailboxSpec())


@pytest.fixture
def import_folder(tmp_path, monkeypatch) -> Path:
    """``corpus serve`` reads documents and chats below the folder of the test."""
    monkeypatch.setenv("CORPUS_IMPORT_DIR", str(tmp_path))
    return tmp_path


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
    parser.addoption(
        "--run-asr",
        action="store_true",
        default=False,
        help="Run tests that transcribe synthesised speech (see the asr marker).",
    )
    # An option, not an EMAIL_TO_DISK_* variable: every unknown one of those
    # makes each CLI run warn.
    parser.addoption(
        "--asr-model",
        action="store",
        default="",
        help="Path of the speech model file (or hf:ORG/NAME/FILE) the asr tests use.",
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

    # A real transcription takes seconds to minutes and needs whisper.cpp,
    # ffmpeg, a speech synthesiser and a model file nobody downloads for a test.
    if not config.getoption("--run-asr"):
        skip_asr = pytest.mark.skip(
            reason="needs whisper.cpp, ffmpeg and a model: pass --run-asr --asr-model PATH|hf:ORG/NAME/FILE"
        )
        for item in items:
            if "asr" in item.keywords:
                item.add_marker(skip_asr)
