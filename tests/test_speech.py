"""The engine boundary: ffmpeg, whisper.cpp, the phrase lists, and the run's checks.

Feature 42, module 1. Every subprocess here is one of the fake programs in
``tests/fixtures/speech.py``; the real engine runs only in the opt-in ``asr``
test at the bottom.
"""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import wave

import pytest

from email_to_disk.convert import speech
from email_to_disk.convert.audio import ONLY_PHANTOMS, AudioConverter
from email_to_disk.convert.driver import run_extraction
from email_to_disk.convert.speech import base as speech_base
from email_to_disk.convert.speech import decode, phantoms, state, whisper_cpp
from email_to_disk.convert.speech.base import (
    NO_MODEL,
    NOT_A_URL,
    Segment,
    SpeechError,
    Transcriber,
    transcript_text,
)
from email_to_disk.settings import PipelineSettings
from tests.fixtures import speech as fake

UNIT = "2026-03-01_0900_Sprachnachricht_1"


@pytest.fixture
def engine(tmp_path, monkeypatch):
    installed = fake.install(tmp_path / "engine")
    monkeypatch.setattr(state, "which", installed.which)
    return installed


def voice_note(root: Path, name: str = "note.ogg") -> Path:
    folder = root / UNIT
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "message_body.txt").write_text("siehe Sprachnachricht", encoding="utf-8")
    (folder / "unit_metadata.json").write_text(
        json.dumps({"kind": "mail", "subject": "Sprachnachricht"}), encoding="utf-8"
    )
    path = folder / name
    path.write_bytes(b"OggS placeholder, never decoded")
    return path


def flag(argv: list[str], name: str) -> str:
    return argv[argv.index(name) + 1]


# ---------------------------------------------------------------------------
# The two commands
# ---------------------------------------------------------------------------


def test_ffmpeg_may_open_files_only_and_stops_at_the_cap(
    tmp_path, settings_for, engine
):
    """id: ADR-0006"""
    note = voice_note(tmp_path)
    engine.will_say(("Guten Morgen.", 0, 1500))
    settings = settings_for(
        tmp_path, **engine.settings(**{"extraction.asr_max_minutes": 5})
    )

    assert AudioConverter().to_markdown(note, settings).ok

    (argv,) = engine.calls("ffmpeg")
    # Before the input, or it would not apply to it.
    assert argv.index("-protocol_whitelist") < argv.index("-i")
    assert flag(argv, "-protocol_whitelist") == "file"
    assert flag(argv, "-i") == f"file:{note.resolve()}"
    assert flag(argv, "-t") == "301"
    assert "-nostdin" in argv
    assert flag(argv, "-map") == "0:a:0"
    assert (flag(argv, "-ar"), flag(argv, "-ac"), flag(argv, "-c:a")) == (
        "16000",
        "1",
        "pcm_s16le",
    )


def test_whisper_is_started_with_every_decoding_knob_pinned(
    tmp_path, settings_for, engine
):
    """id: ADR-0006"""
    note = voice_note(tmp_path)
    engine.will_say(("Guten Morgen.", 0, 1500))

    AudioConverter().to_markdown(note, settings_for(tmp_path, **engine.settings()))

    (argv,) = [call for call in engine.calls("whisper-cli") if "--version" not in call]
    assert flag(argv, "-m") == str(engine.model)
    # Always passed: the CLI's own default is English.
    assert flag(argv, "-l") == "auto"
    assert flag(argv, "-of").endswith("/out") and "-oj" in argv
    assert Path(flag(argv, "-f")).name == "in.wav"
    assert (
        flag(argv, "-tp"),
        flag(argv, "-bs"),
        flag(argv, "-mc"),
        flag(argv, "-t"),
    ) == (
        "0",
        "5",
        "0",
        "4",
    )
    assert {"-nf", "-sns", "-np"} <= set(argv)
    assert "--vad" not in argv
    # Translating is never asked for.
    assert "-tr" not in argv and "--translate" not in argv


def test_a_pinned_language_and_a_vad_model_reach_the_command(
    tmp_path, settings_for, engine
):
    """id: ADR-0006"""
    note = voice_note(tmp_path)
    engine.will_say(("Guten Morgen.", 0, 1500), language="en")
    settings = settings_for(
        tmp_path,
        **engine.settings(
            **{
                "extraction.asr_lang": "de",
                "extraction.asr_vad_model": str(engine.vad_model),
                "extraction.asr_threads": 2,
            }
        ),
    )

    result = AudioConverter().to_markdown(note, settings)

    (argv,) = [call for call in engine.calls("whisper-cli") if "--version" not in call]
    assert flag(argv, "-l") == "de"
    assert flag(argv, "-vm") == str(engine.vad_model) and "--vad" in argv
    assert flag(argv, "-t") == "2"
    record = result.transcript
    assert (record.language, record.language_pinned, record.vad) == ("de", True, True)
    assert record.vad_model == "ggml-silero-test.bin"
    assert record.decoding.endswith("threads 2")


def test_the_wav_never_lands_in_the_archive(tmp_path, settings_for, engine):
    """id: ADR-0006"""
    note = voice_note(tmp_path)
    engine.will_say(("Guten Morgen.", 0, 1500))

    AudioConverter().to_markdown(note, settings_for(tmp_path, **engine.settings()))

    (argv,) = engine.calls("ffmpeg")
    wav = Path(argv[-1])
    assert wav.parent.name.startswith("email-to-disk-asr-")
    assert tmp_path.resolve() not in wav.resolve().parents
    assert not wav.exists() and not wav.parent.exists()
    assert sorted(p.name for p in note.parent.iterdir()) == [
        "message_body.txt",
        "note.ogg",
        "unit_metadata.json",
    ]


# ---------------------------------------------------------------------------
# Reading what came back
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("code", [1, 2, 3, 4, 10, 11])
def test_every_non_zero_exit_is_a_failure(tmp_path, settings_for, engine, code):
    """id: ADR-0006"""
    note = voice_note(tmp_path)
    # Even with a transcript on disk: the exit code is believed first.
    engine.will_say(("Guten Morgen.", 0, 1500))
    engine.exits("whisper", code)

    result = AudioConverter().to_markdown(
        note, settings_for(tmp_path, **engine.settings())
    )

    assert not result.ok
    assert result.error_message == f"whisper-cli failed (exit {code})"


@pytest.mark.parametrize(
    "raw", [None, b"not json", b'{"result": {}}', b'{"transcription": 7}']
)
def test_exit_zero_without_a_transcription_is_a_failure(
    tmp_path, settings_for, engine, raw
):
    """An unknown argument and an unknown language both exit 0.

    id: ADR-0006
    """
    note = voice_note(tmp_path)
    engine.will_write(raw)

    result = AudioConverter().to_markdown(
        note, settings_for(tmp_path, **engine.settings())
    )

    assert not result.ok
    assert result.error_message == "whisper-cli wrote no transcript"


def test_invalid_utf8_is_replaced_and_counted(tmp_path):
    """id: ADR-0006"""
    out = tmp_path / "out.json"
    # A multi-byte character cut in half, and a raw newline inside a string:
    # the CLI escapes only the quote and the backslash.
    out.write_bytes(
        b'{"result": {"language": "de"}, "transcription": ['
        b'{"offsets": {"from": 0, "to": 900}, "text": " Stra\xc3"},'
        b'{"offsets": {"from": 900, "to": 1800}, "text": " zwei\nZeilen"}]}'
    )

    heard = whisper_cpp.read_result(out)

    assert [segment.text for segment in heard.segments] == ["Stra�", "zwei\nZeilen"]
    assert heard.replaced_bytes == 1
    assert heard.language == "de"
    assert (heard.segments[1].start_ms, heard.segments[1].end_ms) == (900, 1800)


def test_an_empty_transcription_has_no_language(tmp_path):
    """With VAD and no speech, detection never ran and the file still says "en".

    id: ADR-0006
    """
    out = tmp_path / "out.json"
    out.write_bytes(fake.said(language="en"))

    heard = whisper_cpp.read_result(out)

    assert heard.segments == () and heard.language == ""


def test_nothing_heard_is_a_failure_not_an_empty_sidecar(
    tmp_path, settings_for, engine
):
    """id: ADR-0006"""
    note = voice_note(tmp_path)
    engine.will_say()

    result = AudioConverter().to_markdown(
        note, settings_for(tmp_path, **engine.settings())
    )

    assert not result.ok and result.error_message == "no speech detected"


def test_a_recording_past_the_cap_is_refused(tmp_path, settings_for, engine):
    """id: ADR-0006"""
    note = voice_note(tmp_path)
    engine.will_say(("Guten Morgen.", 0, 1500))
    engine.audio_lasts(61.0)
    settings = settings_for(
        tmp_path, **engine.settings(**{"extraction.asr_max_minutes": 1})
    )

    result = AudioConverter().to_markdown(note, settings)

    assert result.error_message == (
        "longer than extraction.asr_max_minutes (1 min); raise it to transcribe"
    )
    # Refused before the engine saw it.
    assert [
        call for call in engine.calls("whisper-cli") if "--version" not in call
    ] == []


def test_a_file_ffmpeg_cannot_read_is_a_fixed_reason(tmp_path, settings_for, engine):
    """id: ADR-0006"""
    note = voice_note(tmp_path)
    engine.exits("ffmpeg", 1)

    result = AudioConverter().to_markdown(
        note, settings_for(tmp_path, **engine.settings())
    )

    assert result.error_message == "ffmpeg could not decode this file as audio"


def test_a_header_only_wav_holds_nothing(tmp_path):
    """id: ADR-0006"""
    wav = tmp_path / "in.wav"
    wav.write_bytes(b"RIFF")
    with pytest.raises(SpeechError, match="could not decode"):
        decode.wav_seconds(wav)


# ---------------------------------------------------------------------------
# The sidecar's text
# ---------------------------------------------------------------------------


def test_the_text_is_words_in_paragraphs_and_nothing_else():
    """id: ADR-0006"""
    segments = (
        Segment("  Guten  Morgen. ", 0, 1500),
        Segment("Ich komme später.", 1600, 3000),
        # Two seconds of silence start a new paragraph.
        Segment("Bis dann.", 5000, 6000),
        Segment("   ", 6000, 6100),
    )

    assert transcript_text(segments) == (
        "Guten Morgen. Ich komme später.\n\nBis dann.\n"
    )


def test_a_gap_just_under_two_seconds_is_one_paragraph():
    """id: ADR-0006"""
    assert (
        transcript_text((Segment("Eins.", 0, 1000), Segment("Zwei.", 2999, 4000)))
        == "Eins. Zwei.\n"
    )
    assert transcript_text(()) == ""


def test_the_text_is_nfc(tmp_path):
    """id: ADR-0006"""
    decomposed = "Müller ruft an."
    assert transcript_text((Segment(decomposed, 0, 1000),)) == "Müller ruft an.\n"


# ---------------------------------------------------------------------------
# Phrases Whisper produces on silence
# ---------------------------------------------------------------------------


def test_the_lists_are_typed_one_credit_per_entry():
    """The published arrays miss commas, which joins neighbours silently.

    id: ADR-0006
    """
    assert len(phantoms.CERTAIN) == 8
    assert len(phantoms.SUSPECT) == 6
    for entry in phantoms.CERTAIN + phantoms.SUSPECT:
        words = phantoms.normalised(entry)
        assert sum(word.startswith("untertitel") for word in words) <= 1, entry
        assert words.count("amara") <= 1, entry
        assert len(words) <= 7, entry
    assert len(set(phantoms.CERTAIN)) == 8 and len(set(phantoms.SUSPECT)) == 6


@pytest.mark.parametrize(
    "text",
    [
        "Untertitel im Auftrag des ZDF, 2020",
        "Untertitelung im Auftrag des ZDF für funk, 2017",
        "Untertitelung des ZDF für funk, 2017",
        "Untertitel der Amara.org-Community",
        "untertitel von stephanie geiges.",
        "Subtitles by the Amara.org community",
        "Transcribed by https://otter.ai",
    ],
)
def test_a_subtitle_credit_is_certain(text):
    """id: ADR-0006"""
    assert phantoms.is_certain(text)
    assert phantoms.is_suspect(text)


@pytest.mark.parametrize(
    "text",
    [
        "Vielen Dank.",
        "Thanks for watching!",
        "Copyright WDR 2021",
        "SWR 2020",
        "Vielen Dank fürs Zuschauen",
    ],
)
def test_a_phrase_that_can_be_real_speech_is_only_suspect(text):
    """id: ADR-0006"""
    assert phantoms.is_suspect(text)
    assert not phantoms.is_certain(text)


@pytest.mark.parametrize(
    "text",
    [
        "Vielen Dank für die Unterlagen, ich melde mich morgen.",
        "Die Untertitel im Auftrag des ZDF waren falsch.",
        "Untertitel im Auftrag des ZDF und dann rief er an",
        "",
    ],
)
def test_a_sentence_that_only_contains_a_phrase_is_not_flagged(text):
    """id: ADR-0006"""
    assert not phantoms.is_suspect(text)
    assert not phantoms.is_certain(text)


def test_only_credits_is_nothing_heard(tmp_path, settings_for, engine):
    """id: ADR-0006"""
    note = voice_note(tmp_path)
    engine.will_say(
        ("Untertitel im Auftrag des ZDF, 2020", 0, 2000),
        ("Untertitel der Amara.org-Community", 2000, 4000),
    )

    result = AudioConverter().to_markdown(
        note, settings_for(tmp_path, **engine.settings())
    )

    assert not result.ok and result.error_message == ONLY_PHANTOMS


def test_a_suspect_segment_stays_in_the_text_and_is_recorded(
    tmp_path, settings_for, engine
):
    """id: ADR-0006"""
    note = voice_note(tmp_path)
    engine.will_say(
        ("Ich bringe die Unterlagen morgen vorbei.", 0, 2500),
        ("Vielen Dank.", 2600, 3200),
        ("Untertitel im Auftrag des ZDF, 2020", 3300, 5000),
    )

    result = AudioConverter().to_markdown(
        note, settings_for(tmp_path, **engine.settings())
    )

    # Nothing is deleted: a false deletion would drop something a person said.
    assert result.text == (
        "Ich bringe die Unterlagen morgen vorbei. Vielen Dank."
        " Untertitel im Auftrag des ZDF, 2020\n"
    )
    assert result.transcript.suspect == (
        "Vielen Dank.",
        "Untertitel im Auftrag des ZDF, 2020",
    )


# ---------------------------------------------------------------------------
# The checks: no subprocess, one reason, once per run
# ---------------------------------------------------------------------------


def test_with_no_model_set_no_subprocess_starts(
    tmp_path, settings_for, engine, monkeypatch
):
    """The default. Fixtures write placeholder audio, and every such file comes here.

    id: ADR-0006
    """
    note = voice_note(tmp_path)

    def never(argv):
        raise AssertionError(f"started {argv}")

    monkeypatch.setattr(state, "runner", never)

    result = AudioConverter().to_markdown(note, settings_for(tmp_path))

    assert not result.ok and result.error_message == NO_MODEL
    assert engine.calls() == []


def test_every_missing_piece_is_named_in_one_reason(tmp_path, settings_for):
    """Nothing installed (the suite's default) and nothing configured.

    id: ADR-0006
    """
    note = voice_note(tmp_path)

    result = AudioConverter().to_markdown(note, settings_for(tmp_path))

    assert result.error_message == (
        "no speech model set (extraction.asr_model; see README);"
        " whisper-cli not found (brew install whisper.cpp);"
        " ffmpeg not found (brew install ffmpeg)"
    )


def test_a_model_that_is_not_a_file_is_not_set(tmp_path, settings_for, engine):
    """id: ADR-0006"""
    note = voice_note(tmp_path)
    settings = settings_for(
        tmp_path, **{"extraction.asr_model": str(tmp_path / "missing.bin")}
    )

    assert AudioConverter().to_markdown(note, settings).error_message == NO_MODEL


@pytest.mark.parametrize("key", ["extraction.asr_model", "extraction.asr_vad_model"])
def test_a_model_is_a_local_file_never_a_url(tmp_path, settings_for, engine, key):
    """id: ADR-0006"""
    note = voice_note(tmp_path)
    overrides = engine.settings()
    overrides[key] = "https://example.invalid/ggml-large-v3-turbo.bin"

    result = AudioConverter().to_markdown(note, settings_for(tmp_path, **overrides))

    assert result.error_message == NOT_A_URL
    assert engine.calls() == []


def test_a_missing_vad_model_file_is_said_not_ignored(tmp_path, settings_for, engine):
    """id: ADR-0006"""
    note = voice_note(tmp_path)
    settings = settings_for(
        tmp_path,
        **engine.settings(**{"extraction.asr_vad_model": str(tmp_path / "no.bin")}),
    )

    assert AudioConverter().to_markdown(note, settings).error_message == (
        "the VAD model is not a file (extraction.asr_vad_model)"
    )


def test_the_reason_is_said_in_full_once_and_referred_to_after(
    tmp_path, settings_for, capsys
):
    """id: ADR-0006"""
    voice_note(tmp_path, "a.ogg")
    voice_note(tmp_path, "b.ogg")
    voice_note(tmp_path, "c.ogg")

    history = run_extraction(settings_for(tmp_path))

    out = capsys.readouterr().out
    reason = (
        "no speech model set (extraction.asr_model; see README);"
        " whisper-cli not found (brew install whisper.cpp);"
        " ffmpeg not found (brew install ffmpeg)"
    )
    assert f"❌ Error converting [{UNIT}/a.ogg]: {reason}\n" in out
    assert (
        f"❌ Error converting [{UNIT}/b.ogg]: not transcribed, for the reason given above\n"
        in out
    )
    assert out.count(reason) == 2  # once for the first file, once in the summary
    assert f"🔇 3 audio files not transcribed: {reason}." in out
    # What is stored never varies with the order files were reached in.
    assert {record.error_message for record in history.records} == {reason}


def test_a_second_run_in_one_process_finds_an_engine_installed_since(
    tmp_path, settings_for, monkeypatch, capsys
):
    """The workshop converts again and again in one process.

    id: ADR-0006
    """
    note = voice_note(tmp_path)
    installed = fake.install(tmp_path / "engine", programs=("ffmpeg",))
    monkeypatch.setattr(state, "which", installed.which)
    settings = settings_for(tmp_path, **installed.settings())

    first = run_extraction(settings)
    assert first.failed == 1
    assert (
        first.records[0].error_message
        == "whisper-cli not found (brew install whisper.cpp)"
    )

    fake.install(tmp_path / "engine")
    installed.will_say(("Guten Morgen.", 0, 1500))
    second = run_extraction(settings)

    assert second.converted == 1
    assert (note.parent / "note.ogg.md").read_text(
        encoding="utf-8"
    ) == "Guten Morgen.\n"


def test_the_version_is_asked_once_per_run(tmp_path, settings_for, engine):
    """id: ADR-0006"""
    voice_note(tmp_path, "a.ogg")
    voice_note(tmp_path, "b.ogg")
    engine.will_say(("Guten Morgen.", 0, 1500))

    run_extraction(settings_for(tmp_path, **engine.settings()))

    assert (
        len([call for call in engine.calls("whisper-cli") if "--version" in call]) == 1
    )


# ---------------------------------------------------------------------------
# Engines, by name
# ---------------------------------------------------------------------------


def test_an_engine_that_is_not_local_is_refused():
    """id: ADR-0006"""

    class Hosted(Transcriber):
        name = "hosted"
        local = False

        def check(self, settings, which):
            return []

        def transcribe(self, wav, *, language, settings, run):
            raise AssertionError("never reached")

        def provenance(self, settings, run):
            raise AssertionError("never reached")

    with pytest.raises(ValueError, match="not local.*on this machine only"):
        speech.register(Hosted)
    assert "hosted" not in speech.engine_names()


def test_whisper_cpp_is_the_default_engine(tmp_path, settings_for):
    """id: ADR-0006"""
    settings = settings_for(tmp_path)
    assert settings.extraction.asr_engine == "whisper.cpp"
    assert speech.engine_for(settings).name == "whisper.cpp"
    assert speech.engine_for(settings).local is True


def test_an_unknown_engine_stops_the_run_and_names_the_known_ones(
    tmp_path, settings_for, capsys
):
    """id: ADR-0006"""
    note = voice_note(tmp_path)

    with pytest.raises(speech.UnknownEngine) as refused:
        run_extraction(settings_for(tmp_path, **{"extraction.asr_engine": "nope"}))

    assert "Unknown speech engine 'nope'" in str(refused.value)
    assert "Known: whisper.cpp" in str(refused.value)
    assert not (note.parent / ".sidecars.json").exists()


@pytest.mark.parametrize("value", ["german", "d", "de-DE", "DE1", ""])
def test_a_language_that_is_no_code_is_refused_in_settings(tmp_path, value):
    """id: ADR-0006"""
    with pytest.raises(ValueError, match="extraction.asr_lang"):
        PipelineSettings.resolve(
            config_file=None,
            env={},
            overrides={"output_dir": str(tmp_path), "extraction.asr_lang": value},
        )


@pytest.mark.parametrize(
    "key", ["extraction.asr_threads", "extraction.asr_max_minutes"]
)
def test_threads_and_the_cap_are_at_least_one(tmp_path, key):
    """id: ADR-0006"""
    with pytest.raises(ValueError, match=key):
        PipelineSettings.resolve(
            config_file=None, env={}, overrides={"output_dir": str(tmp_path), key: 0}
        )


def test_no_environment_variable_and_no_binary_path_is_a_setting(tmp_path):
    """A configurable program path would let config.json name any executable.

    id: ADR-0006
    """
    settings = PipelineSettings.resolve(
        config_file=None,
        env={
            "EMAIL_TO_DISK_ASR_MODEL": "/somewhere/model.bin",
            "EMAIL_TO_DISK_ASR_ENGINE": "other",
        },
        overrides={"output_dir": str(tmp_path)},
    )
    assert settings.extraction.asr_model == ""
    assert settings.extraction.asr_engine == "whisper.cpp"
    assert not [
        name for name in vars(settings.extraction) if "binary" in name or "path" in name
    ]


# ---------------------------------------------------------------------------
# The real engine, opt-in
# ---------------------------------------------------------------------------


def _why_not_in_the_hub_cache(reference: str) -> str:
    """Which step of the cache lookup failed, for the skip line of the opt-in test.

    A developer's own diagnosis on his own machine, so it names real paths;
    the pipeline's reasons never do.
    """
    from email_to_disk.convert.speech import hub_cache

    if not hub_cache.is_reference(reference):
        return ""
    located = hub_cache.locate(reference)
    if located.problem == hub_cache.MALFORMED:
        return ": not a hf:ORG/NAME/FILE reference"
    root = hub_cache.cache_root()
    if root is None:
        return ": the cache folder cannot be worked out from the environment"
    repo = root / f"models--{located.org}--{located.name}"
    try:
        if not repo.is_dir():
            return f": no folder {repo}"
        if repo.resolve() != root.resolve() / repo.name:
            return f": {repo} is a link to {repo.resolve()}, outside the cache folder"
        ref = repo / "refs" / "main"
        if not ref.is_file():
            return f": no file {ref}"
        commit = ref.read_text(encoding="utf-8", errors="replace").strip()
        file = repo / "snapshots" / commit / located.file
        if not file.is_file():
            return f": {ref} names {commit!r}, and there is no file {file}"
        return f": {file} is there, and links to {file.resolve()}, which is in no blobs folder of this cache"
    except OSError as error:
        return f": {error}"


@pytest.mark.asr
def test_synthesised_german_speech_is_transcribed_the_same_twice(
    tmp_path, settings_for, request
):
    """id: ADR-0006"""
    model = request.config.getoption("--asr-model")
    if not model:
        pytest.skip(
            "pass --asr-model PATH or hf:ORG/NAME/FILE (make test-asr ASR_MODEL=...)"
        )
    # make passes the path quoted, so the shell leaves a leading ~ as written;
    # model_path expands it, and reads an hf:ORG/NAME/FILE reference from the
    # local hub cache (never downloading it).
    reference = model
    resolved = speech_base.model_path(model)
    if resolved is None or not resolved.is_file():
        pytest.skip(
            f"no model file for {reference}{_why_not_in_the_hub_cache(reference)}"
        )
    model = reference
    for program in ("ffmpeg", "whisper-cli"):
        if shutil.which(program) is None:
            pytest.skip(f"{program} is not installed")

    sentence = "Die Rechnung für den Kindergarten kommt am Montag."
    spoken = tmp_path / "spoken.aiff"
    if shutil.which("say"):
        subprocess.run(["say", "-v", "Anna", "-o", str(spoken), sentence], check=True)
    elif shutil.which("espeak-ng"):
        spoken = tmp_path / "spoken.wav"
        subprocess.run(
            ["espeak-ng", "-v", "de", "-w", str(spoken), sentence], check=True
        )
    else:
        pytest.skip("no speech synthesiser (say or espeak-ng)")
    note = voice_note(tmp_path, "note.opus")
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(spoken),
            "-c:a",
            "libopus",
            str(note),
        ],
        check=True,
    )
    settings = settings_for(tmp_path, **{"extraction.asr_model": model})

    first = AudioConverter().to_markdown(note, settings)
    second = AudioConverter().to_markdown(note, settings)

    assert first.ok, first.error_message
    assert first.text == second.text
    heard = first.text.lower()
    assert "rechnung" in heard and "montag" in heard
    assert first.transcript.language == "de"
    assert first.transcript.local is True


def test_a_replacement_character_the_engine_wrote_is_not_counted_as_damage(tmp_path):
    """id: ADR-0006"""
    out = tmp_path / "out.json"
    out.write_bytes(
        '{"result": {"language": "de"}, "transcription": ['
        '{"offsets": {"from": 0, "to": 900}, "text": " ein � Zeichen"}]}'.encode(
            "utf-8"
        )
    )

    assert whisper_cpp.read_result(out).replaced_bytes == 0

    out.write_bytes(out.read_bytes().replace(b"ein", b"ein\xc3"))

    assert whisper_cpp.read_result(out).replaced_bytes == 1


def test_only_a_string_is_taken_for_words_or_for_a_language(tmp_path):
    """A reader this lenient must not turn `null` into the spoken word "None".

    id: ADR-0006
    """
    out = tmp_path / "out.json"
    out.write_text(
        '{"result": {"language": null}, "transcription": ['
        '{"offsets": {"from": 0, "to": 10}, "text": null},'
        '{"offsets": {"from": 10, "to": 20}, "text": ["a"]},'
        '{"offsets": {"from": 20, "to": 30}, "text": 5},'
        '{"offsets": {"from": 30, "to": 40}, "text": " doch "}]}',
        encoding="utf-8",
    )

    heard = whisper_cpp.read_result(out)

    assert [segment.text for segment in heard.segments] == ["doch"]
    assert heard.language == ""


def test_ffmpeg_may_open_audio_containers_only(tmp_path):
    """id: ADR-0006"""
    argv = decode.ffmpeg_argv("ffmpeg", tmp_path / "a.ogg", tmp_path / "in.wav", 5)

    assert argv.index("-format_whitelist") < argv.index("-i")
    allowed = set(flag(argv, "-format_whitelist").split(","))
    assert {"ogg", "mov", "mp3", "wav", "aac", "amr", "caf", "flac"} <= allowed
    assert not allowed & {"concat", "hls", "dash", "lavfi", "image2"}


def test_a_playlist_named_as_audio_does_not_decode_the_file_beside_it(tmp_path):
    """Needs the real ffmpeg, which reads the bytes and not the name; local, no network.

    id: ADR-0006
    """
    import shutil
    import subprocess

    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        pytest.skip("ffmpeg is not installed")
    with wave.open(str(tmp_path / "real.wav"), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(16000)
        out.writeframes(b"\x00\x01" * 16000)
    script = tmp_path / "cc.ogg"
    script.write_text("ffconcat version 1.0\nfile real.wav\n", encoding="utf-8")

    def run(argv):
        return subprocess.run(
            argv, stdin=subprocess.DEVNULL, capture_output=True, check=False
        )

    # The control: the audio itself still decodes under the same command.
    assert decode.decode(
        tmp_path / "real.wav", tmp_path / "a.wav", ffmpeg=ffmpeg, max_minutes=5, run=run
    ) == pytest.approx(1.0)
    with pytest.raises(SpeechError) as refused:
        decode.decode(script, tmp_path / "b.wav", ffmpeg=ffmpeg, max_minutes=5, run=run)
    assert str(refused.value) == "ffmpeg could not decode this file as audio"


def test_aac_in_loas_framing_is_on_the_list():
    """ffmpeg names that demuxer `loas`; an `.aac` voice memo can be one.

    id: ADR-0006
    """
    assert "loas" in decode.DEMUXERS.split(",")
