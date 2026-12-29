"""Tests for the IMAP export stage.

imaplib is mocked end to end: nothing here opens a socket. The fake server
deliberately fails loudly if the code ever falls back to sequence-number
SEARCH/FETCH instead of the UID variants, and if a mailbox is ever selected
read-write or CLOSE, EXPUNGE, STORE, COPY or APPEND is called (audit RC10).
``WireIMAP`` is the one exception to "mocked": the real imaplib over a
scripted in-memory wire, to see the commands it actually sends.
"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime
from email.message import EmailMessage
import imaplib
import json
import os
from pathlib import Path
import time
import unicodedata

import pytest

from email_to_disk.archive import email_tools, time_frame
from email_to_disk.acquire import imap as imap_module
from email_to_disk.acquire.mail_exporter import (
    backfill_identities,
    ThreadingHeaders,
    export_emails,
    extract_body_and_attachments,
    summarise_body_outcomes,
    extract_threading_headers,
    parse_message_id,
    parse_message_ids,
    quote_folder,
    readable_body_text,
)
from email_to_disk.settings import ImapSettings, PipelineSettings
from email_to_disk.archive.storage import (
    ACQUISITION_FILENAME,
    UNIT_METADATA_FILENAME,
    ArchiveStorage,
    ExportState,
)

# --------------------------------------------------------------------------
# Message builders (inline, so these tests do not depend on tests/fixtures)
# --------------------------------------------------------------------------

DATE = "Mon, 03 Mar 2025 10:00:00 +0100"


def plain_message(
    subject: str = "Hello", body: str = "Plain body", date: str | None = DATE
) -> bytes:
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = "sender@example.invalid"
    msg["To"] = "receiver@example.invalid"
    if date:
        msg["Date"] = date
    msg.set_content(body)
    return msg.as_bytes()


def html_only_message(subject: str = "HTML only") -> bytes:
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = "sender@example.invalid"
    msg["Date"] = DATE
    msg.set_content(
        "<html><head><style>p{color:red}</style></head>"
        "<body><p>First paragraph</p><p>Second paragraph</p></body></html>",
        subtype="html",
    )
    return msg.as_bytes()


def alternative_message(marker: str = "UNIQUE_MARKER") -> bytes:
    msg = EmailMessage()
    msg["Subject"] = "Alternative"
    msg["From"] = "sender@example.invalid"
    msg["Date"] = DATE
    msg.set_content(marker)
    msg.add_alternative(f"<html><body><p>{marker}</p></body></html>", subtype="html")
    return msg.as_bytes()


# --------------------------------------------------------------------------
# Fake IMAP server
# --------------------------------------------------------------------------


class FakeIMAP:
    """Minimal in-memory IMAP4 stand-in keyed by UID."""

    instances: list["FakeIMAP"] = []

    def __init__(
        self, host: str, port: int | None = None, timeout: float | None = None
    ):
        self.timeout = timeout
        self.host = host
        self.port = port
        self.messages: dict[int, bytes] = dict(FakeIMAPConfig.messages)
        self.uidvalidity = FakeIMAPConfig.uidvalidity
        self.reject_peek = FakeIMAPConfig.reject_peek
        self.interrupt_after = FakeIMAPConfig.interrupt_after
        self.report_uidvalidity = FakeIMAPConfig.report_uidvalidity

        self.selected: str | None = None
        self.selected_readonly: bool | None = None
        self.search_criteria: list[str] = []
        self.fetched_uids: list[int] = []
        self.fetch_commands: list[str] = []
        self.logged_out = False
        # Every mailbox-level command in the order it was issued, and every
        # command that could change what the server holds. The latter is checked
        # by the autouse fixture after *every* test in this file: export_emails
        # swallows an exception from CLOSE, so raising alone would not fail a test.
        self.commands: list[str] = []
        self.violations: list[str] = []
        FakeIMAP.instances.append(self)

    def _forbid(self, what: str):
        """Record a command an export tool must never send, then refuse it."""
        self.violations.append(what)
        raise AssertionError(f"export must never write to the server: {what}")

    def list(self, directory=None, pattern=None):
        listed = FakeIMAPConfig.listed
        if listed is None:
            return ("OK", [])
        return ("OK", list(listed))

    # -- things that must never be called -------------------------------
    def search(self, *args):  # pragma: no cover - guard
        raise AssertionError("sequence-number SEARCH used; UID SEARCH expected")

    def fetch(self, *args):  # pragma: no cover - guard
        raise AssertionError("sequence-number FETCH used; UID FETCH expected")

    # -- protocol -------------------------------------------------------
    def login(self, user, password):
        return ("OK", [b"logged in"])

    def select(self, folder, readonly=False):
        self.selected = folder
        self.selected_readonly = readonly
        self.commands.append("EXAMINE" if readonly else "SELECT")
        if not readonly:
            # RFC 3501 6.4.2: CLOSE on a read-write selection expunges every
            # message flagged \Deleted. Read-write is the precondition for that.
            self._forbid(f"SELECT {folder} (read-write)")
        return ("OK", [str(len(self.messages)).encode()])

    def response(self, name):
        if name == "UIDVALIDITY" and self.report_uidvalidity:
            return (name, [str(self.uidvalidity).encode()])
        return (name, [None])

    def status(self, folder, items):
        return ("OK", [f'"{folder}" (UIDVALIDITY {self.uidvalidity})'.encode()])

    def uid(self, command, *args):
        args = [a for a in args if a is not None]
        command = command.upper()
        if command == "SEARCH":
            criterion = args[-1]
            self.search_criteria.append(criterion)
            return ("OK", [self._search(criterion)])
        if command == "FETCH":
            return self._fetch(int(args[0]), args[1])
        if command in {"STORE", "COPY", "MOVE", "EXPUNGE"}:
            self._forbid(f"UID {command}")
        raise AssertionError(f"unexpected UID command {command}")

    def _search(self, criterion: str) -> bytes:
        all_uids = sorted(self.messages)
        if criterion == "ALL":
            return " ".join(str(u) for u in all_uids).encode()

        start = int(criterion.split()[1].split(":")[0])
        matching = [u for u in all_uids if u >= start]
        # The quirk under test: a "<n>:*" range is never empty, so the server
        # returns the highest existing UID even when it is below n.
        if not matching and all_uids:
            matching = [all_uids[-1]]
        return " ".join(str(u) for u in matching).encode()

    def _fetch(self, uid: int, command: str):
        self.fetch_commands.append(command)
        if self.reject_peek and "PEEK" in command:
            return ("NO", [b"PEEK unsupported"])
        if uid not in self.messages:
            return ("OK", [None])
        if (
            self.interrupt_after is not None
            and len(self.fetched_uids) >= self.interrupt_after
        ):
            raise KeyboardInterrupt
        self.fetched_uids.append(uid)
        raw = self.messages[uid]
        return ("OK", [(f"1 (UID {uid} BODY[] {{{len(raw)}}}".encode(), raw), b")"])

    # -- commands that write to the server: none may ever be sent -------
    def close(self):
        self._forbid("CLOSE")

    def expunge(self):
        self._forbid("EXPUNGE")

    def store(self, *args):
        self._forbid("STORE")

    def copy(self, *args):
        self._forbid("COPY")

    def append(self, *args):
        self._forbid("APPEND")

    def logout(self):
        self.logged_out = True
        self.commands.append("LOGOUT")
        return ("BYE", [b"bye"])


class FakeIMAPConfig:
    """Module-level knobs the FakeIMAP constructor reads (reset by the fixture)."""

    messages: dict[int, bytes] = {}
    uidvalidity: int = 9000
    reject_peek: bool = False
    interrupt_after: int | None = None
    report_uidvalidity: bool = True
    listed: list[bytes] | None = None


class FakeIMAPPlain(FakeIMAP):
    """Distinct class so tests can tell IMAP4 from IMAP4_SSL construction."""


class _Wire:
    """The bytes a scripted server has said and imaplib has not read yet."""

    def __init__(self) -> None:
        self.pending = b""

    def feed(self, data: bytes) -> None:
        self.pending += data

    def readline(self, size: int = -1) -> bytes:
        cut = self.pending.find(b"\n") + 1 or len(self.pending)
        line, self.pending = self.pending[:cut], self.pending[cut:]
        return line

    def read(self, size: int) -> bytes:
        data, self.pending = self.pending[:size], self.pending[size:]
        return data

    def close(self) -> None:
        pass


class WireIMAP(imaplib.IMAP4):
    """The real imaplib over a scripted in-memory wire; no socket.

    FakeIMAP replaces imaplib's methods, so it cannot say which command imaplib
    puts on the wire for ``select(..., readonly=True)`` or whether UIDVALIDITY
    is still in the reply. This one can: ``sent`` is every command line the
    client wrote. STATUS answers with a different UIDVALIDITY than EXAMINE and
    SELECT do, so a value read through the fallback cannot pass for the right one.
    """

    instances: list["WireIMAP"] = []
    messages: dict[int, bytes] = {}
    uidvalidity = 4242
    status_uidvalidity = 1

    def open(self, host: str = "", port: int = 143, timeout=None) -> None:
        self.host, self.port = host, port
        # Not ``self.file``: Python 3.14 made it a read-only property and reads
        # through the socket with a buffer of its own. Overriding read() and
        # readline() reads the scripted wire on every version.
        self._wire = _Wire()
        self._wire.feed(b"* OK [CAPABILITY IMAP4rev1] scripted\r\n")
        self.sent: list[str] = []
        WireIMAP.instances.append(self)

    def read(self, size: int) -> bytes:
        return self._wire.read(size)

    def readline(self) -> bytes:
        return self._wire.readline()

    def shutdown(self) -> None:
        pass

    def send(self, data: bytes) -> None:
        line = data.decode("ascii").rstrip("\r\n")
        self.sent.append(line.split(" ", 1)[1])
        tag, _, rest = line.partition(" ")
        verb, _, argument = rest.partition(" ")
        verb = verb.upper()
        reply = b""
        done = f"{tag} OK {verb} completed\r\n".encode()

        if verb == "CAPABILITY":
            reply = b"* CAPABILITY IMAP4rev1\r\n"
        elif verb == "LIST":
            reply = b'* LIST (\\HasNoChildren) "/" INBOX\r\n'
        elif verb in {"SELECT", "EXAMINE"}:
            mode = "READ-ONLY" if verb == "EXAMINE" else "READ-WRITE"
            reply = (
                f"* {len(self.messages)} EXISTS\r\n"
                f"* OK [UIDVALIDITY {self.uidvalidity}] UIDs valid\r\n"
            ).encode()
            done = f"{tag} OK [{mode}] {verb} completed\r\n".encode()
        elif verb == "STATUS":
            reply = (
                f"* STATUS INBOX (UIDVALIDITY {self.status_uidvalidity})\r\n".encode()
            )
        elif verb == "UID" and argument.upper().startswith("SEARCH"):
            reply = (
                b"* SEARCH "
                + " ".join(str(u) for u in sorted(self.messages)).encode()
                + b"\r\n"
            )
        elif verb == "UID" and argument.upper().startswith("FETCH"):
            uid = int(argument.split()[1])
            raw = self.messages[uid]
            reply = (
                f"* 1 FETCH (UID {uid} BODY[] {{{len(raw)}}}\r\n".encode()
                + raw
                + b")\r\n"
            )
        elif verb == "LOGOUT":
            reply = b"* BYE scripted\r\n"
        # LOGIN, CLOSE, EXPUNGE, STORE and the rest simply succeed: the test
        # reads `sent` to see whether the client ever asked.
        self._wire.feed(reply + done)


@pytest.fixture(autouse=True)
def fake_imap(monkeypatch):
    FakeIMAP.instances = []
    FakeIMAPConfig.messages = {}
    FakeIMAPConfig.uidvalidity = 9000
    FakeIMAPConfig.reject_peek = False
    FakeIMAPConfig.interrupt_after = None
    FakeIMAPConfig.report_uidvalidity = True
    FakeIMAPConfig.listed = None

    monkeypatch.setattr(imaplib, "IMAP4_SSL", FakeIMAP)
    monkeypatch.setattr(imaplib, "IMAP4", FakeIMAPPlain)
    monkeypatch.setattr(
        imap_module, "get_imap_password", lambda username, **_: "secret"
    )
    yield FakeIMAPConfig

    # An export tool must not be able to delete mail (audit RC10). Checked here,
    # for every test, because the export's `finally` swallows a failing CLOSE.
    sent = [
        (server.host, what)
        for server in FakeIMAP.instances
        for what in server.violations
    ]
    assert not sent, f"the export sent a command that writes to the server: {sent}"


def make_settings(tmp_path: Path, **kwargs) -> PipelineSettings:
    imap_kwargs = {
        "server": "imap.example.invalid",
        "username": "user@example.invalid",
        "folders": ("INBOX",),
    }
    imap_kwargs.update(kwargs.pop("imap", {}))
    return PipelineSettings(
        output_dir=tmp_path / "Mailbox", imap=ImapSettings(**imap_kwargs), **kwargs
    )


def exported_dirs(base: Path) -> list[Path]:
    return sorted(
        p for p in base.rglob("*") if p.is_dir() and (p / "email.eml").exists()
    )


def stream_storage(settings: PipelineSettings, folder: str = "INBOX") -> ArchiveStorage:
    """The primary's stream: ``<account>/<folder>/``, where its units and store live."""
    return ArchiveStorage(settings.tree_for(settings.imap, folder))


# --------------------------------------------------------------------------
# UID-based, incremental, resumable export
# --------------------------------------------------------------------------


def test_the_log_says_it_runs_in_uid_order_while_folders_follow_the_date(
    tmp_path, fake_imap, capsys
):
    """The server gave UID 1 to the mail dated 9 June, so the log's first line
    names a folder that sorts after the 7 June ones. Both orders are right;
    the line before the first message says which one the log follows.

    id: ADR-0005
    """
    fake_imap.messages = {
        1: plain_message("Rechnung", date="Sat, 09 Jun 2018 08:15:00 +0200"),
        2: plain_message("Angebot", date="Thu, 07 Jun 2018 09:30:00 +0200"),
    }
    settings = make_settings(tmp_path)

    export_emails(settings)

    lines = capsys.readouterr().out.splitlines()
    processed = [line for line in lines if line.startswith("Processed UID")]
    assert processed[0].startswith(f"Processed UID 1: {PRIMARY_SLUG}/INBOX/2018-06-09/")
    assert processed[1].startswith(f"Processed UID 2: {PRIMARY_SLUG}/INBOX/2018-06-07/")
    note = next(i for i, line in enumerate(lines) if line.startswith("In UID order"))
    assert note < lines.index(processed[0])
    assert "filed under its own Date" in lines[note]


def test_the_log_names_a_message_from_the_archive_not_from_its_stream(
    tmp_path, fake_imap, capsys
):
    """A stream sits at ``<account>/<folder>/`` inside the archive, so a path from
    the stream (or the last two names of it) is not one anybody can use.

    id: ADR-0005
    """
    fake_imap.messages = {
        1: plain_message("Rechnung", date="Sat, 09 Jun 2018 08:15:00 +0200")
    }
    settings = make_settings(tmp_path, imap={"label": "work"})

    export_emails(settings)

    out = capsys.readouterr().out
    (unit,) = exported_dirs(settings.output_dir)
    assert f"Processed UID 1: work/INBOX/2018-06-09/{unit.name}\n" in out
    assert "Found 1 message(s) to export into 'work/INBOX'." in out
    assert str(settings.output_dir) not in out


def test_a_message_already_exported_is_named_from_the_archive_too(
    tmp_path, fake_imap, capsys
):
    """id: ADR-0005"""
    message = plain_message("Rechnung", date="Sat, 09 Jun 2018 08:15:00 +0200")
    fake_imap.messages = {1: message}
    settings = make_settings(tmp_path, imap={"label": "work"})
    export_emails(settings)
    (unit,) = exported_dirs(settings.output_dir)
    capsys.readouterr()

    fake_imap.messages = {1: message, 2: message}
    export_emails(settings)

    out = capsys.readouterr().out
    shown = f"work/INBOX/2018-06-09/{unit.name}"
    assert (
        f"UID 2 is a message already exported as {shown}; writing back into it." in out
    )
    assert f"Processed UID 2: {shown}\n" in out
    assert str(settings.output_dir) not in out


def test_a_stream_set_aside_after_a_uidvalidity_change_is_named_from_the_archive(
    tmp_path, fake_imap, capsys
):
    """id: ADR-0005"""
    fake_imap.messages = {10: plain_message("Vertrag")}
    settings = make_settings(tmp_path, imap={"label": "work"})
    export_emails(settings)
    FakeIMAPConfig.uidvalidity = 9001
    capsys.readouterr()

    export_emails(settings)

    out = capsys.readouterr().out
    assert "into work/INBOX/.superseded-uidvalidity-9000/." in out
    assert str(settings.output_dir) not in out


def test_a_single_message_needs_no_word_about_order(tmp_path, fake_imap, capsys):
    """id: ADR-0005"""
    fake_imap.messages = {1: plain_message("Rechnung")}

    export_emails(make_settings(tmp_path))

    assert "In UID order" not in capsys.readouterr().out


def test_export_refuses_when_no_folder_is_named(tmp_path, fake_imap, capsys):
    """id: ADR-0005"""
    settings = make_settings(tmp_path, imap={"folders": ()})

    with pytest.raises(SystemExit) as refused:
        export_emails(settings)

    assert refused.value.code == 1
    assert FakeIMAP.instances == []
    out = capsys.readouterr().out
    assert "no IMAP folders named" in out
    assert "INBOX is not assumed" in out


def test_a_folders_list_without_folder_exports_only_what_was_named(tmp_path, fake_imap):
    """id: ADR-0005"""
    fake_imap.messages = {10: plain_message("Vertrag")}
    settings = make_settings(tmp_path, imap={"folders": ("Archive",)})

    export_emails(settings)

    assert FakeIMAP.instances[0].selected == '"Archive"'
    assert not (settings.output_dir / "INBOX").exists()
    assert not settings.tree_for(settings.imap, "INBOX").exists()
    assert settings.tree_for(settings.imap, "Archive").is_dir()


def test_an_extra_account_with_no_named_folder_is_skipped(tmp_path, fake_imap, capsys):
    """id: ADR-0005"""
    fake_imap.messages = {10: plain_message("Vertrag")}
    extra = ImapSettings(server="imap.example.invalid", username="home@example.invalid")
    settings = make_settings(tmp_path, accounts=(extra,))

    export_emails(settings)

    assert len(FakeIMAP.instances) == 1
    assert "Skipping home@example.invalid" in capsys.readouterr().out
    assert not (settings.output_dir / "home-example.invalid").exists()


def test_export_uses_uid_search_and_fetch(tmp_path, fake_imap):
    """id: ADR-0005"""
    fake_imap.messages = {10: plain_message("First"), 20: plain_message("Second")}
    settings = make_settings(tmp_path)

    export_emails(settings)

    server = FakeIMAP.instances[0]
    assert server.search_criteria == ["ALL"]
    assert server.fetched_uids == [10, 20]
    assert all("PEEK" in cmd for cmd in server.fetch_commands)
    assert server.logged_out


def test_folder_name_id_is_the_uid(tmp_path, fake_imap):
    """id: ADR-0005"""
    fake_imap.messages = {4711: plain_message("Subject here")}
    settings = make_settings(tmp_path)

    export_emails(settings)

    dirs = exported_dirs(settings.output_dir)
    assert len(dirs) == 1
    assert dirs[0].name.endswith("_4711")


def test_export_state_is_written(tmp_path, fake_imap):
    """id: ADR-0005"""
    fake_imap.messages = {10: plain_message("First"), 20: plain_message("Second")}
    settings = make_settings(tmp_path)

    export_emails(settings)

    storage = stream_storage(settings)
    state = storage.load_export_state()
    assert (
        storage.base_path
        == (settings.output_dir / "user-example.invalid" / "INBOX").resolve()
    )
    assert storage.acquisition_file.exists()
    assert not (storage.base_path / "export_state.json").exists()
    assert not (settings.output_dir / ACQUISITION_FILENAME).exists(), (
        "no stream lives at the root"
    )
    assert state.schema_version == 1
    assert state.server == "imap.example.invalid"
    assert state.folder == "INBOX"
    assert state.uidvalidity == 9000
    assert state.highest_uid_seen == 20
    assert set(state.messages) == {"10", "20"}
    # Paths are stored relative to the mailbox root so it stays movable.
    assert not Path(state.messages["10"]).is_absolute()


def test_second_run_with_unchanged_mailbox_fetches_nothing(tmp_path, fake_imap):
    """id: ADR-0005"""
    fake_imap.messages = {10: plain_message("First"), 20: plain_message("Second")}
    settings = make_settings(tmp_path)

    export_emails(settings)
    export_emails(settings)

    second = FakeIMAP.instances[1]
    assert second.fetched_uids == []
    assert second.search_criteria == ["UID 21:*"]
    assert len(exported_dirs(settings.output_dir)) == 2


def test_trailing_message_quirk_does_not_reimport_last_message(tmp_path, fake_imap):
    """ "UID n:*" returns the highest UID even when it is below n - filter it out.

    id: ADR-0005
    """
    fake_imap.messages = {10: plain_message("First"), 20: plain_message("Second")}
    settings = make_settings(tmp_path)
    export_emails(settings)

    export_emails(settings)

    second = FakeIMAP.instances[1]
    # The fake server does return UID 20 for "UID 21:*"; the client must drop it.
    assert second._search("UID 21:*") == b"20"
    assert second.fetched_uids == []


def test_incremental_run_fetches_only_new_messages(tmp_path, fake_imap):
    """id: ADR-0005"""
    fake_imap.messages = {10: plain_message("First")}
    settings = make_settings(tmp_path)
    export_emails(settings)

    FakeIMAPConfig.messages = {10: plain_message("First"), 30: plain_message("Third")}
    export_emails(settings)

    assert FakeIMAP.instances[1].fetched_uids == [30]
    assert len(exported_dirs(settings.output_dir)) == 2


def test_uidvalidity_change_discards_state_and_reexports(tmp_path, fake_imap, capsys):
    """id: ADR-0005"""
    fake_imap.messages = {10: plain_message("First"), 20: plain_message("Second")}
    settings = make_settings(tmp_path)
    export_emails(settings)
    capsys.readouterr()

    FakeIMAPConfig.uidvalidity = 9001
    export_emails(settings)

    output = capsys.readouterr().out
    assert "UIDVALIDITY changed" in output
    assert "9000 -> 9001" in output
    assert FakeIMAP.instances[1].search_criteria == ["ALL"]
    assert FakeIMAP.instances[1].fetched_uids == [10, 20]
    assert stream_storage(settings).load_export_state().uidvalidity == 9001


def test_interrupted_run_resumes_from_persisted_state(tmp_path, fake_imap):
    """id: ADR-0005"""
    fake_imap.messages = {
        10: plain_message("First"),
        20: plain_message("Second"),
        30: plain_message("Third"),
        40: plain_message("Fourth"),
    }
    settings = make_settings(tmp_path)
    FakeIMAPConfig.interrupt_after = 2

    export_emails(settings)

    state = stream_storage(settings).load_export_state()
    assert set(state.messages) == {"10", "20"}
    assert state.highest_uid_seen == 20

    FakeIMAPConfig.interrupt_after = None
    export_emails(settings)

    assert FakeIMAP.instances[1].fetched_uids == [30, 40]
    assert len(exported_dirs(settings.output_dir)) == 4


def test_force_reexports_everything(tmp_path, fake_imap):
    """id: ADR-0005"""
    fake_imap.messages = {10: plain_message("First"), 20: plain_message("Second")}
    settings = make_settings(tmp_path)
    export_emails(settings)

    export_emails(make_settings(tmp_path, force=True))

    second = FakeIMAP.instances[1]
    assert second.search_criteria == ["ALL"]
    assert second.fetched_uids == [10, 20]


def test_existing_populated_folder_is_skipped_without_refetching(tmp_path, fake_imap):
    """id: ADR-0005"""
    fake_imap.messages = {10: plain_message("First"), 20: plain_message("Second")}
    settings = make_settings(tmp_path)
    export_emails(settings)

    # Rewind the cursor so the second run re-searches both UIDs; the on-disk
    # folders recorded in the state must still short-circuit the fetch.
    storage = stream_storage(settings)
    state = storage.load_export_state()
    state.highest_uid_seen = 0
    storage.save_export_state(state)

    export_emails(settings)

    assert FakeIMAP.instances[1].fetched_uids == []


def test_peek_rejection_falls_back_with_a_loud_warning(tmp_path, fake_imap, capsys):
    """id: ADR-0005"""
    fake_imap.messages = {10: plain_message("First")}
    fake_imap.reject_peek = True
    settings = make_settings(tmp_path)

    export_emails(settings)

    output = capsys.readouterr().out
    assert "BODY[]" in output
    # Accurate, not alarmist: the mailbox is open read-only, so a compliant
    # server leaves the message unread. Only one that ignores that would mark it.
    assert "read-only" in output
    assert "ignores" in output
    assert "MARKS THE MESSAGE AS READ" not in output
    assert FakeIMAP.instances[0].fetch_commands == ["(BODY.PEEK[])", "(BODY[])"]


def test_missing_uidvalidity_still_resumes_with_a_warning(tmp_path, fake_imap, capsys):
    """id: ADR-0005"""
    fake_imap.messages = {10: plain_message("First")}
    fake_imap.report_uidvalidity = True
    settings = make_settings(tmp_path)
    export_emails(settings)

    # Second run: the untagged UIDVALIDITY response is withheld, so the code
    # falls back to STATUS and the resume still works.
    FakeIMAPConfig.report_uidvalidity = False
    export_emails(settings)

    assert FakeIMAP.instances[1].fetched_uids == []


# --------------------------------------------------------------------------
# Connection wiring
# --------------------------------------------------------------------------


def test_ssl_is_the_default_and_uses_the_ssl_port(tmp_path, fake_imap):
    """id: ADR-0005"""
    fake_imap.messages = {10: plain_message()}
    export_emails(make_settings(tmp_path))

    server = FakeIMAP.instances[0]
    assert type(server) is FakeIMAP
    assert server.port == imaplib.IMAP4_SSL_PORT
    # A dead connection ends the run; without a limit it blocked it for ever.
    assert server.timeout == imap_module.IMAP_TIMEOUT_SECONDS


def test_use_ssl_false_and_explicit_port_are_honoured(tmp_path, fake_imap, capsys):
    """id: ADR-0005"""
    fake_imap.messages = {10: plain_message()}
    settings = make_settings(tmp_path, imap={"use_ssl": False, "port": 1143})

    export_emails(settings)

    server = FakeIMAP.instances[0]
    assert type(server) is FakeIMAPPlain
    assert server.port == 1143
    assert "not encrypted" in capsys.readouterr().out


def test_plain_connection_defaults_to_port_143(tmp_path, fake_imap):
    """id: ADR-0005"""
    fake_imap.messages = {10: plain_message()}
    export_emails(make_settings(tmp_path, imap={"use_ssl": False}))
    assert FakeIMAP.instances[0].port == imaplib.IMAP4_PORT


@pytest.mark.parametrize(
    "folder, expected",
    [
        ("INBOX", '"INBOX"'),
        ("Sent Items", '"Sent Items"'),
        ("Tom-Fiete/Tiete_RA", '"Tom-Fiete/Tiete_RA"'),
        ('"Already Quoted"', '"Already Quoted"'),
        ('Odd"Name', '"Odd\\"Name"'),
        ("Büro", '"B&APw-ro"'),
        ("ö", '"&APY-"'),
        ("a&b", '"a&-b"'),
    ],
)
def test_quote_folder(folder, expected):
    """id: ADR-0005"""
    quoted = quote_folder(folder)
    assert quoted == expected
    quoted.encode("ascii")


def test_quote_folder_accepts_an_already_encoded_name():
    """A LIST-copied modified UTF-7 name must not be double-encoded.

    id: ADR-0005
    """
    assert quote_folder("B&APw-ro") == quote_folder("Büro")


@pytest.mark.parametrize(
    "human",
    ["INBOX", "Sent Items", "Tom-Fiete/Tiete_RA", "Büro", "ö", "Ö", "Entwürfe", "a&b"],
)
def test_imap_utf7_round_trips(human):
    """id: ADR-0005"""
    from email_to_disk.acquire.imap import decode_imap_utf7, encode_imap_utf7

    assert decode_imap_utf7(encode_imap_utf7(human)) == human


def test_selected_folder_is_quoted(tmp_path, fake_imap):
    """id: ADR-0005"""
    fake_imap.messages = {10: plain_message()}
    export_emails(make_settings(tmp_path, imap={"folders": ("Tom-Fiete/Tiete_RA",)}))
    assert FakeIMAP.instances[0].selected == '"Tom-Fiete/Tiete_RA"'


def test_a_folder_with_an_umlaut_is_selected_as_modified_utf7(tmp_path, fake_imap):
    """imaplib encodes SELECT as ASCII. The mailbox name must already be
    modified UTF-7 or a German folder raises UnicodeEncodeError.

    id: ADR-0005
    """
    fake_imap.messages = {10: plain_message()}
    export_emails(make_settings(tmp_path, imap={"folders": ("INBOX/Büro",)}))
    assert FakeIMAP.instances[0].selected == '"INBOX/B&APw-ro"'


@pytest.mark.parametrize(
    "line, name",
    [
        ('(\\HasNoChildren) "." Notes', "Notes"),
        ('(\\HasChildren) "." Tom-Fiete', "Tom-Fiete"),
        ('(\\HasNoChildren) "/" "Sent Items"', "Sent Items"),
        (
            '(\\HasNoChildren) "." '
            + unicodedata.normalize("NFD", "Tom-Fiete.Tiete_Behörden"),
            unicodedata.normalize("NFD", "Tom-Fiete.Tiete_Behörden"),
        ),
    ],
)
def test_mailbox_from_list_line(line, name):
    """id: ADR-0005"""
    from email_to_disk.acquire.imap import mailbox_from_list_line

    assert mailbox_from_list_line(line) == name


def test_select_uses_the_servers_unicode_spelling(tmp_path, fake_imap):
    """Config is NFC ö; Apple IMAP lists NFD o+combining. SELECT the LIST name.

    id: ADR-0005
    """
    nfc = unicodedata.normalize("NFC", "Tom-Fiete.Tiete_Behörden")
    nfd = unicodedata.normalize("NFD", "Tom-Fiete.Tiete_Behörden")
    assert nfc != nfd
    fake_imap.messages = {10: plain_message()}
    fake_imap.listed = [f'(\\HasNoChildren) "." {nfd}'.encode("utf-8")]

    export_emails(make_settings(tmp_path, imap={"folders": (nfc,)}))

    assert FakeIMAP.instances[0].selected == quote_folder(nfd)
    assert FakeIMAP.instances[0].selected != quote_folder(nfc)


# --------------------------------------------------------------------------
# Read-only: an export tool must not be able to delete mail (audit RC10)
# --------------------------------------------------------------------------


def test_the_mailbox_is_selected_read_only(tmp_path, fake_imap):
    """id: ADR-0005"""
    fake_imap.messages = {10: plain_message("First")}

    export_emails(make_settings(tmp_path))

    server = FakeIMAP.instances[0]
    assert server.selected_readonly is True
    assert server.commands == ["EXAMINE", "LOGOUT"]


def test_the_export_never_sends_close_expunge_or_store(tmp_path, fake_imap):
    """CLOSE on a read-write selection permanently expunges every message the
    user had flagged \\Deleted (RFC 3501 6.4.2). LOGOUT closes without expunging,
    so it is all the export needs.

    id: ADR-0005
    """
    fake_imap.messages = {10: plain_message("First"), 20: plain_message("Second")}

    export_emails(make_settings(tmp_path))

    server = FakeIMAP.instances[0]
    assert server.violations == []
    assert "CLOSE" not in server.commands
    assert server.logged_out


def test_a_failed_export_does_not_close_the_mailbox_either(tmp_path, fake_imap):
    """id: ADR-0005"""
    fake_imap.messages = {10: plain_message("First"), 20: plain_message("Second")}
    FakeIMAPConfig.interrupt_after = 1

    export_emails(make_settings(tmp_path))

    server = FakeIMAP.instances[0]
    assert server.violations == []
    assert server.commands == ["EXAMINE", "LOGOUT"]


def test_the_wire_carries_examine_and_never_a_write_command(tmp_path, monkeypatch):
    """The real imaplib, scripted: `readonly=True` must reach the wire as
    EXAMINE, and nothing that changes the mailbox may follow it.

    id: ADR-0005
    """
    WireIMAP.instances = []
    monkeypatch.setattr(WireIMAP, "messages", {10: plain_message("First")})
    monkeypatch.setattr(imaplib, "IMAP4_SSL", WireIMAP)

    export_emails(make_settings(tmp_path))

    sent = WireIMAP.instances[0].sent
    verbs = [line.split(" ", 1)[0] for line in sent]
    assert 'EXAMINE "INBOX"' in sent
    assert "SELECT" not in verbs
    assert not {"CLOSE", "EXPUNGE", "STORE", "COPY", "APPEND"} & set(verbs)
    assert not any(
        line.startswith(("UID STORE", "UID COPY", "UID MOVE")) for line in sent
    )
    assert verbs[-1] == "LOGOUT"


def test_uidvalidity_is_read_from_the_examine_response(tmp_path, monkeypatch):
    """EXAMINE answers with the same untagged UIDVALIDITY as SELECT. If it did
    not survive, the fallback STATUS would be sent - and the scripted server
    answers STATUS with a different number, so the wrong path cannot pass.

    id: ADR-0005
    """
    WireIMAP.instances = []
    monkeypatch.setattr(WireIMAP, "messages", {10: plain_message("First")})
    monkeypatch.setattr(imaplib, "IMAP4_SSL", WireIMAP)
    settings = make_settings(tmp_path)

    export_emails(settings)

    verbs = [line.split(" ", 1)[0] for line in WireIMAP.instances[0].sent]
    assert "STATUS" not in verbs
    assert stream_storage(settings).load_export_state().uidvalidity == 4242
    directory = exported_dirs(settings.output_dir)[0]
    metadata = json.loads((directory / UNIT_METADATA_FILENAME).read_text())
    assert metadata["uidvalidity"] == 4242


# --------------------------------------------------------------------------
# Body extraction
# --------------------------------------------------------------------------


def parse(raw: bytes):
    import email as email_module

    return email_module.message_from_bytes(raw)


def test_html_only_message_produces_text_and_html_bodies(tmp_path):
    """id: ADR-0005"""
    target = tmp_path / "msg"
    target.mkdir()

    result = extract_body_and_attachments(parse(html_only_message()), target)

    body = (target / "message_body.txt").read_text(encoding="utf-8")
    assert "First paragraph" in body
    assert "Second paragraph" in body
    assert "color:red" not in body
    assert (
        (target / "message_body.html").read_text(encoding="utf-8").startswith("<html>")
    )
    assert result.body_from_html is True
    assert result.has_html_body is True


def test_multipart_alternative_does_not_double_count_the_body(tmp_path):
    """id: ADR-0005"""
    target = tmp_path / "msg"
    target.mkdir()

    result = extract_body_and_attachments(parse(alternative_message()), target)

    body = (target / "message_body.txt").read_text(encoding="utf-8")
    assert body.count("UNIQUE_MARKER") == 1
    assert result.body_from_html is False
    # The HTML alternative is still preserved verbatim.
    assert (target / "message_body.html").exists()


def test_nested_alternative_inside_mixed_keeps_one_copy(tmp_path):
    """id: ADR-0005"""
    outer = EmailMessage()
    outer["Subject"] = "Nested"
    outer["Date"] = DATE
    outer.set_content("BODY_TOKEN")
    outer.add_alternative("<html><body><p>BODY_TOKEN</p></body></html>", subtype="html")
    outer.add_attachment(
        b"%PDF-1.4", maintype="application", subtype="pdf", filename="a.pdf"
    )

    target = tmp_path / "msg"
    target.mkdir()
    extract_body_and_attachments(parse(outer.as_bytes()), target)

    assert (target / "message_body.txt").read_text(encoding="utf-8").count(
        "BODY_TOKEN"
    ) == 1


def test_bogus_charset_label_does_not_raise(tmp_path):
    """id: ADR-0005"""
    raw = (
        b"Subject: Bogus charset\r\n"
        b"From: sender@example.invalid\r\n"
        b"Date: " + DATE.encode() + b"\r\n"
        b"MIME-Version: 1.0\r\n"
        b'Content-Type: text/plain; charset="x-nonexistent-charset-42"\r\n'
        b"\r\n"
        b"Readable body text\r\n"
    )
    target = tmp_path / "msg"
    target.mkdir()

    extract_body_and_attachments(parse(raw), target)

    assert "Readable body text" in (target / "message_body.txt").read_text(
        encoding="utf-8"
    )


def test_plain_body_is_preferred_over_html_when_both_exist(tmp_path):
    """id: ADR-0005"""
    target = tmp_path / "msg"
    target.mkdir()
    extract_body_and_attachments(parse(alternative_message("PLAIN_WINS")), target)
    assert (target / "message_body.txt").read_text(
        encoding="utf-8"
    ).strip() == "PLAIN_WINS"


# --------------------------------------------------------------------------
# Attachments
# --------------------------------------------------------------------------


def message_with_attachments(specs: list[tuple[str | None, bytes, str, str]]) -> bytes:
    msg = EmailMessage()
    msg["Subject"] = "With attachments"
    msg["Date"] = DATE
    msg.set_content("See attached.")
    for filename, payload, maintype, subtype in specs:
        if filename is None:
            msg.add_attachment(payload, maintype=maintype, subtype=subtype)
        else:
            msg.add_attachment(
                payload, maintype=maintype, subtype=subtype, filename=filename
            )
    return msg.as_bytes()


def test_same_named_attachments_both_land_on_disk(tmp_path):
    """id: ADR-0005"""
    raw = message_with_attachments(
        [
            ("report.pdf", b"FIRST", "application", "pdf"),
            ("report.pdf", b"SECOND", "application", "pdf"),
        ]
    )
    target = tmp_path / "msg"
    target.mkdir()

    result = extract_body_and_attachments(parse(raw), target)

    assert sorted(result.attachments) == ["report.pdf", "report_2.pdf"]
    assert (target / "report.pdf").read_bytes() == b"FIRST"
    assert (target / "report_2.pdf").read_bytes() == b"SECOND"


def test_attachment_path_traversal_cannot_escape_the_target_dir(tmp_path):
    """id: ADR-0005"""
    target = tmp_path / "mailbox" / "msg"
    target.mkdir(parents=True)
    raw = message_with_attachments(
        [
            ("../../etc/passwd", b"PWNED", "application", "octet-stream"),
            ("..", b"PWNED2", "application", "octet-stream"),
            ("/absolute/evil.txt", b"PWNED3", "application", "octet-stream"),
        ]
    )

    result = extract_body_and_attachments(parse(raw), target)

    for name in result.attachments:
        written = target / name
        assert written.resolve().parent == target.resolve()
    assert not (tmp_path / "etc").exists()
    assert not (tmp_path / "absolute").exists()
    assert not (tmp_path / "mailbox" / "passwd").exists()
    assert sorted(p.name for p in target.iterdir() if p.is_file()) == sorted(
        result.attachments + ["message_body.txt"]
    )


def test_reexport_does_not_pile_up_duplicate_attachments(tmp_path, fake_imap):
    """id: ADR-0005"""
    fake_imap.messages = {
        10: message_with_attachments([("report.pdf", b"%PDF", "application", "pdf")])
    }
    settings = make_settings(tmp_path)
    export_emails(settings)
    export_emails(make_settings(tmp_path, force=True))

    directory = exported_dirs(settings.output_dir)[0]
    assert sorted(p.name for p in directory.glob("*.pdf")) == ["report.pdf"]


def test_unnamed_attachment_part_gets_a_generated_name(tmp_path):
    """id: ADR-0005"""
    raw = message_with_attachments([(None, b"\x89PNG\r\n", "image", "png")])
    target = tmp_path / "msg"
    target.mkdir()

    result = extract_body_and_attachments(parse(raw), target)

    assert result.attachments == ["attachment_1.png"]
    assert (target / "attachment_1.png").read_bytes() == b"\x89PNG\r\n"


def test_long_attachment_name_keeps_its_extension(tmp_path):
    """id: ADR-0005"""
    long_name = "x" * 200 + ".pdf"
    raw = message_with_attachments([(long_name, b"%PDF", "application", "pdf")])
    target = tmp_path / "msg"
    target.mkdir()

    result = extract_body_and_attachments(parse(raw), target)

    assert len(result.attachments) == 1
    assert result.attachments[0].endswith(".pdf")
    assert len(result.attachments[0]) <= 100


# --------------------------------------------------------------------------
# Filenames: the limit is 255 *bytes*, not characters (audit RC11)
# --------------------------------------------------------------------------

#: 100 characters, so it passes a 100-character limit; 300 bytes, so no volume
#: accepts it as a single path component.
CJK_NAME = "長" * 100 + ".pdf"


def written_names(directory: Path) -> list[str]:
    return sorted(p.name for p in directory.iterdir() if p.suffix == ".pdf")


def test_an_attachment_name_over_255_bytes_is_capped_and_keeps_its_extension(tmp_path):
    """id: ADR-0005"""
    raw = message_with_attachments([(CJK_NAME, b"%PDF", "application", "pdf")])
    target = tmp_path / "msg"
    target.mkdir()

    result = extract_body_and_attachments(parse(raw), target)

    (name,) = result.attachments
    assert name.endswith(".pdf")
    assert len(name.encode("utf-8")) <= 255
    assert name.removesuffix(".pdf") == "長" * (len(name) - len(".pdf")), (
        "only whole characters"
    )
    assert (target / name).read_bytes() == b"%PDF"


@pytest.mark.parametrize(
    "name",
    [
        "a" * 251 + ".pdf",  # exactly at the limit: untouched
        "a" * 400 + ".pdf",
        "長" * 200 + ".pdf",  # 3-byte characters: the cut must not land inside one
        "😀" * 100 + ".png",  # 4-byte characters
        "é" * 200,  # 2-byte characters, no extension at all
        "長" * 100,
        "x" * 300 + ".tar.gz",
    ],
)
def test_cap_filename_bytes(name):
    """id: ADR-0005"""
    from email_to_disk.acquire.attachments import MAX_FILENAME_BYTES, cap_filename_bytes

    capped = cap_filename_bytes(name)

    assert len(capped.encode("utf-8")) <= MAX_FILENAME_BYTES == 255
    capped.encode("utf-8").decode("utf-8")  # valid UTF-8: cut on a character boundary
    if len(name.encode("utf-8")) <= 255:
        assert capped == name
    suffix = "." + name.rsplit(".", 1)[1] if "." in name else ""
    assert capped.endswith(suffix)
    assert name.startswith(capped.removesuffix(suffix))


def test_cap_filename_bytes_survives_a_lone_surrogate():
    """A header that decoded badly can leave one in the name. Measuring it must
    not raise: that is the crash this cap exists to prevent.

    id: ADR-0005
    """
    from email_to_disk.acquire.attachments import cap_filename_bytes

    capped = cap_filename_bytes("ab\udc80" * 200 + ".pdf")

    assert capped.endswith(".pdf")
    assert len(capped.encode("utf-8", errors="surrogatepass")) <= 255


def test_collision_suffixes_respect_the_byte_cap(tmp_path):
    """255 bytes exactly, twice over: `_2` would make it 257 and `_10` 258.

    id: ADR-0005
    """
    exactly_255 = "長" * 83 + "ab" + ".pdf"
    assert len(exactly_255.encode("utf-8")) == 255
    raw = message_with_attachments(
        [
            (exactly_255, f"payload {n}".encode(), "application", "pdf")
            for n in range(12)
        ]
    )
    target = tmp_path / "msg"
    target.mkdir()

    result = extract_body_and_attachments(parse(raw), target)

    assert len(set(result.attachments)) == 12, "every attachment kept, none overwritten"
    assert all(len(name.encode("utf-8")) <= 255 for name in result.attachments)
    assert all(name.endswith(".pdf") for name in result.attachments)
    assert sorted(result.attachments) == written_names(target)
    assert any(name.endswith("_2.pdf") for name in result.attachments)
    assert any(name.endswith("_10.pdf") for name in result.attachments)


def test_a_capped_name_is_reused_by_an_identical_reexport(tmp_path):
    """Re-export must not pile up `_2` beside a file it already wrote, and that
    has to hold for the *capped* name, which is not the one the message carries.

    id: ADR-0005
    """
    raw = message_with_attachments([(CJK_NAME, b"%PDF", "application", "pdf")])
    target = tmp_path / "msg"
    target.mkdir()

    first = extract_body_and_attachments(parse(raw), target)
    second = extract_body_and_attachments(parse(raw), target)

    assert second.attachments == first.attachments
    assert len(written_names(target)) == 1


# --------------------------------------------------------------------------
# One bad message must not stall the stream (audit RC11)
# --------------------------------------------------------------------------


def unit_folder(settings: PipelineSettings, uid: int) -> Path | None:
    found = [
        d for d in exported_dirs(settings.output_dir) if d.name.endswith(f"_{uid}")
    ]
    return found[0] if found else None


def any_folder_for(settings: PipelineSettings, uid: int) -> bool:
    """A leftover of any kind: whole, half-written or empty."""
    return any(
        p.is_dir() and p.name.endswith(f"_{uid}")
        for p in settings.output_dir.rglob("*")
    )


class Fault:
    """Make the writer fail for messages whose subject is ``Poison``, on demand.

    It writes a body first, so the failure leaves the half-written folder that
    a real ``OSError`` half way through the attachments would.
    """

    def __init__(self, monkeypatch, error: BaseException) -> None:
        self.error = error
        self.armed = True
        real = imap_module.extract_body_and_attachments

        def flaky(msg, target_dir, archive_root=None):
            if self.armed and msg["Subject"] == "Poison":
                (target_dir / "message_body.txt").write_text("half", encoding="utf-8")
                raise self.error
            return real(msg, target_dir, archive_root)

        monkeypatch.setattr(imap_module, "extract_body_and_attachments", flaky)


def test_an_overlong_attachment_name_does_not_stall_the_export(tmp_path, fake_imap):
    """The middle message used to raise OSError out of the loop: UID 30 was never
    exported, and every rerun died on UID 20 again.

    id: ADR-0005
    """
    fake_imap.messages = {
        10: plain_message("Before"),
        20: message_with_attachments([(CJK_NAME, b"%PDF", "application", "pdf")]),
        30: plain_message("After"),
    }
    settings = make_settings(tmp_path)

    export_emails(settings)

    state = stream_storage(settings).load_export_state()
    assert set(state.messages) == {"10", "20", "30"}
    assert state.failed_uids == []
    assert FakeIMAP.instances[0].fetched_uids == [10, 20, 30]
    names = written_names(unit_folder(settings, 20))
    assert len(names) == 1
    assert names[0].endswith(".pdf")
    assert len(names[0].encode("utf-8")) <= 255


@pytest.mark.parametrize(
    "error",
    [OSError(36, "File name too long"), ValueError("unreadable header")],
    ids=["OSError", "ValueError"],
)
def test_a_write_failure_records_the_uid_and_the_stream_continues(
    tmp_path, fake_imap, monkeypatch, capsys, error
):
    """id: ADR-0005"""
    fake_imap.messages = {
        10: plain_message("Before"),
        20: plain_message("Poison"),
        30: plain_message("After"),
    }
    Fault(monkeypatch, error)
    settings = make_settings(tmp_path)

    export_emails(settings)

    out = capsys.readouterr().out
    state = stream_storage(settings).load_export_state()
    assert FakeIMAP.instances[0].fetched_uids == [10, 20, 30]
    assert set(state.messages) == {"10", "30"}
    assert state.failed_uids == [20]
    assert state.highest_uid_seen == 30, (
        "the cursor moved past it; later mail is not held back"
    )
    assert not any_folder_for(settings, 20), "no half-written folder is left behind"
    assert len(exported_dirs(settings.output_dir)) == 2
    reason = [
        line for line in out.splitlines() if "UID 20" in line and "fail" in line.lower()
    ]
    assert len(reason) == 1, out
    assert type(error).__name__ in reason[0]
    assert str(error) in reason[0]
    folder = f"{PRIMARY_SLUG}/INBOX/2025-03-03/2025-03-03_1000_Poison_20"
    assert f"removed the half-written folder {folder}" in reason[0]
    assert "Exported 2, skipped 0 already present, 1 failed." in out


def test_a_failed_uid_is_retried_and_cleared_once_it_can_be_written(
    tmp_path, fake_imap, monkeypatch
):
    """id: ADR-0005"""
    fake_imap.messages = {
        10: plain_message("Before"),
        20: plain_message("Poison"),
        30: plain_message("After"),
    }
    fault = Fault(monkeypatch, OSError(36, "File name too long"))
    settings = make_settings(tmp_path)
    export_emails(settings)

    fault.armed = False
    export_emails(settings)

    second = FakeIMAP.instances[1]
    assert second.fetched_uids == [20], "only the failed UID is fetched again"
    state = stream_storage(settings).load_export_state()
    assert state.failed_uids == []
    assert set(state.messages) == {"10", "20", "30"}
    assert (unit_folder(settings, 20) / "message_body.txt").read_text(
        encoding="utf-8"
    ) != "half"


def test_a_persistent_failure_is_retried_every_run_without_holding_back_new_mail(
    tmp_path, fake_imap, monkeypatch
):
    """id: ADR-0005"""
    fake_imap.messages = {10: plain_message("Poison"), 20: plain_message("After")}
    Fault(monkeypatch, OSError(36, "File name too long"))
    settings = make_settings(tmp_path)
    export_emails(settings)

    FakeIMAPConfig.messages = {**FakeIMAPConfig.messages, 30: plain_message("Later")}
    export_emails(settings)

    second = FakeIMAP.instances[1]
    assert second.fetched_uids == [10, 30]
    state = stream_storage(settings).load_export_state()
    assert state.failed_uids == [10], "recorded once, not once per run"
    assert set(state.messages) == {"20", "30"}
    assert not any_folder_for(settings, 10)


def test_a_folder_that_existed_before_the_call_is_never_deleted(
    tmp_path, fake_imap, monkeypatch, capsys
):
    """A --full re-export writes into the folder the message already has. When
    that write fails, the folder holds the previous run's export: it stays.

    id: ADR-0005
    """
    fake_imap.messages = {10: plain_message("Poison")}
    fault = Fault(monkeypatch, OSError(28, "No space left on device"))
    fault.armed = False
    settings = make_settings(tmp_path)
    export_emails(settings)
    before = unit_folder(settings, 10)
    exported = sorted(p.name for p in before.iterdir())
    capsys.readouterr()

    fault.armed = True
    export_emails(make_settings(tmp_path, force=True))

    out = capsys.readouterr().out
    assert before.is_dir()
    assert set(exported) <= {p.name for p in before.iterdir()}
    reason = [
        line for line in out.splitlines() if "UID 10" in line and "fail" in line.lower()
    ]
    assert len(reason) == 1, out
    assert "left" in reason[0] and "existed before" in reason[0]
    assert "removed" not in reason[0]


def test_a_new_folder_that_already_held_files_is_left_in_place(
    tmp_path, fake_imap, monkeypatch, capsys
):
    """The folder name is derived from date, subject and UID, so it can already
    exist without the state knowing it. Files this call did not write are not ours.

    id: ADR-0005
    """
    raw = plain_message("Poison")
    fake_imap.messages = {20: raw}
    Fault(monkeypatch, OSError(36, "File name too long"))
    settings = make_settings(tmp_path)
    when = email_tools.EmailTools.parse_header_date(parse(raw), settings.zone)
    stray = stream_storage(settings).create_unit_dir(when, "Poison", "20")
    (stray / "keep.txt").write_text("not this call's", encoding="utf-8")

    export_emails(settings)

    out = capsys.readouterr().out
    assert (stray / "keep.txt").read_text(encoding="utf-8") == "not this call's"
    assert stream_storage(settings).load_export_state().failed_uids == [20]
    reason = [
        line for line in out.splitlines() if "UID 20" in line and "fail" in line.lower()
    ]
    assert len(reason) == 1 and "left" in reason[0], out


def test_ctrl_c_in_the_writer_still_aborts_and_is_not_recorded_as_a_failure(
    tmp_path, fake_imap, monkeypatch, capsys
):
    """id: ADR-0005"""
    fake_imap.messages = {
        10: plain_message("Before"),
        20: plain_message("Poison"),
        30: plain_message("After"),
    }
    Fault(monkeypatch, KeyboardInterrupt())
    settings = make_settings(tmp_path)

    export_emails(settings)

    assert "Interrupted" in capsys.readouterr().out
    assert FakeIMAP.instances[0].fetched_uids == [10, 20]
    state = stream_storage(settings).load_export_state()
    assert set(state.messages) == {"10"}
    assert state.failed_uids == []


# --------------------------------------------------------------------------
# Per-message metadata
# --------------------------------------------------------------------------


def test_metadata_records_uid_and_a_real_date(tmp_path, fake_imap):
    """id: ADR-0005"""
    fake_imap.messages = {77: plain_message("Dated")}
    settings = make_settings(tmp_path)

    export_emails(settings)

    directory = exported_dirs(settings.output_dir)[0]
    metadata = json.loads((directory / UNIT_METADATA_FILENAME).read_text())
    assert metadata["uid"] == 77
    assert metadata["uidvalidity"] == 9000
    assert metadata["folder"] == "INBOX"
    assert metadata["date_synthesised"] is False


def test_metadata_flags_a_synthesised_date(tmp_path, fake_imap):
    """id: ADR-0005"""
    fake_imap.messages = {5: plain_message("Undated", date=None)}
    settings = make_settings(tmp_path)

    export_emails(settings)

    directory = exported_dirs(settings.output_dir)[0]
    metadata = json.loads((directory / UNIT_METADATA_FILENAME).read_text())
    assert metadata["date_synthesised"] is True
    # The synthesised timestamp is still a parseable datetime.
    assert datetime.fromisoformat(metadata["date"])


# --------------------------------------------------------------------------
# Threading headers (Message-ID / In-Reply-To / References)
# --------------------------------------------------------------------------


def raw_message(headers: str, body: str = "Body") -> bytes:
    """A raw RFC 5322 message from a literal header block.

    Used instead of EmailMessage for these tests: EmailMessage's own header
    folding would normalise away the exact multi-line/multi-value shapes
    being tested here.
    """
    return (headers.rstrip("\r\n") + "\r\n\r\n" + body + "\r\n").encode("utf-8")


def test_threading_headers_are_captured_and_brackets_stripped(tmp_path, fake_imap):
    """id: ADR-0005"""
    fake_imap.messages = {
        1: raw_message(
            "Subject: Reply\r\n"
            "From: a@example.invalid\r\n"
            f"Date: {DATE}\r\n"
            "Message-ID: <reply-1@example.invalid>\r\n"
            "In-Reply-To: <root-1@example.invalid>\r\n"
            "References: <root-1@example.invalid>"
        )
    }
    settings = make_settings(tmp_path)

    export_emails(settings)

    metadata = json.loads(
        (exported_dirs(settings.output_dir)[0] / UNIT_METADATA_FILENAME).read_text()
    )
    assert metadata["message_id"] == "reply-1@example.invalid"
    assert metadata["in_reply_to"] == ["root-1@example.invalid"]
    assert metadata["references"] == ["root-1@example.invalid"]


def test_threading_headers_absent_produce_clean_empty_values(tmp_path, fake_imap):
    """id: ADR-0005"""
    fake_imap.messages = {2: plain_message("No threading headers")}
    settings = make_settings(tmp_path)

    export_emails(settings)

    metadata = json.loads(
        (exported_dirs(settings.output_dir)[0] / UNIT_METADATA_FILENAME).read_text()
    )
    assert metadata["message_id"] == ""
    assert metadata["in_reply_to"] == []
    assert metadata["references"] == []


def test_a_folded_references_header_keeps_root_first_parent_last(tmp_path, fake_imap):
    """id: ADR-0005"""
    fake_imap.messages = {
        3: raw_message(
            "Subject: Thread\r\n"
            "From: a@example.invalid\r\n"
            f"Date: {DATE}\r\n"
            "Message-ID: <leaf@example.invalid>\r\n"
            "References: <root@example.invalid>\r\n"
            " <middle@example.invalid>\r\n"
            "\t<parent@example.invalid>"
        )
    }
    settings = make_settings(tmp_path)

    export_emails(settings)

    metadata = json.loads(
        (exported_dirs(settings.output_dir)[0] / UNIT_METADATA_FILENAME).read_text()
    )
    assert metadata["references"] == [
        "root@example.invalid",
        "middle@example.invalid",
        "parent@example.invalid",
    ]


def test_multiple_in_reply_to_identifiers_are_all_kept(tmp_path, fake_imap):
    """id: ADR-0005"""
    fake_imap.messages = {
        4: raw_message(
            "Subject: Merged reply\r\n"
            "From: a@example.invalid\r\n"
            f"Date: {DATE}\r\n"
            "In-Reply-To: <first@example.invalid> <second@example.invalid>"
        )
    }
    settings = make_settings(tmp_path)

    export_emails(settings)

    metadata = json.loads(
        (exported_dirs(settings.output_dir)[0] / UNIT_METADATA_FILENAME).read_text()
    )
    assert metadata["in_reply_to"] == [
        "first@example.invalid",
        "second@example.invalid",
    ]


def test_a_malformed_message_id_does_not_abort_the_export(tmp_path, fake_imap):
    """id: ADR-0005"""
    fake_imap.messages = {
        5: (
            b"Subject: Bad header\r\n"
            b"From: a@example.invalid\r\n"
            b"Date: " + DATE.encode() + b"\r\n"
            b"Message-ID: <abc\xff\xfe@example.invalid>\r\n"
            b"\r\nBody\r\n"
        )
    }
    settings = make_settings(tmp_path)

    export_emails(settings)  # must not raise

    directories = exported_dirs(settings.output_dir)
    assert len(directories) == 1
    metadata = json.loads((directories[0] / UNIT_METADATA_FILENAME).read_text())
    # Invalid bytes are dropped rather than raised on; the id stays usable.
    assert metadata["message_id"] == "abc@example.invalid"


def test_parse_message_id_keeps_only_the_first_of_several():
    """id: ADR-0005"""
    assert parse_message_id("<one@a> <two@b>") == "one@a"


def test_parse_message_ids_recovers_bare_ids_without_brackets():
    # Not RFC-conformant, but some servers emit ids with no delimiters at all.
    """id: ADR-0005"""
    assert parse_message_ids("bare-id@example.invalid") == ["bare-id@example.invalid"]


def test_parse_message_ids_of_an_absent_header_is_empty():
    """id: ADR-0005"""
    assert parse_message_ids(None) == []
    assert parse_message_id(None) == ""


def test_extract_threading_headers_from_a_parsed_message():
    """id: ADR-0005"""
    msg = parse(
        raw_message(
            "Subject: X\r\n"
            "Message-ID: <m@x>\r\n"
            "In-Reply-To: <p@x>\r\n"
            "References: <root@x> <p@x>"
        )
    )
    threading = extract_threading_headers(msg)
    assert threading == ThreadingHeaders(
        message_id="m@x", in_reply_to=["p@x"], references=["root@x", "p@x"]
    )


# --------------------------------------------------------------------------
# Forwarded messages, charset labels, and which rendering becomes the body
# --------------------------------------------------------------------------


def forwarded_message(
    with_filename: bool = False, inner_attachment: bool = False
) -> bytes:
    inner = EmailMessage()
    inner["Subject"] = "Vertragsende zum 31.12."
    inner["From"] = "boss@example.invalid"
    inner["To"] = "sender@example.invalid"
    inner["Date"] = DATE
    inner.set_content("FORWARDED_MARKER: offener Betrag 12.345,67 EUR.")
    if inner_attachment:
        inner.add_attachment(
            b"%PDF-1.4", maintype="application", subtype="pdf", filename="innen.pdf"
        )

    outer = EmailMessage()
    outer["Subject"] = "Fwd: Vertrag"
    outer["From"] = "sender@example.invalid"
    outer["Date"] = DATE
    outer.set_content("OUTER_MARKER: siehe unten.")
    if with_filename:
        outer.add_attachment(inner, filename="weitergeleitet.eml")
    else:
        outer.add_attachment(inner)
    return outer.as_bytes()


@pytest.mark.parametrize("with_filename", [False, True])
def test_a_forwarded_message_reaches_the_body_file(tmp_path, with_filename):
    """id: ADR-0005"""
    target = tmp_path / "msg"
    target.mkdir()

    extract_body_and_attachments(parse(forwarded_message(with_filename)), target)

    body = (target / "message_body.txt").read_text(encoding="utf-8")
    # The outer message's own body must survive alongside the forwarded one.
    assert "OUTER_MARKER" in body
    assert "FORWARDED_MARKER: offener Betrag 12.345,67 EUR." in body
    # The forwarded headers travel with the text they belong to.
    assert "--- Forwarded message ---" in body
    assert "From: boss@example.invalid" in body
    assert "Subject: Vertragsende zum 31.12." in body


def test_a_forwarded_messages_own_attachments_land_on_disk(tmp_path):
    """id: ADR-0005"""
    target = tmp_path / "msg"
    target.mkdir()

    result = extract_body_and_attachments(
        parse(forwarded_message(inner_attachment=True)), target
    )

    assert "innen.pdf" in result.attachments
    assert (target / "innen.pdf").read_bytes() == b"%PDF-1.4"


def text_part(charset_label: str | None, text: str) -> bytes:
    header = f'; charset="{charset_label}"' if charset_label else ""
    return (
        b"Subject: Charset\r\nFrom: sender@example.invalid\r\n"
        b"Date: " + DATE.encode() + b"\r\nMIME-Version: 1.0\r\n"
        b"Content-Type: text/plain" + header.encode() + b"\r\n"
        b"Content-Transfer-Encoding: 8bit\r\n\r\n" + text.encode("utf-8")
    )


UMLAUT_BODY = "Kündigung: Betrag 12.345,67 € – Grüße"


@pytest.mark.parametrize(
    "label",
    ["us-ascii", "US-ASCII", "iso-8859-1", "windows-1252", "x-invented-42", None],
)
def test_a_mislabelled_charset_does_not_delete_characters(tmp_path, label):
    # errors="ignore" made the first candidate charset always "succeed", so a
    # body declared us-ascii lost every accented character and the euro sign
    # without anything failing.
    """id: ADR-0005"""
    target = tmp_path / "msg"
    target.mkdir()

    extract_body_and_attachments(parse(text_part(label, UMLAUT_BODY)), target)

    assert (target / "message_body.txt").read_text(encoding="utf-8") == UMLAUT_BODY


def test_a_leading_byte_order_mark_is_not_part_of_the_body(tmp_path):
    """id: ADR-0005"""
    target = tmp_path / "msg"
    target.mkdir()

    extract_body_and_attachments(parse(text_part("utf-8", "﻿" + UMLAUT_BODY)), target)

    assert (target / "message_body.txt").read_text(encoding="utf-8") == UMLAUT_BODY


def test_a_genuine_single_byte_charset_is_still_honoured(tmp_path):
    """id: ADR-0005"""
    raw = (
        b"Subject: Latin\r\nFrom: sender@example.invalid\r\n"
        b"Date: " + DATE.encode() + b"\r\nMIME-Version: 1.0\r\n"
        b'Content-Type: text/plain; charset="iso-8859-1"\r\n'
        b"Content-Transfer-Encoding: 8bit\r\n\r\n"
        + "Grüße aus München".encode("iso-8859-1")
    )
    target = tmp_path / "msg"
    target.mkdir()

    extract_body_and_attachments(parse(raw), target)

    assert (target / "message_body.txt").read_text(
        encoding="utf-8"
    ) == "Grüße aus München"


PLACEHOLDER = (
    "This email contains formatting that cannot be displayed. "
    "Please view it in an HTML-capable mail reader."
)
HTML_CONTENT = (
    "<html><body><p>Sehr geehrte Frau Meyer,</p>"
    "<p>wir bieten Ihnen den Vertrag zu 84.500 EUR netto an, gueltig bis 30.04.2025.</p>"
    "</body></html>"
)


def test_a_placeholder_plain_part_does_not_beat_the_real_html_content(tmp_path):
    """id: ADR-0005"""
    msg = EmailMessage()
    msg["Subject"] = "Vertragsangebot"
    msg["Date"] = DATE
    msg.set_content(PLACEHOLDER)
    msg.add_alternative(HTML_CONTENT, subtype="html")
    target = tmp_path / "msg"
    target.mkdir()

    result = extract_body_and_attachments(parse(msg.as_bytes()), target)

    body = (target / "message_body.txt").read_text(encoding="utf-8")
    assert "84.500 EUR netto" in body
    assert PLACEHOLDER not in body
    assert result.body_from_html is True


def test_an_html_body_that_converts_to_nothing_is_reported(tmp_path, capsys):
    """id: ADR-0005"""
    msg = EmailMessage()
    msg["Subject"] = "Leer"
    msg["Date"] = DATE
    msg.set_content("<html><body><!-- nichts --></body></html>", subtype="html")
    target = tmp_path / "msg"
    target.mkdir()

    result = extract_body_and_attachments(parse(msg.as_bytes()), target)

    assert not (target / "message_body.txt").exists()
    # An empty conversion used to be recorded as a successful HTML-derived body.
    assert result.body_from_html is False
    assert result.body_chars == 0
    assert "no readable text could be extracted" in capsys.readouterr().out


def test_an_unclosed_head_in_an_html_only_message_still_produces_a_body(tmp_path):
    """id: ADR-0005"""
    msg = EmailMessage()
    msg["Subject"] = "Rechnung"
    msg["Date"] = DATE
    msg.set_content(
        '<html><head><meta charset="utf-8"><title>Rechnung</title>'
        "<body><p>Rechnung ueber 4.200,00 EUR, faellig am 31.03.2025.</p></body></html>",
        subtype="html",
    )
    target = tmp_path / "msg"
    target.mkdir()

    result = extract_body_and_attachments(parse(msg.as_bytes()), target)

    assert "4.200,00 EUR" in (target / "message_body.txt").read_text(encoding="utf-8")
    assert result.body_chars > 0


@contextmanager
def machine_zone(name: str):
    """Run as if the exporting machine's clock were set to another zone.

    tests/conftest.py pins Europe/Berlin for the whole suite; this changes it
    for one block and puts it back.
    """
    previous = os.environ.get("TZ")
    os.environ["TZ"] = name
    time.tzset()
    try:
        yield
    finally:
        if previous is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = previous
        time.tzset()


MACHINE_ZONES = ("Europe/Berlin", "UTC", "America/New_York")


# These two expected a 10:00 folder for a `+0100` 10:00 header and got 09:00 on
# a UTC runner (review RP2), until the archive filed in its own declared zone.
@pytest.mark.parametrize("machine", MACHINE_ZONES)
def test_a_message_without_a_subject_still_gets_a_folder_name(
    tmp_path, fake_imap, machine
):
    """id: ADR-0005"""
    raw = (
        b"From: sender@example.invalid\r\nTo: me@example.invalid\r\n"
        b"Date: " + DATE.encode() + b"\r\n\r\nOhne Betreff\r\n"
    )
    fake_imap.messages = {5: raw}
    settings = make_settings(tmp_path)

    with machine_zone(machine):
        export_emails(settings)

    names = [p.name for p in exported_dirs(settings.output_dir)]
    assert names == ["2025-03-03_1000_No_Subject_5"]


@pytest.mark.parametrize("machine", MACHINE_ZONES)
def test_a_uidvalidity_change_leaves_only_one_copy_of_each_message(
    tmp_path, fake_imap, machine
):
    """id: ADR-0005"""
    fake_imap.messages = {10: plain_message("Vertrag"), 20: plain_message("Rechnung")}
    settings = make_settings(tmp_path)
    with machine_zone(machine):
        export_emails(settings)

    FakeIMAPConfig.uidvalidity = 9001
    fake_imap.messages = {110: plain_message("Vertrag"), 120: plain_message("Rechnung")}
    with machine_zone(machine):
        export_emails(settings)

    storage = ArchiveStorage(settings.output_dir)
    visible = [p.name for p in storage.list_unit_dirs() if (p / "email.eml").exists()]
    assert sorted(visible) == [
        "2025-03-03_1000_Rechnung_120",
        "2025-03-03_1000_Vertrag_110",
    ]
    # Moved aside inside the stream's own tree, never deleted.
    superseded = stream_storage(settings).base_path / ".superseded-uidvalidity-9000"
    assert sorted(
        p.name for p in superseded.rglob("*") if (p / "email.eml").exists()
    ) == [
        "2025-03-03_1000_Rechnung_20",
        "2025-03-03_1000_Vertrag_10",
    ]


def test_a_genuine_alternative_pair_still_keeps_the_plain_rendering(tmp_path):
    """id: ADR-0005"""
    text = (
        "Sehr geehrte Frau Meyer,\n\n"
        "wir bieten Ihnen den Vertrag zu 84.500 EUR netto an, gueltig bis 30.04.2025.\n\n"
        "Mit freundlichen Gruessen\nA. Sender"
    )
    msg = EmailMessage()
    msg["Subject"] = "Angebot"
    msg["Date"] = DATE
    msg.set_content(text)
    msg.add_alternative(
        "<html><body>"
        "<p>Sehr geehrte Frau Meyer,</p>"
        "<p>wir bieten Ihnen den Vertrag zu <b>84.500 EUR</b> netto an, "
        "gueltig bis 30.04.2025.</p>"
        "<p>Mit freundlichen Gruessen<br>A. Sender</p></body></html>",
        subtype="html",
    )
    target = tmp_path / "msg"
    target.mkdir()

    result = extract_body_and_attachments(parse(msg.as_bytes()), target)

    assert result.body_from_html is False
    assert (target / "message_body.txt").read_text(encoding="utf-8").count(
        "84.500 EUR"
    ) == 1


def test_raw_8bit_attachment_filename_survives_export(tmp_path, fake_imap):
    """Bug 8: a filename sent as raw 8-bit bytes rather than as an RFC 2047
    encoded word reached the default Compat32 policy already mangled to U+FFFD.
    U+FFFD is lossy, so nothing downstream could repair it - and the name is
    what SourceRef.file cites, so an extracted fact pointed at a file whose
    name did not exist.

    id: ADR-0005
    """
    fake_imap.messages = {
        6: (
            b"Subject: Anhang\r\n"
            b"From: a@example.invalid\r\n"
            b"Date: " + DATE.encode() + b"\r\n"
            b'Content-Type: multipart/mixed; boundary="X"\r\n'
            b"MIME-Version: 1.0\r\n"
            b"\r\n--X\r\n"
            b"Content-Type: text/plain\r\n\r\nHallo\r\n"
            b"--X\r\n"
            b"Content-Type: application/pdf\r\n"
            b'Content-Disposition: attachment; filename="R\xc3\xa9sum\xc3\xa9.pdf"\r\n'
            b"\r\n%PDF-1.4\r\n--X--\r\n"
        )
    }
    settings = make_settings(tmp_path)

    export_emails(settings)

    directories = exported_dirs(settings.output_dir)
    assert len(directories) == 1
    names = {p.name for p in directories[0].iterdir()}
    assert "Résumé.pdf" in names
    assert not any("�" in name for name in names)


def test_malformed_message_id_normalises_the_same_under_either_policy(tmp_path):
    """The identifier is opaque, so undecodable bytes carry no information and
    must not survive normalisation - however the parser represented them.

    id: ADR-0005
    """
    from email_to_disk.acquire.mail_exporter import parse_message_id

    assert parse_message_id("<abc��@example.invalid>") == "abc@example.invalid"
    assert parse_message_id("<abc@example.invalid>") == "abc@example.invalid"


# --------------------------------------------------------------------------
# Re-export reuses the recorded folder (bug 7)
# --------------------------------------------------------------------------


@contextmanager
def clock_at(moment: datetime):
    """Pin the timestamp a Date-less message gets synthesised from.

    The folder name has minute resolution, so two exports in the same minute
    collide harmlessly - which is exactly why this went unnoticed. Every test
    below has to place its runs in different minutes to say anything.

    ``moment`` is a wall time in the zone the clock is asked for, which for
    these tests is the archive's declared zone: an invented timestamp comes
    from ``time_frame.now``, never from the machine's own clock.
    """
    real = time_frame.datetime

    class Frozen(real):
        @classmethod
        def now(cls, tz=None):
            return moment if tz is None else moment.replace(tzinfo=tz)

    time_frame.datetime = Frozen
    try:
        yield
    finally:
        time_frame.datetime = real


def dateless_message(
    subject: str = "Kein Datum", body: str = "No Date header here."
) -> bytes:
    """A message with no Date header, so its folder timestamp is invented."""
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = "sender@example.invalid"
    msg.set_content(body)
    return msg.as_bytes()


def test_a_dateless_message_reexported_does_not_get_a_second_folder(
    tmp_path, fake_imap
):
    """Bug 7. --full re-derives the folder name, and a synthesised timestamp
    makes it a different name every minute - so the same message ends up in two
    folders, and every later stage reads it as two messages.

    id: ADR-0005
    """
    fake_imap.messages = {7: dateless_message()}
    settings = make_settings(tmp_path)
    with clock_at(datetime(2026, 8, 9, 18, 27)):
        export_emails(settings)
    first = exported_dirs(settings.output_dir)
    assert len(first) == 1

    with clock_at(datetime(2026, 8, 9, 18, 45)):
        export_emails(make_settings(tmp_path, force=True))

    after = exported_dirs(settings.output_dir)
    assert [p.name for p in after] == [p.name for p in first], (
        "one message, two folders"
    )


def test_the_reexported_body_lands_in_the_reused_folder(tmp_path, fake_imap):
    """Reuse must not mean 'skip': --full exists to overwrite what is on disk.

    id: ADR-0005
    """
    fake_imap.messages = {7: dateless_message()}
    settings = make_settings(tmp_path)
    with clock_at(datetime(2026, 8, 9, 18, 27)):
        export_emails(settings)

    FakeIMAPConfig.messages = {7: dateless_message(body="REEXPORTED")}
    with clock_at(datetime(2026, 8, 9, 18, 45)):
        export_emails(make_settings(tmp_path, force=True))

    folders = exported_dirs(settings.output_dir)
    assert len(folders) == 1
    assert b"REEXPORTED" in (folders[0] / "email.eml").read_bytes()


def test_the_recorded_synthesised_date_is_kept_rather_than_reinvented(
    tmp_path, fake_imap
):
    """The folder name and export_metadata.json must not disagree about when
    the message is filed - a later stage reads the metadata, a human reads the
    name.

    id: ADR-0005
    """
    fake_imap.messages = {7: dateless_message()}
    settings = make_settings(tmp_path)
    with clock_at(datetime(2026, 8, 9, 18, 27)):
        export_emails(settings)

    with clock_at(datetime(2026, 8, 9, 18, 45)):
        export_emails(make_settings(tmp_path, force=True))

    folder = exported_dirs(settings.output_dir)[0]
    metadata = json.loads((folder / UNIT_METADATA_FILENAME).read_text())
    assert metadata["date"].startswith("2026-08-09T18:27")
    assert metadata["date_synthesised"] is True
    assert "2026-08-09_1827" in folder.name


def test_a_uidvalidity_change_still_gets_fresh_folders(tmp_path, fake_imap):
    """The one case where reuse would be wrong: those UIDs no longer identify
    those messages, and the old folders have been moved aside.

    id: ADR-0005
    """
    fake_imap.messages = {7: dateless_message()}
    settings = make_settings(tmp_path)
    with clock_at(datetime(2026, 8, 9, 18, 27)):
        export_emails(settings)

    fake_imap.uidvalidity = 9001
    with clock_at(datetime(2026, 8, 9, 18, 45)):
        export_emails(settings)

    live = exported_dirs(settings.output_dir)
    visible = [p for p in live if not any(part.startswith(".") for part in p.parts)]
    assert len(visible) == 1
    assert "1845" in visible[0].name, "a superseded folder must not be written into"


def test_a_folder_the_user_deleted_is_recreated_rather_than_skipped(
    tmp_path, fake_imap
):
    """id: ADR-0005"""
    import shutil

    fake_imap.messages = {7: dateless_message()}
    settings = make_settings(tmp_path)
    with clock_at(datetime(2026, 8, 9, 18, 27)):
        export_emails(settings)
    shutil.rmtree(exported_dirs(settings.output_dir)[0])

    with clock_at(datetime(2026, 8, 9, 18, 45)):
        export_emails(make_settings(tmp_path, force=True))

    assert len(exported_dirs(settings.output_dir)) == 1


def test_a_message_with_a_date_header_is_unaffected(tmp_path, fake_imap):
    """Its name was always stable; this must not change where it lands.

    id: ADR-0005
    """
    fake_imap.messages = {10: plain_message("First")}
    settings = make_settings(tmp_path)
    export_emails(settings)
    before = exported_dirs(settings.output_dir)

    export_emails(make_settings(tmp_path, force=True))

    assert [p.name for p in exported_dirs(settings.output_dir)] == [
        p.name for p in before
    ]


# --------------------------------------------------------------------------
# Identity: a re-export finds the folder it already has (feature 5)
# --------------------------------------------------------------------------


def identified_message(
    message_id: str, subject: str = "Rechnung", body: str = "Hallo"
) -> bytes:
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = "sender@example.invalid"
    msg["Date"] = DATE
    msg["Message-ID"] = message_id
    msg.set_content(body)
    return msg.as_bytes()


def test_the_same_message_under_a_new_uid_reuses_its_folder(tmp_path, fake_imap):
    """Bug 26's shape at the root rather than after the fact. A thread dragged
    back in by a mail client reappears under a new UID; dedupe finds that
    afterwards, and this stops it happening.

    id: ADR-0005
    """
    fake_imap.messages = {10: identified_message("<same@example.test>")}
    settings = make_settings(tmp_path)
    export_emails(settings)
    first = exported_dirs(settings.output_dir)
    assert len(first) == 1

    # Same message, new UID, and the cursor rewound so it is fetched again.
    FakeIMAPConfig.messages = {77: identified_message("<same@example.test>")}
    storage = stream_storage(settings)
    state = storage.load_export_state()
    state.highest_uid_seen = 0
    storage.save_export_state(state)

    export_emails(settings)

    assert [p.name for p in exported_dirs(settings.output_dir)] == [
        p.name for p in first
    ]


def test_a_reused_message_id_with_different_content_keeps_both(
    tmp_path, fake_imap, capsys
):
    """A Message-ID alone is not enough to act on - the same refusal dedupe
    makes. Overwriting here would destroy a message.

    id: ADR-0005
    """
    fake_imap.messages = {
        10: identified_message("<recycled@example.test>", body="First message")
    }
    settings = make_settings(tmp_path)
    export_emails(settings)

    FakeIMAPConfig.messages = {
        77: identified_message(
            "<recycled@example.test>", subject="Anderes", body="Different"
        )
    }
    storage = stream_storage(settings)
    state = storage.load_export_state()
    state.highest_uid_seen = 0
    storage.save_export_state(state)

    export_emails(settings)

    assert len(exported_dirs(settings.output_dir)) == 2
    assert "different content" in capsys.readouterr().out


def test_two_messages_with_no_message_id_and_one_body_stay_apart(tmp_path, fake_imap):
    """The over-merge this feature nearly shipped: a body-only digest made
    every "Danke" one message and lost the rest.

    id: ADR-0005
    """
    fake_imap.messages = {
        10: plain_message("Rechnung 1", body="Danke"),
        20: plain_message("Rechnung 2", body="Danke"),
    }
    export_emails(make_settings(tmp_path))

    assert len(exported_dirs(make_settings(tmp_path).output_dir)) == 2


def test_the_identity_is_written_into_the_metadata(tmp_path, fake_imap):
    """id: ADR-0005"""
    fake_imap.messages = {10: identified_message("<stamped@example.test>")}
    settings = make_settings(tmp_path)
    export_emails(settings)

    folder = exported_dirs(settings.output_dir)[0]
    metadata = json.loads((folder / UNIT_METADATA_FILENAME).read_text())

    assert metadata["message_identity"] == "mid:stamped@example.test"
    assert metadata["content_digest"]


def test_the_index_is_backfilled_for_an_archive_that_predates_it(
    tmp_path, fake_imap, capsys
):
    """An existing mailbox has no index. The first run after this change builds
    one from what is already on disk, or the feature does nothing until every
    message has been re-exported.

    id: ADR-0005
    """
    fake_imap.messages = {10: identified_message("<old@example.test>")}
    settings = make_settings(tmp_path)
    export_emails(settings)

    # Simulate an export written before feature 5: no index, no identity field.
    storage = stream_storage(settings)
    state = storage.load_export_state()
    state.identities = {}
    storage.save_export_state(state)
    folder = exported_dirs(settings.output_dir)[0]
    metadata = json.loads((folder / UNIT_METADATA_FILENAME).read_text())
    del metadata["message_identity"]
    (folder / UNIT_METADATA_FILENAME).write_text(json.dumps(metadata), encoding="utf-8")

    state = storage.load_export_state()
    added = backfill_identities(storage, state)

    assert added == 1
    assert state.path_for_identity("mid:old@example.test") is not None
    assert "read from email.eml" in capsys.readouterr().out


def test_the_index_survives_a_state_file_written_before_it_existed(tmp_path):
    """Adding the field must not invalidate an existing state - that would force
    a full re-export to gain an index rebuildable from the folders.

    id: ADR-0005
    """
    import json as _json

    storage = ArchiveStorage(tmp_path / "Mailbox")
    storage.base_path.mkdir(parents=True, exist_ok=True)
    storage.export_state_file.write_text(
        _json.dumps(
            {
                "schema_version": 1,
                "server": "s",
                "folder": "INBOX",
                "uidvalidity": 1,
                "highest_uid_seen": 10,
                "messages": {"10": "2025-03/x_10"},
                "failed_uids": [],
            }
        ),
        encoding="utf-8",
    )

    state = storage.load_export_state()

    assert state.identities == {}
    assert state.messages == {"10": "2025-03/x_10"}


# --------------------------------------------------------------------------
# What the export recovered (feature 4)
# --------------------------------------------------------------------------


def empty_html_message(subject: str = "Nothing readable") -> bytes:
    """An HTML body that converts to no text - the defect this feature names.

    Not a contrived shape: it is what the <meta> regression and bug 18 produced
    from ordinary mail, and both were found by accident rather than by a count.
    """
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = "sender@example.invalid"
    msg["Date"] = DATE
    msg.set_content(
        "<html><head><style>p{color:red}</style></head></html>", subtype="html"
    )
    return msg.as_bytes()


def test_the_metadata_records_what_the_extraction_produced(tmp_path, fake_imap):
    """id: ADR-0005"""
    fake_imap.messages = {77: plain_message("Dated", body="a body")}
    settings = make_settings(tmp_path)

    export_emails(settings)

    metadata = json.loads(
        (exported_dirs(settings.output_dir)[0] / UNIT_METADATA_FILENAME).read_text()
    )
    assert metadata["body_outcome"] == "text"
    assert metadata["body_chars"] == len("a body")


def test_an_html_body_that_yields_nothing_is_recorded_as_the_failure_it_is(
    tmp_path, fake_imap
):
    """id: ADR-0005"""
    fake_imap.messages = {5: empty_html_message()}
    settings = make_settings(tmp_path)

    export_emails(settings)

    metadata = json.loads(
        (exported_dirs(settings.output_dir)[0] / UNIT_METADATA_FILENAME).read_text()
    )
    assert metadata["body_outcome"] == "html_unreadable"
    assert metadata["has_html_body"] is True


def test_the_run_summary_names_the_uids_of_the_messages_that_lost_their_text(
    tmp_path, fake_imap, capsys
):
    """The whole return on this feature: the failure is on screen at the end of
    the run, with the UIDs to go and look at, instead of being discovered later
    by noticing a message has no facts.

    id: ADR-0005
    """
    fake_imap.messages = {5: empty_html_message(), 6: plain_message("Fine")}
    settings = make_settings(tmp_path)

    export_emails(settings)

    out = capsys.readouterr().out
    assert "UID(s): 5" in out
    assert "conversion failure" in out


def test_a_clean_run_reports_the_recovery_without_a_warning(
    tmp_path, fake_imap, capsys
):
    """id: ADR-0005"""
    fake_imap.messages = {6: plain_message("Fine")}
    settings = make_settings(tmp_path)

    export_emails(settings)

    out = capsys.readouterr().out
    assert "Body text recovered from 1 of 1" in out
    assert "WARNING" not in out


def test_the_summary_is_silent_when_nothing_was_exported():
    """id: ADR-0005"""
    from collections import Counter

    assert summarise_body_outcomes(Counter(), {}) == []


def test_the_benign_classes_are_stated_without_being_alarming():
    """A bare attachment forward has no body and never did. Reporting that as a
    fault is how the number that *is* a fault gets ignored.

    id: ADR-0005
    """
    from collections import Counter

    lines = summarise_body_outcomes(
        Counter({"text": 8, "attachments_only": 2, "empty": 1}), {}
    )
    text = "\n".join(lines)

    assert "WARNING" not in text
    assert "2 message(s) carried attachments but no body text" in text
    assert "1 message(s) carried no body, no HTML and no attachments" in text


def test_a_long_list_of_failing_uids_is_truncated_not_dumped():
    """Eighty UIDs down the terminal is not a finding, it is a wall.

    id: ADR-0005
    """
    from collections import Counter

    lines = summarise_body_outcomes(
        Counter({"html_unreadable": 80}), {"html_unreadable": list(range(80))}
    )

    assert "(+60 more)" in "\n".join(lines)


# --------------------------------------------------------------------------
# ACQ-2: identity comes from the body that is kept, not the one discarded
# --------------------------------------------------------------------------


def placeholder_html_message(html_body: str, subject: str = "Mitteilung") -> bytes:
    """A bulk mailing whose text/plain half is only a placeholder.

    No Message-ID, and the same subject, sender and date as any sibling built
    this way: the HTML is the only thing that differs, which is exactly the
    shape that made two mailings one folder.
    """
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = "newsletter@example.invalid"
    msg["Date"] = DATE
    msg.set_content(PLACEHOLDER)
    msg.add_alternative(
        HTML_CONTENT.replace("</body></html>", f"<p>{html_body}</p></body></html>"),
        subtype="html",
    )
    return msg.as_bytes()


def test_two_mailings_sharing_a_placeholder_plain_part_get_their_own_folders(
    tmp_path, fake_imap
):
    """ACQ-2. Identity was digested from the plain part that
    ``prefer_html_rendering`` discards, so two mailings differing only in their
    HTML shared an identity *and* a content digest - and the second was written
    into the first one's folder, destroying the first body.

    id: ADR-0005
    """
    fake_imap.messages = {
        10: placeholder_html_message("Kuendigung 31.12.2025 bestaetigt."),
        20: placeholder_html_message("Wochenuebersicht 1.250 EUR eingegangen."),
    }
    settings = make_settings(tmp_path)

    export_emails(settings)

    dirs = exported_dirs(settings.output_dir)
    assert len(dirs) == 2

    bodies = [(d / "message_body.txt").read_text(encoding="utf-8") for d in dirs]
    # The placeholder is what identity used to be taken from; it is not the body.
    assert all(PLACEHOLDER not in b for b in bodies)

    for marker in ("Kuendigung 31.12.2025", "Wochenuebersicht 1.250 EUR"):
        holders = [
            d
            for d in dirs
            if marker in (d / "message_body.txt").read_text(encoding="utf-8")
        ]
        assert len(holders) == 1, (
            f"{marker!r} is in {len(holders)} folder(s), expected 1"
        )
        # The stored message must be the one this body was extracted from: the
        # overwrite left the first folder holding the second message's .eml.
        assert marker in readable_body_text(
            parse((holders[0] / "email.eml").read_bytes())
        )

    metadata = [json.loads((d / UNIT_METADATA_FILENAME).read_text()) for d in dirs]
    assert len({m["message_identity"] for m in metadata}) == 2
    assert len({m["content_digest"] for m in metadata}) == 2


def test_re_exporting_those_two_mailings_reuses_their_folders(tmp_path, fake_imap):
    """Keeping them apart must not mean re-exporting them creates a third copy.

    id: ADR-0005
    """
    fake_imap.messages = {
        10: placeholder_html_message("Kuendigung 31.12.2025 bestaetigt."),
        20: placeholder_html_message("Wochenuebersicht 1.250 EUR eingegangen."),
    }
    settings = make_settings(tmp_path)
    export_emails(settings)
    first = [p.name for p in exported_dirs(settings.output_dir)]

    # Rewind the cursor so both UIDs are searched again rather than skipped by
    # the incremental range.
    storage = stream_storage(settings)
    state = storage.load_export_state()
    state.highest_uid_seen = 0
    storage.save_export_state(state)

    export_emails(settings)

    assert [p.name for p in exported_dirs(settings.output_dir)] == first
    assert FakeIMAP.instances[1].fetched_uids == []


def test_backfilled_identity_comes_from_the_html_not_the_placeholder(tmp_path):
    """The same fix on the path that indexes an archive exported before
    feature 5: two units whose only difference is their HTML must not be
    indexed under one identity, which would hide one of them for good.

    id: ADR-0005
    """
    storage = ArchiveStorage(tmp_path / "Mailbox")
    state = ExportState(server="imap.example.invalid", folder="INBOX")
    for uid, html_body in (
        (1, "Kuendigung 31.12.2025."),
        (2, "Wochenuebersicht 1.250 EUR."),
    ):
        unit_dir = storage.create_unit_dir(
            datetime(2025, 3, 3, 10, 0), "Mitteilung", str(uid)
        )
        (unit_dir / "email.eml").write_bytes(placeholder_html_message(html_body))
        (unit_dir / UNIT_METADATA_FILENAME).write_text(
            json.dumps({"uid": uid, "subject": "Mitteilung"}), encoding="utf-8"
        )
        state.messages[str(uid)] = storage.relative_dir(unit_dir)

    added = backfill_identities(storage, state)

    assert added == 2
    assert len(state.identities) == 2, "one identity for two units hides one of them"


# --------------------------------------------------------------------------
# ACQ-1: adding a second stream must not fork an existing archive
# --------------------------------------------------------------------------

SECOND_ACCOUNT = ImapSettings(
    server="imap.example.invalid", username="home@example.invalid", folders=("INBOX",)
)

#: What _tree_slug makes of make_settings' primary username.
PRIMARY_SLUG = "user-example.invalid"


def as_the_old_rule_wrote_it(
    settings: PipelineSettings, folder: str = "INBOX", into: str = ""
) -> Path:
    """Move one of the primary's streams to where the old ``tree_for`` put it.

    One account exporting one folder wrote straight into ``output_dir``
    (``into`` empty); one account exporting several wrote ``<folder>/``. A
    store records unit paths relative to its own tree, so moving the tree's
    contents is the whole difference between the two layouts.
    """
    tree = settings.tree_for(settings.imap, folder)
    target = settings.output_dir / into
    target.mkdir(parents=True, exist_ok=True)
    for child in sorted(tree.iterdir()):
        child.rename(target / child.name)
    tree.rmdir()
    if not any(tree.parent.iterdir()):
        tree.parent.rmdir()
    return target


def test_adding_an_account_moves_nothing_and_resumes_the_primary(tmp_path, fake_imap):
    """ACQ-1 by construction (bug 88): the primary's directory no longer depends
    on whether a second stream exists, so a new imap.accounts entry adds a
    sibling tree instead of relocating the archive.

    id: ADR-0005
    """
    fake_imap.messages = {10: plain_message("Vertrag"), 20: plain_message("Rechnung")}
    settings = make_settings(tmp_path)
    export_emails(settings)
    before = exported_dirs(settings.output_dir)
    state_before = stream_storage(settings).load_export_state()

    connections = len(FakeIMAP.instances)
    both = make_settings(tmp_path, accounts=(SECOND_ACCOUNT,))
    export_emails(both)

    primary_server, extra_server = FakeIMAP.instances[connections:]
    assert primary_server.fetched_uids == [], "the primary resumed from its own store"
    assert extra_server.fetched_uids == [10, 20]
    assert [
        p for p in exported_dirs(settings.output_dir) if PRIMARY_SLUG in p.parts
    ] == before
    state_after = stream_storage(both).load_export_state()
    assert state_after.messages == state_before.messages
    assert state_after.highest_uid_seen == state_before.highest_uid_seen
    assert (
        settings.output_dir / "home-example.invalid" / "INBOX" / ACQUISITION_FILENAME
    ).exists()
    assert not (settings.output_dir / ACQUISITION_FILENAME).exists()


def test_adding_a_folder_moves_nothing_and_resumes_the_first(tmp_path, fake_imap):
    """id: ADR-0005"""
    fake_imap.messages = {10: plain_message("Vertrag")}
    settings = make_settings(tmp_path)
    export_emails(settings)
    before = exported_dirs(settings.output_dir)

    connections = len(FakeIMAP.instances)
    two = make_settings(tmp_path, imap={"folders": ("INBOX", "Archive")})
    export_emails(two)

    inbox, archive = FakeIMAP.instances[connections:]
    assert inbox.fetched_uids == []
    assert archive.fetched_uids == [10], (
        "the fake server holds the same mail in every folder"
    )
    assert all(path.is_dir() for path in before)
    assert stream_storage(two).load_export_state().highest_uid_seen == 10
    assert (two.tree_for(two.imap, "Archive") / ACQUISITION_FILENAME).exists()


def test_an_archive_the_old_rule_wrote_refuses_with_its_configuration_unchanged(
    tmp_path, fake_imap, capsys
):
    """One account exporting one folder used to write into output_dir itself.
    That stream now has its own tree, so the same configuration would start
    again from UID 1 there: the migration is nest, once, and explicit.

    id: ADR-0005
    """
    fake_imap.messages = {10: plain_message("Vertrag")}
    settings = make_settings(tmp_path)
    export_emails(settings)
    as_the_old_rule_wrote_it(settings)
    capsys.readouterr()

    connections = len(FakeIMAP.instances)
    with pytest.raises(SystemExit) as refusal:
        export_emails(settings)

    assert refusal.value.code == 1
    assert len(FakeIMAP.instances) == connections
    assert not (settings.output_dir / PRIMARY_SLUG).exists()
    out = capsys.readouterr().out
    assert f"Its stream's directory is: {PRIMARY_SLUG}/INBOX\n" in out
    assert str(settings.output_dir) not in out
    assert "corpus nest --dry-run" in out


def test_adding_an_account_refuses_rather_than_relocating_the_archive(
    tmp_path, fake_imap, capsys
):
    """ACQ-1, on an archive the old rule wrote: one account exporting one
    folder sat in output_dir itself, so exporting into <account>/<folder>/
    would orphan the cursor, the UID map and the identity index, and leave
    every message on disk twice.

    id: ADR-0005
    """
    fake_imap.messages = {10: plain_message("Vertrag"), 20: plain_message("Rechnung")}
    settings = make_settings(tmp_path)
    export_emails(settings)
    as_the_old_rule_wrote_it(settings)
    before = [p.name for p in exported_dirs(settings.output_dir)]
    storage = ArchiveStorage(settings.output_dir)
    state_before = storage.load_export_state()
    storage.close_acquisition_store()
    capsys.readouterr()

    connections = len(FakeIMAP.instances)
    with pytest.raises(SystemExit) as refusal:
        export_emails(make_settings(tmp_path, accounts=(SECOND_ACCOUNT,)))

    assert refusal.value.code == 1
    assert len(FakeIMAP.instances) == connections, "refused after connecting"
    assert [p.name for p in exported_dirs(settings.output_dir)] == before
    assert ArchiveStorage(settings.output_dir).load_export_state() == state_before
    assert not (settings.output_dir / PRIMARY_SLUG).exists()
    assert not (settings.output_dir / "home-example.invalid").exists()

    out = capsys.readouterr().out
    assert "would relocate the mail already exported here" in out
    assert f"{PRIMARY_SLUG}/INBOX" in out
    assert str(settings.output_dir) not in out
    assert "corpus nest --dry-run" in out


def test_a_second_folder_on_the_primary_account_refuses_too(tmp_path, fake_imap):
    """Same relocation, other predicate: one added folder does it as well, on
    an archive the old rule wrote.

    id: ADR-0005
    """
    fake_imap.messages = {10: plain_message("Vertrag")}
    settings = make_settings(tmp_path)
    export_emails(settings)
    as_the_old_rule_wrote_it(settings)

    with pytest.raises(SystemExit):
        export_emails(make_settings(tmp_path, imap={"folders": ("INBOX", "Archive")}))


def test_mail_units_without_a_state_file_still_block_a_second_account(
    tmp_path, fake_imap
):
    """A hand-moved or partially cleaned archive has no export_state.json and
    still holds mail that would be forked.

    id: ADR-0005
    """
    settings = make_settings(tmp_path, accounts=(SECOND_ACCOUNT,))
    unit_dir = settings.output_dir / "2025-03" / "2025-03-03_1000_Vertrag_10"
    unit_dir.mkdir(parents=True)
    (unit_dir / "email.eml").write_bytes(plain_message("Vertrag"))
    fake_imap.messages = {10: plain_message("Vertrag")}

    with pytest.raises(SystemExit):
        export_emails(settings)


def test_two_accounts_from_the_start_are_exported_under_their_slugs(
    tmp_path, fake_imap
):
    """The complement: nothing is being relocated, so the configuration runs.

    id: ADR-0005
    """
    fake_imap.messages = {10: plain_message("Vertrag")}
    settings = make_settings(tmp_path, accounts=(SECOND_ACCOUNT,))

    export_emails(settings)

    assert (
        settings.output_dir / PRIMARY_SLUG / "INBOX" / ACQUISITION_FILENAME
    ).exists()
    assert (
        settings.output_dir / "home-example.invalid" / "INBOX" / ACQUISITION_FILENAME
    ).exists()
    assert not (settings.output_dir / ACQUISITION_FILENAME).exists()


def test_chat_units_at_the_root_do_not_block_a_second_account(tmp_path, fake_imap):
    """Nesting mail under a slug neither moves nor forks an imported chat, so
    its presence is not a reason to refuse.

    id: ADR-0005
    """
    settings = make_settings(tmp_path, accounts=(SECOND_ACCOUNT,))
    unit_dir = settings.output_dir / "2025-03" / "2025-03-03_1000_Chat_1"
    unit_dir.mkdir(parents=True)
    (unit_dir / UNIT_METADATA_FILENAME).write_text(
        json.dumps({"kind": "chat", "subject": "Chat"}), encoding="utf-8"
    )
    fake_imap.messages = {10: plain_message("Vertrag")}

    export_emails(settings)

    assert (
        settings.output_dir / PRIMARY_SLUG / "INBOX" / ACQUISITION_FILENAME
    ).exists()
    assert unit_dir.is_dir()


def test_nest_mail_then_a_second_account_does_not_refetch_the_primary(
    tmp_path, fake_imap
):
    """The command the refuse message names: classify, nest, then import-imap
    resumes the primary cursor instead of fetching UID 1 again.

    id: ADR-0005
    """
    from email_to_disk.archive.nest_mail import nest_mail_archive

    fake_imap.messages = {10: plain_message("Vertrag")}
    settings = make_settings(tmp_path)
    export_emails(settings)
    as_the_old_rule_wrote_it(settings)
    original = exported_dirs(settings.output_dir)
    assert len(original) == 1
    original_rel = original[0].relative_to(settings.output_dir)

    chat = settings.output_dir / "2025-03-03" / "2025-03-03_1000_Chat_1"
    chat.mkdir(parents=True, exist_ok=True)
    (chat / UNIT_METADATA_FILENAME).write_text(
        json.dumps({"kind": "chat", "subject": "Chat"}), encoding="utf-8"
    )

    nested = make_settings(tmp_path, accounts=(SECOND_ACCOUNT,))
    nest_mail_archive(nested)

    assert (settings.output_dir / PRIMARY_SLUG / "INBOX" / original_rel).is_dir()
    assert not (settings.output_dir / original_rel).exists()
    assert chat.is_dir()
    assert (
        settings.output_dir / PRIMARY_SLUG / "INBOX" / ACQUISITION_FILENAME
    ).exists()
    assert not (settings.output_dir / ACQUISITION_FILENAME).exists()

    fake_imap.messages = {10: plain_message("Vertrag"), 20: plain_message("Neu")}
    connections = len(FakeIMAP.instances)
    export_emails(nested)
    new_servers = FakeIMAP.instances[connections:]
    assert len(new_servers) == 2
    primary_server, extra_server = new_servers
    assert 10 not in primary_server.fetched_uids
    assert 20 in primary_server.fetched_uids
    assert extra_server.fetched_uids == [10, 20]
    assert chat.is_dir()


def test_mail_under_the_account_slug_without_a_folder_still_refuses(
    tmp_path, fake_imap, capsys
):
    """Wave 52 nested to ``<account>/<period>/``. tree_for now wants a folder
    slug too, so import-imap must refuse that hop the same way it refuses the
    root hop — otherwise it would re-fetch into ``<account>/<folder>/`` and
    leave the UID map behind.

    id: ADR-0005
    """
    settings = make_settings(tmp_path, accounts=(SECOND_ACCOUNT,))
    account = settings.output_dir / PRIMARY_SLUG
    unit = account / "2025-03" / "2025-03-03_1000_Vertrag_10"
    unit.mkdir(parents=True)
    (unit / "email.eml").write_bytes(plain_message("Vertrag"))
    ArchiveStorage(account).save_export_state(
        ExportState(
            server="imap.example.invalid",
            folder="INBOX",
            uidvalidity=1,
            highest_uid_seen=10,
            messages={"10": "2025-03/2025-03-03_1000_Vertrag_10"},
        )
    )
    ArchiveStorage(account).close_acquisition_store()
    capsys.readouterr()

    connections = len(FakeIMAP.instances)
    with pytest.raises(SystemExit) as refusal:
        export_emails(settings)

    assert refusal.value.code == 1
    assert len(FakeIMAP.instances) == connections
    assert unit.is_dir()
    out = capsys.readouterr().out
    assert "would relocate the mail already exported here" in out
    assert f"{PRIMARY_SLUG}/INBOX" in out
    assert str(settings.output_dir) not in out
    assert "corpus nest --dry-run" in out


# --------------------------------------------------------------------------
# Bug 88: config edits that moved a stream with nothing following it
# --------------------------------------------------------------------------


def highest_uid_at(tree: Path) -> int:
    """What ``export_one_stream`` resumes from: the store it opens at ``tree_for``."""
    assert (tree / ACQUISITION_FILENAME).is_file(), f"no store at {tree}"
    storage = ArchiveStorage(tree)
    try:
        return storage.load_export_state().highest_uid_seen
    finally:
        storage.close_acquisition_store()


def test_bug_88_a_second_account_beside_a_two_folder_archive(
    tmp_path, fake_imap, capsys
):
    """One account exporting INBOX and Sent wrote <folder>/ with no account
    level. Adding a second account moved INBOX/ to <account>/INBOX/ with no
    refusal and nothing for nest-mail to do.

    id: ADR-0005
    """
    from email_to_disk.acquire.imap import refuse_relocating_existing_mail
    from email_to_disk.archive.nest_mail import nest_mail_archive

    fake_imap.messages = {10: plain_message("Vertrag"), 20: plain_message("Rechnung")}
    two_folders = make_settings(tmp_path, imap={"folders": ("INBOX", "Sent")})
    export_emails(two_folders)
    for folder in ("INBOX", "Sent"):
        as_the_old_rule_wrote_it(two_folders, folder, into=folder)
    settings = make_settings(
        tmp_path, imap={"folders": ("INBOX", "Sent")}, accounts=(SECOND_ACCOUNT,)
    )
    capsys.readouterr()

    with pytest.raises(SystemExit) as refusal:
        refuse_relocating_existing_mail(settings)
    assert refusal.value.code == 1
    out = capsys.readouterr().out
    for folder in ("INBOX", "Sent"):
        assert f"Exported mail lives in: {folder}\n" in out
        assert f"Its stream's directory is: {PRIMARY_SLUG}/{folder}\n" in out
    assert str(settings.output_dir) not in out

    stats = nest_mail_archive(settings)

    assert len(stats.moved) == 4
    for folder in ("INBOX", "Sent"):
        assert highest_uid_at(settings.tree_for(settings.imap, folder)) == 20
        assert not (settings.output_dir / folder).exists()
    refuse_relocating_existing_mail(settings)

    connections = len(FakeIMAP.instances)
    export_emails(settings)
    inbox, sent, extra = FakeIMAP.instances[connections:]
    assert inbox.fetched_uids == [] and sent.fetched_uids == []
    assert extra.fetched_uids == [10, 20]
    assert (
        len([p for p in exported_dirs(settings.output_dir) if PRIMARY_SLUG in p.parts])
        == 4
    )


def test_bug_88_dropping_a_folder_from_a_two_folder_archive(tmp_path, fake_imap):
    """Dropping Sent sent INBOX/ back to the archive root, again unrefused.
    Sent's tree is no configured stream's any more: it stays where it is, read
    by every later stage and exported into by nothing.

    id: ADR-0005
    """
    from email_to_disk.acquire.imap import refuse_relocating_existing_mail
    from email_to_disk.archive.nest_mail import nest_mail_archive

    fake_imap.messages = {10: plain_message("Vertrag")}
    two_folders = make_settings(tmp_path, imap={"folders": ("INBOX", "Sent")})
    export_emails(two_folders)
    for folder in ("INBOX", "Sent"):
        as_the_old_rule_wrote_it(two_folders, folder, into=folder)
    sent_units = exported_dirs(tmp_path / "Mailbox" / "Sent")
    settings = make_settings(tmp_path)

    with pytest.raises(SystemExit):
        refuse_relocating_existing_mail(settings)

    nest_mail_archive(settings)

    assert highest_uid_at(settings.tree_for(settings.imap, "INBOX")) == 10
    assert not (settings.output_dir / "INBOX").exists()
    assert (settings.output_dir / "Sent" / ACQUISITION_FILENAME).is_file()
    assert exported_dirs(settings.output_dir / "Sent") == sent_units
    refuse_relocating_existing_mail(settings)

    connections = len(FakeIMAP.instances)
    export_emails(settings)
    (inbox,) = FakeIMAP.instances[connections:]
    assert inbox.fetched_uids == []


def test_bug_88_a_label_on_the_primary_of_several_accounts(tmp_path, fake_imap, capsys):
    """With several accounts every stream already had <account>/<folder>/, so
    a label is the move that remains: user-example.invalid/INBOX/ becomes
    work/INBOX/. The second account is configured and has not exported yet -
    same server, same folder, no store - which is the shape the probe found.

    id: ADR-0005
    """
    from email_to_disk.acquire.imap import refuse_relocating_existing_mail
    from email_to_disk.archive.nest_mail import nest_mail_archive

    fake_imap.messages = {10: plain_message("Vertrag")}
    export_emails(make_settings(tmp_path))
    settings = make_settings(
        tmp_path, imap={"label": "work"}, accounts=(SECOND_ACCOUNT,)
    )
    capsys.readouterr()

    with pytest.raises(SystemExit):
        refuse_relocating_existing_mail(settings)
    out = capsys.readouterr().out
    assert f"Exported mail lives in: {PRIMARY_SLUG}/INBOX\n" in out
    assert "Its stream's directory is: work/INBOX\n" in out
    assert str(settings.output_dir) not in out

    nest_mail_archive(settings)

    assert highest_uid_at(settings.output_dir / "work" / "INBOX") == 10
    assert not (settings.output_dir / PRIMARY_SLUG).exists()
    refuse_relocating_existing_mail(settings)

    connections = len(FakeIMAP.instances)
    export_emails(settings)
    work, home = FakeIMAP.instances[connections:]
    assert work.fetched_uids == []
    assert home.fetched_uids == [10]


# --------------------------------------------------------------------------
# Honouring a stop (C2)
# --------------------------------------------------------------------------


def test_a_honoured_stop_clears_the_control_file(tmp_path, fake_imap):
    """A spent stop request left on disk stops the next run before it fetches
    anything, which reads as the export being broken.

    id: ADR-0005
    """
    from email_to_disk.archive import control

    fake_imap.messages = {10: plain_message("First"), 20: plain_message("Second")}
    settings = make_settings(tmp_path)
    control.write_state(settings.output_dir, control.STOPPING)

    export_emails(settings)

    assert not control.control_path(settings.output_dir).exists()
    assert FakeIMAP.instances[0].fetched_uids == []

    export_emails(settings)

    assert len(exported_dirs(settings.output_dir)) == 2


# --------------------------------------------------------------------------
# One declared zone (ADR-0012 (a))
# --------------------------------------------------------------------------


def late_message(date_line: str) -> bytes:
    """Raw bytes, so the Date header arrives exactly as written.

    ``EmailMessage`` re-renders a Date with no zone as ``-0000`` the moment it
    is set, which is the one case these tests have to tell apart.
    """
    return (
        "Subject: Spaet\r\nFrom: sender@example.invalid\r\nTo: receiver@example.invalid\r\n"
        f"Date: {date_line}\r\nMessage-ID: <late@example.invalid>\r\n\r\nSpaete Nachricht.\r\n"
    ).encode("utf-8")


def only_export(settings: PipelineSettings) -> tuple[Path, dict]:
    [folder] = exported_dirs(settings.output_dir)
    return folder, json.loads(
        (folder / UNIT_METADATA_FILENAME).read_text(encoding="utf-8")
    )


@pytest.mark.parametrize("machine", MACHINE_ZONES)
def test_a_late_utc_mail_is_filed_on_the_next_berlin_day_and_keeps_its_offset(
    tmp_path, fake_imap, machine
):
    """id: ADR-0005"""
    fake_imap.messages = {7: late_message("Wed, 13 Mar 2024 23:30:00 +0000")}
    settings = make_settings(tmp_path)

    with machine_zone(machine):
        export_emails(settings)

    folder, metadata = only_export(settings)
    assert folder.parent.name == "2024-03-14"
    assert folder.name.startswith("2024-03-14_0030_")
    assert metadata["date"] == "2024-03-13T23:30:00+00:00"


def test_the_declared_zone_names_the_folder_and_the_stamp_stays_the_senders(
    tmp_path, fake_imap
):
    """id: ADR-0005"""
    fake_imap.messages = {7: late_message("Wed, 13 Mar 2024 23:30:00 +0000")}
    settings = make_settings(tmp_path, time_zone="America/New_York")

    export_emails(settings)

    folder, metadata = only_export(settings)
    assert folder.parent.name == "2024-03-13"
    assert folder.name.startswith("2024-03-13_1930_")
    assert metadata["date"] == "2024-03-13T23:30:00+00:00"


@pytest.mark.parametrize(
    "date_line, expected",
    [
        # RFC 5322 3.3: Universal Time from a system that would not say where.
        ("Wed, 13 Mar 2024 23:30:00 -0000", "2024-03-13T23:30:00+00:00"),
        # No zone at all, or one the parser does not know: the declared zone.
        ("Wed, 13 Mar 2024 23:30:00", "2024-03-13T23:30:00+01:00"),
        ("Wed, 13 Mar 2024 23:30:00 CEST", "2024-03-13T23:30:00+01:00"),
    ],
)
def test_a_header_that_states_no_usable_offset(
    tmp_path, fake_imap, date_line, expected
):
    """id: ADR-0005"""
    fake_imap.messages = {7: late_message(date_line)}
    settings = make_settings(tmp_path)

    with machine_zone("America/New_York"):
        export_emails(settings)

    _, metadata = only_export(settings)
    assert metadata["date"] == expected


def test_an_invented_date_is_in_the_declared_zone_and_a_legacy_record_is_reused(
    tmp_path, fake_imap
):
    """A stamp written before #32 is naive. Re-exporting reads it in the
    declared zone rather than inventing a new one (bug 7).

    id: ADR-0005
    """
    fake_imap.messages = {7: dateless_message()}
    settings = make_settings(tmp_path)
    with clock_at(datetime(2026, 8, 9, 18, 27)):
        export_emails(settings)
    folder, metadata = only_export(settings)
    assert metadata["date"] == "2026-08-09T18:27:00+02:00"
    assert metadata["date_synthesised"] is True

    metadata["date"] = (
        "2026-08-09T18:27:00"  # as an archive written before #32 holds it
    )
    (folder / UNIT_METADATA_FILENAME).write_text(json.dumps(metadata), encoding="utf-8")
    with machine_zone("UTC"), clock_at(datetime(2026, 8, 9, 18, 45)):
        export_emails(make_settings(tmp_path, force=True))

    again, metadata = only_export(settings)
    assert again == folder
    assert metadata["date"] == "2026-08-09T18:27:00+02:00"


def test_import_imap_refuses_while_a_chat_waits_at_the_archive_root(
    tmp_path, fake_imap, capsys
):
    """The owner's choice: one migration, and every import refuses until it has
    run. A WhatsApp burst still in a dated folder at the root blocks import-imap
    before any connection; once nest has filed it, the export runs.

    id: ADR-0005
    """
    fake_imap.messages = {10: plain_message("Vertrag")}
    settings = make_settings(tmp_path)
    burst = settings.output_dir / "2024-03-01" / "2024-03-01_1400_Anna-1-1_wa1"
    burst.mkdir(parents=True)
    (burst / UNIT_METADATA_FILENAME).write_text(
        json.dumps(
            {
                "kind": "chat",
                "conversation": "Anna",
                "message_id": "",
                "source_path": "/gone",
            }
        ),
        encoding="utf-8",
    )

    connections = len(FakeIMAP.instances)
    with pytest.raises(SystemExit) as refusal:
        export_emails(settings)

    assert refusal.value.code == 1
    assert len(FakeIMAP.instances) == connections
    out = capsys.readouterr().out
    assert "    whatsapp/Anna/: 1 unit(s)" in out
    assert "corpus nest --dry-run" in out
    assert str(settings.output_dir) not in out

    from email_to_disk.archive.nest import nest_archive

    nest_archive(settings)
    export_emails(settings)

    (server,) = FakeIMAP.instances[connections:]
    assert server.fetched_uids == [10]
    assert (
        settings.output_dir / "whatsapp" / "Anna" / "2024-03-01" / burst.name
    ).is_dir()
