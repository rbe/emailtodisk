---
id: H-2026-12-11-image-from-build-output
title: The serve image holds the tested build output and compiles nothing
status: started
adrs: [ADR-0013, ADR-0014, ADR-0019]
skills: [r-develop, r-shell, r-github-pipeline, r-record]
roadmap: []
proposals: []
---

# The serve image holds the tested build output and compiles nothing

## Plan

The owner decided on 11 December 2026 that the image is built from tested artifacts, as rule R-202 of RalfSkills 0.34.0 says. Before, the `Containerfile` built the React page and the wheel in two stages. The divergences stay for the nine host targets of [ADR-0013](../adr/ADR-0013.md), the http smoke check, an unset `RUN_IMAGE`, `PORT` equal to `HOST_PORT`, and the artifact `deps`.

## Develop

`make build` builds the React page, then the wheel with the page inside in `build/dist` with `uv build --wheel` and a build constraint for hatchling 1.33.0, then exports the locked runtime requirements with hashes to `build/dist/requirements.txt`. `IMAGE_PREPARE` copies the `Containerfile` and `build/dist` into `build/image-context`. The `Containerfile` has one stage: it installs `requirements.txt` with `--require-hashes` and the wheel with `--no-deps`. `ENV`, `VOLUME`, `EXPOSE`, `ENTRYPOINT`, `CMD`, and `CORPUS_SERVE_CONTAINER=1` are unchanged, so [ADR-0019](../adr/ADR-0019.md) holds. `.containerignore` now names only the two files of `tools/Containerfile`. Language skill: r-shell for the Make recipe.

## Review

Not invoked yet.

## Release

Not invoked yet.
