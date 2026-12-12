# Pipeline rules

The rules of the pipeline stand once, in the skills `r-project-setup` (the Make contract) and `r-github-pipeline` (the GitHub contract, the publish rules with `AUTO_PUBLISH`, versions, cleanup, and retention). This file does not repeat them. It holds only the facts of this repository and its divergences.

## This repository

| | |
| --- | --- |
| Default branch | `main` |
| Toolchain | The tests run in the tool image `localhost/emailtodisk-tools:CHECKSUM` (`TOOL_IMAGE`), which `tool-image.mk` of `r-project-setup` builds from `tools/Containerfile` ([ADR-0013](adr/ADR-0013.md)). Ruff runs in its own image. The tools of the React page in `ui/` run in the image `node` of `r-node` ([ADR-0014](adr/ADR-0014.md)). |
| Jobs | `setup`, `build`, `test`, `publish-container` (manual), `report`, and `skills-update` (nightly) |
| Delivery | The container image `ghcr.io/rbe/emailtodisk` from the `Containerfile`, with a manual publish. The launcher that `make install` writes runs it. The repository has no package and no release. |
| Image | `corpus serve` on `0.0.0.0:8765` inside the container ([ADR-0019](adr/ADR-0019.md)), published on `127.0.0.1:8765` of the host, the archive at `/archive`. The `Containerfile` compiles nothing. `make build` writes the wheel with the React page inside and `requirements.txt` (locked runtime dependencies with hashes) to `build/dist`. `IMAGE_PREPARE` copies them with the `Containerfile` to `build/image-context`. The image installs `requirements.txt` with `--require-hashes` and the wheel with `--no-deps`. `make build` then runs `make image-ci`: it builds the image, runs the smoke check, and saves the tar. |

`setup` runs `make setup`. `build` runs `make build`, which writes the React page, the wheel, and `requirements.txt`, and then runs `make image-ci`. `publish-container` runs only when a person starts it with `workflow_dispatch`, because `AUTO_PUBLISH` stays unset. `test` runs `make editorconfig`, `make format`, `make lint`, `make test`, `make integration`, and `make coverage`. `make integration` is `true`, because the tests of the pipeline are pytest functions that `make test` runs. `report` is the last job.

No job calls a target that reaches a mailbox, the network, or the local model. The tests are hermetic and offline ([ADR-0001](adr/ADR-0001.md)), and `make testdata` builds a synthetic mailbox only on request ([ADR-0002](adr/ADR-0002.md)).

## Divergences

Each entry names the shared rule, what differs, and why. A toolchain difference belongs here.

- Rule: the smoke check of `container.mk` asks `https://127.0.0.1:PORT`. Here: the Makefile sets `SMOKE_CMD` to the same check over `http`, with the path `/api/overview` and the needle `has_index`. Why: `corpus serve` speaks plain HTTP and binds loopback only ([ADR-0001](adr/ADR-0001.md)).
- Rule: `make run` and `make stop` run the image when `RUN_IMAGE` is 1. Here: `RUN_IMAGE` is unset. Why: `make run` is the host target that runs any command of corpus ([ADR-0013](adr/ADR-0013.md)). The launcher of `make install` runs the image.
- Rule: `PORT` is 8080 inside an http image (R-115 of RalfSkills). Here: `PORT` and `HOST_PORT` are both 8447, the port of emailtodisk in `references/ports.md` (owner choice 2026-12-12). Why: serve compares the Origin of a request with the port that it listens on, so a different port on the host makes each write request fail.
- Rule: every Make target runs in a job or on a laptop in Podman. Here: nine targets run on the host (`run`, `diag`, `check-deps`, `probe`, `test-asr`, `test-model`, `test-relations`, `host-setup`, `install-omlx`), and no job calls them. Why: they need the Keychain, the local model, whisper.cpp, Homebrew, or the files of the machine of the owner ([ADR-0013](adr/ADR-0013.md)).
- Rule: the jobs after `setup` download the dependencies from the artifact `deps`. Here: the artifact holds `node_modules.tar`, and `make setup` writes it only when the variable `CI` is set. Why: a job on another machine does not have the packages that `make setup` installs. On a laptop the tar would only waste disk. The tool image is no part of the artifact: CI caches it as `TOOL_IMAGE_TAR`.
