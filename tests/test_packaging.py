"""What the wheel of `pyproject.toml` holds, read from its build table.

Building a wheel needs hatchling from the network, so the tests read the
table that decides what goes in, not a built wheel. `pip install .` once
failed because the static folder was named under `packages` and again under
`force-include`, and hatchling refused the second copy of each file.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC = "src/email_to_disk/serve/static"
REACT_BUILD = f"{STATIC}/app/"


def wheel_table() -> dict:
    with (ROOT / "pyproject.toml").open("rb") as handle:
        return tomllib.load(handle)["tool"]["hatch"]["build"]["targets"]["wheel"]


def test_no_folder_of_a_package_is_forced_into_the_wheel_a_second_time():
    """id: ADR-0014"""
    wheel = wheel_table()

    packages = [Path(package) for package in wheel["packages"]]
    forced = [Path(source) for source in wheel.get("force-include", {})]

    assert [
        str(source)
        for source in forced
        if any(source == package or package in source.parents for package in packages)
    ] == []


def test_the_static_folder_is_in_a_package_and_the_built_page_is_an_artifact():
    """id: ADR-0014"""
    wheel = wheel_table()

    assert any(Path(STATIC).is_relative_to(package) for package in wheel["packages"])
    assert REACT_BUILD in wheel["artifacts"]
    ignored = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert REACT_BUILD in ignored
