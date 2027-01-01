"""The format-neutral record every chat parser produces.

Deliberately small. A parser's job is to say who said what and when; deciding
what a *unit* is belongs to ``segmentation``, and turning bytes into text for
an attachment belongs to the extractor registry exactly as it does for mail
(see feature 9 - a Source
enumerates, segments, identifies and materialises, and owns no extraction).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta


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
    #: The name to store each of ``attachments`` under, in the same order, where
    #: the export states one that its own file name does not show (Signal names a
    #: file by its digest). Empty: each file keeps the name it has in the export.
    attachment_names: tuple[str, ...] = ()
    #: The export's own identifier for this message, verbatim. Telegram states
    #: one; WhatsApp's `_chat.txt` has none, and one is never invented - the
    #: same rule `threads.py` applies to a missing `Message-ID`, and for the
    #: same reason: a synthesised id would create a second, incompatible notion
    #: of "the same message".
    message_id: str = ""
    #: Further ids that another export of the same account can state for this
    #: message, because it knows the sender by another key (Signal).
    other_ids: tuple[str, ...] = ()
    #: The `message_id` this message was a reply to, when the export says so.
    #: A *stated* fact, never inferred: see
    #: feature 33
    #: for why the identical-looking WhatsApp case is deliberately left empty.
    reply_to: str = ""
    #: Who wrote a forwarded message originally, as the export names them.
    #: ``sender`` stays the person who posted the forward *in this chat*: that
    #: is who chose to say it here, and who a reader of this conversation
    #: heard it from. The author is recorded beside them rather than instead
    #: of them, and is not a participant - they took no part in this chat.
    #: Telegram states it; WhatsApp's `_chat.txt` does not mark a forward at
    #: all, so there it is always empty.
    forwarded_from: str = ""
    #: Whether the export gave this message's time to the second. Telegram's
    #: title always does, WhatsApp's iOS form does and its Android forms do not
    #: (their ``sent_at`` then has second 0, which says nothing). Not part of a
    #: message's equality: it describes the export's precision, not the message.
    second_stated: bool = field(default=False, compare=False)

    @property
    def stated_ids(self) -> tuple[str, ...]:
        return (self.message_id, *self.other_ids) if self.message_id else ()

    @property
    def is_system_note(self) -> bool:
        return not self.sender


@dataclass(frozen=True)
class Speaker:
    """One person of a chat whose export states an id for each person."""

    name: str
    #: Digests of what the app knows this person by, the strongest first.
    keys: tuple[str, ...] = ()
    is_owner: bool = False


@dataclass
class ChatConversation:
    """Every message of one chat, in the order the export gave them."""

    name: str
    messages: list[ChatMessage] = field(default_factory=list)
    #: Which app exported it (``archive.layout.WHATSAPP``, ``TELEGRAM``, ``SIGNAL``), set by
    #: the parser that recognised the export. It decides the tree a new burst is
    #: filed under, so a conversation nobody parsed has none and cannot be filed.
    platform: str = ""
    #: Digests of what the app itself knows this chat by, the strongest first: an
    #: account id, a group key. Only an export of a whole account states them, and
    #: ``account_import`` finds the stored chat by them. Empty for every other export.
    account_keys: tuple[str, ...] = ()
    #: What ``conversation_fingerprint`` is for such a chat: one of ``account_keys``
    #: instead of a digest of its opening, which an edit or a new name changes.
    stated_fingerprint: str = ""
    #: Who ``ChatMessage.sender`` is. The parser names a person by the id that the
    #: export uses, and ``account_import`` puts the name of this chat there.
    speakers: dict[str, Speaker] = field(default_factory=dict)
    #: The silence that cuts such a chat into bursts, kept from its first import.
    threshold: timedelta | None = None

    @property
    def participants(self) -> tuple[str, ...]:
        """Everyone who said something, in order of first appearance.

        Ground truth in the same sense mail headers are: the export states who
        sent each line, so this is never left to the model (see schema 7's
        ``ParticipantSource``). A forwarded message's author is not included:
        naming them here would put someone in the conversation who never
        wrote in it.
        """
        seen: list[str] = []
        for message in self.messages:
            if message.sender and message.sender not in seen:
                seen.append(message.sender)
        return tuple(seen)

    @property
    def states_replies(self) -> bool:
        """Does this export record reply structure at all?

        The honest split of feature 33: Telegram says which message a reply
        answers, WhatsApp flattens the quote into ordinary text with nothing
        marking it. A caller reporting on reply coverage needs to tell "no
        replies in this conversation" from "this format cannot express one".
        """
        return any(m.reply_to for m in self.messages)
