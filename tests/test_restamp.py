"""Tests for the one-off prompt_hash restamp script (bug 46's aftermath).

The script exists to *suppress* a re-run, so every test here is about what it
refuses to touch. Restamping the wrong file is silent and costs the user a
stale analysis they will never be told about; failing to restamp one costs a
re-analysis they were going to pay for anyway. The asymmetry is the design.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import pytest

from email_to_disk.analysis.analyzers.structured import system_prompt_for
from email_to_disk.analysis.prompts import prompt_id


def _load_script():
    """Import the script by path - it lives in scripts/, not the package."""
    path = Path(__file__).resolve().parent.parent / "scripts" / "restamp_prompt_hash.py"
    spec = importlib.util.spec_from_file_location("restamp_prompt_hash", path)
    module = importlib.util.module_from_spec(spec)
    # Registered before exec because @dataclass resolves annotations through
    # sys.modules[cls.__module__], which is None for an unregistered module.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


restamp_script = _load_script()


def _analysis_file(root: Path, name: str, prompt_hash: str, **extra) -> Path:
    """A minimal analysis.json in a folder list_unit_dirs will return."""
    unit_dir = root / f"2026-01-01_{name}"
    unit_dir.mkdir(parents=True, exist_ok=True)
    record = {
        "schema_version": 5,
        "message_uid": name,
        "subject": "s",
        "prompt_hash": prompt_hash,
        "model": "m",
        "events": [],
        **extra,
    }
    path = unit_dir / "analysis.json"
    path.write_text(json.dumps(record, indent=2), encoding="utf-8")
    return path


@pytest.fixture
def mailbox(tmp_path: Path, settings_for):
    """A mailbox holding one file of every kind the script must tell apart."""
    root = tmp_path / "mailbox"
    root.mkdir()
    settings = settings_for(root)
    prompt = system_prompt_for(settings)
    old = restamp_script.legacy_prompt_id(prompt)

    _analysis_file(root, "old_style", old)
    _analysis_file(root, "current", prompt_id(prompt))
    _analysis_file(root, "other_prompt", "0000deadbeef")
    _analysis_file(root, "no_hash", "")
    return root, settings, old


def test_a_dry_run_writes_nothing(mailbox):
    """id: ADR-0007"""
    root, settings, old = mailbox
    before = {p: p.read_bytes() for p in root.rglob("analysis.json")}

    report = restamp_script.restamp(settings, apply=False)

    assert len(report.restamped) == 1
    assert all(p.read_bytes() == body for p, body in before.items()), "dry run wrote"


def test_apply_translates_only_the_prose_only_hash(mailbox):
    """id: ADR-0007"""
    root, settings, old = mailbox
    new = prompt_id(system_prompt_for(settings))

    restamp_script.restamp(settings, apply=True)

    stored = {
        p.parent.name.split("_", 1)[1]: json.loads(p.read_text())["prompt_hash"]
        for p in root.rglob("analysis.json")
    }
    assert stored["old_style"] == new, "the one file it exists for"
    assert stored["current"] == new
    assert stored["other_prompt"] == "0000deadbeef", (
        "a different prompt is genuinely stale"
    )
    assert stored["no_hash"] == "", "unknown must not become a guess"


def test_a_hash_from_another_prompt_is_never_translated(tmp_path: Path, settings_for):
    """The whole safety property. A prose-only hash of *some other* prompt looks
    exactly like the one we translate, minus the equality check.

    id: ADR-0007
    """
    root = tmp_path / "mailbox"
    root.mkdir()
    settings = settings_for(root)
    foreign = hashlib.sha256(
        b"a prompt this mailbox was never analysed under"
    ).hexdigest()[:12]
    _analysis_file(root, "foreign", foreign)

    report = restamp_script.restamp(settings, apply=True)

    assert report.restamped == []
    assert (
        json.loads((root / "2026-01-01_foreign" / "analysis.json").read_text())[
            "prompt_hash"
        ]
        == foreign
    )


def test_nothing_but_prompt_hash_is_touched(tmp_path: Path, settings_for):
    """No migration runs and no field is added: schema_version in particular
    must survive, or a restamp would quietly upgrade files as a side effect.

    id: ADR-0007
    """
    root = tmp_path / "mailbox"
    root.mkdir()
    settings = settings_for(root)
    old = restamp_script.legacy_prompt_id(system_prompt_for(settings))
    path = _analysis_file(
        root, "rich", old, schema_version=5, gist="unchanged", language="de"
    )
    before = json.loads(path.read_text())

    restamp_script.restamp(settings, apply=True)

    after = json.loads(path.read_text())
    assert after.pop("prompt_hash") != before.pop("prompt_hash")
    assert after == before, "a field other than prompt_hash moved"


def test_a_corrupt_record_is_reported_and_left_alone(tmp_path: Path, settings_for):
    """id: ADR-0007"""
    root = tmp_path / "mailbox"
    root.mkdir()
    settings = settings_for(root)
    unit_dir = root / "2026-01-01_broken"
    unit_dir.mkdir()
    (unit_dir / "analysis.json").write_text("{not json", encoding="utf-8")

    report = restamp_script.restamp(settings, apply=True)

    assert len(report.unreadable) == 1
    assert (unit_dir / "analysis.json").read_text() == "{not json"


def test_a_json_array_is_not_a_record(tmp_path: Path, settings_for):
    """json.loads succeeds on a list; .get would then raise mid-walk.

    id: ADR-0007
    """
    root = tmp_path / "mailbox"
    root.mkdir()
    settings = settings_for(root)
    unit_dir = root / "2026-01-01_array"
    unit_dir.mkdir()
    (unit_dir / "analysis.json").write_text("[1, 2, 3]", encoding="utf-8")

    report = restamp_script.restamp(settings, apply=True)

    assert len(report.unreadable) == 1


def test_a_restamped_analysis_is_no_longer_stale(mailbox):
    """The end of the chain: the point of the script is this predicate flipping.

    id: ADR-0007
    """
    from email_to_disk.analysis.pipeline import _prompt_changed_since_analysis
    from email_to_disk.analysis.store import load

    root, settings, old = mailbox
    unit_dir = root / "2026-01-01_old_style"

    before = load(unit_dir, upgrade_in_place=False)
    assert _prompt_changed_since_analysis(settings, before), (
        "precondition: it was stale"
    )

    restamp_script.restamp(settings, apply=True)

    after = load(unit_dir, upgrade_in_place=False)
    assert not _prompt_changed_since_analysis(settings, after)


def test_hidden_superseded_folders_are_skipped(mailbox):
    """dedupe moves duplicates into a hidden area. Restamping them would make a
    superseded copy look current if it were ever moved back.

    id: ADR-0007
    """
    root, settings, old = mailbox
    hidden = root / ".superseded-x" / "2026-01-01_dupe"
    hidden.mkdir(parents=True)
    (hidden / "analysis.json").write_text(
        json.dumps({"schema_version": 5, "prompt_hash": old}), encoding="utf-8"
    )

    restamp_script.restamp(settings, apply=True)

    assert json.loads((hidden / "analysis.json").read_text())["prompt_hash"] == old
