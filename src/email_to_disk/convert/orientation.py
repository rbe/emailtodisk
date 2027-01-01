"""Reading a page that was scanned sideways.

OCR has no idea which way is up. Tesseract's default page-segmentation mode
does no orientation detection at all, so a page fed through a scanner rotated
90 degrees produces confident, fluent nonsense - `"Bijoe} Ziseyy sıq Is! YNZ` -
which then reaches the model as if it were the document's text. Nothing
downstream can tell that apart from a badly printed fax.

**Rotating is not free of risk, so it is not done on a hunch.** Turning an
upright page produces garbage where there was none, while failing to turn a
sideways one only leaves garbage as garbage. The two directions are not
symmetric, which is the same argument that shapes message identity in
`identity.py`, so this errs towards leaving the page alone.

Two signals, and the second one is what makes it safe:

1. **Tesseract's OSD** proposes an angle. On its own it is not trustworthy
   enough to act on - measured on synthetic pages, a *correct* detection on a
   sparse page scored 3.77 while an *incorrect* one on a downscaled page scored
   4.91, so no threshold on that number separates right from wrong.
2. **The OCR is then measured both ways**, and the rotation is accepted only if
   the text actually got better. Mean per-word confidence separates the two
   cases cleanly and independently of how much text the page carries: measured
   95.0 upright against 40.2 rotated on a dense page, and 95.2 against 40.4 on
   a sparse one.

So a wrong proposal costs time and changes nothing, which is the property worth
having. The text itself still comes from ``image_to_string``, not rebuilt from
the word boxes: the two agree after whitespace-normalising but not necessarily
byte for byte, and a sidecar's bytes decide its mtime, which is the whole signal
behind ``summarize --redo-changed-sources``.
"""

from __future__ import annotations

from collections.abc import Callable
from statistics import mean
from typing import Any

from PIL import Image, ImageOps
import pytesseract
from pytesseract import Output

from email_to_disk.convert.base import emit
from email_to_disk.convert.limits import OCR_PAGE_SECONDS, Deadline, ToolTimeout

#: Mean per-word confidence at or above which a page is read as upright and
#: left alone. Measured: ~95 for upright pages, ~40 for rotated ones, at both
#: text densities tried - so anything in this region is a wide margin, not a
#: tuned edge.
UPRIGHT_CONFIDENCE = 60.0

#: How much better the rotated reading must measure before it is accepted.
#: Above zero so that noise cannot flip a page, and small enough that the real
#: 55-point gap clears it without thinking about it.
ACCEPT_MARGIN = 10.0


def upright_image(image: Image.Image) -> Image.Image:
    """Apply the orientation the file itself declares, if any.

    Viewers honour the EXIF orientation tag and PIL does not, which is how a
    photographed document can look upright everywhere except here. Free, and
    unrelated to the OCR-measured path below - a file can be wrong in both ways
    at once.
    """
    try:
        return ImageOps.exif_transpose(image) or image
    except Exception:
        # Malformed EXIF is not a reason to lose the page.
        return image


#: What pytesseract raises when it ended Tesseract at its time limit. It has no
#: type of its own, and ``TesseractError`` is a ``RuntimeError`` too.
_PYTESSERACT_TIMEOUT = "Tesseract process timeout"


def _tesseract(call: Callable[..., Any], *args: Any, deadline: Deadline, **kwargs: Any):
    """One call of pytesseract that ends at ``deadline`` with ``ToolTimeout``."""
    try:
        return call(*args, timeout=deadline.remaining(), **kwargs)
    except RuntimeError as e:
        if str(e) == _PYTESSERACT_TIMEOUT:
            raise ToolTimeout("Tesseract") from None
        raise


def proposed_rotation(image: Image.Image, deadline: Deadline) -> int:
    """Degrees Tesseract thinks the page must turn to stand up, or 0.

    Every failure reads as 0 - no OSD language data installed, too few
    characters to judge, an unreadable page. None of those is a reason to fail
    the extraction, and all of them mean the same thing here: no proposal.
    Only a time limit is raised, because no further call may follow it.
    """
    try:
        osd = _tesseract(
            pytesseract.image_to_osd,
            image,
            deadline=deadline,
            output_type=Output.DICT,
        )
        return int(osd.get("rotate", 0)) % 360
    except ToolTimeout:
        raise
    except Exception:
        return 0


def confidence(image: Image.Image, lang: str, deadline: Deadline) -> float:
    """Mean Tesseract confidence over the words it recognised, 0.0 for none.

    A time limit is raised and not read as 0.0: a page that was not measured
    would lose to any rotation of it.
    """
    try:
        data = _tesseract(
            pytesseract.image_to_data,
            image,
            deadline=deadline,
            lang=lang,
            output_type=Output.DICT,
        )
    except ToolTimeout:
        raise
    except Exception:
        return 0.0
    scores = [
        int(c)
        for word, c in zip(data.get("text", []), data.get("conf", []))
        if str(word).strip() and int(c) >= 0
    ]
    return mean(scores) if scores else 0.0


def read_page(
    image: Image.Image, lang: str, *, auto_rotate: bool = True
) -> tuple[str, int]:
    """``(text, degrees_rotated)`` for one page image.

    ``degrees_rotated`` is 0 whenever the page was read as it came, including
    every case where a rotation was proposed and then measured to be no better.
    Raises ``ToolTimeout`` when Tesseract does not finish reading the page. When
    only the look for a rotation takes too long, the text already read stands.
    """
    image = upright_image(image)
    deadline = Deadline("Tesseract", OCR_PAGE_SECONDS)
    text = _tesseract(pytesseract.image_to_string, image, deadline=deadline, lang=lang)
    if not auto_rotate:
        return text, 0
    try:
        return _read_upright(image, text, lang, deadline)
    except ToolTimeout:
        emit(
            "   Tesseract took too long to look for the rotation of a page;"
            " its text is kept as it was read."
        )
        return text, 0


def _read_upright(
    image: Image.Image, text: str, lang: str, deadline: Deadline
) -> tuple[str, int]:
    """``text``, or what the page reads as once it is turned, when that is better."""
    angle = proposed_rotation(image, deadline)
    if not angle:
        return text, 0

    as_read = confidence(image, lang, deadline)
    if as_read >= UPRIGHT_CONFIDENCE:
        # Already legible. A proposal against a page that reads well is the
        # case where acting would do the damage.
        return text, 0

    turned = image.rotate(-angle, expand=True)
    if confidence(turned, lang, deadline) < as_read + ACCEPT_MARGIN:
        return text, 0
    return (
        _tesseract(pytesseract.image_to_string, turned, deadline=deadline, lang=lang),
        angle,
    )


def page_marker(index: int, rotation: int) -> str:
    """The ``<!-- Page N (OCR) -->`` heading, saying so when the page was turned.

    Recorded in the sidecar because it changes how a reader should treat what
    follows: text recovered from a page nobody could read on screen without
    turning their head is worth knowing about, and it is otherwise invisible.
    """
    if rotation:
        return f"<!-- Page {index} (OCR, rotated {rotation}deg) -->"
    return f"<!-- Page {index} (OCR) -->"
