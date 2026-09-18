"""One-unit mailbox carrying the nested German quote that stalled a run.

Kept out of ``ALL_GROUPS`` / ``make testdata`` on purpose: the default corpus
is a coverage set, and this unit exists to reproduce one generation stall
without a 2599-unit archive. Materialise it with ``make quote-stall`` into
``.bench/quote-stall/``.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from email import message_from_bytes
from pathlib import Path

from email_to_disk.acquire.mail_exporter import extract_body_and_attachments
from email_to_disk.archive.storage import ArchiveStorage

from tests.fixtures.mailbox import build_eml

_TZ = timezone(timedelta(hours=1))

#: German opening quote, ASCII closing quote — the mix that cut a real
#: 8192-token generation inside a JSON string. Kept verbatim so a stall on
#: an unescaped ``"`` can be reproduced without the rest of the archive.
NESTED_TITLE = (
    "„Faszination Fastfood - warum wir es lieben und wie wir leckere "
    'Alternativen finden"'
)

_BODY = (
    "Hallo NAME_1,\n\n"
    "Ihre Buchung wurde bestätigt.\n\n"
    "Dienstname Beratungsgespräch\n"
    "Mit NAME_2\n"
    "Zeit Donnerstag, 5. September 2024 13:15 - 14:15\n\n"
    "Kostenfreier Impuls zum Tag der Käsepizza am 05. September von "
    f"13:00 - 13:30 Uhr {NESTED_TITLE} mit NAME_3.\n\n"
    "Viele Grüsse\n"
    "Die Buchungsstelle\n"
)


def write_quote_stall_mailbox(root: Path) -> Path:
    """Write a one-unit exported mailbox that contains ``NESTED_TITLE``."""
    root = Path(root)
    placed = datetime(2024, 8, 28, 15, 8)
    raw = build_eml(
        subject="Bestaetigt: Beratungsgespraech",
        sender="Buchungsstelle <booking@example.test>",
        to="NAME_1 <name1@example.test>",
        date=datetime(2024, 8, 28, 15, 8, tzinfo=_TZ),
        message_id="<synth-quote-stall@fixtures.email-to-disk.test>",
        body_text=_BODY,
    )
    storage = ArchiveStorage(root)
    unit_dir = storage.create_unit_dir(placed, "Bestaetigt: Beratungsgespraech", "186")
    (unit_dir / "email.eml").write_bytes(raw)
    extract_body_and_attachments(message_from_bytes(raw), unit_dir)
    return root
