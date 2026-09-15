"""Validates STR-01 (Column & Footing) sheet parsing (Section 5.4, new
shed-envelope scope): real footing/pedestal sizes + column count."""

from pathlib import Path

import pytest

from app.services.foundation_analysis import parse_foundation
from app.services.pdf_parser import Word, parse_pdf

PLAN_PDF = Path(__file__).resolve().parent.parent.parent / "samples" / "PLAN-Model.pdf"


def _word(text, x0=0, y0=0, x1=10, y1=10):
    return Word(text=text, x0=x0, y0=y0, x1=x1, y1=y1, block_no=0, line_no=0, word_no=0)


def test_column_count_is_the_max_grid_number():
    words = [_word(str(n)) for n in range(1, 16)] + [_word("A"), _word("B"), _word("FFL")]
    foundation = parse_foundation(words)
    assert foundation.column_count == 15


def test_real_footing_and_pedestal_sizes():
    words = [_word(str(n)) for n in range(1, 10)]
    foundation = parse_foundation(words)
    assert foundation.footing_width_ft == 3.0
    assert foundation.footing_depth_ft == 1.0
    assert foundation.pedestal_width_in == 18.0
    assert foundation.pedestal_depth_in == 9.0
    assert foundation.spacing_is_uniform_assumed is True


def test_raises_without_any_grid_numbering():
    with pytest.raises(ValueError):
        parse_foundation([_word("FFL"), _word("A"), _word("B")])


def test_sample_pdf_matches_known_validation_column_count():
    """Ground truth: the PLAN sheet's own column grid runs 1..21."""
    page = parse_pdf(PLAN_PDF)[0]
    foundation = parse_foundation(page.words)
    assert foundation.column_count == 21
