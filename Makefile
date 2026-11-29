# The Makefile of emailtodisk on project.mk, from the template of the
# r-python skill. .coveragerc comes from the same skill.
#
# make setup builds the image DEV_IMAGE from the Containerfile. The
# tests and the tools of this project run in that image through $(DEV).
# Ruff is the formatter and the linter. The tests are pytest functions,
# so pytest_cover.py of the r-project-report skill runs them for coverage
# and test-changed in place of the unittest scripts of that skill.
#
# The React page of `corpus serve` is in ui/. Node and npm run through
# $(NODE), which is Podman with ui/ as the working directory. Prettier,
# ESLint, the TypeScript compiler, and Vitest come from ui/package.json.
# make build writes the page to src/email_to_disk/serve/static/app/,
# which Git ignores. docs/adr/ADR-0014.md has the rules.
#
# make coverage first writes build/change.diff with CHANGE_DIFF of
# r-project-setup. It stages nothing. It adds each untracked file that
# Git does not ignore, so the real mail in Organized_Mailbox/ and
# .bench/ stays out, because .gitignore names both.
#
# The targets after the include that are marked "host" need a tool of
# the owner's machine. docs/adr/ADR-0013.md says which and why.

DEV_IMAGE ?= localhost/emailtodisk-dev:latest
DEV = podman run --rm $(PYTHON_USERNS) --user $(PYTHON_UID):$(PYTHON_GID) \
	-e HOME=/tmp -e PYTHONDONTWRITEBYTECODE=1 -e PYTHONPATH=/work/src \
	-v "$(CURDIR)":/work:Z -w /work $(DEV_IMAGE)
# Host mode (TOOLS=host of r-project-setup): the tests run in the .venv
# of `make host-setup` through uv, for a machine without Podman, such as
# a cloud session. RUFF comes from tools.mk of r-project-setup.
ifeq ($(value TOOLS),host)
DEV = env PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$(CURDIR)/src" uv run --frozen --with "coverage==$(COVERAGE_VERSION)" --
endif
RUFF_EXCLUDES = --exclude .claude --exclude apm_modules --exclude build --exclude docs --exclude .git --exclude .venv

# A fresh checkout has no ui/node_modules. The Node tools run from the
# locked dev dependencies, so each Node command installs them first.
NODE_DEPS = if [ ! -d ui/node_modules ]; then $(NODE) npm ci; fi

SETUP_CMD = podman build $(PODMAN_BUILD_ARGS) -t $(DEV_IMAGE) -f Containerfile . && $(NODE) npm ci
BUILD_CMD = $(NODE_DEPS) && $(NODE) npm run build
TEST_CMD = $(DEV) python3 -m pytest -q -p no:cacheprovider $(ARGS) && $(NODE_DEPS) && $(NODE) npm exec -- vitest run
INTEGRATION_CMD = true
FORMAT_CMD = $(RUFF) format --check $(RUFF_EXCLUDES) && $(NODE_DEPS) && $(NODE) npm exec -- prettier --check .
FORMAT_FIX_CMD = $(RUFF) format $(RUFF_EXCLUDES) && $(NODE_DEPS) && $(NODE) npm exec -- prettier --write .
LINT_CMD = $(RUFF) check $(RUFF_EXCLUDES) && $(NODE_DEPS) && $(NODE) npm exec -- eslint . && $(NODE) npm exec -- tsc --noEmit
# Vitest selects the tests of the React page from its module graph, so
# the changed-tests map of the r-project-report skill holds Python only.
TEST_CHANGED_CMD = $(DEV) python3 .claude/skills/r-project-report/scripts/pytest_cover.py changed; \
	page=$$(sed -n 's|^ui/\(src/.*\)$$|\1|p' build/coverage/changed.txt | tr '\n' ' '); \
	if [ -z "$$page" ]; then printf '%s\n' "test-changed: no file of the React page changed."; \
	else $(NODE_DEPS); $(NODE) npm exec -- vitest related --run $$page; fi
COVERAGE_CMD = set -eu; \
	$(DEV) python3 .claude/skills/r-project-report/scripts/pytest_cover.py cover; \
	REPORT=build/coverage/coverage.xml $(DIFF_COVER); \
	mv build/coverage/diff.md build/coverage/diff-python.md; \
	$(NODE_DEPS); \
	$(NODE) npm exec -- vitest run --coverage; \
	sed 's|^SF:|SF:ui/|' ui/coverage/lcov.info > build/coverage/lcov.info; \
	REPORT=build/coverage/lcov.info $(DIFF_COVER); \
	mv build/coverage/diff.md build/coverage/diff-ui.md; \
	cat build/coverage/diff-python.md build/coverage/diff-ui.md > build/coverage/diff.md

include .claude/skills/r-project-setup/project.mk
# The target python-tooling comes from python.mk of the r-python skill.
include .claude/skills/r-python/python.mk
# The target npm comes from node.mk of the r-node skill. $(NODE) here
# differs from node.mk in two points: the working directory is ui/, and
# PODMAN_NET_ARGS reaches the container.
NODE = podman run --rm $(PYTHON_USERNS) --user $(PYTHON_UID):$(PYTHON_GID) -e HOME=/tmp -e CI \
	-e npm_config_cache=/tmp/npm-cache -e npm_config_update_notifier=false \
	$(PODMAN_NET_ARGS) -v "$(CURDIR)":/work:Z -w /work/ui $(NODE_IMAGE)
include .claude/skills/r-node/node.mk
# Host mode: node.mk sets NODE to node and npm from PATH. This project
# runs them in ui/, so it replaces that NODE after the include.
ifeq ($(value TOOLS),host)
NODE = sh -c 'cd ui && exec env npm_config_update_notifier=false "$$0" "$$@"'
endif

# Project targets in Podman.

.PHONY: config testdata quote-stall test-ocr clean

# The CLI renders config.json from the settings defaults themselves. A
# template written out here would be a second copy of those defaults.
config: ## Write config.json from the settings defaults when it is missing
	$(DEV) python3 -m email_to_disk.cli config

# The synthetic mailbox lives under .bench/ in its own subdirectory:
# `rm -rf .bench` would wipe the prompt-benchmark records.
testdata: ## Build a synthetic mailbox into .bench/mailbox/ (no network, no real mail)
	@rm -rf .bench/mailbox
	@mkdir -p .bench
	$(DEV) python3 -c "from pathlib import Path; from tests.fixtures import build_mailbox; build_mailbox(Path('.bench/mailbox'))"

quote-stall: ## Build one nested-quote unit into .bench/quote-stall/
	@rm -rf .bench/quote-stall
	@mkdir -p .bench
	$(DEV) python3 -c "from pathlib import Path; from tests.fixtures import write_quote_stall_mailbox; write_quote_stall_mailbox(Path('.bench/quote-stall'))"

test-ocr: ## Run the Tesseract tests over a rendered page
	$(DEV) python3 -m pytest -q -p no:cacheprovider -m ocr --run-ocr

clean: ## Remove build artifacts, caches, and the host virtual environment
	@rm -rf .venv build dist *.egg-info src/*.egg-info
	@find . -type d -name "__pycache__" -exec rm -rf {} +

# Host targets. Each one needs the Keychain, the local model, whisper.cpp,
# or the files of the owner's machine, which a container does not reach.
# make host-setup creates the virtual environment that they use.

.PHONY: host-setup check-deps run diag probe test-asr test-model test-relations

host-setup: ## Host: create .venv with uv for the host targets
	uv sync

check-deps: ## Host: say which of ffmpeg, whisper-cli, ollama, tesseract, pdftoppm is installed
	@for tool in ffmpeg whisper-cli ollama tesseract pdftoppm; do \
	  if command -v "$$tool" > /dev/null 2>&1; then printf '  ok       %s\n' "$$tool"; else printf '  missing  %s\n' "$$tool"; fi; \
	done

run: ## Host: run corpus. Set ARGS to the command and its options
	uv run corpus $(ARGS)

diag: ## Host: write the redacted diagnostic bundle of this machine
	uv run corpus diag $(ARGS)

probe: ## Host: run a throwaway script against this project. Set F
	scripts/probe $(F)

test-asr: ## Host: transcribe synthesised speech. Set ASR_MODEL to a file or hf:ORG/NAME/FILE
	uv run pytest -q -rs -m asr --run-asr --asr-model="$(ASR_MODEL)"

test-model: ## Host: check what the local model extracts from the fact fixtures
	uv run pytest -q -m extraction_facts --run-model

test-relations: ## Host: check whether the local model confirms a known relation
	uv run pytest -q -m relation_facts --run-model
