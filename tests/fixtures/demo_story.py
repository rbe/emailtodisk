"""The invented correspondence of the demo data: a new kitchen and a short trip.

Alex Muster owns the archive. Tom Berger builds the kitchen, Mia Sommer lives
with Alex, Petra Wolff is the tax adviser, and Lindenhof manages the house. The
demo data of rbe/finanzdesk tells the same story in the journal and in the
bookings, so the dates and amounts here must stay equal to those there. Each
date is a number of days from today, so the archive never looks old.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

from email_to_disk.analysis.schema import EventKind
from email_to_disk.archive.units import BODY_FILENAME

from tests.fixtures.chat import ChatExportSpec, ChatLine
from tests.fixtures.documents import make_corrupt_pdf, make_docx, make_text_pdf
from tests.fixtures.mailbox import Attachment

OWNER = "alex.muster@example.org"
ALEX = f"Alex Muster <{OWNER}>"
MIA = "Mia Sommer <mia.sommer@example.org>"
TOM = "Tom Berger <tom@tischlerei-berger.example>"
PETRA = "Petra Wolff <kanzlei@steuerberatung-wolff.example>"
LINDENHOF = "Hausverwaltung Lindenhof <service@lindenhof.example>"
HOLIDAY_FLAT = "Ferienwohnung Dünenblick <gast@duenenblick.example>"
TRAVEL_NEWS = "Reisefunk <news@reisefunk.example>"

#: ``people.json``: the first names that the owner added to two mail addresses.
PEOPLE = {
    "Alex Muster": (OWNER, "Alex"),
    "Mia Sommer": ("mia.sommer@example.org", "Mia"),
}


@dataclass(frozen=True)
class DemoMail:
    key: str
    day: int
    at: str
    sender: str
    to: str
    subject: str
    body: str | None
    answers: str = ""
    html: str | None = None
    attachments: tuple[Attachment, ...] = ()


@dataclass(frozen=True)
class DemoRecord:
    """One event as a model would have found it. ``quote`` is verbatim in ``file``."""

    kind: EventKind
    quote: str
    description: str
    actor: str
    day: int | None = None
    at: str = ""
    file: str = BODY_FILENAME
    outcome: dict = field(default_factory=dict)
    #: What the action item says when the record also is one, and who owns it.
    task: str = ""
    owner: str = ""


@dataclass(frozen=True)
class DemoReading:
    """The analysis of the one unit whose body holds ``opening``."""

    opening: str
    gist: str
    records: tuple[DemoRecord, ...] = ()


class DemoStory:
    """The mails, chats, and readings, dated from ``today``."""

    def __init__(self, today: date) -> None:
        self.today = today

    def moment(self, day: int, at: str) -> datetime:
        return datetime.combine(
            self.today + timedelta(days=day), time.fromisoformat(at)
        )

    def german(self, day: int) -> str:
        return f"{self.today + timedelta(days=day):%d.%m.%Y}"

    def mails(self) -> tuple[DemoMail, ...]:
        """The mailbox, oldest first."""
        return (*self._kitchen_mails(), *self._other_mails())

    def _kitchen_mails(self) -> tuple[DemoMail, ...]:
        offer = make_text_pdf(
            "Tischlerei Berger\nAngebot 2117\n\n"
            "Fronten in Salbeigruen, Arbeitsplatte aus Eiche\n"
            "Gesamtbetrag: 2.380,00 EUR\n"
            f"Das Angebot gilt bis zum {self.german(-22)}."
        )
        invoice = make_text_pdf(
            "Tischlerei Berger\nRechnung TB-117\n\n"
            "Gesamtbetrag: 2.380,00 EUR\n"
            f"Anzahlung 40 %: 952,00 EUR, zahlbar bis zum {self.german(-19)}\n"
            f"Restbetrag: 1.428,00 EUR, zahlbar bis zum {self.german(9)}"
        )
        return (
            DemoMail(
                "offer",
                -32,
                "16:40",
                TOM,
                ALEX,
                "Angebot für Ihre Küche",
                "Hallo Alex,\n\n"
                "danke für den Termin beim Aufmaß. Im Anhang ist unser Angebot über 2.380,00 €.\n"
                f"Es gilt bis zum {self.german(-22)}.\n\n"
                "Viele Grüße\nTom Berger\nTischlerei Berger",
                attachments=(Attachment("Angebot_2117.pdf", offer, "application/pdf"),),
            ),
            DemoMail(
                "accepted",
                -26,
                "09:05",
                ALEX,
                TOM,
                "Re: Angebot für Ihre Küche",
                "Hallo Tom,\n\n"
                "wir nehmen das Angebot an. Bitte schick uns die Rechnung für die Anzahlung.\n\n"
                "Viele Grüße\nAlex",
                answers="offer",
            ),
            DemoMail(
                "invoice",
                -26,
                "14:20",
                TOM,
                ALEX,
                "Rechnung TB-117",
                "Hallo Alex,\n\n"
                "vielen Dank für den Auftrag. Die Rechnung TB-117 ist im Anhang.\n"
                f"Bitte überweise die Anzahlung von 952,00 € bis zum {self.german(-19)}.\n\n"
                "Viele Grüße\nTom",
                answers="accepted",
                attachments=(
                    Attachment("Rechnung_TB-117.pdf", invoice, "application/pdf"),
                ),
            ),
            DemoMail(
                "deposit",
                -19,
                "08:30",
                TOM,
                ALEX,
                "Anzahlung ist da",
                "Hallo Alex,\n\n"
                "die Anzahlung von 952,00 € ist angekommen, danke.\n"
                "Ich bestelle jetzt das Holz.\n\nTom",
                answers="invoice",
            ),
            DemoMail(
                "fitting",
                -6,
                "11:15",
                TOM,
                f"{ALEX}, {MIA}",
                "Einbautermin",
                "Hallo ihr zwei,\n\n"
                f"wir bauen die Küche am {self.german(2)} um 07:30 Uhr ein.\n"
                "Bitte räumt die alten Schränke bis dahin aus.\n\nTom",
            ),
        )

    def _other_mails(self) -> tuple[DemoMail, ...]:
        booking = make_docx(
            [
                f"Anreise: {self.german(16)}, ab 15 Uhr",
                f"Abreise: {self.german(20)}, bis 10 Uhr",
                "Preis: 340,00 € für vier Nächte, zwei Personen",
            ],
            heading="Ferienwohnung Dünenblick",
        )
        return (
            DemoMail(
                "tax-meeting",
                -21,
                "10:00",
                PETRA,
                ALEX,
                "Termin zur Steuererklärung",
                "Guten Tag Alex Muster,\n\n"
                f"Ihr Termin zur Steuererklärung ist am {self.german(-14)} um 09:00 Uhr.\n\n"
                "Freundliche Grüße\nPetra Wolff",
            ),
            DemoMail(
                "tax-documents",
                -13,
                "15:45",
                PETRA,
                ALEX,
                "Fehlende Belege",
                "Guten Tag Alex Muster,\n\n"
                f"bitte senden Sie mir bis zum {self.german(-2)} die Belege der Handwerker.\n\n"
                "Freundliche Grüße\nPetra Wolff",
                answers="tax-meeting",
            ),
            DemoMail(
                "water",
                -8,
                "13:00",
                LINDENHOF,
                ALEX,
                "Wasser wird abgestellt",
                "Sehr geehrte Mieter,\n\n"
                f"am {self.german(1)} ist das Wasser von 09:00 bis 12:00 Uhr abgestellt.\n"
                "Der Aushang ist im Anhang.\n\nHausverwaltung Lindenhof",
                attachments=(
                    # Damaged on purpose: the archive has to say so.
                    Attachment("Aushang.pdf", make_corrupt_pdf(), "application/pdf"),
                ),
            ),
            DemoMail(
                "parking",
                -5,
                "18:10",
                ALEX,
                LINDENHOF,
                "Parkplatz für den Tischler",
                "Guten Tag,\n\n"
                f"können Sie für den {self.german(2)} den Parkplatz vor Haus 4 freihalten?\n\n"
                "Viele Grüße\nAlex Muster",
            ),
            DemoMail(
                "newsletter",
                -4,
                "06:00",
                TRAVEL_NEWS,
                ALEX,
                "Der Frühling am Meer",
                None,
                html="<html><body><h1>Der Frühling am Meer</h1>"
                "<p>Leere Strände, <b>kalter Wind</b> &amp; heißer Tee.</p>"
                '<p><a href="https://example.com/abmelden">Abmelden</a></p></body></html>',
            ),
            DemoMail(
                "holiday-flat",
                -3,
                "12:00",
                HOLIDAY_FLAT,
                f"{MIA}, {ALEX}",
                "Ihre Anfrage",
                "Hallo Mia Sommer,\n\n"
                "die Wohnung ist frei. Wir reservieren sie für drei Tage.\n"
                "Alles Weitere steht im Anhang.\n\nIhr Team vom Dünenblick",
                attachments=(
                    Attachment(
                        "Reservierung.docx",
                        booking,
                        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    ),
                ),
            ),
            DemoMail(
                "tax-reminder",
                -1,
                "09:20",
                PETRA,
                ALEX,
                "Erinnerung: Fehlende Belege",
                "Guten Tag Alex Muster,\n\n"
                "mir fehlt noch die Rechnung der Tischlerei. "
                f"Bitte schicken Sie sie bis zum {self.german(4)}.\n\n"
                "Freundliche Grüße\nPetra Wolff",
                answers="tax-documents",
            ),
        )

    def chats(self) -> tuple[ChatExportSpec, ...]:
        """A WhatsApp chat with Mia and a Telegram group with replies."""
        return (
            ChatExportSpec(
                name="Mia Sommer",
                kind="whatsapp",
                lines=(
                    ChatLine(
                        self.moment(-9, "12:02"),
                        "Mia",
                        "Buchst du die Unterkunft an der Ostsee oder ich?",
                    ),
                    ChatLine(
                        self.moment(-9, "12:09"),
                        "Alex",
                        "Mach du das bitte. Bis 90 € pro Nacht ist gut",
                    ),
                    ChatLine(
                        self.moment(-9, "12:11"), "Mia", "Ok, ich schreibe heute hin 👍"
                    ),
                    ChatLine(
                        self.moment(-3, "13:30"),
                        "Mia",
                        "Der Dünenblick ist frei, 340 € für vier Nächte",
                    ),
                    ChatLine(self.moment(-3, "13:34"), "Alex", "Super, nehmen wir!"),
                ),
            ),
            ChatExportSpec(
                name="Küche Einbau",
                kind="telegram",
                lines=(
                    ChatLine(
                        self.moment(-2, "17:00"),
                        "Tom",
                        "Welche Griffe wollt ihr: schwarz oder Messing?",
                        message_id="message1",
                    ),
                    ChatLine(
                        self.moment(-2, "17:06"),
                        "Mia",
                        "Wir nehmen die schwarzen Griffe",
                        message_id="message2",
                        reply_to="message1",
                    ),
                    ChatLine(
                        self.moment(-2, "17:08"),
                        "Tom",
                        "Gut, ich bringe sie mit",
                        message_id="message3",
                        reply_to="message2",
                    ),
                ),
            ),
        )

    def readings(self) -> tuple[DemoReading, ...]:
        """The analyses. The mails "Ihre Anfrage", "Der Frühling am Meer", and
        "Erinnerung: Fehlende Belege" have none, so a model run has work to do."""
        return (*self._kitchen_readings(), *self._other_readings())

    def _kitchen_readings(self) -> tuple[DemoReading, ...]:
        return (
            DemoReading(
                "danke für den Termin beim Aufmaß",
                "Tom Berger schickt das Angebot für die Küche über 2.380,00 €.",
                (
                    DemoRecord(
                        EventKind.COMMITMENT,
                        "Im Anhang ist unser Angebot über 2.380,00 €.",
                        "Tom Berger bietet die Küche für 2.380,00 € an.",
                        "Tom Berger",
                        -32,
                    ),
                    DemoRecord(
                        EventKind.DEADLINE,
                        f"Das Angebot gilt bis zum {self.german(-22)}.",
                        "Das Angebot der Tischlerei läuft ab.",
                        "Tischlerei Berger",
                        -22,
                        file="Angebot_2117.pdf.md",
                    ),
                ),
            ),
            DemoReading(
                "wir nehmen das Angebot an",
                "Alex Muster nimmt das Angebot der Tischlerei an.",
                (
                    DemoRecord(
                        EventKind.DECISION,
                        "wir nehmen das Angebot an.",
                        "Alex Muster nimmt das Angebot für die Küche an.",
                        "Alex Muster",
                        -26,
                        outcome={"decision_outcome": "accepted"},
                    ),
                    DemoRecord(
                        EventKind.REQUEST,
                        "Bitte schick uns die Rechnung für die Anzahlung.",
                        "Alex Muster bittet um die Rechnung für die Anzahlung.",
                        "Alex Muster",
                        -26,
                    ),
                ),
            ),
            DemoReading(
                "vielen Dank für den Auftrag",
                "Tom Berger schickt die Rechnung TB-117 und bittet um die Anzahlung.",
                (
                    DemoRecord(
                        EventKind.PAYMENT,
                        f"Bitte überweise die Anzahlung von 952,00 € bis zum {self.german(-19)}.",
                        "Die Anzahlung der Rechnung TB-117 ist fällig.",
                        "Tom Berger",
                        -19,
                        outcome=_owed_to_sender(952.0),
                        task="Anzahlung der Rechnung TB-117 überweisen",
                        owner="Alex Muster",
                    ),
                    DemoRecord(
                        EventKind.PAYMENT,
                        f"Restbetrag: 1.428,00 EUR, zahlbar bis zum {self.german(9)}",
                        "Der Restbetrag der Rechnung TB-117 ist fällig.",
                        "Tischlerei Berger",
                        9,
                        file="Rechnung_TB-117.pdf.md",
                        outcome=_owed_to_sender(1428.0),
                        task="Restbetrag der Rechnung TB-117 überweisen",
                        owner="Alex Muster",
                    ),
                ),
            ),
            DemoReading(
                "ist angekommen, danke",
                "Tom Berger bestätigt die Anzahlung und bestellt das Holz.",
                (
                    DemoRecord(
                        EventKind.PAYMENT,
                        "die Anzahlung von 952,00 € ist angekommen, danke.",
                        "Die Anzahlung der Rechnung TB-117 ist bezahlt.",
                        "Tom Berger",
                        -19,
                        outcome={**_owed_to_sender(952.0), "payment_state": "paid"},
                    ),
                    DemoRecord(
                        EventKind.COMMITMENT,
                        "Ich bestelle jetzt das Holz.",
                        "Tom Berger bestellt das Holz für die Küche.",
                        "Tom Berger",
                        -19,
                    ),
                ),
            ),
            DemoReading(
                "wir bauen die Küche am",
                "Tom Berger nennt den Termin für den Einbau der Küche.",
                (
                    DemoRecord(
                        EventKind.APPOINTMENT,
                        f"wir bauen die Küche am {self.german(2)} um 07:30 Uhr ein.",
                        "Einbau der Küche",
                        "Tom Berger",
                        2,
                        "07:30",
                    ),
                    DemoRecord(
                        EventKind.REQUEST,
                        "Bitte räumt die alten Schränke bis dahin aus.",
                        "Tom Berger bittet, die alten Schränke auszuräumen.",
                        "Tom Berger",
                        2,
                        task="Alte Schränke ausräumen",
                        owner="Alex Muster",
                    ),
                ),
            ),
            DemoReading(
                "Welche Griffe wollt ihr",
                "Mia wählt schwarze Griffe, und Tom bringt sie mit.",
                (
                    DemoRecord(
                        EventKind.DECISION,
                        "Wir nehmen die schwarzen Griffe",
                        "Mia wählt die schwarzen Griffe.",
                        "Mia",
                        -2,
                        outcome={"decision_outcome": "accepted"},
                    ),
                    DemoRecord(
                        EventKind.COMMITMENT,
                        "Gut, ich bringe sie mit",
                        "Tom bringt die Griffe mit.",
                        "Tom",
                        -2,
                    ),
                ),
            ),
        )

    def _other_readings(self) -> tuple[DemoReading, ...]:
        return (
            DemoReading(
                "Ihr Termin zur Steuererklärung ist am",
                "Petra Wolff nennt den Termin zur Steuererklärung.",
                (
                    DemoRecord(
                        EventKind.APPOINTMENT,
                        f"Ihr Termin zur Steuererklärung ist am {self.german(-14)} um 09:00 Uhr.",
                        "Termin zur Steuererklärung",
                        "Petra Wolff",
                        -14,
                        "09:00",
                    ),
                ),
            ),
            DemoReading(
                "die Belege der Handwerker",
                "Petra Wolff bittet um die Belege der Handwerker.",
                (
                    DemoRecord(
                        EventKind.REQUEST,
                        f"bitte senden Sie mir bis zum {self.german(-2)} die Belege der Handwerker.",
                        "Petra Wolff bittet um die Belege der Handwerker.",
                        "Petra Wolff",
                        -2,
                        task="Belege der Handwerker an Petra Wolff schicken",
                        owner="Alex Muster",
                    ),
                ),
            ),
            DemoReading(
                "ist das Wasser von",
                "Die Hausverwaltung kündigt an, dass das Wasser abgestellt wird.",
                (
                    DemoRecord(
                        EventKind.OTHER,
                        f"am {self.german(1)} ist das Wasser von 09:00 bis 12:00 Uhr abgestellt.",
                        "Das Wasser ist abgestellt.",
                        "Hausverwaltung Lindenhof",
                        1,
                        "09:00",
                        outcome={"subtype": "Störung"},
                    ),
                ),
            ),
            DemoReading(
                "den Parkplatz vor Haus 4",
                "Alex Muster bittet die Hausverwaltung um einen freien Parkplatz.",
                (
                    DemoRecord(
                        EventKind.REQUEST,
                        f"können Sie für den {self.german(2)} den Parkplatz vor Haus 4 freihalten?",
                        "Alex Muster bittet um den Parkplatz vor Haus 4.",
                        "Alex Muster",
                        2,
                    ),
                ),
            ),
            DemoReading(
                "Buchst du die Unterkunft",
                "Mia bucht die Unterkunft an der Ostsee.",
                (
                    DemoRecord(
                        EventKind.COMMITMENT,
                        "Ok, ich schreibe heute hin",
                        "Mia fragt die Unterkunft an der Ostsee an.",
                        "Mia",
                        -9,
                        task="Unterkunft an der Ostsee anfragen",
                        owner="Mia",
                    ),
                ),
            ),
        )

    def chat_to_import(self) -> ChatExportSpec:
        """A WhatsApp export with a voice message and a photo, for an import by hand."""
        voice = f"00000003-AUDIO-{self.moment(-1, '16:05'):%Y-%m-%d-%H-%M-%S}.opus"
        photo = f"00000004-PHOTO-{self.moment(-1, '16:06'):%Y-%m-%d-%H-%M-%S}.jpg"
        return ChatExportSpec(
            name="WhatsApp Chat - Tom Berger",
            kind="whatsapp",
            lines=(
                ChatLine(self.moment(-1, "16:01"), "Alex", "Wann genau kommt ihr?"),
                ChatLine(
                    self.moment(-1, "16:04"), "Tom", "Ich spreche es dir kurz drauf"
                ),
                ChatLine(self.moment(-1, "16:05"), "Tom", "", attachments=(voice,)),
                ChatLine(
                    self.moment(-1, "16:06"),
                    "Tom",
                    "So sieht es dann aus",
                    attachments=(photo,),
                ),
                ChatLine(self.moment(-1, "16:10"), "Alex", "Danke, ist ausgeräumt!"),
            ),
        )


def _owed_to_sender(amount: float) -> dict:
    return {
        "amount": amount,
        "currency": "EUR",
        "payment_direction": "sender_receives",
        "payment_state": "due",
    }
