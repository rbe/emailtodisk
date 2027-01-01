"""The text of a message that the app Messages keeps in a column of another kind.

A new macOS leaves ``text`` empty and has the text in ``attributedBody``. The text
of a message that somebody edited is in ``message_summary_info``.
"""

from __future__ import annotations

from dataclasses import dataclass
import plistlib


def attributed_text(data: bytes) -> str:
    """The text in ``attributedBody``, where a new macOS keeps what ``text`` lacks.

    It is an ``NSAttributedString`` in Apple's old archive format. Its string comes
    first: a length, in one byte or after ``0x81`` in two and after ``0x82`` in four,
    and then UTF-8.
    """
    start = data.find(b"\x84\x01+", data.find(b"NSString"))
    if start < 0 or b"NSString" not in data:
        return ""
    start += 3
    width = {0x81: 2, 0x82: 4}.get(data[start] if start < len(data) else 0, 0)
    first = start + 1 if width else start
    length = int.from_bytes(data[first : first + (width or 1)], "little")
    begin = first + (width or 1)
    return data[begin : begin + length].decode("utf-8", "replace")


@dataclass(frozen=True)
class Summary:
    """What ``message_summary_info`` says about an edited message."""

    #: The last version of the text.
    text: str = ""
    #: Whether the sender took a part of the message back.
    taken_back: bool = False


def read_summary(data: bytes) -> Summary:
    """``ec`` holds the versions of each part, and ``rp`` the parts that were taken back."""
    try:
        summary = plistlib.loads(data, fmt=plistlib.FMT_BINARY)
        versions = summary.get("ec") or {}
        parts = [versions[part][-1]["t"] for part in sorted(versions, key=int)]
        text = "\n".join(filter(None, map(attributed_text, parts)))
        return Summary(text, bool(summary.get("rp")))
    except (
        ArithmeticError,
        AttributeError,
        LookupError,
        RecursionError,
        TypeError,
        ValueError,
    ):
        # Apple does not describe this column, so another form of it says nothing.
        return Summary()
