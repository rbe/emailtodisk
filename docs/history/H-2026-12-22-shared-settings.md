---
id: H-2026-12-22-shared-settings
title: The Makefile uses the settings of RalfSkills v0.44.0
status: closed
adrs: [ADR-0013]
skills: [r-develop, r-github-pipeline, r-review, r-record]
roadmap: []
proposals: []
---

# The Makefile uses the settings of RalfSkills v0.44.0

## Plan

`r-plan` was not invoked: the owner chose the settings in the discussion of the divergences on 2026-12-22.

## Develop

The Makefile uses `NODE_SETUP`, `NODE_DEPS`, `COVERAGE_REPORTS`, `IMAGE_FROM_DIST`, and `HOST_TARGETS` in place of its own copies. Lines without effect are gone. `.editorconfig` follows the template. `make setup` needs no token and no Git, because the two OrgMe packages are public. `docs/pipeline-rules.md` lists no divergence.

## Review

`make setup` and `make gates` passed. The cloud session could not build the image, because its network blocks the package host

## Release

One pull request on `claude/project-thread-4ocdh8`.
