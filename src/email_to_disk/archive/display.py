"""How a path is printed: relative to the archive, whichever command prints it.

Commands used to name a file four ways - absolute, archive-relative,
``<unit>/<file>``, or the bare filename - so the same attachment read
differently from one line to the next, and an absolute path put the owner's
home directory into every pasted log. One rule now: a path inside the archive
is shown relative to its root (``--archive-dir``), with ``/``, never cut short.

This is for what a person reads. A record that outlives the run is written by
``ArchiveStorage.relative_to_root``, whose fallback differs on purpose: a record
must never hold an absolute path, while a line on screen should still say
where an outside file is.
"""

from __future__ import annotations

import os
from pathlib import Path
import traceback


def shown_path(path: str | Path, archive_root: str | Path) -> str:
    """``path`` relative to ``archive_root``, or exactly as given when outside it.

    Tried without resolving first, so a broken symlink in a unit is named as
    the entry sitting there rather than its missing target; then resolved, so
    an archive reached through a symlinked directory still matches. The root
    itself is shown as ``.``. A path outside the archive - an import source, a
    config file, a temporary file - is returned unchanged.
    """
    given = Path(path).expanduser()
    root = Path(archive_root).expanduser()
    roots = (Path(os.path.abspath(root)), root.resolve())
    paths = (Path(os.path.abspath(given)), given.resolve())
    for candidate in paths:
        for base in roots:
            try:
                return candidate.relative_to(base).as_posix()
            except ValueError:
                continue
    return str(path)


def fault_reason(error: Exception) -> str:
    """Why one item failed, in a form that quotes neither the archive nor a path.

    The system's own words for an error of a file, else the type of the error
    and the place in the code: its message can hold text of a mail.
    """
    if isinstance(error, OSError) and error.strerror:
        return error.strerror
    frames = traceback.extract_tb(error.__traceback__)
    where = (
        f" at {Path(frames[-1].filename).name}:{frames[-1].lineno}" if frames else ""
    )
    return f"{type(error).__name__}{where}"


def copy_fault(error: OSError) -> str:
    """``fault_reason``, and the bare name of the source file the system named.

    The person who reads it has to look for that file in what they import.
    """
    reason = fault_reason(error)
    return f"{reason} ({Path(error.filename).name})" if error.filename else reason
