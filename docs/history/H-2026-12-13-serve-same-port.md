---
id: H-2026-12-13-serve-same-port
title: The launcher serves an archive of --archive-dir on the same port as without arguments
status: started
adrs: [ADR-0019]
skills: [r-develop, r-python, r-shell, r-record]
roadmap: []
proposals: []
---

# The launcher serves an archive of --archive-dir on the same port as without arguments

## Plan

`r-plan` was not invoked. On 13 December 2026 the owner reported that `EmailToDisk serve --archive-dir DIR` printed `https://127.0.0.1:8765` and was not reachable, while `EmailToDisk` with no argument served on `0.0.0.0:8447`. The owner asked that serve always uses the same port.

Cause, read in the code: the arguments of the launcher replace the `CMD` of the image, and only `CMD` held `--bind 0.0.0.0 --port 8447`. Without them serve took its own defaults, `127.0.0.1` and 8765. The path of the host in `--archive-dir` also does not exist in the container.

## Develop

- `serve/bind.py`: `DEFAULT_PORT` is 8447. `default_bind_host` returns `0.0.0.0` when `CORPUS_SERVE_CONTAINER` is `1`, else `127.0.0.1`. `--bind` has no fixed default.
- `Containerfile`: `CMD ["serve"]`.
- `Makefile`: `LAUNCH_PREPARE` takes the folder of `--archive-dir` or `--dir` from the arguments, mounts it at `/archive`, and passes `--archive-dir /archive`.
- [ADR-0019](../adr/ADR-0019.md), README, and `docs/pipeline-rules.md` name port 8447 and the mount.

## Review

`TOOLS=host make gates` ran in a cloud session on 13 December 2026. The launcher ran under `bash --posix` and `dash` with a stand-in `podman`. `make launcher-check` under bash 3.2 and the image build did not run, because the cloud session has no Podman.
