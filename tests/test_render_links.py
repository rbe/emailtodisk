"""A citation should be a link you can follow (feature 31).

The evidence was always there and always verified; it was printed as a filename,
so following it meant going and finding the file by hand. These tests are mostly
about the case where a link must *not* be made.
"""

from __future__ import annotations

from pathlib import Path

from email_to_disk.analysis import store
from email_to_disk.analysis.links import UnitLinks, build_unit_paths, encode_path
from email_to_disk.analysis.render import render_email_summary
from email_to_disk.analysis.schema import EventKind
from email_to_disk.analysis.shards import SHARD_DIRNAME, write_timeline
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.archive.units import EMAIL_SUMMARY_FILENAME
from tests.test_timeline_shards import analysis, event

BODY = "message_body.txt"
SUMMARY = EMAIL_SUMMARY_FILENAME


def place(root: Path, month: str, name: str, a) -> Path:
    d = root / month / name
    d.mkdir(parents=True, exist_ok=True)
    (d / BODY).write_text("the quoted span", encoding="utf-8")
    store.save(d, a)
    return d


def test_a_source_becomes_a_link_relative_to_the_shard(tmp_path):
    """id: ADR-0007"""
    a = analysis(
        "2021-08-11_1258_Auftrag_11",
        "2021-08-11T12:58:00",
        [event("2021-08-11", EventKind.PAYMENT, "Betrag faellig")],
    )
    place(tmp_path, "2021-08", a.folder, a)

    write_timeline(ArchiveStorage(tmp_path), [a])

    shard = (tmp_path / SHARD_DIRNAME / "2021-08.md").read_text(encoding="utf-8")
    # From `timeline/2021-08.md`, the unit is one directory up - and the month
    # segment is the part `EmailAnalysis.folder` does not carry.
    assert f"(../2021-08/{a.folder}/{BODY})" in shard
    # A `message:` citation lands on the rendered summary, not on a directory
    # listing of the folder that holds it.
    assert f"  - message: [`{a.folder}`](../2021-08/{a.folder}/{SUMMARY})" in shard
    # The Messages section says Folder, so it still points at the folder.
    assert f"**Folder:** [`{a.folder}`](../2021-08/{a.folder})" in shard


def test_two_units_sharing_a_folder_name_get_no_link(tmp_path):
    """id: ADR-0007"""
    a = analysis(
        "2021-08-11_1258_Auftrag_11", "2021-08-11T12:58:00", [event("2021-08-11")]
    )
    place(tmp_path, "2021-08", a.folder, a)
    twin = analysis(
        "2021-08-11_1258_Auftrag_11", "2022-08-11T12:58:00", [event("2022-08-11")]
    )
    place(tmp_path, "2022-08", twin.folder, twin)

    write_timeline(ArchiveStorage(tmp_path), [a, twin])

    shard = (tmp_path / SHARD_DIRNAME / "2021-08.md").read_text(encoding="utf-8")
    # Nothing in the record breaks the tie, and a wrong link is worse than none -
    # the same rule the person model follows for a name two people answer to.
    assert "](../" not in shard
    assert "`2021-08-11_1258_Auftrag_11`" in shard


def test_a_unit_missing_from_the_tree_is_printed_not_linked(tmp_path):
    """id: ADR-0007"""
    a = analysis(
        "2021-08-11_1258_Auftrag_11", "2021-08-11T12:58:00", [event("2021-08-11")]
    )
    place(tmp_path, "2021-08", a.folder, a)
    orphan = analysis(
        "2019-01-01_0000_gone_9999", "2019-01-01T00:00:00", [event("2019-01-01")]
    )

    write_timeline(ArchiveStorage(tmp_path), [a, orphan])

    shard = (tmp_path / SHARD_DIRNAME / "2019-01.md").read_text(encoding="utf-8")
    assert "`2019-01-01_0000_gone_9999`" in shard
    assert (
        "](" not in shard.split("## Messages")[0].split("- source:")[1].split("\n")[0]
    )


def test_the_unit_summary_links_to_the_file_beside_it(tmp_path):
    """id: ADR-0007"""
    a = analysis(
        "2021-08-11_1258_Auftrag_11", "2021-08-11T12:58:00", [event("2021-08-11")]
    )

    rendered = render_email_summary(a)

    # The summary is written inside the unit folder, so the cited document is
    # one relative hop away and needs no path resolution at all.
    assert f"[`{BODY}`]({BODY})" in rendered


def test_a_path_is_encoded_so_a_real_filename_does_not_break_the_link():
    """id: ADR-0007"""
    assert encode_path("Rechnung_Übersicht_März.pdf.md") == (
        "Rechnung_%C3%9Cbersicht_M%C3%A4rz.pdf.md"
    )
    # Parentheses would otherwise close the Markdown link early.
    assert "(" not in encode_path("Angebot (final).pdf")
    # Separators stay readable.
    assert encode_path("2021-08/a b") == "2021-08/a%20b"


def test_build_unit_paths_drops_a_duplicated_name(tmp_path):
    """id: ADR-0007"""
    for month in ("2021-08", "2022-08"):
        (tmp_path / month / "same_name_1").mkdir(parents=True)
    (tmp_path / "2021-08" / "unique_name_2").mkdir(parents=True)

    paths = build_unit_paths(ArchiveStorage(tmp_path))

    assert "same_name_1" not in paths
    assert paths["unique_name_2"] == "2021-08/unique_name_2"


def test_a_resolver_with_no_paths_links_nothing():
    """id: ADR-0007"""
    links = UnitLinks({}, prefix="../")

    assert links.unit("anything") is None
    assert links.document("anything", "file.md") is None
    assert links.summary("anything") is None


def test_a_summary_link_is_the_unit_link_plus_the_canonical_name():
    """id: ADR-0007"""
    links = UnitLinks({"Anfrage März 3": "2021-08/Anfrage März 3"}, prefix="../")

    # Whatever `unit` refuses, `summary` refuses for the same reason: there is
    # no folder to hang a filename off.
    assert links.summary("not_a_unit_1") is None
    # And where it resolves, the summary is that path plus the canonical name -
    # encoded by the same rule, which the folder segment here needs already.
    assert links.summary("Anfrage März 3") == (
        f"{links.unit('Anfrage März 3')}/{encode_path(EMAIL_SUMMARY_FILENAME)}"
    )
    assert links.summary("Anfrage März 3") == (
        f"../2021-08/Anfrage%20M%C3%A4rz%203/{EMAIL_SUMMARY_FILENAME}"
    )


def test_a_leftover_legacy_summary_does_not_move_the_link(tmp_path):
    """id: ADR-0007"""
    a = analysis(
        "2021-08-11_1258_Auftrag_11", "2021-08-11T12:58:00", [event("2021-08-11")]
    )
    unit_dir = place(tmp_path, "2021-08", a.folder, a)
    # An archive summarised before the rename still holds the old file. Render
    # writes the new name; choosing by what is on disk would make the link
    # depend on leftover state.
    (unit_dir / "email_summary.md").write_text("from an older run", encoding="utf-8")

    write_timeline(ArchiveStorage(tmp_path), [a])

    shard = (tmp_path / SHARD_DIRNAME / "2021-08.md").read_text(encoding="utf-8")
    assert f"  - message: [`{a.folder}`](../2021-08/{a.folder}/{SUMMARY})" in shard
    assert "email_summary.md" not in shard
