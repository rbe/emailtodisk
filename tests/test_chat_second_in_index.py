"""The second a chat line was sent, carried into the index and the query.

Wave 136 stored it (``unit_metadata.json`` ``line_seconds``, read back checked
by ``archive/carrying_line.line_seconds``) and left the index at the line's
minute. The owner's standing question is "who said what, when and where": where
the export stated the second, a chat line's passages, the records quoted from
it and a voice note linked to it are said at that second, precision
``second``; a line with no valid stored second stays at its minute. The body,
the fingerprint and the message identity are not touched (``index`` never
writes the unit). ``--said-since`` / ``--said-until`` compare a passage by the
interval its precision states (``index/said_bounds.py``).

Every archive is imported through the real importer. Zones are pinned where a
test is about zones: the declared ``time_zone`` is the clock, the machine's is
never read.
"""

from __future__ import annotations

import json
import sqlite3
import time
from dataclasses import replace
from datetime import datetime
from pathlib import Path

import pytest

from email_to_disk.acquire.chat.importer import run_chat_import
from email_to_disk.archive.storage import UNIT_METADATA_FILENAME, ArchiveStorage
from email_to_disk.index.build import build_index, build_index_for
from email_to_disk.index.query import search
from email_to_disk.index.query_command import open_index
from email_to_disk.index.query_json import render_json
from email_to_disk.index.query_spec import QuerySpec
from email_to_disk.index.query_text import render_text
from email_to_disk.index.schema import INDEX_VERSION, index_path
from tests.fixtures.chat import ChatExportSpec, ChatLine, write_chat_export
from tests.test_passages import indexed, needs_fts
from tests.test_voice_attribution import SAID, event, save, transcript

VOICE_20 = "audio_1@12-03-2024_14-41-20.ogg"


def at(minute: int, second: int, hour: int = 14) -> datetime:
    return datetime(2024, 3, 12, hour, minute, second)


def tg(sent_at, sender, text="", n=0, **kw) -> ChatLine:
    return ChatLine(sent_at, sender, text, message_id=f"message{n}", **kw)


#: Bob answers at :05, Anna's voice note is :20, Bob again at :45, Anna at :50.
LINES = (
    tg(at(40, 5), "Anna", "Hallo", 1),
    tg(at(41, 5), "Bob", "Die Miete ist da", 2),
    tg(at(41, 20), "Anna", "", 3, attachments=(f"voice_messages/{VOICE_20}",)),
    tg(at(41, 45), "Bob", "Die Miete kommt extra", 4),
    tg(at(41, 50), "Anna", "Die Miete ist neu", 5),
)


def spec_of(
    lines=LINES, *, kind="telegram", clock="ios", name="Sekunden"
) -> ChatExportSpec:
    return ChatExportSpec(name=name, kind=kind, lines=tuple(lines), clock=clock)


def imported(
    tmp_path: Path, settings_for, spec: ChatExportSpec | None = None, **overrides
):
    settings = settings_for(tmp_path / "box", **overrides)
    run_chat_import(
        settings, write_chat_export(tmp_path / "export" / "chat", spec or spec_of())
    )
    [unit] = ArchiveStorage(settings.output_dir).list_unit_dirs()
    return settings, unit


def metadata_of(unit: Path) -> dict:
    return json.loads((unit / UNIT_METADATA_FILENAME).read_text(encoding="utf-8"))


def write_metadata(unit: Path, metadata: dict) -> None:
    (unit / UNIT_METADATA_FILENAME).write_text(json.dumps(metadata), encoding="utf-8")


def chat_passages(conn: sqlite3.Connection) -> dict[str, tuple[str, str, str]]:
    """``text -> (said_at, precision, as stated)`` for each chat line that has text."""
    return {
        row["text"]: (row["said_at"], row["said_at_precision"], row["said_at_original"])
        for row in conn.execute(
            "SELECT * FROM passages WHERE span_kind = 'chat' ORDER BY ordinal"
        )
    }


def ask(root: Path, **spec):
    conn = open_index(root)
    try:
        return search(conn, QuerySpec(**spec))
    finally:
        conn.close()


def answer(root: Path, **spec) -> tuple[str, dict]:
    result = ask(root, **spec)
    return render_text(result, QuerySpec(**spec)), render_json(
        result, QuerySpec(**spec)
    )


def found(root: Path, **spec) -> list[str]:
    """The texts of the passages a query lists, in the order it lists them."""
    return [
        p["snippet"] for u in answer(root, **spec)[1]["units"] for p in u["passages"]
    ]


@pytest.fixture
def machine_zone(monkeypatch):
    def pin(name: str) -> None:
        monkeypatch.setenv("TZ", name)
        time.tzset()

    yield pin
    monkeypatch.undo()
    time.tzset()


# ---------------------------------------------------------------------------
# What the index writes
# ---------------------------------------------------------------------------


def test_a_chat_passage_is_said_at_the_second_the_export_stated(tmp_path, settings_for):
    """id: ADR-0008"""
    settings, _ = imported(tmp_path, settings_for)

    conn = indexed(settings.output_dir)

    assert chat_passages(conn)["Die Miete ist da"] == (
        "2024-03-12T14:41:05",
        "second",
        "2024-03-12T14:41:05",
    )
    assert chat_passages(conn)["Hallo"][:2] == ("2024-03-12T14:40:05", "second")


def test_a_line_with_no_stored_second_stays_at_its_minute(tmp_path, settings_for):
    """id: ADR-0008"""
    settings, unit = imported(tmp_path, settings_for)
    metadata = metadata_of(unit)
    metadata["line_seconds"] = [
        e for e in metadata["line_seconds"] if e["ordinal"] != 4
    ]
    write_metadata(unit, metadata)

    passages = chat_passages(indexed(settings.output_dir))

    assert passages["Die Miete kommt extra"] == (
        "2024-03-12T14:41:00",
        "minute",
        "2024-03-12T14:41",
    )
    assert passages["Die Miete ist da"][1] == "second"


@pytest.mark.parametrize(
    "broken",
    [
        pytest.param("a string", id="not-a-list"),
        pytest.param([1, "x", None], id="entries-are-not-mappings"),
        pytest.param(
            [{"ordinal": True, "time": "2024-03-12 14:41:05"}], id="bool-ordinal"
        ),
        pytest.param(
            [{"ordinal": 2, "time": "2024-03-12 14:42:05"}],
            id="minute-disagrees-with-the-body",
        ),
        pytest.param(
            [{"ordinal": 2, "time": "2024-03-12 14:41"}], id="no-second-in-the-time"
        ),
        pytest.param(
            [
                {"ordinal": 2, "time": "2024-03-12 14:41:05"},
                {"ordinal": 2, "time": "2024-03-12 14:41:06"},
            ],
            id="an-ordinal-named-twice",
        ),
    ],
)
def test_a_list_the_validated_reader_refuses_is_read_as_having_none(
    tmp_path, settings_for, broken
):
    """The reader decides, never a second guess: every passage keeps its minute.

    The two entries for one ordinal are believed for neither, so the other
    lines keep their minute as well when the whole list is no list; where one
    entry alone is broken, the reader's verdict for that entry is the one used.

    id: ADR-0008
    """
    settings, unit = imported(tmp_path, settings_for)
    metadata = metadata_of(unit)
    metadata["line_seconds"] = broken
    write_metadata(unit, metadata)

    passages = chat_passages(indexed(settings.output_dir))

    assert {value[1] for value in passages.values()} == {"minute"}
    assert passages["Die Miete ist da"][0] == "2024-03-12T14:41:00"


def test_an_unit_without_a_stored_second_is_indexed_as_it_was(tmp_path, settings_for):
    """A WhatsApp export that states minutes only: nothing is stored, nothing changes.

    id: ADR-0008
    """
    lines = tuple(replace(line, attachments=()) for line in LINES)
    settings, unit = imported(
        tmp_path, settings_for, spec_of(lines, kind="whatsapp", clock="android")
    )

    assert "line_seconds" not in metadata_of(unit)
    passages = chat_passages(indexed(settings.output_dir))

    assert {value[1] for value in passages.values()} == {"minute"}
    assert passages["Die Miete ist da"] == (
        "2024-03-12T14:41:00",
        "minute",
        "2024-03-12T14:41",
    )


def test_index_never_writes_the_unit(tmp_path, settings_for):
    """The body, the fingerprint and the message identity are those the import wrote.

    id: ADR-0008
    """
    settings, unit = imported(tmp_path, settings_for)
    before = {p.name: p.read_bytes() for p in unit.iterdir() if p.is_file()}

    indexed(settings.output_dir)

    assert {p.name: p.read_bytes() for p in unit.iterdir() if p.is_file()} == before
    assert (
        "[2024-03-12 14:41] Bob: Die Miete ist da"
        in before["message_body.txt"].decode()
    )
    assert b":05" not in before["message_body.txt"]


def test_a_forwarded_line_s_second_is_when_it_was_passed_on(tmp_path, settings_for):
    """id: ADR-0008"""
    lines = (
        tg(at(40, 5), "Anna", "Hallo", 1),
        tg(at(41, 5), "Bob", "Die Miete ist da", 2, forwarded_from="Carol"),
    )
    settings, _ = imported(tmp_path, settings_for, spec_of(lines))

    row = (
        indexed(settings.output_dir)
        .execute("SELECT * FROM passages WHERE text = 'Die Miete ist da'")
        .fetchone()
    )

    # When Carol first wrote it is not stated; the forwarder's second is when it was passed on.
    assert (row["said_at"], row["said_at_precision"]) == (None, "")
    assert row["passed_on_at"] == "2024-03-12T14:41:05"


def test_a_voice_note_s_transcript_takes_its_line_s_second(tmp_path, settings_for):
    """id: ADR-0008"""
    settings, unit = imported(tmp_path, settings_for)
    save(unit, event(SAID, transcript(unit, VOICE_20)))

    conn = indexed(settings.output_dir)
    row = conn.execute("SELECT * FROM passages WHERE span_kind = 'voice'").fetchone()
    record = conn.execute(
        "SELECT s.* FROM statements s JOIN events e ON e.id = s.record_id WHERE e.quote = ?",
        (SAID,),
    ).fetchone()

    assert (row["said_at"], row["said_at_precision"]) == (
        "2024-03-12T14:41:20",
        "second",
    )
    assert (record["said_at"], record["said_at_precision"]) == (
        "2024-03-12T14:41:20",
        "second",
    )


def test_a_record_quoted_from_a_line_is_said_at_that_second(tmp_path, settings_for):
    """id: ADR-0008"""
    settings, unit = imported(tmp_path, settings_for)
    save(unit, event("Die Miete ist da", "message_body.txt", ("Bob",)))

    conn = indexed(settings.output_dir)
    [record] = conn.execute(
        "SELECT s.* FROM statements s JOIN events e ON e.id = s.record_id WHERE e.quote = 'Die Miete ist da'"
    ).fetchall()

    assert (record["said_at"], record["said_at_precision"]) == (
        "2024-03-12T14:41:05",
        "second",
    )


# ---------------------------------------------------------------------------
# Whose clock
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "zone, wall",
    [
        pytest.param("Europe/Berlin", "2024-03-12T14:41:05", id="berlin-is-utc-plus-1"),
        # The export's naive times are read on the importer's clock (Berlin) and filed on the declared one.
        pytest.param(
            "America/New_York", "2024-03-12T09:41:05", id="new-york-is-utc-minus-4"
        ),
    ],
)
@pytest.mark.parametrize("machine", ["UTC", "Pacific/Auckland", "America/Los_Angeles"])
def test_the_second_is_on_the_declared_zone_s_clock_never_the_machine_s(
    tmp_path, settings_for, machine_zone, zone, wall, machine
):
    """id: ADR-0008"""
    machine_zone(machine)
    settings, _ = imported(tmp_path, settings_for, **{"time_zone": zone})
    build_index_for(settings)
    conn = sqlite3.connect(index_path(settings.output_dir))

    row = conn.execute(
        "SELECT said_at, said_at_instant, said_at_precision FROM passages WHERE text = 'Die Miete ist da'"
    ).fetchone()

    assert row == (wall, "2024-03-12T13:41:05+00:00", "second")


# ---------------------------------------------------------------------------
# What a query shows
# ---------------------------------------------------------------------------


def test_the_query_shows_the_second_where_the_precision_is_second_text_and_json(
    tmp_path, settings_for
):
    """id: ADR-0008"""
    settings, _ = imported(tmp_path, settings_for)
    needs_fts(indexed(settings.output_dir))

    text, payload = answer(settings.output_dir, text="Miete ist da")

    [passage] = payload["units"][0]["passages"]
    assert passage["said_at_shown"] == "2024-03-12 14:41:05"
    assert (passage["said_at"], passage["said_at_precision"]) == (
        "2024-03-12T14:41:05",
        "second",
    )
    assert "2024-03-12 14:41:05 [headers]" in text


def test_a_minute_precise_passage_is_shown_to_the_minute_as_before(
    tmp_path, settings_for
):
    """id: ADR-0008"""
    lines = tuple(replace(line, attachments=()) for line in LINES)
    settings, _ = imported(
        tmp_path, settings_for, spec_of(lines, kind="whatsapp", clock="android")
    )
    needs_fts(indexed(settings.output_dir))

    text, payload = answer(settings.output_dir, text="Miete ist da")

    [passage] = payload["units"][0]["passages"]
    assert (passage["said_at_shown"], passage["said_at_precision"]) == (
        "2024-03-12 14:41",
        "minute",
    )
    assert "2024-03-12 14:41 [headers]" in text and "14:41:" not in text


def test_two_lines_of_one_minute_are_listed_in_the_order_of_their_seconds(
    tmp_path, settings_for
):
    """id: ADR-0008"""
    settings, _ = imported(tmp_path, settings_for)
    needs_fts(indexed(settings.output_dir))

    _, payload = answer(settings.output_dir, text="Miete", passages=10)

    shown = [(p["snippet"], p["said_at"]) for p in payload["units"][0]["passages"]]
    assert [at for _, at in shown] == sorted(at for _, at in shown)
    assert [at[-8:] for _, at in shown] == ["14:41:05", "14:41:45", "14:41:50"]


# ---------------------------------------------------------------------------
# --said-since / --said-until
# ---------------------------------------------------------------------------


def test_a_time_with_seconds_bounds_second_precise_passages_exactly(
    tmp_path, settings_for
):
    """id: ADR-0008"""
    settings, _ = imported(tmp_path, settings_for)
    needs_fts(indexed(settings.output_dir))
    root = settings.output_dir

    assert (
        len(found(root, text="Miete", said_since="2024-03-12T14:41:45", passages=10))
        == 2
    )
    assert (
        len(found(root, text="Miete", said_since="2024-03-12 14:41:46", passages=10))
        == 1
    )
    assert (
        len(found(root, text="Miete", said_until="2024-03-12T14:41:05", passages=10))
        == 1
    )
    assert (
        len(found(root, text="Miete", said_until="2024-03-12T14:41:04", passages=10))
        == 0
    )
    assert (
        len(
            found(
                root,
                text="Miete",
                said_since="2024-03-12T14:41:06",
                said_until="2024-03-12T14:41:45",
                passages=10,
            )
        )
        == 1
    )


def test_a_minute_precise_passage_is_not_dropped_by_a_bound_with_seconds(
    tmp_path, settings_for
):
    """The rule: a passage matches a bound if any instant of the period it states could.

    A line stated as 14:41 may have been sent at 14:41:00 or at 14:41:59, so
    ``--said-since 14:41:30`` and ``--said-until 14:41:30`` both keep it; a
    bound outside the minute decides as it always did.

    id: ADR-0008
    """
    lines = tuple(replace(line, attachments=()) for line in LINES)
    settings, _ = imported(
        tmp_path, settings_for, spec_of(lines, kind="whatsapp", clock="android")
    )
    needs_fts(indexed(settings.output_dir))
    root = settings.output_dir
    count = lambda **kw: len(found(root, text="Miete", passages=10, **kw))  # noqa: E731

    assert count() == 3
    assert count(said_since="2024-03-12T14:41:30") == 3
    assert count(said_until="2024-03-12T14:41:30") == 3
    assert count(said_since="2024-03-12T14:42:00") == 0
    assert count(said_until="2024-03-12T14:40:59") == 0
    assert (
        count(said_since="2024-03-12T14:41:59", said_until="2024-03-12T14:41:00") == 3
    )


def test_a_unit_with_both_precisions_answers_each_by_its_own_period(
    tmp_path, settings_for
):
    """One bound, both kinds of passage: the second-precise by the second, the minute-precise whole.

    id: ADR-0008
    """
    settings, unit = imported(tmp_path, settings_for)
    metadata = metadata_of(unit)
    metadata["line_seconds"] = [
        e for e in metadata["line_seconds"] if e["ordinal"] != 5
    ]
    write_metadata(unit, metadata)
    needs_fts(indexed(settings.output_dir))

    shown = found(
        settings.output_dir, text="Miete", said_since="2024-03-12T14:41:30", passages=10
    )

    # 14:41:05 is wholly before the bound; 14:41:45 is after; the line with only its minute may be.
    assert len(shown) == 2


def test_the_records_use_the_same_rule(tmp_path, settings_for):
    """id: ADR-0008"""
    settings, unit = imported(tmp_path, settings_for)
    save(unit, event("Die Miete ist da", "message_body.txt", ("Bob",)))
    indexed(settings.output_dir)

    def records(**spec) -> int:
        return sum(len(u.events) for u in ask(settings.output_dir, **spec).units)

    assert records(said_since="2024-03-12T14:41:05") == 1
    assert records(said_since="2024-03-12T14:41:06") == 0
    assert records(said_until="2024-03-12T14:41:05") == 1
    assert records(said_until="2024-03-12T14:41:04") == 0


def test_a_date_bound_still_includes_the_period_it_names(tmp_path, settings_for):
    """id: ADR-0008"""
    settings, _ = imported(tmp_path, settings_for)
    needs_fts(indexed(settings.output_dir))
    root = settings.output_dir

    assert (
        len(
            found(
                root,
                text="Miete",
                said_since="2024-03-12",
                said_until="2024-03-12",
                passages=10,
            )
        )
        == 3
    )
    assert len(found(root, text="Miete", said_since="2024-03-13", passages=10)) == 0
    assert len(found(root, text="Miete", said_until="2024-03-11", passages=10)) == 0


# ---------------------------------------------------------------------------
# The rule itself, row by row
# ---------------------------------------------------------------------------


def rows_matching(
    rows: list[tuple[str, str]], since: str = "", until: str = ""
) -> list[tuple[str, str]]:
    from email_to_disk.index.said_bounds import said_at_bounds

    clause, params = said_at_bounds("p.said_at", "p.said_at_precision", since, until)
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE passages (said_at TEXT, said_at_precision TEXT)")
    conn.executemany("INSERT INTO passages VALUES (?, ?)", rows)
    return [
        tuple(r)
        for r in conn.execute(
            f"SELECT said_at, said_at_precision FROM passages p WHERE {clause or '1'}",
            params,
        )
    ]


PRECISIONS = [
    ("2024-03-12T14:41:30", "second"),
    ("2024-03-12T14:41:00", "minute"),
    ("2024-03-12T00:00:00", "day"),
    ("2024-03-12T14:41:30", ""),
]


@pytest.mark.parametrize(
    "since, until, kept",
    [
        # Bounds that are no finer than a row's precision decide as the string comparison did.
        pytest.param("2024-03-12", "", [0, 1, 2, 3], id="since-the-day"),
        pytest.param("2024-03-13", "", [], id="since-the-next-day"),
        pytest.param("", "2024-03-11", [], id="until-the-day-before"),
        pytest.param("", "2024-03-12", [0, 1, 2, 3], id="until-the-day"),
        pytest.param("2024-03-12T14:41", "", [0, 1, 2, 3], id="since-the-minute"),
        # A bound finer than a row's precision never drops what the period could satisfy.
        pytest.param(
            "2024-03-12T14:41:30",
            "",
            [0, 1, 2, 3],
            id="since-a-second-inside-the-minute",
        ),
        pytest.param(
            "2024-03-12T14:41:31", "", [1, 2], id="since-a-second-after-the-exact-ones"
        ),
        pytest.param("2024-03-12T14:42:00", "", [2], id="since-the-next-minute"),
        pytest.param("2024-03-12T23:59:59", "", [2], id="since-late-in-the-day"),
        pytest.param(
            "",
            "2024-03-12T14:41:29",
            [1, 2],
            id="until-before-the-exact-ones-in-the-minute",
        ),
        pytest.param("", "2024-03-12T14:40:59", [2], id="until-before-the-minute"),
        pytest.param("", "2024-03-12T00:00:00", [2], id="until-midnight"),
        pytest.param(
            "2024-03-12 14:41:30",
            "2024-03-12 14:41:30",
            [0, 1, 2, 3],
            id="a-space-for-the-T",
        ),
    ],
)
def test_a_passage_matches_a_bound_when_the_period_it_states_could(since, until, kept):
    """id: ADR-0008"""
    assert rows_matching(PRECISIONS, since, until) == [PRECISIONS[i] for i in kept]


def test_a_passage_nothing_dated_matches_no_bound():
    """id: ADR-0008"""
    assert rows_matching(
        [(None, ""), ("2024-03-12T14:41:30", "second")], since="2024"
    ) == [("2024-03-12T14:41:30", "second")]


# ---------------------------------------------------------------------------
# The version
# ---------------------------------------------------------------------------


def test_the_index_is_version_twenty_one_and_an_older_one_is_named_as_one_to_rebuild(
    tmp_path, settings_for, capsys
):
    """id: ADR-0008"""
    settings, _ = imported(tmp_path, settings_for)
    build_index(ArchiveStorage(settings.output_dir))
    conn = sqlite3.connect(index_path(settings.output_dir))
    assert INDEX_VERSION == 21
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 21
    conn.execute("PRAGMA user_version = 19")
    conn.commit()
    conn.close()

    assert open_index(settings.output_dir) is None

    out = capsys.readouterr().out
    assert (
        "built by index version 19, this is version 21" in out
        and "Rebuild it:  corpus index" in out
    )


# ---------------------------------------------------------------------------
# A time as a --said-since / --said-until value reaches the operator (review F1)
# ---------------------------------------------------------------------------


def test_the_command_takes_a_said_bound_with_seconds_and_lists_the_right_passages(
    tmp_path, settings_for, capsys
):
    """id: ADR-0008"""
    from tests.test_query_roles import args
    from email_to_disk.index.query_command import run_query

    settings, _ = imported(tmp_path, settings_for)
    indexed(settings.output_dir)
    capsys.readouterr()

    run_query(
        settings,
        args(text="Miete", said_since="2024-03-12T14:41:45", json=True, passages=10),
    )
    payload = json.loads(capsys.readouterr().out)
    assert [p["said_at"][-8:] for p in payload["units"][0]["passages"]] == [
        "14:41:45",
        "14:41:50",
    ]

    run_query(
        settings,
        args(text="Miete", said_until="2024-03-12 14:41:05", json=True, passages=10),
    )
    payload = json.loads(capsys.readouterr().out)
    assert [p["said_at"][-8:] for p in payload["units"][0]["passages"]] == ["14:41:05"]


@pytest.mark.parametrize(
    "value",
    [
        "2024-03-12T25:00",
        "2024-03-12T14:61",
        "2024-03-12T14:41:61",
        "2024-02-30T10:00",
        "14:41",
    ],
)
@pytest.mark.parametrize("field", ["said_since", "said_until"])
def test_a_bad_time_is_still_refused_by_the_command(
    tmp_path, settings_for, capsys, field, value
):
    """id: ADR-0008"""
    from tests.test_query_roles import args
    from email_to_disk.index.query_command import run_query

    settings, _ = imported(tmp_path, settings_for)
    indexed(settings.output_dir)
    capsys.readouterr()

    with pytest.raises(SystemExit) as stopped:
        run_query(settings, args(text="Miete", **{field: value}))
    assert stopped.value.code == 1
    assert "Nothing was asked" in capsys.readouterr().out


def test_the_server_takes_a_said_bound_with_seconds_and_refuses_a_bad_one(
    tmp_path, settings_for
):
    """id: ADR-0008"""
    from email_to_disk.serve.http import dispatch
    from tests.test_serve import _req

    settings, _ = imported(tmp_path, settings_for)
    indexed(settings.output_dir)
    root = settings.output_dir

    good = dispatch(
        root,
        _req(
            "POST",
            "/api/query",
            {"text": "Miete", "said_since": "2024-03-12T14:41:45", "passages": 10},
        ),
    )
    assert good.status == 200, good.body
    shown = [
        p["said_at"][-8:] for u in json.loads(good.body)["units"] for p in u["passages"]
    ]
    assert shown == ["14:41:45", "14:41:50"]

    bad = dispatch(
        root,
        _req("POST", "/api/query", {"text": "Miete", "said_until": "2024-03-12T25:00"}),
    )
    assert bad.status == 400

    # since/until/as_of remain days: a time there is still refused.
    assert (
        dispatch(root, _req("POST", "/api/query", {"since": "2024-03-12T14:41"})).status
        == 400
    )


# ---------------------------------------------------------------------------
# A record keeps the minute when its lines agree on the minute only (review F2)
# ---------------------------------------------------------------------------


def moment_of_record(tmp_path, settings_for, lines, quote):
    settings, unit = imported(tmp_path, settings_for, spec_of(lines))
    save(unit, event(quote, "message_body.txt", ("Bob",)))
    conn = indexed(settings.output_dir)
    row = conn.execute("SELECT said_at, said_at_precision FROM statements").fetchone()
    return None if row is None else (row["said_at"], row["said_at_precision"])


def test_a_quote_written_twice_in_one_minute_keeps_that_minute(tmp_path, settings_for):
    """id: ADR-0008"""
    lines = (
        tg(at(41, 5), "Bob", "Ja genau", 1),
        tg(at(41, 45), "Bob", "Ja genau", 2),
        tg(at(42, 10), "Anna", "Gut", 3),
    )
    assert moment_of_record(tmp_path, settings_for, lines, "Ja genau") == (
        "2024-03-12T14:41:00",
        "minute",
    )


def test_a_quote_written_twice_in_the_same_second_keeps_the_second(
    tmp_path, settings_for
):
    """id: ADR-0008"""
    lines = (
        tg(at(41, 5), "Bob", "Ja genau", 1),
        tg(at(41, 5), "Bob", "Ja genau", 2),
        tg(at(42, 10), "Anna", "Gut", 3),
    )
    assert moment_of_record(tmp_path, settings_for, lines, "Ja genau") == (
        "2024-03-12T14:41:05",
        "second",
    )


def test_a_quote_written_in_two_minutes_has_no_one_time(tmp_path, settings_for):
    """id: ADR-0008"""
    lines = (
        tg(at(41, 5), "Bob", "Ja genau", 1),
        tg(at(43, 5), "Bob", "Ja genau", 2),
        tg(at(44, 10), "Anna", "Gut", 3),
    )
    moment = moment_of_record(tmp_path, settings_for, lines, "Ja genau")
    assert moment is not None and moment[0] is None


@pytest.mark.parametrize(
    "value",
    ["2024-13-45", "2024-03-12xyz", "2024-02-30", "2024-03-12T25:00", "morgen", ""],
)
def test_a_bound_that_is_not_a_time_is_not_padded_into_one(value):
    """id: ADR-0008"""
    from email_to_disk.index.said_bounds import floor

    assert floor(value) is None


def test_a_bound_is_padded_to_the_start_of_its_period():
    """id: ADR-0008"""
    from email_to_disk.index.said_bounds import floor

    assert floor("2024-12") == "2024-12-01T00:00:00"
    assert floor("2024-03-12 14:41") == "2024-03-12T14:41:00"
    assert floor("2024-03-12T14:41:30+01:00") == "2024-03-12T14:41:30"
