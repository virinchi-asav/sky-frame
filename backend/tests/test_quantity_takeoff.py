"""Validates the quantity takeoff engine (Section 5.7) -- pure deterministic math."""

import math

from app.services.quantity_takeoff import (
    BrickSize,
    CementSandRatio,
    compute_quantity_takeoff,
    compute_wall_volume_cuft,
)


def _wall_element(length, thickness, height=10.0):
    return {"dimensions": {"length": length, "thickness": thickness, "height": height}}


def test_compute_wall_volume_sums_all_elements():
    elements = [_wall_element(10, 1, 10), _wall_element(5, 0.5, 10)]
    # 10*1*10=100, 5*0.5*10=25
    assert math.isclose(compute_wall_volume_cuft(elements), 125.0)


def test_quantity_takeoff_known_example():
    # One wall: 10ft x 1ft x 10ft = 100 cuft gross.
    elements = [_wall_element(10, 1, 10)]
    brick = BrickSize(length_in=9, width_in=4.5, height_in=3)  # standard brick, 121.5 cuin
    ratio = CementSandRatio(cement_parts=1, sand_parts=5)

    result = compute_quantity_takeoff(elements, brick, ratio, mortar_fraction=0.30)

    assert math.isclose(result.total_wall_volume_cuft, 100.0)
    assert math.isclose(result.mortar_volume_cuft, 30.0)
    assert math.isclose(result.net_brick_volume_cuft, 70.0)

    brick_volume_cuft = (9 * 4.5 * 3) / 1728.0
    expected_brick_count = int(70.0 / brick_volume_cuft)
    assert result.brick_count == expected_brick_count

    # cement:sand = 1:5 -> cement gets 1/6 of mortar volume, sand gets 5/6
    assert math.isclose(result.cement_volume_cuft, 30.0 * (1 / 6))
    assert math.isclose(result.sand_volume_cuft, 30.0 * (5 / 6))
    assert math.isclose(result.cement_bags, result.cement_volume_cuft / 1.25)


def test_quantity_takeoff_handles_zero_ratio_gracefully():
    elements = [_wall_element(10, 1, 10)]
    brick = BrickSize(length_in=9, width_in=4.5, height_in=3)
    ratio = CementSandRatio(cement_parts=0, sand_parts=0)
    result = compute_quantity_takeoff(elements, brick, ratio)
    assert result.cement_volume_cuft == 0.0
    assert result.sand_volume_cuft == 0.0


def test_quantity_takeoff_empty_elements():
    result = compute_quantity_takeoff(
        [], BrickSize(9, 4.5, 3), CementSandRatio(1, 5)
    )
    assert result.total_wall_volume_cuft == 0.0
    assert result.brick_count == 0
