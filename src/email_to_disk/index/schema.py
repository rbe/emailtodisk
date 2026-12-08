"""The derived query index: its tables, and the rules they encode.

Nothing here is authoritative. Every row is reconstructed from the archive on
disk - `unit_metadata.json`, `.sidecars.json`, `analysis.json`,
`annotations.json` and the stored `email.eml` - so the database can be deleted
at any time and rebuilt by `corpus index`. That is the property
feature 14
makes a hard requirement, and building the read index *before* the state store
is what keeps it true: a schema mistake here costs a rebuild in seconds, not a
re-run of local inference over the corpus.

Three decisions are worth reading before the DDL:

**A unit records where it came from.** `source_kind` plus `source_id` - the
account for mail, the import root for a directory or a chat, the URL for
`import-url`. Both were already
being written by the acquisition stages (`mail_exporter.write_export_metadata`
records `account`, both importers record `source_path`, `import-url` records
`source_url`), so an archive already
on disk indexes with its sources separable and needs no re-export. That is what
makes "show me only this source" a WHERE clause rather than a directory move.

**A unit records what it is for.** `register` is correspondence or knowledge,
not a fourth `UnitKind`. Missing on disk is correspondence.

**A missing join is a finding, not an error.** `events.document_id` is nullable
and null means the model cited a file that is not in the unit - the shape
`verify.py` calls `missing-source`. Storing the cited name in `source_file`
regardless keeps the failure queryable instead of dropping the row.

**Unknown stays a third state.** `units.inference_local` is NULL when nothing
was recorded, never 0 - schema 6 draws that distinction deliberately and an
index that collapsed it would answer "did any of this leave the machine" with a
confident False derived from silence. `units.attachment_count` is the same
shape for the same reason: a chat unit records no `attachments` list at all, and
a stored 0 there would turn "nobody wrote it down" into "nothing was attached" -
the finding `query --says-attached` exists to make.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from email_to_disk.archive.time_frame import DEFAULT_TIME_ZONE
from email_to_disk.index import trigram

#: Bumped when the DDL below changes. A database built under an older version is
#: rebuilt rather than migrated: it is derived, so migration would be work done
#: to preserve something that costs seconds to recreate. 18: a chat line's
#: passages, and the records and voice notes read from it, carry the second the
#: export stated (`archive/chat_seconds.py`); the DDL did not change. 19: no change
#: to what is stored; the number only separates an index built on the feature-42 branch
#: before it took in main's waves 122 and 123 (which changed what `index` writes
#: without a version of their own) from one built after, so `query` asks for the rebuild
#: itself. The forms of feature 43 (module 5) are read at query time and add nothing.
#: 20: `documents.content_digest`, and a record read from an attachment that an
#: earlier message carried with the same bytes is marked a copy (ADR-0008).
#: 21: `units.source_kind` can be `webpage` (ADR-0005); the DDL did not change.
INDEX_VERSION = 21

#: ``documents.transcribed`` for a ZIP's sidecar that mixes machine-heard
#: members with written text (1 = a transcript, 0 = not, NULL = no source). A
#: `= 1` test reads it as "not a transcript"; the marks read it as "possibly
#: one". A value in an existing column, so no schema change.
TRANSCRIBED_MIXED = 2

#: A dotfile, for the same reason `.sidecars.json` is one: `is_pipeline_output`
#: excludes every name starting with a dot, so the index cannot be mistaken for
#: an attachment by the stage that would otherwise try to convert it.
INDEX_FILENAME = ".index.sqlite3"

SCHEMA = """
CREATE TABLE meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE units (
    id               INTEGER PRIMARY KEY,
    path             TEXT NOT NULL UNIQUE,   -- archive-relative, never absolute
    source_kind      TEXT NOT NULL,          -- mail | document | chat | unknown
    source_id        TEXT NOT NULL DEFAULT '',
    -- correspondence | knowledge. Silence on disk is correspondence: every unit
    -- written before this column was a conversation, and treating silence as
    -- knowledge would skip obligation extraction on mail that still needs it.
    register         TEXT NOT NULL DEFAULT 'correspondence',
    -- Which conversation a chat unit belongs to. Recorded by the importer since
    -- feature 13 and not indexed until now, which mattered: `source_id` for a
    -- chat is the *export root*, and one export can hold hundreds of separate
    -- conversations. Scoping an identity to the export merges everyone in it.
    conversation     TEXT NOT NULL DEFAULT '',
    subject          TEXT NOT NULL DEFAULT '',
    -- When the unit was sent, on the archive's declared zone's wall clock, to
    -- the second and without an offset: `[:10]` is the day it is filed under
    -- (ADR-0012). NULL when the unit records no readable time.
    date             TEXT,
    -- The stamp exactly as `unit_metadata.json` records it: a mail keeps its
    -- sender's offset there, and a unit written before #32 is naive.
    date_original    TEXT NOT NULL DEFAULT '',
    -- The same moment in UTC (`time_frame.instant_key`). What every ordering by
    -- send time uses: `date` repeats a wall time in the autumn fall-back hour.
    instant          TEXT,
    date_synthesised INTEGER NOT NULL DEFAULT 0,
    identity         TEXT NOT NULL DEFAULT '',
    message_id       TEXT NOT NULL DEFAULT '',
    language         TEXT NOT NULL DEFAULT '',
    gist             TEXT NOT NULL DEFAULT '',
    analysis_state   TEXT NOT NULL,          -- analysed | none | unreadable
    model            TEXT NOT NULL DEFAULT '',
    prompt_hash      TEXT NOT NULL DEFAULT '',
    strategy         TEXT NOT NULL DEFAULT '',
    generated_at     TEXT NOT NULL DEFAULT '',
    inference_local  INTEGER,                -- NULL = unrecorded, not False
    -- How many filenames acquisition recorded. NULL = it recorded no list, so
    -- this unit cannot answer the question either way; 0 = it recorded none.
    attachment_count INTEGER,
    -- Whether the body or the subject says a file came with the message, and
    -- the span that says it. Lexical, never a model call: see
    -- `attachment_claim.py`.
    claims_attachment INTEGER NOT NULL DEFAULT 0,
    attachment_claim  TEXT NOT NULL DEFAULT ''
);
CREATE INDEX units_date ON units (date);
CREATE INDEX units_instant ON units (instant);
CREATE INDEX units_source ON units (source_kind, source_id);
CREATE INDEX units_register ON units (register);

CREATE TABLE documents (
    id          INTEGER PRIMARY KEY,
    unit_id     INTEGER NOT NULL REFERENCES units (id),
    filename    TEXT NOT NULL,
    role        TEXT NOT NULL,               -- input | sidecar | generated
    extractor   TEXT NOT NULL DEFAULT '',
    source_file TEXT NOT NULL DEFAULT '',    -- a sidecar's own input
    used_ocr    INTEGER,                     -- NULL = nothing recorded
    -- A sidecar whose bytes no longer match what convert wrote: corrected by
    -- hand (feature 41). A record quoting it is verified against the human's
    -- reading of the original, not the extractor's.
    edited      INTEGER NOT NULL DEFAULT 0,
    -- A transcript of an audio file (feature 42): the manifest row says so,
    -- or the file it was made from has an audio suffix. NULL = nothing
    -- recorded (not a sidecar, or a sidecar whose source is unknown).
    transcribed INTEGER,
    -- SHA-256 of the bytes of the attachment this file is or was converted
    -- from (`index/attachment_copies.py`). '' when no record cites the file,
    -- when it is the message body, or when the attachment is not on disk.
    content_digest TEXT NOT NULL DEFAULT '',
    UNIQUE (unit_id, filename)
);
CREATE INDEX documents_role ON documents (role);
-- The build asks for each unit's inputs as it goes (`build._input_names`).
CREATE INDEX documents_unit ON documents (unit_id);

-- Records live in `all_*` tables; `events`, `action_items` and `participants`
-- are views of them without the records a human correction hid (feature 41).
-- Every query reads the views, so a hidden record is left out without each
-- one having to remember to; `show_hidden` puts them back for one connection.
-- Hidden rows stay because `--include-hidden` and Restore need them, and
-- because `ordinal` must keep naming the same record. `review` is '' |
-- amended | added | hidden; `review_was` the replaced values as JSON.
CREATE TABLE all_events (
    id                  INTEGER PRIMARY KEY,
    unit_id             INTEGER NOT NULL REFERENCES units (id),
    ordinal             INTEGER NOT NULL,    -- position in analysis.json
    -- As the model wrote it, shown and never compared: "Anfang März" too.
    date                TEXT,
    date_precision      TEXT NOT NULL DEFAULT '',
    -- What files the record in time (`index/dates.py`): `date` when it is ISO
    -- and its quote does not contradict it, else NULL. Every date filter, the
    -- timeline, overdue and the relation windows read this, never `date`.
    date_filed          TEXT,
    -- Whether the quote states the date (bug 107): confirmed | contradicted |
    -- absent, or '' when never checked.
    date_check          TEXT NOT NULL DEFAULT '',
    kind                TEXT NOT NULL,
    subtype             TEXT NOT NULL DEFAULT '',
    description         TEXT NOT NULL DEFAULT '',
    amount              REAL,
    currency            TEXT NOT NULL DEFAULT '',
    confidence          REAL NOT NULL DEFAULT 0,
    verified            INTEGER NOT NULL DEFAULT 0,
    verification_reason TEXT NOT NULL DEFAULT '',
    overlap             REAL NOT NULL DEFAULT 0,
    source_file         TEXT NOT NULL DEFAULT '',
    document_id         INTEGER REFERENCES documents (id),
    quote               TEXT NOT NULL DEFAULT '',
    review              TEXT NOT NULL DEFAULT '',
    review_was          TEXT NOT NULL DEFAULT '',
    -- What a payment or a decision states about itself (`index/stated.py`):
    -- on a payment, sender_receives | sender_pays | unstated and due | paid |
    -- unstated; on a decision, accepted | refused | unstated. '' on every
    -- other kind. An analysis written before the fields existed is unstated.
    payment_direction   TEXT NOT NULL DEFAULT '',
    payment_state       TEXT NOT NULL DEFAULT '',
    decision_outcome    TEXT NOT NULL DEFAULT '',
    -- The archive owner's side of a payment whose direction is stated:
    -- payer | payee, '' when the owner is not known to be either.
    owner_side          TEXT NOT NULL DEFAULT ''
);
CREATE INDEX events_kind ON all_events (kind);
CREATE INDEX events_date ON all_events (date_filed);
CREATE INDEX events_unit ON all_events (unit_id);
CREATE VIEW events AS SELECT * FROM all_events WHERE review <> 'hidden';

-- One row per actor string, not a JSON blob on the event: these strings are
-- what feature 17's entity resolution has to resolve, and a person query is a
-- join over them. Model-authored free text, deliberately not rewritten.
CREATE TABLE event_actors (
    event_id INTEGER NOT NULL REFERENCES all_events (id),
    actor    TEXT NOT NULL
);
CREATE INDEX event_actors_actor ON event_actors (actor);

CREATE TABLE all_participants (
    id          INTEGER PRIMARY KEY,
    unit_id     INTEGER NOT NULL REFERENCES units (id),
    name        TEXT NOT NULL DEFAULT '',
    address     TEXT NOT NULL DEFAULT '',
    role        TEXT NOT NULL DEFAULT '',    -- sender | recipient | mentioned
    provenance  TEXT NOT NULL DEFAULT '',    -- headers | document | unrecorded
    verified    INTEGER NOT NULL DEFAULT 1,
    source_file TEXT NOT NULL DEFAULT '',
    quote       TEXT NOT NULL DEFAULT '',
    review      TEXT NOT NULL DEFAULT '',
    review_was  TEXT NOT NULL DEFAULT ''
);
CREATE INDEX participants_address ON all_participants (address);
CREATE INDEX participants_name ON all_participants (name);
CREATE VIEW participants AS SELECT * FROM all_participants WHERE review <> 'hidden';

CREATE TABLE all_action_items (
    id          INTEGER PRIMARY KEY,
    unit_id     INTEGER NOT NULL REFERENCES units (id),
    -- Position in analysis.json, as on events: what a correction from the
    -- workshop names the item by.
    ordinal     INTEGER NOT NULL DEFAULT 0,
    description TEXT NOT NULL DEFAULT '',
    owner       TEXT NOT NULL DEFAULT '',
    due         TEXT,
    verified    INTEGER NOT NULL DEFAULT 1,
    source_file TEXT NOT NULL DEFAULT '',
    quote       TEXT NOT NULL DEFAULT '',
    review      TEXT NOT NULL DEFAULT '',
    review_was  TEXT NOT NULL DEFAULT ''
);
CREATE VIEW action_items AS SELECT * FROM all_action_items WHERE review <> 'hidden';

-- One row per entry in a unit's corrections.json, withdrawn ones included, and
-- what became of it against the analysis this build read: applied | agrees |
-- changed | ambiguous | dangling | withdrawn. `number` is the entry's place in
-- the file, what `corpus correct --withdraw` takes. `record_id` is the
-- all_events / all_action_items / all_participants row it landed on.
CREATE TABLE corrections (
    id          INTEGER PRIMARY KEY,
    unit_id     INTEGER NOT NULL REFERENCES units (id),
    number      INTEGER NOT NULL,
    record      TEXT NOT NULL,               -- event | action_item | participant | gist
    action      TEXT NOT NULL,               -- amend | hide | add
    source_file TEXT NOT NULL DEFAULT '',
    quote       TEXT NOT NULL DEFAULT '',
    set_values  TEXT NOT NULL DEFAULT '{}',  -- JSON, the file's `set`
    was         TEXT NOT NULL DEFAULT '{}',  -- JSON
    reason      TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL DEFAULT '',
    withdrawn_at TEXT NOT NULL DEFAULT '',
    state       TEXT NOT NULL,
    record_id   INTEGER
);
CREATE INDEX corrections_unit ON corrections (unit_id);
CREATE INDEX corrections_state ON corrections (state);

-- Human off-channel notes, keyed on (source_file, quote). Never events.
-- dangling=1 when analysis is missing or no event/action_item cites that span.
CREATE TABLE annotations (
    id           INTEGER PRIMARY KEY,
    unit_id      INTEGER NOT NULL REFERENCES units (id),
    source_file  TEXT NOT NULL DEFAULT '',
    quote        TEXT NOT NULL DEFAULT '',
    on_date      TEXT NOT NULL DEFAULT '',
    medium       TEXT NOT NULL DEFAULT '',
    participants TEXT NOT NULL DEFAULT '[]',  -- JSON array
    note         TEXT NOT NULL DEFAULT '',
    created_at   TEXT NOT NULL DEFAULT '',
    dangling     INTEGER NOT NULL DEFAULT 0,
    -- responded | fulfilled | refused; '' when the note states none, and then
    -- it closes nothing (review RW5, decided 16 November).
    outcome      TEXT NOT NULL DEFAULT ''
);
CREATE INDEX annotations_unit ON annotations (unit_id);
CREATE INDEX annotations_quote ON annotations (unit_id, source_file, quote);

-- feature 18's reply graph, materialised. `parent_unit_id` is NULL when the
-- parent is not in this corpus; `parent_id` keeps the identifier that was
-- pointed at, so a dangling edge stays visible rather than becoming a root.
-- `uncertain_because` is feature 19's gap reason, stored so `query --unanswered`
-- can mark a finding without rebuilding the graph: empty when the graph is
-- intact here, otherwise why "nothing came after" might be an export gap.
CREATE TABLE threads (
    unit_id            INTEGER PRIMARY KEY REFERENCES units (id),
    parent_unit_id     INTEGER REFERENCES units (id),
    parent_id          TEXT NOT NULL DEFAULT '',
    reason             TEXT NOT NULL DEFAULT '',
    parent_present     INTEGER NOT NULL DEFAULT 0,
    uncertain_because  TEXT NOT NULL DEFAULT ''
);
CREATE INDEX threads_parent ON threads (parent_unit_id);

-- A person is a row; the strings that name one are references to it. Nothing
-- on disk is rewritten to match: `participants` and `event_actors` keep exactly
-- what the headers and the model said, and resolution happens here.
CREATE TABLE people (
    id           INTEGER PRIMARY KEY,
    key          TEXT NOT NULL UNIQUE,   -- an address, or manual:<slug>; stable across rebuilds
    display_name TEXT NOT NULL DEFAULT '',
    address      TEXT NOT NULL DEFAULT '',
    origin       TEXT NOT NULL,          -- headers | conversation | manual
    -- Non-empty when this identity is scoped to one conversation, which is what
    -- a chat display name is: 'Nancy' in one export names one person, and says
    -- nothing about a 'Nancy' in another.
    conversation TEXT NOT NULL DEFAULT ''
);

CREATE TABLE aliases (
    id         INTEGER PRIMARY KEY,
    person_id  INTEGER NOT NULL REFERENCES people (id),
    value      TEXT NOT NULL,            -- as it was written
    normalised TEXT NOT NULL,            -- the join key: casefolded, whitespace collapsed
    kind       TEXT NOT NULL,            -- address | name
    evidence   TEXT NOT NULL,            -- headers | manual
    UNIQUE (person_id, normalised, kind)
);
CREATE INDEX aliases_normalised ON aliases (normalised);

-- Display names that turned out not to name a person: one string in the owner's
-- archive is the display name on 26 different addresses. Recorded rather than
-- admitted as an alias, so a mention of one resolves to `shared` - "this names
-- an organisation or a role" - instead of "ambiguous between 26 people", which
-- is true and useless.
CREATE TABLE shared_names (
    normalised TEXT PRIMARY KEY,
    value      TEXT NOT NULL,
    owners     INTEGER NOT NULL,
    domain     TEXT NOT NULL DEFAULT ''   -- set when every address shares one
);

-- Every string that names someone, resolved or not. `person_id` NULL is a
-- legitimate, visible state - it is how a person query can say how much of the
-- corpus it cannot reach, instead of returning part of the truth silently.
CREATE TABLE mentions (
    id             INTEGER PRIMARY KEY,
    unit_id        INTEGER NOT NULL REFERENCES units (id),
    event_id       INTEGER REFERENCES all_events (id),
    participant_id INTEGER REFERENCES all_participants (id),
    value          TEXT NOT NULL,
    normalised     TEXT NOT NULL,
    origin         TEXT NOT NULL,        -- participant | actor
    person_id      INTEGER REFERENCES people (id),
    resolution     TEXT NOT NULL         -- address | name | manual | ambiguous | unknown
);
CREATE INDEX mentions_person ON mentions (person_id);
CREATE INDEX mentions_normalised ON mentions (normalised);

-- Typed, directed edges between events: feature 17's second stack, and the one
-- thing no amount of search produces. `derivation` says which tier made the
-- edge, so a header-derived one is never confused with a guessed one and
-- re-running the guessing can replace its own rows without touching the others.
CREATE TABLE relations (
    id         INTEGER PRIMARY KEY,
    from_event INTEGER NOT NULL REFERENCES all_events (id),
    to_event   INTEGER NOT NULL REFERENCES all_events (id),
    type       TEXT NOT NULL,        -- response | fulfilment | action-after
    derivation TEXT NOT NULL,        -- reply-edge | heuristic | model | rejected
    detail     TEXT NOT NULL DEFAULT '',
    -- How a closing edge (reply-edge, model) discharged the obligation:
    -- responded | fulfilled | refused (`relations.relation_outcome`). '' on a
    -- heuristic or rejected row, which closes nothing.
    outcome    TEXT NOT NULL DEFAULT '',
    UNIQUE (from_event, to_event, type)
);
CREATE INDEX relations_from ON relations (from_event);
CREATE INDEX relations_to ON relations (to_event);

-- Who said each record, to whom, about whom and when: feature 40, derived at
-- index time from the spans each cited file is cut into, never stored in
-- analysis.json. Two tables, split by how many values a record has. What is
-- one value per record - where its quote was found, when it was said - lives
-- here, so it is stated once rather than repeated on every party, and so a
-- record nobody can be named for still has a row: its time and its
-- `location` are the denominator a person query reports against. The parties
-- are `record_roles`, one table for every role. Beside `events` and
-- `action_items` rather than columns on them: those hold what the model
-- extracted, this holds what the files on disk say about who said it.
CREATE TABLE statements (
    record_kind       TEXT NOT NULL,          -- event | action_item
    record_id         INTEGER NOT NULL,       -- events.id or action_items.id
    unit_id           INTEGER NOT NULL REFERENCES units (id),
    span_kind         TEXT NOT NULL DEFAULT '',  -- the span read from; '' when none is
    -- quote | citation | ambiguous | unlocated | no-source. Kept beside the
    -- envelope rather than folded into it: "nobody is named because the quote
    -- sits in two people's text" and "because the file was never cut" are
    -- different findings, and only one is a gap in the archive.
    location          TEXT NOT NULL,
    depth             INTEGER NOT NULL DEFAULT 0,
    reference_only    INTEGER NOT NULL DEFAULT 0,
    -- When it was said, in the three shapes `units` keeps a send time in: the
    -- declared zone's wall clock (`said_at_precision` says how much of it was
    -- stated; `--said-since/--said-until` compare by that period),
    -- the UTC key every ordering uses, and the stamp as the source stated it,
    -- or its text when it did not parse - unknown is NULL, never a guess.
    said_at           TEXT,
    said_at_instant   TEXT,
    said_at_original  TEXT NOT NULL DEFAULT '',
    said_at_precision TEXT NOT NULL DEFAULT '',
    said_at_evidence  TEXT NOT NULL DEFAULT '',
    passed_on_at      TEXT,                   -- the wall-clock shape of `said_at`
    -- The unit holding the original of a record read from quoted history,
    -- when the archive has it. NULL is not "own text": `span_kind` says that.
    quoted_from_unit  INTEGER REFERENCES units (id),
    -- The record of the same kind this one repeats (decision 2): set on a copy
    -- read from quoted history whose original's own text holds the same
    -- statement, and on a record read from an attachment whose bytes an
    -- earlier message carried with the same statement (then `quoted_from_unit`
    -- is NULL). Hidden by default rather than deleted, so a copy the rule
    -- marked wrongly can still be found.
    duplicate_of      INTEGER,
    PRIMARY KEY (record_kind, record_id)
);
CREATE INDEX statements_unit ON statements (unit_id);
CREATE INDEX statements_said_at ON statements (said_at);
CREATE INDEX statements_said_at_instant ON statements (said_at_instant);

-- One row per party per record, every role in one table: a future role is a
-- new value, not a new column. The person model resolves these rows by the
-- rule it applies to `mentions` (`people.resolve_record_roles`), but they are
-- not mentions: `index` prints name mentions and `query` mention coverage,
-- and both keep meaning what they meant before records had roles. A role
-- nothing states has no row; the record's `statements` row still counts it.
CREATE TABLE record_roles (
    id          INTEGER PRIMARY KEY,
    record_kind TEXT NOT NULL,                -- event | action_item
    record_id   INTEGER NOT NULL,
    unit_id     INTEGER NOT NULL REFERENCES units (id),
    role        TEXT NOT NULL,                -- speaker | addressee | passed_on_by | signer | about
    value       TEXT NOT NULL DEFAULT '',     -- as stated: Name <address>, or either half
    name        TEXT NOT NULL DEFAULT '',
    address     TEXT NOT NULL DEFAULT '',
    normalised  TEXT NOT NULL DEFAULT '',     -- the string resolution keyed on
    person_id   INTEGER REFERENCES people (id),
    -- The vocabulary of `mentions.resolution`. '' only between the insert and
    -- `resolve_record_roles`; a finished build leaves none.
    resolution  TEXT NOT NULL DEFAULT '',
    -- How the party was known: an envelope's evidence (headers ... unknown).
    -- An `about` row is `quote` when the alias was found in the record's own
    -- quote, `named-in-text` when the document names the person as mentioned,
    -- `actors` when the model named them among the event's actors.
    evidence    TEXT NOT NULL DEFAULT 'unknown',
    disputed    INTEGER NOT NULL DEFAULT 0,   -- two sources named different parties for this role
    cue         TEXT NOT NULL DEFAULT ''      -- the text that said so, checkable like a quote
);
CREATE INDEX record_roles_record ON record_roles (record_kind, record_id);
CREATE INDEX record_roles_person ON record_roles (person_id, role);
CREATE INDEX record_roles_normalised ON record_roles (normalised, role);

-- Every sentence the archive holds (feature 42 §4): each source file of every
-- unit, analysed or not, cut by the cutters records are attributed by and
-- grouped into passages (`index/passages.py`). Beside the record tables, not
-- a record kind in them: a passage is the files' text, a record what the
-- model read in it, and a count of records must never count passages.
CREATE TABLE passages (
    id                INTEGER PRIMARY KEY,
    unit_id           INTEGER NOT NULL REFERENCES units (id),
    file              TEXT NOT NULL,      -- as load_unit keys it, or a raw input read with no sidecar
    source            TEXT NOT NULL,      -- body | attachment | transcript | imported | page
    ordinal           INTEGER NOT NULL,   -- position within the file, from 1
    start_offset      INTEGER NOT NULL,   -- into the file's text as it was read
    end_offset        INTEGER NOT NULL,
    text              TEXT NOT NULL,      -- as shown; the FTS row holds its folded form
    span_kind         TEXT NOT NULL,      -- own | quoted | forwarded | chat | voice | document | page | other
    depth             INTEGER NOT NULL DEFAULT 0,
    -- When it was said, in the shapes `statements` keeps; NULL is unknown.
    said_at           TEXT,
    said_at_instant   TEXT,
    said_at_original  TEXT NOT NULL DEFAULT '',
    said_at_precision TEXT NOT NULL DEFAULT '',
    said_at_evidence  TEXT NOT NULL DEFAULT '',
    passed_on_at      TEXT,
    -- A quoted copy whose original is in the archive: hidden from a text
    -- search unless asked for, never deleted.
    copy_of_unit      INTEGER REFERENCES units (id),
    voice_link        TEXT NOT NULL DEFAULT '',       -- export | body | reconstructed; '' unless a voice span
    from_ocr          INTEGER NOT NULL DEFAULT 0,
    from_transcript   INTEGER NOT NULL DEFAULT 0,
    from_edited_text  INTEGER NOT NULL DEFAULT 0,
    suspect           INTEGER NOT NULL DEFAULT 0      -- holds a segment the manifest flags
);
CREATE INDEX passages_unit ON passages (unit_id);
CREATE INDEX passages_said_at_instant ON passages (said_at_instant);

-- One row per party per passage: record_roles' columns, keyed by passage. No
-- `about`: scanning every passage for every alias is left to records.
CREATE TABLE passage_roles (
    id          INTEGER PRIMARY KEY,
    passage_id  INTEGER NOT NULL REFERENCES passages (id),
    unit_id     INTEGER NOT NULL REFERENCES units (id),
    role        TEXT NOT NULL,                -- speaker | addressee | passed_on_by | signer
    value       TEXT NOT NULL DEFAULT '',
    name        TEXT NOT NULL DEFAULT '',
    address     TEXT NOT NULL DEFAULT '',
    normalised  TEXT NOT NULL DEFAULT '',
    person_id   INTEGER REFERENCES people (id),
    resolution  TEXT NOT NULL DEFAULT '',
    evidence    TEXT NOT NULL DEFAULT 'unknown',
    disputed    INTEGER NOT NULL DEFAULT 0,
    cue         TEXT NOT NULL DEFAULT ''
);
CREATE INDEX passage_roles_passage ON passage_roles (passage_id);
CREATE INDEX passage_roles_person ON passage_roles (person_id, role);
CREATE INDEX passage_roles_normalised ON passage_roles (normalised, role);
"""

#: Built separately: FTS5 is a compile-time option, and a stdlib `sqlite3`
#: without it is unusual but not impossible. The rest of the index is worth
#: having without it, so its absence degrades one capability rather than
#: failing the build.
FTS_SCHEMA = """
CREATE VIRTUAL TABLE fts USING fts5(
    text,
    field   UNINDEXED,
    unit_id UNINDEXED,
    ref_id  UNINDEXED
);

-- rowid = passages.id; the text is folded (`search_fold`). Contentless: the
-- shown text is `passages.text`, so it is not stored twice. The trigram table
-- for words inside compounds (`trigram.create_table`) is made beside it where
-- this SQLite has that tokenizer.
CREATE VIRTUAL TABLE passages_fts USING fts5(text, content='');
"""


def has_fts5(conn: sqlite3.Connection) -> bool:
    """Whether this SQLite was built with FTS5, asked rather than assumed."""
    try:
        conn.execute("CREATE VIRTUAL TABLE temp.fts5_probe USING fts5(x)")
    except sqlite3.OperationalError:
        return False
    conn.execute("DROP TABLE temp.fts5_probe")
    return True


def index_path(archive_root: Path) -> Path:
    return Path(archive_root) / INDEX_FILENAME


def index_zone(conn: sqlite3.Connection) -> str:
    """The declared zone this index filed ``units.date`` in (``meta.time_zone``).

    Read back rather than taken from the reader's own settings, so a time is
    shown in the frame its day was filed in. An index the build has not
    finished stamping reads as the default zone.
    """
    try:
        row = conn.execute("SELECT value FROM meta WHERE key = 'time_zone'").fetchone()
    except sqlite3.OperationalError:
        row = None
    return str(row[0]) if row and row[0] else DEFAULT_TIME_ZONE


def show_hidden(conn: sqlite3.Connection) -> None:
    """Make ``events``, ``action_items`` and ``participants`` include hidden records.

    For this connection only: a TEMP view is found before a ``main`` one of
    the same name, so every query this connection runs afterwards reads the
    full tables without being rewritten. Nothing in the database file changes,
    and a read-only connection can do it.
    """
    for view in ("events", "action_items", "participants"):
        conn.execute(
            f"CREATE TEMP VIEW IF NOT EXISTS {view} AS SELECT * FROM main.all_{view}"
        )


def create_schema(conn: sqlite3.Connection) -> bool:
    """Create every table. Returns whether the full-text table was created."""
    conn.executescript(SCHEMA)
    fts = has_fts5(conn)
    if fts:
        conn.executescript(FTS_SCHEMA)
        trigram.create_table(conn)
    conn.execute(f"PRAGMA user_version = {INDEX_VERSION}")
    return fts
