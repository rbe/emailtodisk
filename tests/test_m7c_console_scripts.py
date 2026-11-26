"""``corpus`` is the one console script (decided 9 November, module 7).

``email-pipeline`` was kept for one release after the rename to ``corpus``
(wave 49), and ``email-to-disk``, ``convert-pdfs``, ``summarize-timeline`` and
``translate-markdown`` were per-stage shims from before ``cli.COMMANDS``. Each
was a second way in that did not have every flag the command line has.
"""

from __future__ import annotations

from tests.test_entry_points import _console_scripts

LEGACY = (
    "email-pipeline",
    "email-to-disk",
    "convert-pdfs",
    "summarize-timeline",
    "translate-markdown",
)


def test_corpus_is_the_only_console_script():
    """id: ADR-0010"""
    assert _console_scripts() == {"corpus": "email_to_disk.cli:main"}


def test_the_stage_modules_no_longer_carry_their_own_entry_point():
    """The shims' ``main`` functions went with them; ``cli.main`` is the entry.

    id: ADR-0010
    """
    from email_to_disk.analysis import pipeline, translator
    from email_to_disk.convert import driver

    for module in (pipeline, translator, driver):
        assert not hasattr(module, "main"), module.__name__
