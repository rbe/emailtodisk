"""Module 9 review: what `actors` count as, and every rebuild runs as `corpus index` does.

Before the module 9 batch nothing told the model what ``actors`` means, so an
analysis an older prompt wrote is not evidence of whom a record is about: the
index reads ``actors`` as ``about`` only from analyses the prompt now in force
wrote, and counts the rest. And `index`, the workshop, `nest`, `reorganize`
and `refile` all rebuild through `build_index_for`, so the owner's addresses
(tier 2, "you owe") and that prompt reach every rebuild, not only the CLI's.
"""

from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
import re
import sqlite3

from email_to_disk.analysis import store
from email_to_disk.analysis.schema import EventKind
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.index import build as build_module
from email_to_disk.index.build import build_index, current_prompt_ids, format_stats
from email_to_disk.index.record_roles import ABOUT_ACTORS
from email_to_disk.index.schema import index_path
from tests.test_index_relations import event, unit
from tests.test_relations_phase2 import ANNA, BOB, headers


def _unit_with_actors(root: Path, prompt_hash: str) -> None:
    named = replace(
        event(EventKind.REQUEST, description="Frist fuer Maria"),
        actors=("Maria Weber",),
    )
    d = unit(root, "2024-01-15_0930_a_1001", [named], participants=headers(ANNA, BOB))
    path = store.analysis_path(d)
    raw = json.loads(path.read_text(encoding="utf-8"))
    raw["prompt_hash"] = prompt_hash
    path.write_text(json.dumps(raw), encoding="utf-8")


def _actor_rows(root: Path) -> list[str]:
    conn = sqlite3.connect(index_path(root))
    return [
        r[0]
        for r in conn.execute(
            "SELECT value FROM record_roles WHERE role = 'about' AND evidence = ?",
            (ABOUT_ACTORS,),
        )
    ]


def test_an_older_prompts_actors_are_not_read_as_about_and_are_counted(tmp_path):
    """id: ADR-0008"""
    _unit_with_actors(tmp_path, prompt_hash="old000000000")

    stats = build_index(
        ArchiveStorage(tmp_path), actors_prompts=frozenset({"new111111111"})
    )

    assert _actor_rows(tmp_path) == []
    assert stats.actors_older_prompt == 1
    assert "1 unit(s) were analysed by an older prompt" in format_stats(stats, "index")


def test_the_current_prompts_actors_are_read_as_about(tmp_path):
    """id: ADR-0008"""
    _unit_with_actors(tmp_path, prompt_hash="new111111111")

    stats = build_index(
        ArchiveStorage(tmp_path), actors_prompts=frozenset({"new111111111"})
    )

    assert _actor_rows(tmp_path) == ["Maria Weber"]
    assert stats.actors_older_prompt == 0
    assert "older prompt" not in format_stats(stats, "index")


def test_build_index_for_passes_the_owner_and_the_prompt_in_force(
    tmp_path, settings_for, monkeypatch
):
    """id: ADR-0008"""
    settings = settings_for(tmp_path, owner_addresses=["anna@example.test"])
    seen: dict = {}

    def recording(storage, **kwargs):
        seen.update(kwargs)
        return build_module.IndexStats()

    monkeypatch.setattr(build_module, "build_index", recording)
    build_module.build_index_for(settings)

    assert seen["owner_addresses"] == settings.archive_owner_addresses
    assert "anna@example.test" in seen["owner_addresses"]
    assert seen["actors_prompts"] == current_prompt_ids(settings)
    assert seen["actors_prompts"]  # the structured strategy is the default
    assert seen["translation_languages"] == (settings.translation.target_language,)


def test_every_rebuilding_command_goes_through_build_index_for():
    """A bare `build_index` call in a command would rebuild without the owner or the prompt.

    id: ADR-0008
    """
    root = Path(build_module.__file__).resolve().parents[1]
    offenders = []
    for path in root.rglob("*.py"):
        if path.name == "build.py" and path.parent.name == "index":
            continue
        text = path.read_text(encoding="utf-8")
        for number, line in enumerate(text.splitlines(), 1):
            if (
                re.search(r"(?<![\w.])build_index\(", line)
                and "def build_index" not in line
            ):
                offenders.append(f"{path.relative_to(root)}:{number}: {line.strip()}")
    # The workshop's settings-less dispatch (a test calling `dispatch` directly) is the one exception.
    assert offenders == [
        "serve/http.py:596: return build_index(_archive(root, settings))"
    ]
