---
id: H-2026-11-27-fix-wheel-build
title: pip install . builds a wheel
status: closed
adrs: [ADR-0014]
skills: [r-develop, r-review, r-release, r-python, emailtodisk-develop, r-security, r-privacy, r-ux-ui-design, r-api-design, r-observability, r-performance]
roadmap: [W-20]
proposals: []
---

# pip install . builds a wheel

## Plan

`r-plan` was not invoked: W-20 is a defect with a known expected behaviour, a wheel that builds.

## Develop

`pyproject.toml` drops the `force-include` of `serve/static/`, which `packages` already holds, and names the Git-ignored React build `serve/static/app/` under `artifacts`. One sentence in [ADR-0014](../adr/ADR-0014.md). `tests/test_packaging.py` reads the build table; it failed before the change.

## Review

Six gates passed. A wheel built in Podman with `pip wheel .` holds 13 files under `serve/static/`, each once, and `app/index.html` when the page was built; `corpus --help` ran from a venv that installed it. Check skills: no finding. Not run: host targets.

## Release

Ships with the merge of the pull request by the owner.
