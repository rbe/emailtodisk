"""The installed dependencies have the versions of ``uv.lock``.

docs/adr/ADR-0013.md states the rule for the image of ``make setup``. Before
the fix, the image installed the newest versions that the ranges of
``pyproject.toml`` allow. lxml 6.2.0 then broke 7 tests that read a ``.docx``
file, while ``uv.lock`` held lxml 6.1.1.

A package of the lock file that is not installed is skipped: its platform
marker excludes this machine, such as a package for Windows only.
"""

from __future__ import annotations

import re
import tomllib
from importlib import metadata
from pathlib import Path

LOCK_FILE = Path(__file__).resolve().parents[1] / "uv.lock"


def _canonical(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _locked_registry_versions() -> dict[str, set[str]]:
    lock = tomllib.loads(LOCK_FILE.read_text(encoding="utf-8"))
    versions: dict[str, set[str]] = {}
    for package in lock["package"]:
        if "registry" not in package.get("source", {}):
            continue
        versions.setdefault(_canonical(package["name"]), set()).add(package["version"])
    return versions


def _installed_versions() -> dict[str, str]:
    return {
        _canonical(dist.metadata["Name"]): dist.version
        for dist in metadata.distributions()
    }


def test_each_installed_dependency_has_the_locked_version() -> None:
    """id: ADR-0013"""
    installed = _installed_versions()
    locked = _locked_registry_versions()
    wrong = {
        name: (installed[name], sorted(versions))
        for name, versions in locked.items()
        if name in installed and installed[name] not in versions
    }
    assert wrong == {}, f"installed version differs from uv.lock: {wrong}"


def test_lxml_is_checked() -> None:
    """The defect of 28 November 2026 was lxml. If lxml were not installed,
    the test above would pass without checking it.

    id: ADR-0013
    """
    assert "lxml" in _installed_versions()
    assert "lxml" in _locked_registry_versions()
