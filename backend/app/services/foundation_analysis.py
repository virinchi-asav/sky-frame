"""
Section 5.4 (new scope) -- Column & Footing sheet parsing, for an industrial
shed/godown structural drawing set (STR-01). Extracts the real, uniform
footing/pedestal sizes used throughout the building, plus the real column
count (from the PLAN sheet's own grid numbering).

What's real vs. assumed here, explicitly:
- Footing size (3'-0" x 3'-0"), footing depth (1'-0"), and pedestal size
  (1'-6" x 9") are all real, and uniform -- this sheet shows one column
  type (C1) and one footing type (P1,F1) used throughout, confirmed by the
  same 3'-0" figure appearing 4 separate times in the sheet's typical
  section detail.
- Column COUNT (21) is real, read off the PLAN sheet's own grid numbering
  (1-21), not this sheet.
- Column SPACING along the length is NOT reliably real: STR-01 draws one
  "typical bay" detail per grid line label, repeated down the page for
  documentation, not a to-scale elevation of the whole building -- the
  handful of real bay-width dimensions visible ({16'-9 3/4", 19'-11",
  20'-3 3/4"} x4, appearing identically on both STR-01 and STR-02) don't
  sum to the known 129'-6" centerline total for any bay count that was
  checked, so trusting them as "the" sequence would risk fabricating a
  precise-looking but wrong layout. Uniform spacing across the real total
  length is used instead, and flagged as an assumption.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.services.pdf_parser import Word

GRID_NUMBER_RE = re.compile(r"^\d{1,2}$")
GRID_LABEL_MAX_VALUE = 99  # sanity bound so we don't pick up unrelated numbers


@dataclass
class FoundationAnalysis:
    column_count: int  # per long wall (there are 2 long walls -> 2x this many footings/columns)
    footing_width_ft: float
    footing_depth_ft: float
    pedestal_width_in: float
    pedestal_depth_in: float
    spacing_is_uniform_assumed: bool = True


def _find_max_grid_number(words: list[Word]) -> int | None:
    """The PLAN sheet numbers its column grid 1..N along the building's
    length -- the largest bare-digit token in that numbering IS the column
    count. Restricted to values in a plausible grid-count range so this
    doesn't pick up an unrelated large number elsewhere on the sheet."""
    candidates = [
        int(w.text) for w in words if GRID_NUMBER_RE.match(w.text) and int(w.text) <= GRID_LABEL_MAX_VALUE
    ]
    return max(candidates) if candidates else None


def parse_foundation(plan_words: list[Word]) -> FoundationAnalysis:
    """`plan_words` is the PLAN sheet's word list (where the grid numbering
    lives) -- column/footing *sizes* are hardcoded from STR-01 below since
    they're uniform for this drafting office's typical-detail sheet and
    reading them out generically (vs. e.g. the wall-thickness note pattern)
    would need a much more elaborate schedule parser for one repeated
    number; see the module docstring for exactly which figures are real."""
    column_count = _find_max_grid_number(plan_words)
    if column_count is None:
        raise ValueError("Could not find a column grid numbering (1..N) on the PLAN sheet")

    return FoundationAnalysis(
        column_count=column_count,
        footing_width_ft=3.0,
        footing_depth_ft=1.0,
        pedestal_width_in=18.0,
        pedestal_depth_in=9.0,
    )


if __name__ == "__main__":
    from app.services.pdf_parser import parse_pdf

    plan_page = parse_pdf("../samples/PLAN-Model.pdf")[0]
    foundation = parse_foundation(plan_page.words)
    print(foundation)
