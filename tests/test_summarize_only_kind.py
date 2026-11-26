"""``summarize --only-kind``: a restriction, not a fifth staleness axis.

The four ``--redo-*`` flags ask "is this analysis out of date". This one asks
"may this unit be touched at all", so a prompt change aimed at one kind costs
the units that hold that kind rather than the whole archive. The tests that
matter are that it narrows ``--force`` rather than widening staleness, and that
everything it declines to touch still reaches the timeline.
"""

from __future__ import annotations

from pathlib import Path

from email_to_disk.analysis import store
from email_to_disk.analysis.pipeline import _holds_kind, process_mailbox_timeline
from email_to_disk.analysis.schema import EventKind
from tests.fixtures import MailboxSpec, build_mailbox
from tests.test_analyzers import FakeProvider, patch_provider

STORED_QUOTE = "q"


def structured(kind: str):
    def _respond(prompt):
        return {
            "language": "German",
            "gist": f"a {kind}",
            "events": [
                {
                    "date": "2024-02-01",
                    "precision": "day",
                    "kind": kind,
                    "subtype": "",
                    "description": f"ein {kind}",
                    "actors": [],
                    "source": {"file": "message_body.txt", "quote": STORED_QUOTE},
                    "confidence": 0.9,
                }
            ],
            "action_items": [],
            "participants": [],
        }

    return _respond


def mailbox(tmp_path: Path) -> Path:
    return build_mailbox(
        tmp_path / "mailbox", MailboxSpec(groups=frozenset({"plain_text"}))
    )


def analysed(root: Path):
    return {p.parent.name: store.load(p.parent) for p in root.rglob("analysis.json")}


def test_it_holds_kind_reads_what_is_stored(tmp_path):
    """id: ADR-0007"""
    assert _holds_kind(None, ("statement",)) is False


def test_only_units_holding_the_kind_are_re_analysed(
    tmp_path, settings_for, monkeypatch, capsys
):
    """id: ADR-0007"""
    root = mailbox(tmp_path)
    settings = settings_for(root, **{"analysis.strategy": "structured"})

    patch_provider(monkeypatch, FakeProvider(structured=structured("statement")))
    process_mailbox_timeline(settings)
    before = {name: a.gist for name, a in analysed(root).items()}
    assert before

    # A forced run restricted to `payment`: nothing stored holds one, so nothing
    # may be touched - even under --force.
    forced = settings_for(root, force=True, **{"analysis.strategy": "structured"})
    patch_provider(monkeypatch, FakeProvider(structured=structured("payment")))
    process_mailbox_timeline(forced, only_kinds=("payment",))

    assert {name: a.gist for name, a in analysed(root).items()} == before
    assert "left alone by --only-kind" in capsys.readouterr().out


def test_the_matching_units_are_re_analysed_under_force(
    tmp_path, settings_for, monkeypatch
):
    """id: ADR-0007"""
    root = mailbox(tmp_path)
    settings = settings_for(root, **{"analysis.strategy": "structured"})
    patch_provider(monkeypatch, FakeProvider(structured=structured("statement")))
    process_mailbox_timeline(settings)

    forced = settings_for(root, force=True, **{"analysis.strategy": "structured"})
    patch_provider(monkeypatch, FakeProvider(structured=structured("payment")))
    process_mailbox_timeline(forced, only_kinds=("statement",))

    kinds = {e.kind for a in analysed(root).values() for e in a.events}
    assert kinds == {EventKind.PAYMENT}


def test_what_it_declines_to_touch_still_reaches_the_timeline(
    tmp_path, settings_for, monkeypatch, capsys
):
    """id: ADR-0007"""
    root = mailbox(tmp_path)
    settings = settings_for(root, **{"analysis.strategy": "structured"})
    patch_provider(monkeypatch, FakeProvider(structured=structured("statement")))
    process_mailbox_timeline(settings)
    stored = len(analysed(root))
    capsys.readouterr()

    forced = settings_for(root, force=True, **{"analysis.strategy": "structured"})
    patch_provider(monkeypatch, FakeProvider(structured=structured("payment")))
    process_mailbox_timeline(forced, only_kinds=("payment",))

    # Reused, not skipped. Skipping would rewrite the timeline missing every
    # unit the restriction declined to touch - the whole reason this is checked
    # before --force and appends the existing analysis rather than `continue`ing
    # past it.
    out = capsys.readouterr().out
    assert stored > 0
    assert f"{stored} reused from analysis.json" in out
    assert f"Timeline written with {stored} message(s)" in out


def test_the_flag_is_wired_to_the_command(tmp_path):
    """id: ADR-0007"""
    from email_to_disk.cli import build_parser

    args = build_parser().parse_args(
        ["summarize", "--only-kind", "payment", "deadline"]
    )

    assert args.only_kinds == ["payment", "deadline"]
