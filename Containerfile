# The product image of emailtodisk: `corpus serve`, the browser page and the
# timeline over an archive that the owner mounts at /archive.
#
# This file compiles nothing of the project. make build writes the tested
# output to build/dist: the wheel with the built React page inside
# (docs/adr/ADR-0014.md) and requirements.txt, the runtime dependencies of
# uv.lock with their hashes. container.mk copies this file and build/dist
# into build/image-context, which is the build context. The image holds the
# wheel that the tests ran against and never a second compile. It installs
# the dependencies from the lock with hashes, as tools/Containerfile does
# (docs/adr/ADR-0013.md), and the wheel without dependencies.
#
# The image imports and converts too (docs/adr/ADR-0019.md): Tesseract with
# German and English reads scans, and Poppler gives the pages of a PDF.
# whisper.cpp with ffmpeg transcribes audio on the CPU, because a container on
# a Mac reaches no GPU. The image holds no model: the speech model comes from
# the Hugging Face cache of the host, which is mounted read-only, and make
# speech-model fills that cache. The AI service of
# rbe/orgme-ai names the model that summarizes (docs/adr/ADR-0001.md). A
# folder to import from is mounted read-only.
#
# serve binds loopback only. The one exception is this image: it sets
# CORPUS_SERVE_CONTAINER=1 and binds 0.0.0.0 inside the container
# (docs/adr/ADR-0019.md). Podman publishes the port only on 127.0.0.1 of the
# host, so the page is reachable from this machine only. serve listens on PORT,
# else 8443, and the host publishes 8447. The Origin check of serve compares
# the Origin of a write with its Host header, so the two ports may differ.

ARG BASE_IMAGE=docker.io/library/python:3.13-slim
# One static ffmpeg for linux/amd64 and linux/arm64, as rbe/reelbox uses it. The
# Debian package pulls about 500 MB of shared libraries. Bump the version by
# hand: no apt security update reaches this binary.
ARG FFMPEG_VERSION=9.1

FROM docker.io/mwader/static-ffmpeg:${FFMPEG_VERSION} AS ffmpeg

# whisper.cpp publishes no image for linux/arm64, so this stage compiles the
# release. GGML_CPU_ALL_VARIANTS builds the CPU code once for each processor
# generation, and whisper-cli loads the best one when it starts. So one image
# is fast on a new processor and still runs on an old one. The last command
# transcribes with the test model of the release, which proves that
# whisper-cli finds and loads that code in its final folder.
FROM ${BASE_IMAGE} AS whisper
ARG WHISPER_VERSION=1.9.6
ARG WHISPER_SHA256=7ab15dc88022d2425ad94dcffd8abbf1b6d7018089b4e48d6b40780738e0b445
RUN apt-get update -qq > /dev/null \
    && apt-get install -y -qq --no-install-recommends cmake curl g++ make > /dev/null
WORKDIR /src
RUN curl -fsSL -o /tmp/whisper.tar.gz "https://codeload.github.com/ggml-org/whisper.cpp/tar.gz/refs/tags/v${WHISPER_VERSION}" \
    && echo "${WHISPER_SHA256}  /tmp/whisper.tar.gz" | sha256sum -c - \
    && tar xzf /tmp/whisper.tar.gz --strip-components=1 \
    && cmake -B build -DCMAKE_BUILD_TYPE=Release \
    -DGGML_NATIVE=OFF -DGGML_BACKEND_DL=ON -DGGML_CPU_ALL_VARIANTS=ON -DBUILD_SHARED_LIBS=ON \
    -DCMAKE_BUILD_WITH_INSTALL_RPATH=ON '-DCMAKE_INSTALL_RPATH=$ORIGIN' \
    -DWHISPER_BUILD_TESTS=OFF -DWHISPER_BUILD_SERVER=OFF > /dev/null \
    && variants=$(cmake --build build --target help | sed -n 's/^\.\.\. \(ggml-cpu-.*\)$/\1/p' | grep -v -e '-feats$') \
    && cmake --build build -j "$(nproc)" --target whisper-cli $variants > /dev/null \
    && mkdir /opt/whisper \
    && cp -P build/bin/whisper-cli build/bin/lib*.so* LICENSE /opt/whisper/ \
    && /opt/whisper/whisper-cli -m models/for-tests-ggml-tiny.bin -f samples/jfk.wav -np > /dev/null

FROM ${BASE_IMAGE}

# media-types gives /etc/mime.types, which the standard library reads when
# serve names the type of a file that it sends (tools/Containerfile). openssl
# writes the self-signed certificate of serve, which speaks HTTPS only
# (docs/adr/ADR-0020.md). libgomp1 runs the threads of whisper.cpp.
RUN apt-get update -qq > /dev/null \
    && apt-get install -y -qq --no-install-recommends libgomp1 media-types openssl tesseract-ocr tesseract-ocr-deu tesseract-ocr-osd poppler-utils > /dev/null \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ffmpeg /ffmpeg /usr/local/bin/
COPY --from=whisper /opt/whisper /opt/whisper
RUN ln -s /opt/whisper/whisper-cli /usr/local/bin/whisper-cli \
    && whisper-cli --version > /dev/null \
    && ffmpeg -hide_banner -version > /dev/null

COPY dist/ /tmp/dist/

RUN python -m venv /opt/venv \
    && /opt/venv/bin/pip install -q --no-cache-dir --disable-pip-version-check \
    --require-hashes -r /tmp/dist/requirements.txt \
    && /opt/venv/bin/pip install -q --no-cache-dir --disable-pip-version-check --no-deps /tmp/dist/*.whl \
    && rm -rf /tmp/dist

# The user is root in the container. Under rootless Podman that is the user
# who runs the container, so the mounted archive stays in the ownership of
# that user and serve can write people.json and the other files it manages.
# HF_HUB_CACHE is the mount of the Hugging Face cache of the host.
ENV PATH=/opt/venv/bin:$PATH \
    HF_HUB_CACHE=/var/cache/huggingface/hub \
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
