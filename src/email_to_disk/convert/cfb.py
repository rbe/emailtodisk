"""Read the streams of a Compound File Binary container, with the stdlib only.

A Word 97-2003 ``.doc`` is not a document format on its own: it is a small FAT
file system ([MS-CFB]) holding named streams - ``WordDocument``, ``1Table``,
``Data`` - and the text lives inside those. Reading the container is about a
hundred lines of ``struct``, so it costs no package (``olefile`` would be the
one to add) and nothing that could reach the network, the bar
[feature 32](../../../docs/features/32-opendocument-extraction.md) set when
OpenDocument was read the same way.

**Only the root's own streams are named.** An embedded object - a spreadsheet
pasted into a letter, another ``.doc`` attached inside it - is a storage with
its own ``WordDocument`` stream further down. Scanning every directory entry
for the name would read whichever came first, so the root's children are found
by walking its sibling tree, the way the format defines membership.

**Every chain is bounded.** Sector numbers come from the file, so a damaged or
hostile one can point a chain back at itself. A visited set and the file's own
sector count end every walk, and anything that does not add up raises
``CompoundFileError`` with what was wrong, which the converter reports as a
failed conversion rather than a hang or a traceback.

**Names compare without case**, as the format says: a file whose streams are
called ``worddocument`` and ``1table`` opens in Word, so it opens here.
"""

from __future__ import annotations

import struct

SIGNATURE = bytes.fromhex("D0CF11E0A1B11AE1")

_FREE = 0xFFFFFFFF
_END_OF_CHAIN = 0xFFFFFFFE
_NO_STREAM = 0xFFFFFFFF
_HEADER_DIFAT_ENTRIES = 109
_ENTRY_SIZE = 128
_TYPE_STREAM = 2
_TYPE_ROOT = 5


class CompoundFileError(ValueError):
    """The bytes are not a readable compound file; the message says why."""


def is_compound_file(data: bytes) -> bool:
    return data[:8] == SIGNATURE


class CompoundFile:
    """The root-level streams of one compound file, read on request."""

    def __init__(self, data: bytes) -> None:
        if len(data) < 512 or not is_compound_file(data):
            raise CompoundFileError("not a compound file (no OLE2 signature)")
        self._data = data
        major = _u16(data, 0x1A)
        self._sector_size = 1 << _u16(data, 0x1E)
        self._mini_sector_size = 1 << _u16(data, 0x20)
        if self._sector_size not in (512, 4096) or self._mini_sector_size != 64:
            raise CompoundFileError("unsupported sector size")
        self._mini_cutoff = _u32(data, 0x38)
        # Rounded up: some writers leave the last sector short instead of
        # padding it, and the bytes that are there still belong to it.
        self._sector_count = max(
            0, -(-(len(data) - self._sector_size) // self._sector_size)
        )

        self._fat = self._read_fat(fat_sectors=_u32(data, 0x2C))
        directory = self._chain_bytes(_u32(data, 0x30), self._fat)
        self._entries = [
            _parse_entry(directory, offset, version_3=(major == 3))
            for offset in range(0, len(directory) - _ENTRY_SIZE + 1, _ENTRY_SIZE)
        ]
        if not self._entries or self._entries[0]["type"] != _TYPE_ROOT:
            raise CompoundFileError("no root entry")
        root = self._entries[0]
        self._mini_fat = self._table(self._chain(_u32(data, 0x3C), self._fat))
        self._mini_stream = (
            self._chain_bytes(root["start"], self._fat)[: root["size"]]
            if root["size"]
            else b""
        )
        self._streams = self._root_streams(root["child"])

    def names(self) -> tuple[str, ...]:
        return tuple(sorted(entry["name"] for entry in self._streams.values()))

    def stream(self, name: str) -> bytes | None:
        """The named stream directly under the root, or None when there is none."""
        entry = self._streams.get(name.casefold())
        if entry is None:
            return None
        size = entry["size"]
        if size < self._mini_cutoff:
            chain = self._chain(entry["start"], self._mini_fat)
            data = b"".join(
                self._mini_stream[
                    n * self._mini_sector_size : (n + 1) * self._mini_sector_size
                ]
                for n in chain
            )
        else:
            data = self._chain_bytes(entry["start"], self._fat)
        if len(data) < size:
            raise CompoundFileError(f"stream {name!r} is truncated")
        return data[:size]

    # ── internals ────────────────────────────────────────────────────────

    def _sector(self, number: int) -> bytes:
        start = (number + 1) * self._sector_size
        if number >= self._sector_count:
            raise CompoundFileError(f"sector {number} lies past the end of the file")
        return self._data[start : start + self._sector_size].ljust(
            self._sector_size, b"\0"
        )

    def _read_fat(self, fat_sectors: int) -> list[int]:
        locations = [
            n
            for n in struct.unpack_from(f"<{_HEADER_DIFAT_ENTRIES}I", self._data, 0x4C)
            if n not in (_FREE, _END_OF_CHAIN)
        ]
        per_sector = self._sector_size // 4
        next_difat, seen = _u32(self._data, 0x44), set()
        while next_difat not in (_FREE, _END_OF_CHAIN) and len(locations) < fat_sectors:
            if next_difat in seen:
                raise CompoundFileError("the sector allocation list loops")
            seen.add(next_difat)
            block = struct.unpack(f"<{per_sector}I", self._sector(next_difat))
            locations.extend(n for n in block[:-1] if n not in (_FREE, _END_OF_CHAIN))
            next_difat = block[-1]
        fat: list[int] = []
        for number in locations[:fat_sectors]:
            fat.extend(struct.unpack(f"<{per_sector}I", self._sector(number)))
        return fat

    def _table(self, sectors: list[int]) -> list[int]:
        per_sector = self._sector_size // 4
        table: list[int] = []
        for number in sectors:
            table.extend(struct.unpack(f"<{per_sector}I", self._sector(number)))
        return table

    def _chain(self, start: int, table: list[int]) -> list[int]:
        chain: list[int] = []
        seen: set[int] = set()
        current = start
        while current not in (_FREE, _END_OF_CHAIN):
            if current in seen or current >= len(table):
                raise CompoundFileError(
                    "a sector chain loops or points outside the file"
                )
            seen.add(current)
            chain.append(current)
            current = table[current]
        return chain

    def _chain_bytes(self, start: int, table: list[int]) -> bytes:
        return b"".join(self._sector(n) for n in self._chain(start, table))

    def _root_streams(self, first_child: int) -> dict[str, dict]:
        streams: dict[str, dict] = {}
        pending, seen = [first_child], set()
        while pending:
            index = pending.pop()
            if index == _NO_STREAM or index in seen or index >= len(self._entries):
                continue
            seen.add(index)
            entry = self._entries[index]
            pending.extend((entry["left"], entry["right"]))
            if entry["type"] == _TYPE_STREAM:
                streams.setdefault(entry["name"].casefold(), entry)
        return streams


def _parse_entry(directory: bytes, offset: int, *, version_3: bool) -> dict:
    name_length = min(_u16(directory, offset + 0x40), 64)
    raw_name = directory[offset : offset + max(name_length - 2, 0)]
    size = struct.unpack_from("<Q", directory, offset + 0x78)[0]
    if version_3:
        # Version 3 files only define the low half; writers leave junk above it.
        size &= 0xFFFFFFFF
    return {
        "name": raw_name.decode("utf-16-le", errors="replace"),
        "type": directory[offset + 0x42],
        "left": _u32(directory, offset + 0x44),
        "right": _u32(directory, offset + 0x48),
        "child": _u32(directory, offset + 0x4C),
        "start": _u32(directory, offset + 0x74),
        "size": size,
    }


def _u16(data: bytes, offset: int) -> int:
    return struct.unpack_from("<H", data, offset)[0]


def _u32(data: bytes, offset: int) -> int:
    return struct.unpack_from("<I", data, offset)[0]
