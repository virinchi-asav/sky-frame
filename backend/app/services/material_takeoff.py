"""
Section 5.7 (new scope) -- Total Material Required, for the 4-sided envelope
wall quantities from envelope_takeoff.py. Deterministic math only (no LLM),
per BUILD.md's standing rule (Section 11): every number here is a plain
arithmetic function, callable as a tool by the Groq orchestrator later,
never computed freehand by the LLM.

Brick count comes from NET wall area divided by the wall-face area one
brick + its surrounding mortar joint occupies (elevation coverage, laid on
its length x height face) -- not from wall volume, per the user's explicit
spec for this pivot. Mortar volume is then derived as whatever's left of the
gross wall volume once the placed bricks' own volume is subtracted, which
keeps brick count, cement, and sand all consistent with the same wall
geometry instead of using an independent rule-of-thumb mortar fraction.

`working_days` covers BOTH real trades the render shows, sequentially:
bricklaying (the wall sides) AND steel-sheeting installation for the
cladding/gable-infill gaps above the wall (envelope.total_cladding_area_sqft)
-- these used to be silently absent from every time estimate even though
the render has always displayed and labeled them as real quantities. The
two trades use different crews/rates in reality but this module assumes the
same team does both, one after the other, since that's the common case for
a small building with one crew.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from app.services.envelope_takeoff import EnvelopeTakeoff
from app.services.quantity_takeoff import BrickSize, CementSandRatio

CUFT_PER_CEMENT_BAG = 1.25  # standard 50kg bag, same approximation as quantity_takeoff.py
SQIN_PER_SQFT = 144.0

MORTAR_JOINT_THICKNESS_IN = 0.375  # 3/8", a standard brick mortar joint -- tunable

DEFAULT_PRODUCTIVITY_SQFT_PER_MASON_DAY = 100.0  # a widely used single-wythe
# brickwork estimation rule of thumb under normal conditions -- tunable per project
DEFAULT_HELPER_PRODUCTIVITY_FACTOR = 0.5  # each helper adds half a mason's worth of pace

DEFAULT_CLADDING_SQFT_PER_WORKER_DAY = 150.0  # a commonly cited rate for fixing corrugated
# steel sheeting (screwed to purlins/girts, no mortar curing) -- faster per sqft than
# bricklaying, a separate rule of thumb, tunable per project


@dataclass
class MaterialTakeoff:
    brick_count: int
    total_wall_volume_cuft: float
    brick_volume_cuft: float
    mortar_volume_cuft: float
    cement_volume_cuft: float
    sand_volume_cuft: float
    cement_bags: float
    brick_working_days: float  # bricklaying alone
    cladding_area_sqft: float  # real steel-sheeting quantity, see EnvelopeTakeoff.total_cladding_area_sqft
    cladding_working_days: float  # sheeting installation alone
    working_days: float  # brick_working_days + cladding_working_days -- the two trades run
    # sequentially (cladding needs the wall it sits on built first), same crew assumed for both


def brick_coverage_area_sqft(brick_size: BrickSize, mortar_joint_in: float = MORTAR_JOINT_THICKNESS_IN) -> float:
    """Wall-face area one brick + its surrounding mortar joint occupies,
    laid on its length x height face (standard single-wythe elevation
    brickwork). net_area / this = brick count."""
    return ((brick_size.length_in + mortar_joint_in) * (brick_size.height_in + mortar_joint_in)) / SQIN_PER_SQFT


def calculate_brick_count(
    net_area_sqft: float, brick_size: BrickSize, mortar_joint_in: float = MORTAR_JOINT_THICKNESS_IN
) -> int:
    coverage = brick_coverage_area_sqft(brick_size, mortar_joint_in)
    if coverage <= 0:
        return 0
    return math.ceil(net_area_sqft / coverage)


def calculate_working_days(
    net_area_sqft: float,
    mason_count: int,
    helper_count: int = 0,
    productivity_sqft_per_mason_day: float = DEFAULT_PRODUCTIVITY_SQFT_PER_MASON_DAY,
    helper_productivity_factor: float = DEFAULT_HELPER_PRODUCTIVITY_FACTOR,
) -> float:
    effective_masons = mason_count + helper_count * helper_productivity_factor
    if effective_masons <= 0:
        raise ValueError("Need at least one mason or helper to estimate working days")
    return net_area_sqft / (productivity_sqft_per_mason_day * effective_masons)


def compute_material_takeoff(
    envelope: EnvelopeTakeoff,
    brick_size: BrickSize,
    cement_sand_ratio: CementSandRatio,
    mason_count: int,
    helper_count: int = 0,
    mortar_joint_in: float = MORTAR_JOINT_THICKNESS_IN,
    productivity_sqft_per_mason_day: float = DEFAULT_PRODUCTIVITY_SQFT_PER_MASON_DAY,
    helper_productivity_factor: float = DEFAULT_HELPER_PRODUCTIVITY_FACTOR,
    cladding_sqft_per_worker_day: float = DEFAULT_CLADDING_SQFT_PER_WORKER_DAY,
) -> MaterialTakeoff:
    if envelope.wall_thickness_in is None:
        raise ValueError("Wall thickness is required for volume-based mortar/cement/sand math")

    total_net_area_sqft = envelope.total_net_area_sqft
    brick_count = calculate_brick_count(total_net_area_sqft, brick_size, mortar_joint_in)

    wall_thickness_ft = envelope.wall_thickness_in / 12.0
    total_wall_volume_cuft = total_net_area_sqft * wall_thickness_ft
    brick_volume_cuft = brick_count * brick_size.volume_cuft
    mortar_volume_cuft = max(total_wall_volume_cuft - brick_volume_cuft, 0.0)

    total_parts = cement_sand_ratio.total_parts
    cement_fraction = cement_sand_ratio.cement_parts / total_parts if total_parts > 0 else 0.0
    sand_fraction = cement_sand_ratio.sand_parts / total_parts if total_parts > 0 else 0.0

    cement_volume_cuft = mortar_volume_cuft * cement_fraction
    sand_volume_cuft = mortar_volume_cuft * sand_fraction

    brick_working_days = calculate_working_days(
        total_net_area_sqft, mason_count, helper_count, productivity_sqft_per_mason_day, helper_productivity_factor
    )
    cladding_area_sqft = envelope.total_cladding_area_sqft
    cladding_working_days = calculate_working_days(
        cladding_area_sqft, mason_count, helper_count, cladding_sqft_per_worker_day, helper_productivity_factor
    )

    return MaterialTakeoff(
        brick_count=brick_count,
        total_wall_volume_cuft=total_wall_volume_cuft,
        brick_volume_cuft=brick_volume_cuft,
        mortar_volume_cuft=mortar_volume_cuft,
        cement_volume_cuft=cement_volume_cuft,
        sand_volume_cuft=sand_volume_cuft,
        cement_bags=cement_volume_cuft / CUFT_PER_CEMENT_BAG,
        brick_working_days=brick_working_days,
        cladding_area_sqft=cladding_area_sqft,
        cladding_working_days=cladding_working_days,
        working_days=brick_working_days + cladding_working_days,
    )
