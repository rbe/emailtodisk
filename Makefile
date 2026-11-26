# The Makefile of emailtodisk on project.mk, from the template of the
# r-python skill. .coveragerc comes from the same skill.
#
# make setup builds the image DEV_IMAGE from the Containerfile. The
# tests and the tools of this project run in that image through $(DEV).
# Ruff is the formatter and the linter. The tests are pytest functions,
# so scripts/pytest_contract.py runs them for coverage and test-changed
# in place of the unittest scripts of the r-project-report skill.
#
# COVERAGE_CMD does not run `git add -N .` as the template does: the
# working copy of this project can hold real mail, and no recipe stages
# a path that nobody named. A new file counts in the diff after
# `git add <path>`.
#
# The targets after the include that are marked "host" need a tool of
# the owner's machine. docs/adr/ADR-0013.md says which and why.

DEV_IMAGE ?= localhost/emailtodisk-dev:latest
DEV = podman run --rm $(PYTHON_USERNS) --user $(PYTHON_UID):$(PYTHON_GID) \
	-e HOME=/tmp -e PYTHONDONTWRITEBYTECODE=1 -e PYTHONPATH=/work/src \
	-v "$(CURDIR)":/work:Z -w /work $(DEV_IMAGE)
RUFF_EXCLUDES = --exclude .claude --exclude apm_modules --exclude build --exclude docs --exclude .git --exclude .venv

SETUP_CMD = podman build $(PODMAN_BUILD_ARGS) -t $(DEV_IMAGE) -f Containerfile .
BUILD_CMD = true
TEST_CMD = $(DEV) python3 -m pytest -q -p no:cacheprovider $(ARGS)
INTEGRATION_CMD = true
FORMAT_CMD = podman run --rm -v "$(CURDIR)":/io:Z -w /io $(RUFF_IMAGE) format --check $(RUFF_EXCLUDES)
FORMAT_FIX_CMD = podman run --rm -v "$(CURDIR)":/io:Z -w /io $(RUFF_IMAGE) format $(RUFF_EXCLUDES)
LINT_CMD = podman run --rm -v "$(CURDIR)":/io:Z -w /io $(RUFF_IMAGE) check $(RUFF_EXCLUDES)
TEST_CHANGED_CMD = $(DEV) python3 scripts/pytest_contract.py changed
COVERAGE_CMD = set -eu; \
	base=$$(git merge-base HEAD origin/$(DEFAULT_BRANCH) 2>/dev/null || git merge-base HEAD $(DEFAULT_BRANCH) 2>/dev/null || git rev-parse -q --verify HEAD 2>/dev/null || git hash-object -t tree /dev/null); \
	git diff "$$base" > build/coverage/change.diff; \
	$(DEV) python3 scripts/pytest_contract.py cover; \
	REPORT=build/coverage/coverage.xml $(DIFF_COVER)

include .claude/skills/r-project-setup/project.mk

# Project targets in Podman.

.PHONY: python-tooling config testdata quote-stall test-ocr clean

# One target for the Python tooling, every step through Podman:
# .coveragerc and .editorconfig when missing, the ignore lines when
# missing, then make format-fix.
python-tooling: ## Set up .coveragerc, EditorConfig, and .gitignore, then format
	@set -eu; \
	if [ ! -f .coveragerc ]; then cp .claude/skills/r-python/templates/coveragerc .coveragerc; fi; \
	if [ ! -f .editorconfig ]; then cp .claude/skills/r-project-setup/templates/editorconfig .editorconfig; fi; \
	touch .gitignore; \
	for line in build/ __pycache__/ '*.pyc' .ruff_cache/ .venv/; do \
	  if ! grep -qx "$$line" .gitignore; then printf '%s\n' "$$line" >> .gitignore; fi; \
	done; \
	$(MAKE) --no-print-directory format-fix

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
