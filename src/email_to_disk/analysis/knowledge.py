"""Knowledge units: searchable text, no obligation-shaped extraction.

A handbook is not a conversation. ``summarize`` still writes ``analysis.json``
so later stages have a record, but it does not call the model and it does not
invent action items or events. Convert still runs; the gist is a bounded copy
of the converted text, which is what ``index`` already puts in FTS.

[Feature 37](../../../docs/features/37-a-page-is-not-a-conversation.md).
"""

from __future__ import annotations

import re
from pathlib import Path

from email_to_disk.analysis.schema import SCHEMA_VERSION, EmailAnalysis
from email_to_disk.archive import timestamps
from email_to_disk.archive.storage import AnalysisUnit, ArchiveStorage
from email_to_disk.archive.units import REGISTER_KNOWLEDGE, unit_register

STRATEGY_KNOWLEDGE = "knowledge"
GIST_LIMIT = 1500


def is_knowledge_unit(unit_dir: Path, archive_root: Path | str | None = None) -> bool:
    metadata = ArchiveStorage.load_unit_metadata(unit_dir, archive_root=archive_root)
    return unit_register(metadata) == REGISTER_KNOWLEDGE


def knowledge_gist(ctx: AnalysisUnit) -> str:
    """A bounded copy of the converted text, not a model summary."""
    parts: list[str] = []
    if ctx.body_text.strip():
        parts.append(ctx.body_text.strip())
    for name in sorted(ctx.documents):
        text = (ctx.documents[name] or "").strip()
        if text:
            parts.append(text)
    blob = re.sub(r"[ \t]+", " ", "\n\n".join(parts))
    if len(blob) <= GIST_LIMIT:
        return blob
    return blob[: GIST_LIMIT - 1].rstrip() + "…"


def knowledge_analysis(ctx: AnalysisUnit) -> EmailAnalysis:
    """An analysis.json that records the text and names no obligations."""
    return EmailAnalysis(
        schema_version=SCHEMA_VERSION,
        message_uid=ctx.uid,
        sent_at=ctx.sent_at,
        subject=ctx.subject,
        language="",
        participants=(),
        gist=knowledge_gist(ctx),
        events=(),
        action_items=(),
        model="",
        generated_at=timestamps.now(),
        strategy=STRATEGY_KNOWLEDGE,
        prompt_hash="",
        inference_provider="none",
        inference_host="",
        inference_local=True,
        folder=ctx.unit_name,
    )
