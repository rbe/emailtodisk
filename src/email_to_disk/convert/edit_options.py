"""The two edit options of ``corpus convert``, without the converters.

``cli_options`` builds every parser at start. Importing ``convert.driver`` for
these two options would load every converter and its libraries (MarkItDown,
Tesseract, pdf2image) for every command, ``query`` included.
"""

from __future__ import annotations

import argparse

#: What ``--discard-edits`` and ``--mark-edited`` say on ``corpus convert``.
DISCARD_EDITS_HELP = (
    "Replace hand-edited sidecars with a fresh extraction. Each edited file is "
    "first moved to a hidden .<name>.edited-<YYYYMMDD-HHMMSS> beside it, and put "
    "back if the extraction fails. Without --force only the edited sidecars are "
    "re-extracted; with --force, everything is. Without this flag a sidecar whose "
    "bytes no longer match what convert wrote is kept, even by --force"
)
MARK_EDITED_HELP = (
    "Record that you corrected this sidecar by hand, for a file edited before "
    "convert recorded digests. PATH is absolute, inside the archive (relative to "
    "--archive-dir), or relative to the current directory, tried in that order. "
    "Repeatable. Converts nothing, and is refused with any option that would. "
    "There is no unmark: --discard-edits is the way back"
)


def add_edit_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--discard-edits",
        dest="discard_edits",
        action="store_true",
        default=False,
        help=DISCARD_EDITS_HELP,
    )
    parser.add_argument(
        "--mark-edited",
        dest="mark_edited",
        action="append",
        default=None,
        metavar="PATH",
        help=MARK_EDITED_HELP,
    )
