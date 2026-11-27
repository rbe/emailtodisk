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
FROM docker.io/library/python:3.13-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends nodejs media-types tesseract-ocr tesseract-ocr-deu tesseract-ocr-osd poppler-utils \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml README.md /pkg/
COPY src /pkg/src
RUN pip install --no-cache-dir --disable-pip-version-check --root-user-action=ignore \
    -e /pkg --group /pkg/pyproject.toml:dev "coverage==7.17.3"
