"""Validates parsing against the real test files for the shed-envelope scope
(BUILD.md Section 2, updated after the pivot away from the room-plan sample)."""

from pathlib import Path

from app.services.pdf_parser import parse_pdf

SAMPLES_DIR = Path(__file__).resolve().parent.parent.parent / "samples"
PLAN_PDF = SAMPLES_DIR / "PLAN-Model.pdf"
SECTION_PDF = SAMPLES_DIR / "SECTION -Model.pdf"


def test_sample_pdfs_exist():
    assert PLAN_PDF.exists(), f"expected sample PDF at {PLAN_PDF}"
    assert SECTION_PDF.exists(), f"expected sample PDF at {SECTION_PDF}"


def test_plan_and_section_are_one_page_each():
    assert len(parse_pdf(PLAN_PDF)) == 1
    assert len(parse_pdf(SECTION_PDF)) == 1


def test_plan_and_section_are_vector_not_scanned():
    for pdf in (PLAN_PDF, SECTION_PDF):
        page = parse_pdf(pdf)[0]
        assert page.is_vector


def test_plan_word_and_path_counts_in_expected_ballpark():
    # Confirmed real findings: 200 words, 1109 paths, 7150 line items.
    page = parse_pdf(PLAN_PDF)[0]
    assert 100 <= len(page.words) <= 400
    assert page.total_line_items > 1000


def test_section_word_and_path_counts_in_expected_ballpark():
    # Confirmed real findings: 240 words, 9416 paths, 15184 line items.
    page = parse_pdf(SECTION_PDF)[0]
    assert 100 <= len(page.words) <= 400
    assert page.total_line_items > 1000


def test_plan_contains_godown_title_and_ffl_text():
    page = parse_pdf(PLAN_PDF)[0]
    joined = " ".join(w.text.upper() for w in page.words)
    assert "GODOWN" in joined
    assert "FFL" in joined


def test_section_contains_ffl_and_wall_thickness_note():
    page = parse_pdf(SECTION_PDF)[0]
    joined = " ".join(w.text.upper() for w in page.words)
    assert "FFL" in joined
    assert "BRICK" in joined
