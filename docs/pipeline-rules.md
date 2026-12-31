# Pipeline rules

The rules of the pipeline stand once, in the skills `r-project-setup` (the Make contract) and `r-github-pipeline` (the GitHub contract, the publish rules with `AUTO_PUBLISH`, versions, cleanup, and retention). This file does not repeat them. It holds only the facts of this repository and its divergences.

## This repository

| | |
| --- | --- |
| Default branch | `main` |
| Toolchain | The tests run in the tool image `localhost/emailtodisk-tools:CHECKSUM` (`TOOL_IMAGE`), which `tool-image.mk` of `r-project-setup` builds from `tools/Containerfile` ([ADR-0013](adr/ADR-0013.md)). Ruff runs in its own image. The tools of the React page in `ui/` run in the image `node` of `r-node` ([ADR-0014](adr/ADR-0014.md)). |
| Jobs | `setup`, `build`, `test`, `release-tag`, `publish-container` (manual), `report`, and `skills-update` (nightly) |
| Delivery | The container image `ghcr.io/rbe/emailtodisk` from the `Containerfile`, with a manual publish. The launcher that `make install` writes runs it. The repository has no package and no release. |
| Image | `corpus serve` on `0.0.0.0:8443` inside the container ([ADR-0019](adr/ADR-0019.md)), published on `127.0.0.1:8447` of the host by the launcher and `make run`, the archive at `/archive`. The `Containerfile` compiles nothing of the project. It compiles the pinned release of whisper.cpp and copies a static ffmpeg ([ADR-0019](adr/ADR-0019.md)). `make build` writes the wheel with the React page inside and `requirements.txt` (locked runtime dependencies with hashes) to `build/dist`. `IMAGE_FROM_DIST` of `container.mk` copies them with the `Containerfile` to `build/image-context`. The image installs `requirements.txt` with `--require-hashes` and the wheel with `--no-deps`. `make build` then runs `make image-ci`: it builds the image and runs the smoke check. |

`setup` runs `make setup`. `build` runs `make build`, which writes the React page, the wheel, and `requirements.txt`, and then runs `make image-ci`. `publish-container` runs only when a person starts it with `workflow_dispatch`, because `AUTO_PUBLISH` stays unset. `test` runs `make editorconfig`, `make format`, `make lint`, `make test`, `make integration`, and `make coverage`. `make integration` is `true`, because the tests of the pipeline are pytest functions that `make test` runs. `report` is the last job.

No job calls a target that reaches a mailbox, the network, or the local model. The tests are hermetic and offline ([ADR-0001](adr/ADR-0001.md)), and `make testdata` builds a synthetic mailbox only on request ([ADR-0002](adr/ADR-0002.md)).

The artifact `deps` holds `node_modules.tar`. `make setup` writes it only when the variable `CI` is set, because a job on another machine does not have the packages that `make setup` installs. On a laptop the tar would only waste disk. The tool image is no part of the artifact: CI caches it as `TOOL_IMAGE_TAR`.

The version stands in `package.json` and `pyproject.toml`, and both have the same value. `TAG_VERSION_FILE` names `package.json`, so the job `release-tag` creates the tag `vX.Y.Z` after a merge that raises the version. When billing stops the jobs, the owner types `git pull` and `make release-tag` on `main`.

When billing stops the jobs, `MERGE_WITHOUT_CI = 1` lets `make pull-request-merge` merge after all six gates passed on this machine for that commit.

Six targets run on the host, and no job calls them. `HOST_TARGETS` in the `Makefile` names them, and [ADR-0013](adr/ADR-0013.md) says why.

## Divergences

None.
