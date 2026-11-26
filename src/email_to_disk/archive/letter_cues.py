"""What a document states in fixed places: to whom it is written, by whom, and when.

[Feature 40](../../../docs/features/40-who-said-it-and-when.md), decision 3: a
document's author and addressee come from the document itself, and the sender
of the mail it was attached to is only who passed it on. A letter states all
three where convention puts them, and those places are all this module reads:

- **the salutation** names the addressee: "Sehr geehrte Frau Dr. Müller,",
  "Dear Ms Smith,". "Sehr geehrte Damen und Herren" names nobody;
- **the closing formula** - "Mit freundlichen Grüßen", "Kind regards" - is
  followed within a few lines by the author's name. After "i.A.", "i.V." or
  "ppa." that name is a signer writing for an organisation, and the
  organisation is the author;
- **the date line** - "Berlin, 07.06.2018", "Datum: 07.06.2018" - above the
  salutation says when it was written. Which line is a date line is decided
  here; the date on it is read by ``quoted_history.stated_moment``, the
  archive's one reader of written dates (decision 7).

The text is a converter's output: layout gone, line breaks mostly kept, page
markers, OCR noise, and sometimes several letters in one file. So each cue is
anchored: the first salutation, the first closing after it, and the date line
nearest above it. Each is cited like a quote - ``cue`` (``text`` for the date)
is the line it was read from, verbatim - and a line nothing fits stays unread:
unknown is a value, a guess is not.

``document_envelope`` joins the cues with the people the model named in the
same document with a verified quote. Where the two agree the field is settled;
where they disagree both are kept and the field is ``disputed``.

**Not read:** the address field. Where it sits depends on a page layout the
extracted text no longer has; the salutation and the model's verified
recipient cover the same ground. Nothing here raises: ``index`` runs it over
every document in an archive.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from email_to_disk.archive.envelope import (
    Envelope,
    Evidence,
    Moment,
    NamedInText,
    Party,
)
from email_to_disk.archive.quoted_history import stated_moment

_LETTER = Evidence.LETTER.value
_NAMED = Evidence.NAMED_IN_TEXT.value

#: Lines after a closing formula that its name may stand on, blank lines not
#: counted. Further down is an enclosure list, a footer or the next letter.
CLOSING_WINDOW = 6

#: Without a salutation to anchor it, a date standing alone on a line is the
#: document's date only this near the top; further down it is as likely a table
#: cell. A date line that names a place or says "Datum:" counts anywhere.
HEAD_LINES = 12

#: Lines read from the top. A salutation further in than this is not a letter's.
MAX_LINES = 50_000

#: No cue line is longer: a longer one is prose, or paragraphs run together.
_MAX_LINE = 300
_MAX_DATE_LINE = 80
_MAX_NAME_CHARS = 80
_MAX_NAME_WORDS = 8

# --------------------------------------------------------------------------
# Lines
# --------------------------------------------------------------------------

#: Stands for a page boundary in the line list: pdfminer ends each page with a
#: form feed, and the OCR and converter markers are HTML comments.
_PAGE_BREAK = "\f"
#: Besides "\n" and "\r": a vertical tab (a manual line break in Word), NEL, and
#: Unicode's line and paragraph separators.
_LINE_END = re.compile("\r\n|[\n\r\x0b\x85" + chr(0x2028) + chr(0x2029) + "]")
#: A tab or a run of spaces: two columns flattened onto one line (an address
#: field beside the date, two signatures side by side).
_COLUMNS = re.compile(r"\t|\s{3,}")

#: Soft hyphen, zero-width space, non-joiner and joiner, word joiner, byte order mark.
_INVISIBLE = dict.fromkeys((0x00AD, 0x200B, 0x200C, 0x200D, 0x2060, 0xFEFF))
_FOOTNOTE_REF = re.compile(r"\[\^[^\]\s]{1,24}\]")
_MARKDOWN_ESCAPE = re.compile(r"\\([\\`*_{}\[\]()#+\-.!|])")
_LEADING_NOISE = " |'\"‚„“”‘’»«•·~°*_\\.,;:"
_TRAILING_NOISE = ' |*_\\"“”'
_HEADING = re.compile(r"#{1,6}(?:\s|$)")
_HAS_DIGIT = re.compile(r"\d")


def _lines(text: str) -> list[str]:
    lines: list[str] = []
    for line in _LINE_END.split(text):
        if _PAGE_BREAK in line:
            parts = line.split(_PAGE_BREAK)
            lines.append(parts[0])
            for part in parts[1:]:
                lines.append(_PAGE_BREAK)
                lines.append(part)
        else:
            lines.append(line)
        if len(lines) >= MAX_LINES:
            break
    return lines


def _clean(line: str) -> str:
    """``line`` as the cue patterns read it: no markup, no OCR edge noise, single spaces."""
    text = line
    if not text.isascii():
        text = unicodedata.normalize("NFKC", text).translate(_INVISIBLE)
    if "[^" in text:
        text = _FOOTNOTE_REF.sub("", text)
    if "\\" in text:
        text = _MARKDOWN_ESCAPE.sub(r"\1", text)
    text = text.replace("**", "").replace("__", "")
    text = " ".join(text.split())
    return text.lstrip(_LEADING_NOISE).rstrip(_TRAILING_NOISE)


def _is_boundary(raw: str, text: str) -> bool:
    """A page break, a converter's marker, or a heading: what follows is not the same block."""
    return raw == _PAGE_BREAK or text.startswith("<!--") or bool(_HEADING.match(text))


def _first_column(raw: str) -> str:
    """The first column of ``raw`` that holds anything once noise is gone."""
    for segment in _COLUMNS.split(raw.strip()):
        if _clean(segment):
            return segment
    return ""


def _token(word: str) -> str:
    return word.casefold().strip(".,;:!?()[]\"'„“”‘’")


# --------------------------------------------------------------------------
# Words that are not names
# --------------------------------------------------------------------------

#: Lowercase words a name or an organisation may hold between capitalised ones.
_PARTICLES = frozenset(
    {
        "von",
        "vom",
        "van",
        "der",
        "den",
        "dem",
        "des",
        "de",
        "del",
        "della",
        "di",
        "da",
        "du",
        "dos",
        "das",
        "die",
        "la",
        "le",
        "les",
        "zu",
        "zum",
        "zur",
        "y",
        "of",
        "the",
        "and",
        "und",
        "or",
        "oder",
        "für",
        "fuer",
        "et",
        "am",
        "an",
        "im",
        "in",
        "bei",
        "auf",
        "for",
        "on",
        "upon",
        "&",
        "+",
        "-",
        "–",
        "—",
    }
)

#: Honorifics and titles, compared without their dots. Dropped before two names
#: are compared, and a salutation that holds nothing else names nobody.
_HONORIFICS = frozenset(
    {
        "frau",
        "herr",
        "herrn",
        "fr",
        "hr",
        "hrn",
        "dr",
        "drs",
        "dres",
        "prof",
        "professor",
        "professorin",
        "dipl",
        "ing",
        "mr",
        "mrs",
        "ms",
        "miss",
        "mx",
        "sir",
        "madam",
        "madame",
        "dame",
        "lady",
        "lord",
        "rev",
        "hon",
        "jr",
        "sr",
        "familie",
        "family",
    }
)
#: Degrees and title parts that are also given names or words ("Phil", "Ma"):
#: titles only when written with a dot.
_DOTTED_TITLES = frozenset(
    {
        "med",
        "dent",
        "vet",
        "rer",
        "nat",
        "pol",
        "phil",
        "jur",
        "oec",
        "habil",
        "kfm",
        "kffr",
        "ma",
        "ba",
        "msc",
        "bsc",
        "mba",
        "llm",
        "phd",
        "mag",
        "eng",
    }
)

#: A salutation whose name starts with one of these addresses a group or a role,
#: not a person: "Damen und Herren", "Hi all", "Liebe Kolleginnen".
_GENERIC = frozenset(
    {
        "damen",
        "herren",
        "zusammen",
        "allerseits",
        "alle",
        "ihr",
        "euch",
        "leute",
        "team",
        "kunde",
        "kundin",
        "kunden",
        "kundinnen",
        "kollege",
        "kollegin",
        "kollegen",
        "kolleginnen",
        "mitglied",
        "mitglieder",
        "mieter",
        "mieterin",
        "mieterinnen",
        "vermieter",
        "vermieterin",
        "eigentümer",
        "eigentümerin",
        "eigentümerinnen",
        "nachbarn",
        "nachbarin",
        "nachbar",
        "eltern",
        "freunde",
        "freundinnen",
        "mitarbeiter",
        "mitarbeiterin",
        "mitarbeiterinnen",
        "mitarbeitende",
        "teilnehmer",
        "teilnehmerin",
        "teilnehmende",
        "bewerber",
        "bewerberin",
        "interessent",
        "interessentin",
        "interessenten",
        "patient",
        "patientin",
        "versicherte",
        "versicherter",
        "abonnent",
        "abonnentin",
        "nutzer",
        "nutzerin",
        "empfänger",
        "leser",
        "leserin",
        "leserinnen",
        "geschäftspartner",
        "all",
        "everyone",
        "everybody",
        "there",
        "folks",
        "guys",
        "people",
        "colleague",
        "colleagues",
        "customer",
        "customers",
        "client",
        "clients",
        "member",
        "members",
        "friend",
        "friends",
        "tenant",
        "tenants",
        "applicant",
        "applicants",
        "parents",
        "neighbour",
        "neighbours",
        "neighbor",
        "neighbors",
        "resident",
        "residents",
        "patients",
        "subscriber",
        "subscribers",
        "user",
        "users",
        "valued",
        "supporters",
        "partners",
        "reader",
        "readers",
        "owner",
        "owners",
        "homeowner",
        "sirs",
        "moin",
    }
)

#: First words of a line that labels something rather than naming someone.
_LABELS = frozenset(
    {
        "tel",
        "telefon",
        "telephone",
        "phone",
        "fon",
        "fax",
        "telefax",
        "mobil",
        "mobile",
        "handy",
        "cell",
        "e-mail",
        "email",
        "mail",
        "web",
        "internet",
        "homepage",
        "website",
        "url",
        "iban",
        "bic",
        "swift",
        "blz",
        "konto",
        "kontonummer",
        "bankverbindung",
        "sitz",
        "handelsregister",
        "hrb",
        "hra",
        "ust",
        "ust-id",
        "ust-idnr",
        "steuernummer",
        "steuer-nr",
        "vat",
        "anlage",
        "anlagen",
        "beilage",
        "beilagen",
        "enclosure",
        "enclosures",
        "encl",
        "attachment",
        "attachments",
        "cc",
        "bcc",
        "kopie",
        "copy",
        "verteiler",
        "ps",
        "p.s",
        "pps",
        "seite",
        "page",
        "postfach",
        "betreff",
        "betr",
        "re",
        "subject",
        "datum",
        "date",
        "ort",
        "aktenzeichen",
        "az",
        "zeichen",
        "nachricht",
        "schreiben",
        "durchwahl",
        "zimmer",
        "raum",
        "sprechzeiten",
        "öffnungszeiten",
        "geschäftszeiten",
        "hinweis",
        "note",
        "anmerkung",
        "wichtig",
        "important",
    }
)

#: What stands where a signature goes: "(Unterschrift)", "[signature]".
_PLACEHOLDERS = frozenset(
    {
        "unterschrift",
        "unterschriften",
        "unterzeichner",
        "unterzeichnet",
        "signatur",
        "signature",
        "signed",
        "gezeichnet",
        "unleserlich",
        "illegible",
        "stempel",
        "firmenstempel",
        "siegel",
        "seal",
        "stamp",
        "name",
        "vorname",
        "nachname",
    }
)

#: Whole lines that follow a closing without naming anyone.
_NOT_NAMES = frozenset(
    {
        "vielen dank",
        "danke",
        "danke schön",
        "dankeschön",
        "herzlichen dank",
        "besten dank",
        "thank you",
        "thanks",
        "many thanks",
        "thank you very much",
        "alles gute",
        "bis bald",
        "bis dann",
        "see you",
        "cheers",
    }
)

#: Words that name a function or a department, not the organisation a signer
#: writes for ("Sachbearbeiter", "Kundenservice").
_ROLES = frozenset(
    {
        "sachbearbeiter",
        "sachbearbeiterin",
        "sachbearbeitung",
        "kundenservice",
        "kundenbetreuung",
        "kundenberater",
        "kundenberaterin",
        "kundendienst",
        "berater",
        "beraterin",
        "assistent",
        "assistentin",
        "assistenz",
        "sekretariat",
        "sekretärin",
        "referent",
        "referentin",
        "leiter",
        "leiterin",
        "leitung",
        "abteilung",
        "abteilungsleiter",
        "abteilungsleiterin",
        "geschäftsführer",
        "geschäftsführerin",
        "geschäftsführung",
        "vorstand",
        "vorsitzender",
        "vorsitzende",
        "prokurist",
        "prokuristin",
        "team",
        "teamleiter",
        "teamleiterin",
        "mitarbeiter",
        "mitarbeiterin",
        "bereich",
        "fachbereich",
        "service",
        "support",
        "buchhaltung",
        "vertrieb",
        "manager",
        "director",
        "assistant",
        "officer",
        "secretary",
        "department",
        "dept",
        "head",
        "representative",
        "advisor",
        "adviser",
        "consultant",
        "clerk",
        "accountant",
        "ceo",
        "cfo",
        "coo",
        "cto",
        "president",
        "chairman",
        "chair",
        "associate",
        "executive",
        "coordinator",
        "specialist",
        "administrator",
        "administration",
        "accounts",
        "billing",
        "sales",
        "office",
    }
)

#: The form a company's name carries: "Muster GmbH", "Example Ltd".
_COMPANY_FORM = re.compile(
    r"(?<![^\W_])(?:gGmbH|GmbH|GesmbH|mbH|AG|KGaA|KG|OHG|oHG|GbR|UG|SE|eG|e\.\s?G\.|e\.\s?V\.|"
    r"e\.\s?K\.|PartGmbB|PartG|mbB|Ltd|Limited|LLC|L\.L\.C\.|LLP|PLC|plc|Inc|Corp|Corporation|"
    r"S\.A\.|SA|SAS|SARL|B\.V\.|BV|N\.V\.|NV|A/S|ApS|AB|Oy|S\.p\.A\.|SpA|S\.r\.l\.|Srl|Pty)"
    r"(?![^\W_])"
)


def _has_company_form(name: str) -> bool:
    return bool(_COMPANY_FORM.search(name))


def _is_role(name: str) -> bool:
    return any(_token(word) in _ROLES for word in name.split())


# --------------------------------------------------------------------------
# Names
# --------------------------------------------------------------------------

_POSSESSIVE = re.compile(r"(?:Ihr\(e\)|Ihre|Ihr|Deine|Dein|Eure|Euer|Your)\s+(?=\S)")
_SIGNED = re.compile(r"(?:gez|sgd)\.\s*", re.IGNORECASE)
_PARENTHESISED = re.compile(r"\([^()]*\)")
_LIST_ITEM = re.compile(r"(?:[-*+]|\d+[.)])\s")
#: Where a name line goes on to say something else: "Max Mustermann, Vertrieb".
_NAME_TAIL = re.compile(r",|\s[-–—]\s")
_NOT_IN_NAMES = frozenset(":·•|§%€$£=<>{}[]#*@")
#: Lowercase parts of a title or a name: "Dr. med.", "Dr. h.c.", "i. L.".
_TITLE_PARTS = frozenset(
    {
        "med.",
        "dent.",
        "vet.",
        "rer.",
        "nat.",
        "pol.",
        "phil.",
        "jur.",
        "oec.",
        "habil.",
        "mult.",
        "h.c.",
        "jun.",
        "sen.",
        "dipl.",
        "ing.",
    }
)
_INITIAL = re.compile(r"[^\W\d_]\.")


def _abbreviation(word: str) -> bool:
    """A word whose final dot is part of it: "e.V.", "Inc.", "Jr.", an initial."""
    return word.endswith(".") and (len(word) <= 5 or "." in word[:-1])


def _name_word(word: str, *, digits: bool) -> bool:
    """Can ``word`` stand in a name or an organisation's name?"""
    if word.casefold() in _PARTICLES and not word[:1].isupper():
        return True
    if _COMPANY_FORM.fullmatch(word.rstrip(",")):
        return True
    if word.casefold() in _TITLE_PARTS or _INITIAL.fullmatch(word):
        return True
    if not word[:1].isupper():
        return False
    return all(
        ch.isalpha() or ch in "-'’.&" or (digits and ch.isdigit()) for ch in word
    )


def _name_from(text: str) -> str:
    """The name of a person or organisation ``text`` consists of, or "" if it is something else."""
    text = text.strip()
    possessive = _POSSESSIVE.match(text)
    if possessive:
        text = text[possessive.end() :]
    signed = _SIGNED.match(text)
    if signed:
        text = text[signed.end() :]
    if text[:1] in "([" and text[-1:] in ")]":
        text = text[
            1:-1
        ].strip()  # the name printed under a signature: "(Max Mustermann)"
    tail = _NAME_TAIL.search(text)
    if tail:
        text = text[: tail.start()]
    text = text.strip().rstrip(";")
    if not text or len(text) > _MAX_NAME_CHARS or _LIST_ITEM.match(text):
        return ""
    folded = text.casefold()
    if "://" in folded or "www." in folded or any(ch in _NOT_IN_NAMES for ch in text):
        return ""
    company = _has_company_form(text)
    if not company and _HAS_DIGIT.search(text):
        return ""
    if text.endswith(("?", "!")):
        return ""
    words = _PARENTHESISED.sub(" ", text).split()
    if not words or len(words) > _MAX_NAME_WORDS:
        return ""
    tokens = [_token(word) for word in words]
    if tokens[0] in _LABELS or any(token in _PLACEHOLDERS for token in tokens):
        return ""
    if " ".join(tokens) in _NOT_NAMES:
        return ""
    if text.endswith(".") and not _abbreviation(words[-1]):
        return ""  # a sentence
    if not all(_name_word(word, digits=company) for word in words):
        return ""
    if not any(
        word[:1].isupper() and sum(ch.isalpha() for ch in word) >= 2 for word in words
    ):
        return ""
    if words[0].casefold() in _PARTICLES and not words[0][:1].isupper():
        return ""
    return text


#: A name's full words and its initials.
_Comparable = tuple[frozenset[str], frozenset[str]]


def _comparable(name: str) -> _Comparable:
    """A name's words and its initials, casefolded, without honorifics, titles or punctuation."""
    words: set[str] = set()
    initials: set[str] = set()
    for token in unicodedata.normalize("NFKC", name).casefold().split():
        token = token.strip(",;:()[]\"'„“”‘’")
        parts = [part for part in re.split(r"[.\-]", token) if part]
        dotted = "." in token
        joined = "".join(parts)
        if (
            joined in _HONORIFICS
            or (dotted and joined in _DOTTED_TITLES)
            or (
                parts
                and all(
                    p in _HONORIFICS or (dotted and p in _DOTTED_TITLES) for p in parts
                )
            )
        ):
            continue
        for word in re.findall(r"[^\W_]+", token):
            (initials if len(word) == 1 else words).add(word)
    return frozenset(words), frozenset(initials)


def _within(small: _Comparable, large: _Comparable) -> bool:
    words, initials = small
    if not words <= large[0]:
        return False
    letters = {word[0] for word in large[0]} | large[1]
    return initials <= letters


def _agree(one: str, other: str) -> bool:
    """Do two strings name the same person, one's words a subset of the other's?

    "Frau Dr. Müller" agrees with "Dr. Anna Müller", and "A. Müller" with
    "Anna Müller" (an initial stands for a word with that first letter). A
    string with no word left once honorifics are dropped agrees with nothing:
    there is nothing to compare.
    """
    first, second = _comparable(one), _comparable(other)
    if not first[0] or not second[0]:
        return False
    return _within(first, second) or _within(second, first)


def _fuller(named: str, stated: str) -> str:
    """The named participant's name, unless the letter's own says more."""
    return stated if len(_comparable(stated)[0]) > len(_comparable(named)[0]) else named


# --------------------------------------------------------------------------
# Salutation
# --------------------------------------------------------------------------

_TO_WHOM = re.compile(r"to\s+whom\s+it\s+may\s+concern(?![^\W\d_])", re.IGNORECASE)
_GREETING = re.compile(
    r"(?:(?P<formal>sehr\s+(?:geehrte|verehrte)[rs]?|hochverehrte[rs]?)"
    r"|(?P<named>liebe[rs]?|dear(?:est)?)"
    r"|(?P<open>hallo|hello|hi|hey|moin|guten\s+(?:tag|morgen|abend)"
    r"|good\s+(?:morning|afternoon|evening)))"
    r"(?![^\W\d_])",
    re.IGNORECASE,
)
_NAME_END = re.compile(r"[,!:;?]")


def _salutation_name(words: list[str]) -> list[str]:
    """The run of name words a salutation opens with, without trailing particles."""
    taken: list[str] = []
    for word in words:
        if not _name_word(word, digits=True):
            break
        if (
            word.endswith(".")
            and len(word) >= 4
            and "." not in word[:-1]
            and word.casefold() not in _TITLE_PARTS
            and word[:-1].casefold() not in _HONORIFICS | _DOTTED_TITLES
        ):
            taken.append(
                word[:-1]
            )  # "Hallo Anna. Wie geht's" - the sentence ends the name
            break
        taken.append(word)
    while taken and taken[-1].casefold() in _PARTICLES:
        taken.pop()
    if taken and taken[0].casefold() in _PARTICLES:
        return []
    return taken


def _addresses_nobody(words: list[str]) -> bool:
    """A salutation to a group, a role or a bare honorific: "Damen und Herren", "Herr"."""
    tokens = [
        _token(word)
        for word in words
        if _token(word).replace(".", "") not in _HONORIFICS
        and word.casefold() not in _PARTICLES
    ]
    return not tokens or tokens[0] in _GENERIC


def _salutation(line: str) -> tuple[bool, str]:
    """Whether ``line`` is a salutation, and the name it addresses ("" for nobody)."""
    if _CLOSING.match(line):
        return False, ""  # "Liebe Grüße" closes a letter
    if _TO_WHOM.match(line):
        return True, ""
    greeting = _GREETING.match(line)
    if greeting is None:
        return False, ""
    rest = line[greeting.end() :]
    end = _NAME_END.search(rest)
    words = (rest[: end.start()] if end else rest).split()
    taken = _salutation_name(words)
    if taken:
        if _addresses_nobody(taken):
            return True, ""
        return True, " ".join(taken)
    if words and _token(words[0]) in _GENERIC:
        return True, ""
    if greeting.group("formal"):
        return True, ""
    if greeting.group("open") and not words:
        return True, ""
    return False, ""


# --------------------------------------------------------------------------
# Closing
# --------------------------------------------------------------------------

_CLOSING = re.compile(
    r"(?:(?:mit\s+)?(?:(?:freundlich|frdl|herzlich|best|lieb|viel|schön|kollegial|sonnig)"
    r"[^\W\d_]*\.?\s+){1,3}gr(?:ü|ue|u)(?:ß|ss|b)(?:en|e)?"
    r"|(?:with\s+)?(?:kind|best|warm|warmest|kindest|sincere|many)\s+regards"
    r"|(?:with\s+)?(?:best|kind|warm)\s+wishes"
    r"|yours\s+(?:sincerely|faithfully|truly)"
    r"|(?:very\s+)?truly\s+yours|(?:sincerely|faithfully|respectfully)\s+yours"
    r"|(?P<single>hochachtungsvoll|mfg|gru(?:ß|ss)|grü(?:ß|ss)e|regards|sincerely"
    r"|faithfully|respectfully|yours))"
    r"(?![^\W\d_])",
    re.IGNORECASE,
)
#: The marker of someone signing for another: "i.A." (im Auftrag), "i.V." (in
#: Vertretung), "ppa." (per procura). An uppercase "I.A." is what a word
#: processor makes of "i.A." at the start of a paragraph; with a space it is
#: as likely a pair of initials, and is not read as one.
_PROXY = re.compile(
    r"(?:i\.\s?[AV]\.|I\.[AV]\.|[Pp]pa\.|PPA\.|(?:i\.\s?[AV]|[Pp]pa|PPA)(?=[\s:,]|$)"
    r"|[Ii]m\s+Auftrag(?![^\W\d_])|[Ii]n\s+Vertretung(?![^\W\d_]))\s*[:,]?\s*"
)


def _closing(line: str) -> str | None:
    """What follows a closing formula on its line ("" for nothing); None if ``line`` is none."""
    match = _CLOSING.match(line)
    if match is None or line.endswith("?") or len(line.split()) > 12:
        return None
    rest = line[match.end() :].lstrip(" ,.;:!-–—")
    if rest and match.group("single") and not (_PROXY.match(rest) or _name_from(rest)):
        return None  # "Regards to your family" is a sentence, not a closing
    return rest


@dataclass(frozen=True)
class _Signature:
    """One line of a closing's window: what it says, as far as a signature goes."""

    cue: str
    proxy: bool
    name: str


def _signature_line(cue: str, text: str) -> _Signature:
    signed = _SIGNED.match(text)
    if signed:
        text = text[signed.end() :]
    proxy = _PROXY.match(text)
    if proxy:
        return _Signature(cue, True, _name_from(text[proxy.end() :]))
    return _Signature(cue, False, _name_from(text))


def _window(lines: list[str], at: int, rest: str, cue: str) -> list[_Signature]:
    """The lines after the closing at ``at`` that its signature may stand on."""
    window = [_signature_line(cue, rest)] if rest else []
    counted = 0
    for index in range(at + 1, len(lines)):
        if counted >= CLOSING_WINDOW:
            break
        raw = lines[index]
        if raw == _PAGE_BREAK:
            break
        if len(raw) > _MAX_LINE:
            counted += 1
            continue
        text = _clean(raw)
        if not text:
            continue
        if (
            _is_boundary(raw, text)
            or _closing(text) is not None
            or _salutation(text)[0]
        ):
            break
        counted += 1
        window.append(_signature_line(raw.strip(), _clean(_first_column(raw))))
    return window


def _signed(window: list[_Signature]) -> tuple[Party | None, Party | None]:
    """The author and the signer a closing's window states."""
    proxy = next((i for i, line in enumerate(window) if line.proxy), None)
    if proxy is None:
        for line in window:
            if line.name:
                return Party(name=line.name, evidence=_LETTER, cue=line.cue), None
        return None, None
    signer: int | None = proxy
    if not window[proxy].name:
        signer = next(
            (
                i
                for i in range(proxy + 1, len(window))
                if window[i].name
                and not window[i].proxy
                and not _has_company_form(window[i].name)
            ),
            None,
        )
    others = [
        i
        for i, line in enumerate(window)
        if line.name and not line.proxy and i != signer
    ]
    organisation = next((i for i in others if _has_company_form(window[i].name)), None)
    if organisation is None:
        organisation = next((i for i in others if not _is_role(window[i].name)), None)

    def party(index: int | None) -> Party | None:
        if index is None:
            return None
        return Party(name=window[index].name, evidence=_LETTER, cue=window[index].cue)

    return party(organisation), party(signer)


# --------------------------------------------------------------------------
# Date line
# --------------------------------------------------------------------------

#: The shapes a date takes at the end of a date line. Only the shape is read
#: here: the date itself is read by ``quoted_history.stated_moment``, the
#: archive's one reader of written dates (decision 7). A word where the month
#: goes is captured, because a line that is only "Seite 2, 2018" is no date line.
_DATE_FORMS = (
    r"\d{1,2}\.\s?\d{1,2}\.\s?(?:\d{4}|\d{2})"
    r"|\d{4}-\d{1,2}-\d{1,2}"
    r"|\d{1,2}/\d{1,2}/(?:\d{4}|\d{2})"
    r"|\d{1,2}(?:\.|st|nd|rd|th)?\s*(?:of\s+)?(?P<month>[^\W\d_]{3,10})\.?,?\s+(?:\d{4}|\d{2})"
    r"|(?P<month_first>[^\W\d_]{3,10})\.?\s+\d{1,2}(?:st|nd|rd|th)?,?\s+\d{4}"
)
_DATE_AT_END = re.compile(rf"(?:{_DATE_FORMS})\.?$", re.IGNORECASE)
_DATE_LABEL = re.compile(r"(?:datum|date|dated)(?![^\W\d_])\s*:?", re.IGNORECASE)
#: Words a place may hold besides capitalised ones: "Frankfurt am Main", "Halle (Saale)".
_PLACE_PARTICLES = frozenset(
    {
        "am",
        "an",
        "der",
        "die",
        "das",
        "den",
        "im",
        "in",
        "ob",
        "bei",
        "vor",
        "upon",
        "on",
        "sur",
        "le",
        "la",
        "de",
        "del",
        "di",
        "du",
        "near",
    }
)
_PLACE_ABBREVIATION = re.compile(r"[^\W\d_]{1,3}\.")  # "Frankfurt a. M.", "v. d. Höhe"
#: What looks like a date line whose date did not survive OCR: "Berlin, 07.O6.2018".
_GARBLED_DATE = re.compile(
    r"(?:den\s+|am\s+)?(?:\w{1,2}[.,/-]\s?\w{1,3}[.,/-]\s?\w{2,4}"
    r"|\d{1,2}\.?\s+[^\W\d_]{3,10}\.?\s+\w{2,4}|(?:im\s+)?[^\W\d_]{3,10}\.?\s+\d{4})\.?",
    re.IGNORECASE,
)


def _place(text: str) -> bool:
    """Is ``text`` a place, or a place and a weekday: "Frankfurt a. M.", "Berlin, Montag"?"""
    parts = [part.strip() for part in text.split(",")]
    if not 1 <= len(parts) <= 2:
        return False
    for part in parts:
        words = part.split()
        if not 1 <= len(words) <= 6 or not words[0][:1].isupper():
            return False
        for word in words:
            if any(not (ch.isalpha() or ch in ".-'’()") for ch in word):
                return False
            if not (
                word[:1].isupper()
                or word[:1] == "("
                or word.casefold() in _PLACE_PARTICLES
                or _PLACE_ABBREVIATION.fullmatch(word)
            ):
                return False
    return True


def _qualifier(prefix: str) -> str | None:
    """What stands before a date on its line: "bare", "qualified" (a place or a label), or None."""
    if not prefix:
        return "bare"
    if _DATE_LABEL.fullmatch(prefix):
        return "qualified"
    words = prefix.split()
    connector = words[-1].casefold() if words else ""
    if connector in {"den", "am", "the", "on"}:
        words = words[:-1]
    text = " ".join(words)
    if text.endswith(","):
        text = text[:-1].rstrip()
    elif connector != "den":
        return None  # "Berlin den 07.06.2018" needs no comma; "Fällig am" is no place
    return "qualified" if text and _place(text) else None


def _garbled(text: str) -> bool:
    """A line that says it is a date, by a label or a place and comma, and holds none that reads."""
    label = _DATE_LABEL.match(text)
    if label:
        body = text[label.end() :].strip()
    else:
        place, comma, body = text.partition(",")
        if not comma or not _place(place.strip()):
            return False
        body = body.strip()
    return bool(_HAS_DIGIT.search(body)) and _GARBLED_DATE.fullmatch(body) is not None


def _date_line(text: str, not_after: date | None) -> tuple[str, bool] | None:
    """(ISO day or "", whether a place or label qualifies it), or None if ``text`` is no date line.

    A date line is only a date, with at most a place, a weekday or a label
    before it. A date inside a sentence is what the text is about, not when it
    was written, and is not read. ``not_after`` settles a slash date that reads
    both day first and month first.
    """
    if len(text) > _MAX_DATE_LINE or not _HAS_DIGIT.search(text):
        return None
    # Every readable date ends in its year.
    match = _DATE_AT_END.search(text) if text.rstrip(".")[-1:].isdigit() else None
    if match:
        qualifier = _qualifier(text[: match.start()].strip())
        if qualifier is not None:
            read = stated_moment(match.group(0), _LETTER, not_after=not_after)
            day = read.stamp if read is not None and read.precision == "day" else ""
            worded = match.group("month") or match.group("month_first")
            if day or qualifier == "qualified" or not worded:
                return day, qualifier == "qualified"
    if _garbled(text):
        return "", True
    return None


def _dated(
    raw: str, cleaned: str, not_after: date | None
) -> tuple[Moment, bool] | None:
    """The date line in ``raw`` (any of its columns), and whether it is qualified.

    ``cleaned`` is ``raw`` already cleaned, read as is when there is one column.
    """
    if not _HAS_DIGIT.search(cleaned):
        return None
    line = raw.strip()
    if _COLUMNS.search(line) is None:
        segments = [(line, cleaned)]
    else:
        segments = [(segment, _clean(segment)) for segment in _COLUMNS.split(line)]
    for segment, text in segments:
        found = _date_line(text, not_after)
        if found is not None:
            stamp, qualified = found
            moment = Moment(
                stamp=stamp,
                precision="day" if stamp else "",
                evidence=_LETTER,
                text=segment.strip(),
            )
            return moment, qualified
    return None


# --------------------------------------------------------------------------
# The cues
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class LetterCues:
    """What a document's fixed places state. None where nothing does."""

    addressee: Party | None  # from the salutation
    author: (
        Party | None
    )  # the name under the closing; for "i.A."/"i.V."/"ppa." the organisation
    signed_by: Party | None  # the signer of an "i.A."/"i.V."/"ppa." letter
    date: Moment | None  # the date line


NO_CUES = LetterCues(addressee=None, author=None, signed_by=None, date=None)


def letter_cues(text: str, *, not_after: date | None = None) -> LetterCues:
    """The salutation, closing and date line of ``text``, a document's extracted text.

    The first salutation; the first closing after it (the first in the text
    when there is no salutation); the date line nearest above the salutation,
    or, without one, the first date line that names a place or a label, else
    a bare date near the top. ``not_after`` is a day the letter was not written
    after - the day a mail carried it - and settles a date line like
    "07/06/2018", which reads both day first and month first. Never raises.
    """
    if not isinstance(text, str) or not text.strip():
        return NO_CUES
    lines = _lines(text)
    salutation_at: int | None = None
    addressee: Party | None = None
    date_above: Moment | None = None
    first_qualified: Moment | None = None
    first_bare: Moment | None = None
    first_closing: tuple[int, str, str] | None = None
    closing: tuple[int, str, str] | None = None
    seen = 0
    for index, raw in enumerate(lines):
        if raw == _PAGE_BREAK:
            continue
        if len(raw) > _MAX_LINE:
            seen += 1
            continue
        text_line = _clean(raw)
        if not text_line or text_line.startswith("<!--"):
            continue
        seen += 1
        rest = _closing(text_line)
        if rest is not None:
            if salutation_at is not None:
                closing = (index, rest, raw.strip())
                break
            if first_closing is None:
                first_closing = (index, rest, raw.strip())
            continue
        if salutation_at is not None:
            continue
        found, name = _salutation(text_line)
        if found:
            salutation_at = index
            if name:
                addressee = Party(name=name, evidence=_LETTER, cue=raw.strip())
            continue
        dated = _dated(raw, text_line, not_after)
        if dated is not None:
            moment, qualified = dated
            date_above = moment
            if qualified and first_qualified is None:
                first_qualified = moment
            if not qualified and first_bare is None and seen <= HEAD_LINES:
                first_bare = moment
    if salutation_at is None:
        moment = first_qualified or first_bare
        closing = first_closing
    else:
        moment = date_above
    author = signed_by = None
    if closing is not None:
        at, rest, cue = closing
        author, signed_by = _signed(_window(lines, at, rest, cue))
    return LetterCues(
        addressee=addressee, author=author, signed_by=signed_by, date=moment
    )


# --------------------------------------------------------------------------
# The envelope
# --------------------------------------------------------------------------


def _named(named: Sequence[NamedInText], role: str) -> list[Party]:
    parties: list[Party] = []
    seen: set[tuple[str, str]] = set()
    for person in named or ():
        if str(getattr(person, "role", "") or "").strip().casefold() != role:
            continue
        name = " ".join(str(getattr(person, "name", "") or "").split())
        address = str(getattr(person, "address", "") or "").strip()
        if not name and not address:
            continue
        key = (name.casefold(), address.casefold())
        if key in seen:
            continue
        seen.add(key)
        quote = str(getattr(person, "quote", "") or "")
        parties.append(Party(name=name, address=address, evidence=_NAMED, cue=quote))
    return parties


def _settle(stated: Party | None, named: list[Party]) -> tuple[tuple[Party, ...], bool]:
    """A field's parties from a letter cue and the named people, and whether the two disagree."""
    if stated is None:
        return tuple(named), False
    for index, party in enumerate(named):
        if _agree(stated.name, party.name):
            merged = Party(
                name=_fuller(party.name, stated.name),
                address=party.address,
                evidence=_LETTER,
                cue=stated.cue,
            )
            return (merged, *named[:index], *named[index + 1 :]), False
    if not named:
        return (stated,), False
    return (stated, *named), True


def _sent_on(moment: Moment | None) -> date | None:
    """The day a mail was sent, on its own clock: no letter it carried was written later."""
    if moment is None:
        return None
    try:
        return date.fromisoformat(str(moment.stamp)[:10])
    except ValueError:
        return None


def named_envelope(
    *,
    named: Sequence[NamedInText] = (),
    passed_on_by: Party | None = None,
    passed_on_at: Moment | None = None,
) -> Envelope:
    """The envelope of a recording no chat line carried: only whom the model named in it.

    A transcript is speech, so no letter cue is read: "Hallo Anna, ..." is
    not a salutation. Senders are its authors and recipients its addressees,
    each with its verified quote as the cue; with none named, both are
    unknown. ``passed_on_by``/``passed_on_at`` are as for `document_envelope`.
    """
    return Envelope(
        authors=tuple(_named(named, "sender")),
        addressees=tuple(_named(named, "recipient")),
        passed_on_by=passed_on_by,
        passed_on_at=passed_on_at,
    )


def document_envelope(
    text: str,
    *,
    named: Sequence[NamedInText] = (),
    passed_on_by: Party | None = None,
    passed_on_at: Moment | None = None,
) -> Envelope:
    """The envelope of a whole document: an attachment, or a file imported on its own.

    ``named`` is who the model named in this document with a verified quote;
    the caller filters provenance, verification and file. Senders and
    recipients are joined with the letter's closing and salutation:

    - they **agree** when one's words are a subset of the other's, honorifics
      and titles dropped. The field is then one party: the named participant's
      name and address (the letter's name when it says more), cited by the
      letter's line;
    - they **disagree** otherwise: both are kept, the letter's first, and the
      field is named in ``disputed``;
    - with only one of them, that one stands. Several named senders are not a
      disagreement - an organisation and its signer can both be named.

    A named sender who is the signer of an "i.A." letter is its ``signed_by``,
    not an author. ``mentioned`` people are not read here: they are whom the
    document is about. ``passed_on_by``/``passed_on_at`` are the sender and
    ``Date`` of the mail the document was attached to, None for an imported
    file; the day it was passed on also settles a date line that reads two ways.
    """
    cues = letter_cues(text, not_after=_sent_on(passed_on_at))
    senders = _named(named, "sender")
    if cues.signed_by is not None:
        senders = [
            party for party in senders if not _agree(party.name, cues.signed_by.name)
        ]
    authors, author_disputed = _settle(cues.author, senders)
    addressees, addressees_disputed = _settle(
        cues.addressee, _named(named, "recipient")
    )
    disputed = {
        field
        for field, flag in (
            ("author", author_disputed),
            ("addressees", addressees_disputed),
        )
        if flag
    }
    return Envelope(
        authors=authors,
        addressees=addressees,
        passed_on_by=passed_on_by,
        passed_on_at=passed_on_at,
        signed_by=cues.signed_by,
        said_at=cues.date,
        public=False,
        disputed=frozenset(disputed),
    )
