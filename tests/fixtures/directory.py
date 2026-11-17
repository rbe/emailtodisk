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


def fact_mentioned_person_letter() -> DirectorySpec:
    """A letter from one person about another (module 9, the document roles).

    From the property manager, Petra Lindner, to Ralf Bensmann, about the new
    tenant Elif Aydin. A directory import has no envelope, so every participant
    is the model's, and the roles are exactly what the prompt's definitions
    decide: Aydin is mentioned, and filing her as sender writes the wrong
    author (feature 40, decision 3).
    """
    return DirectorySpec(
        files={
            "Import_Mieterwechsel/schreiben.md": (
                "Hausverwaltung Krueger GmbH\nPetra Lindner\n\n"
                "Herrn Ralf Bensmann\n\n"
                "Mieterwechsel Wohnung 3\n\n"
                "Sehr geehrter Herr Bensmann,\n\n"
                "Frau Elif Aydin zieht am 01.05.2024 als neue Mieterin in die "
                "Wohnung 3 ein. Frau Aydin hat den Mietvertrag am 15.04.2024 "
                "unterschrieben.\n\n"
                "Mit freundlichen Gruessen\nPetra Lindner\nHausverwaltung Krueger GmbH\n"
            )
        }
    )


def fact_documents() -> DirectorySpec:
    """Every directory-sourced fact fixture, as one tree imported once."""
    files: dict[str, str] = {}
    for spec in (fact_imported_invoice(), fact_mentioned_person_letter()):
        files.update(spec.files)
    return DirectorySpec(files=files)
