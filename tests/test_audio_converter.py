"""The audio converter and its record: what a transcript leaves in the archive.

Feature 42, module 2. The engine is the fake one from ``tests/fixtures/speech.py``.
"""

from __future__ import annotations

import io
import json
from pathlib import Path
import threading
import wave
import zipfile

import pytest

from email_to_disk.acquire.import_url import attachment_urls, document_suffixes
from email_to_disk.acquire.process import process_new_units
from email_to_disk.archive.provenance import (
    AUDIO_SUFFIXES,
    SIDECAR_MANIFEST_NAME,
    VIDEO_SUFFIXES,
    is_audio_name,
    is_heard_name,
    SidecarRecord,
    read_manifest,
    render_manifest,
    written_sidecars,
)
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.convert import engine as engine_mod
from email_to_disk.convert.audio import AudioConverter
from email_to_disk.convert.base import ConversionResult, Converter
from email_to_disk.convert.driver import (
    mark_hand_edited,
    print_stats_summary,
    run_extraction,
)
from email_to_disk.convert.registry import ConverterRegistry, build_default_registry
from email_to_disk.convert.speech import state
from tests.fixtures import speech as fake
from email_to_disk.convert.registry import default_registry

#: The suffix set `convert` and `stats` pass: every format a registered extractor reads.
SUFFIXES = default_registry().suffixes()

UNIT = "2026-03-01_0900_Sprachnachricht_1"

NOTHING_INSTALLED = (
    "no speech model set (extraction.asr_model; see README);"
    " whisper-cli not found (brew install whisper.cpp);"
    " ffmpeg not found (brew install ffmpeg)"
)

#: What every row had before transcripts, and what every other row still has.
PLAIN_KEYS = {
    "source_file",
    "extractor",
    "used_ocr",
    "generated_at",
    "status",
    "error_message",
    "page_count",
    "sha256",
    "hand_edited",
}


@pytest.fixture
def engine(tmp_path, monkeypatch):
    installed = fake.install(tmp_path / "engine")
    monkeypatch.setattr(state, "which", installed.which)
    installed.will_say(("Ich bringe die Unterlagen morgen vorbei.", 0, 2500))
    return installed


def unit(root: Path, name: str = UNIT) -> Path:
    folder = root / "archive" / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "message_body.txt").write_text("siehe Anhang", encoding="utf-8")
    (folder / "unit_metadata.json").write_text(
        json.dumps({"kind": "mail", "subject": "Sprachnachricht"}), encoding="utf-8"
    )
    return folder


def audio(folder: Path, name: str = "note.ogg") -> Path:
    path = folder / name
    path.write_bytes(b"OggS placeholder, never decoded")
    return path


def rows(folder: Path) -> dict[str, dict]:
    return json.loads((folder / SIDECAR_MANIFEST_NAME).read_text(encoding="utf-8"))[
        "sidecars"
    ]


# ---------------------------------------------------------------------------
# A transcript and its row
# ---------------------------------------------------------------------------


def test_a_voice_note_becomes_a_sidecar_of_words_and_a_row_of_provenance(
    tmp_path, settings_for, engine, capsys
):
    """id: ADR-0006"""
    folder = unit(tmp_path)
    audio(folder)
    root = tmp_path / "archive"

    history = run_extraction(settings_for(root, **engine.settings()))

    assert (history.converted, history.failed) == (1, 0)
    assert (folder / "note.ogg.md").read_text(encoding="utf-8") == (
        "Ich bringe die Unterlagen morgen vorbei.\n"
    )
    row = read_manifest(folder)["note.ogg.md"]
    assert (row.source_file, row.extractor, row.status) == (
        "note.ogg",
        "audio",
        "converted",
    )
    assert row.transcribed is True and row.used_ocr is False
    assert (row.engine, row.engine_version) == ("whisper.cpp", "1.9.5")
    # The file's name, never its path on this machine.
    assert (row.model, row.vad_model) == ("ggml-test.bin", "")
    assert len(row.model_sha256) == 64 and len(row.engine_sha256) == 64
    assert (row.language, row.language_pinned, row.vad) == ("de", False, False)
    assert row.duration_seconds == 42.0
    assert row.decoding == (
        "beam 5, temperature 0, no fallback, max-context 0, suppress-nst, threads 4"
    )
    assert row.local is True
    assert (row.suspect, row.replaced_bytes, row.last_error) == ((), 0, "")
    out = capsys.readouterr().out
    assert (
        f" Converted (transcribed, de, 0:42): {UNIT}/note.ogg -> note.ogg.md\n" in out
    )
    assert (
        "   audio      1 converted, 0 skipped, 0 failed, 1 via transcription\n" in out
    )
    # Nothing says where the model lives.
    assert str(engine.model.parent) not in (folder / SIDECAR_MANIFEST_NAME).read_text()


def test_every_audio_and_video_suffix_is_claimed_by_the_one_converter():
    """id: ADR-0006"""
    registry = build_default_registry()
    assert AudioConverter.suffixes == AUDIO_SUFFIXES + VIDEO_SUFFIXES
    for suffix in (
        ".opus",
        ".ogg",
        ".oga",
        ".m4a",
        ".mp3",
        ".wav",
        ".aac",
        ".amr",
        ".caf",
        ".flac",
        ".mp4",
        ".mov",
    ):
        assert registry.for_suffix(suffix).name == "audio"


def test_a_video_is_heard_but_is_never_taken_for_a_voice_message():
    """A chat links a lone voice file to its line by ``is_audio_name``.

    A video there is never that file, so only the converter's own test,
    ``is_heard_name``, takes it.

    id: ADR-0006
    """
    assert is_heard_name("Videonachricht.MP4") and is_heard_name("note.ogg")
    assert not is_audio_name("Videonachricht.MP4") and is_audio_name("note.ogg")
    assert not is_heard_name("AnimatedSticker.tgs")


def test_the_sound_track_of_a_video_becomes_a_transcript(
    tmp_path, settings_for, engine
):
    """id: ADR-0006"""
    folder = unit(tmp_path)
    audio(folder, "Videonachricht.MP4")
    audio(folder, "Bildschirm.mov")

    history = run_extraction(settings_for(tmp_path / "archive", **engine.settings()))

    assert (history.converted, history.failed, history.unreadable) == (2, 0, [])
    for name in ("Videonachricht.MP4", "Bildschirm.mov"):
        assert (folder / f"{name}.md").read_text(encoding="utf-8") == (
            "Ich bringe die Unterlagen morgen vorbei.\n"
        )
        row = read_manifest(folder)[f"{name}.md"]
        assert (row.extractor, row.status, row.transcribed) == (
            "audio",
            "converted",
            True,
        )
    # Only the sound track is decoded, never the picture.
    assert all("0:a:0" in call for call in engine.calls("ffmpeg"))


def test_a_video_with_no_sound_track_is_no_text_found_with_its_own_reason(
    tmp_path, settings_for, engine
):
    """id: ADR-0006"""
    folder = unit(tmp_path)
    audio(folder, "stumm.mp4")
    engine.exits("ffmpeg", 234)
    engine.ffmpeg_complains(
        "Stream map '0:a:0' matches no streams.\n"
        "To ignore this, add a trailing '?' to the map.\n"
    )

    history = run_extraction(settings_for(tmp_path / "archive", **engine.settings()))

    assert (history.failed, history.nothing_found) == (0, 1)
    row = read_manifest(folder)["stumm.mp4.md"]
    assert row.status == "failed"
    assert row.error_message == "no sound track, so nothing to transcribe"
    heard = [c for c in engine.calls("whisper-cli") if "--version" not in c]
    assert heard == []


def test_any_other_ffmpeg_failure_still_says_it_could_not_decode(
    tmp_path, settings_for, engine
):
    """id: ADR-0006"""
    folder = unit(tmp_path)
    audio(folder, "kaputt.mp4")
    engine.exits("ffmpeg", 1)
    engine.ffmpeg_complains("moov atom not found\n")

    run_extraction(settings_for(tmp_path / "archive", **engine.settings()))

    row = read_manifest(folder)["kaputt.mp4.md"]
    assert row.error_message == "ffmpeg could not decode this file as audio"


def test_without_a_vad_model_the_run_says_so_once(
    tmp_path, settings_for, engine, capsys
):
    """id: ADR-0006"""
    folder = unit(tmp_path)
    audio(folder, "a.ogg")
    audio(folder, "b.ogg")

    run_extraction(settings_for(tmp_path / "archive", **engine.settings()))

    assert capsys.readouterr().out.count("No VAD model is set") == 1


def test_a_row_that_is_no_transcript_keeps_exactly_its_nine_keys(
    tmp_path, settings_for, engine
):
    """So no OCR or text row is ever claimed to have been computed anywhere.

    id: ADR-0006
    """
    folder = unit(tmp_path)
    audio(folder)
    (folder / "brief.txt").write_text("Sehr geehrte Frau Beispiel", encoding="utf-8")

    run_extraction(settings_for(tmp_path / "archive", **engine.settings()))

    written = rows(folder)
    assert set(written["brief.txt.md"]) == PLAIN_KEYS
    assert set(written["note.ogg.md"]) - PLAIN_KEYS == {
        "transcribed",
        "engine",
        "engine_version",
        "engine_sha256",
        "model",
        "model_sha256",
        "vad_model",
        "vad_model_sha256",
        "language",
        "language_pinned",
        "vad",
        "duration_seconds",
        "decoding",
        "suspect",
        "replaced_bytes",
        "local",
    }
    ocr = SidecarRecord(
        source_file="scan.pdf", extractor="pdf", used_ocr=True, status="converted"
    )
    assert set(
        json.loads(render_manifest({"scan.pdf.md": ocr}))["sidecars"]["scan.pdf.md"]
    ) == (PLAIN_KEYS)


def test_a_manifest_from_before_transcripts_reads_unchanged(tmp_path):
    """id: ADR-0006"""
    (tmp_path / SIDECAR_MANIFEST_NAME).write_text(
        json.dumps(
            {
                "generated_by": "email-to-disk.convert",
                "manifest_version": 1,
                "sidecars": {
                    "scan.pdf.md": {"source_file": "scan.pdf", "used_ocr": True},
                    "odd.ogg.md": {
                        "source_file": "odd.ogg",
                        "transcribed": "yes",
                        "local": "no",
                    },
                },
            }
        ),
        encoding="utf-8",
    )

    read = read_manifest(tmp_path)

    assert (
        read["scan.pdf.md"].transcribed is False and read["scan.pdf.md"].local is None
    )
    assert (
        read["scan.pdf.md"].transcribed_members == ()
        and read["scan.pdf.md"].suspect == ()
    )
    # Only a literal true counts, as for hand_edited.
    assert read["odd.ogg.md"].transcribed is False and read["odd.ogg.md"].local is None


def test_a_skip_carries_every_transcript_field(tmp_path, settings_for, engine):
    """id: ADR-0006"""
    folder = unit(tmp_path)
    audio(folder)
    root = tmp_path / "archive"
    settings = settings_for(
        root, **engine.settings(**{"extraction.asr_vad_model": str(engine.vad_model)})
    )
    engine.will_say(("Guten Morgen.", 0, 1000), ("Vielen Dank.", 1100, 1800))
    run_extraction(settings)
    first = read_manifest(folder)["note.ogg.md"]
    calls = len(engine.calls())

    # A plain second run, on a machine that has lost its engine.
    state.reset_checks()
    engine.remove("whisper-cli")
    history = run_extraction(settings_for(root))

    assert history.skipped == 1 and len(engine.calls()) == calls
    second = read_manifest(folder)["note.ogg.md"]
    assert second.status == "skipped"
    for name in (
        "transcribed",
        "engine",
        "engine_version",
        "engine_sha256",
        "model",
        "model_sha256",
        "vad_model",
        "vad_model_sha256",
        "language",
        "language_pinned",
        "vad",
        "duration_seconds",
        "decoding",
        "suspect",
        "replaced_bytes",
        "local",
        "sha256",
    ):
        assert getattr(second, name) == getattr(first, name), name
    assert second.suspect == ("Vielen Dank.",) and second.vad is True


def test_an_audio_sidecar_with_no_row_is_recorded_as_a_transcript(
    tmp_path, settings_for
):
    """An audio file's sidecar is a transcript whoever wrote it.

    id: ADR-0006
    """
    folder = unit(tmp_path)
    audio(folder)
    (folder / "note.ogg.md").write_text("Von Hand abgetippt.\n", encoding="utf-8")

    run_extraction(settings_for(tmp_path / "archive"))

    row = read_manifest(folder)["note.ogg.md"]
    assert row.status == "skipped" and row.transcribed is True
    # Who heard it is not known, and nothing is claimed about where.
    assert row.engine == "" and row.local is None


def test_a_failed_force_keeps_the_transcripts_row_and_says_why(
    tmp_path, settings_for, engine
):
    """A failed row would orphan the transcript: every reader skips failed rows.

    id: ADR-0006
    """
    folder = unit(tmp_path)
    audio(folder)
    root = tmp_path / "archive"
    run_extraction(settings_for(root, **engine.settings()))
    before = read_manifest(folder)["note.ogg.md"]
    words = (folder / "note.ogg.md").read_bytes()

    state.reset_checks()
    engine.remove("whisper-cli")
    history = run_extraction(settings_for(root, force=True, **engine.settings()))

    assert history.failed == 1
    after = read_manifest(folder)["note.ogg.md"]
    assert after.status == "converted" and after.transcribed is True
    assert after.last_error == "whisper-cli not found (brew install whisper.cpp)"
    assert (after.engine, after.model_sha256, after.sha256, after.generated_at) == (
        before.engine,
        before.model_sha256,
        before.sha256,
        before.generated_at,
    )
    assert (folder / "note.ogg.md").read_bytes() == words
    assert "note.ogg.md" in written_sidecars(folder)
    assert rows(folder)["note.ogg.md"]["last_error"] == after.last_error

    # The reason goes once the engine is back.
    fake.install(tmp_path / "engine")
    run_extraction(settings_for(root, force=True, **engine.settings()))
    assert read_manifest(folder)["note.ogg.md"].last_error == ""
    assert "last_error" not in rows(folder)["note.ogg.md"]


def test_a_failure_with_no_sidecar_on_disk_is_still_a_failed_row(
    tmp_path, settings_for
):
    """id: ADR-0006"""
    folder = unit(tmp_path)
    audio(folder)

    run_extraction(settings_for(tmp_path / "archive"))

    row = read_manifest(folder)["note.ogg.md"]
    assert row.status == "failed" and row.error_message == NOTHING_INSTALLED
    assert row.transcribed is False and written_sidecars(folder) == {}
    assert set(rows(folder)["note.ogg.md"]) == PLAIN_KEYS


def test_marking_a_typed_transcript_marks_it_a_transcript(
    tmp_path, settings_for, capsys
):
    """id: ADR-0006"""
    folder = unit(tmp_path)
    audio(folder)
    typed = folder / "note.ogg.md"
    typed.write_text("Von Hand abgetippt.\n", encoding="utf-8")
    (folder / "brief.txt").write_text("Brief", encoding="utf-8")
    (folder / "brief.txt.md").write_text("Brief, korrigiert", encoding="utf-8")
    settings = settings_for(tmp_path / "archive")

    mark_hand_edited(settings, [str(typed), str(folder / "brief.txt.md")])

    marked = read_manifest(folder)
    assert marked["note.ogg.md"].hand_edited and marked["note.ogg.md"].transcribed
    assert marked["brief.txt.md"].hand_edited and not marked["brief.txt.md"].transcribed


def test_stats_counts_transcripts_from_the_archive(
    tmp_path, settings_for, engine, capsys
):
    """id: ADR-0006"""
    folder = unit(tmp_path)
    audio(folder)
    root = tmp_path / "archive"
    run_extraction(settings_for(root, **engine.settings()))
    capsys.readouterr()

    history = ArchiveStorage(root, zone=None).load_history(SUFFIXES)
    print_stats_summary(history)

    assert history.counts_by_extractor()["audio"]["transcribed"] == 1
    assert "1 via transcription" in capsys.readouterr().out


# ---------------------------------------------------------------------------
# Console: waiting, and the notice about another engine
# ---------------------------------------------------------------------------


def test_a_file_waiting_for_the_transcriber_says_so(
    tmp_path, settings_for, engine, capsys
):
    """id: ADR-0006"""
    folder = unit(tmp_path)
    note = audio(folder)
    settings = settings_for(tmp_path / "archive", **engine.settings())
    results: list[ConversionResult] = []

    state.ENGINE_LOCK.acquire()
    try:
        worker = threading.Thread(
            target=lambda: results.append(AudioConverter().to_markdown(note, settings))
        )
        worker.start()
        worker.join(timeout=0.5)
        assert worker.is_alive()  # one transcription at a time
        assert engine.calls() == []
    finally:
        state.ENGINE_LOCK.release()
    worker.join(timeout=30)

    assert results and results[0].ok
    assert (
        f"⏳ Waiting for the transcriber: {UNIT}/note.ogg\n" in capsys.readouterr().out
    )


def test_transcripts_of_another_engine_or_model_are_named_once(
    tmp_path, settings_for, engine, capsys
):
    """id: ADR-0006"""
    folder = unit(tmp_path)
    audio(folder, "a.ogg")
    audio(folder, "b.m4a")
    (folder / "post.zip").write_bytes(zipped([("anhang/c.ogg", b"OggS")]))
    root = tmp_path / "archive"
    run_extraction(settings_for(root, **engine.settings()))
    capsys.readouterr()

    # The same engine and model: nothing to say.
    run_extraction(settings_for(root, **engine.settings()))
    assert "another engine or model" not in capsys.readouterr().out

    other = engine.model.with_name("ggml-other.bin")
    other.write_bytes(b"another model")
    run_extraction(settings_for(root, **{"extraction.asr_model": str(other)}))

    out = capsys.readouterr().out
    assert out.count("another engine or model") == 1
    assert (
        "ℹ️ 3 transcripts were made with another engine or model;"
        " convert --force --only m4a,ogg,zip re-transcribes them.\n"
    ) in out
    # It never re-transcribes on its own.
    assert read_manifest(folder)["a.ogg.md"].model == "ggml-test.bin"


def test_with_no_model_set_old_transcripts_are_not_called_stale(
    tmp_path, settings_for, engine, capsys
):
    """id: ADR-0006"""
    folder = unit(tmp_path)
    audio(folder)
    root = tmp_path / "archive"
    run_extraction(settings_for(root, **engine.settings()))
    capsys.readouterr()

    run_extraction(settings_for(root))

    assert "another engine or model" not in capsys.readouterr().out


# ---------------------------------------------------------------------------
# Inside a ZIP
# ---------------------------------------------------------------------------


def zipped(members) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in members:
            archive.writestr(name, data)
    return buffer.getvalue()


def test_a_zips_audio_member_is_transcribed_and_recorded_in_the_zips_row(
    tmp_path, settings_for, engine, capsys
):
    """id: ADR-0006"""
    folder = unit(tmp_path)
    (folder / "post.zip").write_bytes(
        zipped([("anhang/gruss.ogg", b"OggS"), ("anhang/liste.txt", "Brot, Milch")])
    )

    run_extraction(settings_for(tmp_path / "archive", **engine.settings()))

    text = (folder / "post.zip.md").read_text(encoding="utf-8")
    assert "## anhang/gruss.ogg\n\nIch bringe die Unterlagen morgen vorbei." in text
    row = read_manifest(folder)["post.zip.md"]
    # One sidecar and one row for the archive: the row is not itself a transcript.
    assert row.transcribed is False and row.engine == ""
    (member,) = row.transcribed_members
    assert (member.member, member.engine, member.model) == (
        "anhang/gruss.ogg",
        "whisper.cpp",
        "ggml-test.bin",
    )
    assert member.local is True and member.duration_seconds == 42.0
    written = rows(folder)["post.zip.md"]
    assert set(written) == PLAIN_KEYS | {"transcribed_members"}
    out = capsys.readouterr().out
    assert "Converted (transcribed 1 of 2 files)" in out
    assert (
        "   zip        1 converted, 0 skipped, 0 failed, 1 via transcription\n" in out
    )
    # A skip carries the members.
    run_extraction(settings_for(tmp_path / "archive", **engine.settings()))
    assert read_manifest(folder)["post.zip.md"].transcribed_members == (member,)


def test_a_zips_sidecar_does_not_depend_on_what_was_converted_before_it(
    tmp_path, settings_for
):
    """A member's reason is written into the ZIP's sidecar, so it must not vary
    with whether another audio file already used up the run's full message.

    id: ADR-0006
    """
    members = [("gruss.ogg", b"OggS"), ("liste.txt", "Brot, Milch")]
    first = unit(tmp_path, "2026-03-01_0900_A_1")
    audio(first, "a.ogg")
    (first / "post.zip").write_bytes(zipped(members))
    root = tmp_path / "archive"
    # The audio file is reached first and gets the run's one full message.
    run_extraction(settings_for(root))
    after_audio = (first / "post.zip.md").read_bytes()

    # The ZIP alone, so its member is the run's first failure.
    run_extraction(settings_for(root, force=True), only=("zip",))
    alone = (first / "post.zip.md").read_bytes()

    assert after_audio == alone
    assert f"- gruss.ogg: {NOTHING_INSTALLED}".encode() in alone


# ---------------------------------------------------------------------------
# What changes elsewhere because audio is now readable
# ---------------------------------------------------------------------------


def test_import_url_does_not_fetch_audio_linked_from_a_page():
    """id: ADR-0006"""
    page = (
        '<a href="https://example.com/files/antrag.pdf">Antrag</a>'
        '<a href="https://example.com/files/ansage.ogg">Ansage</a>'
        '<a href="https://example.com/files/podcast.mp3">Podcast</a>'
    )

    urls = attachment_urls(
        page, "https://example.com/seite", suffixes=document_suffixes()
    )

    assert urls == ["https://example.com/files/antrag.pdf"]
    assert not set(AUDIO_SUFFIXES + VIDEO_SUFFIXES) & document_suffixes()


def test_process_says_what_it_transcribed(
    tmp_path, settings_for, engine, monkeypatch, capsys
):
    """id: ADR-0006"""
    folder = unit(tmp_path)
    audio(folder)
    monkeypatch.setattr(
        "email_to_disk.acquire.process.process_mailbox_timeline", lambda *a, **k: None
    )

    process_new_units(settings_for(tmp_path / "archive", **engine.settings()), [folder])

    assert (
        "Transcribed 1 audio file of these units, on this machine.\n"
        in capsys.readouterr().out
    )


def test_process_says_what_it_could_not_transcribe(
    tmp_path, settings_for, monkeypatch, capsys
):
    """id: ADR-0006"""
    folder = unit(tmp_path)
    audio(folder)
    monkeypatch.setattr(
        "email_to_disk.acquire.process.process_mailbox_timeline", lambda *a, **k: None
    )

    process_new_units(settings_for(tmp_path / "archive"), [folder])

    out = capsys.readouterr().out
    assert f"🔇 1 audio file not transcribed: {NOTHING_INSTALLED}." in out
    assert "Transcribed" not in out


def redo(root: Path, settings, **payload) -> dict:
    from email_to_disk.serve.http import ServeRequest, dispatch

    response = dispatch(
        root,
        ServeRequest(
            "POST",
            "/api/reanalyze/convert",
            json.dumps({"path": UNIT, **payload}).encode("utf-8"),
            {"Host": "127.0.0.1:8765"},
            "127.0.0.1",
            8765,
        ),
        settings=settings,
    )
    assert response.status == 200, response.body
    return json.loads(response.body)


def test_the_workshops_redo_keeps_a_transcript_unless_asked(
    tmp_path, settings_for, engine
):
    """Redo converts inside one request, under the one write lock.

    id: ADR-0006
    """
    folder = unit(tmp_path)
    audio(folder)
    (folder / "brief.txt").write_text("Brief", encoding="utf-8")
    root = tmp_path / "archive"
    settings = settings_for(root, **engine.settings())
    run_extraction(settings)
    heard = len(engine.calls("ffmpeg"))
    engine.will_say(("Jetzt anders gehört.", 0, 1500))

    body = redo(root, settings)

    assert body["kept_transcripts"] == 1
    assert body["message"] == (
        'Kept 1 transcript; tick "Re-transcribe audio" to have it made again.'
    )
    assert len(engine.calls("ffmpeg")) == heard
    assert "morgen vorbei" in (folder / "note.ogg.md").read_text(encoding="utf-8")
    assert read_manifest(folder)["note.ogg.md"].engine == "whisper.cpp"

    body = redo(root, settings, retranscribe=True)

    assert body["kept_transcripts"] == 0 and body["message"] == ""
    assert len(engine.calls("ffmpeg")) == heard + 1
    assert (folder / "note.ogg.md").read_text(
        encoding="utf-8"
    ) == "Jetzt anders gehört.\n"


def test_redo_still_transcribes_a_voice_note_that_has_no_transcript(
    tmp_path, settings_for, engine
):
    """id: ADR-0006"""
    folder = unit(tmp_path)
    audio(folder)
    root = tmp_path / "archive"

    body = redo(root, settings_for(root, **engine.settings()))

    assert body["kept_transcripts"] == 0
    assert (folder / "note.ogg.md").is_file()


# ---------------------------------------------------------------------------
# Never MarkItDown for audio
# ---------------------------------------------------------------------------


def test_the_shared_markitdown_engine_holds_no_audio_converter():
    """Its audio path calls a web service once one optional package is installed.

    id: ADR-0006
    """
    from markitdown import MarkItDown

    stock = MarkItDown()
    # The private list the guard edits. If an upgrade renames it, this fails
    # rather than the guard going quiet.
    registrations = getattr(stock, "_converters")
    names = [type(entry.converter).__name__ for entry in registrations]
    assert len(names) > 5 and "AudioConverter" in names

    engine_mod.reset_markitdown_engine()
    ours = [
        type(entry.converter).__name__
        for entry in engine_mod.markitdown_engine()._converters
    ]

    assert "AudioConverter" not in ours
    assert len(ours) == len(names) - names.count("AudioConverter")
    engine_mod.reset_markitdown_engine()


def test_audio_bytes_under_another_name_never_reach_markitdowns_audio_converter(
    tmp_path, monkeypatch
):
    """MarkItDown dispatches by content too: WAV bytes named .pdf are audio to it.

    id: ADR-0006
    """
    from markitdown.converters import AudioConverter as TheirAudio

    reached: list[str] = []
    monkeypatch.setattr(
        TheirAudio,
        "convert",
        lambda self, *a, **k: reached.append("convert"),
        raising=True,
    )
    disguised = tmp_path / "note.pdf"
    with wave.open(str(disguised), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(16000)
        out.writeframes(b"\x00\x00" * 16000)
    engine_mod.reset_markitdown_engine()

    try:
        engine_mod.markitdown_engine().convert(str(disguised))
    except Exception:
        pass  # unreadable as a PDF, which is the right outcome

    assert reached == []
    engine_mod.reset_markitdown_engine()

    # The control: without the guard the same bytes do reach it, so the
    # assertion above is the guard's doing and not an accident of dispatch.
    from markitdown import MarkItDown

    try:
        MarkItDown().convert(str(disguised))
    except Exception:
        pass
    assert reached == ["convert"]


def test_the_guard_refuses_a_markitdown_it_cannot_inspect():
    """id: ADR-0006"""

    class Opaque:
        pass

    with pytest.raises(RuntimeError, match="audio converter cannot be removed"):
        engine_mod._without_audio(Opaque())


# ---------------------------------------------------------------------------
# The converter contract
# ---------------------------------------------------------------------------


def test_the_converter_never_raises(tmp_path, settings_for, engine, monkeypatch):
    """id: ADR-0006"""
    folder = unit(tmp_path)
    note = audio(folder)

    def broken(argv):
        raise OSError("exec format error")

    monkeypatch.setattr(state, "runner", broken)

    result = AudioConverter().to_markdown(
        note, settings_for(tmp_path / "archive", **engine.settings())
    )

    assert not result.ok and result.error_message == "transcription failed (OSError)"
    # The lock is free again for the next file.
    assert state.ENGINE_LOCK.acquire(blocking=False)
    state.ENGINE_LOCK.release()


def test_a_registry_without_audio_still_counts_it_unreadable(tmp_path, settings_for):
    """The count follows the registry, as for every format.

    id: ADR-0006
    """

    class Text(Converter):
        name = "text"
        suffixes = (".txt",)

        def to_markdown(self, path, settings):
            return ConversionResult.success(path.read_text(encoding="utf-8"), self.name)

    folder = unit(tmp_path)
    audio(folder)
    registry = ConverterRegistry()
    registry.register(Text())

    history = run_extraction(settings_for(tmp_path / "archive"), registry=registry)

    assert history.unreadable == [f"{UNIT}/note.ogg"]


# ---------------------------------------------------------------------------
# Review of wave 125
# ---------------------------------------------------------------------------


def test_redo_keeps_a_zip_whose_members_were_transcribed(
    tmp_path, settings_for, engine
):
    """A ZIP's voice notes take as long as any other; Redo must not hear them again.

    id: ADR-0006
    """
    folder = unit(tmp_path)
    (folder / "post.zip").write_bytes(
        zipped([("gruss.ogg", b"OggS"), ("liste.txt", "Brot, Milch")])
    )
    (folder / "nur-text.zip").write_bytes(zipped([("liste.txt", "Brot")]))
    root = tmp_path / "archive"
    settings = settings_for(root, **engine.settings())
    run_extraction(settings)
    heard = len(engine.calls("ffmpeg"))

    body = redo(root, settings)

    assert len(engine.calls("ffmpeg")) == heard
    assert body["kept_transcripts"] == 1
    assert len(read_manifest(folder)["post.zip.md"].transcribed_members) == 1

    redo(root, settings, retranscribe=True)

    assert len(engine.calls("ffmpeg")) == heard + 1


@pytest.mark.parametrize("model", ["~no-such-user-here/ggml.bin", "bad\x00name.bin"])
def test_a_model_path_that_cannot_be_resolved_is_a_reason_not_a_crash(
    tmp_path, settings_for, engine, model, capsys
):
    """id: ADR-0006"""
    folder = unit(tmp_path)
    audio(folder)
    root = tmp_path / "archive"
    run_extraction(settings_for(root, **engine.settings()))
    capsys.readouterr()

    # The skip compares the old row with this run's model; --force asks the converter.
    run_extraction(settings_for(root, **{"extraction.asr_model": model}))
    result = AudioConverter().to_markdown(
        audio(folder), settings_for(root, **{"extraction.asr_model": model})
    )

    assert result.error_message.startswith(
        "no speech model set (extraction.asr_model; see README)"
    )


def test_the_notice_does_not_promise_a_retry_that_never_comes(
    tmp_path, settings_for, engine, monkeypatch, capsys
):
    """--retry-failed passes over every file that has a sidecar: a kept transcript, a ZIP.

    id: ADR-0006
    """
    folder = unit(tmp_path)
    audio(folder)
    root = tmp_path / "archive"
    run_extraction(settings_for(root, **engine.settings()))
    monkeypatch.setattr(state, "which", lambda name: None)
    capsys.readouterr()

    run_extraction(settings_for(root, force=True))

    out = capsys.readouterr().out
    assert (
        f"🔇 1 audio file not transcribed: {NOTHING_INSTALLED}. Once that is fixed,"
        " convert --retry-failed transcribes a file that has no sidecar yet;"
        " one inside a ZIP needs convert --force --only zip, and one whose"
        " earlier transcript was kept needs convert --force --only SUFFIX.\n"
    ) in out


def test_a_skipped_transcript_is_not_counted_as_transcribed_by_this_run(
    tmp_path, settings_for, engine, capsys
):
    """As with OCR: the run's line counts what the run did, `stats` what the archive holds.

    id: ADR-0006
    """
    folder = unit(tmp_path)
    audio(folder)
    root = tmp_path / "archive"
    run_extraction(settings_for(root, **engine.settings()))
    capsys.readouterr()

    history = run_extraction(settings_for(root, **engine.settings()))

    assert "   audio      0 converted, 1 skipped, 0 failed\n" in capsys.readouterr().out
    assert history.counts_by_extractor()["audio"]["transcribed"] == 0
    stored = ArchiveStorage(root, zone=None).load_history(SUFFIXES)
    assert stored.counts_by_extractor()["audio"]["transcribed"] == 1


# ---------------------------------------------------------------------------
# Second review of wave 125
# ---------------------------------------------------------------------------


def test_a_forced_zip_that_can_no_longer_be_heard_keeps_its_transcript(
    tmp_path, settings_for, engine, capsys
):
    """One readable member made the ZIP a success, and the success overwrote the words.

    id: ADR-0006
    """
    folder = unit(tmp_path)
    (folder / "post.zip").write_bytes(
        zipped([("gruss.ogg", b"OggS"), ("liste.txt", "Brot, Milch")])
    )
    root = tmp_path / "archive"
    settings = settings_for(root, **engine.settings())
    run_extraction(settings)
    before = (folder / "post.zip.md").read_bytes()
    members = read_manifest(folder)["post.zip.md"].transcribed_members
    engine.remove("whisper-cli")
    capsys.readouterr()

    history = run_extraction(settings_for(root, force=True, **engine.settings()))

    assert (folder / "post.zip.md").read_bytes() == before
    row = read_manifest(folder)["post.zip.md"]
    assert row.status == "converted" and row.transcribed_members == members
    assert row.last_error == (
        "1 audio file inside could not be transcribed again; the earlier transcript is kept"
    )
    assert history.failed == 1
    assert "whisper-cli not found" in capsys.readouterr().out
    # And so the next Redo still knows there is a transcript to keep.
    heard = len(engine.calls("ffmpeg"))
    body = redo(root, settings)
    assert body["kept_transcripts"] == 1 and len(engine.calls("ffmpeg")) == heard


def test_a_voice_note_is_not_taken_for_converted_by_another_files_legacy_sidecar(
    tmp_path, settings_for, engine
):
    """`memo.md` is the old name of memo.txt's sidecar; audio never had an old name.

    id: ADR-0006
    """
    folder = unit(tmp_path)
    (folder / "memo.txt").write_text("Notiz", encoding="utf-8")
    (folder / "memo.md").write_text("Notiz\n", encoding="utf-8")
    audio(folder, "memo.ogg")
    root = tmp_path / "archive"
    settings = settings_for(root, **engine.settings())

    run_extraction(settings)

    assert "morgen vorbei" in (folder / "memo.ogg.md").read_text(encoding="utf-8")
    assert (folder / "memo.md").read_text(encoding="utf-8") == "Notiz\n"
    assert read_manifest(folder)["memo.ogg.md"].transcribed is True
    legacy = read_manifest(folder).get("memo.md")
    assert legacy is None or legacy.transcribed is False
    # memo.md is still memo.txt's only text: the transcript beside it must not
    # make it look like a superseded sidecar of memo.ogg.
    documents = ArchiveStorage(root, zone=None).load_unit(folder).documents
    assert "memo.md" in documents and "memo.ogg.md" in documents
    assert redo(root, settings)["kept_transcripts"] == 1


def test_redo_says_when_the_requested_re_transcription_failed(
    tmp_path, settings_for, engine
):
    """id: ADR-0006"""
    folder = unit(tmp_path)
    audio(folder)
    root = tmp_path / "archive"
    settings = settings_for(root, **engine.settings())
    run_extraction(settings)
    engine.remove("whisper-cli")

    body = redo(root, settings, retranscribe=True)

    assert body["failed"] == 1
    assert body["message"] == (
        "Could not convert note.ogg: whisper-cli not found (brew install whisper.cpp)."
        " What was there before is unchanged."
    )
    assert "morgen vorbei" in (folder / "note.ogg.md").read_text(encoding="utf-8")


def test_redo_says_when_it_found_no_speech(tmp_path, settings_for, engine):
    """id: ADR-0006"""
    folder = unit(tmp_path)
    audio(folder, "stumm.mp4")
    engine.exits("ffmpeg", 234)
    engine.ffmpeg_complains("Stream map '0:a:0' matches no streams.\n")
    root = tmp_path / "archive"
    settings = settings_for(root, **engine.settings())

    body = redo(root, settings, retranscribe=True)

    assert body["failed"] == 0
    assert body["message"] == (
        "No text found in stumm.mp4: no sound track, so nothing to transcribe."
    )


def test_an_unknown_engine_stops_process_before_anything_is_summarized(
    tmp_path, settings_for, monkeypatch, capsys
):
    """id: ADR-0006"""
    folder = unit(tmp_path)
    (folder / "brief.txt").write_text("Brief", encoding="utf-8")
    summarized: list[int] = []
    monkeypatch.setattr(
        "email_to_disk.acquire.process.process_mailbox_timeline",
        lambda *a, **k: summarized.append(1),
    )
    settings = settings_for(tmp_path / "archive", **{"extraction.asr_engine": "nope"})

    import argparse

    from email_to_disk import cli
    from email_to_disk.convert.speech import UnknownEngine

    # The workshop calls this inside a request, so it raises; the CLI exits.
    with pytest.raises(UnknownEngine):
        process_new_units(settings, [folder])
    with pytest.raises(SystemExit) as stopped:
        cli.run_process_imported(settings, argparse.Namespace(process=True), [folder])

    assert stopped.value.code == 1 and summarized == []
    assert "Unknown speech engine 'nope'" in capsys.readouterr().out


def test_redo_refuses_an_unknown_engine(tmp_path, settings_for):
    """id: ADR-0006"""
    from email_to_disk.serve.http import ServeRequest, dispatch

    unit(tmp_path)
    root = tmp_path / "archive"
    response = dispatch(
        root,
        ServeRequest(
            "POST",
            "/api/reanalyze/convert",
            json.dumps({"path": UNIT}).encode("utf-8"),
            {"Host": "127.0.0.1:8765"},
            "127.0.0.1",
            8765,
        ),
        settings=settings_for(root, **{"extraction.asr_engine": "nope"}),
    )

    assert response.status == 400
    assert "Unknown speech engine 'nope'" in json.loads(response.body)["error"]


def test_process_counts_the_recordings_inside_a_zip(
    tmp_path, settings_for, engine, monkeypatch, capsys
):
    """id: ADR-0006"""
    folder = unit(tmp_path)
    (folder / "stimmen.zip").write_bytes(
        zipped([("a.ogg", b"OggS"), ("b.ogg", b"OggS")])
    )
    audio(folder)
    monkeypatch.setattr(
        "email_to_disk.acquire.process.process_mailbox_timeline", lambda *a, **k: None
    )

    process_new_units(settings_for(tmp_path / "archive", **engine.settings()), [folder])

    assert (
        "Transcribed 3 audio files of these units, on this machine.\n"
        in capsys.readouterr().out
    )


def test_the_stored_engine_version_is_the_number_never_the_line_with_a_build_path(
    tmp_path, settings_for
):
    """id: ADR-0006"""
    import subprocess

    from email_to_disk.convert.speech.whisper_cpp import WhisperCpp

    def run_with(out: bytes, code: int = 0):
        return lambda argv: subprocess.CompletedProcess(argv, code, out, b"")

    line = b"whisper.cpp version: 1.7.5 (built from /opt/builds/alice-private/whisper.cpp)\n"
    settings = settings_for(tmp_path / "archive")
    state.reset_checks()
    original = state.which
    state.which = lambda name: "/opt/x/whisper-cli" if name == "whisper-cli" else None
    try:
        record = WhisperCpp().provenance(settings, run_with(line))
        assert record.engine_version == "1.7.5"
        for out, code in (
            (b"version ~/secret/whisper\n", 0),
            (b"no such flag\n", 0),
            (line, 1),
        ):
            state.reset_checks()
            assert (
                WhisperCpp().provenance(settings, run_with(out, code)).engine_version
                == "unknown"
            )
    finally:
        state.which = original
        state.reset_checks()
