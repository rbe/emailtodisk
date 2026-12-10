# The Makefile of emailtodisk on project.mk, from the template of the
# r-python skill. .coveragerc comes from the same skill.
#
# make setup builds the image DEV_IMAGE from the Containerfile. The
# tests and the tools of this project run in that image through $(DEV),
# which is $(PYTHON) of r-project-setup with DEV_IMAGE as PYTHON_IMAGE.
# The RalfSkills scripts run in the same image, so make setup comes first.
# Ruff is the formatter and the linter. The tests are pytest functions,
# so pytest_cover.py of the r-project-report skill runs them for coverage
# and test-changed in place of the unittest scripts of that skill.
#
# The React page of `corpus serve` is in ui/. Node and npm run through
# $(NODE) of r-node, which is Podman with ui/ as the working directory. Prettier,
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
PYTHON_IMAGE = $(DEV_IMAGE)
PYTHON_RUN_ARGS = -e HOME=/tmp
DEV = $(PYTHON)
# Host mode (TOOLS=host of r-project-setup): the tests run in the .venv
# of `make host-setup` through uv, for a machine without Podman, such as
# a cloud session. RUFF comes from tools.mk of r-project-setup.
ifeq ($(value TOOLS),host)
DEV = env PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$(CURDIR)/src" uv run --frozen --with "coverage==$(COVERAGE_VERSION)" -- python3
endif
RUFF_EXCLUDES = --exclude .claude --exclude apm_modules --exclude build --exclude docs --exclude .git --exclude .venv

# CI hand-over, the Deps blocks of .github/workflows/ci.yml. The jobs after
# setup run on other machines, so make setup packs what it built into
# build/deps/ when the variable CI is set: the image DEV_IMAGE as a tar, and
# the packages of ui/ as node_modules.tar. The target dev-image loads that
# tar when the machine has no DEV_IMAGE, and builds the image when there is
# no tar either. Each target that runs $(PYTHON) in CI needs it first, also
# toon, which setup runs before SETUP_CMD. NODE_DEPS unpacks the packages
# when ui/ has none. On a laptop there is no tar, so NODE_DEPS installs the
# locked dev dependencies.
DEV_IMAGE_TAR = build/deps/dev-image.tar
NODE_MODULES_TAR = build/deps/node_modules.tar
PACK_DEPS = if [ -n "$$CI" ]; then mkdir -p build/deps build/summaries && podman save -o $(DEV_IMAGE_TAR) $(DEV_IMAGE) && tar -cf $(NODE_MODULES_TAR) -C ui node_modules && printf '\# setup\n\nImage %s and ui/node_modules packed.\n' "$(DEV_IMAGE)" > build/summaries/setup.md; fi

# A fresh checkout has no ui/node_modules. The Node tools run from the
# locked dev dependencies, so each Node command installs or unpacks them first.
NODE_DEPS = if [ ! -d ui/node_modules ]; then if [ -f $(NODE_MODULES_TAR) ]; then tar -xf $(NODE_MODULES_TAR) -C ui; else $(NODE) npm ci; fi; fi

SETUP_CMD = podman build $(PODMAN_BUILD_ARGS) -t $(DEV_IMAGE) -f Containerfile . && $(NODE) npm ci && $(PACK_DEPS)
BUILD_CMD = $(NODE_DEPS) && $(NODE) npm run build
TEST_CMD = $(DEV) -m pytest -q -p no:cacheprovider $(ARGS) && $(NODE_DEPS) && $(NODE) npm exec -- vitest run
INTEGRATION_CMD = true
FORMAT_CMD = $(RUFF) format --check $(RUFF_EXCLUDES) && $(NODE_DEPS) && $(NODE) npm exec -- prettier --check .
FORMAT_FIX_CMD = $(RUFF) format $(RUFF_EXCLUDES) && $(NODE_DEPS) && $(NODE) npm exec -- prettier --write .
# NODE_TYPECHECK of r-node runs tsc --noEmit in NODE_WORKDIR, ui/.
TYPECHECK_PROJECTS = tsconfig.json
LINT_CMD = $(RUFF) check $(RUFF_EXCLUDES) && $(NODE_DEPS) && $(NODE) npm exec -- eslint . && $(NODE_TYPECHECK)
# Vitest selects the tests of the React page from its module graph, so
# the changed-tests map of the r-project-report skill holds Python only.
TEST_CHANGED_CMD = $(DEV) .claude/skills/r-project-report/scripts/pytest_cover.py changed; \
	page=$$(sed -n 's|^ui/\(src/.*\)$$|\1|p' build/coverage/changed.txt | tr '\n' ' '); \
	if [ -z "$$page" ]; then printf '%s\n' "test-changed: no file of the React page changed."; \
	else $(NODE_DEPS); $(NODE) npm exec -- vitest related --run $$page; fi
COVERAGE_CMD = set -eu; \
	$(DEV) .claude/skills/r-project-report/scripts/pytest_cover.py cover; \
	REPORT=build/coverage/coverage.xml $(DIFF_COVER); \
	mv build/coverage/diff.md build/coverage/diff-python.md; \
	$(NODE_DEPS); \
	$(NODE) npm exec -- vitest run --coverage; \
	sed 's|^SF:|SF:ui/|' ui/coverage/lcov.info > build/coverage/lcov.info; \
	REPORT=build/coverage/lcov.info $(DIFF_COVER); \
	mv build/coverage/diff.md build/coverage/diff-ui.md; \
	cat build/coverage/diff-python.md build/coverage/diff-ui.md > build/coverage/diff.md

# The pipeline jobs of .github/workflows/ci.yml. The project ships with the
# merge, so there is no publish job and no docs job (docs/pipeline-rules.md).
SDLC_JOBS = setup build test

include .claude/skills/r-github-pipeline/sdlc.mk
# The target python-tooling comes from python.mk of the r-python skill.
include .claude/skills/r-python/python.mk
# The target npm comes from node.mk of the r-node skill. package.json is
# in ui/, so NODE_WORKDIR names that folder. In host mode node.mk makes
# $(NODE) change into ui/ of the project root.
NODE_WORKDIR = /work/ui
include .claude/skills/r-node/node.mk

# Project targets in Podman.

.PHONY: dev-image config testdata quote-stall test-ocr clean

# DEV_IMAGE is PYTHON_IMAGE, so every $(PYTHON) of the skills needs it.
# A CI job after setup loads it from the deps artifact. Host mode has no image.
dev-image:
	@set -eu; \
	if [ "$(value TOOLS)" = host ] || podman image exists $(DEV_IMAGE); then exit 0; fi; \
	if [ -f $(DEV_IMAGE_TAR) ]; then podman load -q -i $(DEV_IMAGE_TAR); \
	else podman build $(PODMAN_BUILD_ARGS) -t $(DEV_IMAGE) -f Containerfile .; fi

toon check-docs test test-changed coverage: dev-image

# The CLI renders config.json from the settings defaults themselves. A
# template written out here would be a second copy of those defaults.
config: ## Write config.json from the settings defaults when it is missing
	$(DEV) -m email_to_disk.cli config

# The synthetic mailbox lives under .bench/ in its own subdirectory:
# `rm -rf .bench` would wipe the prompt-benchmark records.
testdata: ## Build a synthetic mailbox into .bench/mailbox/ (no network, no real mail)
	@rm -rf .bench/mailbox
	@mkdir -p .bench
	$(DEV) -c "from pathlib import Path; from tests.fixtures import build_mailbox; build_mailbox(Path('.bench/mailbox'))"

quote-stall: ## Build one nested-quote unit into .bench/quote-stall/
	@rm -rf .bench/quote-stall
	@mkdir -p .bench
	$(DEV) -c "from pathlib import Path; from tests.fixtures import write_quote_stall_mailbox; write_quote_stall_mailbox(Path('.bench/quote-stall'))"

test-ocr: ## Run the Tesseract tests over a rendered page
	$(DEV) -m pytest -q -p no:cacheprovider -m ocr --run-ocr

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

# oMLX, the model server for Apple silicon, from the Homebrew tap of its
# project. --with-grammar adds xgrammar. Without a working xgrammar, oMLX
# accepts a JSON schema and does not apply it (docs/backends.md). The
# formula repairs the xgrammar wheel in its post_install step. When oMLX
# is installed already, the target installs nothing and only tests
# xgrammar: the owner decided this on 8 December 2026.
OMLX_TAP = jundot/omlx
OMLX_TAP_URL = https://github.com/jundot/omlx
OMLX_GRAMMAR_CHECK = import json; from xgrammar import Grammar; Grammar.from_json_schema(json.dumps({"type": "object"})); print("xgrammar: compiles a JSON-schema grammar")

.PHONY: install-omlx

install-omlx: ## Host: install oMLX with xgrammar through Homebrew when it is missing, then test xgrammar
	@set -eu; \
	if ! command -v brew > /dev/null 2>&1; then echo "install-omlx: Homebrew (brew) is not installed."; exit 1; fi; \
	if brew list --formula omlx > /dev/null 2>&1; then \
	  echo "install-omlx: oMLX is installed. Nothing is installed, xgrammar is tested."; \
	else \
	  brew tap $(OMLX_TAP) $(OMLX_TAP_URL); \
	  brew install $(OMLX_TAP)/omlx --with-grammar; \
	fi; \
	omlx_python="$$(brew --prefix omlx)/libexec/bin/python"; \
	if "$$omlx_python" -c '$(OMLX_GRAMMAR_CHECK)'; then exit 0; fi; \
	echo "install-omlx: xgrammar does not load, so oMLX ignores the JSON schema."; \
	echo "  Run: brew postinstall omlx"; \
	echo "  If oMLX was installed without --with-grammar, run: brew reinstall $(OMLX_TAP)/omlx --with-grammar"; \
	exit 1
