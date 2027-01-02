# The Makefile of argos on project.mk, from the template of the
# r-python skill. .coveragerc comes from the same skill.
#
# make setup builds the tool image from tools/Containerfile, through the
# ensure step of tool-image.mk of r-project-setup. $(TOOL_IMAGE) is that
# image, localhost/argos-tools:CHECKSUM. The tests and the tools of
# this project run in it through $(DEV), which is $(PYTHON) of
# r-project-setup with $(TOOL_IMAGE) as PYTHON_IMAGE. The Regelwerk
# scripts run in the same image, and every contract target builds or
# loads it first. CI caches it as TOOL_IMAGE_TAR.
# Ruff is the formatter and the linter. The tests are pytest functions,
# so pytest_cover.py of the r-project-report skill runs them for coverage
# and test-changed in place of the unittest scripts of that skill.
#
# The React page of `argos serve` is in ui/. Node and npm run through
# $(NODE) of r-node, which is Podman with ui/ as the working directory. Prettier,
# ESLint, the TypeScript compiler, and Vitest come from ui/package.json.
# make build writes the page to src/argos/serve/static/app/,
# which Git ignores. docs/adr/ADR-0014.md has the rules.
#
# make coverage first writes build/change.diff with CHANGE_DIFF of
# r-project-setup. It stages nothing. It adds each untracked file that
# Git does not ignore, so the real mail in Organized_Mailbox/ and
# .bench/ stays out, because .gitignore names both.
#
# The targets after the include that are marked "host" need a tool of
# the owner's machine. docs/adr/ADR-0013.md says which and why.

# The name of the image, the pod, the launcher, and the client folders. Without it, the name
# would come from the Git remote, which can still be the former name of the repository.
NAME ?= argos
PYTHON_IMAGE = $(TOOL_IMAGE)
# tools/Containerfile copies pyproject.toml and uv.lock from the repository
# root, so the root is the build context and both files count in the checksum.
TOOL_IMAGE_CONTEXT = .
TOOL_IMAGE_INPUTS = pyproject.toml uv.lock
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
# setup run on other machines, so NODE_SETUP of r-node packs the packages of
# ui/ into build/deps/node_modules.tar when the variable CI is set. The tool
# image does not travel in that directory: CI caches it as TOOL_IMAGE_TAR.
# NODE_DEPS of r-node unpacks the packages when ui/ has none. On a laptop
# there is no tar, so NODE_DEPS installs the locked dev dependencies.
SETUP_CMD = $(NODE_SETUP)
# make build writes the tested output to build/dist: the wheel of the project
# with the React page inside, and requirements.txt, the locked runtime
# dependencies with their hashes. The build backend is the only package
# outside uv.lock, so HATCHLING_VERSION pins it. The Containerfile compiles
# nothing of the project (docs/pipeline-rules.md).
HATCHLING_VERSION = 1.33.0
BUILD_CMD = set -eu; \
	$(NODE_DEPS); \
	$(NODE) npm run build; \
	rm -rf build/dist; \
	mkdir -p build/dist; \
	printf 'hatchling==%s\n' "$(HATCHLING_VERSION)" > build/hatchling-constraint.txt; \
	$(PYTHON_RUN) uv build --wheel --out-dir build/dist --build-constraints build/hatchling-constraint.txt .; \
	$(PYTHON_RUN) uv export --quiet --frozen --no-dev --no-emit-project --output-file build/dist/requirements.txt; \
	$(THIS_MAKE) --no-print-directory image-ci
# The check of @rbe/orgme-contract reads shared/openapi.json (docs/adr/ADR-2026-12-13-r22.md).
CONTRACT_CHECK_CMD = $(NODE) npm exec -- orgme-contract-check ../shared/openapi.json
# Vitest writes every test to this file, a path from ui/. The terminal shows only
# failed tests and the totals.
VITEST_REPORT = ../build/test-results/vitest.xml
TEST_CMD = $(DEV) -m pytest -q -p no:cacheprovider $(ARGS) && $(NODE_DEPS) && $(NODE) npm exec -- vitest run $(VITEST_ARGS) && $(CONTRACT_CHECK_CMD)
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
	else $(NODE_DEPS); $(NODE) npm exec -- vitest related --run $(VITEST_ARGS) $$page; fi
COVERAGE_CMD = set -eu; \
	$(DEV) .claude/skills/r-project-report/scripts/pytest_cover.py cover; \
	$(NODE_DEPS); \
	$(NODE) npm exec -- vitest run --coverage $(VITEST_ARGS) $(VITEST_COVERAGE_ARGS); \
	$(DIFF_COVER_ALL)
# diff-cover reads both reports. The paths in the lcov file are relative to ui/.
COVERAGE_REPORTS = build/coverage/coverage.xml build/coverage/ui/lcov.info@ui

# The targets that run a tool on the host (docs/adr/ADR-0013.md).
HOST_TARGETS = diag check-deps probe test-asr host-setup install-omlx

# The product image runs `argos serve` (Containerfile, docs/adr/ADR-0014.md).
# container.mk of r-github-pipeline supplies image, image-ci, publish-container,
# install, and uninstall from the settings below. Publish is manual: CI
# runs publish-container only on workflow_dispatch. There is no docs job
# (docs/pipeline-rules.md).
#
# serve binds loopback only, except in the image (docs/adr/ADR-0019.md). In the
# image it listens on PORT, which container.mk passes, else 8443. The host
# publishes HOST_PORT, 8447, on loopback. make run starts the image with the
# folder ARCHIVE_DIR at /archive, and make stop removes it. The launcher that
# make install writes runs the image too, and make argos below runs any command
# of argos in it.
PUBLISH_IMAGE = 1
IMAGE ?= ghcr.io/rbe/argos
HOST_PORT = 8447
RUN_IMAGE = 1
# Set with = for the same reason: an exported RUN_BIND must not publish the
# archive on the network, because serve has no login without the login service.
RUN_BIND = 127.0.0.1
# The archive of make run. The default is an empty folder below build/, so make
# run reads no real mail by surprise. It is set with = and not ?=, so an
# environment variable does not change it. Only the command line names another
# folder: make run ARCHIVE_DIR=/path/to/archive.
ARCHIVE_DIR = build/run-archive
# The folder that the page Import may read, mounted read-only at the path that
# it has on the host. Empty: the container sees no folder of the host.
IMPORT_DIR =
# The settings of make run, when the file exists.
CONFIG_FILE = config.json
# make run DEMO=1 starts the invented archive of make demo-data, with its files
# to import and its settings (docs/adr/ADR-0002.md). DEMO counts only on the
# command line. DEMO_DIR is the demo folder of rbe/orgme or build/demo here.
DEMO =
DEMO_DIR ?= build/demo
DEMO_PATH = $(abspath $(DEMO_DIR))
ifeq ($(DEMO),1)
ARCHIVE_DIR = $(DEMO_PATH)/orgme/argos
IMPORT_DIR = $(DEMO_PATH)/to-import/argos
CONFIG_FILE = $(DEMO_PATH)/argos-config.json
# Only the first Make checks, and make demo-data itself needs no demo data.
ifeq ($(MAKELEVEL)$(filter demo-data,$(MAKECMDGOALS)),0)
ifneq ($(shell test -f "$(CONFIG_FILE)" && echo yes),yes)
$(error The demo data is missing in $(DEMO_PATH). Run make demo-data first)
endif
endif
endif
# zsh, the shell of macOS, passes the ~ of ARCHIVE_DIR=~/folder as it stands.
home_path = $(patsubst ~/%,$(HOME)/%,$(1))
RUN_ARCHIVE = $(call home_path,$(ARCHIVE_DIR))
RUN_IMPORT = $(call home_path,$(IMPORT_DIR))
# The Hugging Face cache of this machine, found as convert/speech/hub_cache.py
# finds it, except that a variable of spaces only counts as set here. The shell
# variable hub holds its path. HUB_FIND leaves it empty when
# no such folder exists: then nothing is mounted. make speech-model fills it.
HUB_PATH = hub=$${HF_HUB_CACHE:-$${HUGGINGFACE_HUB_CACHE:-$${HF_HOME:-$${XDG_CACHE_HOME:-$${HOME:-}/.cache}/huggingface}/hub}}; \
	case $$hub in ("~/"*) hub=$$HOME/$${hub\#??} ;; esac
HUB_FIND = $(HUB_PATH); if [ -d "$$hub" ]; then hub=$$(cd "$$hub" && pwd); else hub=; fi
# The speech models go in read-only, at HF_HUB_CACHE of the Containerfile.
HUB_MOUNT = $${hub:+-v "$$hub:/var/cache/huggingface/hub:ro"}
RUN_PREPARE = $(HUB_FIND); $(TOKEN_CHECK); mkdir -p "$(RUN_ARCHIVE)"; \
	if [ -n "$(RUN_IMPORT)" ] && [ ! -d "$(RUN_IMPORT)" ]; then echo "run: IMPORT_DIR $(RUN_IMPORT) is no folder." >&2; exit 1; fi; \
	if [ -n "$(RUN_INTERACTIVE)" ]; then echo "run: RUN_INTERACTIVE starts no AI service, so there is no model." >&2; fi; \
	$(AI_FOLDERS); $(LOGIN_PREPARE); $(TOKEN_ONLY_WITH_LOGIN)
# The model comes from the AI service of rbe/orgme-ai, which stands beside argos in
# one pod (docs/adr/ADR-0001.md). make build and make image in the checkout of
# rbe/orgme-ai build AI_IMAGE. Without that image argos starts and has no model. The
# service writes its TLS key and one client folder for each app to AI_DATA_DIR. The
# container of argos mounts only its own client folder, read only. AI_SETTINGS_DIR holds
# the AI settings of the owner, and every copy of the service on this machine mounts it,
# so the label z is shared. On a Mac the service needs ORGME_PODMAN_MACHINE=1 to find a
# model server of the Mac.
AI_IMAGE ?= localhost/orgme-ai:local
AI_SETTINGS_DIR ?= $${XDG_CONFIG_HOME:-$$HOME/.config}/orgme-ai
AI_DATA_DIR ?= $${XDG_STATE_HOME:-$$HOME/.local/state}/orgme-ai/$(POD)
AI_FOLDERS = mkdir -p "$(AI_SETTINGS_DIR)" "$(AI_DATA_DIR)/clients/$(NAME)"; chmod 700 "$(AI_SETTINGS_DIR)" "$(AI_DATA_DIR)"
# The Podman arguments of the container of argos, and of the service.
AI_CLIENT_ARGS = -e ORGME_AI_CLIENT_DIR=/ai-client -v "$(AI_DATA_DIR)/clients/$(NAME):/ai-client:ro,z"
AI_SERVICE_ARGS = -e ORGME_SUBSYSTEM_DIR=/data -v "$(AI_DATA_DIR):/data:z" -v "$(AI_SETTINGS_DIR):/settings:z"
AI_ON_MAC = -e ORGME_PODMAN_MACHINE=1
POD_MEMBERS_CMD = printf '%s\n' "ai $(AI_IMAGE)"
POD_MEMBER_ARGS = $(AI_SERVICE_ARGS) $(if $(filter Darwin,$(shell uname -s)),$(AI_ON_MAC))
RUN_ARGS = -v "$$(cd "$(RUN_ARCHIVE)" && pwd):/archive:Z" \
	$(if $(RUN_IMPORT),-v "$$(cd "$(RUN_IMPORT)" && pwd):$$(cd "$(RUN_IMPORT)" && pwd):ro" -e "ARGOS_IMPORT_DIR=$$(cd "$(RUN_IMPORT)" && pwd)") \
	$(if $(wildcard $(CONFIG_FILE)),-v "$(abspath $(CONFIG_FILE)):/app/config.json:ro") \
	$(HUB_MOUNT) $(AI_CLIENT_ARGS) $(TOKEN_ARGS) $(LOGIN_ARGS)
# A program sends the token of ORGME_TOKEN_FILE. The variable names a file with mode 600
# by its absolute path (docs/adr/ADR-0019.md).
TOKEN_ARGS = $${ORGME_TOKEN_FILE:+-e ORGME_TOKEN_FILE=/api-token -v "$$ORGME_TOKEN_FILE:/api-token:ro,z"}
# A wrong file stops make run here, before it replaces the running pod.
TOKEN_CHECK = case "$${ORGME_TOKEN_FILE:-/}" in (/*) ;; (*) echo "ORGME_TOKEN_FILE must be an absolute path." >&2; exit 1 ;; esac; \
	if [ -n "$${ORGME_TOKEN_FILE:-}" ] && [ -z "$$(find "$$ORGME_TOKEN_FILE" -prune -type f -perm 600)" ]; then \
	echo "ORGME_TOKEN_FILE must name a file with mode 600." >&2; exit 1; fi
# With the image of the login service rbe/orgme-login, make run also starts that service,
# prints its sign-in link, and mounts the client folder of argos (docs/adr/ADR-0019.md).
# LOGIN_PREPARE sets the shell variable login_client, which LOGIN_ARGS reads in the same recipe.
LOGIN_IMAGE ?= localhost/orgme-login:local
LOGIN_STATE_DIR ?= $${XDG_STATE_HOME:-$$HOME/.local/state}/orgme-login
LOGIN_SERVICE = LOGIN_IMAGE="$(LOGIN_IMAGE)" LOGIN_STATE_DIR="$(LOGIN_STATE_DIR)" sh scripts/login-service.sh argos
LOGIN_PREPARE = login_client=$$($(LOGIN_SERVICE) "$(HOST_PORT)" 8447) || exit 1
# Without the sign-in, a token would lock the browser out, because a browser cannot send it.
TOKEN_ONLY_WITH_LOGIN = if [ -n "$${ORGME_TOKEN_FILE:-}" ] && [ -z "$$login_client" ]; then \
	echo "run: no login service, so ORGME_TOKEN_FILE is not used and serve asks nobody for a sign-in." >&2; ORGME_TOKEN_FILE=; fi
LOGIN_ARGS = $${login_client:+-e ORGME_LOGIN_CLIENT_DIR=/login-client -v "$$login_client:/login-client:ro,z"}
# An empty archive answers /api/overview with has_index false, and / is the
# React page. serve speaks https only (docs/adr/ADR-0020.md), as the HTTP
# smoke check of container.mk asks.
SMOKE_PATH = /api/overview
SMOKE_NEEDLE = has_index
SMOKE_PAGE_NEEDLE = id="root"
# The Containerfile compiles nothing of the project. container.mk copies it and build/dist
# into the image context.
IMAGE_FROM_DIST = 1
# The launcher mounts the archive at /archive: the folder of --archive-dir
# (or its alias --dir) when an argument names one, else IMAP_OUTPUT_DIR, else
# output_dir of config.json, as the CLI reads them, else ./Organized_Mailbox
# of the folder where the launcher runs. LAUNCH_PREPARE takes the folder out of the arguments and passes
# --archive-dir /archive in its place, because the path of the host does not
# exist in the container.
# --init lets Ctrl-C and podman stop end serve, which runs as process 1.
# It makes the folder first, and a relative path absolute, because Podman
# reads a relative source of -v as the name of a volume. The case patterns
# are written as (pattern): bash 3.2, the sh of macOS, reads the ) of
# pattern) inside $( ) as its end.
INSTALL_LAUNCHER = 1
# import-files and import-chat read a folder of the host: the folder of --from
# is mounted read-only at the path that it has on the host, so the archive
# records that path. nest --exports and import-url --cookies work the same way.
# A ~/ after = stays as typed in sh, so the lines replace it with HOME.
# Podman copies the IMAP variables only when the host sets them. ARGOS_IMPORT_DIR names such a folder for the page Import.
# None of these mounts has :Z, which would relabel the files of the owner.
# config.json of the folder where the launcher runs is mounted too, and the folder of --prompt-dir.
# A command that asks a model runs beside the AI service, and serve too, because
# its pages start such commands. LAUNCH_WITH_AI below ends the launcher then.
LAUNCH_PREPARE = $(HUB_FIND); archive=; import=$${ARGOS_IMPORT_DIR:-}; config=; reads=; mail=; prompts=; ai=; \
	case $${1:-serve} in (serve|summarize|relate|translate|budget|all) ai=1 ;; esac; \
	if [ -f config.json ]; then config=$$PWD/config.json; fi; \
	case $${1:-} in \
	(import-files|import|import-chat) reads=--from ;; \
	(import-url) reads=--cookies ;; \
	(nest) reads=--exports ;; \
	(import-imap|export|all) mail=1 ;; \
	(config) printf '%s\n' "argos: the container keeps no config.json. Run make config in the checkout." >&2; exit 1 ;; \
	esac; \
	n=$$\#; while [ "$$n" -gt 0 ]; do a=$$1; shift; n=$$((n - 1)); \
	if [ -n "$$reads" ]; then case $$a in ("$$reads="*) set -- "$${a\#*=}" "$$@"; n=$$((n + 1)); a=$$reads ;; esac; fi; \
	if [ "$$a" = "$$reads" ] && [ "$$n" -gt 0 ]; then \
	from=$$1; shift; n=$$((n - 1)); \
	case $$from in ("~/"*) from=$$HOME/$${from\#??} ;; esac; \
	if [ -d "$$from" ]; then import=$$(cd "$$from" && pwd); from=$$import; \
	elif [ -f "$$from" ]; then import=$$(cd "$$(dirname "$$from")" && pwd); from=$$import/$$(basename "$$from"); \
	if [ "$$reads" = --cookies ]; then import=$$from; fi; \
	else printf '%s\n' "argos: $$from does not exist." >&2; exit 1; fi; \
	set -- "$$@" "$$a" "$$from"; continue; fi; \
	case $$a in (--process|--unload) ai=1 ;; esac; \
	case $$a in \
	(--archive-dir|--dir) if [ "$$n" -gt 0 ]; then archive=$$1; shift; n=$$((n - 1)); set -- "$$@" "$$a" /archive; else set -- "$$@" "$$a"; fi ;; \
	(--archive-dir=*|--dir=*) archive=$${a\#*=}; set -- "$$@" "$${a%%=*}=/archive" ;; \
	(--prompt-dir) if [ "$$n" -gt 0 ]; then prompts=$$1; shift; n=$$((n - 1)); set -- "$$@" "$$a" /prompts; else set -- "$$@" "$$a"; fi ;; \
	(--prompt-dir=*) prompts=$${a\#*=}; set -- "$$@" --prompt-dir=/prompts ;; \
	(*) set -- "$$@" "$$a" ;; \
	esac; done; \
	if [ -z "$$archive$${IMAP_OUTPUT_DIR:-}" ] && [ -n "$$config" ]; then \
	archive=$$(sed -n 's/.*"output_dir"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' config.json); fi; \
	case $$archive in ("~/"*) archive=$$HOME/$${archive\#??} ;; esac; \
	if [ -n "$$import" ]; then \
	if [ -d "$$import" ]; then import=$$(cd "$$import" && pwd); \
	elif [ ! -f "$$import" ]; then printf '%s\n' "argos: $$import does not exist." >&2; exit 1; fi; fi; \
	case $$prompts in ("~/"*) prompts=$$HOME/$${prompts\#??} ;; esac; \
	if [ -n "$$prompts" ]; then \
	if [ -d "$$prompts" ]; then prompts=$$(cd "$$prompts" && pwd); \
	else printf '%s\n' "argos: $$prompts is not a folder." >&2; exit 1; fi; fi; \
	$(LAUNCH_WITH_AI)
LAUNCH_ARGS = --init -v "$$(d=$${archive:-$${IMAP_OUTPUT_DIR:-Organized_Mailbox}}; case $$d in (/*) ;; (*) d=$$PWD/$$d ;; esac; mkdir -p "$$d"; printf '%s' "$$d"):/archive:Z" $${import:+-v "$$import:$$import:ro" -e "ARGOS_IMPORT_DIR=$$import"} $${config:+-v "$$config:/app/config.json:ro"} $${prompts:+-v "$$prompts:/prompts:ro"} $(HUB_MOUNT) $${mail:+-e IMAP_PASS -e IMAP_USER -e IMAP_SERVER -e IMAP_FOLDER}
# Starts the AI service in a pod of its own for one run. The shell variable ai_pod
# names the pod, publish can hold the port of serve, and the end of the shell removes
# the pod. The service prints its address after it wrote the token of argos, so the
# loop waits for that line. make run uses the same folder: the service keeps a token
# that it finds, so both can run at the same time.
AI_POD_START = ai_pod=$(NAME)-ai-$$$$; mac=; if [ "$$(uname -s)" = Darwin ]; then mac=1; fi; \
	$(AI_FOLDERS); \
	trap 'podman pod rm -f "$$ai_pod" > /dev/null 2>&1 || true' EXIT; trap 'exit 129' HUP; trap 'exit 130' INT; trap 'exit 143' TERM; \
	podman pod create --name "$$ai_pod" $${publish:-} > /dev/null; \
	podman run -d --quiet --pod "$$ai_pod" --name "$$ai_pod-service" $${mac:+$(AI_ON_MAC)} $(AI_SERVICE_ARGS) "$(AI_IMAGE)" > /dev/null; \
	i=0; until podman logs "$$ai_pod-service" 2>&1 | grep -q " at https://"; do i=$$((i + 1)); \
	if [ "$$i" -gt 30 ]; then podman logs "$$ai_pod-service" >&2; printf '%s\n' "$(NAME): the AI service did not start." >&2; exit 1; fi; \
	sleep 1; done
AI_IMAGE_MISSING = the image $(AI_IMAGE) is missing. Run make build and make image in the checkout of rbe/orgme-ai.
# argos runs in the background, so a signal reaches this shell at once. Podman
# passes INT and TERM on to argos, and the loop waits until argos has ended.
LAUNCH_WITH_AI = if [ -n "$$ai" ]; then \
	if podman image exists "$(AI_IMAGE)"; then \
	publish=; if [ "$${1:-serve}" = serve ]; then publish="-p $(RUN_BIND):$(HOST_PORT):$(PORT)"; fi; \
	tty=-i; if [ -t 0 ] && { [ -t 1 ] || [ -n "$$mail" ]; }; then tty=-it; fi; \
	$(AI_POD_START); exec 3<&0; \
	podman run --rm --quiet $$tty --pod "$$ai_pod" $(AI_CLIENT_ARGS) -e "PORT=$(PORT)" $(LAUNCH_ARGS) "$$image" "$$@" <&3 & run=$$!; \
	trap ':' INT; trap 'kill -TERM "$$run" 2> /dev/null || true' TERM; \
	while :; do code=0; wait "$$run" || code=$$?; kill -0 "$$run" 2> /dev/null || break; done; \
	exit "$$code"; fi; \
	printf '%s\n' "$(NAME): there is no model, because $(AI_IMAGE_MISSING)" >&2; fi

# GitHub starts no job of this private repository when billing stops the
# account. make pull-request-merge then accepts the failed check runs, but
# only when all six gates passed here for the commit.
MERGE_WITHOUT_CI = 1

# After a push to the default branch passed, the CI job release-tag tags the
# version of this file, if it is higher than the newest v* tag.
TAG_VERSION_FILE = package.json

include .claude/skills/r-github-pipeline/sdlc.mk
# The target python-tooling comes from python.mk of the r-python skill.
include .claude/skills/r-python/python.mk
# The target npm comes from node.mk of the r-node skill. package.json is
# in ui/, so NODE_WORKDIR names that folder. In host mode node.mk makes
# $(NODE) change into ui/ of the project root.
NODE_WORKDIR = /work/ui
include .claude/skills/r-node/node.mk

# Project targets in Podman.

.PHONY: sign-in config testdata demo-data _demo-data quote-stall test-ocr test-model test-relations clean

# The tool image is PYTHON_IMAGE, so every $(PYTHON) of the skills needs it.
# The contract targets build or load it themselves. The targets of the
# next line are no contract targets, so they depend on tool-image. Host mode has no image.
toon check-docs test-ocr test-model test-relations: tool-image

sign-in: ## Print a new sign-in link of the login service
	@client=$$($(LOGIN_SERVICE) 8447 8447) || exit 1; \
	if [ -z "$$client" ]; then echo "sign-in: the image $(LOGIN_IMAGE) is missing. Without it, argos needs no sign-in." >&2; exit 1; fi

# The CLI renders config.json from the settings defaults themselves. A
# template written out here would be a second copy of those defaults.
config: ## Write config.json from the settings defaults when it is missing
	$(DEV) -m argos.cli config

# The synthetic mailbox lives under .bench/ in its own subdirectory:
# `rm -rf .bench` would wipe the prompt-benchmark records.
testdata: ## Build a synthetic mailbox into .bench/mailbox/ (no network, no real mail)
	@rm -rf .bench/mailbox
	@mkdir -p .bench
	$(DEV) -c "from pathlib import Path; from tests.fixtures import build_mailbox; build_mailbox(Path('.bench/mailbox'))"

# The demo folder is /demo in Podman and has its own path in host mode. make
# demo-data of rbe/orgme calls this target with its own DEMO_DIR.
DEMO_TARGET = $(if $(filter host,$(value TOOLS)),$(DEMO_PATH),/demo)
_demo-data: tool-image
_demo-data: PYTHON_RUN_ARGS += -v "$(DEMO_PATH)":/demo:Z
_demo-data:
	@mkdir -p "$(DEMO_PATH)"
	@$(DEV) -m tests.fixtures.demo_data "$(DEMO_TARGET)"

demo-data: ## Write an invented archive to DEMO_DIR (default build/demo). Then: make run DEMO=1
	@$(THIS_MAKE) --no-print-directory _demo-data

quote-stall: ## Build one nested-quote unit into .bench/quote-stall/
	@rm -rf .bench/quote-stall
	@mkdir -p .bench
	$(DEV) -c "from pathlib import Path; from tests.fixtures import write_quote_stall_mailbox; write_quote_stall_mailbox(Path('.bench/quote-stall'))"

.PHONY: bench

# The benchmark asks the model through the AI service, as test-model does. BASE
# names a commit whose src/ is measured in place of this checkout. Git writes
# that src/ below .bench/, which the container sees. The tool image has no Git,
# so BENCH_CODE carries the commit that the record names.
BASE =
bench: tool-image
bench: PYTHON_RUN_ARGS += -e BENCH_CODE
bench: ## Measure the prompts with the local model: ARGS="--label NAME", and BASE=COMMIT for older code
	@set -eu; \
	if [ -n "$(BASE)" ]; then \
	  BENCH_CODE=$$(git rev-parse --short --verify "$(BASE)^{commit}"); \
	  src=.bench/base-$$BENCH_CODE/src; \
	  mkdir -p build "$$src"; \
	  GIT_INDEX_FILE="$(CURDIR)/build/bench-base.index" git read-tree "$$BENCH_CODE:src"; \
	  GIT_INDEX_FILE="$(CURDIR)/build/bench-base.index" git checkout-index --all --force --prefix="$$src/"; \
	  set -- --src "$$src"; \
	else \
	  BENCH_CODE=$$(git rev-parse --short HEAD); \
	  if [ -n "$$(git status --porcelain -- src)" ]; then BENCH_CODE=$$BENCH_CODE-dirty; fi; \
	  set --; \
	fi; \
	export BENCH_CODE; \
	$(WITH_AI) $(DEV) scripts/bench_prompt.py "$$@" $(ARGS)

test-ocr: ## Run the Tesseract tests over a rendered page
	$(DEV) -m pytest -q -p no:cacheprovider -m ocr --run-ocr

# The AI service gives these three the local model (docs/adr/ADR-0001.md). In host
# mode the environment names a service that runs.
ifneq ($(value TOOLS),host)
test-model test-relations bench: PYTHON_RUN_ARGS += --pod "$$ai_pod" $(AI_CLIENT_ARGS)
WITH_AI = podman image exists "$(AI_IMAGE)" || { printf '%s\n' "$@: $(AI_IMAGE_MISSING)" >&2; exit 1; }; $(AI_POD_START);
endif

test-model: ## Check what the local model extracts from the fact fixtures
	@set -eu; $(WITH_AI) $(DEV) -m pytest -q -p no:cacheprovider -m extraction_facts --run-model

test-relations: ## Check whether the local model confirms a known relation
	@set -eu; $(WITH_AI) $(DEV) -m pytest -q -p no:cacheprovider -m relation_facts --run-model

# argos downloads no model (docs/adr/ADR-0006.md). This target does, when the
# owner types it: from huggingface.co into the cache of this machine, which
# rbe/reelbox uses too. A file that the cache holds is not loaded again.
SPEECH_MODELS = hf:ggerganov/whisper.cpp/ggml-large-v3-turbo.bin hf:ggml-org/whisper-vad/ggml-silero-v6.2.0.bin
HUGGINGFACE_HUB_VERSION = 2.8.0
# In Podman the cache is mounted at /hub. In host mode uv writes to it directly.
SPEECH_HUB = $(if $(filter host,$(value TOOLS)),$$hub,/hub)

.PHONY: speech-model

speech-model: tool-image
speech-model: PYTHON_RUN_ARGS += -v "$$hub:/hub"
speech-model: ## Download the speech models from huggingface.co (1.6 GB). SPEECH_MODELS names others
	@set -eu; $(HUB_PATH); mkdir -p "$$hub"; hub=$$(cd "$$hub" && pwd); \
	for model in $(SPEECH_MODELS); do \
	  case $$model in (hf:?*/?*/?*) ;; (*) printf '%s\n' "speech-model: $$model is not hf:ORG/NAME/FILE." >&2; exit 1 ;; esac; \
	  file=$${model#hf:}; org=$${file%%/*}; file=$${file#*/}; name=$${file%%/*}; file=$${file#*/}; \
	  printf '%s\n' "speech-model: $$file of $$org/$$name from huggingface.co"; \
	  $(PYTHON_RUN) env HF_HUB_CACHE="$(SPEECH_HUB)" HF_HUB_DISABLE_TELEMETRY=1 \
	    uv tool run --quiet --from "huggingface_hub==$(HUGGINGFACE_HUB_VERSION)" hf download "$$org/$$name" "$$file" > /dev/null; \
	done; \
	printf '%s\n' "speech-model: done. Name the models in the section extraction of config.json (README.md, Transcribing audio)."

clean: ## Remove build artifacts, caches, and the host virtual environment
	@rm -rf .venv build dist *.egg-info src/*.egg-info
	@find . -type d -name "__pycache__" -exec rm -rf {} +

.PHONY: argos

# The folders of the host come in as LAUNCH_PREPARE says. Only serve publishes
# a port. A terminal is passed on, because import-imap asks for the password,
# and without one the password would show while it is typed.
# Without Podman (TOOLS=host) uv runs argos on this machine.
argos: ## Run a command of argos in the image. Set ARGS to the command and its options
ifeq ($(value TOOLS),host)
	uv run argos $(ARGS)
else
	@set -eu; \
	podman image exists "$(LOCAL_IMAGE)" || { echo "argos: the image is missing. Run make build and make image." >&2; exit 1; }; \
	ARGOS_IMPORT_DIR="$(RUN_IMPORT)"; \
	image="$(LOCAL_IMAGE)"; set -- $(ARGS); \
	$(LAUNCH_PREPARE); \
	tty=-i; if [ -t 0 ] && { [ -t 1 ] || [ -n "$$mail" ]; }; then tty=-it; fi; \
	port=; if [ "$${1:-serve}" = serve ]; then port="-p $(RUN_BIND):$(HOST_PORT):$(PORT)"; fi; \
	podman run --rm --quiet $$tty $$port -e "PORT=$(PORT)" $(LAUNCH_ARGS) "$$image" "$$@"
endif

.PHONY: contract-check

# make test runs the same check (docs/adr/ADR-2026-12-13-r22.md).
contract-check: ## Check shared/openapi.json against the OrgMe subsystem contract
	@set -eu; $(NODE_DEPS); $(CONTRACT_CHECK_CMD)

# Host targets. Each one needs the Keychain, the whisper.cpp of the host, or the files of the
# owner's machine, which a container does not reach. make host-setup creates
# the virtual environment that they use. HOST_TARGETS above the include names
# them.

.PHONY: host-setup check-deps diag probe test-asr

host-setup: ## Host: create .venv with uv for the host targets
	uv sync

check-deps: ## Host: say which of ffmpeg, whisper-cli, ollama, tesseract, pdftoppm is installed
	@for tool in ffmpeg whisper-cli ollama tesseract pdftoppm; do \
	  if command -v "$$tool" > /dev/null 2>&1; then printf '  ok       %s\n' "$$tool"; else printf '  missing  %s\n' "$$tool"; fi; \
	done

diag: ## Host: write the redacted diagnostic bundle of this machine
	uv run argos diag $(ARGS)

probe: ## Host: run a throwaway script against this project. Set F
	scripts/probe $(F)

test-asr: ## Host: transcribe synthesised speech. Set ASR_MODEL to a file or hf:ORG/NAME/FILE
	uv run pytest -q -rs -m asr --run-asr --asr-model="$(ASR_MODEL)"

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
