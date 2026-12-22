---
id: H-2026-12-22-container-port-8443
title: The container listens on 8443, the host publishes 8447, and make run starts the image
status: closed
adrs: [ADR-0013, ADR-0019, ADR-0020, ADR-2026-12-13-r22]
skills: [r-develop, r-review, r-python, r-shell, r-security, r-record]
roadmap: [W-2026-12-22-548]
proposals: []
---

# The container listens on 8443, the host publishes 8447, and make run starts the image

## Plan

`r-plan` was not invoked. The owner approved: port 8443 in the container, port 8447 on the host, and `make run` starts the image.

## Develop

The Origin check compares with the `Host` header, not with the listen port ([ADR-0019](../adr/ADR-0019.md)). `make run` mounts the empty folder `build/run-archive` unless `ARCHIVE_DIR` is given. The host target `run` is now `corpus`. With `ORGME_SUBSYSTEM_DIR`, serve keeps port 8447.

## Review

`make gates` passed. `r-security` had 2 findings, both fixed: an exported `RUN_BIND` could publish the port on the network, and a malformed `Host` passed without an Origin. Foreign origins got 403 from the running container. That image had a stand-in `Containerfile`, because apt was blocked. No browser test was run.

## Release

The merge of the branch `claude/project-thread-4ocdh8` into `main` ships this slice.
