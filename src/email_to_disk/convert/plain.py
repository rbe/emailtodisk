"""Plain-text-ish attachments: .txt, .md, .csv, .html/.htm.

HTML goes through the project's own ``email_to_disk.archive.html_text`` converter
rather than MarkItDown or an added dependency: it is already the converter
the exporter uses for HTML-only message bodies, so an HTML attachment and an
HTML body render identically, and it is pure standard library.

CSV goes through MarkItDown, which renders it as a Markdown table - much more
useful to a downstream language model than raw comma-separated lines.

``.md`` is registered here so a direct ``extract()`` call on a Markdown file
works, but note that mailbox *discovery* never yields ``.md`` files: a
generated sidecar and a genuine Markdown attachment are indistinguishable by
name, so all ``.md`` files inside the mailbox are treated as pipeline output
(see ``email_to_disk.archive.storage.is_pipeline_output``).
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from email_to_disk.convert.base import Converter, ConversionResult, read_text_file
from email_to_disk.convert.engine import markitdown_engine
from email_to_disk.archive.html_text import html_to_text

if TYPE_CHECKING:  # pragma: no cover - typing only
    from email_to_disk.settings import PipelineSettings

_HTML_SUFFIXES = (".html", ".htm")

class PlainTextConverter(Converter):
    name = "plain"
    suffixes = (".txt", ".md", ".csv", ".html", ".htm")

    def to_markdown(self, path: Path, settings: "PipelineSettings") -> ConversionResult:
        suffix = path.suffix.lower()

        try:
            if suffix == ".csv":
                text = self._extract_csv(path)
            elif suffix in _HTML_SUFFIXES:
                text = html_to_text(read_text_file(path))
            else:
                text = read_text_file(path)
        except Exception as e:
            return ConversionResult.failure(self.name, f"Text extraction failed: {e}")

        if not text.strip():
            return ConversionResult.failure(self.name, "File contained no readable text")
        return ConversionResult.success(text, self.name)

    def _extract_csv(self, path: Path) -> str:
        result = markitdown_engine().convert(str(path))
        return result.text_content if result else ""
