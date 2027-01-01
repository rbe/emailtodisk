"""Each import kind files under a tree of its own, named so the walk can find it."""

from __future__ import annotations

from pathlib import Path

import pytest

from email_to_disk.archive.layout import (
    RESERVED,
    chat_tree,
    files_tree,
    is_reserved,
    source_slug,
    unsettled_chat_tree,
    web_tree,
)
from email_to_disk.archive.storage import iter_unit_dirs


def test_a_slug_keeps_letters_and_never_carries_an_underscore():
    """id: ADR-0012"""
    assert (
        source_slug("WhatsApp Chat - Anna_Müller", "x") == "WhatsApp-Chat-Anna-Müller"
    )
    assert "_" not in source_slug("__a__b__", "x")
    assert source_slug("Steuer 2023/Belege\\Q1", "x") == "Steuer-2023-Belege-Q1"


def test_a_slug_is_never_hidden_never_empty_and_never_too_long():
    """id: ADR-0012"""
    assert source_slug("..secret", "x") == "secret"
    assert source_slug("name.", "x") == "name"
    assert source_slug("", "fallback") == "fallback"
    assert source_slug("___", "fallback") == "fallback"
    assert len(source_slug("a" * 200, "x")) == 60


def test_a_decomposed_umlaut_is_the_same_directory_as_a_composed_one():
    """id: ADR-0012"""
    assert source_slug("Müller", "x") == source_slug("Müller", "x") == "Müller"


def test_the_trees():
    """id: ADR-0012"""
    assert chat_tree("whatsapp", "Anna Müller") == Path("whatsapp/Anna-Müller")
    assert chat_tree("telegram", "Family") == Path("telegram/Family")
    assert unsettled_chat_tree("Anna_Müller") == Path("chat/Anna-Müller")
    assert files_tree("Steuer_2023") == Path("files/Steuer-2023")
    assert files_tree("") == Path("files/import")
    assert web_tree("https://WWW.Example.org:8443/a/b?c=d") == Path(
        "web/www.example.org"
    )
    assert web_tree("not a url") == Path("web/page")
    assert chat_tree("signal", "Anna") == Path("signal/Anna")
    assert chat_tree("messages", "Anna") == Path("messages/Anna")
    with pytest.raises(ValueError):
        chat_tree("other", "x")


def test_reserved_names_are_compared_without_case():
    """id: ADR-0012"""
    assert RESERVED == {
        "whatsapp",
        "telegram",
        "signal",
        "messages",
        "chat",
        "files",
        "web",
    }
    assert is_reserved("Web")
    assert is_reserved("Chat")
    assert is_reserved("WHATSAPP")
    assert not is_reserved("work")


def test_the_walk_finds_units_under_every_tree(tmp_path):
    """id: ADR-0012"""
    units = [
        tmp_path
        / chat_tree("whatsapp", "Anna_Müller")
        / "2024-01-02"
        / "2024-01-02_0900_Anna_c1",
        tmp_path
        / files_tree("Steuer_2023")
        / "2024-01-02"
        / "2024-01-02_0900_Beleg_i1",
        tmp_path
        / web_tree("https://example.org/x")
        / "2024-01-02"
        / "2024-01-02_0900_Page_i2",
    ]
    for unit in units:
        unit.mkdir(parents=True)

    assert sorted(iter_unit_dirs(tmp_path)) == sorted(units)
