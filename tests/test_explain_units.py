"""``summarize --explain N --unit PATH``: trace the units named, not the first N.

``--unit`` used to parse on summarize and be ignored by ``--explain``, which
took the first N units in archive order whatever was named. Now the names
choose: exactly those units, in the order given, at most N, resolved and
refused by the same code ``summarize --unit`` uses.
"""

from __future__ import annotations

import json
from pathlib import Path

from email_to_disk.analysis.explain import MAX_EXPLAIN, explain_mailbox
from email_to_disk.archive.storage import (
    ArchiveStorage,
    EXPLAIN_FILENAME,
    EXPLAIN_RECORD_FILENAME,
)
from email_to_disk.cli import build_parser, run_summarize
from email_to_disk.settings import PipelineSettings, build_overrides
from tests.test_explain import ThinkingProvider


def _install(monkeypatch, provider) -> list[str]:
    created: list[str] = []

    def factory(*_a, **_k):
        created.append("provider")
        return provider

    monkeypatch.setattr("email_to_disk.analysis.explain.create_provider", factory)
    return created


def _traced(mailbox: Path) -> list[str]:
    """Unit names in the order the run report lists them.

    Only headings that name a unit count: the report embeds the system prompt,
    and a heading in a future prompt must not read as a traced unit.
    """
    report = (mailbox / EXPLAIN_FILENAME).read_text(encoding="utf-8")
    names = {unit_dir.name for unit_dir in ArchiveStorage(mailbox).list_unit_dirs()}
    return [
        line[3:]
        for line in report.splitlines()
        if line.startswith("## ") and line[3:] in names
    ]


def _units(mailbox: Path) -> list[Path]:
    units = ArchiveStorage(mailbox).list_unit_dirs()
    assert len(units) >= 3, "the fixture needs at least three units"
    return units


def test_only_the_named_units_are_traced_in_the_order_given(
    synthetic_mailbox: Path, settings_for, monkeypatch
):
    """id: ADR-0010"""
    units = _units(synthetic_mailbox)
    third, first = units[2], units[0]
    _install(monkeypatch, ThinkingProvider())

    assert (
        explain_mailbox(
            settings_for(synthetic_mailbox), 5, only_units=(third.name, first.name)
        )
        == 0
    )

    assert _traced(synthetic_mailbox) == [third.name, first.name]
    traced = {p.parent for p in synthetic_mailbox.rglob(EXPLAIN_RECORD_FILENAME)}
    assert traced == {third, first}
    record = json.loads((third / EXPLAIN_RECORD_FILENAME).read_text(encoding="utf-8"))
    assert record["unit"] == third.name


def test_an_archive_relative_path_names_a_unit_too(
    synthetic_mailbox: Path, settings_for, monkeypatch
):
    """id: ADR-0010"""
    units = _units(synthetic_mailbox)
    relative = ArchiveStorage(synthetic_mailbox).relative_dir(units[1])
    _install(monkeypatch, ThinkingProvider())

    explain_mailbox(settings_for(synthetic_mailbox), 1, only_units=(relative,))

    assert _traced(synthetic_mailbox) == [units[1].name]


def test_at_most_n_of_the_named_units_and_the_rest_is_said(
    synthetic_mailbox: Path, settings_for, monkeypatch, capsys
):
    """id: ADR-0010"""
    units = _units(synthetic_mailbox)
    provider = ThinkingProvider()
    _install(monkeypatch, provider)

    explain_mailbox(
        settings_for(synthetic_mailbox), 1, only_units=(units[2].name, units[1].name)
    )

    assert _traced(synthetic_mailbox) == [units[2].name]
    assert not (units[1] / EXPLAIN_RECORD_FILENAME).exists()
    assert "first 1 of the 2 units" in capsys.readouterr().out


def test_a_missing_unit_is_refused_before_the_provider(
    synthetic_mailbox: Path, settings_for, monkeypatch, capsys
):
    """id: ADR-0010"""
    units = _units(synthetic_mailbox)
    created = _install(monkeypatch, ThinkingProvider())

    code = explain_mailbox(
        settings_for(synthetic_mailbox), 2, only_units=(units[0].name, "does_not_exist")
    )

    assert code == 2
    assert created == []
    assert "No unit named 'does_not_exist'" in capsys.readouterr().out
    assert not list(synthetic_mailbox.rglob(EXPLAIN_FILENAME))
    assert not list(synthetic_mailbox.rglob(EXPLAIN_RECORD_FILENAME))


def test_the_cap_still_holds_with_names(
    synthetic_mailbox: Path, settings_for, monkeypatch
):
    """id: ADR-0010"""
    units = _units(synthetic_mailbox)
    created = _install(monkeypatch, ThinkingProvider())

    assert (
        explain_mailbox(
            settings_for(synthetic_mailbox),
            MAX_EXPLAIN + 1,
            only_units=(units[0].name,),
        )
        == 2
    )
    assert created == []


def test_without_unit_the_first_n_in_archive_order_as_before(
    synthetic_mailbox: Path, settings_for, monkeypatch
):
    """id: ADR-0010"""
    units = _units(synthetic_mailbox)
    _install(monkeypatch, ThinkingProvider())

    explain_mailbox(settings_for(synthetic_mailbox), 2)

    assert _traced(synthetic_mailbox) == [units[0].name, units[1].name]


def test_summarize_hands_unit_to_explain(synthetic_mailbox: Path, monkeypatch):
    """id: ADR-0010"""
    units = _units(synthetic_mailbox)
    _install(monkeypatch, ThinkingProvider())
    args = build_parser().parse_args(
        [
            "summarize",
            "--archive-dir",
            str(synthetic_mailbox),
            "--explain",
            "3",
            "--unit",
            units[2].name,
            "--unit",
            units[0].name,
        ]
    )
    settings = PipelineSettings.resolve(
        config_file=None, env={}, overrides=build_overrides(args)
    )

    run_summarize(settings, args)

    assert _traced(synthetic_mailbox) == [units[2].name, units[0].name]
    assert not list(synthetic_mailbox.rglob("analysis.json")), (
        "explain must not analyse"
    )


def test_summarize_unit_still_refuses_a_missing_unit_the_same_way(
    synthetic_mailbox: Path, settings_for, monkeypatch, capsys
):
    """The refusal text is one function's, so both paths print the same line.

    id: ADR-0010
    """
    from email_to_disk.analysis.pipeline import process_mailbox_timeline

    created: list[str] = []
    monkeypatch.setattr(
        "email_to_disk.analysis.pipeline.create_provider",
        lambda *a, **k: created.append("provider"),
    )
    _install(monkeypatch, ThinkingProvider())

    process_mailbox_timeline(
        settings_for(synthetic_mailbox), only_units=("does_not_exist",)
    )
    summarize_says = capsys.readouterr().out
    explain_mailbox(settings_for(synthetic_mailbox), 1, only_units=("does_not_exist",))
    explain_says = capsys.readouterr().out

    assert created == []
    assert (
        summarize_says.strip()
        == explain_says.strip()
        == ("No unit named 'does_not_exist' in this archive.")
    )
