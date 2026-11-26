"""import-chat's settling, as the 19 October review found it wanting.

- A ``--refresh`` vouches for the bursts it pairs, not for every burst under
  the name: a same-named conversation from the other messenger stays
  unrecorded, the paired bursts are stamped and wait for nest, and
  ``--refresh --dry-run`` says what the real run does (split-2).
- Bursts whose stored evidence disagrees are not moved by plain ``corpus
  nest``, so the refusal names the ``--platform`` choice that does (guard-1).
- A new burst filed while unproven bursts stay under ``chat/`` is said to put
  the conversation in two places, and ``--backfill-fingerprints`` is
  recommended only where it can act (split-4; the rest is in
  ``test_chat_round2_settling``).

Every export is synthetic and built in a temporary directory; no socket, no model.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import json
from pathlib import Path

import pytest

from email_to_disk.acquire.chat.importer import CHAT_STATE_FILENAME, run_chat_import
from email_to_disk.archive.nest import nest_archive
from email_to_disk.archive.nest_mail import RelocationRefused
from email_to_disk.archive.storage import BODY_FILENAME, UNIT_METADATA_FILENAME
from tests.fixtures.chat import ChatExportSpec, ChatLine, write_chat_export
from tests.test_chat_platform_settling import (
    as_unsettled,
    export_of,
    metadata,
    snapshot,
    units,
)


def other_anna() -> ChatExportSpec:
    """A Telegram chat also called 'Anna': another conversation, from May."""
    lines: list[ChatLine] = []
    for day in range(2):
        start = datetime(2024, 5, 1 + day, 18, 0)
        for minute, sender in ((0, "Anna K"), (2, "Ralf"), (5, "Anna K")):
            number = len(lines) + 1
            lines.append(
                ChatLine(
                    start + timedelta(minutes=minute),
                    sender,
                    f"Telegram {day} {number}",
                    message_id=f"m{number}",
                )
            )
    return ChatExportSpec(name="Anna", kind="telegram", lines=tuple(lines))


def two_annas_before_fingerprints(
    tmp_path: Path, settings
) -> tuple[list[str], list[str]]:
    """chat/Anna/ holding a WhatsApp 'Anna' (3 bursts) and a Telegram 'Anna' (2), none stamped.

    Both claim segment 1, and chat_state.json knows no fingerprint for the
    name: an archive from before fingerprints. Returns (whatsapp, telegram).
    """
    run_chat_import(
        settings, write_chat_export(tmp_path / "e" / "telegram" / "Anna", other_anna())
    )
    run_chat_import(settings, export_of(tmp_path, "whatsapp"))
    stored = as_unsettled(settings, tmp_path / "gone", fingerprints=False)
    state_path = Path(settings.output_dir) / CHAT_STATE_FILENAME
    state = json.loads(state_path.read_text(encoding="utf-8"))
    state["Anna"]["conversation_fingerprint"] = ""
    state_path.write_text(json.dumps(state), encoding="utf-8")
    telegram = [r for r in stored if "/2024-05-" in r]
    whatsapp = [r for r in stored if r not in telegram]
    assert (len(whatsapp), len(telegram)) == (3, 2)
    return whatsapp, telegram


def metadata_bytes(settings, relative: str) -> bytes:
    return (Path(settings.output_dir) / relative / UNIT_METADATA_FILENAME).read_bytes()


# ---------------------------------------------------------------------------
# split-2: --refresh does not vouch for the whole name
# ---------------------------------------------------------------------------


def test_refresh_leaves_a_same_named_other_conversation_unrecorded(
    tmp_path, settings_for, capsys
):
    """The paired bursts are stamped and wait for nest; the other 'Anna' is never written.

    id: ADR-0005
    """
    settings = settings_for(tmp_path / "archive")
    whatsapp, telegram = two_annas_before_fingerprints(tmp_path, settings)
    untouched = {relative: metadata_bytes(settings, relative) for relative in telegram}
    capsys.readouterr()

    preview = run_chat_import(
        settings, export_of(tmp_path, "whatsapp"), refresh=True, dry_run=True
    )
    with pytest.raises(RelocationRefused) as refused:
        run_chat_import(settings, export_of(tmp_path, "whatsapp"), refresh=True)

    assert {
        relative: metadata_bytes(settings, relative) for relative in telegram
    } == untouched
    assert preview.awaiting_nest == whatsapp
    assert "run 'corpus nest' to move them to whatsapp/Anna/" in refused.value.message
    assert all(relative not in refused.value.message for relative in telegram)
    fingerprints = {
        metadata(settings, r).get("conversation_fingerprint") for r in whatsapp
    }
    assert {metadata(settings, r)["platform"] for r in whatsapp} == {"whatsapp"}
    assert (
        len(fingerprints) == 1 and "" not in fingerprints and None not in fingerprints
    )
    assert units(settings) == sorted([*whatsapp, *telegram])

    # Nest tells the halves apart by that stamp, and the import then goes through.
    nest_archive(settings)
    moved = [r for r in units(settings) if r.startswith("whatsapp/")]
    assert len(moved) == 3
    assert sorted(r for r in units(settings) if r.startswith("chat/")) == telegram
    run_chat_import(settings, export_of(tmp_path, "whatsapp"), refresh=True)


# ---------------------------------------------------------------------------
# guard-1: evidence nest will not settle on its own
# ---------------------------------------------------------------------------


def disagreeing(tmp_path: Path, settings) -> list[str]:
    """chat/Anna/ whose bodies hold a Telegram placeholder and a WhatsApp marker."""
    run_chat_import(settings, export_of(tmp_path, "whatsapp"))
    stored = as_unsettled(settings, tmp_path / "gone")
    root = Path(settings.output_dir)
    for relative, text in (
        (stored[0], "<photo>"),
        (stored[1], "<Medien ausgeschlossen>"),
    ):
        body = root / relative / BODY_FILENAME
        day = Path(relative).parts[2]
        body.write_text(
            body.read_text(encoding="utf-8") + f"\n[{day} 09:07] Anna: {text}\n",
            encoding="utf-8",
        )
    return stored


def test_bursts_nest_will_not_settle_are_refused_with_the_platform_choice(
    tmp_path, settings_for, capsys
):
    """id: ADR-0005"""
    settings = settings_for(tmp_path / "archive")
    stored = disagreeing(tmp_path, settings)
    short = metadata(settings, stored[0])["conversation_fingerprint"][:8]
    choice = f'corpus nest --platform "Anna#{short}=whatsapp"'
    capsys.readouterr()

    preview = run_chat_import(
        settings, export_of(tmp_path, "whatsapp", days=4), dry_run=True
    )
    dry = capsys.readouterr().out
    with pytest.raises(RelocationRefused) as refused:
        run_chat_import(settings, export_of(tmp_path, "whatsapp", days=4))

    message = refused.value.message
    assert message.splitlines()[0].startswith(
        "3 earlier burst(s) of 'Anna' now record platform whatsapp, but 'corpus nest' "
        "will not move them on that alone: Chat whose evidence disagrees (Telegram by "
    )
    assert f"'{choice}' moves them to whatsapp/Anna/" in message
    assert "run 'corpus nest'" not in message
    assert units(settings) == stored, "still no new burst"
    assert f"'{choice}' moves them to whatsapp/Anna/" in dry
    assert preview.awaiting_nest == stored

    # The choice it names is one nest acts on, and the import then goes through.
    nest_archive(settings, platforms=[choice.split('"')[1]])
    report = run_chat_import(settings, export_of(tmp_path, "whatsapp", days=4))
    assert report.imported == 1
    assert {Path(r).parts[0] for r in units(settings)} == {"whatsapp"}


# ---------------------------------------------------------------------------
# split-4: a new burst while unproven ones stay under chat/
# ---------------------------------------------------------------------------


def test_a_new_burst_beside_unproven_ones_under_chat_says_two_places_and_no_backfill(
    tmp_path, settings_for, capsys
):
    """Segment 1 claimed twice: backfill skips the name, so it is not recommended.

    id: ADR-0005
    """
    settings = settings_for(tmp_path / "archive")
    whatsapp, _telegram = two_annas_before_fingerprints(tmp_path, settings)
    capsys.readouterr()

    report = run_chat_import(settings, export_of(tmp_path, "whatsapp", days=4))

    assert report.imported == 1
    assert Path(report.created[0]).parts[:2] == ("whatsapp", "Anna")
    out = capsys.readouterr().out
    assert (
        "1 new burst(s) were filed under whatsapp/Anna/ while 5 of these stay under chat/ "
        "or at the archive root: if they are this conversation, it is now in two places."
    ) in out
    assert "the name holds more than one conversation" in out
    assert "stamps a fingerprint from their bodies" not in out


def test_without_a_collision_the_split_is_said_and_the_advice_is_one_that_acts(
    tmp_path, settings_for, capsys
):
    """Unproven because the opening reads differently now, one burst per segment.

    The backfill would stamp the drifted opening's fingerprint, never this
    export's, so it is not recommended; the nest id the bursts are listed by is.

    id: ADR-0005
    """
    settings = settings_for(tmp_path / "archive")
    run_chat_import(settings, export_of(tmp_path, "whatsapp"))
    stored = as_unsettled(settings, tmp_path / "gone", fingerprints=False)
    body = Path(settings.output_dir) / stored[0] / BODY_FILENAME
    drifted = body.read_text(encoding="utf-8").replace("Zeile 1", "Zeile eins")
    body.write_text(drifted, encoding="utf-8")
    capsys.readouterr()

    run_chat_import(settings, export_of(tmp_path, "whatsapp", days=4), dry_run=True)
    dry = capsys.readouterr().out
    before = snapshot(settings)
    report = run_chat_import(settings, export_of(tmp_path, "whatsapp", days=4))

    out = capsys.readouterr().out
    assert report.imported == 1
    assert "it would then be in two places" in dry
    assert "3 of these stay under chat/ or at the archive root" in out
    assert "it is now in two places" in out
    assert "holds more than one conversation" not in out
    assert all(
        snapshot(settings)[k] == v for k, v in before.items() if k.startswith("chat/")
    )
    for said in (dry, out):
        assert "--backfill-fingerprints' stamps" not in said
        assert (
            "--backfill-fingerprints' cannot show them to be this conversation" in said
        )
