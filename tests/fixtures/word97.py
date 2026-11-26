"""Hand-assembled Word ``.doc`` files, for the cases a real writer will not produce on demand.

`tests/fixtures/files/letter.doc` is a real Word 97 file, written by LibreOffice,
and anchors the reader against a producer that is not this code. It is also
one piece of UTF-16 text with no damage, so everything else is built here, byte
by byte, the way `tests/fixtures/documents.py` assembles its PDFs: compressed
(8-bit) pieces, pieces stored out of reading order as fast save leaves them,
the password flag, Word 6.0/95 headers with their font tables, and broken
containers.

Every stream is padded to the 4096 bytes past which a compound file keeps it in
regular sectors, so no mini stream is written. The real fixture covers the mini
stream.
"""

from __future__ import annotations

import struct

SECTOR = 512
SIGNATURE = bytes.fromhex("D0CF11E0A1B11AE1")
FREE, END_OF_CHAIN, FAT_SECTOR = 0xFFFFFFFF, 0xFFFFFFFE, 0xFFFFFFFD
NO_STREAM = 0xFFFFFFFF

WORD97_IDENT = 0xA5EC
WORD6_IDENT = 0xA5DC
TEXT_AT = 0x400
WORD6_TEXT_AT = 0x300


def compound_file(streams: dict[str, bytes]) -> bytes:
    """A version 3 compound file holding ``streams`` directly under its root."""
    names = list(streams)
    blobs = [streams[name].ljust(4096, b"\0") for name in names]
    sectors = [-(-len(blob) // SECTOR) for blob in blobs]
    directory_sectors = -(-(1 + len(names)) * 128 // SECTOR)
    data_sectors = directory_sectors + sum(sectors)
    fat_sectors = 1
    while data_sectors + fat_sectors > fat_sectors * (SECTOR // 4):
        fat_sectors += 1

    fat: list[int] = []
    starts: list[int] = []

    def chain(start: int, count: int) -> None:
        fat.extend(start + i + 1 for i in range(count - 1))
        fat.append(END_OF_CHAIN)

    chain(0, directory_sectors)
    position = directory_sectors
    for count in sectors:
        starts.append(position)
        chain(position, count)
        position += count
    fat_start = position
    fat.extend([FAT_SECTOR] * fat_sectors)
    fat.extend([FREE] * (fat_sectors * SECTOR // 4 - len(fat)))

    entries = [
        _entry("Root Entry", 5, END_OF_CHAIN, 0, child=1 if names else NO_STREAM)
    ]
    for index, (name, blob) in enumerate(zip(names, blobs), start=1):
        right = index + 1 if index < len(names) else NO_STREAM
        entries.append(_entry(name, 2, starts[index - 1], len(blob), right=right))
    while len(entries) * 128 < directory_sectors * SECTOR:
        entries.append(_entry("", 0, 0, 0))

    header = bytearray(SECTOR)
    header[:8] = SIGNATURE
    struct.pack_into("<HHHHH", header, 0x18, 0x3E, 3, 0xFFFE, 9, 6)
    struct.pack_into("<II", header, 0x2C, fat_sectors, 0)
    struct.pack_into("<I", header, 0x38, 4096)
    struct.pack_into("<IIII", header, 0x3C, END_OF_CHAIN, 0, END_OF_CHAIN, 0)
    locations = [fat_start + i for i in range(fat_sectors)] + [FREE] * (
        109 - fat_sectors
    )
    struct.pack_into("<109I", header, 0x4C, *locations)

    body = b"".join(entries)
    body += b"".join(
        blob.ljust(count * SECTOR, b"\0") for blob, count in zip(blobs, sectors)
    )
    body += struct.pack(f"<{len(fat)}I", *fat)
    return bytes(header) + body


def _entry(
    name: str, kind: int, start: int, size: int, *, right=NO_STREAM, child=NO_STREAM
) -> bytes:
    entry = bytearray(128)
    if name:
        raw = name.encode("utf-16-le") + b"\0\0"
        entry[: len(raw)] = raw
        struct.pack_into("<H", entry, 0x40, len(raw))
    entry[0x42] = kind
    struct.pack_into("<III", entry, 0x44, NO_STREAM, right, child)
    struct.pack_into("<IQ", entry, 0x74, start, size)
    return bytes(entry)


def word97(
    pieces: list[tuple[str, bool]],
    *,
    stored_order: list[int] | None = None,
    nfib: int = 0x00C1,
    encrypted: bool = False,
    table_name: str = "1Table",
) -> bytes:
    """A Word 97 ``.doc`` whose body reads as ``pieces``: ``(text, compressed)``.

    ``stored_order`` places the pieces' bytes in the stream in another order
    than they are read, as fast save does. Compressed text is Windows-1252.
    """
    encoded = [
        (text.encode("cp1252"), True)
        if compressed
        else (text.encode("utf-16-le"), False)
        for text, compressed in pieces
    ]
    lengths = [len(raw) if compressed else len(raw) // 2 for raw, compressed in encoded]
    offsets: dict[int, int] = {}
    stream_text = b""
    for index in stored_order or range(len(pieces)):
        offsets[index] = TEXT_AT + len(stream_text)
        stream_text += encoded[index][0]

    cps = [0]
    for length in lengths:
        cps.append(cps[-1] + length)
    descriptors = b"".join(
        struct.pack(
            "<HIH",
            0,
            (offsets[i] * 2) | 0x40000000 if compressed else offsets[i],
            0,
        )
        for i, (_, compressed) in enumerate(encoded)
    )
    plc = struct.pack(f"<{len(cps)}I", *cps) + descriptors
    clx = b"\x02" + struct.pack("<I", len(plc)) + plc

    flags = 0x0200 if table_name == "1Table" else 0
    flags |= 0x0004 if len(pieces) > 1 else 0
    flags |= 0x0100 if encrypted else 0
    fib = bytearray(TEXT_AT)
    struct.pack_into("<HH", fib, 0, WORD97_IDENT, nfib)
    struct.pack_into("<H", fib, 0x0A, flags)
    struct.pack_into("<H", fib, 32, 14)  # csw
    struct.pack_into("<H", fib, 62, 22)  # cslw
    struct.pack_into("<I", fib, 64 + 4 * 3, cps[-1])  # ccpText
    struct.pack_into("<H", fib, 152, 93)  # cbRgFcLcb
    struct.pack_into("<II", fib, 154 + 8 * 33, 0, len(clx))  # fcClx, lcbClx
    return compound_file({"WordDocument": bytes(fib) + stream_text, table_name: clx})


def word6(
    text: bytes,
    *,
    fonts: tuple[tuple[str, int], ...] = (
        ("Times New Roman", 0),
        ("Symbol", 2),
        ("Arial", 0),
    ),
    pieces: list[tuple[int, int]] | None = None,
    extended_characters: bool = False,
) -> bytes:
    """A Word 6.0/95 ``.doc``: ``text`` in its own 8-bit code page, from ``fcMin``.

    ``pieces`` makes it fast-saved: ``(start, length)`` slices of ``text``, in
    reading order, read through a piece table in the ``WordDocument`` stream.
    ``extended_characters`` sets the flag an East Asian Word 95 file carries.
    """
    table = b""
    for name, charset in fonts:
        record = bytes([0, 0, 0x90, 0x01, charset, 0]) + name.encode("latin-1") + b"\0"
        table += bytes([len(record) - 1]) + record[1:]
    font_table = struct.pack("<H", len(table) + 2) + table

    stream = bytearray(WORD6_TEXT_AT) + text
    fonts_at = len(stream)
    stream += font_table
    flags = 0x1000 if extended_characters else 0
    if pieces is not None:
        flags |= 0x0004
        cps = [0]
        for _, length in pieces:
            cps.append(cps[-1] + length)
        descriptors = b"".join(
            struct.pack("<HIH", 0, WORD6_TEXT_AT + start, 0) for start, _ in pieces
        )
        plc = struct.pack(f"<{len(cps)}I", *cps) + descriptors
        clx = b"\x02" + struct.pack("<I", len(plc)) + plc
        clx_at = len(stream)
        stream += clx
        struct.pack_into("<II", stream, 0x58 + 8 * 33, clx_at, len(clx))
        length = cps[-1]
    else:
        length = len(text)
    struct.pack_into("<HH", stream, 0, WORD6_IDENT, 0x0065)
    struct.pack_into("<H", stream, 0x0A, flags)
    struct.pack_into("<II", stream, 0x18, WORD6_TEXT_AT, WORD6_TEXT_AT + len(text))
    struct.pack_into("<I", stream, 0x34, length)
    struct.pack_into("<II", stream, 0x58 + 8 * 15, fonts_at, len(font_table))
    return compound_file({"WordDocument": bytes(stream)})
