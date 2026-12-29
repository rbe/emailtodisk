"""Writes the archive of `demo_story` into the demo folder (ADR-0002).

The demo folder is the test world of OrgMe and its subsystems. ``orgme/`` in it
is the data root of OrgMe, so ``orgme/emailtodisk/`` is the archive that
`corpus serve` reads in the pod. ``to-import/emailtodisk/`` holds files for an
import by hand, and ``emailtodisk-config.json`` the settings for this archive.

Mails are filed as an IMAP export files them, chats and documents go through
their importers, and `convert` reads the attachments. No step reaches the network or a model:
the analyses are written by hand, and `verify_analysis` checks each quote.

``python -m tests.fixtures.demo_data DIR`` or ``make demo-data`` writes it.
"""

from __future__ import annotations

import contextlib
import io
import json
import shutil
import sys
import tempfile
from dataclasses import replace
from datetime import date
from email import message_from_bytes
from pathlib import Path
from zoneinfo import ZoneInfo

from email_to_disk.acquire.chat.importer import run_chat_import
from email_to_disk.acquire.imap import write_export_metadata
from email_to_disk.acquire.importer import run_import
from email_to_disk.acquire.mail_exporter import extract_body_and_attachments
from email_to_disk.acquire.mime import extract_threading_headers
from email_to_disk.analysis import store
from email_to_disk.analysis.knowledge import knowledge_analysis
from email_to_disk.analysis.schema import (
    SCHEMA_VERSION,
    ActionItem,
    EmailAnalysis,
    Event,
    SourceRef,
)
from email_to_disk.analysis.verify import verify_analysis
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.archive.time_frame import DEFAULT_TIME_ZONE
from email_to_disk.archive.units import BODY_FILENAME, REGISTER_KNOWLEDGE, unit_register
from email_to_disk.convert.driver import run_extraction
from email_to_disk.index.build import build_index_for
from email_to_disk.index.people import MANUAL_PEOPLE_FILENAME
from email_to_disk.settings import ImapSettings, PipelineSettings
from tests.fixtures.ai_service import stored_prompt_id
from tests.fixtures.chat import write_chat_export
from tests.fixtures.demo_story import (
    OWNER,
    PEOPLE,
    DemoMail,
    DemoReading,
    DemoRecord,
    DemoStory,
)
from tests.fixtures.directory import DirectorySpec, write_directory
from tests.fixtures.documents import make_docx, make_scanned_pdf, make_xlsx
from tests.fixtures.mailbox import build_eml

#: OrgMe and reelbox use the same marker file for the same folder.
DEMO_MARKER_FILE = ".demo-data"
CONFIG_NAME = "emailtodisk-config.json"
FILES = Path(__file__).resolve().parent / "files"

_ACCOUNT = ImapSettings(server="imap.example.org", username=OWNER)
_ZONE = ZoneInfo(DEFAULT_TIME_ZONE)

#: The settings of README.md, "Transcribing audio", so make speech-model is enough.
_CONFIG = {
    "owner_addresses": [OWNER],
    "extraction": {
        "asr_model": "hf:ggerganov/whisper.cpp/ggml-large-v3-turbo.bin",
        "asr_vad_model": "hf:ggml-org/whisper-vad/ggml-silero-v6.2.0.bin",
        "asr_lang": "auto",
    },
}


class NotADemoFolder(ValueError):
    """The folder has files and no marker, so it can hold data of the owner."""


def write_demo_data(demo: Path, today: date) -> ArchiveStorage:
    """Write the demo folder of emailtodisk anew and return its archive."""
    archive, to_import = _prepare(demo)
    config = demo / CONFIG_NAME
    config.write_text(json.dumps(_CONFIG, indent=2) + "\n", encoding="utf-8")
    settings = PipelineSettings.resolve(
        config_file=config, env={}, overrides={"output_dir": str(archive)}
    )
    story = DemoStory(today)
    storage = ArchiveStorage(archive, zone=settings.time_zone)
    _write_mails(settings, storage, story)
    _import_sources(settings, story)
    run_extraction(settings)
    _write_analyses(settings, storage, story)
    _write_people(archive)
    build_index_for(settings, storage)
    _write_files_to_import(to_import, story)
    return storage


def _prepare(demo: Path) -> tuple[Path, Path]:
    """The two empty folders of emailtodisk in ``demo``, or `NotADemoFolder`."""
    marker = demo / DEMO_MARKER_FILE
    if demo.is_dir() and any(demo.iterdir()) and not marker.is_file():
        raise NotADemoFolder(
            f"{demo} has files and no {DEMO_MARKER_FILE}. It stays unchanged."
        )
    demo.mkdir(parents=True, exist_ok=True)
    marker.touch()
    folders = demo / "orgme" / "emailtodisk", demo / "to-import" / "emailtodisk"
    for folder in folders:
        if folder.exists():
            shutil.rmtree(folder)
        folder.mkdir(parents=True)
    return folders


def _write_mails(
    settings: PipelineSettings, storage: ArchiveStorage, story: DemoStory
) -> None:
    tree = settings.tree_for(_ACCOUNT, "INBOX").relative_to(settings.output_dir)
    for uid, mail in enumerate(story.mails(), start=1):
        _write_mail(storage, tree, uid, mail, story)


def _message_id(key: str) -> str:
    return f"<{key}@demo.example.org>" if key else ""


def _write_mail(
    storage: ArchiveStorage, tree: Path, uid: int, mail: DemoMail, story: DemoStory
) -> None:
    """One mail as ``import-imap`` files it."""
    sent_at = story.moment(mail.day, mail.at).replace(tzinfo=_ZONE)
    answered = _message_id(mail.answers)
    raw = build_eml(
        subject=mail.subject,
        sender=mail.sender,
        to=mail.to,
        date=sent_at,
        message_id=_message_id(mail.key),
        in_reply_to=answered or None,
        references=[answered] if answered else None,
        body_text=mail.body,
        body_html=mail.html,
        attachments=mail.attachments,
    )
    message = message_from_bytes(raw)
    unit = storage.create_unit_dir(sent_at, mail.subject, str(uid), tree=tree)
    (unit / "email.eml").write_bytes(raw)
    write_export_metadata(
        unit,
        uid,
        None,
        "INBOX",
        mail.subject,
        sent_at,
        False,
        extract_body_and_attachments(message, unit),
        threading=extract_threading_headers(message),
        account=OWNER,
        server=_ACCOUNT.server,
    )


def _import_sources(settings: PipelineSettings, story: DemoStory) -> None:
    """The chats and one handbook through the real importers."""
    with tempfile.TemporaryDirectory() as folder:
        sources = Path(folder)
        for chat in story.chats():
            run_chat_import(settings, write_chat_export(sources / chat.name, chat))
        handbook = DirectorySpec(
            files={
                "Arbeitsplatte/pflege.md": "# Pflege der Arbeitsplatte\n\n"
                "Die Eiche zweimal im Jahr ölen. Wasser sofort abwischen.\n",
                "Arbeitsplatte/masse.txt": "Länge 2,40 m, Tiefe 62 cm, Stärke 4 cm\n",
            }
        )
        run_import(
            settings,
            write_directory(sources / "Handbuch", handbook),
            register=REGISTER_KNOWLEDGE,
        )


def _write_analyses(
    settings: PipelineSettings, storage: ArchiveStorage, story: DemoStory
) -> None:
    prompt = stored_prompt_id(settings)
    units = [storage.load_unit(unit) for unit in storage.list_unit_dirs()]
    for reading in story.readings():
        # The next segment of a chat repeats the last lines, so the first unit counts.
        unit = next(u for u in units if u and reading.opening in u.body_text)
        analysis = _analysis(unit, reading, story, prompt)
        sources = {BODY_FILENAME: unit.body_text, **unit.documents}
        store.save(unit.unit_dir, verify_analysis(analysis, sources))
    for unit in units:
        metadata = ArchiveStorage.load_unit_metadata(unit.unit_dir) or {}
        if unit_register(metadata) == REGISTER_KNOWLEDGE:
            store.save(unit.unit_dir, knowledge_analysis(unit))


def _analysis(unit, reading: DemoReading, story: DemoStory, prompt: str):
    return EmailAnalysis(
        schema_version=SCHEMA_VERSION,
        message_uid=unit.uid,
        sent_at=unit.sent_at or unit.date_str,
        subject=unit.subject,
        language="German",
        participants=tuple(unit.header_participants()),
        gist=reading.gist,
        events=tuple(_event(record, story) for record in reading.records),
        action_items=tuple(_action_item(r, story) for r in reading.records if r.task),
        model="demo-data",
        generated_at=story.moment(0, "06:00").replace(tzinfo=_ZONE).isoformat(),
        inference_provider="demo-data",
        inference_host="127.0.0.1",
        inference_local=True,
        prompt_hash=prompt,
        folder=unit.unit_name,
    )


def _iso(record: DemoRecord, story: DemoStory) -> str | None:
    if record.day is None:
        return None
    moment = story.moment(record.day, record.at or "00:00")
    return f"{moment:%Y-%m-%dT%H:%M}" if record.at else f"{moment:%Y-%m-%d}"


def _event(record: DemoRecord, story: DemoStory) -> Event:
    event = Event(
        date=_iso(record, story),
        precision="minute" if record.at else "day",
        kind=record.kind,
        subtype="",
        description=record.description,
        actors=(record.actor,),
        source=SourceRef(file=record.file, quote=record.quote),
        confidence=0.95,
    )
    return replace(event, **record.outcome)


def _action_item(record: DemoRecord, story: DemoStory) -> ActionItem:
    return ActionItem(
        description=record.task,
        owner=record.owner,
        due=_iso(record, story),
        source=SourceRef(file=record.file, quote=record.quote),
    )


def _write_people(archive: Path) -> None:
    people = [
        {"name": name, "aliases": list(aliases)} for name, aliases in PEOPLE.items()
    ]
    (archive / MANUAL_PEOPLE_FILENAME).write_text(
        json.dumps({"people": people}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _write_files_to_import(folder: Path, story: DemoStory) -> None:
    """A chat with a voice message and a photo, and documents that need each reader."""
    chat = story.chat_to_import()
    export = write_chat_export(folder / chat.name, chat)
    media = {".opus": "demo-voice.opus", ".jpg": "demo-kitchen.jpg"}
    for line in chat.lines:
        for name in line.attachments:
            shutil.copyfile(FILES / media[Path(name).suffix], export / name)
    documents = folder / "Dokumente"
    documents.mkdir()
    (documents / "Mietvertrag Nachtrag.docx").write_bytes(
        make_docx(
            [
                "Die Mieter dürfen eine eigene Küche einbauen.",
                f"Der Nachtrag gilt ab dem {story.german(-30)}.",
            ],
            heading="Nachtrag zum Mietvertrag",
        )
    )
    (documents / "Brief gescannt.pdf").write_bytes(
        make_scanned_pdf(
            "Hausverwaltung Lindenhof\n\nSehr geehrter Alex Muster,\n"
            "der Parkplatz vor Haus 4 ist reserviert.\n"
            f"Die Reservierung gilt am {story.german(2)}.",
            font_size=36,
        )
    )
    (documents / "Zählerstände.xlsx").write_bytes(
        make_xlsx(
            [
                ["Datum", "Strom kWh", "Wasser m3"],
                [story.german(-60), 4120, 88.2],
                [story.german(-30), 4297, 91.0],
                [story.german(0), 4465, 93.7],
            ],
            sheet_name="Zähler",
        )
    )


def main(arguments: list[str]) -> int:
    if len(arguments) != 1:
        print("Usage: python -m tests.fixtures.demo_data FOLDER", file=sys.stderr)
        return 2
    steps = io.StringIO()
    try:
        with contextlib.redirect_stdout(steps):
            storage = write_demo_data(Path(arguments[0]), date.today())
    except NotADemoFolder as refused:
        print(f"demo-data: {refused}", file=sys.stderr)
        return 1
    except Exception:
        print(steps.getvalue(), file=sys.stderr)
        raise
    print(f"demo-data: emailtodisk has {len(storage.list_unit_dirs())} units.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
