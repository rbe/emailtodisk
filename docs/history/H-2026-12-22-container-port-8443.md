---
id: H-2026-12-22-container-port-8443
title: The container listens on 8443, the host publishes 8447, and make run starts the image
status: started
adrs: [ADR-0013, ADR-0019, ADR-0020, ADR-2026-12-13-r22]
skills: [r-develop, r-python, r-shell, r-security, r-record]
roadmap: [W-2026-12-22-548]
proposals: []
---

# The container listens on 8443, the host publishes 8447, and make run starts the image

## Plan

`r-plan` was not invoked. The owner approved the brief on 22 December 2026: the container listens on 8443 inside, the host port stays 8447, and `make run` starts the image as in the other projects. The Origin check compares the Origin with the `Host` header of the request, not with the listen port.

## Develop

- `serve/bind.py` and `serve/http.py`: the new Origin check. A repeated `Host`, `Origin`, or `Referer` header is refused. Without `--port`, serve in the image listens on `PORT`, else 8443. On the host it listens on 8447.
- `Makefile`: no `PORT` line, `RUN_IMAGE = 1`, `ARCHIVE_DIR = build/run-archive`. The host target `run` is now `corpus`.
- `Containerfile`: `EXPOSE 8443`.
- [ADR-0013](../adr/ADR-0013.md), [ADR-0019](../adr/ADR-0019.md), [ADR-0020](../adr/ADR-0020.md), README, and `docs/pipeline-rules.md` say the same.
- python: r-python for the Python files. shell: r-shell for the Make recipes.
- `ORGME_SUBSYSTEM_DIR` keeps port 8447, because rule 8 of the OrgMe contract fixes it.

## Review

Not invoked yet.

## Release

Not invoked yet.
