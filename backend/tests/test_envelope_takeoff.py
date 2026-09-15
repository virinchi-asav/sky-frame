"""Validates the wall envelope takeoff (Section 5.4, new shed-envelope scope):
per-side gross/net area from PlanAnalysis + SectionAnalysis."""

import pytest

from app.services.envelope_takeoff import compute_envelope_takeoff
from app.services.plan_analysis import Opening, PlanAnalysis
from app.services.section_analysis import SectionAnalysis


def _plan(length_ft, width_ft, doors=0, windows=0):
    return PlanAnalysis(
        length_in=length_ft * 12.0,
        width_in=width_ft * 12.0,
        openings=[Opening("D", 0, 0)] * doors + [Opening("W", 0, 0)] * windows,
    )


def _section(
    ffl_ft=4.0, wall_height_ft=9.0, steel_ext_ft=7.0, thickness_in=9.0, roof_rise_ft=0.0, steel_column_size_in=8.66
):
    return SectionAnalysis(
        ffl_height_in=ffl_ft * 12.0,
        wall_height_in=wall_height_ft * 12.0,
        steel_extension_in=steel_ext_ft * 12.0,
        wall_thickness_in=thickness_in,
        roof_rise_in=roof_rise_ft * 12.0,
        has_ridge_data=roof_rise_ft > 0.0,
        steel_column_size_in=steel_column_size_in,
    )


def test_four_sides_produced_with_correct_lengths():
    envelope = compute_envelope_takeoff(_plan(130.25, 51.5), _section())
    names = {s.name for s in envelope.sides}
    assert names == {"East Long Wall", "West Long Wall", "North Gable Wall", "South Gable Wall"}
    long_walls = [s for s in envelope.sides if "Long" in s.name]
    gable_walls = [s for s in envelope.sides if "Gable" in s.name]
    assert all(s.length_ft == 130.25 for s in long_walls)
    assert all(s.length_ft == 51.5 for s in gable_walls)
    assert all(s.height_ft == 9.0 for s in envelope.sides)


def test_levels_match_section_chain():
    envelope = compute_envelope_takeoff(_plan(130.25, 51.5), _section())
    assert envelope.ffl_level_ft == 4.0
    assert envelope.wall_top_level_ft == 13.0
    assert envelope.eaves_level_ft == 20.0
    assert envelope.wall_height_ft == 9.0  # FFL -> wall top, NOT eaves


def test_gross_area_is_length_times_wall_height():
    envelope = compute_envelope_takeoff(_plan(100.0, 50.0), _section(wall_height_ft=10.0))
    east = next(s for s in envelope.sides if s.name == "East Long Wall")
    north = next(s for s in envelope.sides if s.name == "North Gable Wall")
    assert east.gross_area_sqft == 1000.0
    assert north.gross_area_sqft == 500.0


def test_openings_split_evenly_across_long_walls_and_subtract_net_area():
    # 2 doors (3'-6"x7'-0" default = 24.5 sqft each) + 2 windows (4'x4' default = 16 sqft each)
    envelope = compute_envelope_takeoff(_plan(100.0, 50.0, doors=2, windows=2), _section(wall_height_ft=10.0))
    east = next(s for s in envelope.sides if s.name == "East Long Wall")
    # 1 door + 1 window per long wall
    expected_net = 1000.0 - 1 * (42 * 84 / 144) - 1 * (48 * 48 / 144)
    assert east.net_area_sqft == expected_net
    gable = next(s for s in envelope.sides if s.name == "North Gable Wall")
    assert gable.net_area_sqft == gable.gross_area_sqft  # no openings assumed on gable ends


def test_net_area_never_goes_negative():
    envelope = compute_envelope_takeoff(_plan(5.0, 5.0, doors=10, windows=10), _section(wall_height_ft=9.0))
    assert all(s.net_area_sqft >= 0.0 for s in envelope.sides)


def test_totals_sum_all_sides():
    envelope = compute_envelope_takeoff(_plan(130.25, 51.5), _section())
    assert envelope.total_gross_area_sqft == sum(s.gross_area_sqft for s in envelope.sides)
    assert envelope.total_net_area_sqft == sum(s.net_area_sqft for s in envelope.sides)


def test_cladding_area_covers_rectangular_band_on_all_4_sides():
    # No ridge data -> gable_apex_height_ft is 0, so only the rectangular
    # band (all 4 side lengths x cladding height) should count.
    envelope = compute_envelope_takeoff(_plan(100.0, 50.0), _section(roof_rise_ft=0.0))
    assert envelope.gable_apex_height_ft == 0.0
    perimeter = 2 * 100.0 + 2 * 50.0
    assert envelope.total_cladding_area_sqft == pytest.approx(perimeter * envelope.cladding_height_ft)


def test_cladding_area_adds_gable_triangle_when_ridge_data_is_real():
    envelope = compute_envelope_takeoff(_plan(100.0, 50.0), _section(roof_rise_ft=5.0))
    perimeter_band = (2 * 100.0 + 2 * 50.0) * envelope.cladding_height_ft
    gable_triangles = 2 * (0.5 * 50.0 * 5.0)
    assert envelope.total_cladding_area_sqft == pytest.approx(perimeter_band + gable_triangles)


def test_real_sample_cladding_area_matches_known_geometry():
    """Ground truth from the real building: cladding height 7ft, gable apex
    5.646ft -> total cladding area ~2835 sqft, actually larger than the
    ~2804 sqft of brick wall area it sits beside."""
    envelope = compute_envelope_takeoff(_plan(130.25, 51.5), _section(roof_rise_ft=5.6458))
    assert envelope.cladding_height_ft == pytest.approx(7.0)
    assert envelope.total_cladding_area_sqft == pytest.approx(2835.26, abs=0.1)


def test_no_assumptions_flagged_when_there_are_no_openings_and_ridge_data_is_real():
    envelope = compute_envelope_takeoff(_plan(130.25, 51.5, doors=0, windows=0), _section(roof_rise_ft=5.6))
    assert envelope.assumptions == []


def test_flat_roof_fallback_is_flagged_as_assumed():
    envelope = compute_envelope_takeoff(_plan(130.25, 51.5, doors=0, windows=0), _section(roof_rise_ft=0.0))
    assert envelope.ridge_level_ft == envelope.eaves_level_ft
    assert any("flat roof" in a for a in envelope.assumptions)


def test_real_steel_column_size_carried_through_in_feet():
    envelope = compute_envelope_takeoff(_plan(130.25, 51.5), _section(steel_column_size_in=8.6614))
    assert envelope.steel_column_size_ft == pytest.approx(8.6614 / 12.0)


def test_missing_steel_column_size_is_flagged_as_assumed():
    envelope = compute_envelope_takeoff(_plan(130.25, 51.5, doors=0, windows=0), _section(steel_column_size_in=None))
    assert envelope.steel_column_size_ft is None
    assert any("steel column" in a for a in envelope.assumptions)


def test_default_door_and_window_sizes_are_flagged_as_assumed():
    envelope = compute_envelope_takeoff(_plan(130.25, 51.5, doors=8, windows=17), _section())
    joined = " ".join(envelope.assumptions)
    assert "Door size assumed" in joined
    assert "Window size assumed" in joined
    assert "8 door(s) and 17 window(s)" in joined


def test_explicit_real_sizes_are_not_flagged_as_assumed():
    envelope = compute_envelope_takeoff(
        _plan(130.25, 51.5, doors=8, windows=17),
        _section(),
        door_width_in=36.0,
        door_height_in=80.0,
        window_width_in=36.0,
        window_height_in=36.0,
    )
    joined = " ".join(envelope.assumptions)
    assert "Door size assumed" not in joined
    assert "Window size assumed" not in joined
    # the per-side split is still a guess regardless of whether sizes are real
    assert "split evenly" in joined
