"""Telegram HTML exports.

Telegram writes a directory: ``messages.html``, ``messages2.html`` ... beside
``photos/``, ``files/``, ``video_files/`` and friends. The messages live in the
HTML; the media are ordinary files the extractor registry already knows how to
read, which is why this parser records their paths and converts nothing.

**Parsed with the standard library's ``HTMLParser``**, not with `lxml` or
BeautifulSoup. That is the same decision [bug 18](../../../../docs/bugs/export.md)
records for `html_text.py`: a C-extension dependency is a large thing to take
into a project whose premise is local, auditable processing, and the structure
here is shallow and machine-generated.

The shape it walks:

    <div class="message default clearfix" id="message123">
      <div class="body">
        <div class="pull_right date details" title="12.03.2024 14:32:11 UTC+01:00">14:32</div>
        <div class="from_name">Anna</div>
        <div class="text">Nachricht</div>

**A message carrying class ``joined`` has no ``from_name``** - Telegram omits it
when the same person speaks twice in a row. Reading that as an anonymous message
would drop the sender from every line of a monologue, so the last sender is
carried forward.

**Reply structure is stated here, and is read rather than inferred**
([feature 33](../../../../docs/features/33-chat-replies-and-repeated-messages.md)).
The message div carries its own id, and a reply carries a block naming the
message it answers:

    <div class="message default clearfix" id="message12345">
      <div class="body">
        <div class="reply_to details">In reply to
          <a href="#go_to_message12340">this message</a></div>

Both spellings are normalised to the same token - the ``id`` attribute
verbatim, the link with its ``#go_to_`` prefix removed - because comparing
equal is the only job this data has.

**A forwarded message carries two ``from_name`` divs**, and only the outer one
is the sender:

    <div class="from_name">Bob</div>
    <div class="forwarded body">
      <div class="from_name">Carol <span class="date details" title="...">10.03.2024 08:00:00</span></div>
      <div class="text">...</div>

Bob posted it in this chat, so Bob is who said it here; Carol wrote it
somewhere else, and is recorded as ``forwarded_from`` without the date glued
to her name. Taking the inner name as the sender - what this parser used to
do - put Carol's words in Carol's mouth at Bob's time, and made her a
participant of a chat she never wrote in.

**Every per-message field starts empty at every message**, the text included.
Telegram writes no ``div.text`` at all for a voice note, photo or sticker, so a
buffer reset only when a text div opens hands such a message the words of the
one before it.

**A message is never dropped for having no text.** That someone sent a voice
note, a photo or a file at a given minute is itself a fact: it anchors the gap
around it, and "I sent you the recording" can be checked against it. So a
message without text is kept whenever its markup shows media, and its text is
a placeholder naming the kind - ``<voice message>`` when the file came with the
export (the file is then its attachment), ``<voice message, not included in
the export>`` when a kind that is a file came without one, as Telegram writes
when the export was made without media. The kind is read from the media
block's class (``media_voice_message``, ``photo_wrap``); what the media said is
never guessed. It is the same treatment WhatsApp's own ``<Medien
ausgeschlossen>`` gets, which stays in the text as the export wrote it, and
putting it in the text rather than in the rendering keeps a body read back by
the importer equal to what this parser produced.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone, tzinfo
from html.parser import HTMLParser
from pathlib import Path
import re

from email_to_disk.acquire.chat.export_text import read_export_text
from email_to_disk.acquire.chat.messages import ChatMessage, ChatConversation
from email_to_disk.archive import layout, time_frame

#: The `title` attribute of the date div: "12.03.2024 14:32:11 UTC+01:00".
#: The offset is kept (review RC21). It was dropped on the reasoning that one
#: export carries one offset, but it is the exporting computer's offset *on each
#: message's date*: across a summer-time change one export carries two, and the
#: wall clock alone reverses the messages of the autumn's repeated hour. A title
#: that states no offset is read in the export's zone.
_TITLE_STAMP = re.compile(
    r"(\d{2}\.\d{2}\.\d{4})\s+(\d{2}:\d{2}:\d{2})(?:\s+UTC([+-])(\d{2}):?(\d{2}))?"
)

_MEDIA_HREF = re.compile(
    r"^(?:photos|files|video_files|voice_messages|stickers|round_video_messages)/"
)

#: "#go_to_message12340" -> "message12340", so a reply's target is spelled the
#: same way as the ``id`` of the message it points at.
_REPLY_HREF = re.compile(r"^#go_to_(message[-\w]+)$")

#: The kind an exported file's wrapper names, where its words are not simply
#: a ``media_*`` class with the prefix removed.
_WRAPPER_KINDS = {
    "photo_wrap": "photo",
    "video_file_wrap": "video",
    "animated_wrap": "animation",
    "sticker_wrap": "sticker",
}

#: The kind an exported file's directory implies, for a link whose markup
#: names none.
_DIRECTORY_KINDS = {
    "photos": "photo",
    "files": "file",
    "video_files": "video",
    "voice_messages": "voice message",
    "round_video_messages": "video message",
    "stickers": "sticker",
}

#: Kinds whose content is a file. Without an exported file, one of these was
#: left out of the export. A location, contact or poll is written into the
#: page itself and never had a file, so for those the absence says nothing.
_FILE_KINDS = frozenset(
    {*_WRAPPER_KINDS.values(), *_DIRECTORY_KINDS.values(), "audio file"}
)


def _classes(attrs: list[tuple[str, str | None]]) -> set[str]:
    for name, value in attrs:
        if name == "class":
            return set((value or "").split())
    return set()


def _media_kind(classes: set[str]) -> str:
    """The media kind a class names, in words, or "" for a class naming none.

    ``media_voice_message`` -> "voice message"; any other ``media_*`` class is
    named by its own words the same way. ``media_wrap`` is the container
    every kind sits in, not a kind.
    """
    for name in sorted(classes):
        if name in _WRAPPER_KINDS:
            return _WRAPPER_KINDS[name]
        if name.startswith("media_") and name != "media_wrap":
            return name.removeprefix("media_").replace("_", " ")
    return ""


def _placeholder(kind: str, attachments: list[str]) -> str:
    """The text of a message that has none, or "" when it shows no media at all."""
    if not kind and attachments:
        kind = _DIRECTORY_KINDS.get(attachments[0].split("/", 1)[0], "attachment")
    if not kind:
        return ""
    if not attachments and kind in _FILE_KINDS:
        return f"<{kind}, not included in the export>"
    return f"<{kind}>"


class _MessageParser(HTMLParser):
    """Collects one ``ChatMessage`` per ``div.message`` in document order."""

    def __init__(self, zone: tzinfo | str = time_frame.DEFAULT_TIME_ZONE) -> None:
        super().__init__(convert_charrefs=True)
        self.messages: list[ChatMessage] = []
        self._last_sender = ""
        self._zone = zone
        self._reset_message()

    def _reset_message(self) -> None:
        """Every per-message field, emptied at the start of every message.

        All of them, the text buffer included. A field left out of this list
        survives into the next message, and a message that never sets it -
        a voice note has no text div - then reports the previous one's value
        as its own.
        """
        self._stamp: datetime | None = None
        self._sender = ""
        self._forwarded_from = ""
        self._joined = False
        self._service = False
        self._attachments: list[str] = []
        self._media = ""
        self._id = ""
        self._reply_to = ""
        self._buffer: list[str] = []
        self._name: list[str] = []
        # The role of each div open inside this message, innermost last; ""
        # for a div that plays none. A stack rather than a counter per role,
        # because a forward nests a second from_name, and whose name it holds
        # - the sender's or the forwarded author's - depends on what encloses it.
        self._open: list[str] = []
        # An element inside a from_name whose text is not part of the name
        # (the forwarded original's date), skipped to its matching end tag.
        self._skip_tag = ""
        self._skip_depth = 0

    def _inside(self, role: str) -> bool:
        return role in self._open

    def handle_starttag(self, tag: str, attrs) -> None:
        classes = _classes(attrs)
        if self._skip_depth:
            if tag == self._skip_tag:
                self._skip_depth += 1
                return
            if tag != "div":
                return
            # A div cannot sit inside the skipped span, so the export left the
            # span open. Stop skipping rather than swallow the rest of the page.
            self._skip_depth = 0
        if self._open and not self._media:
            # On a link when the file was exported, on a div when it was not.
            self._media = _media_kind(classes)
        if tag == "a":
            for name, value in attrs:
                if name != "href" or not value:
                    continue
                # Inside the reply block the link is the edge, not an
                # attachment; outside it, the media prefixes are the only
                # hrefs worth keeping.
                if self._inside("reply_to"):
                    found = _REPLY_HREF.match(value)
                    if found:
                        self._reply_to = found.group(1)
                elif _MEDIA_HREF.match(value):
                    self._attachments.append(value)
        if tag == "br":
            # Both spellings arrive here: the base class routes a self-closing
            # <br/> through handle_starttag as well, and Telegram itself writes
            # the bare <br>, which used to be dropped.
            if self._inside("text"):
                self._buffer.append("\n")
            return
        if "date" in classes and self._inside("from_name"):
            self._skip_tag, self._skip_depth = tag, 1
            return
        if tag != "div":
            return

        if "message" in classes:
            self._flush()
            self._reset_message()
            self._joined = "joined" in classes
            self._service = "service" in classes
            self._open = ["message"]
            for name, value in attrs:
                if name == "id" and value:
                    self._id = value
            return

        if not self._open:
            # Between messages: page chrome, not part of any message.
            return
        role = ""
        if "reply_to" in classes:
            role = "reply_to"
        elif "date" in classes:
            # Only the message's own date: a forward's original date is the
            # author's, and would move this message to when it was first sent.
            if not self._inside("forwarded"):
                for name, value in attrs:
                    if name == "title" and value:
                        self._stamp = self._parse_title(value)
        elif "from_name" in classes:
            role = "from_name"
            self._name = []
        elif "text" in classes:
            role = "text"
            # A second text div in one message is kept on its own line rather
            # than replacing the first, which is what resetting here once did.
            if self._buffer and not self._inside("text"):
                self._buffer.append("\n")
        elif "forwarded" in classes:
            role = "forwarded"
        self._open.append(role)

    def handle_endtag(self, tag: str) -> None:
        if self._skip_depth:
            if tag == self._skip_tag:
                self._skip_depth -= 1
                return
            if tag != "div":
                return
            self._skip_depth = 0
        if tag != "div" or not self._open:
            return
        role = self._open.pop()
        if role == "from_name":
            name = "".join(self._name).strip()
            if self._inside("forwarded"):
                self._forwarded_from = name
            else:
                self._sender = name

    def handle_data(self, data: str) -> None:
        if self._skip_depth:
            return
        if self._inside("from_name"):
            self._name.append(data)
        elif self._inside("text"):
            self._buffer.append(data)

    def _parse_title(self, value: str) -> datetime | None:
        """The message's moment, aware: with the offset the title states, else in the zone."""
        found = _TITLE_STAMP.search(value)
        if not found:
            return None
        day, clock, sign, hours, minutes = found.groups()
        try:
            stamp = datetime.strptime(f"{day} {clock}", "%d.%m.%Y %H:%M:%S")
        except ValueError:
            return None
        if sign is None:
            return time_frame.read_in(stamp, self._zone)
        offset = timedelta(hours=int(hours), minutes=int(minutes))
        return stamp.replace(tzinfo=timezone(-offset if sign == "-" else offset))

    def _flush(self) -> None:
        if self._stamp is None:
            return
        sender = self._sender or (self._last_sender if self._joined else "")
        if sender:
            self._last_sender = sender
        text = "".join(self._buffer).strip() or _placeholder(
            self._media, self._attachments
        )
        if not text:
            # Neither text nor media: nothing was said that could be recorded.
            return
        self.messages.append(
            ChatMessage(
                sent_at=self._stamp,
                sender="" if self._service else sender,
                text=text,
                attachments=tuple(self._attachments),
                message_id=self._id,
                # A reply pointing at itself is a malformed export, not an
                # edge; dropping it here keeps every later stage from having
                # to defend against a one-node cycle.
                reply_to="" if self._reply_to == self._id else self._reply_to,
                forwarded_from=self._forwarded_from,
                # ``_TITLE_STAMP`` requires ``HH:MM:SS``: every title states it.
                second_stated=True,
            )
        )

    def close(self) -> None:  # noqa: D102 - HTMLParser hook
        super().close()
        self._flush()
        self._reset_message()


def parse_html(
    raw: str, zone: tzinfo | str = time_frame.DEFAULT_TIME_ZONE
) -> list[ChatMessage]:
    """Every message in one ``messages*.html``; ``zone`` reads a title with no offset."""
    parser = _MessageParser(zone)
    parser.feed(raw)
    parser.close()
    return parser.messages


def _page_order(path: Path) -> tuple[int, str]:
    """``messages.html`` first, then ``messages2.html`` .. ``messages10.html``.

    Sorted numerically rather than lexically: a plain sort puts ``messages10``
    before ``messages2``, which reorders a year of conversation and makes every
    gap measurement between those pages nonsense.
    """
    digits = re.sub(r"\D", "", path.stem)
    return (int(digits) if digits else 1, path.name)


def parse_export(
    directory: Path, name: str = "", zone: tzinfo | str = time_frame.DEFAULT_TIME_ZONE
) -> ChatConversation:
    """Every message across a Telegram export directory, in the order they were sent.

    By the instant: each title's own offset decides, so the autumn's repeated
    hour keeps its order. ``zone`` reads a title that states no offset.
    """
    directory = Path(directory)
    pages = sorted(directory.glob("messages*.html"), key=_page_order)
    messages: list[ChatMessage] = []
    for page in pages:
        # Every byte kept, and a page that is not UTF-8 named (RC17).
        messages.extend(parse_html(read_export_text(page), zone))
    messages.sort(key=lambda m: m.sent_at)
    return ChatConversation(
        name=name or directory.name, messages=messages, platform=layout.TELEGRAM
    )
