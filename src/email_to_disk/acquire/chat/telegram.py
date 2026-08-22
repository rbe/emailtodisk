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
"""

from __future__ import annotations

from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
import re

from email_to_disk.acquire.chat.messages import ChatMessage, ChatConversation

#: The `title` attribute of the date div: "12.03.2024 14:32:11 UTC+01:00".
#: The offset is deliberately ignored rather than parsed - every timestamp in
#: one export carries the same one, so dropping it keeps the ordering exact and
#: only shifts the wall clock, while half-parsing it would silently mix naive
#: and aware datetimes in one conversation.
_TITLE_STAMP = re.compile(r"(\d{2}\.\d{2}\.\d{4})\s+(\d{2}:\d{2}:\d{2})")

_MEDIA_HREF = re.compile(r"^(?:photos|files|video_files|voice_messages|stickers|round_video_messages)/")

#: "#go_to_message12340" -> "message12340", so a reply's target is spelled the
#: same way as the ``id`` of the message it points at.
_REPLY_HREF = re.compile(r"^#go_to_(message[-\w]+)$")


def _classes(attrs: list[tuple[str, str | None]]) -> set[str]:
    for name, value in attrs:
        if name == "class":
            return set((value or "").split())
    return set()


class _MessageParser(HTMLParser):
    """Collects one ``ChatMessage`` per ``div.message`` in document order."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.messages: list[ChatMessage] = []
        self._last_sender = ""
        self._reset_message()
        # Depth counters rather than a tag stack: the only question at any point
        # is "am I inside the text div", and divs nest inside it (links, spans).
        self._depth = {"message": 0, "text": 0, "from_name": 0, "reply_to": 0}
        self._buffer: list[str] = []
        self._name: list[str] = []

    def _reset_message(self) -> None:
        self._stamp: datetime | None = None
        self._sender = ""
        self._joined = False
        self._service = False
        self._attachments: list[str] = []
        self._id = ""
        self._reply_to = ""

    def handle_starttag(self, tag: str, attrs) -> None:
        classes = _classes(attrs)
        if tag == "a":
            for name, value in attrs:
                if name != "href" or not value:
                    continue
                # Inside the reply block the link is the edge, not an
                # attachment; outside it, the media prefixes are the only
                # hrefs worth keeping.
                if self._depth["reply_to"]:
                    found = _REPLY_HREF.match(value)
                    if found:
                        self._reply_to = found.group(1)
                elif _MEDIA_HREF.match(value):
                    self._attachments.append(value)
        if tag != "div":
            return

        if "message" in classes:
            self._flush()
            self._reset_message()
            self._joined = "joined" in classes
            self._service = "service" in classes
            self._depth["message"] = 1
            for name, value in attrs:
                if name == "id" and value:
                    self._id = value
            return

        if self._depth["message"]:
            if "reply_to" in classes:
                self._depth["reply_to"] = 1
            elif "date" in classes:
                for name, value in attrs:
                    if name == "title" and value:
                        self._stamp = self._parse_title(value)
            elif "from_name" in classes:
                self._depth["from_name"] = 1
                self._name = []
            elif "text" in classes:
                self._depth["text"] = 1
                self._buffer = []
            elif self._depth["text"]:
                self._depth["text"] += 1

    def handle_endtag(self, tag: str) -> None:
        if tag != "div":
            return
        if self._depth["reply_to"]:
            self._depth["reply_to"] = 0
        elif self._depth["from_name"]:
            self._sender = "".join(self._name).strip()
            self._depth["from_name"] = 0
        elif self._depth["text"] > 1:
            self._depth["text"] -= 1
        elif self._depth["text"] == 1:
            self._depth["text"] = 0

    def handle_data(self, data: str) -> None:
        if self._depth["from_name"]:
            self._name.append(data)
        elif self._depth["text"]:
            self._buffer.append(data)

    def handle_startendtag(self, tag, attrs) -> None:
        if tag == "br" and self._depth["text"]:
            self._buffer.append("\n")

    @staticmethod
    def _parse_title(value: str) -> datetime | None:
        found = _TITLE_STAMP.search(value)
        if not found:
            return None
        try:
            return datetime.strptime(" ".join(found.groups()), "%d.%m.%Y %H:%M:%S")
        except ValueError:
            return None

    def _flush(self) -> None:
        if self._stamp is None:
            return
        sender = self._sender or (self._last_sender if self._joined else "")
        if sender:
            self._last_sender = sender
        text = "".join(self._buffer).strip()
        if not text and not self._attachments:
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
            )
        )

    def close(self) -> None:  # noqa: D102 - HTMLParser hook
        super().close()
        self._flush()
        self._reset_message()


def parse_html(raw: str) -> list[ChatMessage]:
    """Every message in one ``messages*.html``."""
    parser = _MessageParser()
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


def parse_export(directory: Path, name: str = "") -> ChatConversation:
    """Every message across a Telegram export directory, in time order."""
    directory = Path(directory)
    pages = sorted(directory.glob("messages*.html"), key=_page_order)
    messages: list[ChatMessage] = []
    for page in pages:
        messages.extend(parse_html(page.read_text(encoding="utf-8", errors="ignore")))
    messages.sort(key=lambda m: m.sent_at)
    return ChatConversation(name=name or directory.name, messages=messages)
