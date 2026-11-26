"""import-chat's settling, as the second review round found it.

- A ``--refresh`` whose paired bursts sit under ``chat/`` stamps them and
  stops for ``corpus nest`` before filing a new burst, as every other import
  does; it no longer files the new one into ``whatsapp/`` beside them.
- A dry run says a new burst would split the conversation only when the real
  run would file one.
- Unproven bursts are pointed at the one command that acts on them:
  ``--backfill-fingerprints`` only where its own check stamps this export's
  fingerprint, else the ``nest --platform`` id nest lists them by, else
  separating them by hand.

Every export is synthetic and built in a temporary directory; no socket, no model.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from email_to_disk.acquire.chat.importer import (
    CHAT_STATE_FILENAME,
    run_chat_import,
    run_fingerprint_backfill,
)
from email_to_disk.archive.nest import nest_archive
from email_to_disk.archive.nest_mail import RelocationRefused
from email_to_disk.archive.storage import BODY_FILENAME
from tests.test_chat_platform_settling import (
    as_unsettled,
    export_of,
    metadata,
    snapshot,
    units,
)
from tests.test_chat_review_settling import (
    metadata_bytes,
    two_annas_before_fingerprints,
)

CHOICE = re.compile(r"'corpus nest (--platform \"(Anna#[0-9a-f]{8}=whatsapp)\")'")


def drifted(tmp_path: Path, settings) -> list[str]:
    """chat/Anna/ from before fingerprints, its opening edited: no longer provably this export."""
    run_chat_import(settings, export_of(tmp_path, "whatsapp"))
    stored = as_unsettled(settings, tmp_path / "gone", fingerprints=False)
    body = Path(settings.output_dir) / stored[0] / BODY_FILENAME
    body.write_text(
        body.read_text(encoding="utf-8").replace("Zeile 1", "Zeile eins"),
        encoding="utf-8",
    )
    return stored


# ---------------------------------------------------------------------------
# (a) --refresh: no new burst while its own bursts sit under chat/
# ---------------------------------------------------------------------------


def test_a_refresh_of_a_grown_export_stamps_what_it_pairs_and_files_nothing_until_nest(
    tmp_path, settings_for, capsys
):
    """id: ADR-0005"""
    settings = settings_for(tmp_path / "archive")
    whatsapp, telegram = two_annas_before_fingerprints(tmp_path, settings)
    untouched = {relative: metadata_bytes(settings, relative) for relative in telegram}
    capsys.readouterr()

    preview = run_chat_import(
        settings, export_of(tmp_path, "whatsapp", days=4), refresh=True, dry_run=True
    )
    dry = capsys.readouterr().out
    with pytest.raises(RelocationRefused) as refused:
        run_chat_import(settings, export_of(tmp_path, "whatsapp", days=4), refresh=True)

    assert units(settings) == sorted([*whatsapp, *telegram]), (
        "no burst filed in whatsapp/"
    )
    assert {
        relative: metadata_bytes(settings, relative) for relative in telegram
    } == untouched
    stamped = [metadata(settings, relative) for relative in whatsapp]
    assert {
        (m["platform"], bool(m.get("conversation_fingerprint"))) for m in stamped
    } == {("whatsapp", True)}
    message = refused.value.message
    assert message.splitlines()[0] == (
        "3 earlier burst(s) of 'Anna' now record platform whatsapp; run 'corpus nest' to "
        "move them to whatsapp/Anna/, then re-run this import."
    )
    assert "This --refresh rewrote 3 of them first" in message
    assert "No new burst was written" in message
    # The dry run says the same, and nothing it does not do.
    assert preview.awaiting_nest == whatsapp
    assert "This --refresh would rewrite 3 of them first" in dry
    assert "two places" not in dry

    # The refusal lifts: nest moves the stamped half, and the burst is filed.
    nest_archive(settings)
    report = run_chat_import(settings, export_of(tmp_path, "whatsapp", days=4))
    assert report.imported == 1
    assert (
        sorted(Path(r).parts[0] for r in units(settings))
        == ["chat"] * 2 + ["whatsapp"] * 4
    )


# ---------------------------------------------------------------------------
# (b) a dry run says "two places" only when the run files a burst
# ---------------------------------------------------------------------------


def test_a_dry_run_that_would_file_nothing_says_nothing_of_two_places(
    tmp_path, settings_for, capsys
):
    """id: ADR-0005"""
    settings = settings_for(tmp_path / "archive")
    drifted(tmp_path, settings)
    capsys.readouterr()

    run_chat_import(settings, export_of(tmp_path, "whatsapp"), dry_run=True)
    dry = capsys.readouterr().out
    report = run_chat_import(settings, export_of(tmp_path, "whatsapp"))
    out = capsys.readouterr().out
    run_chat_import(settings, export_of(tmp_path, "whatsapp", days=4), dry_run=True)
    grown = capsys.readouterr().out

    assert report.imported == 0
    assert "two places" not in dry
    assert "two places" not in out
    assert (
        "1 new burst(s) would be filed under whatsapp/Anna/ while 3 of these stay under "
        "chat/ or at the archive root: if they are this conversation, it would then be in "
        "two places."
    ) in grown


# ---------------------------------------------------------------------------
# (c) advice that acts when followed
# ---------------------------------------------------------------------------


def test_drifted_bursts_are_pointed_at_the_nest_choice_that_rejoins_them(
    tmp_path, settings_for, capsys
):
    """id: ADR-0005"""
    settings = settings_for(tmp_path / "archive")
    drifted(tmp_path, settings)
    capsys.readouterr()

    report = run_chat_import(settings, export_of(tmp_path, "whatsapp", days=4))

    out = capsys.readouterr().out
    assert report.imported == 1
    assert "--backfill-fingerprints' stamps" not in out
    found = CHOICE.search(out)
    assert found, out
    nest_archive(settings, platforms=[found.group(2)])
    assert {Path(r).parts[:2] for r in units(settings)} == {("whatsapp", "Anna")}
    assert len(units(settings)) == 4


def test_a_same_named_other_conversation_is_given_its_own_id_not_the_backfill(
    tmp_path, settings_for, capsys
):
    """Segment 1 claimed twice under the name: backfill skips it; nest lists the half by id.

    id: ADR-0005
    """
    settings = settings_for(tmp_path / "archive")
    _whatsapp, telegram = two_annas_before_fingerprints(tmp_path, settings)
    with pytest.raises(RelocationRefused):
        run_chat_import(settings, export_of(tmp_path, "whatsapp"), refresh=True)
    nest_archive(settings)
    capsys.readouterr()

    run_chat_import(settings, export_of(tmp_path, "whatsapp", days=4))

    out = capsys.readouterr().out
    assert "it is now in two places" in out
    assert "two bursts under 'Anna' claim one segment" in out
    assert "--backfill-fingerprints' stamps" not in out
    assert "separated by hand" not in out
    found = CHOICE.search(out)
    assert found, out
    # The id is one nest picks the other half by (a dry run: it is not this chat).
    nest_archive(settings, dry_run=True, platforms=[found.group(2)])
    assert sorted(r for r in units(settings) if r.startswith("chat/")) == telegram


def test_bursts_nest_lists_without_an_id_are_to_be_separated_by_hand(
    tmp_path, settings_for, capsys
):
    """Both halves still under chat/, segment 1 claimed twice: no id, no backfill.

    id: ADR-0005
    """
    settings = settings_for(tmp_path / "archive")
    two_annas_before_fingerprints(tmp_path, settings)
    capsys.readouterr()

    run_chat_import(settings, export_of(tmp_path, "whatsapp", days=4))

    out = capsys.readouterr().out
    assert "--backfill-fingerprints' stamps" not in out
    assert CHOICE.search(out) is None
    assert "so they have to be separated by hand." in out


def test_the_backfill_is_recommended_where_it_stamps_this_export_and_then_settles(
    tmp_path, settings_for, capsys
):
    """chat_state.json names another fingerprint, so the import cannot prove them; backfill can.

    id: ADR-0005
    """
    settings = settings_for(tmp_path / "archive")
    run_chat_import(settings, export_of(tmp_path, "whatsapp"))
    stored = as_unsettled(settings, tmp_path / "gone", fingerprints=False)
    state_path = Path(settings.output_dir) / CHAT_STATE_FILENAME
    state = json.loads(state_path.read_text(encoding="utf-8"))
    state["Anna"]["conversation_fingerprint"] = "f" * 64
    state_path.write_text(json.dumps(state), encoding="utf-8")
    capsys.readouterr()

    report = run_chat_import(settings, export_of(tmp_path, "whatsapp", days=4))

    out = capsys.readouterr().out
    assert report.imported == 1
    assert (
        "'import-chat --backfill-fingerprints' stamps this export's fingerprint" in out
    )
    assert CHOICE.search(out) is None
    # Followed, it does what it says: the bursts become this conversation's.
    assert run_fingerprint_backfill(settings).stamped == 3
    before = snapshot(settings)
    with pytest.raises(RelocationRefused) as refused:
        run_chat_import(settings, export_of(tmp_path, "whatsapp", days=4))
    assert (
        "3 earlier burst(s) of 'Anna' now record platform whatsapp"
        in refused.value.message
    )
    assert all(metadata(settings, r)["platform"] == "whatsapp" for r in stored)
    assert set(snapshot(settings)) == set(before)
