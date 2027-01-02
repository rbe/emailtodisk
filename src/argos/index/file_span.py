"""A part of a file that a response reads while it sends it."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

CHUNK_BYTES = 1 << 20


@dataclass(frozen=True)
class FileSpan:
    """``length`` bytes of ``path`` from ``start``. ``len`` is the Content-Length."""

    path: Path
    start: int
    length: int

    def __len__(self) -> int:
        return self.length

    def read(self, handle: BinaryIO) -> Iterator[bytes]:
        """The chunks of the span from the open file; fewer bytes if it shrank."""
        handle.seek(self.start)
        left = self.length
        while left > 0:
            chunk = handle.read(min(CHUNK_BYTES, left))
            if not chunk:
                return
            left -= len(chunk)
            yield chunk

    def __bytes__(self) -> bytes:
        with self.path.open("rb") as handle:
            return b"".join(self.read(handle))
