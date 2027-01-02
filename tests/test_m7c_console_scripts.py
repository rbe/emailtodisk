"""``argos`` is the one console script (decided 9 November, module 7).

Until 0.17.0 it was ``corpus``. ``email-pipeline`` was kept for one release after
the rename to ``corpus`` (wave 49), and ``email-to-disk``, ``convert-pdfs``, ``summarize-timeline`` and
``translate-markdown`` were per-stage shims from before ``cli.COMMANDS``. Each
was a second way in that did not have every flag the command line has.
"""

from __future__ import annotations

from tests.test_entry_points import _console_scripts

LEGACY = (
    "corpus",
    "email-pipeline",
    "email-to-disk",
    "convert-pdfs",
    "summarize-timeline",
    "translate-markdown",
)


def test_argos_is_the_only_console_script():
    """id: ADR-0010"""
    assert _console_scripts() == {"argos": "argos.cli:main"}


def test_the_stage_modules_no_longer_carry_their_own_entry_point():
    """The shims' ``main`` functions went with them; ``cli.main`` is the entry.

    id: ADR-0010
    """
    from argos.analysis import pipeline, translator
    from argos.convert import driver

    for module in (pipeline, translator, driver):
        assert not hasattr(module, "main"), module.__name__
