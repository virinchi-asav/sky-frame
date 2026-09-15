"""Validates PLAN sheet parsing (Section 5.4, new shed-envelope scope):
overall length/width via text orientation + magnitude, and door/window tags."""

from pathlib import Path

from app.services.pdf_parser import Word, parse_pdf
from app.services.plan_analysis import parse_plan

SAMPLE_PDF = Path(__file__).resolve().parent.parent.parent / "samples" / "PLAN-Model.pdf"


def _word(text, x0, y0, x1, y1):
    return Word(text=text, x0=x0, y0=y0, x1=x1, y1=y1, block_no=0, line_no=0, word_no=0)


def test_picks_max_vertical_string_as_length_and_max_horizontal_as_width():
    words = [
        # vertical (portrait) strings -> length axis; 130'-3" is the largest
        _word("101'-6\"", 187.4, 592.3, 197.7, 624.7),
        _word("28'-0\"", 187.5, 1184.5, 197.8, 1211.2),
        _word("130'-3\"", 150.3, 716.3, 160.6, 748.8),
        # horizontal (landscape) strings -> width axis; 51'-6" is the largest
        _word("51'-6\"", 491.9, 1125.5, 518.6, 1135.7),
        _word("14'-0\"", 717.2, 1344.7, 743.9, 1355.0),
        _word("6'-0\"", 233.0, 736.4, 253.9, 746.7),
    ]
    plan = parse_plan(words)
    assert plan.length_ft == 130.25
    assert plan.width_ft == 51.5


def test_counts_door_and_window_tags():
    words = [
        _word("101'-6\"", 187.4, 592.3, 197.7, 624.7),
        _word("51'-6\"", 491.9, 1125.5, 518.6, 1135.7),
        _word("D", 268.8, 786.6, 275.0, 795.0),
        _word("D", 731.9, 795.5, 738.0, 803.0),
        _word("W", 337.5, 1075.7, 344.0, 1083.0),
    ]
    plan = parse_plan(words)
    assert plan.door_count == 2
    assert plan.window_count == 1


def test_raises_when_an_axis_is_missing():
    import pytest

    words = [_word("101'-6\"", 187.4, 592.3, 197.7, 624.7)]  # only a vertical string
    with pytest.raises(ValueError):
        parse_plan(words)


def test_sample_pdf_matches_known_validation_figures():
    """Ground truth from the real drawing set: width 51'-6" (grid 1-4, PLAN +
    STR-01 agree), length 130'-3" (outer face, per PLAN's own dimension --
    see BUILD.md's note on outer-face vs. centerline)."""
    page = parse_pdf(SAMPLE_PDF)[0]
    plan = parse_plan(page.words)
    assert plan.length_ft == 130.25
    assert plan.width_ft == 51.5
    assert plan.door_count > 0
    assert plan.window_count > 0
