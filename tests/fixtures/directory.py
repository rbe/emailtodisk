"""Deterministic, network-free directory-import generator.

Writes a tree of ordinary files the real ``import`` command copies in. The
shapes that have bitten this project live here: a subdirectory as one unit, a
loose file as its own unit, nesting below the first level, and a ``summary_*``
Markdown file that filename rules used to drop (EXT-2).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class DirectorySpec:
    """Relative path -> UTF-8 text. Directories are implied by the paths."""

    files: dict[str, str]


def write_directory(root: Path, spec: DirectorySpec) -> Path:
    """Materialise ``spec`` under ``root``. Returns ``root``."""
    root.mkdir(parents=True, exist_ok=True)
    for relative, content in spec.files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    return root


def typical_tree() -> DirectorySpec:
    """The layout ``tests/test_importer.py`` uses: one folder, one loose file."""
    return DirectorySpec(
        files={
            "Vorgang/notiz.md": "Notiz zum Vorgang.",
            "Vorgang/scans/seite1.txt": "Seite eins.",
            "rechnung.txt": "1.250,00 EUR",
        }
    )


def with_generated_looking_markdown() -> DirectorySpec:
    """A user's ``summary_*.md`` that convert/load_unit used to drop (EXT-2)."""
    return DirectorySpec(
        files={
            "Vorgang/summary_2021.md": "Der Nutzer brachte SEAM-DOC-1 mit.",
            "Vorgang/rechnung.txt": "SEAM-DOC-2 liegt in der Rechnung.",
        }
    )


def fact_imported_invoice() -> DirectorySpec:
    """Directory-shaped twin of the mail ``amounts_and_currencies`` fixture."""
    return DirectorySpec(
        files={
            "Import_Kostenaufstellung/rechnung.md": (
                "Hallo,\n\n"
                "die Rechnung 8842 ueber 12.480,75 EUR ist am 01.03.2024 faellig.\n"
                "Die Zusatzleistung wurde mit 950,00 CHF berechnet.\n"
                "Fuer die Nachbestellung liegt noch kein Betrag vor.\n\n"
                "Gruesse\nBuchhaltung\n"
            )
        }
    )
