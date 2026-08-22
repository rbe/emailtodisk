"""Attachment -> Markdown extraction, driven by a format registry.

Public surface::

    from email_to_disk.convert import run_extraction, default_registry

Layout
------
``base``      the ``Converter`` contract and ``ConversionResult``
``registry``  name/suffix registry, dispatch precedence, ``SkipConverter``
``pdf``       MarkItDown text layer with a Tesseract OCR fallback
``office``    .docx / .xlsx / .pptx via MarkItDown
``plain``     .txt / .md / .csv / .html / .htm
``image``     .png / .jpg / .tif / ... via Tesseract
``sidecar``   single-file sidecar write (``convert_file`` and guards)
``driver``    batch orchestration, worker pool, history, CLI (``run_extraction``)
"""

from email_to_disk.convert.base import (
    STATUS_EXTRACTED,
    STATUS_FAILED,
    STATUS_SKIPPED,
    ConversionResult,
    Converter,
)
from email_to_disk.convert.driver import (
    LARGE_DOCUMENT_NOTICE_CHARS,
    convert_file,
    main,
    print_stats_summary,
    run_extraction,
)
from email_to_disk.convert.image import ImageConverter
from email_to_disk.convert.office import OfficeConverter
from email_to_disk.convert.opendocument import OpenDocumentConverter
from email_to_disk.convert.pdf import PdfConverter, ocr_pdf_to_text
from email_to_disk.convert.plain import PlainTextConverter
from email_to_disk.convert.registry import (
    ConverterRegistry,
    SkipConverter,
    build_default_registry,
    default_registry,
    is_pipeline_output,
)

__all__ = [
    "Converter",
    "ConversionResult",
    "STATUS_EXTRACTED",
    "STATUS_FAILED",
    "STATUS_SKIPPED",
    "ConverterRegistry",
    "SkipConverter",
    "build_default_registry",
    "default_registry",
    "is_pipeline_output",
    "PdfConverter",
    "OfficeConverter",
    "PlainTextConverter",
    "ImageConverter",
    "OpenDocumentConverter",
    "ocr_pdf_to_text",
    "convert_file",
    "run_extraction",
    "print_stats_summary",
    "main",
    "LARGE_DOCUMENT_NOTICE_CHARS",
]
