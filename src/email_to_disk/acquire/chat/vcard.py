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

#: A number with fewer digits is a short code of a company, which has no country code.
MIN_NATIONAL_DIGITS = 7

_PHONE_NUMBER = re.compile(
    r"\s*\+?[\s()./\u2010-\u2015-]*\d[\d\s()./\u2010-\u2015-]*", re.ASCII
)
_UNESCAPED = re.compile(r"\\(.)")


@dataclass(frozen=True)
class _Number:
    """A phone number: with its country code, or as it is dialled inside a country."""

    digits: str
    is_international: bool

    def national_forms(self) -> set[str]:
        """What is dialled inside the country. Its code has one digit to three."""
        if not self.is_international:
            return {self.digits.lstrip("0")}
        rests = {self.digits[size:].lstrip("0") for size in (1, 2, 3)}
        return {rest for rest in rests if len(rest) >= MIN_NATIONAL_DIGITS}


@dataclass
class Contacts:
    """Who has which number or address. One that two names share has no name."""

    _exact: dict[object, set[str]] = field(default_factory=dict)
    #: Whether a number has a country code, and its form inside the country -> names.
    _national: dict[tuple[bool, str], set[str]] = field(default_factory=dict)

    @property
    def known(self) -> bool:
        return bool(self._exact)

    def add(self, name: str, handles: Iterable[str]) -> None:
        for handle in filter(None, handles):
            form = _form(handle)
            self._exact.setdefault(form, set()).add(name)
            if isinstance(form, _Number):
                for rest in form.national_forms():
                    key = (form.is_international, rest)
                    self._national.setdefault(key, set()).add(name)

    def name_of(self, handle: str) -> str:
        form = _form(handle)
        names = self._exact.get(form, set())
        if not names and isinstance(form, _Number):
            # 0151 2345678 is +49 151 2345678. Two country codes are two numbers.
            names = set().union(
                *(
                    self._national.get((not form.is_international, rest), set())
                    for rest in form.national_forms()
                )
            )
        return next(iter(names)) if len(names) == 1 else ""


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


def _form(handle: str) -> _Number | str:
    """What two ways to write one number or address have in common."""
    written = handle.replace("(0)", "") if handle.startswith("+") else handle
    if not _PHONE_NUMBER.fullmatch(written):
        # A mail address, or the name that a company sends with, as ``Check24``.
        return handle.strip().casefold()
    digits = re.sub(r"\D", "", written)
    if written.strip().startswith("+"):
        return _Number(digits, True)
    if digits.startswith("00"):
        return _Number(digits[2:], True)
    return _Number(digits, False)
