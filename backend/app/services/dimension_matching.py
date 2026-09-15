"""
Phase 3 / Section 5.3 — Dimension Matching Module.

Input: wall segments (wall_detection.WallSegment, in PDF-point coordinates)
       + text words (pdf_parser.Word).
Output: wall segments annotated with real-world length, plus the drawing's
overall scale factor (PDF points per inch) calibrated from dimension
strings ("22'-3\"", "4'-3\"", ...) matched to the nearest wall by
proximity and orientation.

Real-file quirk, seen on two different drawing sets now: some dimension
strings carry a stacked fraction glyph (drawn as a numerator/denominator
pair with no slash) that PyMuPDF splits into two separate text words, e.g.
"3'-101" + "2\"" instead of one "3'-10 1/2\"" token (numerator 1 baked into
the head, denominator 2 in the tail) -- or, on the shed drawing set,
"3'-73" + "4\"" for "3'-7 3/4\"" (numerator 3, denominator 4). `parse_dimensions`
merges that pair back into one value for any single-digit numerator/
denominator, not just the 1/2 case; everything else stays a single word.
"""

from __future__ import annotations

import math
import re
import statistics
from dataclasses import dataclass

from app.services.geometry import WallSegment, project_onto_wall
from app.services.pdf_parser import Word

# --- Dimension string parsing ----------------------------------------------

# Clean single-dimension patterns: 22'-3"  or  10'0"  (dash optional)
_DIMENSION_RE = re.compile(r"^(\d+)'-?(\d+)\"$")

# A dimension split across two words by the stacked fraction glyph, e.g. head
# "3'-101" (feet'-inches-numerator, missing the closing quote) paired with a
# nearby tail "2\"" that supplies the fraction's denominator + closing quote
# -- 1/2" here, or e.g. head "3'-73" + tail "4\"" for 3/4". Inches is 1-2
# digits (0-11) with a single trailing numerator digit; \d{1,2} is greedy so
# it prefers the 2-digit inches reading, backtracking to 1 digit only when
# the string is too short for that (as in "73" -> inches=7, numerator=3).
_FRACTION_HEAD_RE = re.compile(r"^(\d+)'-?(\d{1,2})(\d)$")
_FRACTION_TAIL_RE = re.compile(r'^(\d+)"$')
# Proximity is bbox-gap-based, not directional: on a horizontal dimension
# string the tail sits just below the head, but on a vertical (portrait)
# dimension chain the same glyph pair renders with the tail just ABOVE the
# head instead (confirmed on a real section-sheet ridge dimension) -- an
# either-direction check based on how close the two boxes actually sit
# handles both without needing to special-case orientation.
_FRACTION_TAIL_MAX_GAP = 8.0  # pts
# Structural detail sheets (column/footing/beam) are dense with unrelated
# small numbers near dimension text -- rebar cover notes ("2\" clear cover"),
# tie spacing, etc. Restricting to denominators an actual drafter would use
# for a fraction glyph avoids merging one of those into a bogus fraction
# (a real find during this parser's generalization: an unfiltered version
# read a nearby "3\" clear cover" note as a spurious 1/3" on a footing detail).
_PLAUSIBLE_FRACTION_DENOMINATORS = {2, 4, 8, 16}


@dataclass
class DimensionText:
    """A parsed dimension string ready for matching, in inches, with its bbox."""

    value_inches: float
    x0: float
    y0: float
    x1: float
    y1: float
    raw_text: str
    source_words: list[Word]

    @property
    def center(self) -> tuple[float, float]:
        return ((self.x0 + self.x1) / 2, (self.y0 + self.y1) / 2)

    @property
    def is_portrait(self) -> bool:
        """True if the bbox reads taller than wide -> the text is likely set vertically."""
        return (self.y1 - self.y0) > (self.x1 - self.x0)


def _value(feet: int, inches: int, fraction: float = 0.0) -> float:
    return feet * 12 + inches + fraction


def _bbox_gap(a: Word, b: Word) -> float:
    """0 if the two bboxes overlap/touch on both axes; otherwise the
    Euclidean distance between their nearest edges."""
    dx = max(a.x0 - b.x1, b.x0 - a.x1, 0.0)
    dy = max(a.y0 - b.y1, b.y0 - a.y1, 0.0)
    return math.hypot(dx, dy)


def parse_dimensions(words: list[Word]) -> list[DimensionText]:
    """Parse standalone dimension strings out of a word list, merging the
    stacked fraction glyph split across two words where present."""
    used: set[int] = set()
    results: list[DimensionText] = []

    # Pass 1: merge fraction heads with their tail word.
    for i, w in enumerate(words):
        m = _FRACTION_HEAD_RE.match(w.text)
        if not m:
            continue
        feet, inches, numerator = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if inches > 11:
            continue  # not a real feet-inches split; reject before searching for a tail
        best_j, best_gap = None, None
        for j, tail in enumerate(words):
            if j == i or j in used:
                continue
            tail_m = _FRACTION_TAIL_RE.match(tail.text)
            if not tail_m or int(tail_m.group(1)) not in _PLAUSIBLE_FRACTION_DENOMINATORS:
                continue
            gap = _bbox_gap(w, tail)
            if gap <= _FRACTION_TAIL_MAX_GAP and (best_gap is None or gap < best_gap):
                best_j, best_gap = j, gap
        if best_j is None:
            continue
        tail = words[best_j]
        denominator = int(_FRACTION_TAIL_RE.match(tail.text).group(1))
        if denominator == 0:
            continue
        used.add(i)
        used.add(best_j)
        results.append(
            DimensionText(
                value_inches=_value(feet, inches, fraction=numerator / denominator),
                x0=min(w.x0, tail.x0),
                y0=min(w.y0, tail.y0),
                x1=max(w.x1, tail.x1),
                y1=max(w.y1, tail.y1),
                raw_text=f"{w.text}/{tail.text}",
                source_words=[w, tail],
            )
        )

    # Pass 2: clean single-word dimensions.
    for i, w in enumerate(words):
        if i in used:
            continue
        m = _DIMENSION_RE.match(w.text)
        if not m:
            continue
        feet, inches = int(m.group(1)), int(m.group(2))
        results.append(
            DimensionText(
                value_inches=_value(feet, inches),
                x0=w.x0,
                y0=w.y0,
                x1=w.x1,
                y1=w.y1,
                raw_text=w.text,
                source_words=[w],
            )
        )

    return results


# --- Matching dimensions to walls -------------------------------------------

MAX_PERPENDICULAR_DISTANCE = 80.0  # pts; a dimension line sits a bit off the wall face
SPAN_MARGIN = 20.0  # pts; allow the text to sit slightly past the wall's own ends
ORIENTATION_TOLERANCE_DEG = 30.0  # how far a wall's angle may be from axis-aligned for
# the portrait/landscape text-orientation check below to apply at all


def _wall_is_vertical(wall: WallSegment) -> bool | None:
    """True if the wall runs vertically, False if horizontally, None if too
    diagonal for the axis-aligned portrait/landscape heuristic to apply."""
    a = wall.angle_deg % 180.0
    if abs(a - 90.0) <= ORIENTATION_TOLERANCE_DEG:
        return True
    if a <= ORIENTATION_TOLERANCE_DEG or a >= 180.0 - ORIENTATION_TOLERANCE_DEG:
        return False
    return None




def match_dimensions_to_walls(
    walls: list[WallSegment],
    dimensions: list[DimensionText],
    max_perpendicular_distance: float = MAX_PERPENDICULAR_DISTANCE,
    span_margin: float = SPAN_MARGIN,
) -> dict[int, DimensionText]:
    """For each wall (by index into `walls`), find the best-matching dimension
    text: near the wall's line, within its span (+ margin), and — where the
    wall is close to axis-aligned — reading in the orientation that direction
    implies (a vertical wall's dimension text should itself read vertically).
    Returns {wall_index: DimensionText} for walls that found a match."""
    matches: dict[int, tuple[float, DimensionText]] = {}

    for wi, wall in enumerate(walls):
        wall_len = math.hypot(wall.end[0] - wall.start[0], wall.end[1] - wall.start[1])
        vertical = _wall_is_vertical(wall)

        best_dist, best_dim = None, None
        for dim in dimensions:
            t, perp = project_onto_wall(dim.center, wall)
            if not (-span_margin <= t <= wall_len + span_margin):
                continue
            if abs(perp) > max_perpendicular_distance:
                continue
            if vertical is not None and dim.is_portrait != vertical:
                continue  # orientation mismatch: text doesn't read along the wall
            if best_dist is None or abs(perp) < best_dist:
                best_dist, best_dim = abs(perp), dim

        if best_dim is not None:
            matches[wi] = (best_dist, best_dim)

    return {wi: dim for wi, (_dist, dim) in matches.items()}


# --- Scale calibration -------------------------------------------------------


@dataclass
class CalibrationResult:
    scale_points_per_inch: float
    sample_count: int
    estimates: list[float]

    @property
    def confidence(self) -> str:
        """Sample count alone is misleading: many matches that disagree with each
        other are worse than a few that agree. `spread` (coefficient of variation
        across the estimates) has to be low before count is allowed to earn "high"."""
        spread = self.spread
        if spread > 0.5 or self.sample_count < 3:
            return "low"
        if self.sample_count >= 8 and spread <= 0.15:
            return "high"
        return "medium"

    @property
    def spread(self) -> float:
        """Coefficient of variation across estimates — a rough agreement check."""
        if len(self.estimates) < 2:
            return 0.0
        mean = statistics.mean(self.estimates)
        return statistics.stdev(self.estimates) / mean if mean else 0.0


def calibrate_scale(
    walls: list[WallSegment], matches: dict[int, DimensionText]
) -> CalibrationResult | None:
    """Median of (wall length in pts / matched dimension in inches) across all
    matches. Median (not mean) so a handful of mismatched pairs can't skew
    the whole drawing's scale."""
    estimates = []
    for wi, dim in matches.items():
        if dim.value_inches <= 0:
            continue
        wall = walls[wi]
        wall_len_pts = math.hypot(wall.end[0] - wall.start[0], wall.end[1] - wall.start[1])
        estimates.append(wall_len_pts / dim.value_inches)

    if not estimates:
        return None

    return CalibrationResult(
        scale_points_per_inch=statistics.median(estimates),
        sample_count=len(estimates),
        estimates=estimates,
    )


def inches_to_feet_inches_display(inches: float) -> str:
    feet = int(inches // 12)
    rem = inches - feet * 12
    return f"{feet}'-{rem:.1f}\""


def annotate_walls(walls: list[WallSegment], scale_points_per_inch: float) -> list[dict]:
    """Attach real-world length (inches + display string) to every wall,
    using the calibrated scale factor. Walls that had no matching dimension
    text still get a length — it's just derived from the shared drawing
    scale rather than a directly-read dimension."""
    annotated = []
    for w in walls:
        length_pts = math.hypot(w.end[0] - w.start[0], w.end[1] - w.start[1])
        inches = length_pts / scale_points_per_inch
        annotated.append(
            {
                "start": w.start,
                "end": w.end,
                "thickness_pts": w.thickness,
                "angle_deg": w.angle_deg,
                "length_inches": inches,
                "length_display": inches_to_feet_inches_display(inches),
            }
        )
    return annotated


# A real wall's centerline and its own dimension text stay apart -- an architect
# draws a witness-line gap between a wall face and the dimension line/text that
# measures it (that's the whole point of a witness line). A DIMENSION LINE
# itself, though, is drawn with its text sitting right on/against the line --
# essentially zero gap. So a detected "wall" with dimension text almost exactly
# on its own centerline isn't measuring something else nearby; it very likely
# IS the dimension line, misdetected as a wall because it's drawn in the same
# black stroke color as real walls (unlike the hatch/rare-color cases, which
# have a distinct color to catch them by). Confirmed on the real test file:
# the real dimension-chain "walls" had text sitting 0.2-2.9pt from their own
# centerline; every genuine wall with a merely-nearby dimension label (e.g. a
# LOFT depth measurement next to the actual narrow partition it describes) was
# comfortably farther, 8.5pt or more.
DIMENSION_LINE_MAX_PERP_DISTANCE = 9.0  # pts
DIMENSION_LINE_SPAN_MARGIN = 10.0  # pts, matching a dimension label's own small text width


def filter_dimension_line_walls(
    walls: list[WallSegment],
    words: list[Word],
    max_perp_distance: float = DIMENSION_LINE_MAX_PERP_DISTANCE,
    span_margin: float = DIMENSION_LINE_SPAN_MARGIN,
) -> list[WallSegment]:
    """Drop detected "walls" that are actually dimension lines -- see the module
    note above for why near-zero text-to-centerline distance is the tell."""
    dimensions = parse_dimensions(words)
    if not dimensions:
        return walls

    kept = []
    for wall in walls:
        is_dimension_line = False
        for dim in dimensions:
            t, perp = project_onto_wall(dim.center, wall)
            if -span_margin <= t <= wall.length + span_margin and abs(perp) <= max_perp_distance:
                is_dimension_line = True
                break
        if not is_dimension_line:
            kept.append(wall)
    return kept


def calibrate_and_annotate(
    walls: list[WallSegment], words: list[Word]
) -> tuple[CalibrationResult | None, list[dict]]:
    """Full Section 5.3 pipeline: words -> dimensions -> matches -> scale -> annotated walls."""
    dimensions = parse_dimensions(words)
    matches = match_dimensions_to_walls(walls, dimensions)
    calibration = calibrate_scale(walls, matches)
    if calibration is None:
        return None, []
    return calibration, annotate_walls(walls, calibration.scale_points_per_inch)


if __name__ == "__main__":
    import sys

    from app.services.pdf_parser import parse_pdf

    target = sys.argv[1] if len(sys.argv) > 1 else "../samples/PLAN-Model.pdf"
    page = parse_pdf(target)[0]
    dimensions = parse_dimensions(page.words)
    for d in dimensions:
        print(f"{d.raw_text!r} -> {d.value_inches} in, at {d.center}")
