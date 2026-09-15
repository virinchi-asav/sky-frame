"""Validates worker-capacity-aware crew scheduling (checklist P1): each wall
side is a physical work front with its own capacity, and a total crew is
allocated across fronts to balance/minimize the slowest one -- not just
divided or dumped on the first side."""

import pytest

from app.services.crew_scheduling import (
    DEFAULT_LINEAR_FT_PER_MASON,
    allocate_crew_to_sides,
    calculate_max_crew_per_side,
)
from app.services.envelope_report import WallSideSchedule
from app.services.material_takeoff import DEFAULT_PRODUCTIVITY_SQFT_PER_MASON_DAY, calculate_working_days


def _side(name, length_ft, net_area_sqft):
    return WallSideSchedule(
        name=name, length_ft=length_ft, height_ft=9.0,
        gross_area_sqft=net_area_sqft, net_area_sqft=net_area_sqft, bricks_required=0,
    )


def test_max_crew_per_side_scales_with_length():
    schedule = [_side("Long", 130.25, 900.0), _side("Short", 20.0, 150.0)]
    max_crew = calculate_max_crew_per_side(schedule, linear_ft_per_mason=12.0)
    assert max_crew["Long"] == 10  # 130.25 // 12 = 10
    assert max_crew["Short"] == 1  # 20 // 12 = 1, floored, never below 1


def test_max_crew_per_side_never_below_one_even_for_a_very_short_wall():
    schedule = [_side("Tiny", 5.0, 40.0)]
    max_crew = calculate_max_crew_per_side(schedule, linear_ft_per_mason=12.0)
    assert max_crew["Tiny"] == 1


def test_allocation_opens_the_biggest_untouched_front_before_doubling_up():
    schedule = [_side("Big", 100.0, 900.0), _side("Small", 100.0, 200.0)]
    plan = allocate_crew_to_sides(schedule, total_team_size=2)
    by_side = {p.side: p.assigned_crew for p in plan.sides}
    # Both fronts get staffed before either gets a second worker, even
    # though "Big" has far more area -- confirmed the greedy prioritizes
    # opening every front first, not funneling everyone into the biggest one.
    assert by_side["Big"] == 1
    assert by_side["Small"] == 1
    assert plan.wasted_workers == 0


def test_extra_workers_beyond_total_capacity_are_reported_wasted_not_absorbed():
    schedule = [_side("A", 12.0, 100.0), _side("B", 12.0, 100.0)]  # max_crew 1 each -> capacity 2
    plan = allocate_crew_to_sides(schedule, total_team_size=10)
    assert sum(p.assigned_crew for p in plan.sides) == 2
    assert plan.wasted_workers == 8
    assert all(p.assigned_crew == p.max_crew for p in plan.sides)


def test_assigned_crew_never_exceeds_team_size_or_a_sides_own_capacity():
    schedule = [_side("A", 30.0, 500.0), _side("B", 80.0, 1200.0), _side("C", 10.0, 90.0)]
    for team_size in (0, 1, 3, 7, 15, 50):
        plan = allocate_crew_to_sides(schedule, total_team_size=team_size)
        assigned_total = sum(p.assigned_crew for p in plan.sides)
        assert assigned_total + plan.wasted_workers == team_size
        for p in plan.sides:
            assert 0 <= p.assigned_crew <= p.max_crew


def test_overall_days_is_the_slowest_front_when_every_front_is_staffed():
    schedule = [_side("Fast", 100.0, 200.0), _side("Slow", 100.0, 2000.0)]
    plan = allocate_crew_to_sides(schedule, total_team_size=4)
    by_side = {p.side: p for p in plan.sides}
    assert plan.overall_working_days == pytest.approx(max(p.working_days for p in plan.sides))
    # Parallel fronts genuinely help: the max of the two is less than doing
    # them one after another would take.
    assert plan.overall_working_days < by_side["Fast"].working_days + by_side["Slow"].working_days


def test_team_smaller_than_number_of_fronts_still_returns_a_finite_total():
    schedule = [_side(f"Side{i}", 40.0, 200.0) for i in range(4)]  # 4 equal fronts
    plan = allocate_crew_to_sides(schedule, total_team_size=1)
    assert plan.overall_working_days != float("inf")
    one_side_days = calculate_working_days(200.0, 1, productivity_sqft_per_mason_day=DEFAULT_PRODUCTIVITY_SQFT_PER_MASON_DAY)
    # One worker, four identical walls, done one at a time (no one else to
    # staff the other three until this worker frees up) -- 4x a single wall.
    assert plan.overall_working_days == pytest.approx(4 * one_side_days)
    assert plan.wasted_workers == 0


def test_negative_team_size_is_rejected():
    schedule = [_side("A", 40.0, 200.0)]
    with pytest.raises(ValueError):
        allocate_crew_to_sides(schedule, total_team_size=-1)


def test_default_linear_ft_per_mason_is_a_positive_documented_constant():
    assert DEFAULT_LINEAR_FT_PER_MASON > 0
