"""Month names of every language, the one table every date reader uses.

``analysis.quote_dates`` reads the dates a quote states, and
``archive.quoted_history`` reads the date of a quoted header. A new month
spelling goes into the language file (``archive/languages/*.toml``, table
``month_names``) once and both read it.
"""

from __future__ import annotations

from collections.abc import Mapping

from email_to_disk.archive.language_words import mapping

#: Every month name read, casefolded, to its number. Add a language by adding its file.
MONTH_NAMES: Mapping[str, int] = mapping("month_names", "months")
