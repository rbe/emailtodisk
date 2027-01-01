"""Any audio file to the 16 kHz mono WAV every engine reads, through ffmpeg.

The input is a file a stranger sent. ffmpeg picks its demuxer by content, so
an ``.ogg`` whose bytes are an HLS or DASH playlist could make it open URLs.
``-protocol_whitelist file`` and a ``file:`` input mean neither the name nor
anything inside the file can make ffmpeg open a network or pipe protocol:
the local-only rule, applied to the decoder.

A protocol is not the only way out of the file. An ``.ogg`` whose bytes are an
ffconcat script names a *sibling* file, and ffmpeg would decode that one: the
transcript of ``a.ogg`` would be the speech of ``b.wav``. So the demuxers are
whitelisted too (``-format_whitelist``): the containers audio comes in, and no
playlist or script format.
"""

from __future__ import annotations

from pathlib import Path
import wave

from email_to_disk.archive.provenance import NO_SOUND_TRACK, NO_SPEECH
from email_to_disk.convert.speech.base import Runner, SpeechError

FFMPEG = "ffmpeg"
NO_FFMPEG = "ffmpeg not found (brew install ffmpeg)"
NOT_AUDIO = "ffmpeg could not decode this file as audio"
TOOK_TOO_LONG = "ffmpeg did not finish in time"  # holds limits.DID_NOT_FINISH
#: Like ``NO_SOUND_TRACK``, a reason `convert` counts as "No Text Found".
NOTHING_HEARD = NO_SPEECH

#: What ffmpeg writes to stderr when ``-map 0:a:0`` finds no sound track, as
#: in a silent video or a screen recording ("Stream map '0:a:0' matches no
#: streams."). Any other failure stays ``NOT_AUDIO``.
_NO_AUDIO_STREAM = b"matches no streams"

SAMPLE_RATE = 16_000

#: ffmpeg's demuxer names for the containers behind ``HEARD_SUFFIXES``, and
#: for what such a file often really is (a WebM named ``.ogg``, ADTS named
#: ``.m4a``). Nothing that reads other files: no concat, hls, dash, image2.
DEMUXERS = (
    "ogg,mp3,wav,w64,mov,mp4,m4a,3gp,3g2,mj2,aac,amr,amrnb,amrwb,caf,flac,"
    "matroska,webm,avi,aiff,asf,loas"
)


def too_long(max_minutes: int) -> str:
    return f"longer than extraction.asr_max_minutes ({max_minutes} min); raise it to transcribe"


def ffmpeg_argv(ffmpeg: str, source: Path, wav: Path, max_minutes: int) -> list[str]:
    """The decoding command. ``-t`` stops one second past the cap.

    So an over-long recording is recognised without being decoded in full on
    every ``--retry-failed``.
    """
    return [
        ffmpeg,
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-protocol_whitelist",
        "file",
        "-format_whitelist",
        DEMUXERS,
        "-i",
        f"file:{source.resolve()}",
        "-map",
        "0:a:0",
        "-t",
        str(max_minutes * 60 + 1),
        "-ar",
        str(SAMPLE_RATE),
        "-ac",
        "1",
        "-c:a",
        "pcm_s16le",
        str(wav),
    ]


def decode(
    source: Path, wav: Path, *, ffmpeg: str, max_minutes: int, run: Runner
) -> float:
    """Write ``wav`` from ``source`` and return its length in seconds.

    Raises ``SpeechError`` when ffmpeg cannot read it, when it has no sound
    track, when it holds no audio, or when it is longer than ``max_minutes``.
    """
    done = run(ffmpeg_argv(ffmpeg, source, wav, max_minutes))
    if done.returncode != 0 and _NO_AUDIO_STREAM in (done.stderr or b""):
        raise SpeechError(NO_SOUND_TRACK)
    if done.returncode != 0 or not wav.is_file():
        raise SpeechError(NOT_AUDIO)
    seconds = wav_seconds(wav)
    if seconds <= 0:
        raise SpeechError(NOTHING_HEARD)
    if seconds > max_minutes * 60:
        raise SpeechError(too_long(max_minutes))
    return seconds


def wav_seconds(wav: Path) -> float:
    """Length from the WAV header, so nothing depends on ffprobe."""
    try:
        with wave.open(str(wav), "rb") as handle:
            rate = handle.getframerate() or SAMPLE_RATE
            return handle.getnframes() / rate
    except (wave.Error, EOFError, OSError):
        raise SpeechError(NOT_AUDIO) from None
