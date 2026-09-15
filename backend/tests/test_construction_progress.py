"""Validates the construction progress simulation (Section 5.8, new scope):
given an overall completion fraction, which elements exist and how much of
each is built, growing from a real fixed base rather than just scaling
everything uniformly."""

import math

import pytest

from app.services.construction_progress import (
    STAGE_WEIGHTS,
    apply_progress,
    estimate_stage_days,
    expected_fraction_from_elapsed_days,
    stage_progress,
)


def _wall(height=9.0, y=8.5, type_="wall"):
    return {
        "id": "wall-0", "type": type_,
        "position": {"x": 0.0, "y": y, "z": 25.75},
        "rotation": {"y": 0.0},
        "dimensions": {"length": 130.25, "thickness": 0.75, "height": height},
        "source": "extracted", "confidence": "calibrated",
    }


def _footing():
    return {
        "id": "footing-0", "type": "footing",
        "position": {"x": 0.0, "y": -0.5, "z": 25.75},
        "rotation": {"y": 0.0},
        "dimensions": {"length": 3.0, "thickness": 3.0, "height": 1.0},
        "source": "extracted", "confidence": "uncalibrated",
    }


def _roof(pitch_deg=-77.63, y=22.82, z=12.875, slope=26.36):
    return {
        "id": "roof-0", "type": "roof",
        "position": {"x": 0.0, "y": y, "z": z},
        "rotation": {"x": pitch_deg, "y": 0.0},
        "dimensions": {"length": 130.25, "thickness": 0.15, "height": slope},
        "source": "extracted", "confidence": "calibrated",
    }


def _steel_column(height=16.0, y=12.0):
    return {
        "id": "steel-column-0", "type": "steel_column",
        "position": {"x": 0.0, "y": y, "z": 25.75},
        "rotation": {"y": 0.0},
        "dimensions": {"length": 0.72, "thickness": 0.72, "height": height},
        "source": "extracted", "confidence": "calibrated",
    }


def _gable_infill(apex_height=5.6458, eaves_y=20.0):
    return {
        "id": "gable-infill-0", "type": "gable_infill",
        "position": {"x": 65.125, "y": eaves_y, "z": 0.0},
        "rotation": {"y": 90.0},
        "dimensions": {"length": 51.5, "thickness": 0.1, "height": apex_height},
        "source": "extracted", "confidence": "calibrated",
    }


# --- Stage boundaries --------------------------------------------------------


def test_stage_progress_boundaries():
    # foundation: 0-0.15, steel_frame: 0.15-0.30, wall: 0.30-0.65,
    # cladding: 0.65-0.85, roof: 0.85-1.0
    assert stage_progress("foundation", 0.0) == 0.0
    assert stage_progress("foundation", 0.075) == pytest.approx(0.5)
    assert stage_progress("foundation", 0.15) == 1.0
    assert stage_progress("steel_frame", 0.15) == 0.0
    assert stage_progress("steel_frame", 0.225) == pytest.approx(0.5)
    assert stage_progress("steel_frame", 0.30) == 1.0
    assert stage_progress("wall", 0.30) == 0.0
    assert stage_progress("wall", 0.475) == pytest.approx(0.5)
    assert stage_progress("wall", 0.65) == 1.0
    assert stage_progress("roof", 0.85) == 0.0
    assert stage_progress("roof", 1.0) == 1.0


def test_stage_progress_clamped_outside_0_1():
    assert stage_progress("foundation", -1.0) == 0.0
    assert stage_progress("roof", 2.0) == 1.0


# --- Overall filtering / sequencing ------------------------------------------


def test_at_zero_percent_nothing_is_built():
    elements = [_footing(), _wall(), _roof()]
    assert apply_progress(elements, 0.0) == []


def test_at_100_percent_everything_is_full_size():
    elements = [_footing(), _wall(), _roof()]
    result = apply_progress(elements, 1.0)
    assert len(result) == 3
    wall = next(e for e in result if e["type"] == "wall")
    assert math.isclose(wall["dimensions"]["height"], 9.0)
    roof = next(e for e in result if e["type"] == "roof")
    assert math.isclose(roof["dimensions"]["height"], 26.36)


def test_only_foundation_exists_early_on():
    elements = [_footing(), _wall(), _roof()]
    result = apply_progress(elements, 0.10)  # halfway through foundation stage
    types = {e["type"] for e in result}
    assert types == {"footing"}  # columns would show too if present; wall/roof not started


def test_walls_appear_and_grow_once_steel_frame_stage_passes():
    elements = [_wall(height=9.0, y=8.5)]
    result = apply_progress(elements, 0.31)  # just past the 0.30 steel_frame/wall boundary
    assert len(result) == 1
    assert result[0]["dimensions"]["height"] == pytest.approx(9.0 * 0.03, rel=0.3)  # near-zero, floored


def test_wall_grows_from_its_base_not_its_center():
    # Full wall: base=4.0 (ffl), height=9.0, center=8.5
    wall = _wall(height=9.0, y=8.5)
    result = apply_progress([wall], 0.475)  # 50% through wall stage (0.30-0.65)
    grown = result[0]
    assert grown["dimensions"]["height"] == pytest.approx(4.5, rel=0.01)
    # base must stay fixed at 4.0: new_center - new_height/2 == 4.0
    assert grown["position"]["y"] - grown["dimensions"]["height"] / 2.0 == pytest.approx(4.0, abs=0.01)


def test_cladding_grows_from_wall_top_not_ground():
    cladding = _wall(height=7.0, y=16.5, type_="cladding")  # base=13.0 (wall-top), spans to 20.0
    result = apply_progress([cladding], 0.75)  # halfway through cladding stage (0.65-0.85)
    grown = result[0]
    assert grown["position"]["y"] - grown["dimensions"]["height"] / 2.0 == pytest.approx(13.0, abs=0.01)


def test_roof_grows_from_the_eave_not_the_ridge():
    roof = _roof()
    full_slope = roof["dimensions"]["height"]
    theta = math.radians(roof["rotation"]["x"])
    eave_y = roof["position"]["y"] - (full_slope / 2.0) * math.cos(theta)
    eave_z = roof["position"]["z"] - (full_slope / 2.0) * math.sin(theta)

    result = apply_progress([roof], 0.925)  # halfway through roof stage (0.85-1.0)
    grown = result[0]
    new_slope = grown["dimensions"]["height"]
    assert new_slope == pytest.approx(full_slope * 0.5, rel=0.01)

    new_eave_y = grown["position"]["y"] - (new_slope / 2.0) * math.cos(theta)
    new_eave_z = grown["position"]["z"] - (new_slope / 2.0) * math.sin(theta)
    assert new_eave_y == pytest.approx(eave_y, abs=0.05)
    assert new_eave_z == pytest.approx(eave_z, abs=0.05)


def test_gable_infill_shares_the_roof_stage():
    infill = _gable_infill()
    # roof stage is 0.85-1.0; just before it starts, nothing renders
    assert apply_progress([infill], 0.84) == []
    # at 100%, full apex height, base (eaves level) untouched
    result = apply_progress([infill], 1.0)
    assert result[0]["dimensions"]["height"] == pytest.approx(5.6458)
    assert result[0]["position"]["y"] == 20.0


def test_gable_infill_grows_from_its_base_in_place():
    infill = _gable_infill(apex_height=5.6458, eaves_y=20.0)
    result = apply_progress([infill], 0.925)  # halfway through roof stage
    grown = result[0]
    assert grown["dimensions"]["height"] == pytest.approx(5.6458 * 0.5, rel=0.01)
    assert grown["position"]["y"] == 20.0  # base unchanged -- it was already the anchor
    assert grown["position"]["x"] == infill["position"]["x"]  # only height dimension changes


def test_steel_column_erected_before_walls():
    # steel_frame stage is 0.15-0.30, before wall (0.30-0.65) -- the column
    # should exist and be growing while the wall hasn't started at all.
    column = _steel_column(height=16.0, y=12.0)  # base=4.0 (ffl), spans to 20.0 (eaves)
    wall = _wall(height=9.0, y=8.5)
    result = apply_progress([column, wall], 0.225)  # halfway through steel_frame stage
    types = {e["type"] for e in result}
    assert types == {"steel_column"}
    grown = next(e for e in result if e["type"] == "steel_column")
    assert grown["dimensions"]["height"] == pytest.approx(8.0, rel=0.01)
    assert grown["position"]["y"] - grown["dimensions"]["height"] / 2.0 == pytest.approx(4.0, abs=0.01)


def test_steel_column_full_height_once_its_stage_completes():
    column = _steel_column(height=16.0, y=12.0)
    result = apply_progress([column], 0.30)
    assert result[0]["dimensions"]["height"] == pytest.approx(16.0)


def test_unknown_element_type_passes_through_unchanged():
    weird = {"id": "x", "type": "mystery", "position": {}, "rotation": {}, "dimensions": {}}
    assert apply_progress([weird], 0.5) == [weird]


def test_fraction_outside_0_1_is_clamped():
    elements = [_wall()]
    assert apply_progress(elements, -1.0) == []
    result = apply_progress(elements, 5.0)
    assert result[0]["dimensions"]["height"] == pytest.approx(9.0)


# --- Planned-vs-actual variance timeline (P0.2) -----------------------------


def test_estimate_stage_days_keeps_the_two_real_durations_as_is():
    stage_days = estimate_stage_days(brick_working_days=14.0, cladding_working_days=6.0)
    assert stage_days["wall"] == 14.0
    assert stage_days["cladding"] == 6.0


def test_estimate_stage_days_extrapolates_the_other_three_by_weight():
    stage_days = estimate_stage_days(brick_working_days=14.0, cladding_working_days=6.0)
    # days-per-weight-point = (14 + 6) / (0.35 + 0.20) = 36.3636...
    days_per_weight_point = 20.0 / 0.55
    for stage in ("foundation", "steel_frame", "roof"):
        assert stage_days[stage] == pytest.approx(STAGE_WEIGHTS[stage] * days_per_weight_point)
    # The whole timeline's total duration is internally consistent with the
    # same rate applied to 100% of the weight.
    assert sum(stage_days.values()) == pytest.approx(days_per_weight_point)


def test_expected_fraction_is_zero_before_the_project_starts():
    stage_days = estimate_stage_days(14.0, 6.0)
    assert expected_fraction_from_elapsed_days(0.0, stage_days) == 0.0
    assert expected_fraction_from_elapsed_days(-3.0, stage_days) == 0.0


def test_expected_fraction_is_one_at_the_full_predicted_duration():
    stage_days = estimate_stage_days(14.0, 6.0)
    total_days = sum(stage_days.values())
    assert expected_fraction_from_elapsed_days(total_days, stage_days) == pytest.approx(1.0)


def test_expected_fraction_interpolates_within_a_stage():
    stage_days = estimate_stage_days(14.0, 6.0)
    # Foundation and steel frame are equal-length (same weight, same rate),
    # so the wall stage starts at exactly 2x the foundation duration.
    wall_start_days = stage_days["foundation"] + stage_days["steel_frame"]
    midpoint = wall_start_days + stage_days["wall"] / 2.0
    expected = expected_fraction_from_elapsed_days(midpoint, stage_days)
    # Halfway through the wall stage's 35-point window, starting from the
    # 30% cumulative mark (foundation 15% + steel frame 15%).
    assert expected == pytest.approx(0.30 + 0.5 * STAGE_WEIGHTS["wall"])
