"""Validates SECTION sheet parsing (Section 5.4, new shed-envelope scope):
the vertical FFL/wall-height/eaves dimension chain and the wall-thickness note."""

from pathlib import Path

import pytest

from app.services.pdf_parser import Word, parse_pdf
from app.services.section_analysis import parse_section

SAMPLE_PDF = Path(__file__).resolve().parent.parent.parent / "samples" / "SECTION -Model.pdf"


def _word(text, x0, y0, x1, y1):
    return Word(text=text, x0=x0, y0=y0, x1=x1, y1=y1, block_no=0, line_no=0, word_no=0)


def _synthetic_words():
    return [
        _word("FFL", 265.7, 466.0, 286.0, 476.0),
        _word("4'-0\"", 166.1, 487.1, 190.0, 497.4),  # bottom of chain, near FFL
        _word("9'-0\"", 166.1, 406.1, 190.0, 416.4),
        _word("7'-0\"", 166.1, 306.6, 190.0, 316.9),
        _word('9"', 885.6, 401.8, 895.0, 411.0),
        _word("TK", 898.0, 401.8, 908.0, 411.0),
        _word("BRICK", 915.5, 401.8, 940.0, 411.0),
        _word("WALL", 952.3, 401.8, 977.0, 411.0),
    ]


def test_synthetic_chain_gives_correct_levels():
    section = parse_section(_synthetic_words())
    assert section.ffl_height_in == 48.0
    assert section.wall_height_in == 108.0
    assert section.steel_extension_in == 84.0
    assert section.wall_top_level_in == 156.0  # 13'-0"
    assert section.eaves_level_in == 240.0  # 20'-0"


def test_synthetic_wall_thickness_note():
    section = parse_section(_synthetic_words())
    assert section.wall_thickness_in == 9.0


def test_raises_without_an_ffl_label():
    with pytest.raises(ValueError):
        parse_section([_word("4'-0\"", 166.1, 487.1, 190.0, 497.4)])


def test_synthetic_steel_column_size_from_base_plate_proximity():
    words = _synthetic_words() + [
        _word("220x220x6", 244.4, 323.9, 290.0, 333.0),
        _word("(CFSHS)", 297.5, 323.9, 330.0, 333.0),
        _word("BASE", 244.4, 343.4, 270.0, 353.0),
        _word("PLATE", 275.5, 343.4, 305.0, 353.0),
    ]
    section = parse_section(words)
    assert section.steel_column_size_in == pytest.approx(220 / 25.4)


def test_steel_column_size_none_when_no_base_plate_note():
    section = parse_section(_synthetic_words())
    assert section.steel_column_size_in is None


def test_steel_column_size_ignores_unrelated_members_far_from_base_plate():
    # A girt-sized member elsewhere on the sheet, nowhere near "BASE PLATE" --
    # must not be picked up as the column size.
    words = _synthetic_words() + [
        _word("40x40x2.6", 500.0, 290.0, 540.0, 300.0),
        _word("(CFSHS)", 545.0, 290.0, 580.0, 300.0),
    ]
    section = parse_section(words)
    assert section.steel_column_size_in is None


def test_no_ridge_data_falls_back_to_flat_roof():
    section = parse_section(_synthetic_words())
    assert section.has_ridge_data is False
    assert section.roof_rise_in == 0.0
    assert section.ridge_level_in == section.eaves_level_in


def test_extra_chain_entries_sum_into_roof_rise():
    words = _synthetic_words() + [
        _word("2'-0\"", 166.1, 250.4, 190.0, 260.7),
        _word("1'-0\"", 166.1, 220.0, 190.0, 230.3),
    ]
    section = parse_section(words)
    assert section.has_ridge_data is True
    assert section.roof_rise_in == 36.0  # 2'-0" + 1'-0"
    assert section.ridge_level_in == section.eaves_level_in + 36.0


def test_sample_pdf_matches_known_validation_levels():
    """Ground truth from the real drawing set (section 'A-A'): FFL +4'-0",
    brick wall height 9'-0" -> wall top +13'-0", steel extension 7'-0" ->
    eaves +20'-0", wall thickness 9" (per the "9\" TK BRICK WALL" note)."""
    page = parse_pdf(SAMPLE_PDF)[0]
    section = parse_section(page.words)
    assert section.ffl_height_in == 48.0
    assert section.wall_height_in == 108.0
    assert section.steel_extension_in == 84.0
    assert section.wall_top_level_in == 156.0
    assert section.eaves_level_in == 240.0
    assert section.wall_thickness_in == 9.0


def test_sample_pdf_ridge_height_is_real_not_guessed():
    """The chain continues past eaves on the real file with a girt-level rise
    (2'-0") + a rafter rise to the roof apex (3'-7 3/4", requiring the
    generalized stacked-fraction parser) -> ridge ~25'-7.75", a ~12 degree
    pitch over the 51'-6" span. Physically plausible for a shed roof."""
    page = parse_pdf(SAMPLE_PDF)[0]
    section = parse_section(page.words)
    assert section.has_ridge_data is True
    assert section.ridge_level_in == pytest.approx(240.0 + 24.0 + 43.75)
    assert 300 <= section.ridge_level_in <= 320  # ~25.6ft, sanity range in inches


def test_sample_pdf_steel_column_size_is_real():
    """Ground truth: the real file's own "220x220x6 (CFSHS)" note sits
    directly above its "BASE PLATE" label (same x, ~20pt apart in y)."""
    page = parse_pdf(SAMPLE_PDF)[0]
    section = parse_section(page.words)
    assert section.steel_column_size_in == pytest.approx(220 / 25.4)
