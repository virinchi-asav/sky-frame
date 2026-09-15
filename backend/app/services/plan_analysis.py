"""
Section 5.4 (new scope) -- PLAN sheet parsing, for an industrial shed/godown
structural drawing set (not a room-based architectural floor plan). Extracts
the overall building length/width and door/window opening tags directly from
the sheet's own printed dimension text -- no double-line wall-pair detection
or room-polygon closure needed for this drawing type, since the outline
dimensions are stated explicitly.

Confirmed against a real test file (PLAN-Model.pdf, "PROPOSED GODOWN AT
POTHUMBU"): overall length 130'-3" and width 51'-6" both appear as printed
dimension strings, and door/window openings are tagged with a bare "D"/"W"
letter along the perimeter (no per-opening number, no schedule table on this
sheet -- see envelope_takeoff.py's DEFAULT_* constants for the resulting
opening-size assumption).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.services.dimension_matching import parse_dimensions
from app.services.pdf_parser import Word

OPENING_TAG_TEXT = {"D", "W"}


@dataclass
class Opening:
    tag: str  # "D" or "W"
    x: float
    y: float


@dataclass
class PlanAnalysis:
    length_in: float  # overall building length (outer face), inches
    width_in: float  # overall building width (outer face), inches
    openings: list[Opening] = field(default_factory=list)

    @property
    def length_ft(self) -> float:
        return self.length_in / 12.0

    @property
    def width_ft(self) -> float:
        return self.width_in / 12.0

    @property
    def door_count(self) -> int:
        return sum(1 for o in self.openings if o.tag == "D")

    @property
    def window_count(self) -> int:
        return sum(1 for o in self.openings if o.tag == "W")


def _extract_openings(words: list[Word]) -> list[Opening]:
    return [Opening(tag=w.text, x=w.center[0], y=w.center[1]) for w in words if w.text in OPENING_TAG_TEXT]


def parse_plan(words: list[Word]) -> PlanAnalysis:
    """Overall length/width, picked by text orientation + magnitude:

    A dimension chain along the sheet's vertical edge is set in portrait
    (bbox taller than wide) and measures the building's length; one along
    the horizontal edge is landscape and measures its width. Within each
    orientation, an outer-face overall figure is always the largest value
    present -- any interior grid-spacing subtotal (e.g. a single bay's
    "28'-0"") is a fraction of the whole it's part of. Picking the max per
    orientation avoids having to identify "the" specific outer dimension
    string by position, which varies sheet to sheet.

    On the real test file this reproduces the given validation figures
    exactly: vertical strings {101'-6", 28'-0", 130'-3"} -> length 130'-3";
    horizontal strings {51'-6", 14'-0", 6'-0"} -> width 51'-6"."""
    dimensions = parse_dimensions(words)
    vertical = [d for d in dimensions if d.is_portrait]
    horizontal = [d for d in dimensions if not d.is_portrait]

    if not vertical or not horizontal:
        raise ValueError(
            "Could not find both a vertical and a horizontal dimension string on the PLAN "
            "sheet -- expected the overall building length/width to each appear as printed text."
        )

    length_in = max(d.value_inches for d in vertical)
    width_in = max(d.value_inches for d in horizontal)

    return PlanAnalysis(length_in=length_in, width_in=width_in, openings=_extract_openings(words))


if __name__ == "__main__":
    import sys

    from app.services.pdf_parser import parse_pdf

    target = sys.argv[1] if len(sys.argv) > 1 else "../samples/PLAN-Model.pdf"
    page = parse_pdf(target)[0]
    plan = parse_plan(page.words)
    print(f"length: {plan.length_ft:.2f} ft, width: {plan.width_ft:.2f} ft")
    print(f"doors: {plan.door_count}, windows: {plan.window_count}")
