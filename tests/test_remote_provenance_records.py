"""Relation verdicts and translations record where the model ran (bug 94).

``summarize`` copies the provider's ``inference_provider``, ``inference_host``
and ``inference_local`` into every ``analysis.json`` (schema 6), so ``report``
can say which of the archive left the machine. ``relate --remote`` and
``translate --remote`` send records and whole documents to a hosted model too,
and their records said nothing about it. Missing on an older record means
*unrecorded*, never local.

Hermetic: the providers are stubs carrying the stamps ``create_provider``
would put on them; nothing opens a socket.
"""

from __future__ import annotations

import json
from pathlib import Path

from email_to_disk.analysis.report import (
    build_report,
    fold_other_inference,
    render_json,
    render_text,
)
from email_to_disk.analysis.translator import write_translation
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.archive.translation_record import (
    Provenance,
    format_front_matter,
    parse_front_matter,
    read_provenance,
)
from email_to_disk.index.adjudicate import (
    RELATIONS_FILENAME,
    Verdict,
    adjudicate,
    read_verdicts,
    write_verdicts,
)
from tests.test_index_adjudicate import FakeLLM, corpus, opened

HOSTED = "https://api.example.invalid/v1"


class RemoteLLM(FakeLLM):
    """A stub stamped the way ``create_provider`` stamps a ``--remote`` provider."""

    inference_provider = "openai"
    inference_host = HOSTED
    inference_local = False


class LocalLLM(FakeLLM):
    inference_provider = "ollama"
    inference_host = "http://localhost:11434"
    inference_local = True


def stored_rows(root: Path) -> list[dict]:
    return json.loads((root / RELATIONS_FILENAME).read_text(encoding="utf-8"))[
        "relations"
    ]


# ---------------------------------------------------------------------------
# Relation verdicts
# ---------------------------------------------------------------------------


def test_a_verdict_decided_off_this_machine_says_so(tmp_path):
    """id: ADR-0001"""
    corpus(tmp_path)
    conn = opened(tmp_path)
    try:
        adjudicate(
            conn, RemoteLLM({"answers": True, "reason": "ja"}), tmp_path, model="gpt"
        )
    finally:
        conn.close()

    [row] = stored_rows(tmp_path)
    assert row["inference_local"] is False
    assert row["inference_provider"] == "openai"
    assert row["inference_host"] == HOSTED
    [verdict] = read_verdicts(tmp_path).values()
    assert verdict.inference_local is False


def test_a_verdict_decided_here_says_so(tmp_path):
    """id: ADR-0001"""
    corpus(tmp_path)
    conn = opened(tmp_path)
    try:
        adjudicate(
            conn, LocalLLM({"answers": False, "reason": "nein"}), tmp_path, model="g"
        )
    finally:
        conn.close()

    [row] = stored_rows(tmp_path)
    assert row["inference_local"] is True
    assert row["inference_provider"] == "ollama"


def test_a_verdict_written_before_the_field_reads_as_unrecorded_not_local(tmp_path):
    """id: ADR-0001"""
    legacy = {
        "file_version": 1,
        "relations": [
            {
                "from": "a#0",
                "to": "b#0",
                "answers": True,
                "reason": "r",
                "model": "m",
                "decided_at": "2024-01-01T00:00:00+00:00",
            },
        ],
    }
    (tmp_path / RELATIONS_FILENAME).write_text(json.dumps(legacy), encoding="utf-8")

    [verdict] = read_verdicts(tmp_path).values()
    assert verdict.inference_local is None
    assert verdict.inference_provider == ""

    # And a rewrite keeps it unrecorded rather than inventing a value.
    write_verdicts(tmp_path, read_verdicts(tmp_path))
    [row] = stored_rows(tmp_path)
    assert row["inference_local"] is None


def test_a_provider_with_no_stamp_records_unrecorded(tmp_path):
    """A test double or a provider built outside ``create_provider`` claims nothing.

    id: ADR-0001
    """
    corpus(tmp_path)
    conn = opened(tmp_path)
    try:
        adjudicate(
            conn, FakeLLM({"answers": True, "reason": "ja"}), tmp_path, model="m"
        )
    finally:
        conn.close()

    [row] = stored_rows(tmp_path)
    assert row["inference_local"] is None


# ---------------------------------------------------------------------------
# Translations
# ---------------------------------------------------------------------------


def test_a_translation_made_off_this_machine_says_so(tmp_path, settings_for):
    """id: ADR-0001"""
    source = tmp_path / "letter.md"
    source.write_text("Sehr geehrte Damen und Herren", encoding="utf-8")
    output = tmp_path / "letter_English.md"

    write_translation(
        output, "Dear Sir or Madam", source, settings_for(tmp_path), llm=RemoteLLM(None)
    )

    provenance = read_provenance(output)
    assert provenance is not None
    assert provenance.inference_local is False
    assert provenance.inference_provider == "openai"
    assert provenance.inference_host == HOSTED
    assert output.read_text(encoding="utf-8").endswith("Dear Sir or Madam")


def test_a_translation_written_before_the_field_reads_as_unrecorded(tmp_path):
    """id: ADR-0001"""
    old = format_front_matter(
        Provenance("a.md", "German", "English", "2024-01-01T00:00:00+00:00")
    )
    assert "inference_local" not in old

    provenance = parse_front_matter(old + "text")
    assert provenance is not None
    assert provenance.inference_local is None


def test_the_front_matter_round_trips_a_host_with_colons(tmp_path):
    """id: ADR-0001"""
    written = Provenance(
        "a.md",
        "German",
        "English",
        "2024-01-01T00:00:00+00:00",
        inference_provider="openai",
        inference_host=HOSTED,
        inference_local=False,
    )

    assert parse_front_matter(format_front_matter(written) + "text") == written


def test_an_unreadable_locality_value_is_unrecorded(tmp_path):
    """id: ADR-0001"""
    text = format_front_matter(Provenance("a.md", "German", "English")).replace(
        "generated_at:", "inference_local: maybe\ngenerated_at:"
    )

    provenance = parse_front_matter(text)
    assert provenance is not None
    assert provenance.inference_local is None


# ---------------------------------------------------------------------------
# report
# ---------------------------------------------------------------------------


def test_report_counts_remote_verdicts_and_translations_beside_analyses(tmp_path):
    """id: ADR-0001"""
    verdicts = {
        ("a#0", "b#0"): Verdict(
            "a#0",
            "b#0",
            True,
            "r",
            "m",
            "t",
            inference_local=False,
            inference_provider="openai",
            inference_host=HOSTED,
        ),
        ("a#1", "b#1"): Verdict(
            "a#1", "b#1", False, "r", "m", "t", inference_local=True
        ),
        ("a#2", "b#2"): Verdict("a#2", "b#2", False, "r", "m", "t"),
    }
    remote = tmp_path / "x_English.md"
    remote.write_text(
        format_front_matter(
            Provenance(
                "x.md",
                "German",
                "English",
                inference_local=False,
                inference_provider="openai",
                inference_host=HOSTED,
            )
        )
        + "text",
        encoding="utf-8",
    )
    plain = tmp_path / "notes.md"
    plain.write_text("not a translation", encoding="utf-8")

    corpus(tmp_path)
    data = build_report(
        ArchiveStorage(tmp_path).list_unit_dirs(), archive_root=tmp_path
    )
    fold_other_inference(data, verdicts.values(), [remote, plain])

    text = render_text(data)
    assert "relation verdicts" in text and "translations" in text
    assert "OFF THIS MACHINE" in text
    inference = render_json(data)["provenance"]["inference"]
    assert inference["verdicts"] == {"local": 1, "remote": 1, "unknown": 1}
    assert inference["translations"] == {"local": 0, "remote": 1, "unknown": 0}
