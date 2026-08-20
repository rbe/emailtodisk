"""Name -> extractor registry and suffix dispatch.

Adding a format is one registration
-----------------------------------
Write an ``Extractor`` subclass, then add one line to ``build_default_registry``.
Discovery (``ArchiveStorage.find_convertible_attachments``) is driven by the
registry's suffix set, so the new format starts being picked up automatically -
there is no second list to keep in sync.

Dispatch precedence
-------------------
``for_path`` resolves in this fixed order:

1. **Pipeline outputs are refused first.** If the file is something this
   pipeline wrote (a ``*.md`` sidecar, ``email.eml``, ``export_state.json``,
   ...) the ``SkipExtractor`` is returned, whatever its suffix says. This is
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

from email_to_disk.extractors.base import Extractor, ExtractionResult
from email_to_disk.extractors.image import ImageExtractor
from email_to_disk.extractors.office import OfficeExtractor
from email_to_disk.extractors.opendocument import OpenDocumentExtractor
from email_to_disk.extractors.pdf import PdfExtractor
from email_to_disk.extractors.plain import PlainTextExtractor
from email_to_disk.storage import (
    PIPELINE_OUTPUT_NAMES,
    PIPELINE_OUTPUT_SUFFIXES,
    is_pipeline_output,
)

__all__ = [
    "ExtractorRegistry",
    "SkipExtractor",
    "build_default_registry",
    "default_registry",
    "PIPELINE_OUTPUT_NAMES",
    "PIPELINE_OUTPUT_SUFFIXES",
    "is_pipeline_output",
]


class SkipExtractor(Extractor):
    """Explicit "this is not an attachment" path.

    Returned by ``ExtractorRegistry.for_path`` for the pipeline's own output
    files. It is a real extractor rather than a ``None`` so callers that do
    reach it get a clear, recordable reason instead of a crash or a silent
    reconversion.
    """

    name = "skip"
    suffixes = ()

    def handles(self, path: Path) -> bool:
        return is_pipeline_output(path)

    def extract(self, path: Path, settings) -> ExtractionResult:
        return ExtractionResult.skipped(
            self.name, f"{path.name} is a pipeline output, not an attachment"
        )


class ExtractorRegistry:
    """Maps extractor names and file suffixes to extractor instances."""

    def __init__(self) -> None:
        self._by_name: dict[str, Extractor] = {}
        self._by_suffix: dict[str, Extractor] = {}
        self._skip = SkipExtractor()

    def register(self, extractor: Extractor, *, override: bool = False) -> Extractor:
        if not extractor.name:
            raise ValueError("Extractor.name must be a non-empty string")
        if extractor.name in self._by_name and not override:
            raise ValueError(f"An extractor named {extractor.name!r} is already registered")

        for suffix in extractor.suffixes:
            normalised = suffix.lower()
            if not normalised.startswith("."):
                raise ValueError(f"Extractor suffixes must start with a dot: {suffix!r}")
            existing = self._by_suffix.get(normalised)
            if existing is not None and not override:
                raise ValueError(
                    f"Suffix {normalised!r} is already claimed by extractor "
                    f"{existing.name!r}; pass override=True to replace it"
                )
            self._by_suffix[normalised] = extractor

        self._by_name[extractor.name] = extractor
        return extractor

    def for_path(self, path: Path) -> Extractor | None:
        """Resolve the extractor for ``path``. See module docstring for precedence."""
        if is_pipeline_output(path):
            return self._skip
        return self._by_suffix.get(Path(path).suffix.lower())

    def get(self, name: str) -> Extractor | None:
        if name == self._skip.name:
            return self._skip
        return self._by_name.get(name)

    @property
    def skip_extractor(self) -> SkipExtractor:
        return self._skip

    def suffixes(self) -> frozenset[str]:
        """Every suffix this registry can convert, lowercase and dot-prefixed."""
        return frozenset(self._by_suffix)

    def names(self) -> tuple[str, ...]:
        return tuple(sorted(self._by_name))

    def __contains__(self, name: object) -> bool:
        return name in self._by_name


def build_default_registry() -> ExtractorRegistry:
    """The stock set of extractors. One line per supported format."""
    registry = ExtractorRegistry()
    registry.register(PdfExtractor())
    registry.register(OfficeExtractor())
    registry.register(OpenDocumentExtractor())
    registry.register(PlainTextExtractor())
    registry.register(ImageExtractor())
    return registry


_DEFAULT: ExtractorRegistry | None = None


def default_registry() -> ExtractorRegistry:
    """Process-wide default registry, built on first use."""
    global _DEFAULT
    if _DEFAULT is None:
        _DEFAULT = build_default_registry()
    return _DEFAULT
