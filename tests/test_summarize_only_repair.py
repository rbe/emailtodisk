"""``summarize --only-repair``: a restriction, not a fifth staleness axis.

The quality tail — missing analyses, repeated records, 100% drop — is what a
forced re-run can actually improve. Quiet units with zero events are not in
that set. The tests that matter are the same as ``--only-kind``: it narrows
``--force`` rather than widening staleness, and what it declines to touch still
reaches the timeline.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from email_to_disk.analysis import store
from email_to_disk.analysis.pipeline import _is_repair_target, process_mailbox_timeline
from email_to_disk.analysis.schema import EventKind, VerificationSummary
from tests.fixtures import MailboxSpec, build_mailbox
from tests.test_analyzers import FakeProvider, patch_provider
from tests.test_report import analysis, event
from tests.test_summarize_only_kind import analysed, structured


def mailbox(tmp_path: Path) -> Path:
    return build_mailbox(
        tmp_path / "mailbox",
        MailboxSpec(groups=frozenset({"plain_text", "multipart_alternative"})),
    )


def mark_verified(root: Path) -> None:
    """The fake quote is not in the fixture bodies, so a real run scores 100% drop.

    These tests are about the restriction, not about quoting, so mark stored
    analyses as fully verified before asserting which units --only-repair skips.
    """
    for path in root.rglob("analysis.json"):
        loaded = store.load(path.parent)
        total = loaded.verification.total or len(loaded.events)
        store.save(
            path.parent,
            replace(
                loaded,
                verification=VerificationSummary(total=total, verified=total),
            ),
        )


def test_a_missing_analysis_is_a_repair_target():
    """id: ADR-0007"""
    assert _is_repair_target(None) is True


def test_duplicates_and_total_drop_are_repair_targets():
    """id: ADR-0007"""
    same = event()
    duplicated = analysis(
        events=[same, same],
        verification=VerificationSummary(total=2, verified=2),
    )
    failed = analysis(
        events=[event()],
        verification=VerificationSummary(total=1, verified=0, unverified=1),
    )
    # The stored verified flag is ignored: drop_rate comes from the summary.
    clean = analysis(
        events=[event()],
        verification=VerificationSummary(total=1, verified=1),
    )
    empty = analysis(events=[], verification=VerificationSummary(total=0, verified=0))
    assert _is_repair_target(duplicated) is True
    assert _is_repair_target(failed) is True
    assert _is_repair_target(clean) is False
    assert _is_repair_target(empty) is False


def test_missing_analyses_run_without_force(
    tmp_path, settings_for, monkeypatch, capsys
):
    """id: ADR-0007"""
    root = mailbox(tmp_path)
    settings = settings_for(root, **{"analysis.strategy": "structured"})
    patch_provider(monkeypatch, FakeProvider(structured=structured("statement")))
    process_mailbox_timeline(settings)
    mark_verified(root)
    stored = analysed(root)
    paths = sorted(root.rglob("analysis.json"))
    paths[0].unlink()
    capsys.readouterr()

    provider = FakeProvider(structured=structured("payment"))
    patch_provider(monkeypatch, provider)
    process_mailbox_timeline(settings, only_repair=True)

    assert provider.structured_prompts, (
        "the missing unit must be analysed without --force"
    )
    out = capsys.readouterr().out
    assert "left alone by --only-repair" in out
    assert len(analysed(root)) == len(stored)


def test_duplicates_need_force(tmp_path, settings_for, monkeypatch, capsys):
    """id: ADR-0007"""
    root = mailbox(tmp_path)
    settings = settings_for(root, **{"analysis.strategy": "structured"})
    patch_provider(monkeypatch, FakeProvider(structured=structured("statement")))
    process_mailbox_timeline(settings)
    mark_verified(root)

    target = sorted(root.rglob("analysis.json"))[0].parent
    loaded = store.load(target)
    extra = loaded.events[:1]
    store.save(
        target,
        replace(
            loaded,
            events=loaded.events + extra,
            verification=VerificationSummary(
                total=len(loaded.events) + len(extra),
                verified=len(loaded.events) + len(extra),
            ),
        ),
    )
    capsys.readouterr()

    provider = FakeProvider(structured=structured("payment"))
    patch_provider(monkeypatch, provider)
    process_mailbox_timeline(settings, only_repair=True)
    assert not provider.structured_prompts
    assert "pass --force to re-analyse" in capsys.readouterr().out

    forced = settings_for(root, force=True, **{"analysis.strategy": "structured"})
    patch_provider(monkeypatch, provider)
    process_mailbox_timeline(forced, only_repair=True)
    assert provider.structured_prompts
    kinds = {record.kind for item in analysed(root).values() for record in item.events}
    assert EventKind.PAYMENT in kinds


def test_what_it_declines_to_touch_still_reaches_the_timeline(
    tmp_path, settings_for, monkeypatch, capsys
):
    """id: ADR-0007"""
    root = mailbox(tmp_path)
    settings = settings_for(root, **{"analysis.strategy": "structured"})
    patch_provider(monkeypatch, FakeProvider(structured=structured("statement")))
    process_mailbox_timeline(settings)
    mark_verified(root)
    stored = len(analysed(root))
    capsys.readouterr()

    forced = settings_for(root, force=True, **{"analysis.strategy": "structured"})
    patch_provider(monkeypatch, FakeProvider(structured=structured("payment")))
    process_mailbox_timeline(forced, only_repair=True)

    out = capsys.readouterr().out
    assert stored > 0
    assert f"{stored} reused from analysis.json" in out
    assert f"Timeline written with {stored} message(s)" in out


def test_the_flag_is_wired_and_refuses_only_kind(tmp_path, settings_for, capsys):
    """id: ADR-0007"""
    from email_to_disk.cli import build_parser, run_summarize

    parsed = build_parser().parse_args(["summarize", "--only-repair", "--force"])
    assert parsed.only_repair is True

    both = build_parser().parse_args(
        ["summarize", "--only-repair", "--only-kind", "statement"]
    )
    run_summarize(settings_for(tmp_path), both)
    assert "Choose one restriction" in capsys.readouterr().out
