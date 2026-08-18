"""Attachment -> Markdown extraction, driven by a format registry.

Public surface::

    from email_to_disk.extractors import run_extraction, default_registry

Layout
------
``base``      the ``Extractor`` contract and ``ExtractionResult``
``registry``  name/suffix registry, dispatch precedence, ``SkipExtractor``
``pdf``       MarkItDown text layer with a Tesseract OCR fallback
``office``    .docx / .xlsx / .pptx via MarkItDown
``plain``     .txt / .md / .csv / .html / .htm
``image``     .png / .jpg / .tif / ... via Tesseract
``driver``    the pipeline stage: discovery, sidecar writing, history, CLI

The stage used to live in ``email_to_disk.pdf_converter``, which is now a
backwards-compatibility shim re-exporting from here.
"""

from email_to_disk.extractors.base import (
    STATUS_EXTRACTED,
    STATUS_FAILED,
    STATUS_SKIPPED,
    ExtractionResult,
    Extractor,
)
from email_to_disk.extractors.driver import (
    LARGE_DOCUMENT_NOTICE_CHARS,
    convert_file,
    main,
    print_stats_summary,
    run_extraction,
    run_pdf_conversion,
)
from email_to_disk.extractors.image import ImageExtractor
from email_to_disk.extractors.office import OfficeExtractor
from email_to_disk.extractors.pdf import PdfExtractor, ocr_pdf_to_text
from email_to_disk.extractors.plain import PlainTextExtractor
from email_to_disk.extractors.registry import (
    ExtractorRegistry,
    SkipExtractor,
    build_default_registry,
    default_registry,
    is_pipeline_output,
)

__all__ = [
    "Extractor",
    "ExtractionResult",
    "STATUS_EXTRACTED",
    "STATUS_FAILED",
    "STATUS_SKIPPED",
    "ExtractorRegistry",
    "SkipExtractor",
    "build_default_registry",
    "default_registry",
    "is_pipeline_output",
    "PdfExtractor",
    "OfficeExtractor",
    "PlainTextExtractor",
    "ImageExtractor",
    "ocr_pdf_to_text",
    "convert_file",
    "run_extraction",
    "run_pdf_conversion",
    "print_stats_summary",
    "main",
    "LARGE_DOCUMENT_NOTICE_CHARS",
]
