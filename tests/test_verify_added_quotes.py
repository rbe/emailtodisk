"""Bug 91, for a quote a person types: ``corpus correct --add`` and its re-checks.

The verifier finds a quote that wraps across two ``>``-quoted lines in the
mail's marker-free quoted blocks. A human-added record cites a quote the same
way, and is checked when it is written (``build_correction``) and again by
every reader that has the text to hand (``render``, ``index``, ``report``,
summarize's own render). All of them must give the verifier's answer, or the
operator is refused a sentence the model's record verifies with, and an add
that was accepted dangles. Nothing here touches the network or a model.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sqlite3

import pytest

from email_to_disk.analysis import report, review, store
from email_to_disk.analysis.correct import build_correction, run_correct
from email_to_disk.analysis.pipeline import render_mailbox
from email_to_disk.analysis.quoted_readings import marker_free_readings
from email_to_disk.analysis.schema import SCHEMA_VERSION, EmailAnalysis
from email_to_disk.archive import corrections
from email_to_disk.archive.corrections import Correction, CorrectionError
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.index.build import build_index
from email_to_disk.index.schema import index_path
from tests.test_verify_strict import INLINE_BODY, WRAPPED_BODY, WRAPPED_QUOTE

BODY = "message_body.txt"
UNIT = "2018-06-07_1000_Miete_1001"
JOINED_QUOTE = "das passt so. ich habe die Miete fuer Juni"
VALUES = {
    "kind": "payment",
    "description": "Miete Juni ueberwiesen",
    "date": "2018-06-05",
}


def _unit(root: Path, body: str, *, kind: str = "mail") -> Path:
    unit_dir = root / UNIT
    unit_dir.mkdir(parents=True)
    (unit_dir / BODY).write_text(body, encoding="utf-8")
    (unit_dir / "unit_metadata.json").write_text(
        json.dumps({"kind": kind, "subject": "Miete", "date": "2018-06-07T10:00:00"}),
        encoding="utf-8",
    )
    store.save(
        unit_dir,
        EmailAnalysis(
            schema_version=SCHEMA_VERSION,
            message_uid="1001",
            sent_at="2018-06-07T10:00:00",
            subject="Miete",
            language="German",
            participants=(),
            gist="a gist",
            events=(),
            action_items=(),
            model="test",
            generated_at="2018-06-08T00:00:00+00:00",
        ),
    )
    return unit_dir


def _add(settings_for, root: Path, capsys, quote: str) -> str:
    """``corpus correct --add`` as the command line runs it."""
    run_correct(
        settings_for(root),
        argparse.Namespace(
            unit=UNIT,
            record="event",
            source_file=BODY,
            quote=quote,
            assignments=[f"{name}={value}" for name, value in VALUES.items()],
            hide=False,
            add=True,
            pick=None,
            reason="",
            list=False,
            withdraw=None,
        ),
    )
    return capsys.readouterr().out


def test_correct_add_accepts_a_quote_wrapping_across_two_quoted_lines(
    tmp_path, settings_for, capsys
):
    """id: ADR-0007"""
    unit_dir = _unit(tmp_path, WRAPPED_BODY)

    out = _add(settings_for, tmp_path, capsys, WRAPPED_QUOTE)

    assert "Correction 1" in out and "add event" in out
    assert [item.quote for item in corrections.load(unit_dir)] == [WRAPPED_QUOTE]


@pytest.mark.parametrize(
    ("body", "quote", "kind"),
    [
        pytest.param(INLINE_BODY, JOINED_QUOTE, "mail", id="replier-joined-to-quote"),
        pytest.param(
            WRAPPED_BODY, WRAPPED_QUOTE.replace("Juni", "Juli"), "mail", id="one-letter"
        ),
        pytest.param(WRAPPED_BODY, WRAPPED_QUOTE, "chat", id="chat-body"),
    ],
)
def test_correct_add_still_refuses_what_the_verifier_refuses(
    tmp_path, settings_for, capsys, body: str, quote: str, kind: str
):
    """id: ADR-0007"""
    unit_dir = _unit(tmp_path, body, kind=kind)

    out = _add(settings_for, tmp_path, capsys, quote)

    assert "word for word" in out
    assert corrections.load(unit_dir) == []


def test_build_correction_reads_the_quoted_blocks_only_when_given_them(tmp_path):
    """id: ADR-0007"""
    unit_dir = _unit(tmp_path, WRAPPED_BODY)
    unit = ArchiveStorage(tmp_path, zone="Europe/Berlin").load_unit(unit_dir)
    analysis = store.load(unit_dir)

    def build(**kwargs):
        return build_correction(
            analysis,
            record="event",
            action="add",
            source_file=BODY,
            quote=WRAPPED_QUOTE,
            values=VALUES,
            sources=unit.source_documents(),
            **kwargs,
        )

    with pytest.raises(CorrectionError, match="word for word"):
        build()
    assert build(readings=marker_free_readings(unit)).action == "add"


def _added_wrapped(root: Path) -> Path:
    """A unit with an add citing the wrapped quote, written past the check."""
    unit_dir = _unit(root, WRAPPED_BODY)
    corrections.add(
        unit_dir, Correction("event", BODY, WRAPPED_QUOTE, "add", dict(VALUES))
    )
    return unit_dir


# Every reader that re-checks an add gives the verifier's answer, not ``dangling``.


def test_render_applies_an_added_wrapped_quote(tmp_path, settings_for):
    """id: ADR-0007"""
    unit_dir = _added_wrapped(tmp_path)

    render_mailbox(settings_for(tmp_path))

    assert "*added by review*" in (unit_dir / "unit_summary.md").read_text(
        encoding="utf-8"
    )


def test_index_applies_an_added_wrapped_quote(tmp_path):
    """id: ADR-0007"""
    _added_wrapped(tmp_path)

    build_index(ArchiveStorage(tmp_path, zone="Europe/Berlin"))

    conn = sqlite3.connect(index_path(tmp_path))
    try:
        assert conn.execute("SELECT state FROM corrections").fetchall() == [
            ("applied",)
        ]
    finally:
        conn.close()


def test_report_applies_an_added_wrapped_quote(tmp_path):
    """id: ADR-0007"""
    unit_dir = _added_wrapped(tmp_path)

    assert report.build_report([unit_dir]).review_records == {"added": 1}


def test_an_added_joined_quote_dangles_wherever_it_is_rechecked(tmp_path):
    """Written by hand past the check, it is still not verbatim anywhere.

    id: ADR-0007
    """
    unit_dir = _unit(tmp_path, INLINE_BODY)
    added = Correction("event", BODY, JOINED_QUOTE, "add", dict(VALUES))
    unit = ArchiveStorage(tmp_path, zone="Europe/Berlin").load_unit(unit_dir)

    result = review.apply(
        store.load(unit_dir),
        [added],
        sources=unit.source_documents(),
        readings=marker_free_readings(unit),
    )

    assert result.analysis.events == ()
    assert result.outcomes[0].state == review.STATE_DANGLING
