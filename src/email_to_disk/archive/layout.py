"""Where each import kind files its units: ``<source>/<stream>/<YYYY-MM-DD>/<unit>/``.

Mail has had this shape since wave 92 - ``<account>/<folder>/``, from
``PipelineSettings.tree_for``. Every other import wrote day folders at the
archive root, so a chat, a scanned letter and a web page shared ``2024-03-01/``
and nothing in the path said where any of them came from. Now each kind has a
first-level directory of its own and the stream it came from below that:

| import | tree |
|---|---|
| ``import-imap`` | ``<account>/<folder>/`` |
| ``import-chat`` (WhatsApp) | ``whatsapp/<conversation>/`` |
| ``import-chat`` (Telegram) | ``telegram/<chat>/`` |
| ``import-chat`` (Signal) | ``signal/<chat>/`` |
| ``import-chat`` (Messages of a Mac) | ``messages/<chat>/`` |
| a chat whose platform nothing settles | ``chat/<conversation>/`` |
| ``import-files --from DIR`` | ``files/<DIR's name>/`` |
| ``import-url URL`` | ``web/<URL's host>/`` |

``chat/`` claims nothing about the platform: it is where ``corpus nest`` files
a conversation an older import left at the root when no evidence says which
messenger it came from, or the evidence disagrees. Once the platform is
settled, ``nest`` moves it on to ``whatsapp/`` or ``telegram/``.

The first-level names are reserved: an IMAP account whose directory would be
one of them would share it with that import kind, so it is refused.

**No ``_`` above a unit.** ``iter_unit_dirs`` recognises a unit folder by the
underscore in its name and stops descending there, so a conversation called
``Anna_Müller`` filed as-is would hide every unit below it. Unlike an account
slug, a source name keeps its letters (``Müller``, not ``M-ller``): the account
rule is older than this module and changing it would move every archive.
"""

from __future__ import annotations

from pathlib import Path
import re
import unicodedata
from urllib.parse import urlsplit

WHATSAPP = "whatsapp"
TELEGRAM = "telegram"
SIGNAL = "signal"
MESSAGES = "messages"
CHAT = "chat"
FILES = "files"
WEB = "web"

#: The messengers that ``corpus nest`` tells apart. Signal and Messages are not among them: their
#: import came later and has always filed a unit in its own tree.
CHAT_PLATFORMS = (WHATSAPP, TELEGRAM)

#: First-level directories that belong to an import kind, never to an IMAP account.
RESERVED = frozenset({WHATSAPP, TELEGRAM, SIGNAL, MESSAGES, CHAT, FILES, WEB})

#: Long enough for a conversation title, short enough that the day and unit
#: folders below it still fit a path limit.
MAX_SLUG_LENGTH = 60

_NOT_KEPT = re.compile(r"[^\w.-]|_")
_DASHES = re.compile(r"-{2,}")


def source_slug(name: str, fallback: str) -> str:
    """A directory name for a source or a stream: readable, and never a unit's.

    Letters and digits of any script, ``.`` and ``-`` are kept; anything else -
    ``_``, spaces, separators, punctuation - becomes ``-``, and runs of ``-``
    collapse. NFC, so a name typed on macOS and one read from an export are
    the same directory. Leading dots are stripped (a hidden directory is never
    walked) and so are trailing ones. ``fallback`` is used when nothing is left.
    """
    text = unicodedata.normalize("NFC", name or "")
    slug = _DASHES.sub("-", _NOT_KEPT.sub("-", text)).strip("-.")
    slug = slug[:MAX_SLUG_LENGTH].rstrip("-.")
    return slug or fallback


def is_reserved(directory_name: str) -> bool:
    """Whether a first-level directory name belongs to an import kind.

    Compared without case: on a case-insensitive file system ``Web/`` and
    ``web/`` are one directory.
    """
    return directory_name.casefold() in RESERVED


def chat_tree(platform: str, conversation: str) -> Path:
    """``whatsapp/<conversation>``, ``telegram/<chat>`` and so on, relative to the archive."""
    if platform not in (*CHAT_PLATFORMS, SIGNAL, MESSAGES):
        raise ValueError(f"Not a chat platform: {platform!r}")
    return Path(platform) / source_slug(conversation, "conversation")


def unsettled_chat_tree(conversation: str) -> Path:
    """``chat/<conversation>``: a conversation whose platform is not settled yet."""
    return Path(CHAT) / source_slug(conversation, "conversation")


def files_tree(source_name: str) -> Path:
    """``files/<source>``: the name of the directory ``import-files`` read from."""
    return Path(FILES) / source_slug(source_name, "import")


def web_tree(url: str) -> Path:
    """``web/<host>``: the host the operator asked for, lower-cased, without a port."""
    host = urlsplit(url or "").hostname or ""
    return Path(WEB) / source_slug(host, "page")
