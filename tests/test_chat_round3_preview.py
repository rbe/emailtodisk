"""import-chat's dry run says what the real run does, and nothing it does not.

The dry run and the real run read the same archive and plan from one
settlement, so their accounts cannot drift apart:

- a ``--refresh`` whose guard refuses is previewed as that refusal, not as a
  plain import that would file a burst and split the conversation;
- an import that stops for ``corpus nest`` is previewed as stopping, without
  the lines about unproven bursts that the real run never reaches.

Every export is synthetic and built in a temporary directory; no socket, no model.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from email_to_disk.acquire.chat.importer import CHAT_STATE_FILENAME, run_chat_import
from email_to_disk.archive.nest_mail import RelocationRefused
from tests.fixtures.chat import write_chat_export
from tests.test_chat_platform_settling import (
    as_unsettled,
    export_of,
    metadata,
    snapshot,
    write_metadata,
)
from tests.test_chat_review_settling import other_anna, two_annas_before_fingerprints
from tests.test_chat_round2_settling import drifted

#: What only the unproven-burst account says (``settling.unproven_lines``).
UNPROVEN_SAYS = (
    "record neither a platform nor a fingerprint",
    "backfill-fingerprints",
    "then be in two places",
    "now in two places",
)


def test_a_refused_refresh_is_previewed_as_the_refusal(tmp_path, settings_for, capsys):
    """id: ADR-0005"""
    settings = settings_for(tmp_path / "archive")
    drifted(tmp_path, settings)
    before = snapshot(settings)
    capsys.readouterr()

    preview = run_chat_import(
        settings, export_of(tmp_path, "whatsapp", days=4), refresh=True, dry_run=True
    )
    dry = capsys.readouterr().out
    report = run_chat_import(
        settings, export_of(tmp_path, "whatsapp", days=4), refresh=True
    )
    real = capsys.readouterr().out

    assert snapshot(settings) == before
    assert report.refresh_refused == preview.refresh_refused == 3
    refusal = real[real.index("\nRefusing --refresh for 'Anna'") :]
    assert refusal in dry
    assert dry.rstrip().endswith("Dry run: the import would be refused as above.")
    assert "would import segment" not in dry
    assert "would be created" not in dry
    assert "two places" not in dry


def test_a_refresh_that_stops_for_nest_previews_only_what_it_says(
    tmp_path, settings_for, capsys
):
    """id: ADR-0005"""
    settings = settings_for(tmp_path / "archive")
    whatsapp, telegram = two_annas_before_fingerprints(tmp_path, settings)
    capsys.readouterr()

    run_chat_import(
        settings, export_of(tmp_path, "whatsapp", days=4), refresh=True, dry_run=True
    )
    dry = capsys.readouterr().out
    with pytest.raises(RelocationRefused) as refused:
        run_chat_import(settings, export_of(tmp_path, "whatsapp", days=4), refresh=True)
    real = capsys.readouterr().out

    assert "This --refresh would rewrite 3 of them first" in dry
    for says in UNPROVEN_SAYS:
        assert says not in real, says
        assert says not in dry, says
    for relative in telegram:
        assert relative not in refused.value.message
        assert relative not in dry
    for relative in whatsapp:
        assert relative in refused.value.message and relative in dry


def test_a_plain_import_that_stops_for_nest_previews_only_what_it_says(
    tmp_path, settings_for, capsys
):
    """chat/Anna/: this conversation stamped but recording no platform, and an
    unproven same-named one beside it. The import records the platform and stops.

    id: ADR-0005
    """
    settings = settings_for(tmp_path / "archive")
    run_chat_import(
        settings, write_chat_export(tmp_path / "e" / "telegram" / "Anna", other_anna())
    )
    run_chat_import(settings, export_of(tmp_path, "whatsapp"))
    stored = as_unsettled(settings, tmp_path / "gone")
    telegram = [relative for relative in stored if "/2024-05-" in relative]
    for relative in telegram:
        recorded = metadata(settings, relative)
        recorded.pop("conversation_fingerprint")
        write_metadata(settings, relative, recorded)
    state_path = Path(settings.output_dir) / CHAT_STATE_FILENAME
    state = json.loads(state_path.read_text(encoding="utf-8"))
    state["Anna"]["conversation_fingerprint"] = ""
    state_path.write_text(json.dumps(state), encoding="utf-8")
    capsys.readouterr()

    preview = run_chat_import(
        settings, export_of(tmp_path, "whatsapp", days=4), dry_run=True
    )
    dry = capsys.readouterr().out
    with pytest.raises(RelocationRefused) as refused:
        run_chat_import(settings, export_of(tmp_path, "whatsapp", days=4))

    assert len(telegram) == 2 and len(preview.awaiting_nest) == 3
    assert "run 'corpus nest' to move them" in refused.value.message
    for says in UNPROVEN_SAYS:
        assert says not in refused.value.message, says
        assert says not in dry, says
    for relative in telegram:
        assert relative not in dry
