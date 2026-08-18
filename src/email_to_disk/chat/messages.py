"""The format-neutral record every chat parser produces.

Deliberately small. A parser's job is to say who said what and when; deciding
what a *unit* is belongs to ``segmentation``, and turning bytes into text for
an attachment belongs to the extractor registry exactly as it does for mail
(see [feature 9](../../../docs/features/09-source-abstraction.md) - a Source
enumerates, segments, identifies and materialises, and owns no extraction).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


@dataclass(frozen=True)
class ChatMessage:
    """One line of a conversation.

    ``sender`` is empty for the notices an export inserts on its own behalf -
    "Messages are end-to-end encrypted", "X joined". They are kept rather than
    dropped: they carry timestamps that anchor the messages around them, and a
    reader deciding whether a gap is silence or an absence wants to see them.
    """

    sent_at: datetime
    sender: str
    text: str
    #: Filenames the message referred to, as written in the export. Not resolved
    #: to paths here - whether the file was included in the export at all is the
    #: importer's question, not the parser's.
    attachments: tuple[str, ...] = ()

    @property
    def is_system_note(self) -> bool:
        return not self.sender


@dataclass
class Conversation:
    """Every message of one chat, in the order the export gave them."""

    name: str
    messages: list[ChatMessage] = field(default_factory=list)

    @property
    def participants(self) -> tuple[str, ...]:
        """Everyone who said something, in order of first appearance.

        Ground truth in the same sense mail headers are: the export states who
        sent each line, so this is never left to the model (see schema 7's
        ``ParticipantSource``).
        """
        seen: list[str] = []
        for message in self.messages:
            if message.sender and message.sender not in seen:
                seen.append(message.sender)
        return tuple(seen)
