# The product image of emailtodisk: `corpus serve`, the browser page and the
# timeline over an archive that the owner mounts at /archive.
#
# Three stages. Each stage reads only files that Git holds, so make image
# gives the same result on every machine and never packs a stale build:
#   page     Node builds the React page of ui/ from ui/package-lock.json
#            (docs/adr/ADR-0014.md). The built page is not in Git and not
#            in the build context.
#   package  builds the wheel of the project with the page inside, then
#            installs the dependencies of uv.lock with their hashes, as
#            tools/Containerfile does (docs/adr/ADR-0013.md), and the wheel
#            without dependencies.
#   runtime  the Python base image and the virtual environment.
# The image holds no Tesseract, no Poppler, no ffmpeg, and no model. serve
# reads the archive and writes the files that it manages. Import, convert,
# and summarize on a listed unit need those tools and the local model of the
# owner's machine (docs/adr/ADR-0013.md), so they stay host work.
#
# serve binds loopback only. The one exception is this image: it sets
# CORPUS_SERVE_CONTAINER=1 and binds 0.0.0.0 inside the container
# (docs/adr/ADR-0019.md). Podman publishes the port only on 127.0.0.1 of the
# host, so the page is reachable from this machine only. The port is the same
# on both sides, because the Origin check of serve compares the port that it
# listens on.

ARG NODE_VERSION=24
ARG BASE_IMAGE=docker.io/library/python:3.13-slim
ARG HATCHLING_VERSION=1.33.0

FROM docker.io/library/node:${NODE_VERSION}-bookworm-slim AS page

# vite.config.ts writes to ../src/email_to_disk/serve/static/app of ui/.
WORKDIR /work/ui
COPY ui/package.json ui/package-lock.json ./
RUN npm ci
COPY ui/ ./
RUN npm run build

FROM ${BASE_IMAGE} AS package

ARG HATCHLING_VERSION

COPY --from=ghcr.io/astral-sh/uv:0.11.32 /uv /usr/local/bin/uv

COPY pyproject.toml uv.lock README.md /pkg/
COPY src/ /pkg/src/
COPY --from=page /work/src/email_to_disk/serve/static/app /pkg/src/email_to_disk/serve/static/app

# The runtime dependencies only, with the versions and hashes of uv.lock.
RUN uv export --project /pkg --frozen --no-dev --no-emit-project --output-file /tmp/requirements.txt \
    && python -m venv /opt/venv \
    && /opt/venv/bin/pip install --no-cache-dir --disable-pip-version-check \
    --require-hashes -r /tmp/requirements.txt

# The build backend is the only package outside uv.lock, so its version is
# pinned here. The wheel holds the built page (pyproject.toml, artifacts).
RUN pip install --no-cache-dir --disable-pip-version-check --root-user-action=ignore \
    "hatchling==${HATCHLING_VERSION}" \
    && pip wheel --no-cache-dir --disable-pip-version-check --no-deps --no-build-isolation \
    --wheel-dir /wheels /pkg \
    && /opt/venv/bin/pip install --no-cache-dir --disable-pip-version-check --no-deps /wheels/*.whl

FROM ${BASE_IMAGE} AS runtime

# media-types gives /etc/mime.types, which the standard library reads when
# serve names the type of a file that it sends (tools/Containerfile).
RUN apt-get update \
    && apt-get install -y --no-install-recommends media-types \
    && rm -rf /var/lib/apt/lists/*

COPY --from=package /opt/venv /opt/venv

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
EXPOSE 8765

ENTRYPOINT ["corpus"]
CMD ["serve", "--bind", "0.0.0.0", "--port", "8765"]
