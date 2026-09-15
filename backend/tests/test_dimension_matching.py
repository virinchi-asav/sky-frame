"""Validates dimension parsing, wall matching, and scale calibration (Section 5.3).

Note: the real-file calibration test that used to run here (against the
retired Pavithra_LOFT.pdf room-plan sample) was removed along with the
room-plan pipeline -- see BUILD.md's pivot to the shed-envelope scope.
parse_dimensions() itself is unchanged and is now reused directly by
plan_analysis.py / section_analysis.py."""

import math

from app.services.geometry import WallSegment
from app.services.pdf_parser import Word
from app.services.dimension_matching import (
    DimensionText,
    calibrate_scale,
    match_dimensions_to_walls,
    parse_dimensions,
)


def _word(text, x0, y0, x1, y1):
    return Word(text=text, x0=x0, y0=y0, x1=x1, y1=y1, block_no=0, line_no=0, word_no=0)


def test_parse_clean_dimension():
    dims = parse_dimensions([_word("22'-3\"", 0, 0, 10, 20)])
    assert len(dims) == 1
    assert dims[0].value_inches == 22 * 12 + 3


def test_parse_dimension_without_dash():
    dims = parse_dimensions([_word("10'0\"", 0, 0, 10, 20)])
    assert len(dims) == 1
    assert dims[0].value_inches == 10 * 12


def test_parse_half_inch_fraction_split_across_two_words():
    # Mirrors a real file: "3'-101" head + "2\"" tail just below it -> 3'-10 1/2"
    head = _word("3'-101", 690.8, 506.3, 704.2, 528.4)
    tail = _word('2"', 686.3, 523.6, 699.7, 530.6)
    dims = parse_dimensions([head, tail])
    assert len(dims) == 1
    assert dims[0].value_inches == 3 * 12 + 10.5


def test_ignores_non_dimension_words():
    dims = parse_dimensions([_word("BED", 0, 0, 10, 20), _word("ROOM", 0, 0, 10, 20)])
    assert dims == []


def test_ignores_compound_room_size_strings():
    # Room-label composites like "10'0\"x10'0\"" belong to the dropped room-plan pipeline, not here.
    dims = parse_dimensions([_word("10'0\"x10'0\"", 0, 0, 10, 20)])
    assert dims == []


def test_match_and_calibrate_synthetic():
    # A vertical wall running 0,0 -> 0,300 (300 pts). Place a portrait-oriented
    # dimension text reading "25'-0\"" (300 inches) right alongside it.
    wall = WallSegment(start=(0, 0), end=(0, 300), thickness=8.0, angle_deg=90.0, source_segment_count=2)
    dim = DimensionText(
        value_inches=25 * 12,
        x0=20, y0=140, x1=28, y1=160,  # taller than wide -> is_portrait True
        raw_text="25'-0\"",
        source_words=[],
    )
    matches = match_dimensions_to_walls([wall], [dim])
    assert 0 in matches

    calibration = calibrate_scale([wall], matches)
    assert calibration is not None
    assert math.isclose(calibration.scale_points_per_inch, 1.0, rel_tol=1e-6)


def test_orientation_mismatch_is_not_matched():
    # Same vertical wall, but the dimension text bbox is landscape (wider than tall)
    # -- should NOT match, since it doesn't read along a vertical wall.
    wall = WallSegment(start=(0, 0), end=(0, 300), thickness=8.0, angle_deg=90.0, source_segment_count=2)
    dim = DimensionText(
        value_inches=25 * 12,
        x0=20, y0=145, x1=60, y1=155,  # wider than tall -> is_portrait False
        raw_text="25'-0\"",
        source_words=[],
    )
    matches = match_dimensions_to_walls([wall], [dim])
    assert matches == {}


def test_too_far_perpendicular_is_not_matched():
    wall = WallSegment(start=(0, 0), end=(0, 300), thickness=8.0, angle_deg=90.0, source_segment_count=2)
    dim = DimensionText(
        value_inches=25 * 12,
        x0=500, y0=140, x1=508, y1=160,  # far to the side
        raw_text="25'-0\"",
        source_words=[],
    )
    matches = match_dimensions_to_walls([wall], [dim])
    assert matches == {}
