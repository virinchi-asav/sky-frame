"""
Worker-capacity-aware crew scheduling (checklist P1) -- the second half of
the original ask this pivot started from: "if there is a small section of
build and we assign more than required amount of workers... manage them
accordingly." material_takeoff.py's `calculate_working_days` treats the
whole building as one undifferentiated blob of area and one crew size --
correct for "how long in total," but silent on the real constraint that a
100-foot wall and a 20-foot wall can't usefully absorb the same crew size:
each wall side is its own physical work front, with a real limit on how many
masons can work it at once without crowding each other off the scaffold.

This module treats each wall side (envelope_report.WallSideSchedule) as an
independent front that can run in parallel with the others, gives each front
a maximum effective crew size from its own length, and allocates a total
crew across fronts to minimize the slowest one -- exactly the "manage them
accordingly" a human site engineer would do by hand: don't stack ten masons
on the short gable wall when the long wall is what's actually holding up the
schedule.

Deterministic math only, no LLM -- same standing rule as material_takeoff.py.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.services.envelope_report import WallSideSchedule
from app.services.material_takeoff import (
    DEFAULT_HELPER_PRODUCTIVITY_FACTOR,
    DEFAULT_PRODUCTIVITY_SQFT_PER_MASON_DAY,
    calculate_working_days,
)

DEFAULT_LINEAR_FT_PER_MASON = 12.0  # a widely used rule of thumb for how much unobstructed
# wall face one mason (plus their staged bricks/mortar board/scaffold bay) effectively
# occupies without crowding a neighboring mason on the same face -- tunable per project,
# not measured from this project's own site layout.


@dataclass
class SideCrewPlan:
    side: str
    net_area_sqft: float
    max_crew: int  # this front's physical capacity -- more workers than this don't help
    assigned_crew: int
    working_days: float  # this front's own duration at its assigned crew size


@dataclass
class CrewAllocationPlan:
    sides: list[SideCrewPlan]
    total_team_size: int
    wasted_workers: int  # requested but couldn't be usefully placed on any front
    overall_working_days: float  # the slowest front -- fronts run in parallel, so this
    # (not the sum) is when the wall stage as a whole finishes


def calculate_max_crew_per_side(
    schedule: list[WallSideSchedule], linear_ft_per_mason: float = DEFAULT_LINEAR_FT_PER_MASON
) -> dict[str, int]:
    """Each side's physical capacity: how many masons can work that face at
    once before they start getting in each other's way. At least 1, even for
    a very short side -- a real crew still puts someone on it."""
    if linear_ft_per_mason <= 0:
        raise ValueError("linear_ft_per_mason must be positive")
    return {side.name: max(1, int(side.length_ft // linear_ft_per_mason)) for side in schedule}


def _side_days(net_area_sqft: float, crew: int, productivity_sqft_per_mason_day: float) -> float:
    if crew <= 0:
        return float("inf")  # an unstarted front never finishes
    return calculate_working_days(net_area_sqft, crew, helper_count=0,
                                   productivity_sqft_per_mason_day=productivity_sqft_per_mason_day)


def allocate_crew_to_sides(
    schedule: list[WallSideSchedule],
    total_team_size: int,
    linear_ft_per_mason: float = DEFAULT_LINEAR_FT_PER_MASON,
    productivity_sqft_per_mason_day: float = DEFAULT_PRODUCTIVITY_SQFT_PER_MASON_DAY,
) -> CrewAllocationPlan:
    """Greedily hands out one worker at a time to whichever front currently
    benefits most: an untouched front (bigger first) takes priority over
    adding a second worker to an already-staffed one, and once every front
    is at its own max_crew, any remaining requested workers are reported as
    wasted rather than silently absorbed with no effect on the schedule."""
    if total_team_size < 0:
        raise ValueError("total_team_size cannot be negative")

    max_crew = calculate_max_crew_per_side(schedule, linear_ft_per_mason)
    assigned: dict[str, int] = {side.name: 0 for side in schedule}
    areas: dict[str, float] = {side.name: side.net_area_sqft for side in schedule}

    placed = 0
    for _ in range(total_team_size):
        candidates = [name for name in assigned if assigned[name] < max_crew[name]]
        if not candidates:
            break  # every front is saturated -- the rest are wasted

        def priority(name: str) -> tuple[int, float]:
            if assigned[name] == 0:
                return (1, areas[name])  # open the biggest untouched front first
            return (0, _side_days(areas[name], assigned[name], productivity_sqft_per_mason_day))

        pick = max(candidates, key=priority)
        assigned[pick] += 1
        placed += 1

    side_plans = [
        SideCrewPlan(
            side=side.name,
            net_area_sqft=side.net_area_sqft,
            max_crew=max_crew[side.name],
            assigned_crew=assigned[side.name],
            working_days=_side_days(side.net_area_sqft, assigned[side.name], productivity_sqft_per_mason_day),
        )
        for side in schedule
    ]
    overall_days = max((p.working_days for p in side_plans), default=0.0)
    if overall_days == float("inf"):
        # At least one front never got staffed (total_team_size too small to
        # cover every side at once) -- in reality that front starts once the
        # same crew frees up from an earlier one, so report the finite total
        # across all fronts run one after another as the honest worst case,
        # using however many of the team can actually move over (capped by
        # both this front's own capacity and the total crew that exists) --
        # not an infinite/undefined number, and not assuming workers that
        # were never on the payroll in the first place.
        staffed_days = sum(p.working_days for p in side_plans if p.working_days != float("inf"))
        leftover_crew = min(total_team_size, max(max_crew.values()))
        unstaffed_days = sum(
            _side_days(p.net_area_sqft, min(leftover_crew, max_crew[p.side]), productivity_sqft_per_mason_day)
            for p in side_plans
            if p.working_days == float("inf")
        )
        overall_days = staffed_days + unstaffed_days

    return CrewAllocationPlan(
        sides=side_plans,
        total_team_size=total_team_size,
        wasted_workers=total_team_size - placed,
        overall_working_days=overall_days,
    )
