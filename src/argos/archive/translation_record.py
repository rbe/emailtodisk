"""The record a translation carries of itself: which stage wrote it, from what.

The translator marks every file it writes with a short front-matter block, so
that a later run knows the file is output rather than input *by record*. The
block lived beside the translator, which left it readable only by the stage
that wrote it: the loader that decides what the model reads, the index and the
report all sat below ``analysis/`` and recognised a translation by its name
and the configured languages alone. A translation into a language no longer
configured then read as an input, the model extracted from its own
translation, and those quotes "verified" against it (review
RV3).

So the record is defined here, in ``archive/``, where every reader can reach
it, and the translator imports it. Only a positive, recognised record counts:
a file with no block, a malformed one, or a block another tool wrote is not a
translation by record, and the name rules in ``units.is_generated_markdown``
decide it as they always did.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

#: Written into every translation's front matter and matched on read. Any other
#: value (or none) means the file was not produced by the translate stage.
GENERATOR = "argos.translate"

#: What translate wrote until 0.17.0, under the former name of this program. An
#: archive still holds it, and without it a translation would look like a source.
FORMER_GENERATOR = "email-to-disk.translate"

FRONT_MATTER_FENCE = "---"
#: A byte-order mark before the opening fence is invisible in an editor but makes
#: a startswith test fail, and a translation whose provenance block cannot be
#: read is a translation the next run reads back in as a source.
UTF8_BOM = "﻿"
#: A front-matter block is a handful of short lines; reading more than this to
#: decide whether a file is our own output would mean reading every candidate
#: document in the mailbox in full.
FRONT_MATTER_SCAN_BYTES = 4096


@dataclass(frozen=True)
class Provenance:
    """What a translation records about itself at write time."""

    source_file: str
    source_language: str
    target_language: str
    generated_at: str = ""
    generated_by: str = GENERATOR
    #: Where the model that translated it ran, stamped by ``create_provider`` as
    #: on every ``analysis.json``: ``translate --remote`` sends the whole
    #: document to a hosted model (bug 94).
    #: ``None`` is unrecorded (a translation written before these lines), never
    #: local. Written only when known, so an older reader sees no new line.
    inference_provider: str = ""
    inference_host: str = ""
    inference_local: bool | None = None


_LOCALITY = {"true": True, "false": False}


def format_front_matter(provenance: Provenance) -> str:
    """Render ``provenance`` as a fenced ``key: value`` block, trailing newline included.

    Deliberately not YAML-the-library: this is a few flat string fields, and the
    project takes no parser dependency for them. Values are single-line by
    construction (a filename, two language names, a provider name and its URL),
    and ``parse_front_matter`` splits on the first colon only, so a colon inside
    a filename or the host's ``https://`` round-trips.
    """
    lines = [
        FRONT_MATTER_FENCE,
        f"generated_by: {provenance.generated_by}",
        f"source_file: {provenance.source_file}",
        f"source_language: {provenance.source_language}",
        f"target_language: {provenance.target_language}",
        f"generated_at: {provenance.generated_at}",
    ]
    if provenance.inference_provider:
        lines.append(f"inference_provider: {provenance.inference_provider}")
    if provenance.inference_host:
        lines.append(f"inference_host: {provenance.inference_host}")
    if provenance.inference_local is not None:
        lines.append(f"inference_local: {str(provenance.inference_local).lower()}")
    lines += [FRONT_MATTER_FENCE, ""]
    return "\n".join(lines) + "\n"


def parse_front_matter(text: str) -> Provenance | None:
    """Read *our* provenance block from the head of ``text``, or None.

    None means "not a file the translate stage wrote", which covers a document
    with no front matter, a malformed block, and a block written by something
    else - all three are treated identically on purpose: only a positive,
    recognised record counts as proof of authorship.

    A leading UTF-8 BOM is stripped first. The translator does not write one,
    but an editor or another tool that rewrites a translation may add one, and
    the consequence of not reading past it is not a cosmetic misparse: the file
    stops being recognised as our output and the next run reads it as input.
    """
    text = text.removeprefix(UTF8_BOM)
    if not text.startswith(FRONT_MATTER_FENCE):
        return None

    lines = text.splitlines()
    if not lines or lines[0].strip() != FRONT_MATTER_FENCE:
        return None

    fields: dict[str, str] = {}
    for line in lines[1:]:
        if line.strip() == FRONT_MATTER_FENCE:
            break
        key, separator, value = line.partition(":")
        if not separator:
            return None
        fields[key.strip()] = value.strip()
    else:
        return None  # unterminated block

    if fields.get("generated_by") not in (GENERATOR, FORMER_GENERATOR):
        return None
    return Provenance(
        source_file=fields.get("source_file", ""),
        source_language=fields.get("source_language", ""),
        target_language=fields.get("target_language", ""),
        generated_at=fields.get("generated_at", ""),
        generated_by=GENERATOR,
        inference_provider=fields.get("inference_provider", ""),
        inference_host=fields.get("inference_host", ""),
        inference_local=_LOCALITY.get(fields.get("inference_local", "").lower()),
    )


def read_provenance(path: Path) -> Provenance | None:
    """``parse_front_matter`` applied to the head of a file on disk."""
    try:
        with Path(path).open("r", encoding="utf-8", errors="ignore") as handle:
            head = handle.read(FRONT_MATTER_SCAN_BYTES)
    except OSError:
        return None
    return parse_front_matter(head)
