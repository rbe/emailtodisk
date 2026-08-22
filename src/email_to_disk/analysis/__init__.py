"""The analysis stage: typed record extraction, verification, and rendering.

The model emits typed records (``schema.py``), they are checked against the
source text they claim to quote (``verify.py``), stored as a versioned
artifact (``store.py``), and turned into Markdown by pure functions
(``render.py``). ``analyzers/`` holds the interchangeable extraction
strategies; ``pipeline.py`` drives a whole mailbox.

``pipeline`` is deliberately *not* imported here: it pulls in the LLM
provider layer and ``storage`` (which imports this package's schema lazily),
so keeping this module to the data-level pieces keeps the import graph acyclic
and makes ``render``/``store`` usable without touching the provider stack.
"""

from email_to_disk.analysis.shards import write_timeline
from email_to_disk.analysis.render import (
    render_email_summary,
    render_master_timeline,
)
from email_to_disk.analysis.schema import (
    SCHEMA_VERSION,
    ActionItem,
    DatePrecision,
    EmailAnalysis,
    Event,
    EventKind,
    Participant,
    ParticipantRole,
    SourceRef,
    VerificationSummary,
)
from email_to_disk.analysis.extraction_schema import (
    ANALYSIS_JSON_SCHEMA,
    EXTRACTION_JSON_SCHEMA,
    validate_against_schema,
)
from email_to_disk.analysis.serde import (
    analysis_from_dict,
    analysis_to_dict,
)
from email_to_disk.analysis.store import (
    ANALYSIS_FILENAME,
    MIGRATIONS,
    AnalysisReadError,
    AnalysisStoreError,
    FutureSchemaVersionError,
)
from email_to_disk.analysis.verify import (
    normalise_whitespace,
    quote_occurs,
    summary_line,
    verify_analysis,
)

__all__ = [
    "ANALYSIS_FILENAME",
    "ANALYSIS_JSON_SCHEMA",
    "EXTRACTION_JSON_SCHEMA",
    "MIGRATIONS",
    "SCHEMA_VERSION",
    "ActionItem",
    "AnalysisReadError",
    "AnalysisStoreError",
    "DatePrecision",
    "EmailAnalysis",
    "Event",
    "EventKind",
    "FutureSchemaVersionError",
    "Participant",
    "ParticipantRole",
    "SourceRef",
    "VerificationSummary",
    "analysis_from_dict",
    "analysis_to_dict",
    "normalise_whitespace",
    "quote_occurs",
    "summary_line",
    "render_email_summary",
    "render_master_timeline",
    "write_timeline",
    "validate_against_schema",
    "verify_analysis",
]
