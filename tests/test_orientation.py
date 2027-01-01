"""Reading a page that was scanned sideways (`convert/orientation.py`).

The rule the whole module turns on: **rotating is riskier than not rotating.**
Turning an upright page manufactures garbage where there was none; failing to
turn a sideways one leaves garbage that was already there. So a proposed
rotation is accepted only when the OCR measurably improves, and every test here
pins one half of that.

The tests that need Tesseract are marked, because they need Tesseract and its
`osd` language data installed. The decision logic is tested without it.
"""

from __future__ import annotations

import pytest

from email_to_disk.convert import orientation
from email_to_disk.convert.orientation import (
    ACCEPT_MARGIN,
    UPRIGHT_CONFIDENCE,
    page_marker,
    read_page,
)


class FakeImage:
    """Records the rotations asked of it; carries a label so a fake OCR can
    return different text for the turned copy."""

    def __init__(self, label: str = "as-read"):
        self.label = label
        self.rotations: list[int] = []

    def rotate(self, angle, expand=False):
        self.rotations.append(angle)
        return FakeImage(f"turned{angle}")


class FakeTess:
    def __init__(self, *, rotate: int, conf: dict[str, float], text: dict[str, str]):
        self._rotate = rotate
        self._conf = conf
        self._text = text
        self.osd_calls = 0

    def image_to_string(self, image, lang=None, timeout=0):
        return self._text.get(image.label, "")

    def image_to_osd(self, image, output_type=None, timeout=0):
        self.osd_calls += 1
        return {"rotate": self._rotate}

    def image_to_data(self, image, lang=None, output_type=None, timeout=0):
        return {"text": ["wort"], "conf": [self._conf.get(image.label, 0)]}


@pytest.fixture
def tess(monkeypatch):
    def install(*, rotate, conf, text):
        fake = FakeTess(rotate=rotate, conf=conf, text=text)
        monkeypatch.setattr(orientation, "pytesseract", fake)
        monkeypatch.setattr(orientation, "upright_image", lambda img: img)
        return fake

    return install


# ---------------------------------------------------------------------------
# When a rotation is accepted, and when it is refused
# ---------------------------------------------------------------------------


def test_a_sideways_page_is_turned_when_that_measurably_helps(tess):
    """id: ADR-0006"""
    tess(
        rotate=90,
        conf={"as-read": 40, "turned-90": 95},
        text={"as-read": "nonsense", "turned-90": "Rechnung ueber 1.250,00 EUR"},
    )

    text, rotation = read_page(FakeImage(), "deu+eng")

    assert rotation == 90
    assert "Rechnung" in text


def test_a_proposal_that_does_not_help_is_refused(tess):
    """OSD's own confidence cannot separate a right answer from a wrong one -
    measured, a correct detection on a sparse page scored 3.77 and an incorrect
    one scored 4.91. So the proposal is not what decides; the result is.

    id: ADR-0006
    """
    tess(
        rotate=90,
        conf={"as-read": 40, "turned-90": 41},
        text={"as-read": "as read", "turned-90": "no better"},
    )

    text, rotation = read_page(FakeImage(), "deu+eng")

    assert rotation == 0
    assert text == "as read"


def test_a_page_that_already_reads_well_is_never_turned(tess):
    """The case where acting does the damage. A legible page is left alone even
    when OSD insists it is sideways, and the second OCR pass is not paid for.

    id: ADR-0006
    """
    tess(
        rotate=90,
        conf={"as-read": UPRIGHT_CONFIDENCE + 1, "turned-90": 99},
        text={"as-read": "already legible", "turned-90": "would be better"},
    )

    text, rotation = read_page(FakeImage(), "deu+eng")

    assert rotation == 0
    assert text == "already legible"


def test_the_improvement_must_clear_a_margin_not_merely_tie(tess):
    """id: ADR-0006"""
    tess(
        rotate=90,
        conf={"as-read": 40, "turned-90": 40 + ACCEPT_MARGIN - 1},
        text={"as-read": "as read", "turned-90": "marginal"},
    )

    _text, rotation = read_page(FakeImage(), "deu+eng")

    assert rotation == 0


def test_no_proposal_means_no_second_pass(tess):
    """id: ADR-0006"""
    tess(rotate=0, conf={"as-read": 10}, text={"as-read": "as read"})

    text, rotation = read_page(FakeImage(), "deu+eng")

    assert (text, rotation) == ("as read", 0)


def test_auto_rotate_off_skips_detection_entirely(tess):
    """The escape hatch is for the cost, so it must not pay the detection pass.

    id: ADR-0006
    """
    fake = tess(rotate=90, conf={"as-read": 10}, text={"as-read": "as read"})

    text, rotation = read_page(FakeImage(), "deu+eng", auto_rotate=False)

    assert (text, rotation) == ("as read", 0)
    assert fake.osd_calls == 0


# ---------------------------------------------------------------------------
# Failing softly
# ---------------------------------------------------------------------------


def test_a_page_tesseract_cannot_judge_is_read_as_it_came(monkeypatch):
    """A blank page raises out of image_to_osd - "Too few characters" - and that
    is not a reason to lose the page.

    id: ADR-0006
    """

    class Exploding:
        def image_to_string(self, image, lang=None, timeout=0):
            return "some text"

        def image_to_osd(self, image, output_type=None, timeout=0):
            raise RuntimeError("Too few characters. Skipping this page")

        def image_to_data(self, image, lang=None, output_type=None, timeout=0):
            raise RuntimeError("same")

    monkeypatch.setattr(orientation, "pytesseract", Exploding())
    monkeypatch.setattr(orientation, "upright_image", lambda img: img)

    assert read_page(FakeImage(), "deu+eng") == ("some text", 0)


def test_malformed_exif_does_not_lose_the_page():
    """id: ADR-0006"""

    class Hostile:
        def _getexif(self):
            raise ValueError("malformed")

    assert orientation.upright_image(Hostile()) is not None


# ---------------------------------------------------------------------------
# What the sidecar records
# ---------------------------------------------------------------------------


def test_an_unturned_page_keeps_the_marker_every_older_sidecar_uses():
    """id: ADR-0006"""
    assert page_marker(3, 0) == "<!-- Page 3 (OCR) -->"


def test_a_turned_page_says_so_in_the_sidecar():
    """It changes how a reader should treat what follows, and is otherwise
    invisible: the text will not match what they see on screen.

    id: ADR-0006
    """
    assert page_marker(3, 90) == "<!-- Page 3 (OCR, rotated 90deg) -->"


def test_both_markers_are_recognised_as_ocr_derived():
    """OCR provenance is recovered by scanning a sidecar for this marker. A new
    suffix the regex did not match would quietly reclassify every rotated page
    as text-layer output.

    The pattern now lives in `provenance.py`, which is what `report` reads it
    from and what a *skipped* conversion consults instead of asserting a
    negative it never measured (bug 53).

    id: ADR-0006
    """
    from email_to_disk.archive.provenance import OCR_MARKER

    assert OCR_MARKER.search(page_marker(1, 0))
    assert OCR_MARKER.search(page_marker(1, 270))


# ---------------------------------------------------------------------------
# Against the real Tesseract, on a page this test rotates itself
# ---------------------------------------------------------------------------


@pytest.mark.ocr
@pytest.mark.parametrize("angle", [0, 90, 180, 270])
def test_a_real_rotated_page_is_recovered(angle):
    """The end-to-end claim, and the one the fakes above cannot make: text put
    into an image and turned comes back out. Needs Tesseract with `osd`.

    id: ADR-0006
    """
    from PIL import Image, ImageDraw, ImageFont

    pytest.importorskip("pytesseract")
    image = Image.new("RGB", (1240, 1754), "white")
    draw = ImageDraw.Draw(image)
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial.ttf", 40)
    except OSError:  # pragma: no cover - font layout differs per machine
        pytest.skip("no scalable font available to render a legible page")
    y = 150
    for i in range(6):
        draw.text(
            (120, y),
            f"Zeile {i}: Betrag 1.250,00 EUR faellig im Maerz.",
            fill="black",
            font=font,
        )
        y += 80

    turned = image if angle == 0 else image.rotate(angle, expand=True)
    text, _rotation = read_page(turned, "deu+eng")

    assert "1.250,00" in text, f"text not recovered from a page turned {angle} degrees"
