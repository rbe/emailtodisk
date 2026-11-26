"""The timeline as per-month files plus an index.

Two properties carry this and neither is "the file exists": a shard is keyed on
each **event's own date**, so a message contributes to as many months as its
events fall in; and a shard that empties is removed, because a derived artifact
that outlives its source is a lie with a timestamp.
"""

from __future__ import annotations

from pathlib import Path

from email_to_disk.analysis import store
from email_to_disk.analysis.render import render_master_timeline
from email_to_disk.analysis.schema import (
    SCHEMA_VERSION,
    EmailAnalysis,
    Event,
    EventKind,
    Participant,
    SourceRef,
)
from email_to_disk.analysis.shards import (
    SHARD_DIRNAME,
    UNDATED_SHARD,
    build_shards,
    owns,
    render_index,
    shard_key,
    write_timeline,
)
from email_to_disk.archive.storage import ArchiveStorage

BODY = "message_body.txt"


def event(
    date, kind=EventKind.STATEMENT, description="something happened", **kwargs
) -> Event:
    return Event(
        date=date,
        precision="day" if date else "unknown",
        kind=kind,
        subtype="",
        description=description,
        actors=(),
        source=SourceRef(file=BODY, quote="the quoted span"),
        confidence=0.9,
        **kwargs,
    )


def analysis(folder: str, sent_at: str, events=()) -> EmailAnalysis:
    return EmailAnalysis(
        schema_version=SCHEMA_VERSION,
        message_uid=folder[-4:],
        sent_at=sent_at,
        subject="a subject",
        language="German",
        participants=(Participant("Anna", "anna@example.test", "sender"),),
        gist="a gist",
        events=tuple(events),
        action_items=(),
        model="gemma4:12b",
        generated_at="2024-06-01T00:00:00+00:00",
        folder=folder,
    )


def archive(tmp_path: Path, analyses) -> ArchiveStorage:
    for a in analyses:
        d = tmp_path / a.folder
        d.mkdir(parents=True, exist_ok=True)
        (d / BODY).write_text("the quoted span", encoding="utf-8")
        store.save(d, a)
    return ArchiveStorage(tmp_path)


# ---------------------------------------------------------------------------
# The key
# ---------------------------------------------------------------------------


def test_the_shard_key_is_the_month_and_nothing_is_inferred():
    """id: ADR-0007"""
    assert shard_key("2021-08-11") == "2021-08"
    assert shard_key("2021-08") == "2021-08"
    assert shard_key("2021-08-11T12:58") == "2021-08"
    # A bare year belongs to no single month, and January is not a safe guess.
    assert shard_key("2021") == UNDATED_SHARD
    assert shard_key(None) == UNDATED_SHARD
    assert shard_key("irgendwann im Sommer") == UNDATED_SHARD


def test_one_message_reaches_every_month_its_events_fall_in(tmp_path):
    """id: ADR-0007"""
    one = analysis(
        "2021-08-11_0930_a_1001",
        "2021-08-11T09:30:00",
        [event("2021-08-11"), event("2021-03-02"), event("2022-01-05")],
    )

    shards = {s.key: s for s in build_shards([one])}

    # The whole reason the key is the event's date: a message sent in August
    # routinely carries an event dated March, and filing it under August breaks
    # the chronology the timeline exists for.
    assert sorted(shards) == ["2021-03", "2021-08", "2022-01"]
    assert [s.events for s in shards.values()] == [1, 1, 1]
    # Its own entry in the Messages section appears once, in the month it was sent.
    assert [k for k, s in shards.items() if s.messages] == ["2021-08"]


def test_undated_events_get_their_own_shard(tmp_path):
    """id: ADR-0007"""
    one = analysis(
        "2021-08-11_0930_a_1001",
        "2021-08-11T09:30:00",
        [event(None), event("2021-08-11")],
    )

    shards = {s.key: s for s in build_shards([one])}

    assert shards[UNDATED_SHARD].events == 1
    assert shards["2021-08"].events == 1


def test_shards_read_newest_first_with_undated_last():
    """id: ADR-0007"""
    corpus = [
        analysis(
            "2021-03-02_0930_a_1001", "2021-03-02T09:30:00", [event("2021-03-02")]
        ),
        analysis(
            "2022-01-05_0930_b_1002", "2022-01-05T09:30:00", [event("2022-01-05")]
        ),
        analysis("2021-08-11_0930_c_1003", "2021-08-11T09:30:00", [event(None)]),
    ]

    # 2021-08 is there with zero events: its message produced none, and a
    # message the model found nothing in is exactly what a reader should see.
    assert [s.key for s in build_shards(corpus)] == [
        "2022-01",
        "2021-08",
        "2021-03",
        UNDATED_SHARD,
    ]


# ---------------------------------------------------------------------------
# What lands on disk
# ---------------------------------------------------------------------------


def test_the_events_are_in_the_shards_and_the_index_points_at_them(tmp_path):
    """id: ADR-0007"""
    corpus = [
        analysis(
            "2021-08-11_0930_a_1001",
            "2021-08-11T09:30:00",
            [event("2021-08-11", description="Frist laeuft ab")],
        ),
        analysis(
            "2021-03-02_0930_b_1002",
            "2021-03-02T09:30:00",
            [event("2021-03-02", description="Rechnung gestellt")],
        ),
    ]
    storage = archive(tmp_path, corpus)

    written = write_timeline(storage, corpus)

    august = (tmp_path / SHARD_DIRNAME / "2021-08.md").read_text(encoding="utf-8")
    index = (tmp_path / "MASTER_TIMELINE.md").read_text(encoding="utf-8")
    assert "Frist laeuft ab" in august
    assert "Rechnung gestellt" not in august
    # The index is an index: it links to the shards rather than repeating them.
    assert f"{SHARD_DIRNAME}/2021-08.md" in index
    assert "Frist laeuft ab" not in index
    assert written.events == 2


def test_a_shard_says_what_each_of_its_counts_is_keyed_on(tmp_path):
    """id: ADR-0007"""
    corpus = [
        analysis("2021-08-11_0930_a_1001", "2021-08-11T09:30:00", [event("2021-03-02")])
    ]
    storage = archive(tmp_path, corpus)

    write_timeline(storage, corpus)

    march = (tmp_path / SHARD_DIRNAME / "2021-03.md").read_text(encoding="utf-8")
    august = (tmp_path / SHARD_DIRNAME / "2021-08.md").read_text(encoding="utf-8")
    # March holds the event and no message; August holds the message and no
    # event. Labelling both "Events" and "Messages analyzed" would read as
    # though one produced the other.
    assert "**Events dated 2021-03:** 1" in march
    assert "**Messages sent 2021-03:** 0" in march
    assert "**Messages sent 2021-08:** 1" in august


def test_a_shard_is_captioned_at_the_cut_that_selected_its_entries(tmp_path):
    """`write_timeline` had the threshold for filtering and dropped it before
    `render_shard`, so on the one path the pipeline actually writes a record
    shown as a near-miss was captioned "unverified" instead.

    id: ADR-0007
    """
    one = analysis(
        "2021-08-11_0930_a_1001",
        "2021-08-11T09:30:00",
        [
            event(
                "2021-08-11",
                description="halb belegt",
                verified=False,
                overlap=0.5,
                verification_reason="quote",
            )
        ],
    )
    storage = archive(tmp_path, [one])
    shard = tmp_path / SHARD_DIRNAME / "2021-08.md"

    write_timeline(storage, [one], near_miss_threshold=0.1)
    loose = shard.read_text(encoding="utf-8")
    write_timeline(storage, [one])
    default = shard.read_text(encoding="utf-8")

    assert "paraphrased, not found verbatim" in loose
    # Unsupported at the default 0.8, so it is not in the shard at all.
    assert "halb belegt" not in default


def test_a_shard_that_empties_is_removed(tmp_path):
    """id: ADR-0007"""
    corpus = [
        analysis(
            "2021-08-11_0930_a_1001", "2021-08-11T09:30:00", [event("2021-08-11")]
        ),
        analysis(
            "2021-03-02_0930_b_1002", "2021-03-02T09:30:00", [event("2021-03-02")]
        ),
    ]
    storage = archive(tmp_path, corpus)
    write_timeline(storage, corpus)
    assert (tmp_path / SHARD_DIRNAME / "2021-03.md").exists()

    written = write_timeline(storage, corpus[:1])

    assert not (tmp_path / SHARD_DIRNAME / "2021-03.md").exists()
    assert [p.name for p in written.removed] == ["2021-03.md"]


def test_a_file_this_module_did_not_write_is_left_alone(tmp_path):
    """id: ADR-0007"""
    corpus = [
        analysis("2021-08-11_0930_a_1001", "2021-08-11T09:30:00", [event("2021-08-11")])
    ]
    storage = archive(tmp_path, corpus)
    write_timeline(storage, corpus)
    mine = tmp_path / SHARD_DIRNAME / "notes.md"
    mine.write_text("my own notes", encoding="utf-8")

    write_timeline(storage, corpus)

    assert mine.read_text(encoding="utf-8") == "my own notes"
    assert owns("2021-08.md") and owns("undated.md")
    assert not owns("notes.md") and not owns("MASTER_TIMELINE.md")


def test_rendering_twice_produces_the_same_bytes(tmp_path):
    """id: ADR-0007"""
    corpus = [
        analysis("2021-08-11_0930_a_1001", "2021-08-11T09:30:00", [event("2021-08-11")])
    ]
    storage = archive(tmp_path, corpus)

    write_timeline(storage, corpus)
    first = (tmp_path / SHARD_DIRNAME / "2021-08.md").read_bytes()
    write_timeline(storage, corpus)

    assert (tmp_path / SHARD_DIRNAME / "2021-08.md").read_bytes() == first


def test_the_shard_directory_is_not_mistaken_for_a_unit(tmp_path):
    """id: ADR-0007"""
    corpus = [
        analysis("2021-08-11_0930_a_1001", "2021-08-11T09:30:00", [event("2021-08-11")])
    ]
    storage = archive(tmp_path, corpus)

    write_timeline(storage, corpus)

    # `list_unit_dirs` matches any directory with an underscore in its name,
    # which is why the directory is called `timeline` and not `timeline_shards`.
    assert [d.name for d in storage.list_unit_dirs()] == ["2021-08-11_0930_a_1001"]


def test_the_single_document_renderer_still_produces_the_whole_thing():
    """Kept, and still what it always was: a small corpus wants one file, and
    every test of how an entry is rendered runs through it.

    id: ADR-0007
    """
    corpus = [
        analysis(
            "2021-08-11_0930_a_1001",
            "2021-08-11T09:30:00",
            [event("2021-08-11", description="Frist laeuft ab")],
        )
    ]

    assert "Frist laeuft ab" in render_master_timeline(corpus)


def test_an_empty_corpus_still_writes_an_index(tmp_path):
    """id: ADR-0007"""
    storage = ArchiveStorage(tmp_path)

    written = write_timeline(storage, [])

    assert (tmp_path / "MASTER_TIMELINE.md").exists()
    assert written.events == 0
    assert "**Events:** 0" in render_index([], [])
