"""A record that reelbox hands over: its origin, its transcript, and a second send.

The routes run without a socket. The speech engine is a fake one that fails
the test when a recording with a given transcript reaches it.
"""

from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
from urllib.parse import quote, unquote

import pytest

from email_to_disk.acquire import held_record
from email_to_disk.analysis.attribution import _sent_at, source_of
from email_to_disk.archive.provenance import TranscriptRecord, read_manifest
from email_to_disk.archive.storage import ArchiveStorage, analysable_inputs
from email_to_disk.convert import audio as audio_module
from email_to_disk.convert.audio import AudioConverter
from email_to_disk.convert.base import ConversionResult
from email_to_disk.convert.driver import run_extraction
from email_to_disk.index.build import _source_of
from email_to_disk.archive.units import UnitKind, recorded_transcripts
from email_to_disk.index.unit_view import unit_detail
from email_to_disk.serve.http import dispatch
from tests.test_serve import _req

VIDEO = b"\x00\x01video bytes"
ORIGIN = {
    "url": "https://www.instagram.com/reel/x/",
    "author": "Anna Beispiel",
    "published": "2026-03-01T08:00:00Z",
}
WORDS = "Ein Satz über Bäume.\nNoch ein Satz.\n"
VTT = "WEBVTT\n\n00:00:00.000 --> 00:00:02.000\nEin Satz über Bäume.\n"


def send(root, settings, files: dict[str, bytes], *, origin=None, of=None) -> Path:
    """Hand one record over and answer the folder of its unit."""
    listed = [
        {
            "name": name,
            "size": len(body),
            **({"transcriptOf": (of or {})[name]} if name in (of or {}) else {}),
        }
        for name, body in files.items()
    ]
    record = {"source": "reelbox", "title": "Reel", "files": listed}
    if origin is not None:
        record["origin"] = origin
    started = dispatch(root, _req("POST", "/import", record))
    assert started.status == 201, started.body
    import_id = json.loads(started.body)["id"]
    for name, body in files.items():
        request = _req(
            "PUT",
            f"/import/{import_id}/files/{quote(name, safe='')}",
            headers={"Content-Length": str(len(body))},
        )
        assert dispatch(root, replace(request, body=body)).status == 204
    done = dispatch(root, _req("POST", f"/import/{import_id}/done"), settings=settings)
    assert done.status == 200, done.body
    return root / unquote(json.loads(done.body)["href"].split("=", 1)[1])


def with_transcript(words: str = WORDS, name: str = "reel [x]") -> dict:
    video = f"{name}.mp4"
    return {
        "files": {
            video: VIDEO,
            f"{name}.txt": words.encode(),
            f"{name}.vtt": VTT.encode(),
        },
        "of": {f"{name}.txt": video, f"{name}.vtt": video},
        "origin": ORIGIN,
    }


def metadata_of(unit: Path) -> dict:
    return ArchiveStorage.load_unit_metadata(unit) or {}


def texts(unit: Path) -> dict[str, str]:
    """What the model would read of the unit."""
    return dict(analysable_inputs(unit, metadata=metadata_of(unit)))


@pytest.fixture
def settings(tmp_path, settings_for):
    return settings_for(tmp_path)


@pytest.fixture
def no_engine(monkeypatch):
    def heard(self, engine, path, settings):
        raise AssertionError(f"{path.name} was transcribed again")

    monkeypatch.setattr(AudioConverter, "_transcribe", heard)


def test_the_unit_has_the_day_the_address_and_the_author_of_the_post(
    tmp_path, settings
):
    """id: ADR-2026-12-18-65v"""
    unit = send(tmp_path, settings, **with_transcript())
    metadata = metadata_of(unit)
    assert metadata["date"] == "2026-03-01T09:00:00+01:00"
    assert metadata["date_synthesised"] is False
    assert unit.parent.name == "2026-03-01"
    assert metadata["origin"] == ORIGIN
    assert metadata["participants"] == ["Anna Beispiel"]
    assert _source_of(metadata, UnitKind.DOCUMENT) == ("document", ORIGIN["url"])
    detail = unit_detail(ArchiveStorage(tmp_path), str(unit.relative_to(tmp_path)))
    assert detail["origin"] == ORIGIN


def test_a_record_without_an_origin_keeps_a_synthesised_date(tmp_path, settings):
    """id: ADR-2026-12-18-65v"""
    metadata = metadata_of(send(tmp_path, settings, {"reel.mp4": VIDEO}))
    assert metadata["date_synthesised"] is True
    assert "origin" not in metadata and "participants" not in metadata


def test_a_given_transcript_is_the_text_of_its_recording_and_no_engine_runs(
    tmp_path, settings, no_engine
):
    """id: ADR-0006"""
    unit = send(tmp_path, settings, **with_transcript())
    history = run_extraction(settings)
    assert (history.converted, history.failed, history.unreadable) == (1, 0, [])
    assert texts(unit) == {"reel_[x].mp4.md": WORDS}
    assert source_of(unit, "reel_[x].mp4.md") == ("reel_[x].mp4", True)
    row = read_manifest(unit)["reel_[x].mp4.md"]
    assert (row.extractor, row.transcribed, row.engine) == (
        "given transcript",
        True,
        "",
    )


def test_an_empty_given_transcript_counts_as_no_text_found(
    tmp_path, settings, no_engine
):
    """id: ADR-0006"""
    send(tmp_path, settings, **with_transcript(words=""))
    history = run_extraction(settings)
    assert (history.converted, history.failed, history.nothing_found) == (0, 0, 1)


def test_a_second_send_with_the_transcript_joins_the_first_unit(
    tmp_path, settings, no_engine
):
    """id: ADR-2026-12-18-65v"""
    first = send(tmp_path, settings, {"reel [x].mp4": VIDEO})
    second = send(tmp_path, settings, **with_transcript())
    assert second == first
    assert len(list((tmp_path / "files").rglob("*.mp4"))) == 1
    metadata = metadata_of(first)
    assert metadata["documents"] == ["reel_[x].mp4", "reel_[x].txt", "reel_[x].vtt"]
    assert list(metadata["document_digests"]) == [
        "reel [x].mp4",
        "reel_[x].txt",
        "reel_[x].vtt",
    ]
    assert metadata["date"] == "2026-03-01T09:00:00+01:00"
    run_extraction(settings)
    assert texts(first) == {"reel_[x].mp4.md": WORDS}
    before = metadata_of(first)
    assert send(tmp_path, settings, **with_transcript()) == first
    assert metadata_of(first) == before


def test_a_renamed_recording_with_a_new_transcript_replaces_the_older_words(
    tmp_path, settings, no_engine
):
    """id: ADR-2026-12-18-65v"""
    unit = send(tmp_path, settings, **with_transcript())
    run_extraction(settings)
    run_extraction(settings)  # a plain re-run records the text as kept
    again = send(
        tmp_path, settings, **with_transcript(words="Bessere Worte.\n", name="neu")
    )
    assert again == unit
    run_extraction(settings)
    assert texts(unit) == {"reel_[x].mp4.md": "Bessere Worte.\n"}
    assert len(list(unit.glob("*.txt"))) == 1


def test_a_hand_edited_text_survives_a_new_transcript(tmp_path, settings, no_engine):
    """id: ADR-0006"""
    unit = send(tmp_path, settings, **with_transcript())
    run_extraction(settings)
    (unit / "reel_[x].mp4.md").write_text("Von Hand.\n", encoding="utf-8")
    send(tmp_path, settings, **with_transcript(words="Bessere Worte.\n"))
    run_extraction(settings)
    assert texts(unit) == {"reel_[x].mp4.md": "Von Hand.\n"}


def test_a_record_that_an_older_reelbox_sent_loses_its_second_text(
    tmp_path, settings, no_engine
):
    """id: ADR-2026-12-18-65v"""
    record = with_transcript()
    unit = send(tmp_path, settings, record["files"])
    storage = ArchiveStorage(tmp_path)
    run_extraction(settings, only=("txt",))
    assert texts(unit) == {"reel_[x].txt.md": WORDS}
    assert send(tmp_path, settings, **record) == unit
    run_extraction(settings)
    assert texts(unit) == {"reel_[x].mp4.md": WORDS}
    assert storage.list_unit_dirs() == [unit]


def test_the_same_video_with_other_bytes_is_another_record(tmp_path, settings):
    """id: ADR-2026-12-18-65v"""
    first = send(tmp_path, settings, {"reel.mp4": VIDEO})
    assert send(tmp_path, settings, {"reel.mp4": VIDEO + b"!"}) != first


def test_a_post_that_shares_one_image_is_another_record(tmp_path, settings):
    """id: ADR-2026-12-18-65v"""
    first = send(tmp_path, settings, {"a.jpg": b"image", "v.mp4": VIDEO})
    assert send(tmp_path, settings, {"a.jpg": b"image"}) != first


def test_a_unit_keeps_its_origin_when_another_address_has_the_same_video(
    tmp_path, settings
):
    """id: ADR-2026-12-18-65v"""
    unit = send(tmp_path, settings, {"v.mp4": VIDEO}, origin=ORIGIN)
    before = metadata_of(unit)
    copy = {
        "url": "https://example.org/copy",
        "author": "Bert",
        "published": "2026-05-05",
    }
    assert send(tmp_path, settings, {"v.mp4": VIDEO}, origin=copy) == unit
    assert metadata_of(unit) == before
    assert send(tmp_path, settings, {"v.mp4": VIDEO}, origin={"url": ORIGIN["url"]})
    assert metadata_of(unit) == before


def test_a_transcript_that_a_person_edited_stays(tmp_path, settings, no_engine):
    """id: ADR-2026-12-18-65v"""
    unit = send(tmp_path, settings, **with_transcript())
    (unit / "reel_[x].txt").write_text("Von Hand.\n", encoding="utf-8")
    send(tmp_path, settings, **with_transcript(words="Bessere Worte.\n"))
    assert (unit / "reel_[x].txt").read_text(encoding="utf-8") == "Von Hand.\n"


def test_two_recordings_with_the_same_words_keep_their_own_transcripts(
    tmp_path, settings
):
    """id: ADR-2026-12-18-65v"""
    media = {"a.mp4": VIDEO, "b.mp4": VIDEO + b"b"}
    of = {"a.txt": "a.mp4", "b.txt": "b.mp4"}
    unit = send(
        tmp_path, settings, {**media, "a.txt": b"Worte", "b.txt": b"Musik"}, of=of
    )
    send(tmp_path, settings, {**media, "a.txt": b"Musik", "b.txt": b"Musik"}, of=of)
    assert metadata_of(unit)["transcripts"] == of
    assert (unit / "a.txt").read_bytes() == (unit / "b.txt").read_bytes() == b"Musik"


def test_a_join_that_stopped_leaves_no_second_transcript(
    tmp_path, settings, monkeypatch
):
    """id: ADR-2026-12-18-65v"""
    unit = send(tmp_path, settings, {"reel [x].mp4": VIDEO})
    with monkeypatch.context() as broken:
        broken.setattr(
            held_record, "_record_join", lambda *_: (_ for _ in ()).throw(OSError())
        )
        with pytest.raises(AssertionError, match="OSError"):
            send(tmp_path, settings, **with_transcript())
    assert send(tmp_path, settings, **with_transcript()) == unit
    assert [path.name for path in unit.glob("*.txt")] == ["reel_[x].txt"]


def test_a_hand_edited_metadata_file_does_not_stop_an_import(tmp_path, settings):
    """id: ADR-2026-12-18-65v"""
    unit = send(tmp_path, settings, **with_transcript())
    path = ArchiveStorage.unit_metadata_path(unit)
    broken = {**metadata_of(unit), "document_digests": {"a": []}, "transcripts": []}
    path.write_text(json.dumps(broken), encoding="utf-8")
    assert send(tmp_path, settings, {"other.mp4": b"other"}).is_dir()
    assert recorded_transcripts({"transcripts": {"../x.txt": "a.mp4"}}) == {}


def test_a_post_with_only_a_day_has_no_time(tmp_path, settings):
    """id: ADR-2026-12-18-65v"""
    unit = send(
        tmp_path, settings, {"v.mp4": VIDEO}, origin={"published": "2026-03-01"}
    )
    sent = _sent_at(metadata_of(unit), None)
    assert (sent.stamp, sent.precision) == ("2026-03-01", "day")


def test_an_announcement_with_a_wrong_origin_or_transcript_is_refused(tmp_path):
    """id: ADR-2026-12-18-65v"""
    base = {
        "source": "reelbox",
        "title": "Reel",
        "files": [{"name": "a.mp4", "size": 1}, {"name": "a.txt", "size": 1}],
    }
    origins = (
        [],
        {"url": "file:///etc/passwd"},
        {"url": "javascript:alert(1)"},
        {"url": "https://anna:geheim@example.org/"},
        {"url": "https://[x"},
        {"author": 5},
        {"author": "a" * 201},
        {"published": "gestern"},
        {"published": "0001-01-01T00:00:00+14:00"},
    )
    bad = [{**base, "origin": origin} for origin in origins]
    for recording in ("b.mp4", "a.txt", 7):
        text = {"name": "a.txt", "size": 1, "transcriptOf": recording}
        bad.append({**base, "files": [base["files"][0], text]})
    both = [
        {"name": name, "size": 1, "transcriptOf": "a.mp4"}
        for name in ("a.de.txt", "a.en.txt")
    ]
    bad.append({**base, "files": [base["files"][0], *both]})
    for record in bad:
        response = dispatch(tmp_path, _req("POST", "/import", record))
        assert response.status == 400, record
        assert json.loads(response.body)["error"]


@pytest.fixture
def engine(monkeypatch):
    """A speech engine of this machine that hears the same words in every recording."""
    monkeypatch.setattr(audio_module, "_checks", lambda engine, settings: [])
    monkeypatch.setattr(
        AudioConverter,
        "_transcribe",
        lambda self, engine, path, settings: replace(
            ConversionResult.success("Was die Maschine hörte.\n", self.name),
            transcript=TranscriptRecord(engine="whisper.cpp"),
        ),
    )


def test_a_transcript_that_comes_after_the_engine_heard_replaces_its_words(
    tmp_path, settings, engine
):
    """The hand-over is better than what this machine heard.

    id: ADR-2026-12-18-65v
    """
    unit = send(tmp_path, settings, {"reel [x].mp4": VIDEO})
    run_extraction(settings)
    assert texts(unit) == {"reel_[x].mp4.md": "Was die Maschine hörte.\n"}
    assert read_manifest(unit)["reel_[x].mp4.md"].engine == "whisper.cpp"

    assert send(tmp_path, settings, **with_transcript()) == unit
    run_extraction(settings)

    assert texts(unit) == {"reel_[x].mp4.md": WORDS}
    row = read_manifest(unit)["reel_[x].mp4.md"]
    assert (row.extractor, row.transcribed, row.engine) == (
        "given transcript",
        True,
        "",
    )
    run_extraction(replace(settings, force=True), keep_transcripts=True)
    assert texts(unit) == {"reel_[x].mp4.md": WORDS}


def test_words_of_the_engine_that_a_person_edited_survive_a_later_transcript(
    tmp_path, settings, engine
):
    """id: ADR-0006"""
    unit = send(tmp_path, settings, {"reel [x].mp4": VIDEO})
    run_extraction(settings)
    (unit / "reel_[x].mp4.md").write_text("Von Hand.\n", encoding="utf-8")

    send(tmp_path, settings, **with_transcript())
    run_extraction(settings)

    assert texts(unit) == {"reel_[x].mp4.md": "Von Hand.\n"}
