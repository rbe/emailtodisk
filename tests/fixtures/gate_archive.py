"""The archive feature 42's build-time gate is measured on.

The page (§4, *Build time is a gate*) names its contents: ``make testdata``'s
mail, the chat fixtures repeated to at least 10,000 units, knowledge units, and
sidecars written directly as files, so no ``convert`` and no engine runs.
Everything goes through the real importers, called as the tests call them;
nothing reaches the network or a model.

An archive with no ``analysis.json`` is the worst case for the gate and not the
archive it describes. Here every mail and knowledge unit is analysed, and a
share of the chat units (``chat_share``, half by default): summarize costs one
model call per chat unit, so a 10,000-unit chat import is analysed over days,
while mail is what the archive is summarized for first and a knowledge unit
costs no call at all. The records are hand-made, as ``tests/test_index_query.py``
makes them: each cites a verbatim span of the file it names.

``python -m tests.fixtures.gate_archive [DIR]`` writes it, by default into
``.bench/gate/``. It refuses a directory that is not empty and deletes nothing.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import math
import os
import random
import re
from dataclasses import dataclass, replace
from datetime import timedelta
from pathlib import Path

from email_to_disk.acquire.chat.importer import run_chat_import
from email_to_disk.acquire.importer import run_import
from email_to_disk.analysis import store
from email_to_disk.analysis.knowledge import knowledge_analysis
from email_to_disk.analysis.schema import (
    SCHEMA_VERSION,
    ActionItem,
    EmailAnalysis,
    Event,
    EventKind,
    SourceRef,
)
from email_to_disk.analysis.verify import quote_occurs
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.archive.units import BODY_FILENAME, REGISTER_KNOWLEDGE, unit_register
from email_to_disk.index.build import current_prompt_id
from email_to_disk.settings import PipelineSettings
from tests.fixtures.chat import (
    COVERAGE_SPECS,
    ChatExportSpec,
    ChatLine,
    write_chat_export,
)
from tests.fixtures.directory import DirectorySpec, write_directory
from tests.fixtures.documents import make_text_pdf
from tests.fixtures.mailbox import build_mailbox

DEFAULT_HOME = Path(".bench/gate")
DEFAULT_CHAT_UNITS = 10_000
DEFAULT_KNOWLEDGE_UNITS = 200
DEFAULT_CHAT_SHARE = 0.5

#: Copies of one conversation lie this far apart: past the 24-hour ceiling on
#: the silence threshold and the 3-day span cap, so each copy is its own unit.
_COPY_SPACING = timedelta(days=4)
_GENERATED_AT = "2024-06-01T00:00:00+00:00"
_MODEL = "gate-fixture"
_KNOWLEDGE_MTIME = 1_717_232_400  # 2024-06-01 09:00 UTC

#: What ``convert`` would have written a sidecar for. A zero-byte file and a
#: truncated PDF fail conversion, so they get none.
_CONVERTIBLE = frozenset(
    {
        ".pdf",
        ".docx",
        ".doc",
        ".xlsx",
        ".odt",
        ".rtf",
        ".jpg",
        ".jpeg",
        ".png",
        ".tif",
        ".tiff",
    }
)
_AUDIO = frozenset({".ogg", ".opus", ".mp3", ".m4a"})
_NOT_INPUTS = frozenset(
    {"email.eml", BODY_FILENAME, "message_body.html", "unit_metadata.json"}
)

_SUBJECTS = (
    "Abrechnung",
    "Termin",
    "Vertrag",
    "Lieferung",
    "Nachweis",
    "Antrag",
    "Rückfrage",
)
_VERBS = (
    "bestätigt",
    "verschiebt",
    "prüft",
    "übersendet",
    "fordert",
    "erläutert",
    "berechnet",
)
_OBJECTS = (
    "die Nebenkostenabrechnung",
    "den Termin in der Straße am Markt",
    "die Rechnung 4711/23",
    "das unterschriebene Formular",
    "die Zahlungserinnerung",
    "den geänderten Lieferplan",
    "die Kündigungsfrist",
)
_PEOPLE = (
    "Frau Vogt",
    "Herr Krüger",
    "die Hausverwaltung",
    "das Büro",
    "Frau Aydin",
    "Herr Lindner",
)

_CHAT_LINE = re.compile(r"^\[[^\]]+\] (?P<who>[^:(]+?)(?: \([^)]*\))?: (?P<text>.+)$")
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+|\n+")


@dataclass(frozen=True)
class GateArchive:
    root: Path
    mail_units: int
    chat_units: int
    knowledge_units: int
    analysed: dict[str, int]
    sidecars: int
    events: int
    action_items: int

    @property
    def units(self) -> int:
        return self.mail_units + self.chat_units + self.knowledge_units


def build_gate_archive(
    root: Path,
    *,
    chat_units: int = DEFAULT_CHAT_UNITS,
    knowledge_units: int = DEFAULT_KNOWLEDGE_UNITS,
    chat_share: float = DEFAULT_CHAT_SHARE,
) -> GateArchive:
    """Write the gate's archive to ``root/archive``; the exports go to ``root/sources``.

    The sources sit outside the archive: ``list_unit_dirs`` would walk a source
    folder left in the tree as a unit. Deterministic for given arguments,
    except ``unit_metadata.json``'s ``source_path``, which records where the
    exports were written.
    """
    root = Path(root)
    if root.exists() and any(root.iterdir()):
        raise FileExistsError(
            f"{root} is not empty; the gate archive is written into a fresh directory."
        )
    archive, sources = root / "archive", root / "sources"
    settings = PipelineSettings.resolve(
        config_file=None, env={}, overrides={"output_dir": str(archive)}
    )
    storage = ArchiveStorage(archive)

    with contextlib.redirect_stdout(io.StringIO()):
        build_mailbox(archive)
        _import_chat(settings, storage, sources / "chat", chat_units)
        run_import(
            settings,
            _knowledge_source(sources / "knowledge", knowledge_units),
            register=REGISTER_KNOWLEDGE,
        )

    # Stamped as `summarize` stamps it, so the index reads the records as current.
    prompt = current_prompt_id(settings) or ""
    counts = {"mail": 0, "chat": 0, "knowledge": 0}
    analysed = {"mail": 0, "chat": 0, "knowledge": 0}
    sidecars = events = items = 0
    chat_seen = 0
    for unit_dir in storage.list_unit_dirs():
        metadata = ArchiveStorage.load_unit_metadata(unit_dir) or {}
        kind = _kind(unit_dir, metadata)
        counts[kind] += 1
        sidecars += _write_sidecars(unit_dir, kind)
        if kind == "chat":
            take = math.floor((chat_seen + 1) * chat_share) > math.floor(
                chat_seen * chat_share
            )
            chat_seen += 1
            if not take:
                continue
        ctx = storage.load_unit(unit_dir)
        if ctx is None:
            continue
        analysis = (
            replace(knowledge_analysis(ctx), generated_at=_GENERATED_AT)
            if kind == "knowledge"
            else _analysis(ctx, kind, prompt)
        )
        store.save(unit_dir, analysis)
        analysed[kind] += 1
        events += len(analysis.events)
        items += len(analysis.action_items)

    return GateArchive(
        root=archive,
        mail_units=counts["mail"],
        chat_units=counts["chat"],
        knowledge_units=counts["knowledge"],
        analysed=analysed,
        sidecars=sidecars,
        events=events,
        action_items=items,
    )


def _kind(unit_dir: Path, metadata: dict) -> str:
    if unit_register(metadata) == REGISTER_KNOWLEDGE:
        return "knowledge"
    if metadata.get("kind") == "chat":
        return "chat"
    return "mail"


def _import_chat(
    settings: PipelineSettings, storage: ArchiveStorage, sources: Path, target: int
) -> None:
    """Each coverage conversation, its lines repeated ``copies`` times, one import each.

    A round adds every conversation once more under a new name until the
    archive holds ``target`` chat units; one round is enough when each copy
    is one unit, as it is today.
    """
    copies = math.ceil(target / len(COVERAGE_SPECS))
    made, round_no = 0, 0
    while made < target:
        round_no += 1
        for spec in COVERAGE_SPECS:
            repeated = _repeat(spec, copies, round_no)
            before = len(storage.list_unit_dirs()) if storage.base_path.exists() else 0
            run_chat_import(
                settings, write_chat_export(sources / repeated.name, repeated)
            )
            made += len(storage.list_unit_dirs()) - before


def _repeat(spec: ChatExportSpec, copies: int, round_no: int) -> ChatExportSpec:
    """``spec``'s lines ``copies`` times, ``_COPY_SPACING`` apart, Telegram ids kept unique."""
    lines: list[ChatLine] = []
    for copy in range(copies):
        shift = _COPY_SPACING * copy
        ids = {
            line.message_id: f"message{copy * 100 + n + 1}"
            for n, line in enumerate(spec.lines)
            if line.message_id
        }
        for line in spec.lines:
            lines.append(
                replace(
                    line,
                    sent_at=line.sent_at + shift,
                    message_id=ids.get(line.message_id, ""),
                    reply_to=ids.get(line.reply_to, ""),
                )
            )
    name = spec.name if round_no == 1 else f"{spec.name} {round_no}"
    return replace(spec, name=name, lines=tuple(lines))


def _knowledge_source(directory: Path, units: int) -> Path:
    """One folder per unit: a Markdown page, a raw note, and a text PDF (its sidecar comes later)."""
    files: dict[str, str] = {}
    for n in range(units):
        rng = random.Random(f"knowledge-{n}")
        folder = f"Handbuch_{n:04d}"
        files[f"{folder}/kapitel.md"] = f"# Kapitel {n}\n\n" + _prose(rng, paragraphs=4)
        files[f"{folder}/notizen.txt"] = _prose(rng, paragraphs=1)
    write_directory(directory, DirectorySpec(files=files))
    for n in range(units):
        text = _prose(random.Random(f"merkblatt-{n}"), paragraphs=1)
        (directory / f"Handbuch_{n:04d}" / "merkblatt.pdf").write_bytes(
            make_text_pdf(text)
        )
    # A directory unit is dated by its newest mtime; pinned so the folder names repeat.
    for path in directory.rglob("*"):
        os.utime(path, (_KNOWLEDGE_MTIME, _KNOWLEDGE_MTIME))
    return directory


def _write_sidecars(unit_dir: Path, kind: str) -> int:
    """A ``<file>.md`` beside each input ``convert`` would have converted."""
    written = 0
    for path in sorted(unit_dir.iterdir()):
        suffix = path.suffix.lower()
        if (
            not path.is_file()
            or path.name in _NOT_INPUTS
            or suffix not in _CONVERTIBLE | _AUDIO
        ):
            continue
        data = path.read_bytes()
        if not data or (data.startswith(b"%PDF") and b"%%EOF" not in data):
            continue
        rng = random.Random(f"{unit_dir.name}/{path.name}")
        if suffix in _AUDIO:
            text = _sentence(rng) + " " + _sentence(rng)
        elif kind == "chat":
            text = _sentence(rng)
        else:
            # Roughly as long as the text a real conversion of the file would give.
            text = _prose(
                rng, paragraphs=max(rng.randint(2, 5), min(60, len(data) // 2000))
            )
        (unit_dir / f"{path.name}.md").write_text(text + "\n", encoding="utf-8")
        written += 1
    return written


def _sentence(rng: random.Random) -> str:
    day, month = rng.randint(1, 28), rng.randint(1, 12)
    amount = f"{rng.randint(10, 9999)},{rng.randint(0, 99):02d} EUR"
    return (
        f"{rng.choice(_PEOPLE).capitalize()} {rng.choice(_VERBS)} {rng.choice(_OBJECTS)} "
        f"zum {day:02d}.{month:02d}.2024 über {amount}."
    )


def _prose(rng: random.Random, *, paragraphs: int) -> str:
    return "\n\n".join(
        " ".join(_sentence(rng) for _ in range(rng.randint(3, 7)))
        for _ in range(paragraphs)
    )


def _quotes(ctx, kind: str) -> list[tuple[str, str, str]]:
    """``(file, quote, speaker)`` spans a model could have cited, each verbatim in its file."""
    found: list[tuple[str, str, str]] = []
    if kind == "chat":
        for raw in ctx.body_text.splitlines():
            match = _CHAT_LINE.match(raw)
            if not match or match["who"] == "(system)" or match["text"].startswith("<"):
                continue
            found.append((BODY_FILENAME, match["text"].strip(), match["who"].strip()))
    else:
        for sentence in _SENTENCE_SPLIT.split(ctx.body_text):
            sentence = sentence.strip()
            if 25 <= len(sentence) <= 240 and not sentence.startswith(">"):
                found.append((BODY_FILENAME, sentence, ""))
    for name in sorted(ctx.documents):
        for sentence in _SENTENCE_SPLIT.split(ctx.documents[name])[:2]:
            sentence = sentence.strip()
            if len(sentence) >= 25:
                found.append((name, sentence, ""))
    texts = {BODY_FILENAME: ctx.body_text, **ctx.documents}
    return [q for q in found if quote_occurs(q[1], texts[q[0]])]


def _analysis(ctx, kind: str, prompt: str) -> EmailAnalysis:
    """About 2.4 records per unit, the corpus average ``schema.py`` cites.

    Each is stored as ``verify_analysis`` stores a verified record: overlap 1.0.
    """
    rng = random.Random(f"analysis-{ctx.unit_name}")
    quotes = _quotes(ctx, kind)
    picked = quotes[: rng.choice((1, 2, 2, 3, 3, 4))] if quotes else []
    day = (ctx.sent_at or ctx.date_str or "")[:10]
    dated = bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", day))
    kinds = (
        EventKind.STATEMENT,
        EventKind.REQUEST,
        EventKind.APPOINTMENT,
        EventKind.COMMITMENT,
    )
    events = tuple(
        Event(
            date=day if dated else None,
            precision="day" if dated else "unknown",
            kind=rng.choice(kinds),
            subtype="",
            description=f"{rng.choice(_SUBJECTS)}: {quote[:60]}",
            actors=(speaker,) if speaker else (),
            source=SourceRef(file=file, quote=quote),
            confidence=0.9,
            overlap=1.0,
        )
        for file, quote, speaker in picked
    )
    items: tuple[ActionItem, ...] = ()
    if picked and rng.random() < 0.3:
        file, quote, speaker = picked[0]
        items = (
            ActionItem(
                description=f"Antwort zu {quote[:40]}",
                owner=speaker,
                due=None,
                source=SourceRef(file=file, quote=quote),
                overlap=1.0,
            ),
        )
    return EmailAnalysis(
        schema_version=SCHEMA_VERSION,
        message_uid=ctx.uid,
        sent_at=ctx.sent_at or ctx.date_str,
        subject=ctx.subject,
        language="German",
        participants=tuple(ctx.header_participants()),
        gist=f"{rng.choice(_SUBJECTS)} zwischen den Beteiligten.",
        events=events,
        action_items=items,
        model=_MODEL,
        generated_at=_GENERATED_AT,
        inference_provider="fixture",
        inference_host="127.0.0.1",
        inference_local=True,
        prompt_hash=prompt,
        folder=ctx.unit_name,
    )


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("directory", nargs="?", type=Path, default=DEFAULT_HOME)
    parser.add_argument("--chat-units", type=int, default=DEFAULT_CHAT_UNITS)
    parser.add_argument("--knowledge-units", type=int, default=DEFAULT_KNOWLEDGE_UNITS)
    parser.add_argument("--chat-share", type=float, default=DEFAULT_CHAT_SHARE)
    args = parser.parse_args(argv)
    built = build_gate_archive(
        args.directory,
        chat_units=args.chat_units,
        knowledge_units=args.knowledge_units,
        chat_share=args.chat_share,
    )
    print(
        f"{built.units} units in {built.root}: {built.mail_units} mail, {built.chat_units} chat, "
        f"{built.knowledge_units} knowledge; analysed {built.analysed}; "
        f"{built.sidecars} sidecars, {built.events} events, {built.action_items} action items"
    )


if __name__ == "__main__":
    main()
