# Pipeline rules

The rules of the pipeline stand once, in the skills `r-project-setup` (the Make contract) and `r-github-pipeline` (the GitHub contract, the publish rules with `AUTO_PUBLISH`, versions, cleanup, and retention). This file does not repeat them. It holds only the facts of this repository and its divergences.

## This repository

| | |
| --- | --- |
| Default branch | `main` |
| Toolchain | The tests run in the image `localhost/emailtodisk-dev` (`DEV_IMAGE`), which `make setup` builds from the `Containerfile` ([ADR-0013](adr/ADR-0013.md)). Ruff runs in its own image. The tools of the React page in `ui/` run in the image `node` of `r-node` ([ADR-0014](adr/ADR-0014.md)). |
| Jobs | `setup`, `build`, `test`, `report`, and `skills-update` (nightly) |
| Delivery | The merge only. The repository has no image, no package, and no release. |

`setup` runs `make setup`. `build` runs `make build`, which writes the React page. `test` runs `make editorconfig`, `make format`, `make lint`, `make test`, `make integration`, and `make coverage`. `make integration` is `true`, because the tests of the pipeline are pytest functions that `make test` runs. `report` is the last job.

No job calls a target that reaches a mailbox, the network, or the local model. The tests are hermetic and offline ([ADR-0001](adr/ADR-0001.md)), and `make testdata` builds a synthetic mailbox only on request ([ADR-0002](adr/ADR-0002.md)).

## Divergences

Each entry names the shared rule, what differs, and why. A toolchain difference belongs here.

- Rule: the job graph includes `publish-container` after `build` and `test`. Here: `ci.yml` has no `publish-container` job, `SDLC_JOBS` has none, and the Makefile sets no `IMAGE` and no `PUBLISH_IMAGE`. Why: the project ships with the merge only. It has no image to publish.
- Rule: the job graph includes `docs` beside `build` and `test`. Here: `SDLC_CI` has no `docs`, and the workflow has no `docs` job. Why: the project renders no docs. The documents are Markdown files.
- Rule: every Make target runs in a job or on a laptop in Podman. Here: eight targets run on the host (`run`, `diag`, `check-deps`, `probe`, `test-asr`, `test-model`, `test-relations`, `host-setup`), and no job calls them. Why: they need the Keychain, the local model, whisper.cpp, or the files of the machine of the owner ([ADR-0013](adr/ADR-0013.md)).
- Rule: the jobs after `setup` download the dependencies from the artifact `deps`. Here: the artifact holds the image tar `dev-image.tar` and `node_modules.tar`, and `make setup` writes them only when the variable `CI` is set. Why: the tests run in an image that `make setup` builds, and a job on another machine does not have it. On a laptop the tar would only waste disk.
