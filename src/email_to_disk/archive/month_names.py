"""Month names in German and English, the one table every date reader uses.

``analysis.quote_dates`` reads the dates a quote states, and
``archive.quoted_history`` reads the date of a quoted header. A new month
spelling goes here once and both read it.
"""

from __future__ import annotations

from collections.abc import Mapping

GERMAN_MONTHS: Mapping[str, int] = {
    "januar": 1,
    "jänner": 1,
    "jaenner": 1,
    "jän": 1,
    "jan": 1,
    "februar": 2,
    "feber": 2,
    "feb": 2,
    "märz": 3,
    "maerz": 3,
    "mär": 3,
    "mrz": 3,
    "april": 4,
    "apr": 4,
    "mai": 5,
    "juni": 6,
    "jun": 6,
    "juli": 7,
    "jul": 7,
    "august": 8,
    "aug": 8,
    "september": 9,
    "sept": 9,
    "sep": 9,
    "oktober": 10,
    "okt": 10,
    "november": 11,
    "nov": 11,
    "dezember": 12,
    "dez": 12,
}

ENGLISH_MONTHS: Mapping[str, int] = {
    "january": 1,
    "jan": 1,
    "february": 2,
    "feb": 2,
    "march": 3,
    "mar": 3,
    "april": 4,
    "apr": 4,
    "may": 5,
    "june": 6,
    "jun": 6,
    "july": 7,
    "jul": 7,
    "august": 8,
    "aug": 8,
    "september": 9,
    "sept": 9,
    "sep": 9,
    "october": 10,
    "oct": 10,
    "november": 11,
    "nov": 11,
    "december": 12,
    "dec": 12,
}

#: Every month name read, casefolded. Add a language by adding its dict here.
MONTH_NAMES: Mapping[str, int] = {**GERMAN_MONTHS, **ENGLISH_MONTHS}
