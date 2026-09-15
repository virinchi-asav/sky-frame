"""Validates the deterministic material math (Section 5.7, new shed-envelope
scope): brick count from net area, cement/sand from mix ratio, working days
from mason/helper count. All pure arithmetic -- no LLM involved."""

import math

import pytest

from app.services.envelope_takeoff import EnvelopeTakeoff, WallSide
from app.services.material_takeoff import (
    brick_coverage_area_sqft,
    calculate_brick_count,
    calculate_working_days,
    compute_material_takeoff,
)
from app.services.quantity_takeoff import BrickSize, CementSandRatio


def _envelope(net_area_sqft=1000.0, thickness_in=9.0):
    side = WallSide(
        name="Test Wall",
        length_ft=100.0,
        height_ft=10.0,
        door_count=0,
        window_count=0,
        gross_area_sqft=net_area_sqft,
        net_area_sqft=net_area_sqft,
    )
    return EnvelopeTakeoff(
        ridge_level_ft=20.0,
        has_ridge_data=False,
        steel_column_size_ft=0.72,
        building_length_ft=100.0,
        building_width_ft=50.0,
        wall_thickness_in=thickness_in,
        ffl_level_ft=4.0,
        wall_top_level_ft=13.0,
        eaves_level_ft=20.0,
        wall_height_ft=9.0,
        sides=[side],
    )


def test_brick_coverage_area_includes_mortar_joint():
    brick = BrickSize(9.0, 4.0, 3.0)
    coverage = brick_coverage_area_sqft(brick, mortar_joint_in=0.375)
    expected = ((9.0 + 0.375) * (3.0 + 0.375)) / 144.0
    assert math.isclose(coverage, expected)


def test_calculate_brick_count_rounds_up():
    brick = BrickSize(9.0, 4.0, 3.0)
    coverage = brick_coverage_area_sqft(brick)
    # area exactly 2.5x coverage -> must round up to 3, never truncate
    count = calculate_brick_count(coverage * 2.5, brick)
    assert count == 3


def test_calculate_working_days_uses_mason_and_helper_productivity():
    days = calculate_working_days(1000.0, mason_count=5, helper_count=3, productivity_sqft_per_mason_day=100.0)
    # effective masons = 5 + 3*0.5 = 6.5 -> 1000 / (100*6.5)
    assert math.isclose(days, 1000.0 / 650.0)


def test_calculate_working_days_rejects_zero_team():
    with pytest.raises(ValueError):
        calculate_working_days(1000.0, mason_count=0, helper_count=0)


def test_compute_material_takeoff_requires_wall_thickness():
    envelope = _envelope(thickness_in=None)
    with pytest.raises(ValueError):
        compute_material_takeoff(envelope, BrickSize(9, 4, 3), CementSandRatio(1, 5), mason_count=5)


def test_compute_material_takeoff_mortar_is_volume_minus_brick_volume():
    envelope = _envelope(net_area_sqft=1000.0, thickness_in=9.0)
    brick = BrickSize(9.0, 4.0, 3.0)
    result = compute_material_takeoff(envelope, brick, CementSandRatio(1.0, 5.0), mason_count=5)

    expected_wall_volume = 1000.0 * (9.0 / 12.0)
    assert math.isclose(result.total_wall_volume_cuft, expected_wall_volume)

    expected_brick_volume = result.brick_count * brick.volume_cuft
    assert math.isclose(result.brick_volume_cuft, expected_brick_volume)
    assert math.isclose(result.mortar_volume_cuft, expected_wall_volume - expected_brick_volume)


def test_compute_material_takeoff_splits_mortar_by_ratio():
    envelope = _envelope(net_area_sqft=1000.0, thickness_in=9.0)
    result = compute_material_takeoff(envelope, BrickSize(9, 4, 3), CementSandRatio(1.0, 5.0), mason_count=5)
    # 1:5 ratio -> cement is 1/6 of mortar volume, sand is 5/6
    assert math.isclose(result.cement_volume_cuft * 5.0, result.sand_volume_cuft, rel_tol=1e-9)


def test_compute_material_takeoff_cement_bags_from_volume():
    envelope = _envelope(net_area_sqft=1000.0, thickness_in=9.0)
    result = compute_material_takeoff(envelope, BrickSize(9, 4, 3), CementSandRatio(1.0, 5.0), mason_count=5)
    assert math.isclose(result.cement_bags, result.cement_volume_cuft / 1.25)


def test_mortar_volume_never_negative_even_with_oversized_bricks():
    # Pathological brick size larger than the wall volume could plausibly hold
    envelope = _envelope(net_area_sqft=10.0, thickness_in=9.0)
    result = compute_material_takeoff(envelope, BrickSize(9, 4, 3), CementSandRatio(1.0, 5.0), mason_count=1)
    assert result.mortar_volume_cuft >= 0.0


def test_working_days_includes_cladding_not_just_brickwork():
    # This is the real bug the fix addresses: cladding/gable-infill area was
    # completely absent from every time estimate despite being a real,
    # separate trade the render has always shown.
    envelope = _envelope(net_area_sqft=1000.0, thickness_in=9.0)  # 100ft wall, cladding_height=7 -> 700 sqft cladding
    result = compute_material_takeoff(
        envelope, BrickSize(9, 4, 3), CementSandRatio(1.0, 5.0), mason_count=5,
        productivity_sqft_per_mason_day=100.0, cladding_sqft_per_worker_day=150.0,
    )
    assert result.cladding_area_sqft == pytest.approx(700.0)
    assert result.brick_working_days == pytest.approx(1000.0 / (100.0 * 5))
    assert result.cladding_working_days == pytest.approx(700.0 / (150.0 * 5))
    assert result.working_days == pytest.approx(result.brick_working_days + result.cladding_working_days)


def test_working_days_grows_when_gable_triangle_is_present():
    side_a = WallSide("East Long Wall", length_ft=100.0, height_ft=9.0, door_count=0, window_count=0,
                       gross_area_sqft=900.0, net_area_sqft=900.0)
    side_b = WallSide("North Gable Wall", length_ft=50.0, height_ft=9.0, door_count=0, window_count=0,
                       gross_area_sqft=450.0, net_area_sqft=450.0)
    envelope = EnvelopeTakeoff(
        ridge_level_ft=25.0, has_ridge_data=True, steel_column_size_ft=0.72,
        building_length_ft=100.0, building_width_ft=50.0, wall_thickness_in=9.0,
        ffl_level_ft=4.0, wall_top_level_ft=13.0, eaves_level_ft=20.0, wall_height_ft=9.0,
        sides=[side_a, side_b],
    )
    result_with_ridge = compute_material_takeoff(envelope, BrickSize(9, 4, 3), CementSandRatio(1, 5), mason_count=5)

    envelope_flat = EnvelopeTakeoff(
        ridge_level_ft=20.0, has_ridge_data=False, steel_column_size_ft=0.72,
        building_length_ft=100.0, building_width_ft=50.0, wall_thickness_in=9.0,
        ffl_level_ft=4.0, wall_top_level_ft=13.0, eaves_level_ft=20.0, wall_height_ft=9.0,
        sides=[side_a, side_b],
    )
    result_flat = compute_material_takeoff(envelope_flat, BrickSize(9, 4, 3), CementSandRatio(1, 5), mason_count=5)

    assert result_with_ridge.cladding_area_sqft > result_flat.cladding_area_sqft
    assert result_with_ridge.working_days > result_flat.working_days
