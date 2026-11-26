#!/usr/bin/env python3
"""Run pytest for `make coverage` and `make test-changed`.

The scripts of the r-project-report skill run `unittest`. This project's
tests are pytest functions with fixtures, which `unittest` does not
collect. This module does the same two jobs with pytest and reuses the
helpers of the skill, so the coverage map and the selection keep the
skill's formats:

    pytest_contract.py cover      write build/coverage/coverage.xml and covered.json
    pytest_contract.py changed    run the tests that cover the files of the diff
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parent.parent
SKILL_SCRIPTS = ROOT / ".claude" / "skills" / "r-project-report" / "scripts"


def skill_module(name: str) -> ModuleType:
    """Load one script of the r-project-report skill as a module."""
    path = SKILL_SCRIPTS / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"_project_report_{name}", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def node_id(test_id: str) -> str | None:
    """`tests.test_x.TestY.test_z` as the pytest node `tests/test_x.py::TestY::test_z`."""
    parts = test_id.split(".")
    for cut in range(len(parts), 0, -1):
        path = ROOT.joinpath(*parts[:cut]).with_suffix(".py")
        if path.is_file():
            rest = parts[cut:]
            relative = path.relative_to(ROOT).as_posix()
            return "::".join([relative, *rest]) if rest else relative
    return None


def cover() -> int:
    """Run the whole suite under coverage.py and write the coverage map."""
    import coverage
    import pytest
    from coverage.context import qualname_from_frame

    helpers = skill_module("cover_tests")
    sys.path.insert(0, str(ROOT))
    sys.path.insert(0, str(ROOT / "src"))
    reads: dict[str, set[str]] = {}

    def audit(event: str, args: tuple) -> None:
        if event != "open" or not args:
            return
        test_id = helpers.current_test(qualname_from_frame)
        if not test_id:
            return
        relative = helpers.relative_data_file(ROOT, args[0])
        if relative is not None:
            reads.setdefault(test_id, set()).add(relative)

    destination = ROOT / "build" / "coverage"
    destination.mkdir(parents=True, exist_ok=True)
    cov = coverage.Coverage(config_file=str(ROOT / ".coveragerc"))
    sys.addaudithook(audit)
    cov.start()
    code = 1
    try:
        code = int(pytest.main(["-q", "-p", "no:cacheprovider"]))
    finally:
        cov.stop()
        cov.save()
        covered = helpers.sibling("select_tests").merge_covered(
            helpers.measured_files(ROOT, cov.get_data()), reads
        )
        (destination / "covered.json").write_text(
            json.dumps(covered, indent=2) + "\n", encoding="utf-8"
        )
        cov.xml_report(outfile=str(destination / "coverage.xml"))
    return code


def changed() -> int:
    """Run the tests that the coverage map names for the files of the diff."""
    import pytest

    coverage_dir = ROOT / "build" / "coverage"
    covered_path = coverage_dir / "covered.json"
    changed_path = coverage_dir / "changed.txt"
    if not covered_path.is_file():
        print(
            "test-changed: coverage map is missing. Run make coverage. "
            "make test runs the full suite.",
            file=sys.stderr,
        )
        return 1
    if not changed_path.is_file():
        print(
            "test-changed: diff list is missing. Run make test-changed.",
            file=sys.stderr,
        )
        return 1
    files = [
        line.strip()
        for line in changed_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    covered = json.loads(covered_path.read_text(encoding="utf-8"))
    chosen = skill_module("select_tests").select(files, covered)
    nodes = sorted({node for node in map(node_id, chosen) if node})
    if not nodes:
        print(
            "test-changed: no test covers the changed files. make test runs the full suite."
        )
        return 0
    print(f"test-changed: {len(nodes)} tests", flush=True)
    return int(pytest.main(["-q", "-p", "no:cacheprovider", *nodes]))


def main(argv: list[str]) -> int:
    if argv[1:] == ["cover"]:
        return cover()
    if argv[1:] == ["changed"]:
        return changed()
    print("usage: pytest_contract.py cover | changed", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
