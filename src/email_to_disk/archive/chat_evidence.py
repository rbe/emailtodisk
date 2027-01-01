"""What a stored chat unit says about which messenger exported it.

``corpus nest`` files a conversation under ``whatsapp/`` or ``telegram/`` only
when every piece of evidence for it names the same app (``settle``). The
evidence is what the units store, never the conversation's name: the owner
has used both messengers, and a name collides across them.

- ``platform``, as ``import-chat`` records it;
- ``message_id``: Telegram states an id for every message, WhatsApp none. A
  unit with no ``message_id`` key at all was written before units recorded it
  (wave 19) and says nothing either way;
- the export at the absolute ``source_path`` the unit recorded, if still there
  and its fingerprint is the conversation's (``nest_chat`` reads it per
  conversation: a working folder reused for many imports holds whichever
  export came last, and its shape alone says nothing about this one);
- a stated reply: ``reply_edges`` or ``in_reply_to``, or the ``(reply to ...)``
  marker ``import-chat`` writes into the body. Only Telegram states a reply; a
  WhatsApp export flattens the quote into text (feature 33);
- a media file name in ``documents`` that only one app gives a file. It names
  the app that made the file, not the chat that carried it - a file keeps its
  name when sent through the other messenger - so it corroborates or
  contradicts, and never settles a platform alone;
- a marker in the body that only one parser's output holds, right after the
  ``[YYYY-MM-DD HH:MM] Name:`` prefix of a message line.

Each pattern names where it comes from. One that could not be tied to an app's
own output is left out: a wrong pattern moves a conversation on a guess, and a
missing one only leaves it under ``chat/``.
"""

from __future__ import annotations

from pathlib import Path, PurePath
import re

from email_to_disk.archive.language_words import alternation, words
from email_to_disk.archive.layout import CHAT_PLATFORMS, TELEGRAM, WHATSAPP
from email_to_disk.archive.units import BODY_FILENAME

#: Kinds of evidence, as ``Evidence`` holds them.
RECORDED = "platform"
IDS = "ids"
NO_IDS = "no ids"
EXPORT = "export"
REPLIES = "replies"
MEDIA = "media"
MARKERS = "markers"
#: An export under ``corpus nest --exports DIR`` whose fingerprint is the conversation's.
EXPORTS = "exports"

#: How each kind is said in a reason line, in the order a reason lists them.
_SAID = {
    EXPORT: "the export at its source path",
    IDS: "its message ids",
    NO_IDS: "its units carrying no message ids",
    RECORDED: "the platform it records",
    REPLIES: "its reply edges",
    MEDIA: "its media names",
    MARKERS: "its media markers",
    EXPORTS: "an export under --exports",
}

#: Platform -> the kinds of evidence that name it.
Evidence = dict[str, set[str]]

# ── Media file names ───────────────────────────────────────────────────────

#: Android WhatsApp names a file ``IMG-20240312-WA0001.jpg``: a kind, the day,
#: ``WA`` and a counter. ``tests/test_chat_whatsapp.py`` reads that name from a
#: ``(Datei angehängt)`` line, and ``import-chat`` keeps the basename.
_WHATSAPP_ANDROID_FILE = re.compile(r"^[A-Z]{3}-\d{8}-WA\d{4,}\.[A-Za-z0-9]+$")
#: iOS WhatsApp names one ``00000012-PHOTO-2024-03-12-14-32-11.jpg``: a counter,
#: the kind, the moment to the second.
_WHATSAPP_IOS_FILE = re.compile(
    r"^\d{8}-(?:PHOTO|AUDIO|VIDEO)-\d{4}-\d{2}-\d{2}-\d{2}-\d{2}-\d{2}\.[A-Za-z0-9]+$"
)
#: Telegram Desktop names a photo ``photos/photo_1@12-03-2024_14-39-00.jpg``
#: (``tests/test_chat_telegram.py``); ``import-chat`` keeps the basename. Its
#: other media kinds are left out: nothing here shows their names.
_TELEGRAM_FILE = re.compile(
    r"^photo_\d+@\d{2}-\d{2}-\d{4}_\d{2}-\d{2}-\d{2}\.[A-Za-z0-9]+$"
)

_FILE_PATTERNS = (
    (WHATSAPP, _WHATSAPP_ANDROID_FILE),
    (WHATSAPP, _WHATSAPP_IOS_FILE),
    (TELEGRAM, _TELEGRAM_FILE),
)

# ── Markers in the body ────────────────────────────────────────────────────

#: A message line as ``import-chat`` writes it (``importer._line``): the minute,
#: the speaker, a forward and a reply marker when there is one, then the text.
#: The speaker is matched shortest-first, so a reply marker typed inside the
#: text is text and not a marker.
_MESSAGE_LINE = re.compile(
    r"^\[\d{4}-\d{2}-\d{2} \d{2}:\d{2}\] (?P<who>.+?)"
    r"(?: \(forwarded from .+?\))?"
    r"(?P<reply> \(reply to (?:\d{4}-\d{2}-\d{2} \d{2}:\d{2} .+?|a message not in this export)\))?"
    r":(?: (?P<text>.*))?$"
)
#: What ``whatsapp.py``'s ``_ATTACHMENT`` reads as an attachment - ``<attached:
#: NAME>`` / ``<angehängt: NAME>`` and ``NAME (file attached)`` / ``NAME (Datei
#: angehängt)`` - at the start of a message, which is where the export writes
#: it. ``<Medien ausgeschlossen>`` is the whole text of a message whose media
#: the export left out; ``telegram.py`` names it as WhatsApp's own marker.
_WHATSAPP_MARKER = re.compile(
    rf"^(?:<(?:{alternation(words('whatsapp', 'attached'))}):\s*[^>]+>"
    rf"|[\w.\-]+\.\w{{2,4}}\s*\((?:{alternation(words('whatsapp', 'file_attached'))})\)"
    rf"|<(?:{alternation(words('whatsapp', 'media_left_out'))})>$)",
    re.IGNORECASE,
)
#: The whole text ``telegram.py``'s ``_placeholder`` gives a message that is
#: only media: one of the kinds its tables name, and ``attachment`` for a file
#: in a directory they do not. A kind it names only from a ``media_*`` class
#: (a location, a poll) is open-ended and left out.
_TELEGRAM_PLACEHOLDER = re.compile(
    r"^<(?:photo|video|animation|sticker|file|voice message|video message|audio file|attachment)"
    r"(?:, not included in the export)?>$"
)


def recorded_platform(metadata: dict) -> str:
    """The platform a unit records, compared without case. ``import-chat`` and ``nest`` share it."""
    return str(metadata.get("platform") or "").strip().casefold()


def unit_evidence(metadata: dict, unit_dir: Path | None = None) -> Evidence:
    """Every platform this one unit names, and by what.

    ``unit_dir`` is where its body is read from; without one, only the
    metadata speaks. The export at ``source_path`` is not read here: whether
    it is this conversation takes the conversation's fingerprint, which one
    unit does not have (``nest_chat`` adds it).
    """
    found: Evidence = {}
    recorded = recorded_platform(metadata)
    if recorded:
        _add(found, recorded, RECORDED)
    if "message_id" in metadata:
        if str(metadata.get("message_id") or "").strip():
            _add(found, TELEGRAM, IDS)
        else:
            _add(found, WHATSAPP, NO_IDS)
    if _listed(metadata.get("reply_edges")) or _listed(metadata.get("in_reply_to")):
        _add(found, TELEGRAM, REPLIES)
    for platform in media_platforms(metadata.get("documents")):
        _add(found, platform, MEDIA)
    if unit_dir is not None:
        for platform, kind in body_evidence(_read_body(unit_dir)):
            _add(found, platform, kind)
    return found


def media_platforms(documents: object) -> set[str]:
    """The apps whose own file names appear among a unit's documents."""
    if not isinstance(documents, list):
        return set()
    names = {PurePath(str(name)).name for name in documents} - {BODY_FILENAME}
    return {
        platform
        for name in names
        for platform, pattern in _FILE_PATTERNS
        if pattern.fullmatch(name)
    }


def body_evidence(body: str) -> set[tuple[str, str]]:
    """``(platform, kind)`` for every reply marker and media marker in a body."""
    found: set[tuple[str, str]] = set()
    for line in body.splitlines():
        message = _MESSAGE_LINE.match(line.rstrip())
        if message is None:
            continue
        if message.group("reply"):
            found.add((TELEGRAM, REPLIES))
        text = message.group("text") or ""
        if _WHATSAPP_MARKER.match(text):
            found.add((WHATSAPP, MARKERS))
        if _TELEGRAM_PLACEHOLDER.match(text):
            found.add((TELEGRAM, MARKERS))
    return found


def merge(into: Evidence, more: Evidence) -> None:
    for platform, kinds in more.items():
        into.setdefault(platform, set()).update(kinds)


def settle(found: Evidence) -> tuple[str | None, str]:
    """The one platform all the evidence names, and how; or ``(None, why)``."""
    if not found:
        return None, WHY_NOTHING
    unknown = sorted(platform for platform in found if platform not in CHAT_PLATFORMS)
    if unknown:
        return None, (
            f"Chat that records platform {', '.join(map(repr, unknown))}, which is "
            "neither WhatsApp nor Telegram, so it has no tree of its own."
        )
    if len(found) == 1:
        platform, kinds = next(iter(found.items()))
        if kinds == {MEDIA}:
            return None, (
                f"Chat whose only evidence is {platform_name(platform)}'s media names; a "
                "file keeps its name when it is sent through the other messenger, so a "
                "name alone claims neither platform."
            )
        return platform, f"{platform_name(platform)}, by {said(kinds)}"
    return (
        None,
        f"Chat whose evidence disagrees ({claims(found)}), so it claims neither platform.",
    )


def claims(found: Evidence) -> str:
    """``Telegram by its message ids; WhatsApp by the platform it records``."""
    return "; ".join(
        f"{platform_name(platform)} by {said(kinds)}"
        for platform, kinds in sorted(found.items())
    )


def said(kinds: set[str]) -> str:
    named = [_SAID[kind] for kind in _SAID if kind in kinds]
    return named[0] if len(named) == 1 else f"{', '.join(named[:-1])} and {named[-1]}"


def platform_name(platform: str) -> str:
    return {WHATSAPP: "WhatsApp", TELEGRAM: "Telegram"}.get(platform, repr(platform))


WHY_NOTHING = (
    "Chat whose units record no platform and no message ids, state no reply, "
    "hold no media name or marker only one messenger writes, and whose export is "
    "not at the absolute source path it recorded (or what is there now is another "
    "conversation), so nothing says whether it is WhatsApp or Telegram."
)


def _add(found: Evidence, platform: str, kind: str) -> None:
    found.setdefault(platform, set()).add(kind)


def _listed(value: object) -> bool:
    return isinstance(value, list) and bool(value)


def _read_body(unit_dir: Path) -> str:
    try:
        return (unit_dir / BODY_FILENAME).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
