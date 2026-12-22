# The product image of emailtodisk: `corpus serve`, the browser page and the
# timeline over an archive that the owner mounts at /archive.
#
# This file compiles nothing of the project. make build writes the tested
# output to build/dist: the wheel with the built React page inside
# (docs/adr/ADR-0014.md) and requirements.txt, the runtime dependencies of
# uv.lock with their hashes. IMAGE_PREPARE copies this file and build/dist
# into build/image-context, which is the build context. The image holds the
# wheel that the tests ran against and never a second compile. It installs
# the dependencies from the lock with hashes, as tools/Containerfile does
# (docs/adr/ADR-0013.md), and the wheel without dependencies.
#
# The image imports and converts too (docs/adr/ADR-0019.md): Tesseract with
# German and English reads scans, and Poppler gives the pages of a PDF. It
# holds no ffmpeg, no whisper.cpp, and no model, so it reads no audio and
# summarizes nothing by itself. A folder to import from is mounted read-only.
#
# serve binds loopback only. The one exception is this image: it sets
# CORPUS_SERVE_CONTAINER=1 and binds 0.0.0.0 inside the container
# (docs/adr/ADR-0019.md). Podman publishes the port only on 127.0.0.1 of the
# host, so the page is reachable from this machine only. serve listens on PORT,
# else 8443, and the host publishes 8447. The Origin check of serve compares
# the Origin of a write with its Host header, so the two ports may differ.

ARG BASE_IMAGE=docker.io/library/python:3.13-slim

FROM ${BASE_IMAGE}

# media-types gives /etc/mime.types, which the standard library reads when
# serve names the type of a file that it sends (tools/Containerfile). openssl
# writes the self-signed certificate of serve, which speaks HTTPS only
# (docs/adr/ADR-0020.md).
RUN apt-get update -qq > /dev/null \
    && apt-get install -y -qq --no-install-recommends media-types openssl tesseract-ocr tesseract-ocr-deu tesseract-ocr-osd poppler-utils > /dev/null \
    && rm -rf /var/lib/apt/lists/*

COPY dist/ /tmp/dist/

RUN python -m venv /opt/venv \
    && /opt/venv/bin/pip install -q --no-cache-dir --disable-pip-version-check \
    --require-hashes -r /tmp/dist/requirements.txt \
    && /opt/venv/bin/pip install -q --no-cache-dir --disable-pip-version-check --no-deps /tmp/dist/*.whl \
    && rm -rf /tmp/dist

# The user is root in the container. Under rootless Podman that is the user
# who runs the container, so the mounted archive stays in the ownership of
# that user and serve can write people.json and the other files it manages.
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    IMAP_OUTPUT_DIR=/archive \
    CORPUS_SERVE_CONTAINER=1

# /app is the working directory, where corpus looks for config.json.
WORKDIR /app
VOLUME /archive
EXPOSE 8443

# Arguments to the launcher replace CMD. serve therefore takes 0.0.0.0 from
# CORPUS_SERVE_CONTAINER and the port from PORT or 8443, not from CMD, so
# "serve --archive-dir /archive" listens where "serve" listens.
ENTRYPOINT ["corpus"]
CMD ["serve"]
