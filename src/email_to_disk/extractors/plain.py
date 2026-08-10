"""Plain-text-ish attachments: .txt, .md, .csv, .html/.htm.

HTML goes through the project's own ``email_to_disk.html_text`` converter
rather than MarkItDown or an added dependency: it is already the converter
the exporter uses for HTML-only message bodies, so an HTML attachment and an
HTML body render identically, and it is pure standard library.

CSV goes through MarkItDown, which renders it as a Markdown table - much more
useful to a downstream language model than raw comma-separated lines.

``.md`` is registered here so a direct ``extract()`` call on a Markdown file
works, but note that mailbox *discovery* never yields ``.md`` files: a
generated sidecar and a genuine Markdown attachment are indistinguishable by
name, so all ``.md`` files inside the mailbox are treated as pipeline output
(see ``email_to_disk.storage.is_pipeline_output``).
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from email_to_disk.extractors.base import Extractor, ExtractionResult, read_text_file
from email_to_disk.extractors.engine import markitdown_engine
from email_to_disk.html_text import html_to_text

if TYPE_CHECKING:  # pragma: no cover - typing only
    from email_to_disk.settings import PipelineSettings

_HTML_SUFFIXES = (".html", ".htm")

class PlainTextExtractor(Extractor):
    name = "plain"
    suffixes = (".txt", ".md", ".csv", ".html", ".htm")

    def extract(self, path: Path, settings: "PipelineSettings") -> ExtractionResult:
        suffix = path.suffix.lower()

        try:
            if suffix == ".csv":
                text = self._extract_csv(path)
            elif suffix in _HTML_SUFFIXES:
                text = html_to_text(read_text_file(path))
            else:
                text = read_text_file(path)
        except Exception as e:
            return ExtractionResult.failure(self.name, f"Text extraction failed: {e}")

        if not text.strip():
            return ExtractionResult.failure(self.name, "File contained no readable text")
        return ExtractionResult.success(text, self.name)

    def _extract_csv(self, path: Path) -> str:
        result = markitdown_engine().convert(str(path))
        return result.text_content if result else ""
