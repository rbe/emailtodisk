"""Phase B of the index: a person is a row, and what cannot be resolved says so.

The whole design here is a refusal. Feature 17's warning is that a person query
returning 6 of 11 documents with no sign that 5 are missing is worse than no
person query - so these tests are mostly about the strings this module declines
to match, and about the unresolved ones staying visible and counted.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import json
import sqlite3
from collections.abc import Sequence
from pathlib import Path

from email_to_disk.analysis import store
from email_to_disk.analysis.schema import (
    SCHEMA_VERSION,
    EmailAnalysis,
    Event,
    EventKind,
    Participant,
    SourceRef,
)
from email_to_disk.index.build import build_index, format_stats
from email_to_disk.index.people import MANUAL_PEOPLE_FILENAME, normalise
from email_to_disk.index.schema import index_path
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.acquire.chat.importer import run_chat_import
from tests.fixtures.chat import ChatExportSpec, ChatLine, write_chat_export

BODY = "message_body.txt"


def event(actors=(), **kwargs) -> Event:
    return Event(
        date="2024-03-01",
        precision="day",
        kind=EventKind.STATEMENT,
        subtype="",
        description=kwargs.pop("description", "something was stated"),
        actors=tuple(actors),
        source=SourceRef(file=BODY, quote="the quoted span"),
        confidence=0.9,
    )


def unit(base: Path, name: str, participants=(), events=()) -> Path:
    d = base / name
    d.mkdir(parents=True, exist_ok=True)
    (d / BODY).write_text("the quoted span", encoding="utf-8")
    store.save(
        d,
        EmailAnalysis(
            schema_version=SCHEMA_VERSION,
            message_uid=name[-4:],
            sent_at="2024-01-15T09:30:00+01:00",
            subject="a subject",
            language="German",
            participants=tuple(participants),
            gist="a gist",
            events=tuple(events),
            action_items=(),
            model="gemma4:12b",
            generated_at="2024-02-01T00:00:00+00:00",
        ),
    )
    return d


def manual(root: Path, people: list[dict]) -> None:
    (root / MANUAL_PEOPLE_FILENAME).write_text(
        json.dumps({"people": people}), encoding="utf-8"
    )


def indexed(root: Path) -> sqlite3.Connection:
    build_index(ArchiveStorage(root))
    conn = sqlite3.connect(index_path(root))
    conn.row_factory = sqlite3.Row
    return conn


def mentions(conn) -> dict[str, tuple[str, int | None]]:
    return {
        r["value"]: (r["resolution"], r["person_id"])
        for r in conn.execute("SELECT value, resolution, person_id FROM mentions")
    }


# ---------------------------------------------------------------------------
# An address is the anchor
# ---------------------------------------------------------------------------


def test_one_address_is_one_person_however_the_name_is_spelled(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [Participant("Andrea Mueller", "a.m@example.test", "sender")],
    )
    unit(
        tmp_path,
        "2024-01-16_0930_b_1002",
        [Participant("A. Mueller", "a.m@example.test", "sender")],
    )
    unit(
        tmp_path,
        "2024-01-17_0930_c_1003",
        [Participant("Mueller, Andrea", "A.M@Example.Test", "sender")],
    )

    conn = indexed(tmp_path)

    assert conn.execute("SELECT count(*) FROM people").fetchone()[0] == 1
    names = sorted(
        r[0] for r in conn.execute("SELECT value FROM aliases WHERE kind = 'name'")
    )
    # All three spellings become aliases of the one address. None is rewritten
    # on disk; `participants` still holds exactly what the headers said.
    assert names == ["A. Mueller", "Andrea Mueller", "Mueller, Andrea"]


def test_an_actor_string_resolves_when_the_name_is_unique(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [Participant("Andrea Mueller", "a.m@example.test", "sender")],
        [event(actors=("Andrea Mueller",))],
    )

    resolution, person_id = mentions(indexed(tmp_path))["Andrea Mueller"]

    assert resolution in {"address", "name"}
    assert person_id is not None


def test_a_name_two_people_share_is_ambiguous_not_a_guess(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [Participant("Anna", "anna.one@example.test", "sender")],
    )
    unit(
        tmp_path,
        "2024-01-16_0930_b_1002",
        [Participant("Anna", "anna.two@example.test", "sender")],
        [event(actors=("Anna",))],
    )

    conn = indexed(tmp_path)
    row = conn.execute(
        "SELECT resolution, person_id FROM mentions WHERE origin = 'actor'"
    ).fetchone()

    assert conn.execute("SELECT count(*) FROM people").fetchone()[0] == 2
    # Two people answer to this string. Picking one would be right half the time
    # and silent the other half.
    assert (row["resolution"], row["person_id"]) == ("ambiguous", None)


def test_nothing_is_matched_fuzzily(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [Participant("Andrea Mueller", "a.m@example.test", "sender")],
        [event(actors=("Mueller", "Herr Mueller", "die Sachbearbeiterin"))],
    )

    found = mentions(indexed(tmp_path))

    for actor in ("Mueller", "Herr Mueller", "die Sachbearbeiterin"):
        assert found[actor] == ("unknown", None), actor


def test_unresolved_mentions_are_kept_and_counted(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [Participant("Andrea Mueller", "a.m@example.test", "sender")],
        [event(actors=("die Sachbearbeiterin",))],
    )

    stats = build_index(ArchiveStorage(tmp_path))

    assert stats.people.mentions == 2
    assert stats.people.resolved == 1
    assert stats.people.unresolved == 1


# ---------------------------------------------------------------------------
# The human override
# ---------------------------------------------------------------------------


def test_a_manual_entry_joins_two_addresses_into_one_person(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [Participant("Andrea Mueller", "work@example.test", "sender")],
    )
    unit(
        tmp_path,
        "2024-01-16_0930_b_1002",
        [Participant("A. Mueller", "private@example.test", "sender")],
    )
    manual(
        tmp_path,
        [
            {
                "name": "Andrea Müller",
                "aliases": ["work@example.test", "private@example.test"],
            }
        ],
    )

    conn = indexed(tmp_path)

    assert conn.execute("SELECT count(*) FROM people").fetchone()[0] == 1
    row = conn.execute("SELECT display_name, origin FROM people").fetchone()
    assert (row["display_name"], row["origin"]) == ("Andrea Müller", "manual")


def test_a_manual_alias_resolves_a_string_headers_never_saw(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [Participant("Andrea Mueller", "a.m@example.test", "sender")],
        [event(actors=("die Sachbearbeiterin",))],
    )
    manual(
        tmp_path,
        [
            {
                "name": "Andrea Müller",
                "aliases": ["a.m@example.test", "die Sachbearbeiterin"],
            }
        ],
    )

    resolution, person_id = mentions(indexed(tmp_path))["die Sachbearbeiterin"]

    assert resolution == "manual"
    assert person_id is not None


def test_a_manual_entry_with_no_address_still_makes_a_person(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [],
        [event(actors=("der Gutachter", "Herr Gutachter"))],
    )
    manual(
        tmp_path,
        [{"name": "Der Gutachter", "aliases": ["der Gutachter", "Herr Gutachter"]}],
    )

    found = mentions(indexed(tmp_path))

    assert found["der Gutachter"][1] is not None
    assert found["der Gutachter"][1] == found["Herr Gutachter"][1]


def test_a_broken_people_file_is_ignored_rather_than_fatal(tmp_path, capsys):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [Participant("Anna", "anna@example.test", "sender")],
    )
    (tmp_path / MANUAL_PEOPLE_FILENAME).write_text("{ not json", encoding="utf-8")

    conn = indexed(tmp_path)

    # A broken merge file is something to fix, not a reason to have no index.
    assert conn.execute("SELECT count(*) FROM people").fetchone()[0] == 1
    assert MANUAL_PEOPLE_FILENAME in capsys.readouterr().out


def test_manual_merges_survive_a_rebuild(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [Participant("Andrea", "work@example.test", "sender")],
    )
    unit(
        tmp_path,
        "2024-01-16_0930_b_1002",
        [Participant("Andrea", "private@example.test", "sender")],
    )
    manual(
        tmp_path,
        [
            {
                "name": "Andrea Müller",
                "aliases": ["work@example.test", "private@example.test"],
            }
        ],
    )

    first = [
        tuple(r)
        for r in indexed(tmp_path).execute("SELECT key, display_name FROM people")
    ]
    second = [
        tuple(r)
        for r in indexed(tmp_path).execute("SELECT key, display_name FROM people")
    ]

    # User-authored data is the one thing in the index that is not derived, so
    # the rebuild has to read it back rather than regenerate it.
    assert first == second == [("private@example.test", "Andrea Müller")]


# ---------------------------------------------------------------------------
# Determinism and discretion
# ---------------------------------------------------------------------------


def test_the_display_name_does_not_depend_on_row_order(tmp_path):
    """id: ADR-0008"""
    for i, name in enumerate(("Zoe Beispiel", "Anna Beispiel")):
        unit(
            tmp_path,
            f"2024-01-1{i + 5}_0930_x_100{i}",
            [Participant(name, "shared@example.test", "sender")],
        )

    keys = [
        indexed(tmp_path).execute("SELECT display_name FROM people").fetchone()[0]
        for _ in range(2)
    ]

    # Both spellings occur once; the tie breaks alphabetically rather than by
    # whichever row SQLite happened to return first.
    assert keys == ["Anna Beispiel", "Anna Beispiel"]


def test_the_command_reports_counts_and_no_names(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [Participant("Andrea Mueller", "a.m@example.test", "sender")],
        [event(actors=("die Sachbearbeiterin",))],
    )

    printed = format_stats(build_index(ArchiveStorage(tmp_path)), index_path(tmp_path))

    for secret in ("Andrea", "Mueller", "a.m@example.test", "Sachbearbeiterin"):
        assert secret not in printed
    assert "people" in printed and "unresolved" in printed


def test_normalise_collapses_case_and_whitespace_and_nothing_else(tmp_path):
    """id: ADR-0008"""
    assert normalise("  Andrea   Mueller ") == "andrea mueller"
    assert normalise("A.M@Example.Test") == "a.m@example.test"
    # Not stripped: an honorific is part of the string, and removing it is the
    # kind of guess this module exists to refuse.
    assert normalise("Herr Mueller") == "herr mueller"


# ---------------------------------------------------------------------------
# A name twenty-six people answer to is not a name
# ---------------------------------------------------------------------------


def shared_corpus(
    tmp_path: Path, label: str, count: int, domain_each: bool = False
) -> None:
    """`count` distinct addresses all carrying the same display name."""
    for i in range(count):
        host = f"host{i}.test" if domain_each else "firma.test"
        unit(
            tmp_path,
            f"2024-01-{i + 10:02d}_0930_x_10{i:02d}",
            [Participant(label, f"person{i}@{host}", "sender")],
        )


def test_a_display_name_on_many_addresses_names_an_organisation(tmp_path):
    """id: ADR-0008"""
    shared_corpus(tmp_path, "Kanzlei Beispiel", 6, domain_each=True)
    unit(
        tmp_path,
        "2024-02-01_0930_z_2001",
        [Participant("Anna", "anna@example.test", "sender")],
        [event(actors=("Kanzlei Beispiel",))],
    )

    conn = indexed(tmp_path)
    row = conn.execute("SELECT value, owners, domain FROM shared_names").fetchone()

    assert (row["value"], row["owners"]) == ("Kanzlei Beispiel", 6)
    # Not admitted as an alias at all: keeping it and ignoring it would leave a
    # table saying this string names a person.
    assert (
        conn.execute(
            "SELECT count(*) FROM aliases WHERE normalised = 'kanzlei beispiel'"
        ).fetchone()[0]
        == 0
    )
    assert mentions(conn)["Kanzlei Beispiel"] == ("shared", None)


def test_three_addresses_on_one_domain_are_enough(tmp_path):
    """id: ADR-0008"""
    shared_corpus(tmp_path, "Buchhaltung", 3)

    conn = indexed(tmp_path)

    # Two people called Anna use two providers; a firm's name appears on every
    # mailbox at the firm, which is the cheaper signal of the two.
    row = conn.execute("SELECT owners, domain FROM shared_names").fetchone()
    assert (row["owners"], row["domain"]) == (3, "firma.test")


def test_three_addresses_across_domains_stay_merely_ambiguous(tmp_path):
    """id: ADR-0008"""
    shared_corpus(tmp_path, "Anna", 3, domain_each=True)
    unit(
        tmp_path,
        "2024-02-01_0930_z_2001",
        [Participant("Bob", "bob@example.test", "sender")],
        [event(actors=("Anna",))],
    )

    conn = indexed(tmp_path)

    # Three people genuinely called Anna. A human can settle that in
    # people.json; demoting it would remove the thing they would settle.
    assert conn.execute("SELECT count(*) FROM shared_names").fetchone()[0] == 0
    assert mentions(conn)["Anna"] == ("ambiguous", None)


def test_an_address_is_never_demoted(tmp_path):
    """id: ADR-0008"""
    shared_corpus(tmp_path, "Kanzlei Beispiel", 6, domain_each=True)

    conn = indexed(tmp_path)

    assert (
        conn.execute("SELECT count(*) FROM aliases WHERE kind = 'address'").fetchone()[
            0
        ]
        == 6
    )


def test_a_manual_merge_still_wins_over_demotion(tmp_path):
    """id: ADR-0008"""
    shared_corpus(tmp_path, "Kanzlei Beispiel", 6, domain_each=True)
    manual(
        tmp_path,
        [
            {
                "name": "Kanzlei Beispiel",
                "aliases": [f"person{i}@host{i}.test" for i in range(6)],
            }
        ],
    )

    conn = indexed(tmp_path)

    # One person now, so the name answers to one person and is not shared at all.
    assert conn.execute("SELECT count(*) FROM people").fetchone()[0] == 1
    assert conn.execute("SELECT count(*) FROM shared_names").fetchone()[0] == 0


def test_people_json_overrides_a_demotion_without_merging_everyone(tmp_path):
    """I4: listing the demoted string in people.json admits it; other owners stay.

    id: ADR-0008
    """
    shared_corpus(tmp_path, "Kanzlei Beispiel", 6, domain_each=True)
    unit(
        tmp_path,
        "2024-02-01_0930_z_2001",
        [Participant("Anna", "anna@example.test", "sender")],
        [event(actors=("Kanzlei Beispiel",))],
    )
    manual(tmp_path, [{"name": "Kanzlei Beispiel", "aliases": ["person0@host0.test"]}])

    conn = indexed(tmp_path)

    assert conn.execute("SELECT count(*) FROM people").fetchone()[0] == 7
    assert conn.execute("SELECT count(*) FROM shared_names").fetchone()[0] == 0
    alias = conn.execute(
        "SELECT evidence, person_id FROM aliases WHERE normalised = 'kanzlei beispiel' AND kind = 'name'"
    ).fetchone()
    actor = conn.execute(
        "SELECT resolution, person_id FROM mentions WHERE value = 'Kanzlei Beispiel' AND origin = 'actor'"
    ).fetchone()
    assert alias["evidence"] == "manual"
    assert actor["resolution"] == "manual"
    assert actor["person_id"] == alias["person_id"]


def test_a_manual_entry_does_not_inflate_domain_demotion(tmp_path):
    """I5: two addresses on one domain stay below the line; people.json is not a third mailbox.

    id: ADR-0008
    """
    shared_corpus(tmp_path, "Buchhaltung", 2)
    manual(
        tmp_path, [{"name": "Buchhaltung", "aliases": ["the bookkeeping department"]}]
    )

    conn = indexed(tmp_path)

    assert conn.execute("SELECT count(*) FROM shared_names").fetchone()[0] == 0


def test_one_person_merged_across_three_addresses_on_one_domain_keeps_their_name(
    tmp_path,
):
    """RQ11 / bug 131: three mailboxes are a firm's signal only when they are three people.

    people.json merges them into one identity without restating the name. The
    header name is then answered to by one person, so it is not shared at all,
    and the domain rule must not demote it to an organisation's.

    id: ADR-0008
    """
    shared_corpus(tmp_path, "Andrea Mueller", 3)
    unit(
        tmp_path,
        "2024-02-01_0930_z_2001",
        [Participant("Bob", "bob@example.test", "sender")],
        [event(actors=("Andrea Mueller",))],
    )
    manual(tmp_path, [{"aliases": [f"person{i}@firma.test" for i in range(3)]}])

    conn = indexed(tmp_path)

    assert conn.execute("SELECT count(*) FROM shared_names").fetchone()[0] == 0
    person = conn.execute(
        "SELECT id, display_name FROM people WHERE address = 'person0@firma.test'"
    ).fetchone()
    assert person["display_name"] == "Andrea Mueller"
    assert mentions(conn)["Andrea Mueller"] == ("name", person["id"])


def test_a_merge_leaving_two_people_on_one_domain_still_counts_their_mailboxes(
    tmp_path,
):
    """The domain rule still counts addresses once two identities share the name.

    id: ADR-0008
    """
    shared_corpus(tmp_path, "Buchhaltung", 3)
    manual(tmp_path, [{"aliases": ["person0@firma.test", "person1@firma.test"]}])

    conn = indexed(tmp_path)

    row = conn.execute("SELECT owners, domain FROM shared_names").fetchone()
    assert (row["owners"], row["domain"]) == (3, "firma.test")


def test_people_json_reports_when_it_costs_a_unique_name(tmp_path):
    """I6: a new identity that claims an already-unique name is counted, not silent.

    id: ADR-0008
    """
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [Participant("Anna", "anna@a.test", "sender")],
    )
    unit(
        tmp_path,
        "2024-01-16_0930_b_1002",
        [Participant("Bob", "bob@b.test", "sender")],
        [event(actors=("Anna",))],
    )
    manual(tmp_path, [{"name": "Someone Else", "aliases": ["Anna"]}])

    stats = build_index(ArchiveStorage(tmp_path))
    printed = format_stats(stats, index_path(tmp_path))
    conn = sqlite3.connect(index_path(tmp_path))
    conn.row_factory = sqlite3.Row

    assert mentions(conn)["Anna"][0] == "ambiguous"
    assert "previously unique" in printed
    assert "Anna" not in printed
    conn.close()


def test_the_command_reports_a_demotion_override_without_naming_it(tmp_path):
    """id: ADR-0008"""
    shared_corpus(tmp_path, "Kanzlei Beispiel", 6, domain_each=True)
    manual(tmp_path, [{"name": "Kanzlei Beispiel", "aliases": ["person0@host0.test"]}])

    printed = format_stats(build_index(ArchiveStorage(tmp_path)), index_path(tmp_path))

    assert "overrode" in printed
    assert "Kanzlei" not in printed


def test_the_command_reports_how_many_names_were_demoted(tmp_path):
    """id: ADR-0008"""
    shared_corpus(tmp_path, "Kanzlei Beispiel", 6, domain_each=True)

    printed = format_stats(build_index(ArchiveStorage(tmp_path)), index_path(tmp_path))

    # A threshold that is applied silently is a threshold nobody can check.
    assert "name an organisation or role" in printed
    assert "Kanzlei" not in printed


# ---------------------------------------------------------------------------
# A chat display name anchors inside its conversation
# ---------------------------------------------------------------------------


def chat_unit(
    archive: Path,
    conversation: str,
    speakers: Sequence[str],
    events=(),
    *,
    settings,
) -> Path:
    """A chat unit built through the real importer, not a hand-made folder.

    Speakers have to appear in the export. The importer writes them to
    ``unit_metadata.json``; ``index`` reads that record (audit L1), so this
    helper does not copy them into analysis.json. The speakers list is not a
    parallel source of truth.
    """
    start = datetime(2018, 11, 21, 16, 17)
    lines = tuple(
        ChatLine(
            start + timedelta(minutes=index),
            speaker,
            "the quoted span" if index == 0 else f"line {index}",
        )
        for index, speaker in enumerate(speakers)
    )
    export = write_chat_export(
        archive / ".exports" / conversation,
        ChatExportSpec(name=conversation, kind="whatsapp", lines=lines),
    )
    run_chat_import(settings, export)

    for unit_dir in ArchiveStorage(archive).list_unit_dirs():
        metadata = json.loads(
            (unit_dir / "unit_metadata.json").read_text(encoding="utf-8")
        )
        if metadata.get("conversation") != conversation:
            continue
        store.save(
            unit_dir,
            EmailAnalysis(
                schema_version=SCHEMA_VERSION,
                message_uid=str(metadata.get("message_id") or unit_dir.name[-4:]),
                sent_at=str(metadata.get("date") or "2018-11-21T16:17:00"),
                subject=conversation,
                language="German",
                participants=(),
                gist="a gist",
                events=tuple(events),
                action_items=(),
                model="m",
                generated_at="2024-06-01T00:00:00+00:00",
            ),
        )
        return unit_dir
    raise AssertionError(f"importer wrote no unit for {conversation!r}")


def test_a_display_name_resolves_inside_its_conversation(tmp_path, settings_for):
    """id: ADR-0008"""
    chat_unit(
        tmp_path,
        "WhatsApp mit N",
        ["Nancy"],
        [event(actors=("Nancy",))],
        settings=settings_for(tmp_path),
    )

    conn = indexed(tmp_path)
    row = conn.execute("SELECT origin, conversation FROM people").fetchone()

    # An export states who spoke, the same way a header does. 2,074 of 2,157
    # chat participants in the owner's archive carry no address at all, so the
    # address anchor reaches none of them.
    assert (row["origin"], row["conversation"]) == ("conversation", "WhatsApp mit N")
    assert mentions(conn)["Nancy"][0] == "conversation"
    assert mentions(conn)["Nancy"][1] is not None


def test_the_same_name_in_two_conversations_is_two_people(tmp_path, settings_for):
    """id: ADR-0008"""
    settings = settings_for(tmp_path)
    chat_unit(tmp_path, "WhatsApp mit N", ["Nancy"], settings=settings)
    chat_unit(tmp_path, "Telegram Gruppe", ["Nancy"], settings=settings)

    conn = indexed(tmp_path)

    # Across conversations a display name names nothing, which is exactly why
    # the scope is the conversation and not the export root - one export in the
    # owner's archive holds 220 distinct display names.
    assert conn.execute("SELECT count(*) FROM people").fetchone()[0] == 2
    # And neither becomes ambiguous, because neither is a corpus-wide alias.
    assert (
        conn.execute(
            "SELECT count(*) FROM mentions WHERE resolution = 'ambiguous'"
        ).fetchone()[0]
        == 0
    )


def test_an_address_still_wins_over_a_display_name(tmp_path, settings_for):
    """id: ADR-0008"""
    chat_unit(tmp_path, "WhatsApp mit N", ["Nancy"], settings=settings_for(tmp_path))
    unit(
        tmp_path,
        "2024-01-15_0930_m_1001",
        [Participant("Nancy", "nancy@example.test", "sender")],
    )

    conn = indexed(tmp_path)
    # A set of pairs, not a dict keyed on origin: both mentions are
    # participants, and a dict kept whichever unit the index happened to
    # read last - the mail unit only while chat sorted before it.
    found = {
        (r["origin"], r["resolution"])
        for r in conn.execute("SELECT origin, resolution FROM mentions")
    }

    # The scope is checked before the corpus-wide map and never instead of an
    # address: an address is the anchor and stays the anchor.
    assert ("participant", "address") in found


def test_a_scoped_name_is_not_demoted_as_a_shared_one(tmp_path, settings_for):
    """id: ADR-0008"""
    settings = settings_for(tmp_path)
    for i in range(6):
        chat_unit(tmp_path, f"Gruppe {i}", ["Support"], settings=settings)

    conn = indexed(tmp_path)

    # Six people called "Support", one per conversation - and none of them a
    # corpus-wide alias, so the shared-name rule has nothing to demote.
    assert conn.execute("SELECT count(*) FROM shared_names").fetchone()[0] == 0
    assert conn.execute("SELECT count(*) FROM people").fetchone()[0] == 6


def test_chat_unit_participants_are_the_ones_the_importer_wrote(tmp_path, settings_for):
    """id: ADR-0008"""
    unit_dir = chat_unit(
        tmp_path, "WhatsApp mit N", ["Nancy", "Ralf"], settings=settings_for(tmp_path)
    )
    metadata = json.loads((unit_dir / "unit_metadata.json").read_text(encoding="utf-8"))
    loaded = ArchiveStorage(tmp_path).load_unit(unit_dir)
    conn = indexed(tmp_path)

    assert metadata["participants"] == ["Nancy", "Ralf"]
    assert [p.name for p in loaded.header_participants()] == ["Nancy", "Ralf"]
    assert {p.provenance for p in loaded.header_participants()} == {"headers"}
    names = [r[0] for r in conn.execute("SELECT name FROM participants ORDER BY name")]
    assert names == ["Nancy", "Ralf"]


def test_a_verified_chat_quote_is_attributed_to_the_speaker_on_that_line(
    tmp_path, settings_for
):
    """The second half of L1: the unit is not the attribution granularity.

    id: ADR-0008
    """
    chat_unit(
        tmp_path,
        "WhatsApp mit N",
        ["Nancy", "Ralf"],
        [event(actors=())],
        settings=settings_for(tmp_path),
    )

    actors = [r[0] for r in indexed(tmp_path).execute("SELECT actor FROM event_actors")]
    assert actors == ["Nancy"]


def test_the_line_speaker_wins_over_a_model_actor(tmp_path, settings_for):
    """id: ADR-0008"""
    chat_unit(
        tmp_path,
        "WhatsApp mit N",
        ["Nancy", "Ralf"],
        [event(actors=("Ralf",))],
        settings=settings_for(tmp_path),
    )

    actors = [r[0] for r in indexed(tmp_path).execute("SELECT actor FROM event_actors")]
    assert actors == ["Nancy"]
