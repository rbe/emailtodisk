.PHONY: help setup config run clean check-deps testdata quote-stall test test-ocr test-asr test-model test-relations diag probe

# Default target when running `make`
help:
	@echo "Available commands:"
	@echo "  make setup          - Create venv and install all dependencies via uv"
	@echo "  make config         - Initialize config.json from example if missing"
	@echo "  make run            - Execute the full email pipeline"
	@echo "  make check-deps     - Verify system dependencies (ffmpeg, whisper-cli, ollama, tesseract, poppler)"
	@echo "  make testdata       - Build a synthetic mailbox into .bench/mailbox/ (no network, no real mail)"
	@echo "  make quote-stall    - One nested-quote unit into .bench/quote-stall/ (not the testdata corpus)"
	@echo "  make test           - Hermetic suite (pytest -q; no network, no model, no OCR)"
	@echo "  make test-ocr       - Real Tesseract over a rendered page (needs tesseract + osd)"
	@echo "  make test-asr       - Real transcription of synthesised speech (ASR_MODEL=/path/to/ggml-model.bin or hf:ORG/NAME/FILE)"
	@echo "  make test-model     - What the local model extracts from the fact fixtures"
	@echo "  make test-relations - Whether tier 3 confirms a known answer (needs a local model)"
	@echo "  make clean          - Remove virtual environment and build artifacts"

# 1. Environment Setup
setup:
	@echo "==> Creating virtual environment and installing dependencies..."
	@uv venv
	@uv pip install -e .
	@echo "==> Setup complete! Run 'make config' or 'make run'."

# 2. Configuration Setup
#
# Delegates to the CLI, which renders the file from the settings defaults
# themselves. A template written out here would be a second copy of those
# defaults and would drift from them silently - as it did: it still offered a
# PASSWORD field long after passwords moved to the Keychain, and named five
# settings out of the twenty-nine that exist.
config:
	@uv run corpus config

# 3. System Dependency Check
check-deps:
	@echo "==> Checking system dependencies..."
	@which ffmpeg > /dev/null 2>&1 && echo "  [✓] ffmpeg installed" || echo "  [!] ffmpeg missing. Install with 'brew install ffmpeg'"
	@which whisper-cli > /dev/null 2>&1 && echo "  [✓] whisper.cpp installed" || echo "  [!] whisper.cpp missing (only needed to transcribe audio). Install with 'brew install whisper.cpp'"
	@which ollama > /dev/null 2>&1 && echo "  [✓] ollama installed" || echo "  [!] ollama missing. Install with 'brew install ollama'"
	@which tesseract > /dev/null 2>&1 && echo "  [✓] tesseract installed" || echo "  [!] tesseract missing. Install with 'brew install tesseract tesseract-lang'"
	@which pdftoppm > /dev/null 2>&1 && echo "  [✓] poppler installed" || echo "  [!] poppler missing. Install with 'brew install poppler'"

# 4. Pipeline Execution
run:
	@uv run corpus

# 5. Clean Environment
clean:
	@echo "==> Cleaning build artifacts and virtual environment..."
	@rm -rf .venv build dist *.egg-info src/*.egg-info
	@find . -type d -name "__pycache__" -exec rm -rf {} +
	@echo "==> Cleaned successfully."

# 6. Synthetic mailbox for a human dry-run (no network, no real mail).
# Lives under .bench/ so there is one generated-data root, but in its own
# subdirectory: `rm -rf .bench` would wipe prompt-benchmark records, and
# `rm -rf .bench/mailbox` must not. See README.md, Development.
testdata:
	@echo "==> Building a synthetic mailbox into .bench/mailbox/ (fully local, no network)..."
	@rm -rf .bench/mailbox
	@mkdir -p .bench
	@uv run python -c "from pathlib import Path; from tests.fixtures import build_mailbox; build_mailbox(Path('.bench/mailbox'))"
	@echo "==> Done. Browse it with: find .bench/mailbox -maxdepth 3"
	@echo "==> Point the pipeline at it, e.g.: uv run corpus convert --archive-dir .bench/mailbox"

quote-stall:
	@echo "==> Building the nested-quote unit into .bench/quote-stall/ (fully local, no network)..."
	@rm -rf .bench/quote-stall
	@mkdir -p .bench
	@uv run python -c "from pathlib import Path; from tests.fixtures import write_quote_stall_mailbox; write_quote_stall_mailbox(Path('.bench/quote-stall'))"
	@echo "==> Done. Summarize it with: uv run corpus summarize --archive-dir .bench/quote-stall --force --debug-payloads"

# 7. Tests. pytest's own output is the result: pass/fail counts, and a
# traceback for anything that failed. `make test` is hermetic; the three
# targets below opt into a machine or a model and take minutes.
test:
	uv run pytest -q $(ARGS)

test-ocr:
	uv run pytest -q -m ocr --run-ocr

# Local only: synthesises German speech on this machine and transcribes it.
test-asr:
	uv run pytest -q -rs -m asr --run-asr --asr-model="$(ASR_MODEL)"

test-model:
	uv run pytest -q -m extraction_facts --run-model

test-relations:
	uv run pytest -q -m relation_facts --run-model

diag:
	@uv run corpus diag $(ARGS)

probe:
	@scripts/probe $(F)
