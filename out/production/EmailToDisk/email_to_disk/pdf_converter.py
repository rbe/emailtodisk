"""Deprecated shim. The extraction stage now lives in ``email_to_disk.extractors``.

Kept so existing imports and the ``convert-pdfs`` console script keep working:

    from email_to_disk.pdf_converter import run_pdf_conversion, print_stats_summary

``run_pdf_conversion`` is an alias for ``extractors.run_extraction``, which
handles PDFs, Office documents, images, HTML, and plain text rather than PDFs
alone. New code should import from ``email_to_disk.extractors``.
"""

from email_to_disk.extractors.driver import (
    convert_file,
    main,
    print_stats_summary,
    run_extraction,
    run_pdf_conversion,
)
from email_to_disk.extractors.pdf import ocr_pdf_to_text

__all__ = [
    "convert_file",
    "main",
    "ocr_pdf_to_text",
    "print_stats_summary",
    "run_extraction",
    "run_pdf_conversion",
]


if __name__ == "__main__":
    main()
