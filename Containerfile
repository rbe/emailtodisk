# The image that runs the tests and the tools of this project in Podman.
# make setup builds it. The source tree is mounted at /work at run time,
# and PYTHONPATH=/work/src puts the mounted package before the editable copy that
# pip installs here for its dependencies.
#
# Node runs the tests of the browser modules. Tesseract and Poppler run
# make test-ocr. media-types gives /etc/mime.types, which the standard
# library reads when `corpus serve` names the type of a file it sends. The
# name of an attachment with no file name does not read it
# (acquire/attachments.py, extension_for).
# coverage.py is the tool of make coverage.
#
# The dependencies come from uv.lock, with the versions and hashes that
# the lock file records. uv exports them, and pip installs them. pip then
# installs the package itself without dependencies. An install from the
# ranges of pyproject.toml took the newest versions instead: lxml 6.2.0
# broke 7 tests that read a .docx file. tests/test_lock_versions.py checks
# the installed versions against uv.lock (docs/adr/ADR-0013.md).
FROM docker.io/library/python:3.13-slim

COPY --from=ghcr.io/astral-sh/uv:0.11.32 /uv /usr/local/bin/uv

RUN apt-get update \
    && apt-get install -y --no-install-recommends nodejs media-types tesseract-ocr tesseract-ocr-deu tesseract-ocr-osd poppler-utils \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml uv.lock README.md /pkg/
COPY src /pkg/src
RUN uv export --project /pkg --frozen --group dev --no-emit-project --output-file /tmp/requirements.txt \
    && pip install --no-cache-dir --disable-pip-version-check --root-user-action=ignore \
    --require-hashes -r /tmp/requirements.txt \
    && pip install --no-cache-dir --disable-pip-version-check --root-user-action=ignore \
    --no-deps -e /pkg "coverage==7.17.3" \
    && rm /tmp/requirements.txt
