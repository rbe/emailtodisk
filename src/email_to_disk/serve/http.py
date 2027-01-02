"""HTTP dispatch for ``corpus serve``. No framework; stdlib only.

The handler never logs a path or a body: names in the archive must not
become a second copy in a server log. Mutations write ``people.json`` /
``queries.json`` / ``reanalyze.json`` / ``unit_metadata.json`` /
``annotations.json`` / ``corrections.json``; they do not rebuild the index
unless the caller asks, except ``/api/refile``, which rebuilds because Query
filters on ``register``, and ``/api/annotate`` and ``/api/correct``, whose
writes the index is the only view of until the next ``render``. Convert and
summarise on a listed unit are the same restrictions as ``--unit``. Every
writing request holds one lock for its whole duration (``_WRITE_LOCK``);
reads do not wait for it. An import is a job (``serve.import_jobs``) and does
not hold the lock; the writes that would touch what it writes answer 409 while
it runs (``_WAITS_FOR_IMPORT``).

``/api/file`` serves what a stranger wrote: HTML mail, SVG and HTML
attachments. Every response from it carries the ``Content-Security-Policy``
that ``unit_view`` returns (``FILE_CSP``), so a mail previewed in the
Message tab cannot fetch a remote image and tell the sender it was opened,
and a file opened in a tab of its own runs without script, in an opaque
origin. A sandboxed ``<iframe>`` blocks script, not network loads, which is
why the header is needed as well as the attribute. ``response_headers`` is
the one list of headers that goes on the wire, so a test can read what a
browser would receive rather than only what ``dispatch`` built.

``/api/webpage`` serves a web page from a unit's WARC file as one document
under the same policy, widened only so that a link marked "live web" can
open a new tab: its stored images and stylesheets inside it, its links to
stored pages leading to ``/api/webpage`` again (``index/webpage_view.py``).
"""

from __future__ import annotations

from collections import Counter
from io import BytesIO
import json
import os
import re
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
import threading
from urllib.parse import parse_qs, unquote, urlparse

from email_to_disk.archive.annotations import (
    AnnotationError,
    add as add_annotation,
    find_unit_dir,
    resolve_unit_dirs,
    set_outcome as set_annotation_outcome,
)
from email_to_disk.archive.provenance import STATUS_NOTHING_FOUND
from email_to_disk.archive.refile import RefileError, refile_unit
from email_to_disk.serve.corrections import correct as correct_record
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.index.file_span import FileSpan
from email_to_disk.index.build import (
    build_index,
    build_index_for,
    refresh_unit_notes,
)
from email_to_disk.index.freshness import index_freshness
from email_to_disk.index.refresh import (
    refresh_people,
    refresh_people_for,
    refresh_unit_records,
    refresh_unit_records_for,
)
from email_to_disk.index.overview import archive_overview
from email_to_disk.index.disputes import DISPUTES_FILENAME, load_disputes_document
from email_to_disk.index.disputes import UNREADABLE as DISPUTES_UNREADABLE
from email_to_disk.index.people import LINK_KEY
from email_to_disk.index.people_draft import (
    ignore_below,
    load_people_document,
    write_people_document,
)
from email_to_disk.index.people_groups import follow_people
from email_to_disk.index.people_link import (
    INVALID_ID,
    MAX_PERSON_ID,
    NO_SUCH_PERSON,
    is_person_id,
    link_person,
    linked_persons,
)
from email_to_disk.index.people_queue import (
    FREQUENT_MENTIONS,
    attach_to_address,
    card_evidence,
    ignore_name,
    keep_name,
    list_entries,
    mark_distinct,
    merge_names,
    people_names,
    queue_items,
    restore_name,
    save_person,
    set_status,
    detach_alias,
)
from email_to_disk.index.people_undo import apply_undo, undo_snapshot
from email_to_disk.index.query import search
from email_to_disk.index.query_command import index_unavailable, open_index
from email_to_disk.index.query_json import render_json
from email_to_disk.index.query_spec import (
    LIST_FIELD_NAMES,
    combination_refusal,
    date_refusal,
)
from email_to_disk.index.reanalyze import (
    REANALYZE_FILENAME,
    add_unit,
    archive_relative_path,
    list_units,
    load_document as load_reanalyze_document,
    remove_unit,
    write_document as write_reanalyze_document,
)
from email_to_disk.index.timeline import timeline_window
from email_to_disk.index.unit_view import FILE_CSP, unit_detail, unit_file
from email_to_disk.index.webpage_view import ROUTE as WEBPAGE_ROUTE, webpage_file
from email_to_disk.index.saved_queries import (
    SAVED_QUERIES_FILENAME,
    canonical_name,
    get_payload,
    load_queries_document,
    put_query,
    spec_from_payload,
    write_queries_document,
)
from email_to_disk.serve.bind import (
    host_header_is_loopback,
    origin_is_this_server,
    referer_origin,
)
from email_to_disk.serve.import_jobs import JOBS
from email_to_disk.serve.importing import (
    ImportRefused,
    import_place,
    import_request,
    import_steps,
    prepare_import,
)
from email_to_disk.serve.job_output import mark_server_thread
from email_to_disk.serve.login_gate import (
    LOGIN_ADDRESS,
    LoginGate,
    PageAnswer,
    Refused,
    Visit,
)
from email_to_disk.serve.login_service import login_service_from
from email_to_disk.serve.subsystem import (
    SUBSYSTEM_DIR_ENV,
    SUBSYSTEM_TLS_DIR,
    TOKEN_FILE_ENV,
    TokenFileRefused,
    bearer_accepted,
    health_body,
    subsystem_settings,
)
from email_to_disk.serve.subsystem_import import (
    ImportProblem,
    finish_import,
    receive_file,
    start_import,
)
from email_to_disk.serve.assistant_changes import (
    address_problem,
    change_answer,
    forget_undo,
    is_person,
    note_for_record,
    note_number,
    outcome_for_note,
    stored_undo,
    undo_problem,
)
from email_to_disk.serve.assistant_reads import (
    groups_answer as assistant_groups_answer,
    indexed_mentions,
    people_answer,
    records_answer,
    text_answer,
    unanswered_answer,
    unit_answer,
)
from email_to_disk.serve.assistant_tools import tool_list
from email_to_disk.serve.lookups import workshop_lookups
from email_to_disk.serve.groups import (
    PEOPLE_UNREADABLE,
    change_disputes,
    change_groups,
    groups_answer,
    load_people,
    people_path,
)
from email_to_disk.serve.notes import notes_answer, set_note_outcome
from email_to_disk.serve.chronologies import (
    chronologies_answer,
    chronology_answer,
    save_text,
    write_draft,
)


#: The React page that `make build` writes. Git does not hold it (ADR-0014).
APP_DIR = Path(__file__).parent / "static" / "app"
#: The paths at which the server serves the React page.
APP_PAGES = frozenset(
    {
        "/",
        "/groups",
        "/notes",
        "/timeline",
        "/query",
        "/unit",
        "/redo",
        "/import",
        "/people",
        "/person",
        "/queue",
        "/chronology",
    }
)
_APP_NOT_BUILT = """<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><title>corpus serve</title></head>
<body>
<h1>The page is not built</h1>
<p>Run <code>make build</code> in the repository, then reload this page.</p>
</body>
</html>
"""
_MAX_BODY = 1_000_000
#: Seconds a client may stay silent before serve closes its connection.
CLIENT_TIMEOUT_SECONDS = 60
_STATIC_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    # The fonts Inter and JetBrains Mono of @rbe/orgme-ui, built into /app/assets/.
    ".woff2": "font/woff2",
}


@dataclass(frozen=True)
class ServeRequest:
    method: str
    path: str
    body: bytes = b""
    headers: dict[str, str] = field(default_factory=dict)
    #: The names, in lower case, of the headers that arrived more than once.
    repeated_headers: frozenset[str] = frozenset()
    #: The token of ``ORGME_TOKEN_FILE``; empty when serve runs without one (ADR-2026-12-13-r22).
    required_token: str = ""
    #: The address of the login service, which the page links to; empty without one (ADR-0019).
    login_address: str = ""
    #: What the links of a stored web page carry, because their frame sends no cookie.
    link_pass: str = ""


@dataclass(frozen=True)
class ServeResponse:
    status: int
    #: A ``FileSpan`` is a part of a file that the handler reads while it sends.
    body: bytes | FileSpan
    content_type: str = "application/json; charset=utf-8"
    extra_headers: dict[str, str] = field(default_factory=dict)
    #: Each one is a header of its own.
    cookies: tuple[str, ...] = ()


#: Sent with every HTML page that brings no policy of its own (bug 135, review
#: RW11): a page whose buttons write must not be framed by another site that
#: borrows the click. A file from the archive brings ``FILE_CSP`` instead,
#: because the Message tab frames it.
PAGE_FRAME_HEADERS = {
    "Content-Security-Policy": "frame-ancestors 'none'",
    "X-Frame-Options": "DENY",
}


def response_headers(response: ServeResponse) -> list[tuple[str, str]]:
    """Every header ``corpus serve`` sends with a response, in the order sent."""
    extra = dict(response.extra_headers)
    if (
        response.content_type.startswith("text/html")
        and "Content-Security-Policy" not in extra
    ):
        extra = {**PAGE_FRAME_HEADERS, **extra}
    return [
        ("Content-Type", response.content_type),
        ("Content-Length", str(len(response.body))),
        ("X-Content-Type-Options", "nosniff"),
        *extra.items(),
        *(("Set-Cookie", cookie) for cookie in response.cookies),
    ]


def _header(request: ServeRequest, name: str) -> str:
    wanted = name.lower()
    for key, value in request.headers.items():
        if key.lower() == wanted:
            return str(value or "")
    return ""


def _repeated_names(names: list[str]) -> frozenset[str]:
    """The header names, in lower case, that occur more than once."""
    counted = Counter(name.lower() for name in names)
    return frozenset(name for name, count in counted.items() if count > 1)


def _json_error(status: int, message: str) -> ServeResponse:
    payload = json.dumps({"error": message}, ensure_ascii=False).encode("utf-8")
    return ServeResponse(status, payload)


def _json_ok(payload: dict, status: int = 200) -> ServeResponse:
    return ServeResponse(
        status,
        json.dumps(payload, ensure_ascii=False).encode("utf-8"),
    )


def _answer(answer: tuple[int, dict]) -> ServeResponse:
    """The response for a status and a body that a module under `serve/` answered."""
    status, body = answer
    return _json_ok(body, status)


def _token_missing() -> ServeResponse:
    """401 of contract rule 5: the error body, and no word about the token."""
    refused = _json_error(401, "This request needs the bearer token of corpus serve.")
    return replace(refused, extra_headers={"WWW-Authenticate": "Bearer"})


def _sent(request: ServeRequest, name: str) -> bool:
    return any(key.lower() == name.lower() for key in request.headers)


def _write_origin(request: ServeRequest) -> str | None:
    """The origin a write names: ``Origin``, else that of ``Referer``; None without both.

    A header that arrives more than once names nothing, so it answers "".
    """
    if request.repeated_headers & {"origin", "referer"}:
        return ""
    if _sent(request, "Origin"):
        return _header(request, "Origin")
    if _sent(request, "Referer"):
        return referer_origin(_header(request, "Referer"))
    return None


def _foreign_host(request: ServeRequest) -> ServeResponse | None:
    host = _header(request, "Host")
    if "host" in request.repeated_headers or not host_header_is_loopback(host):
        return _json_error(
            403,
            "Host header must name loopback. corpus serve is not reachable "
            "as another hostname.",
        )
    return None


def _page_answer(answer: PageAnswer) -> ServeResponse:
    """A page or a redirect of the sign-in."""
    cookies = tuple(value for name, value in answer.headers if name == "Set-Cookie")
    others = {name: value for name, value in answer.headers if name != "Set-Cookie"}
    return ServeResponse(
        answer.status,
        answer.html.encode("utf-8"),
        content_type=_STATIC_TYPES[".html"],
        extra_headers={**PAGE_FRAME_HEADERS, "Cache-Control": "no-store", **others},
        cookies=cookies,
    )


def admit(
    request: ServeRequest, login: LoginGate | None
) -> ServeRequest | ServeResponse:
    """The request when the sign-in lets it go on, otherwise the answer (ADR-0019).

    The socket handler calls this once for each request, because the way back
    from the login service uses up its code. A program with the token of
    ``ORGME_TOKEN_FILE`` needs no sign-in.
    """
    if login is None:
        return request
    foreign = _foreign_host(request)
    if foreign is not None:
        return foreign
    bearer = _header(request, "Authorization")
    if request.required_token and bearer_accepted(bearer, request.required_token):
        return request
    parsed = urlparse(request.path)
    visit = Visit(request.method, parsed.path, parsed.query, request.headers)
    try:
        answer = login.answer(visit)
    except Refused as refused:
        response = _json_error(refused.status, refused.message)
        if refused.status != 401:
            return response
        return replace(response, extra_headers={"WWW-Authenticate": "Bearer"})
    if answer is not None:
        return _page_answer(answer)
    return replace(
        request,
        required_token="",
        login_address=LOGIN_ADDRESS,
        link_pass=login.link_pass(visit),
    )


def _gate(request: ServeRequest) -> ServeResponse | None:
    foreign = _foreign_host(request)
    if foreign is not None:
        return foreign
    host = _header(request, "Host")
    if request.required_token and not bearer_accepted(
        _header(request, "Authorization"), request.required_token
    ):
        return _token_missing()
    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        # A write carrying neither Origin nor Referer is accepted, on purpose:
        # the owner calls this API from scripts, and the server listens on
        # loopback only. Decided 16 November and recorded as an accepted gap
        # (the old decision list -> Next, module 6; review RW11, bug 135). A
        # browser sends Origin on every cross-origin POST, so a foreign page
        # is still refused below.
        origin = _write_origin(request)
        if origin is not None and not origin_is_this_server(origin, host=host):
            return _json_error(403, "Cross-origin writes are refused.")
    return None


def preflight(request: ServeRequest) -> ServeResponse | None:
    """The refusals that need no body: the gate, then the size cap (bug 135).

    The handler reads the body only when this returns None, so a foreign page
    or an oversized upload is answered before a byte of it is buffered.
    """
    blocked = _gate(request)
    if blocked is not None:
        return blocked
    if _header(request, "Transfer-Encoding"):
        return _json_error(
            411, "Send the body with a Content-Length; a chunked body is not read."
        )
    raw = _header(request, "Content-Length").strip()
    if not raw:
        return None
    if not (raw.isascii() and raw.isdigit()):
        return _json_error(400, "Content-Length is not a number.")
    if int(raw) > _MAX_BODY:
        return _json_error(413, "Request body is too large.")
    return None


#: Payload keys read as a list of text; a single string is one item. The query
#: filters come from ``QuerySpec``; the others are read by the people and import handlers.
_LIST_KEYS = LIST_FIELD_NAMES | {"addresses", "aliases", "with", "paths"}
#: Payload keys read as a whole number; empty means the handler's default.
_NUMBER_KEYS = frozenset({"limit", "offset", "before", "after", "passages"})
#: Payload keys read as an object, itself checked by these rules.
_OBJECT_KEYS = frozenset({"spec"})


def _whole_number(value) -> bool:
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return True
    if isinstance(value, float):
        return value.is_integer()
    if isinstance(value, str):
        text = value.strip()
        digits = text.lstrip("+-")
        return not text or (digits.isascii() and digits.isdigit())
    return False


def _value_problem(payload: dict) -> str:
    """Why a known key's value cannot be read as its type, or "" (bug 135).

    Parseable JSON with a value of the wrong shape used to raise inside a
    handler, and the browser saw a dropped connection. Only the keys named
    above are checked: a key a handler reads itself (``set``, ``undo``,
    ``position``) keeps its own, more specific message.
    """
    for key in sorted(payload):
        value = payload[key]
        if value is None:
            continue
        if key in _LIST_KEYS:
            items = [value] if isinstance(value, str) else value
            if not isinstance(items, list) or not all(
                isinstance(item, (str, int, float)) for item in items
            ):
                return f"{key} must be text or a list of text."
        elif key in _NUMBER_KEYS:
            if not _whole_number(value):
                return f"{key} must be a whole number."
        elif key in _OBJECT_KEYS:
            if not isinstance(value, dict):
                return f"{key} must be an object."
            inner = _value_problem(value)
            if inner:
                return f"{key}: {inner}"
    return ""


def _read_json(request: ServeRequest) -> tuple[dict | None, ServeResponse | None]:
    if not request.body:
        return {}, None
    if len(request.body) > _MAX_BODY:
        return None, _json_error(413, "Request body is too large.")
    try:
        data = json.loads(request.body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None, _json_error(400, "Body is not JSON.")
    if not isinstance(data, dict):
        return None, _json_error(400, "Body must be a JSON object.")
    problem = _value_problem(data)
    if problem:
        return None, _json_error(400, problem)
    return data, None


def _load_people(root: Path) -> tuple[dict | None, ServeResponse | None]:
    document, error = load_people(root)
    if error is not None:
        status, body = error
        return None, _json_error(status, body["error"])
    return document, None


def _state_payload(root: Path, document: dict) -> dict:
    counts = indexed_mentions(root)
    queue = queue_items(document, counts)
    frequent = sum(1 for item in queue if item["frequent"])
    index_conn = open_index(root, quiet=True)
    has_index = index_conn is not None
    if index_conn is not None:
        index_conn.close()
    return {
        "people": len(document.get("people") or []),
        "review": len(document.get("review") or []),
        "ignore": len(document.get("ignore") or []),
        "queue": len(queue),
        "frequent": frequent,
        "frequent_at": FREQUENT_MENTIONS,
        "has_index": has_index,
        "queue_items": queue,
        "people_names": people_names(document),
        "directory": list_entries(document, counts),
        "distinct": len(document.get("distinct") or []),
        "topics": len(document.get("topics") or []),
    }


def _save(root: Path, document: dict) -> None:
    write_people_document(people_path(root), document)


def _payload_mailboxes(payload: dict) -> tuple[str, list[str]]:
    extra = payload.get("addresses") or []
    if isinstance(extra, str):
        extra = [line.strip() for line in extra.replace(";", ",").split(",")]
    return str(payload.get("address") or ""), [str(item) for item in extra]


def _archive(root: Path, settings) -> ArchiveStorage:
    """The archive as every handler opens it: in the declared zone.

    Without settings (a test calling ``dispatch`` directly) that is the
    settings' own default, ``DEFAULT_TIME_ZONE``.
    """
    return ArchiveStorage(
        root, zone=settings.time_zone if settings is not None else None
    )


def _rebuild_index(root: Path, settings):
    """``corpus index`` as the CLI runs it, not a variant of it.

    The workshop used to rebuild with neither the declared zone nor the
    translation languages, so a rebuild from the browser could file and
    read the archive differently from one run in a terminal.
    """
    if settings is None:
        return build_index(_archive(root, settings))
    return build_index_for(settings, _archive(root, settings))


def _refresh_notes(root: Path, unit_dir: Path, settings) -> None:
    """The index's rows for this unit's notes; a whole rebuild only when they cannot be rewritten."""
    languages = (settings.translation.target_language,) if settings is not None else ()
    if not refresh_unit_notes(
        _archive(root, settings), unit_dir, translation_languages=languages
    ):
        _rebuild_index(root, settings)


def _refresh_records(root: Path, unit_dir: Path, settings) -> None:
    """The index after a correction: one unit rewritten (W-62); a whole rebuild only when that cannot be done."""
    storage = _archive(root, settings)
    if settings is None:
        refreshed = refresh_unit_records(storage, unit_dir)
    else:
        refreshed = refresh_unit_records_for(settings, storage, unit_dir)
    if not refreshed:
        _rebuild_index(root, settings)


def _maybe_reindex(root: Path, payload: dict, settings=None) -> bool:
    """The index after a people change, when asked: the people derived again (W-62), else a whole rebuild."""
    if not payload.get("reindex"):
        return False
    storage = _archive(root, settings)
    if settings is None:
        refreshed = refresh_people(storage)
    else:
        refreshed = refresh_people_for(settings, storage)
    if not refreshed:
        _rebuild_index(root, settings)
    return True


def _handle_people_get(root: Path, parsed) -> ServeResponse:
    document, error = _load_people(root)
    if error is not None:
        return error
    assert document is not None
    query = parse_qs(parsed.query)
    name = (query.get("name") or [""])[0]
    if parsed.path == "/api/people/card" or name:
        wanted = name.strip()
        if not wanted:
            return _json_error(400, "name is required.")
        counts = indexed_mentions(root)
        items = queue_items(document, counts)
        match = next((item for item in items if item["name"] == wanted), None)
        if match is None:
            match = next(
                (
                    item
                    for item in list_entries(document, counts)
                    if item["name"] == wanted
                ),
                None,
            )
        if match is None:
            return _json_error(404, "That name is not in people.json.")
        evidence = {
            "quotes": [],
            "units": 0,
            "addresses": [],
            "identities": [],
            "clusters": [],
        }
        conn = open_index(root, quiet=True)
        if conn is not None:
            try:
                evidence = card_evidence(conn, wanted, document)
            finally:
                conn.close()
        return _json_ok({**match, **evidence, "state": _state_payload(root, document)})
    return _json_ok(_state_payload(root, document))


def _linked_persons_get(call: _Call) -> ServeResponse:
    """``GET /persons`` (rule 19 of rbe/orgme-contract, ADR-2027-01-01-uph)."""
    person_id = call.query_value("id")
    if not is_person_id(person_id):
        return _json_error(
            400, f"id must be a text of 1 to {MAX_PERSON_ID} characters."
        )
    document, error = _load_people(call.root)
    if error is not None and error.status == 404:
        # An archive without people.json links nobody.
        return _json_ok({"persons": []})
    if error is not None:
        return error
    assert document is not None
    return _json_ok({"persons": linked_persons(document, person_id)})


def _handle_people_post(
    root: Path, parsed, payload: dict, settings=None
) -> ServeResponse:
    document, error = _load_people(root)
    if error is not None:
        return error
    assert document is not None
    original = document
    path = parsed.path.rstrip("/") or "/"
    message = ""
    if path == "/api/people/ignore":
        document, message = ignore_name(document, str(payload.get("name") or ""))
    elif path == "/api/people/keep":
        address, extra = _payload_mailboxes(payload)
        document, message = keep_name(
            document,
            str(payload.get("name") or ""),
            address=address,
            addresses=extra,
        )
    elif path == "/api/people/merge":
        document, message = merge_names(
            document,
            str(payload.get("source") or payload.get("from") or ""),
            str(payload.get("target") or payload.get("into") or ""),
        )
    elif path == "/api/people/attach":
        address, extra = _payload_mailboxes(payload)
        document, message = attach_to_address(
            document,
            str(payload.get("name") or ""),
            address,
            display=str(payload.get("display") or ""),
            addresses=extra,
        )
    elif path == "/api/people/distinct":
        document, message = mark_distinct(document, str(payload.get("name") or ""))
    elif path == "/api/people/restore":
        document, message = restore_name(document, str(payload.get("name") or ""))
    elif path == "/api/people/detach":
        document, message = detach_alias(
            document,
            str(payload.get("name") or ""),
            str(payload.get("alias") or payload.get("address") or ""),
        )
    elif path == "/api/people/save":
        aliases = payload.get("aliases") or []
        if isinstance(aliases, str):
            aliases = [line.strip() for line in aliases.splitlines()]
        document, message = save_person(
            document,
            str(payload.get("name") or ""),
            aliases=[str(item) for item in aliases],
            address=str(payload.get("address") or ""),
            notes=str(payload.get("notes") or ""),
            display=str(payload.get("display") or ""),
        )
    elif path == "/api/people/link":
        person_id = payload.get(LINK_KEY)
        if not is_person_id(person_id):
            return _json_error(400, INVALID_ID)
        document, message = link_person(
            document, str(payload.get("name") or ""), str(person_id)
        )
    elif path == "/api/people/unlink":
        document, message = link_person(document, str(payload.get("name") or ""), "")
    elif path == "/api/people/status":
        document, message = set_status(
            document,
            str(payload.get("name") or ""),
            str(payload.get("status") or ""),
        )
    elif path == "/api/people/ignore-below":
        try:
            raw_threshold = payload.get("threshold", payload.get("mentions"))
            threshold = int(raw_threshold or 0)
        except (TypeError, ValueError):
            return _json_error(400, "threshold must be an integer.")
        if threshold < 1:
            return _json_error(400, "threshold must be at least 1.")
        before = document
        document, moved = ignore_below(
            document, indexed_mentions(root), threshold=threshold
        )
        _save(root, follow_people(before, document))
        rebuilt = _maybe_reindex(root, payload, settings)
        fresh, err = _load_people(root)
        if err is not None:
            return err
        assert fresh is not None
        return _json_ok(
            {
                "moved": moved,
                "reindexed": rebuilt,
                "state": _state_payload(root, fresh),
            }
        )
    else:
        return _json_error(404, "No such people action.")
    if message == NO_SUCH_PERSON:
        return _json_error(404, message)
    if message:
        return _json_error(400, message)
    _save(root, follow_people(original, document))
    rebuilt = _maybe_reindex(root, payload, settings)
    fresh, err = _load_people(root)
    if err is not None:
        return err
    assert fresh is not None
    return _json_ok({"reindexed": rebuilt, "state": _state_payload(root, fresh)})


def _handle_people_post_undoable(
    root: Path, parsed, payload: dict, settings=None
) -> ServeResponse:
    """A people write that answers with its own undo (bug 127, review RW9).

    The undo is a snapshot of the entries the write touched, read from the
    file before and after it inside the write lock; ``/api/people/restore``
    given ``{"undo": ...}`` puts them back exactly or refuses and writes
    nothing. Restore by ``name`` is unchanged.
    """
    before, error = _load_people(root)
    if error is not None:
        return error
    assert before is not None
    path = parsed.path.rstrip("/") or "/"
    if path == "/api/people/restore" and "undo" in payload:
        document, message = apply_undo(before, payload.get("undo"))
        if message:
            return _json_error(409, message)
        _save(root, document)
        rebuilt = _maybe_reindex(root, payload, settings)
        fresh, err = _load_people(root)
        if err is not None:
            return err
        assert fresh is not None
        return _json_ok({"reindexed": rebuilt, "state": _state_payload(root, fresh)})
    response = _handle_people_post(root, parsed, payload, settings)
    if response.status != 200:
        return response
    after, err = _load_people(root)
    if err is not None or after is None:
        return response
    return _json_ok({**json.loads(response.body), "undo": undo_snapshot(before, after)})


def _handle_query_get(root: Path) -> ServeResponse:
    path = root / SAVED_QUERIES_FILENAME
    document = load_queries_document(path)
    if document is None:
        return _json_error(
            409,
            "queries.json exists but is not readable JSON. Fix it by hand.",
        )
    names = sorted(str(name) for name in (document.get("queries") or {}))
    queries = {name: (document.get("queries") or {}).get(name) for name in names}
    return _json_ok({"names": names, "queries": queries})


def _handle_query_post(
    root: Path,
    parsed,
    payload: dict,
    *,
    near_miss_threshold: float,
    word_list: str = "",
) -> ServeResponse:
    """``word_list`` is the operator's setting (a local file); a request or a saved question never names one."""
    path = parsed.path.rstrip("/") or "/"
    if path == "/api/query/save":
        handle = canonical_name(str(payload.get("name") or ""))
        if handle is None:
            return _json_error(
                400,
                "Name must be lowercase letters, digits and hyphens.",
            )
        spec = spec_from_payload(
            payload.get("spec") if isinstance(payload.get("spec"), dict) else payload,
            near_miss_threshold=near_miss_threshold,
            limit=int(payload.get("limit") or 25),
        )
        refusal = date_refusal(spec) or combination_refusal(spec)
        if refusal:
            return _json_error(400, refusal)
        file_path = root / SAVED_QUERIES_FILENAME
        document = load_queries_document(file_path)
        if document is None:
            return _json_error(
                409,
                "queries.json exists but is not readable JSON. Fix it by hand.",
            )
        write_queries_document(file_path, put_query(document, handle, spec))
        return _json_ok({"name": handle})
    if path != "/api/query":
        return _json_error(404, "No such query action.")
    load_name = str(payload.get("load") or "")
    if load_name:
        handle = canonical_name(load_name) or load_name.strip().casefold()
        file_path = root / SAVED_QUERIES_FILENAME
        document = load_queries_document(file_path)
        if document is None:
            return _json_error(
                409,
                "queries.json exists but is not readable JSON. Fix it by hand.",
            )
        stored = get_payload(document, handle)
        if stored is None:
            return _json_error(404, f"No saved query named {handle!r}.")
        limit, offset = _page(payload)
        spec = spec_from_payload(
            stored,
            near_miss_threshold=near_miss_threshold,
            limit=limit,
            offset=offset,
            **_shown(payload),
        )
    else:
        limit, offset = _page(payload)
        spec = spec_from_payload(
            payload,
            near_miss_threshold=near_miss_threshold,
            limit=limit,
            offset=offset,
            **_shown(payload),
        )
    refusal = date_refusal(spec) or combination_refusal(spec)
    if refusal:
        return _json_error(400, refusal)
    spec = replace(spec, word_list=word_list)
    conn = open_index(root, quiet=True)
    if conn is None:
        return _json_error(404, index_unavailable(root))
    try:
        result = search(conn, spec)
    finally:
        conn.close()
    return _json_ok(render_json(result, spec))


def _page(payload: dict) -> tuple[int, int]:
    try:
        limit = max(1, int(payload.get("limit") or 25))
    except (TypeError, ValueError):
        limit = 25
    try:
        offset = max(0, int(payload.get("offset") or 0))
    except (TypeError, ValueError):
        offset = 0
    return limit, offset


def _shown(payload: dict) -> dict:
    """``passages`` and ``by_relevance``: invocation settings beside ``limit``, never saved."""
    shown: dict = {"by_relevance": bool(payload.get("by_relevance"))}
    # As `_page` reads limit: anything blank or unreadable is the default. 0 is
    # a real answer here (show none), so it is not read through ``or``.
    try:
        shown["passages"] = max(0, int(payload["passages"]))
    except (KeyError, TypeError, ValueError):
        pass
    return shown


def _handle_index_post(root: Path, settings=None) -> ServeResponse:
    """The Rebuild button and ``corpus index``'s twin; answers with the fresh state (bug 125)."""
    stats = _rebuild_index(root, settings)
    return _json_ok(
        {"units": stats.units, "events": stats.events, "index": index_freshness(root)}
    )


def _reanalyze_path(root: Path) -> Path:
    return root / REANALYZE_FILENAME


def _load_reanalyze(root: Path) -> tuple[dict | None, ServeResponse | None]:
    document = load_reanalyze_document(_reanalyze_path(root))
    if document is None:
        return None, _json_error(
            409,
            "reanalyze.json exists but is not readable JSON. Fix it by hand.",
        )
    return document, None


def _reanalyze_payload(document: dict) -> dict:
    return {"units": list_units(document)}


def _collect_paths(payload: dict) -> list[str]:
    paths: list[str] = []
    raw = payload.get("paths")
    if isinstance(raw, list):
        paths.extend(str(item) for item in raw)
    if payload.get("path"):
        paths.append(str(payload.get("path") or ""))
    return [item for item in paths if str(item).strip()]


def _handle_reanalyze_get(root: Path) -> ServeResponse:
    document, error = _load_reanalyze(root)
    if error is not None:
        return error
    assert document is not None
    return _json_ok(_reanalyze_payload(document))


def _handle_reanalyze_job(
    root: Path, payload: dict, settings, action: str
) -> ServeResponse:
    if settings is None:
        return _json_error(
            503,
            "corpus serve needs pipeline settings to convert or summarize.",
        )
    token = str(payload.get("path") or "")
    try:
        normalised = archive_relative_path(token)
    except ValueError as exc:
        return _json_error(400, str(exc))
    storage = _archive(root, settings)
    try:
        resolve_unit_dirs(storage, (normalised,))
    except AnnotationError as exc:
        return _json_error(404, str(exc))
    job = replace(settings, output_dir=Path(root), force=True)
    if action == "convert":
        import shlex

        from email_to_disk.convert.driver import (
            kept_hand_edited,
            kept_transcripts as kept_transcript_paths,
            run_extraction,
        )
        from email_to_disk.convert.speech import UnknownEngine

        # This runs inside the request, under the one write lock. Re-reading a
        # document takes seconds; re-transcribing a unit's voice notes takes
        # minutes and would hold every other write that long. So a transcript
        # that exists is kept unless the request asks for it again.
        retranscribe = payload.get("retranscribe") is True
        try:
            history = run_extraction(
                job, only_units=(normalised,), keep_transcripts=not retranscribe
            )
        except UnknownEngine as exc:
            return _json_error(400, str(exc))
        # Redo runs with force, which keeps a hand-edited sidecar (feature 41);
        # the browser is told so rather than left to assume it was replaced.
        kept = kept_hand_edited(history)
        kept_transcripts = len(kept_transcript_paths(history))
        notes: list[str] = []
        # Said first: the console that printed the reason is the server's, and
        # "Convert finished." over an unchanged file reads as a fresh result.
        failed = [record for record in history.records if record.status == "failed"]
        if failed:
            name = failed[0].source_path.rsplit("/", 1)[-1]
            more = f" (and {len(failed) - 1:,} more)" if len(failed) > 1 else ""
            notes.append(
                f"Could not convert {name}{more}: {failed[0].error_message or 'failed'}."
                f" What was there before is unchanged."
            )
        empty = [r for r in history.records if r.status == STATUS_NOTHING_FOUND]
        if empty:
            name = empty[0].source_path.rsplit("/", 1)[-1]
            more = f" (and {len(empty) - 1:,} more)" if len(empty) > 1 else ""
            notes.append(f"No text found in {name}{more}: {empty[0].error_message}.")
        if kept:
            files = "file" if len(kept) == 1 else "files"
            notes.append(
                f"Kept {len(kept)} hand-edited {files}; use convert --discard-edits"
                f" --unit {shlex.quote(normalised)} to replace"
                f" {'it' if len(kept) == 1 else 'them'}."
            )
        if kept_transcripts:
            transcripts = "transcript" if kept_transcripts == 1 else "transcripts"
            notes.append(
                f'Kept {kept_transcripts} {transcripts}; tick "Re-transcribe audio"'
                f" to have {'it' if kept_transcripts == 1 else 'them'} made again."
            )
        return _json_ok(
            {
                "path": normalised,
                "action": "convert",
                "found": history.total_found,
                "kept_hand_edited": kept,
                "kept_transcripts": kept_transcripts,
                "failed": len(failed),
                "message": " ".join(notes),
            }
        )
    from email_to_disk.analysis.pipeline import process_mailbox_timeline

    outcome = process_mailbox_timeline(job, only_units=(normalised,))
    if outcome.ended_because:
        return _json_error(503, f"Nothing was summarized. {outcome.ended_because}")
    if outcome.failed:
        return _json_error(
            500,
            "The unit could not be summarized. An earlier analysis is unchanged. "
            "The terminal running corpus serve says why.",
        )
    if outcome.unreadable:
        return _json_error(
            500,
            "Nothing was summarized. The analysis.json of this unit could not be "
            "read and is left as it is. The terminal running corpus serve says why.",
        )
    if outcome.unrendered:
        return _json_error(
            500,
            "The unit has a new analysis, but its unit_summary.md could not be "
            "written. Run corpus render to write it.",
        )
    return _json_ok({"path": normalised, "action": "summarize"})


def _handle_reanalyze_post(
    root: Path, parsed, payload: dict, settings
) -> ServeResponse:
    path = parsed.path.rstrip("/") or "/"
    if path == "/api/reanalyze/convert":
        return _handle_reanalyze_job(root, payload, settings, "convert")
    if path == "/api/reanalyze/summarize":
        return _handle_reanalyze_job(root, payload, settings, "summarize")
    document, error = _load_reanalyze(root)
    if error is not None:
        return error
    assert document is not None
    if path == "/api/reanalyze/remove":
        token = str(payload.get("path") or "")
        try:
            document = remove_unit(document, token)
        except ValueError as exc:
            return _json_error(400, str(exc))
        write_reanalyze_document(_reanalyze_path(root), document)
        return _json_ok(_reanalyze_payload(document))
    if path != "/api/reanalyze":
        return _json_error(404, "No such reanalyze action.")
    tokens = _collect_paths(payload)
    if not tokens:
        return _json_error(400, "path is required.")
    reason = str(payload.get("reason") or "")
    added = 0
    for token in tokens:
        before = len(list_units(document))
        try:
            document = add_unit(document, token, reason=reason)
        except ValueError as exc:
            return _json_error(400, str(exc))
        if len(list_units(document)) > before:
            added += 1
    write_reanalyze_document(_reanalyze_path(root), document)
    return _json_ok({"added": added, **_reanalyze_payload(document)})


def _window_count(value) -> int:
    if value is None or str(value).strip() == "":
        return 8
    try:
        return int(value)
    except (TypeError, ValueError):
        return 8


def _text_list(value) -> list[str]:
    """A body field that is a list of strings; anything else is no values."""
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if isinstance(item, str)]


def _handle_timeline_post(root: Path, payload: dict) -> ServeResponse:
    ordinal = payload.get("ordinal")
    ordinal_value = None
    if ordinal is not None and str(ordinal).strip() != "":
        try:
            ordinal_value = int(ordinal)
        except (TypeError, ValueError):
            return _json_error(400, "ordinal must be a number.")
    body = timeline_window(
        root,
        path=str(payload.get("path") or ""),
        ordinal=ordinal_value,
        month=str(payload.get("month") or ""),
        before=_window_count(payload.get("before")),
        after=_window_count(payload.get("after")),
        people=_text_list(payload.get("people")),
        group=str(payload.get("group") or ""),
        roles=_text_list(payload.get("roles")),
    )
    if body.get("error"):
        return _json_error(int(body.get("status") or 404), str(body["error"]))
    return _json_ok(body)


def _handle_annotate_post(root: Path, payload: dict, settings=None) -> ServeResponse:
    """Write a note, or with ``set_outcome`` set the outcome of a stored one.

    The date and the outcome are checked here by the same rule as
    ``corpus annotate`` (``archive.annotations``), whatever the form checked.
    ``set_outcome`` names the note by the path, file, quote, date and text the
    timeline handed the page, so it changes that one note and nothing else.
    """
    token = str(payload.get("path") or "")
    people = payload.get("with") or []
    if isinstance(people, str):
        people = [part.strip() for part in people.replace(";", ",").split(",")]
    try:
        unit_dir = find_unit_dir(_archive(root, settings), token)
        if payload.get("set_outcome"):
            note = set_annotation_outcome(
                unit_dir,
                source_file=str(payload.get("source_file") or ""),
                quote=str(payload.get("quote") or ""),
                outcome=str(payload.get("outcome") or ""),
                on=str(payload["on"]) if payload.get("on") is not None else None,
                note=str(payload["note"]) if payload.get("note") is not None else None,
            )
        else:
            note = add_annotation(
                unit_dir,
                source_file=str(payload.get("source_file") or ""),
                quote=str(payload.get("quote") or ""),
                note=str(payload.get("note") or ""),
                on=str(payload.get("on") or ""),
                medium=str(payload.get("medium") or "phone"),
                participants=[str(person) for person in people],
                outcome=str(payload.get("outcome") or ""),
            )
    except AnnotationError as exc:
        message = str(exc)
        status = 404 if message.startswith("No unit") else 400
        return _json_error(status, message)
    _refresh_notes(root, unit_dir, settings)
    return _json_ok(
        {
            "path": token,
            "source_file": note.source_file,
            "quote": note.quote,
            "note": note.note,
            "on": note.on,
            "medium": note.medium,
            "outcome": note.outcome,
        }
    )


def _handle_refile_post(root: Path, payload: dict, settings) -> ServeResponse:
    if settings is None:
        return _json_error(
            503,
            "corpus serve needs pipeline settings to refile a unit.",
        )
    token = str(payload.get("path") or "")
    register = str(payload.get("register") or "")
    try:
        result = refile_unit(replace(settings, output_dir=Path(root)), token, register)
    except RefileError as exc:
        return _json_error(exc.status, str(exc))
    return _json_ok(
        {
            "path": result.path,
            "register": result.register,
            "previous": result.previous,
            "summarized": result.summarized,
            "queued_redo": result.queued_redo,
            "note": result.note,
        }
    )


def _handle_correct_post(root: Path, payload: dict, settings=None) -> ServeResponse:
    """Correct, Hide, Restore or Undo one record (feature 41); then the index is brought up to date."""
    status, body = correct_record(_archive(root, settings), payload)
    if status != 200:
        return _json_error(
            status, str(body.get("error") or "Could not correct the record.")
        )
    _refresh_records(root, Path(root) / str(body["path"]), settings)
    return _json_ok(body)


def _static(name: str, directory: Path) -> ServeResponse:
    raw = (name or "").strip()
    if not raw or "/" in raw or "\\" in raw or raw in {".", ".."} or ".." in raw:
        return _json_error(404, "Not found.")
    path = (directory / raw).resolve()
    try:
        path.relative_to(directory.resolve())
    except ValueError:
        return _json_error(404, "Not found.")
    content_type = _STATIC_TYPES.get(path.suffix.lower())
    if content_type is None or not path.is_file():
        return _json_error(404, "Not found.")
    return ServeResponse(
        200,
        path.read_bytes(),
        content_type=content_type,
        extra_headers={"Cache-Control": "no-store"},
    )


def _app_page(login_address: str = "") -> ServeResponse:
    """The React page, or one plain page that names `make build` when it is not built.

    The page shows a link to the sign-out when it finds the address of the login service.
    """
    if (APP_DIR / "index.html").is_file():
        page = _static("index.html", APP_DIR)
        if not login_address:
            return page
        named = f'<meta name="login-service" content="{login_address}"></head>'
        return replace(page, body=page.body.replace(b"</head>", named.encode(), 1))
    return ServeResponse(
        200,
        _APP_NOT_BUILT.encode("utf-8"),
        content_type=_STATIC_TYPES[".html"],
        extra_headers={"Cache-Control": "no-store"},
    )


def _handle_overview_get(root: Path) -> ServeResponse:
    """What the page Overview shows. An archive with no index is not an error."""
    state = index_freshness(root)
    conn = open_index(root, quiet=True)
    if conn is None:
        return _json_ok({"has_index": False, "built_at": ""})
    document = load_people_document(people_path(root))
    disputes = load_disputes_document(root / DISPUTES_FILENAME)
    try:
        overview = archive_overview(conn, document, disputes)
    finally:
        conn.close()
    return _json_ok(
        {
            "has_index": True,
            "built_at": state["built_at"],
            **overview,
            "groups_problem": "" if document is not None else PEOPLE_UNREADABLE,
            "disputes_problem": "" if disputes is not None else DISPUTES_UNREADABLE,
        }
    )


#: POSTs that only read: a query and a timeline window. Every other POST writes
#: a file at the archive root, the index, or a unit.
_READ_ONLY_POSTS = frozenset({"/api/query", "/api/timeline"})

#: One writer at a time (review RW4). The server is threaded and nothing below
#: it serialised a write: concurrent people saves each read people.json, changed
#: it and wrote it back, so all but one were lost, and two index builds collided
#: on one temporary file. Reads stay concurrent. A long write - a summarize
#: started from Redo - makes the next write wait rather than race it.
_WRITE_LOCK = threading.Lock()

#: ``POST /jobs/{id}/stop`` changes no file of the archive that a request writes,
#: and it must not wait behind an index build.
JOB_STOP_PATH = re.compile(r"/jobs/(?P<id>[^/]+)/stop")
JOB_PATH = re.compile(r"/jobs/(?P<id>[^/]+)")

#: The writes that convert, summarize, move or file units, as the running import
#: does (ADR-2026-12-22-yzx). Every other write stays open during an import.
_WAITS_FOR_IMPORT = frozenset(
    {"/api/reanalyze/convert", "/api/reanalyze/summarize", "/api/refile"}
)


def _waits_for_import(path: str) -> bool:
    return path in _WAITS_FOR_IMPORT or IMPORT_DONE_PATH.fullmatch(path) is not None


def _takes_write_lock(method: str, path: str) -> bool:
    return (
        method == "POST"
        and path not in _READ_ONLY_POSTS
        and JOB_STOP_PATH.fullmatch(path) is None
    )


def dispatch(
    root: Path,
    request: ServeRequest,
    *,
    near_miss_threshold: float = 0.8,
    settings=None,
) -> ServeResponse:
    """One request, no socket. Tests call this; the HTTP wrapper calls this.

    ``HEAD`` is routed as ``GET``; the handler sends the headers and drops
    the body. A handler that raises still answers, with a 500 that names the
    exception's type and nothing from its message, which may quote the archive.
    """
    blocked = _gate(request)
    if blocked is not None:
        return blocked
    method = request.method.upper()
    routed = "GET" if method == "HEAD" else method
    parsed = urlparse(request.path)
    path = parsed.path.rstrip("/") or "/"
    route = dict(near_miss_threshold=near_miss_threshold, settings=settings)
    try:
        if _takes_write_lock(routed, path):
            with _WRITE_LOCK:
                if _waits_for_import(path) and JOBS.running() is not None:
                    return _json_error(
                        409,
                        "An import runs. Try again when it has ended, or stop it on "
                        "the page Import.",
                    )
                return _route(root, request, routed, parsed, path, **route)
        return _route(root, request, routed, parsed, path, **route)
    except Exception as exc:  # noqa: BLE001 - the connection must not just drop
        return _failed(method, exc)


def _failed(method: str, exc: Exception) -> ServeResponse:
    """The 500 of an unexpected exception: its type and place, never its message."""
    import traceback

    where = traceback.extract_tb(exc.__traceback__)[-1]
    name = type(exc).__name__
    print(
        f"corpus serve: {method} failed with {name} at {Path(where.filename).name}:{where.lineno}"
    )
    return _json_error(
        500,
        f"The workshop failed on this request ({name}); the terminal running "
        "corpus serve says where. Nothing from the request is in either message.",
    )


def _guarded(
    method: str, answer: Callable[[], ServeResponse | None]
) -> ServeResponse | None:
    """What the socket handler runs outside ``dispatch``, with the same catch-all."""
    try:
        return answer()
    except Exception as exc:  # noqa: BLE001 - the connection must not just drop
        return _failed(method, exc)


@dataclass(frozen=True)
class _Call:
    """What a route's handler gets: the request, where it goes, and its JSON body if it reads one."""

    root: Path
    request: ServeRequest
    parsed: object
    path: str
    near_miss_threshold: float
    settings: object
    payload: dict = field(default_factory=dict)

    def query_value(self, name: str) -> str:
        return self.query_values().get(name, "")

    def query_values(self) -> dict[str, str]:
        """Each query parameter with its first value."""
        return {name: values[0] for name, values in parse_qs(self.parsed.query).items()}


@dataclass(frozen=True)
class _Route:
    """One route: the method, the exact paths or the path prefixes it answers, and its handler.

    ``reads_body``: the handler gets the JSON body, read once in ``_route``. A
    body that is not a JSON object answers 400 before the handler runs.
    """

    method: str
    handle: Callable[[_Call], ServeResponse]
    paths: frozenset[str] = frozenset()
    prefixes: tuple[str, ...] = ()
    reads_body: bool = False

    def answers(self, method: str, path: str) -> bool:
        return method == self.method and (
            path in self.paths
            or (bool(self.prefixes) and path.startswith(self.prefixes))
        )


def _route(
    root: Path,
    request: ServeRequest,
    method: str,
    parsed,
    path: str,
    *,
    near_miss_threshold: float,
    settings,
) -> ServeResponse:
    """The first route of ``_ROUTES`` that answers ``method`` and ``path``, else 404."""
    for route in _ROUTES:
        if not route.answers(method, path):
            continue
        payload: dict = {}
        if route.reads_body:
            read, err = _read_json(request)
            if err is not None:
                return err
            assert read is not None
            payload = read
        return route.handle(
            _Call(root, request, parsed, path, near_miss_threshold, settings, payload)
        )
    return _json_error(404, "Not found.")


def _groups_post(call: _Call) -> ServeResponse:
    if call.path.startswith("/api/disputes/"):
        return _answer(change_disputes(call.root, call.path, call.payload))
    return _answer(change_groups(call.root, call.path, call.payload))


def _assistant_records_get(call: _Call) -> ServeResponse:
    word_list = call.settings.search.word_list if call.settings is not None else ""
    return _answer(records_answer(call.root, call.query_values(), word_list=word_list))


def _assistant_people_change(call: _Call, path: str, payload: dict) -> ServeResponse:
    """A change of people.json as the page People makes it, then the short answer.

    An index that can be read takes the change over at once, so the next search
    of the assistant knows it. Without one, no tool call builds the whole index.
    """
    conn = open_index(call.root, quiet=True)
    if conn is not None:
        conn.close()
    response = _handle_people_post_undoable(
        call.root,
        call.parsed._replace(path=path),
        {**payload, "reindex": conn is not None},
        call.settings,
    )
    return _answer(change_answer(response.status, json.loads(response.body)))


def _assistant_people_post(call: _Call) -> ServeResponse:
    """A change of people. An address goes to the person of that name, not to a second one."""
    path = call.path.replace("/assistant/", "/", 1)
    if path in ("/api/people/keep", "/api/people/attach"):
        document, error = _load_people(call.root)
        if error is not None:
            return error
        assert document is not None
        problem = address_problem(document, call.payload)
        if problem:
            return _json_error(400, problem)
        if not str(call.payload.get("address") or "") and path != "/api/people/keep":
            return _json_error(400, "address is required.")
        if is_person(document, call.payload.get("name")):
            path = "/api/people/keep"
    return _assistant_people_change(call, path, call.payload)


def _assistant_groups_post(call: _Call) -> ServeResponse:
    path = call.path.replace("/assistant/", "/", 1)
    return _answer(change_answer(*change_groups(call.root, path, call.payload)))


def _assistant_note_post(call: _Call) -> ServeResponse:
    storage = _archive(call.root, call.settings)
    named = note_for_record if call.path == "/api/assistant/note" else outcome_for_note
    status, body = named(storage, call.payload)
    if status != 200:
        return _json_ok(body, status)
    response = _handle_annotate_post(call.root, body, call.settings)
    if response.status != 200:
        return response
    written = json.loads(response.body)
    return _json_ok({"done": True, "number": note_number(storage, written)})


def _assistant_undo_post(call: _Call) -> ServeResponse:
    undo_id = str(call.payload.get("undo_id") or "")
    undo = stored_undo(undo_id)
    if undo is None:
        return _json_error(
            404,
            "No such change, or it is undone. corpus serve knows its last 20 until it ends.",
        )
    document, error = _load_people(call.root)
    if error is not None:
        return error
    assert document is not None
    problem = undo_problem(document, undo)
    if problem:
        return _json_error(409, problem)
    response = _assistant_people_change(call, "/api/people/restore", {"undo": undo})
    if response.status == 200:
        forget_undo(undo_id)
    return response


def _notes_outcome_post(call: _Call) -> ServeResponse:
    status, body = set_note_outcome(
        _archive(call.root, call.settings), call.root, call.payload
    )
    return _json_ok(body, status)


def _unit_get(call: _Call) -> ServeResponse:
    detail = unit_detail(_archive(call.root, call.settings), call.query_value("path"))
    if detail.get("error"):
        return _json_error(int(detail.get("status") or 404), str(detail["error"]))
    return _json_ok(detail)


def _query_post(call: _Call) -> ServeResponse:
    return _handle_query_post(
        call.root,
        call.parsed,
        call.payload,
        near_miss_threshold=call.near_miss_threshold,
        word_list=call.settings.search.word_list if call.settings is not None else "",
    )


def _import_post(call: _Call) -> ServeResponse:
    try:
        request = import_request(call.payload)
        run_import = prepare_import(call.root, request, call.settings)
        job = JOBS.start(call.root, import_steps(request), run_import)
    except ImportRefused as refused:
        return _json_error(refused.status, refused.message)
    return _json_ok({"id": job.id}, 202)


def _import_get(call: _Call) -> ServeResponse:
    """What the page Import needs to open: what can be imported here, and the last job."""
    job = JOBS.latest()
    return _json_ok(
        {**import_place().body(), "job": job.id if job is not None else None}
    )


def _job_get(call: _Call) -> ServeResponse:
    """``GET /jobs/{id}`` (rule 4 of rbe/orgme-contract)."""
    match = JOB_PATH.fullmatch(call.path)
    job = JOBS.find(match["id"]) if match else None
    if job is None:
        return _json_error(404, "This server knows no such job.")
    return _json_ok(job.body())


def _job_stop_post(call: _Call) -> ServeResponse:
    """``POST /jobs/{id}/stop``: the job ends after the item in work. 409 when it is over."""
    match = JOB_STOP_PATH.fullmatch(call.path)
    job = JOBS.find(match["id"]) if match else None
    if job is None:
        return _json_error(404, "This server knows no such job.")
    if not job.request_stop():
        return _json_error(409, "This job has ended already.")
    return _json_ok(job.body())


def _subsystem_import_post(call: _Call) -> ServeResponse:
    """``POST /import`` (rule 16 of rbe/orgme-contract, ADR-2026-12-18-65v)."""
    try:
        return _json_ok(start_import(call.root, call.payload), 201)
    except ImportProblem as problem:
        return _json_error(problem.status, problem.message)


def _subsystem_import_done(call: _Call) -> ServeResponse:
    """``POST /import/{id}/done``: files the record as one unit."""
    match = IMPORT_DONE_PATH.fullmatch(call.path)
    if match is None:
        return _json_error(404, "Not found.")
    try:
        return _json_ok(finish_import(call.root, match["id"], call.settings))
    except ImportProblem as problem:
        return _json_error(problem.status, problem.message)


def receive_upload(root: Path, request: ServeRequest, stream) -> ServeResponse:
    """``PUT /import/{id}/files/{name}``: the body goes to disk while it is read.

    The size cap of ``preflight`` does not apply: a video is larger than
    ``_MAX_BODY``, and the body is never held in memory. The socket handler
    calls this after the gate; ``dispatch`` calls it through ``_ROUTES``.
    """
    match = IMPORT_FILE_PATH.fullmatch(urlparse(request.path).path)
    if match is None:
        return _json_error(404, "Not found.")
    if _header(request, "Transfer-Encoding"):
        return _json_error(
            411, "Send the body with a Content-Length; a chunked body is not read."
        )
    try:
        receive_file(
            root,
            match["id"],
            unquote(match["name"]),
            _header(request, "Content-Length"),
            stream,
        )
    except ImportProblem as problem:
        return _json_error(problem.status, problem.message)
    return ServeResponse(204, b"")


def _file_get(call: _Call) -> ServeResponse:
    payload = unit_file(
        call.root, call.query_value("path"), _header(call.request, "Range")
    )
    if payload.get("error"):
        return _json_error(int(payload.get("status") or 404), str(payload["error"]))
    headers = {
        "Content-Disposition": str(payload.get("disposition") or "inline"),
        "Cache-Control": "no-store",
        # Never fall back to no policy: a result without one is still confined.
        "Content-Security-Policy": str(payload.get("csp") or FILE_CSP),
    }
    if payload.get("accept_ranges"):
        headers["Accept-Ranges"] = "bytes"
    content_type = str(payload.get("content_type") or "application/octet-stream")
    if payload.get("unsatisfiable"):
        headers["Content-Range"] = f"bytes */{payload['size']}"
        return ServeResponse(416, b"", content_type=content_type, extra_headers=headers)
    status = 200
    if payload.get("range"):
        start, end, size = payload["range"]
        headers["Content-Range"] = f"bytes {start}-{end}/{size}"
        status = 206
    return ServeResponse(
        status, payload["body"], content_type=content_type, extra_headers=headers
    )


def _webpage_get(call: _Call) -> ServeResponse:
    payload = webpage_file(
        call.root,
        call.query_value("path"),
        url=call.query_value("url"),
        form=call.query_value("form"),
        link_pass=call.request.link_pass,
    )
    if payload.get("error"):
        return _json_error(int(payload.get("status") or 404), str(payload["error"]))
    headers = {
        "Content-Disposition": str(payload.get("disposition") or "inline"),
        "Cache-Control": "no-store",
        "Content-Security-Policy": str(payload.get("csp") or FILE_CSP),
    }
    return ServeResponse(
        200,
        payload["body"],
        content_type=str(payload.get("content_type") or "application/octet-stream"),
        extra_headers=headers,
    )


#: The routes of rule 16 below ``/import/``.
IMPORT_DONE_PATH = re.compile(r"/import/(?P<id>[^/]+)/done")
IMPORT_FILE_PATH = re.compile(r"/import/(?P<id>[^/]+)/files/(?P<name>[^/]+)")


def _paths(*paths: str) -> frozenset[str]:
    return frozenset(paths)


#: Every route of the workshop, in the order they are tried. A prefix route
#: answers every path under it, so an exact route of the same method comes first.
_ROUTES: tuple[_Route, ...] = (
    _Route("GET", lambda call: _json_ok(health_body()), _paths("/health")),
    _Route("GET", lambda call: _json_ok(tool_list()), _paths("/tools")),
    _Route("GET", _linked_persons_get, _paths("/persons")),
    _Route("GET", _assistant_records_get, _paths("/api/assistant/records")),
    _Route(
        "GET",
        lambda call: _answer(unanswered_answer(call.root, call.query_values())),
        _paths("/api/assistant/unanswered"),
    ),
    _Route(
        "GET",
        lambda call: _answer(
            unit_answer(_archive(call.root, call.settings), call.query_values())
        ),
        _paths("/api/assistant/unit"),
    ),
    _Route(
        "GET",
        lambda call: _answer(
            text_answer(_archive(call.root, call.settings), call.query_values())
        ),
        _paths("/api/assistant/text"),
    ),
    _Route(
        "GET",
        lambda call: _answer(people_answer(call.root, call.query_values())),
        _paths("/api/assistant/people"),
    ),
    _Route(
        "GET",
        lambda call: _answer(assistant_groups_answer(call.root, call.query_values())),
        _paths("/api/assistant/groups"),
    ),
    _Route(
        "POST",
        _assistant_people_post,
        _paths(
            "/api/assistant/people/keep",
            "/api/assistant/people/ignore",
            "/api/assistant/people/merge",
            "/api/assistant/people/attach",
            "/api/assistant/people/detach",
        ),
        reads_body=True,
    ),
    _Route(
        "POST",
        _assistant_groups_post,
        _paths(
            "/api/assistant/groups/create",
            "/api/assistant/groups/delete",
            "/api/assistant/groups/member",
        ),
        reads_body=True,
    ),
    _Route(
        "POST",
        _assistant_note_post,
        _paths("/api/assistant/note", "/api/assistant/note-outcome"),
        reads_body=True,
    ),
    _Route(
        "POST",
        _assistant_undo_post,
        _paths("/api/assistant/undo"),
        reads_body=True,
    ),
    _Route("GET", lambda call: _app_page(call.request.login_address), paths=APP_PAGES),
    _Route(
        "GET", lambda call: _answer(groups_answer(call.root)), _paths("/api/groups")
    ),
    _Route(
        "POST",
        _groups_post,
        prefixes=("/api/groups/", "/api/disputes/"),
        reads_body=True,
    ),
    _Route("GET", lambda call: _json_ok(notes_answer(call.root)), _paths("/api/notes")),
    _Route("POST", _notes_outcome_post, _paths("/api/notes/outcome"), reads_body=True),
    _Route(
        "GET",
        lambda call: _answer(chronologies_answer(call.root)),
        _paths("/api/chronologies"),
    ),
    _Route(
        "GET",
        lambda call: _answer(chronology_answer(call.root, call.query_value("file"))),
        _paths("/api/chronology"),
    ),
    _Route(
        "POST",
        lambda call: _answer(write_draft(call.root, call.payload)),
        _paths("/api/chronology/draft"),
        reads_body=True,
    ),
    _Route(
        "POST",
        lambda call: _answer(save_text(call.root, call.payload)),
        _paths("/api/chronology/save"),
        reads_body=True,
    ),
    _Route(
        "GET",
        lambda call: _static(call.path.rsplit("/", 1)[-1], APP_DIR / "assets"),
        prefixes=("/app/assets/",),
    ),
    _Route(
        "GET", lambda call: _handle_overview_get(call.root), _paths("/api/overview")
    ),
    _Route("GET", lambda call: _json_ok(workshop_lookups()), _paths("/api/lookups")),
    _Route(
        "GET",
        lambda call: _json_ok(index_freshness(call.root)),
        _paths("/api/index/state"),
    ),
    _Route(
        "GET",
        lambda call: _handle_people_get(call.root, call.parsed),
        _paths("/api/people", "/api/people/queue", "/api/people/card"),
    ),
    _Route(
        "POST",
        lambda call: _handle_people_post_undoable(
            call.root, call.parsed, call.payload, call.settings
        ),
        prefixes=("/api/people/",),
        reads_body=True,
    ),
    _Route("GET", lambda call: _handle_query_get(call.root), _paths("/api/queries")),
    _Route("GET", _unit_get, _paths("/api/unit")),
    _Route("GET", _file_get, _paths("/api/file")),
    _Route("GET", _webpage_get, _paths(WEBPAGE_ROUTE)),
    _Route(
        "POST", _query_post, _paths("/api/query", "/api/query/save"), reads_body=True
    ),
    _Route(
        "POST",
        lambda call: _handle_index_post(call.root, call.settings),
        _paths("/api/index"),
    ),
    _Route("GET", _import_get, _paths("/api/import")),
    _Route("POST", _import_post, _paths("/api/import"), reads_body=True),
    _Route("GET", _job_get, prefixes=("/jobs/",)),
    _Route("POST", _job_stop_post, prefixes=("/jobs/",)),
    _Route("POST", _subsystem_import_post, _paths("/import"), reads_body=True),
    _Route("POST", _subsystem_import_done, prefixes=("/import/",)),
    _Route(
        "PUT",
        lambda call: receive_upload(
            call.root, call.request, BytesIO(call.request.body)
        ),
        prefixes=("/import/",),
    ),
    _Route(
        "GET", lambda call: _handle_reanalyze_get(call.root), _paths("/api/reanalyze")
    ),
    _Route(
        "POST",
        lambda call: _handle_reanalyze_post(
            call.root, call.parsed, call.payload, call.settings
        ),
        prefixes=("/api/reanalyze",),
        reads_body=True,
    ),
    _Route(
        "POST",
        lambda call: _handle_timeline_post(call.root, call.payload),
        _paths("/api/timeline"),
        reads_body=True,
    ),
    _Route(
        "POST",
        lambda call: _handle_annotate_post(call.root, call.payload, call.settings),
        _paths("/api/annotate"),
        reads_body=True,
    ),
    _Route(
        "POST",
        lambda call: _handle_refile_post(call.root, call.payload, call.settings),
        _paths("/api/refile"),
        reads_body=True,
    ),
    _Route(
        "POST",
        lambda call: _handle_correct_post(call.root, call.payload, call.settings),
        _paths("/api/correct"),
        reads_body=True,
    ),
)


def make_server(
    settings,
    host: str,
    port: int,
    tls_context,
    token: str = "",
    login: LoginGate | None = None,
):
    """The listening HTTPS server for an address ``listen_address`` already passed.

    Split from ``run_serve`` so a test can run the real handler on port 0.
    ``tls_context`` is ``serve.tls.server_context``; there is no plain HTTP
    (ADR-0020). The TLS handshake runs in the thread of the request, so a
    slow client does not hold the accept loop. With ``token``, every request
    needs it as a bearer token (ADR-2026-12-13-r22). With ``login``, a signed-in
    browser may go on too (ADR-0019).
    """
    import http.server
    import socket
    import socketserver
    import ssl
    import sys

    root = Path(settings.output_dir)
    threshold = float(settings.analysis.near_miss_threshold)

    class Handler(http.server.BaseHTTPRequestHandler):
        #: Seconds a client may stay silent. Without it, a client that opens a
        #: connection and sends nothing holds one thread until serve stops.
        timeout = CLIENT_TIMEOUT_SECONDS

        def log_message(self, format, *args):  # noqa: A002
            return

        def _answer(self, *, head: bool = False) -> None:
            request = ServeRequest(
                method=self.command,
                path=self.path,
                headers={str(k): str(v) for k, v in self.headers.items()},
                repeated_headers=_repeated_names(self.headers.keys()),
                required_token=token,
            )
            admitted = _guarded(self.command, lambda: admit(request, login))
            if isinstance(admitted, ServeResponse):
                # The unread body must not be parsed as the next request.
                self.close_connection = True
                self._write(admitted, head=head)
                return
            request = admitted
            if self.command == "PUT":
                self._receive(request)
                return
            # The gate and the size cap first; the body is read only after both.
            refused = _guarded(self.command, lambda: preflight(request))
            if refused is not None:
                # The unread body must not be parsed as the next request.
                self.close_connection = True
                self._write(refused, head=head)
                return
            length = int(_header(request, "Content-Length") or 0)
            body = self.rfile.read(length) if length > 0 else b""
            self._write(
                dispatch(
                    root,
                    replace(request, body=body),
                    near_miss_threshold=threshold,
                    settings=settings,
                ),
                head=head,
            )

        def _receive(self, request: ServeRequest) -> None:
            """A file upload of rule 16: streamed from the socket to disk, not buffered."""
            response = _guarded(
                "PUT",
                lambda: _gate(request) or receive_upload(root, request, self.rfile),
            )
            if response.status != 204:
                # A refused body may be unread; it must not be parsed as the next request.
                self.close_connection = True
            self._write(response)

        def _write(self, response: ServeResponse, *, head: bool = False) -> None:
            if isinstance(response.body, FileSpan) and not head:
                self._stream(response, response.body)
                return
            self._write_head(response)
            if not head:
                self.wfile.write(response.body)

        def _write_head(self, response: ServeResponse) -> None:
            self.send_response(response.status)
            for key, value in response_headers(response):
                self.send_header(key, value)
            self.end_headers()

        def _stream(self, response: ServeResponse, span: FileSpan) -> None:
            """Open the file before the status line, so a lost file is still a 404."""
            try:
                handle = span.path.open("rb")
            except OSError:
                self._write(_json_error(404, "The file cannot be read."))
                return
            sent = 0
            with handle:
                self._write_head(response)
                try:
                    for chunk in span.read(handle):
                        self.wfile.write(chunk)
                        sent += len(chunk)
                except (ConnectionError, ssl.SSLError):
                    raise  # the client left; ``handle_error`` says so in one line
                except OSError as exc:
                    print(f"corpus serve: a file stopped with {type(exc).__name__}")
            if sent != len(span):
                # Fewer bytes than Content-Length named: the connection cannot go on.
                self.close_connection = True

        def do_GET(self):  # noqa: N802
            self._answer()

        def do_POST(self):  # noqa: N802
            self._answer()

        def do_PUT(self):  # noqa: N802
            self._answer()

        def do_HEAD(self):  # noqa: N802
            # Headers as GET sends them, Content-Length included; no body.
            self._answer(head=True)

    class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
        daemon_threads = True
        allow_reuse_address = True
        address_family = socket.AF_INET6 if ":" in host else socket.AF_INET

        def process_request_thread(self, request, client_address):
            # What this thread prints is not the output of a running import.
            mark_server_thread()
            super().process_request_thread(request, client_address)

        def handle_error(self, request, client_address):
            # A client that speaks plain http, or does not trust the
            # certificate, ends in a failed handshake: one line, no traceback.
            error = sys.exc_info()[1]
            if isinstance(error, (ssl.SSLError, ConnectionError)):
                print(f"corpus serve: a TLS connection failed: {error}")
                return
            super().handle_error(request, client_address)

    # 127.0.0.1 is the default; ::1 is requested explicitly via --bind.
    server = Server((host, port), Handler)
    server.socket = tls_context.wrap_socket(
        server.socket, server_side=True, do_handshake_on_connect=False
    )
    return server


def _tls_context(folder: Path):
    """The TLS context of ``folder``, or exit 1 with the reason (ADR-0020)."""
    from email_to_disk.serve.tls import (
        CertificateNotReady,
        certificate_files,
        server_context,
    )

    try:
        cert, key = certificate_files(folder)
        context = server_context(cert, key)
    except CertificateNotReady as exc:
        print(str(exc))
        raise SystemExit(1) from None
    print(f"corpus serve: certificate {cert}")
    return context


def _tls_dir(raw_dir: str | None, subsystem_dir: Path | None) -> Path:
    """``tls/`` of ``ORGME_SUBSYSTEM_DIR`` (ADR-2026-12-13-r22), else ``--tls-dir`` or the default."""
    from email_to_disk.serve.tls import default_tls_dir

    if subsystem_dir is not None:
        return subsystem_dir / SUBSYSTEM_TLS_DIR
    return Path(raw_dir) if raw_dir else default_tls_dir()


def _login_gate(env) -> LoginGate | None:
    """The sign-in that ``ORGME_LOGIN_CLIENT_DIR`` turns on, or exit 1 with the reason."""
    try:
        service = login_service_from(dict(env))
    except ValueError as exc:
        print(str(exc))
        raise SystemExit(1) from None
    if service is None:
        return None
    return LoginGate(service, lambda line: print(f"corpus serve: {line}"))


def run_serve(settings, args=None) -> None:
    """``corpus serve``. Loopback HTTPS; writes people.json / queries.json / reanalyze.json / unit_metadata.json / annotations.json / corrections.json; import writes units."""
    from email_to_disk.serve.bind import (
        BindNotAllowed,
        DEFAULT_PORT,
        container_bind_is_open,
        bind_failure,
        default_bind_host,
        default_bind_port,
        listen_address,
    )

    raw_host = str(getattr(args, "bind_host", None) or default_bind_host())
    raw_port = getattr(args, "bind_port", None) if args is not None else None
    port = default_bind_port() if raw_port is None else raw_port
    # A server that did not start is a failed command (bug 135): exit 1, so a
    # script that starts the workshop does not go on as if it were listening.
    try:
        subsystem = subsystem_settings(dict(os.environ))
    except TokenFileRefused as exc:
        print(str(exc))
        raise SystemExit(1) from None
    if subsystem.archive_dir is not None:
        settings = replace(settings, output_dir=subsystem.archive_dir)
        raw_host, port = subsystem.listen_address
        print(f"corpus serve: the archive is {SUBSYSTEM_DIR_ENV}, HTTPS only.")
    try:
        host, port = listen_address(raw_host, port)
    except BindNotAllowed as exc:
        print(str(exc))
        raise SystemExit(1) from None
    raw_tls_dir = getattr(args, "tls_dir", None) if args is not None else None
    tls_context = _tls_context(_tls_dir(raw_tls_dir, subsystem.archive_dir))
    login = None if subsystem.archive_dir is not None else _login_gate(os.environ)
    if login is not None:
        print("corpus serve: a browser signs in at the login service.")
        if subsystem.token:
            print(f"corpus serve: a program sends the token of {TOKEN_FILE_ENV}.")
    elif subsystem.token:
        print(f"corpus serve: each request needs the bearer token of {TOKEN_FILE_ENV}.")
    try:
        httpd = make_server(
            settings, host, port, tls_context, token=subsystem.token, login=login
        )
    except OSError as exc:
        print(bind_failure(host, port, exc))
        raise SystemExit(1) from None
    display = f"[{host}]" if ":" in host and not host.startswith("[") else host
    print(f"corpus serve: https://{display}:{port}")
    if container_bind_is_open():
        print(
            "This is the port in the container. The browser uses the port that the "
            f"host publishes: https://127.0.0.1:{DEFAULT_PORT} with the launcher."
        )
    print(
        "Loopback only. Queue at / — query at /query — redo at /redo. Ctrl-C to stop."
    )
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
        if JOBS.leave():
            print("An import was running. Run it again for the rest.")
    finally:
        httpd.server_close()
