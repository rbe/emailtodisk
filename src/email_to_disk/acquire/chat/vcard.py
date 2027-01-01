"""The names of phone numbers and mail addresses, from contacts exported as vCard (RFC 6350).

Apple's app Contacts writes one ``.vcf`` file for all contacts. Only the name, the
numbers, and the addresses are read, and nothing of the file is stored but the
name of a person who is in a chat.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
import re

#: A number with fewer digits, as a short code of a company, is compared as it is.
MIN_NATIONAL_DIGITS = 7

_UNESCAPED = re.compile(r"\\(.)")


@dataclass
class Contacts:
    """Who has which number or address. One that two names share has no name."""

    _names: dict[str, set[str]] = field(default_factory=dict)

    @property
    def known(self) -> bool:
        return bool(self._names)

    def add(self, name: str, handles: Iterable[str]) -> None:
        for handle in handles:
            for form in _forms(handle):
                self._names.setdefault(form, set()).add(name)

    def name_of(self, handle: str) -> str:
        for form in _forms(handle):
            names = self._names.get(form, set())
            if len(names) == 1:
                return next(iter(names))
        return ""


def read_contacts(folder: Path) -> Contacts:
    """Every contact of the ``.vcf`` files directly in ``folder``. Raises ``OSError``."""
    contacts = Contacts()
    for path in sorted(folder.iterdir()):
        if path.suffix.casefold() == ".vcf" and not path.is_symlink():
            for name, handles in _cards(path.read_text("utf-8-sig", "replace")):
                contacts.add(name, handles)
    return contacts


def _cards(text: str) -> Iterator[tuple[str, list[str]]]:
    name, company, handles = "", "", []
    # A line that begins with a space continues the line before it.
    for line in re.sub(r"\r?\n[ \t]", "", text).splitlines():
        head, _, value = line.partition(":")
        kind = head.split(";", 1)[0].rsplit(".", 1)[-1].upper()
        if kind == "BEGIN":
            name, company, handles = "", "", []
        elif kind == "FN":
            name = _plain(value)
        elif kind == "ORG":
            company = _plain(value.rstrip(";"))
        elif kind in ("TEL", "EMAIL"):
            handles.append(_plain(value.removeprefix("tel:")))
        elif kind == "END" and (name or company) and handles:
            yield name or company, handles


def _plain(value: str) -> str:
    return _UNESCAPED.sub(
        lambda found: " " if found[1] in "nN" else found[1], value
    ).strip()


def _forms(handle: str) -> list[str]:
    """What two ways to write one number or address have in common, the exact one first."""
    if "@" in handle:
        return [handle.strip().casefold()]
    digits = re.sub(r"\D", "", handle)
    if not digits:
        # The name of a sender, as a company gives one: it is no number.
        return [handle.strip().casefold()]
    written = handle.strip()
    if written.startswith("+"):
        number = f"+{digits}"
    elif digits.startswith("00"):
        number = f"+{digits[2:]}"
    else:
        number = digits
    national = digits.lstrip("0")
    if len(national) < MIN_NATIONAL_DIGITS:
        return [number]
    # 0151 2345678 and +49 151 2345678 end with the same digits.
    return [number, f"…{national[-MIN_NATIONAL_DIGITS - 2 :]}"]
