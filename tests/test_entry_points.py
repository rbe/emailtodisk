"""Every console script imports and starts in a fresh interpreter.

The rest of the suite cannot see an import-order defect: pytest itself loads
``email.message`` (through ``importlib.metadata``) long before any test
imports this package, so a module that uses ``email.message`` without
importing it passes every in-process test and still crashes ``corpus`` on the
first line - on every Python before 3.14, where annotations stopped being
evaluated at definition time. Only a new process sees what a user's shell
sees, which is why these tests spawn one.
"""

from __future__ import annotations

from pathlib import Path
import re
import subprocess
import sys

import pytest

_PYPROJECT = Path(__file__).resolve().parent.parent / "pyproject.toml"


def _console_scripts() -> dict[str, str]:
    """``name -> "module:function"`` from ``[project.scripts]``.

    Read with a regex rather than ``tomllib`` because ``tomllib`` arrived in
    3.11 and this project supports 3.10 - the version where the defect this
    file exists for is most likely to be met.
    """
    text = _PYPROJECT.read_text(encoding="utf-8")
    section = re.search(
        r"^\[project\.scripts\]\n(?P<body>.*?)(?=^\[)", text, re.M | re.S
    )
    assert section is not None, "pyproject.toml has no [project.scripts] section"
    return dict(re.findall(r'^([\w-]+)\s*=\s*"([\w.]+:\w+)"', section["body"], re.M))


def _run(code: str, tmp_path: Path) -> subprocess.CompletedProcess:
    # cwd is a scratch directory so neither the repository root nor `tests`
    # lands on sys.path by accident: the import must succeed the way an
    # installed console script's does.
    return subprocess.run(
        [sys.executable, "-c", code],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=120,
    )


def test_pyproject_declares_the_console_scripts():
    """id: ADR-0010"""
    assert "corpus" in _console_scripts()


@pytest.mark.parametrize("name", sorted(_console_scripts()))
def test_console_script_imports_in_a_fresh_interpreter(name, tmp_path):
    """id: ADR-0010"""
    module, function = _console_scripts()[name].split(":")
    result = _run(
        f"import importlib; getattr(importlib.import_module({module!r}), {function!r})",
        tmp_path,
    )
    assert result.returncode == 0, f"{name} -> {module}:{function}\n{result.stderr}"


#: Each package imported *first*, in its own process. An import cycle only
#: bites the module that enters it first - `archive.annotations` imported
#: `analysis`, whose __init__ rendered, which imported `archive.annotations`
#: back half-initialised - so importing everything in one process proves
#: nothing about any order but the one it happened to use.
_PACKAGES = (
    "email_to_disk.acquire",
    "email_to_disk.analysis",
    "email_to_disk.archive.annotations",
    "email_to_disk.convert",
    "email_to_disk.diag",
    "email_to_disk.index",
    "email_to_disk.llm",
    "email_to_disk.serve",
)


@pytest.mark.parametrize("module", _PACKAGES)
def test_package_imports_first_in_a_fresh_interpreter(module, tmp_path):
    """id: ADR-0010"""
    result = _run(f"import {module}", tmp_path)
    assert result.returncode == 0, f"{module}\n{result.stderr}"


def test_corpus_help_runs_in_a_fresh_interpreter(tmp_path):
    """id: ADR-0010"""
    result = _run(
        "import sys\n"
        "from email_to_disk.cli import main\n"
        "sys.argv = ['corpus', '--help']\n"
        "main()\n",
        tmp_path,
    )
    assert result.returncode == 0, result.stderr
    assert "import-imap" in result.stdout
