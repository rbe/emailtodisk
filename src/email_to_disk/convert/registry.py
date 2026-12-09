"""Name -> extractor registry and suffix dispatch.

Adding a format is one registration
-----------------------------------
Write a ``Converter`` subclass, then add one line to ``build_default_registry``.
Discovery (``ArchiveStorage.find_convertible_attachments``) is driven by the
registry's suffix set, so the new format starts being picked up automatically -
there is no second list to keep in sync.

Dispatch precedence
-------------------
``for_path`` resolves in this fixed order:

1. **Pipeline outputs are refused first.** If the file is something this
   pipeline wrote (a ``*.md`` sidecar, ``email.eml``, ``export_state.json``,
   ...) the ``SkipConverter`` is returned, whatever its suffix says. This is
   checked *before* suffix lookup so a generated sidecar can never be fed back
   in as an input and converted into a sidecar of a sidecar.
2. **Exact lowercase suffix match** against the registered suffix map.
3. **Nothing.** ``None`` is returned and the driver records an explicit
   "no extractor registered" failure rather than guessing.

Within step 2, the first extractor registered for a suffix wins; a later
registration claiming the same suffix raises unless it passes ``override=True``.
That makes an accidental double-claim loud instead of order-dependent.
"""

from __future__ import annotations

from pathlib import Path

from email_to_disk.convert.audio import AudioConverter
from email_to_disk.convert.base import Converter, ConversionResult
from email_to_disk.convert.doc import DocConverter
from email_to_disk.convert.ics import CalendarConverter
from email_to_disk.convert.image import ImageConverter
from email_to_disk.convert.office import OfficeConverter
from email_to_disk.convert.opendocument import OpenDocumentConverter
from email_to_disk.convert.pdf import PdfConverter
from email_to_disk.convert.plain import PlainTextConverter
from email_to_disk.convert.warc import WarcConverter
from email_to_disk.convert.zipped import ZipConverter
from email_to_disk.archive.storage import (
    PIPELINE_OUTPUT_NAMES,
    PIPELINE_OUTPUT_SUFFIXES,
    is_pipeline_output,
)

__all__ = [
    "ConverterRegistry",
    "SkipConverter",
    "build_default_registry",
    "default_registry",
    "PIPELINE_OUTPUT_NAMES",
    "PIPELINE_OUTPUT_SUFFIXES",
    "is_pipeline_output",
]


class SkipConverter(Converter):
    """Explicit "this is not an attachment" path.

    Returned by ``ConverterRegistry.for_path`` for the pipeline's own output
    files. It is a real extractor rather than a ``None`` so callers that do
    reach it get a clear, recordable reason instead of a crash or a silent
    reconversion.
    """

    name = "skip"
    suffixes = ()

    def handles(self, path: Path) -> bool:
        return is_pipeline_output(path)

    def to_markdown(self, path: Path, settings) -> ConversionResult:
        return ConversionResult.skipped(
            self.name, f"{path.name} is a pipeline output, not an attachment"
        )


class ConverterRegistry:
    """Maps extractor names and file suffixes to extractor instances."""

    def __init__(self) -> None:
        self._by_name: dict[str, Converter] = {}
        self._by_suffix: dict[str, Converter] = {}
        self._skip = SkipConverter()

    def register(self, extractor: Converter, *, override: bool = False) -> Converter:
        if not extractor.name:
            raise ValueError("Converter.name must be a non-empty string")
        if extractor.name in self._by_name and not override:
            raise ValueError(
                f"An extractor named {extractor.name!r} is already registered"
            )

        for suffix in extractor.suffixes:
            normalised = suffix.lower()
            if not normalised.startswith("."):
                raise ValueError(
                    f"Converter suffixes must start with a dot: {suffix!r}"
                )
            existing = self._by_suffix.get(normalised)
            if existing is not None and not override:
                raise ValueError(
                    f"Suffix {normalised!r} is already claimed by extractor "
                    f"{existing.name!r}; pass override=True to replace it"
                )
            self._by_suffix[normalised] = extractor

        self._by_name[extractor.name] = extractor
        return extractor

    def for_path(self, path: Path) -> Converter | None:
        """Resolve the extractor for ``path``. See module docstring for precedence."""
        if is_pipeline_output(path):
            return self._skip
        return self._by_suffix.get(Path(path).suffix.lower())

    def for_suffix(self, suffix: str) -> Converter | None:
        """The extractor registered for ``suffix``, without the pipeline-output rule.

        For a file that is not in the archive, such as a member read out of a
        ZIP: inside one, a ``notes.md`` is the sender's document, not something
        this pipeline wrote, so only the suffix decides.
        """
        normalised = suffix.lower()
        if normalised and not normalised.startswith("."):
            normalised = f".{normalised}"
        return self._by_suffix.get(normalised)

    def get(self, name: str) -> Converter | None:
        if name == self._skip.name:
            return self._skip
        return self._by_name.get(name)

    @property
    def skip_converter(self) -> SkipConverter:
        return self._skip

    def suffixes(self) -> frozenset[str]:
        """Every suffix this registry can convert, lowercase and dot-prefixed."""
        return frozenset(self._by_suffix)

    def names(self) -> tuple[str, ...]:
        return tuple(sorted(self._by_name))

    def __contains__(self, name: object) -> bool:
        return name in self._by_name


def build_default_registry() -> ConverterRegistry:
    """The stock set of extractors. One line per supported format."""
    registry = ConverterRegistry()
    registry.register(PdfConverter())
    registry.register(OfficeConverter())
    registry.register(OpenDocumentConverter())
    registry.register(PlainTextConverter())
    registry.register(ImageConverter())
    registry.register(DocConverter())
    registry.register(CalendarConverter())
    # Always, engine installed or not: an audio file on a machine without one
    # is a counted failure that says what to install, and the same archive
    # counts the same way everywhere (feature 42, decision 6).
    registry.register(AudioConverter())
    # Reads each member through this same registry, so whatever is registered
    # here is also read when it arrives inside a ZIP.
    registry.register(ZipConverter(registry))
    registry.register(WarcConverter(registry))
    return registry


_DEFAULT: ConverterRegistry | None = None


def default_registry() -> ConverterRegistry:
    """Process-wide default registry, built on first use."""
    global _DEFAULT
    if _DEFAULT is None:
        _DEFAULT = build_default_registry()
    return _DEFAULT
