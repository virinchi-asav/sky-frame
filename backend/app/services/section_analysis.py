"""
Section 5.4 (new scope) -- SECTION/ELEVATION sheet parsing, for an industrial
shed/godown structural drawing set. Extracts the vertical dimension chain
that gives levels relative to FFL (finished floor level, the drawing's own
datum), plus the wall-thickness general note.

Confirmed against a real test file (SECTION -Model.pdf, section 'A-A'): a
vertical dimension chain at a fixed x-coordinate, read bottom-to-top, gives
FFL height (4'-0"), brick wall height (9'-0"), then steel column extension
above the wall (7'-0") -- reproducing the given validation levels exactly:
wall top = +13'-0", eaves = +20'-0". The wall-thickness note appears
elsewhere on the sheet as a `<N>" TK ... WALL` general note (`9" TK BRICK
WALL`).

The same chain continues past eaves on this file with two more entries (a
girt-level rise, then a rafter rise to the roof apex -- the second one only
readable after generalizing parse_dimensions' stacked-fraction merge past
its original half-inch-only case, see that module's docstring) summing to a
real ridge height of ~25'-7.75" -- a ~12 degree pitch over the 51'-6" span,
which is physically plausible for a shed roof, not a guess. Any chain
entries beyond the first 3 (ffl/wall/steel-extension) are treated as this
roof rise, whatever their count -- projects without that extra data fall
back to a flat/eaves-only roof, flagged via `has_ridge_data`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.services.dimension_matching import DimensionText, parse_dimensions
from app.services.pdf_parser import Word

FFL_LABEL_TEXT = "FFL"
FFL_CHAIN_Y_TOLERANCE = 40.0  # pts; how far below the FFL label its own
# height dimension may sit in the chain (the chain runs down the sheet's
# left margin, not at the FFL label's own x -- only used to pick an anchor)

VERTICAL_CHAIN_X_TOLERANCE = 20.0  # pts; dimension texts in the same
# vertical chain are stacked at nearly the same x

WALL_THICKNESS_RE = re.compile(r'^(\d+(?:\.\d+)?)"$')
TK_LABEL_TEXT = "TK"
TK_LABEL_MAX_DX = 25.0
TK_LABEL_MAX_DY = 10.0

# Steel member cross-sections are noted as "<W>x<D>x<t> (CFSHS)" (Cold-Formed
# Square Hollow Section), e.g. "220x220x6 (CFSHS)" -- the column size sits
# directly above its own "BASE PLATE" label at the same x, confirmed on the
# real file (both at x=244.4, ~20pt apart in y).
STEEL_MEMBER_RE = re.compile(r"^(\d+)x(\d+)x[\d.]+$")
BASE_PLATE_LABEL_TEXT = "BASE"
BASE_PLATE_MAX_DX = 5.0
BASE_PLATE_MAX_DY = 30.0
MM_PER_IN = 25.4


@dataclass
class SectionAnalysis:
    ffl_height_in: float  # FFL level above the drawing's datum (NGL), inches
    wall_height_in: float  # brick wall height, FFL to wall-top, inches
    steel_extension_in: float  # steel column extension above wall-top, inches
    wall_thickness_in: float | None
    roof_rise_in: float = 0.0  # eaves -> ridge, from any chain entries past the first 3
    has_ridge_data: bool = False  # False -> roof_rise_in is a 0.0 fallback, not a measurement
    steel_column_size_in: float | None = None  # square CFSHS column cross-section, real if found

    @property
    def wall_top_level_in(self) -> float:
        return self.ffl_height_in + self.wall_height_in

    @property
    def eaves_level_in(self) -> float:
        return self.wall_top_level_in + self.steel_extension_in

    @property
    def ridge_level_in(self) -> float:
        return self.eaves_level_in + self.roof_rise_in


def _find_wall_thickness_in(words: list[Word]) -> float | None:
    """Look for a `<N>" TK ... WALL` general note, e.g. `9" TK BRICK WALL`."""
    for w in words:
        m = WALL_THICKNESS_RE.match(w.text)
        if not m:
            continue
        for other in words:
            if other is w or other.text.upper() != TK_LABEL_TEXT:
                continue
            if abs(other.x0 - w.x1) <= TK_LABEL_MAX_DX and abs(other.center[1] - w.center[1]) <= TK_LABEL_MAX_DY:
                return float(m.group(1))
    return None


def _find_steel_column_size_in(words: list[Word]) -> float | None:
    """The column's own cross-section note, identified by sitting directly
    above a "BASE PLATE" label (a column connects to its base plate; a girt
    or purlin doesn't) -- not just "the first CFSHS size on the sheet",
    since a section elevation lists several member sizes (girts, purlins)
    that aren't the column."""
    base_words = [w for w in words if w.text.upper() == BASE_PLATE_LABEL_TEXT]
    for base_word in base_words:
        for w in words:
            m = STEEL_MEMBER_RE.match(w.text)
            if not m:
                continue
            if abs(w.x0 - base_word.x0) <= BASE_PLATE_MAX_DX and abs(w.center[1] - base_word.center[1]) <= BASE_PLATE_MAX_DY:
                width_mm = float(m.group(1))
                return width_mm / MM_PER_IN
    return None


def _find_vertical_chain(words: list[Word], dimensions: list[DimensionText]) -> list[DimensionText]:
    """Anchor on a dimension text near the FFL label's y (the FFL-height
    figure itself), then collect every dimension text sharing its x -- the
    full vertical chain -- sorted bottom-to-top (largest y = lowest on the
    page = closest to FFL/ground, in PyMuPDF's top-left-origin coordinates)."""
    ffl_words = [w for w in words if w.text.upper() == FFL_LABEL_TEXT]
    if not ffl_words:
        return []

    best_chain: list[DimensionText] = []
    for ffl_word in ffl_words:
        anchors = [d for d in dimensions if abs(d.center[1] - ffl_word.center[1]) <= FFL_CHAIN_Y_TOLERANCE]
        for anchor in anchors:
            chain = [d for d in dimensions if abs(d.center[0] - anchor.center[0]) <= VERTICAL_CHAIN_X_TOLERANCE]
            if len(chain) > len(best_chain):
                best_chain = chain

    return sorted(best_chain, key=lambda d: -d.center[1])


def parse_section(words: list[Word]) -> SectionAnalysis:
    dimensions = parse_dimensions(words)
    chain = _find_vertical_chain(words, dimensions)
    if len(chain) < 3:
        raise ValueError(
            f"Could not find a vertical dimension chain of at least 3 entries near an FFL "
            f"label (found {len(chain)}). This section sheet's layout may differ from the "
            f"expected template."
        )

    ffl_height_in, wall_height_in, steel_extension_in = (d.value_inches for d in chain[:3])
    roof_rise_in = sum(d.value_inches for d in chain[3:])

    return SectionAnalysis(
        ffl_height_in=ffl_height_in,
        wall_height_in=wall_height_in,
        steel_extension_in=steel_extension_in,
        wall_thickness_in=_find_wall_thickness_in(words),
        roof_rise_in=roof_rise_in,
        has_ridge_data=len(chain) > 3,
        steel_column_size_in=_find_steel_column_size_in(words),
    )


if __name__ == "__main__":
    import sys

    from app.services.pdf_parser import parse_pdf

    target = sys.argv[1] if len(sys.argv) > 1 else "../samples/SECTION -Model.pdf"
    page = parse_pdf(target)[0]
    section = parse_section(page.words)
    print(f"FFL: +{section.ffl_height_in / 12:.2f} ft")
    print(f"Wall top: +{section.wall_top_level_in / 12:.2f} ft")
    print(f"Eaves: +{section.eaves_level_in / 12:.2f} ft")
    print(f"Ridge: +{section.ridge_level_in / 12:.2f} ft (real data: {section.has_ridge_data})")
    print(f"Wall thickness: {section.wall_thickness_in}\"")
