"""Attachment -> Markdown extraction, driven by a format registry.

Public surface::

    from email_to_disk.convert import run_extraction, default_registry

Layout
------
``base``      the ``Converter`` contract and ``ConversionResult``
``registry``  name/suffix registry, dispatch precedence, ``SkipConverter``
``pdf``       MarkItDown text layer with a Tesseract OCR fallback
``underline`` underlines a PDF draws as underscores over its text, taken out
``office``    .docx / .xlsx / .pptx via MarkItDown
``opendocument``  .odt / .ods / .odp and the flat variants, stdlib only
``plain``     .txt / .md / .csv / .html / .htm
``image``     .png / .jpg / .tif / ... via Tesseract
``doc``       .doc: Word 97-2003 and 6.0/95, or the RTF, HTML or .docx sent under that name
``ics``       .ics calendar invitations, replies and cancellations
``zipped``    .zip: each member through this registry, one sidecar for the archive
``warc``      .warc: a stored web page, its linked pages and documents, one sidecar
``audio``     .opus / .ogg / .m4a / ...: a transcript, through ``speech`` (ffmpeg + a local engine)
``sidecar``   single-file sidecar write (``convert_file`` and guards)
``driver``    batch orchestration, worker pool, history, CLI (``run_extraction``)

The readers behind ``doc`` are modules of their own: ``cfb`` (the compound
file a ``.doc`` is stored in), ``word97`` and ``word97_paragraphs`` (its text
and table rows), ``rtf``, and ``textflow`` (paragraphs and cells into Markdown).

The package imports nothing at load time. Each public name is imported from
its module on first use (PEP 562), because the converters pull in MarkItDown,
pytesseract and pdf2image, and a ``corpus`` command that converts nothing
should not pay for them at start.
"""

from importlib import import_module
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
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
        print_stats_summary,
        run_extraction,
    )
    from email_to_disk.convert.doc import DocConverter
    from email_to_disk.convert.ics import CalendarConverter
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
    from email_to_disk.convert.warc import WarcConverter
    from email_to_disk.convert.zipped import ZipConverter

_PUBLIC_MODULES = {
    "Converter": "base",
    "ConversionResult": "base",
    "STATUS_EXTRACTED": "base",
    "STATUS_FAILED": "base",
    "STATUS_SKIPPED": "base",
    "ConverterRegistry": "registry",
    "SkipConverter": "registry",
    "build_default_registry": "registry",
    "default_registry": "registry",
    "is_pipeline_output": "registry",
    "PdfConverter": "pdf",
    "OfficeConverter": "office",
    "PlainTextConverter": "plain",
    "ImageConverter": "image",
    "OpenDocumentConverter": "opendocument",
    "DocConverter": "doc",
    "CalendarConverter": "ics",
    "ZipConverter": "zipped",
    "WarcConverter": "warc",
    "ocr_pdf_to_text": "pdf",
    "convert_file": "driver",
    "run_extraction": "driver",
    "print_stats_summary": "driver",
    "LARGE_DOCUMENT_NOTICE_CHARS": "driver",
}


def __getattr__(name: str) -> Any:
    module_name = _PUBLIC_MODULES.get(name)
    if module_name is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(import_module(f"{__name__}.{module_name}"), name)
    globals()[name] = value
    return value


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
    "DocConverter",
    "CalendarConverter",
    "ZipConverter",
    "WarcConverter",
    "ocr_pdf_to_text",
    "convert_file",
    "run_extraction",
    "print_stats_summary",
    "LARGE_DOCUMENT_NOTICE_CHARS",
]
