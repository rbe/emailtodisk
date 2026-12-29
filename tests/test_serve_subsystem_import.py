"""Rule 16 of rbe/orgme-contract: another subsystem hands a record over (ADR-2026-12-18-65v).

Most tests call ``dispatch`` with no socket. One sends a file larger than the
size cap of the JSON routes through the real handler on a loopback port.
"""

from __future__ import annotations

import json
import os
import socket
import ssl
import threading
import time
from urllib.parse import quote

from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.serve.http import _MAX_BODY, dispatch, make_server
from email_to_disk.serve.subsystem_import import (
    IMPORT_TTL_SECONDS,
    STAGING_DIR,
    is_plain_name,
    remove_stale_imports,
    unit_folder_name,
)
from email_to_disk.serve.tls import certificate_files, server_context
from tests.test_serve import _req

VIDEO = b"\x00\x01video bytes"
TRANSCRIPT = "Ein Satz über Bäume.".encode()
RECORD = {
    "source": "reelbox",
    "title": "Talk one",
    "files": [
        {"name": "Talk one [x].mp4", "size": len(VIDEO)},
        {"name": "Talk one [x].txt", "size": len(TRANSCRIPT)},
    ],
}


def _put(import_id: str, name: str, body: bytes, length: int | None = None):
    path = f"/import/{import_id}/files/{quote(name, safe='')}"
    size = len(body) if length is None else length
    request = _req("PUT", path, headers={"Content-Length": str(size)})
    from dataclasses import replace

    return replace(request, body=body)


def _start(root, record=RECORD) -> str:
    response = dispatch(root, _req("POST", "/import", record))
    assert response.status == 201, response.body
    return json.loads(response.body)["id"]


def _send_files(root, import_id: str) -> None:
    for name, body in (("Talk one [x].mp4", VIDEO), ("Talk one [x].txt", TRANSCRIPT)):
        response = dispatch(root, _put(import_id, name, body))
        assert (response.status, response.body) == (204, b"")


def test_an_import_files_the_record_as_one_unit_under_files_of_the_source(
    tmp_path, settings_for
):
    """id: ADR-2026-12-18-65v"""
    import_id = _start(tmp_path)
    _send_files(tmp_path, import_id)
    response = dispatch(
        tmp_path,
        _req("POST", f"/import/{import_id}/done"),
        settings=settings_for(tmp_path),
    )
    assert response.status == 200, response.body
    answer = json.loads(response.body)
    assert answer["title"] == "Talk one"
    assert answer["href"].startswith("unit?path=files%2Freelbox%2F")
    unit_dir = tmp_path / answer["href"].split("=", 1)[1].replace("%2F", "/")
    metadata = ArchiveStorage.load_unit_metadata(unit_dir, archive_root=tmp_path)
    copied = [(unit_dir / name).read_bytes() for name in metadata["documents"]]
    assert copied == [VIDEO, TRANSCRIPT]
    assert metadata["title"] == "Talk one"
    assert metadata["register"] == "knowledge"
    assert not (tmp_path / STAGING_DIR / import_id).exists()


def test_a_record_the_archive_holds_answers_its_unit_and_is_not_copied_again(
    tmp_path, settings_for
):
    """id: ADR-2026-12-18-65v"""
    hrefs = []
    for _ in range(2):
        import_id = _start(tmp_path)
        _send_files(tmp_path, import_id)
        response = dispatch(
            tmp_path,
            _req("POST", f"/import/{import_id}/done"),
            settings=settings_for(tmp_path),
        )
        hrefs.append(json.loads(response.body)["href"])
    assert hrefs[0] == hrefs[1]
    units = [path for path in (tmp_path / "files" / "reelbox").rglob("*.mp4")]
    assert len(units) == 1


def test_done_before_every_file_answers_409_and_names_the_missing_file(
    tmp_path, settings_for
):
    """id: ADR-2026-12-18-65v"""
    import_id = _start(tmp_path)
    dispatch(tmp_path, _put(import_id, "Talk one [x].mp4", VIDEO))
    response = dispatch(
        tmp_path,
        _req("POST", f"/import/{import_id}/done"),
        settings=settings_for(tmp_path),
    )
    assert response.status == 409
    assert "Talk one [x].txt" in json.loads(response.body)["error"]


def test_a_file_must_be_announced_and_have_the_announced_size(tmp_path):
    """id: ADR-2026-12-18-65v"""
    import_id = _start(tmp_path)
    assert dispatch(tmp_path, _put(import_id, "other.mp4", VIDEO)).status == 404
    assert dispatch(tmp_path, _put("f" * 32, "Talk one [x].mp4", VIDEO)).status == 404
    assert dispatch(tmp_path, _put("../x", "Talk one [x].mp4", VIDEO)).status == 404
    wrong = _put(import_id, "Talk one [x].mp4", VIDEO + b"!")
    assert dispatch(tmp_path, wrong).status == 400
    short = _put(import_id, "Talk one [x].mp4", VIDEO[:3], length=len(VIDEO))
    assert dispatch(tmp_path, short).status == 400
    unit = tmp_path / STAGING_DIR / import_id / "reelbox" / "Talk one"
    assert sorted(path.name for path in unit.iterdir()) == []


def test_an_announcement_needs_a_source_a_title_and_plain_file_names(tmp_path):
    """id: ADR-2026-12-18-65v"""
    bad = [
        {**RECORD, "source": "../x"},
        {**RECORD, "source": "manifest.json"},
        {**RECORD, "title": ""},
        {**RECORD, "files": []},
        {**RECORD, "files": [{"name": "a/b.mp4", "size": 1}]},
        {**RECORD, "files": [{"name": ".hidden", "size": 1}]},
        {**RECORD, "files": [{"name": "a.mp4", "size": -1}]},
        {**RECORD, "files": [{"name": "a.mp4", "size": True}]},
        {**RECORD, "files": [{"name": "a.mp4", "size": 1}] * 2},
        {**RECORD, "files": [{"name": f"{n}.mp4", "size": 1} for n in range(21)]},
    ]
    for record in bad:
        response = dispatch(tmp_path, _req("POST", "/import", record))
        assert response.status == 400, record
        assert json.loads(response.body)["error"]


def test_a_plain_name_has_no_folder_and_no_dot_at_the_start():
    """id: ADR-2026-12-18-65v"""
    assert is_plain_name("Talk [x].mp4")
    for name in ("", ".x", "a/b", "a\\b", "a\x00b", "x" * 256, 3):
        assert not is_plain_name(name)
    assert unit_folder_name("a/b: c") == "a_b_ c"
    assert unit_folder_name("...") == "import"


def test_an_import_that_is_not_done_is_deleted_after_one_hour(tmp_path):
    """id: ADR-2026-12-18-65v"""
    old = _start(tmp_path)
    young = _start(tmp_path)
    manifest = tmp_path / STAGING_DIR / old / "manifest.json"
    data = json.loads(manifest.read_text())
    data["announced"] = time.time() - IMPORT_TTL_SECONDS - 1
    manifest.write_text(json.dumps(data))
    remove_stale_imports(tmp_path, time.time())
    assert not (tmp_path / STAGING_DIR / old).exists()
    assert (tmp_path / STAGING_DIR / young).exists()


def test_the_live_server_streams_a_file_larger_than_the_json_cap(
    tmp_path, settings_for
):
    """id: ADR-2026-12-18-65v"""
    big = os.urandom(_MAX_BODY + 4096)
    record = {**RECORD, "files": [{"name": "big.mp4", "size": len(big)}]}
    import_id = _start(tmp_path, record)
    cert, key = certificate_files(tmp_path / "tls")
    server = make_server(
        settings_for(tmp_path), "127.0.0.1", 0, server_context(cert, key)
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = int(server.server_address[1])
    client = ssl.create_default_context(cafile=str(cert))
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=5) as raw:
            with client.wrap_socket(raw, server_hostname="127.0.0.1") as conn:
                conn.sendall(
                    f"PUT /import/{import_id}/files/big.mp4 HTTP/1.1\r\n"
                    f"Host: 127.0.0.1:{port}\r\nContent-Length: {len(big)}\r\n"
                    "Connection: close\r\n\r\n".encode()
                    + big
                )
                answer = b""
                while chunk := conn.recv(65536):
                    answer += chunk
    finally:
        server.shutdown()
        server.server_close()
    assert answer.split(b"\r\n", 1)[0].endswith(b"204 No Content")
    stored = tmp_path / STAGING_DIR / import_id / "reelbox" / "Talk one" / "big.mp4"
    assert stored.read_bytes() == big


def test_a_file_name_of_255_characters_is_received(tmp_path):
    """id: ADR-2026-12-18-65v"""
    name = "x" * 251 + ".mp4"
    record = {**RECORD, "files": [{"name": name, "size": len(VIDEO)}]}
    import_id = _start(tmp_path, record)

    response = dispatch(tmp_path, _put(import_id, name, VIDEO))

    assert response.status == 204, response.body
    unit = tmp_path / STAGING_DIR / import_id / "reelbox" / "Talk one"
    assert [path.name for path in unit.iterdir()] == [name]


def test_a_content_length_of_other_digits_is_refused(tmp_path):
    """``str.isdigit`` accepts ``²``, which ``int`` does not read.

    id: ADR-2026-12-18-65v
    """
    import_id = _start(tmp_path)
    request = _put(import_id, "Talk one [x].mp4", VIDEO)
    request.headers["Content-Length"] = "²"

    assert dispatch(tmp_path, request).status in {400, 411}
