.PHONY: help setup config run clean check-deps testdata

# Default target when running `make`
help:
	@echo "Available commands:"
	@echo "  make setup       - Create venv and install all dependencies via uv"
	@echo "  make config      - Initialize config.json from example if missing"
	@echo "  make run         - Execute the full email pipeline"
	@echo "  make check-deps  - Verify system dependencies (ffmpeg, ollama)"
	@echo "  make testdata    - Build a synthetic mailbox into .testdata/ (no network, no real mail)"
	@echo "  make clean       - Remove virtual environment and build artifacts"

# 1. Environment Setup
setup:
	@echo "==> Creating virtual environment and installing dependencies..."
	@uv venv
	@uv pip install -e .
	@echo "==> Setup complete! Run 'make config' or 'make run'."

# 2. Configuration Setup
config:
	@if [ ! -f config.json ]; then \
		echo 'Creating config.json from template...'; \
		printf '{\n  "IMAP_SERVER": "imap.example.com",\n  "USERNAME": "your_email@example.com",\n  "PASSWORD": "your_app_password",\n  "FOLDER": "INBOX",\n  "OUTPUT_DIR": "./Organized_Mailbox"\n}\n' > config.json; \
		echo '==> Created config.json. Please edit it with your credentials.'; \
	else \
		echo '==> config.json already exists.'; \
	fi

# 3. System Dependency Check
check-deps:
	@echo "==> Checking system dependencies..."
	@which ffmpeg > /dev/null 2>&1 && echo "  [✓] ffmpeg installed" || echo "  [!] ffmpeg missing. Install with 'brew install ffmpeg'"
	@which ollama > /dev/null 2>&1 && echo "  [✓] ollama installed" || echo "  [!] ollama missing. Install with 'brew install ollama'"
	@which tesseract > /dev/null 2>&1 && echo "  [✓] tesseract installed" || echo "  [!] tesseract missing. Install with 'brew install tesseract tesseract-lang'"
	@which pdftoppm > /dev/null 2>&1 && echo "  [✓] poppler installed" || echo "  [!] poppler missing. Install with 'brew install poppler'"

# 4. Pipeline Execution
run:
	@uv run email-pipeline

# 5. Clean Environment
clean:
	@echo "==> Cleaning build artifacts and virtual environment..."
	@rm -rf .venv build dist *.egg-info src/*.egg-info
	@find . -type d -name "__pycache__" -exec rm -rf {} +
	@echo "==> Cleaned successfully."

# 6. Synthetic test data (no network, no real mailbox - see tests/fixtures/)
testdata:
	@echo "==> Building a synthetic mailbox into .testdata/ (fully local, no network)..."
	@rm -rf .testdata
	@uv run python -c "from pathlib import Path; from tests.fixtures import build_mailbox; build_mailbox(Path('.testdata'))"
	@echo "==> Done. Browse it with: find .testdata -maxdepth 3"
	@echo "==> Point the pipeline at it, e.g.: uv run convert-pdfs --dir .testdata"
