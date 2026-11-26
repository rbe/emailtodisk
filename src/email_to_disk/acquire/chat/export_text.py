"""A chat export's bytes as text, with no byte lost (review RC17).

``_chat.txt`` and Telegram's ``messages*.html`` were read with
``errors="ignore"``, so a byte that was not UTF-8 vanished from the message it
was in: an old Windows export's ``€`` and ``„“`` and every umlaut, without a
word. They are now decoded by ``archive.text_decoding``, the one decoder the
convert stage uses too: a byte-order mark decides, UTF-16 without one is
recognised by its NULs, a valid UTF-8 file reads exactly as it always did, and
a byte that is not UTF-8 is kept as the Windows-1252 character it most likely
was (``\\x81`` and the like where cp1252 has none) - only that byte, so one
stray byte does not turn every umlaut around it into mojibake.

What this module adds is the saying so: whenever the file did not read as
plain UTF-8 (with or without its mark), a warning names it, says how it was
read, how many bytes could not be read as they stood and where the first one
is. A file still holding NUL characters after decoding is named too.
"""

from __future__ import annotations

from pathlib import Path

from email_to_disk.archive.text_decoding import DecodedText, decode_text


def problem_of(decoded: DecodedText) -> str:
    """Why ``decoded`` needs a warning, or "" when it read cleanly."""
    if decoded.basis == "fallback":
        return (
            f"it is not valid UTF-8: {decoded.replaced} byte(s) were read as Windows-1252 "
            f"characters ({decoded.encoding}), the first on line {decoded.first_line}"
        )
    if decoded.replaced:
        return (
            f"its byte-order mark says {decoded.encoding.upper()}, but {decoded.replaced} "
            f"unit(s) could not be read in it and show as U+FFFD, the first on line "
            f"{decoded.first_line}"
        )
    if decoded.basis == "NUL pattern":
        return f"it has no byte-order mark and was read as {decoded.encoding.upper()} from its NUL bytes"
    if "\x00" in decoded.text:
        return "it holds NUL characters, so it may be UTF-16 written without a byte-order mark"
    return ""


def decode_export(data: bytes) -> tuple[str, str]:
    """``(text, problem)``: the bytes as text, and "" or why they did not read cleanly."""
    decoded = decode_text(data)
    return decoded.text, problem_of(decoded)


def read_export_text(path: Path) -> str:
    """The text of one export file; prints a warning naming it when it did not read cleanly."""
    text, problem = decode_export(Path(path).read_bytes())
    if problem:
        print(
            f"Warning: {path}: {problem}. Every byte is kept; check those characters."
        )
    return text
