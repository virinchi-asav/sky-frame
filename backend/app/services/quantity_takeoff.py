"""
Phase 6 / Section 5.7 — Quantity Takeoff Engine.

Deterministic math (no LLM involved) converting extruded wall geometry +
user-supplied construction metrics (brick size, cement:sand ratio) into
material quantities: wall volume, brick count, cement/sand volume for the
mortar. Per BUILD.md Section 5.9's design, this stays pure arithmetic so the
LLM orchestrator can call it as a tool rather than compute totals itself.
"""

from __future__ import annotations

from dataclasses import dataclass

CUFT_PER_CUIN = 1.0 / 1728.0  # 12 in^3 per ft^3
CUFT_PER_CEMENT_BAG = 1.25  # a standard 50kg cement bag, common estimation approximation

MORTAR_VOLUME_FRACTION = 0.30  # fraction of gross wall volume taken up by mortar joints;
# a widely used construction-estimation rule of thumb, not measured from any specific
# drawing -- varies with brick size and bond pattern in reality, so it's a tunable default.


@dataclass
class BrickSize:
    length_in: float
    width_in: float
    height_in: float

    @property
    def volume_cuin(self) -> float:
        return self.length_in * self.width_in * self.height_in

    @property
    def volume_cuft(self) -> float:
        return self.volume_cuin * CUFT_PER_CUIN


@dataclass
class CementSandRatio:
    cement_parts: float
    sand_parts: float

    @property
    def total_parts(self) -> float:
        return self.cement_parts + self.sand_parts


@dataclass
class QuantityTakeoff:
    total_wall_volume_cuft: float
    mortar_volume_cuft: float
    net_brick_volume_cuft: float
    brick_count: int
    cement_volume_cuft: float
    sand_volume_cuft: float
    cement_bags: float


def compute_wall_volume_cuft(elements: list[dict]) -> float:
    """Sum of length * thickness * height for every wall element (feet).
    `elements` is extrusion.WallElement.to_dict() output (or any dict with
    the same "dimensions" shape)."""
    total = 0.0
    for e in elements:
        d = e["dimensions"]
        total += d["length"] * d["thickness"] * d["height"]
    return total


def compute_quantity_takeoff(
    elements: list[dict],
    brick_size: BrickSize,
    cement_sand_ratio: CementSandRatio,
    mortar_fraction: float = MORTAR_VOLUME_FRACTION,
) -> QuantityTakeoff:
    """Deterministic BOQ: gross wall volume -> mortar vs. brick split -> brick
    count and cement/sand volumes from the given ratio."""
    return compute_quantity_takeoff_from_volume(
        compute_wall_volume_cuft(elements), brick_size, cement_sand_ratio, mortar_fraction
    )


def compute_quantity_takeoff_from_volume(
    total_volume_cuft: float,
    brick_size: BrickSize,
    cement_sand_ratio: CementSandRatio,
    mortar_fraction: float = MORTAR_VOLUME_FRACTION,
) -> QuantityTakeoff:
    """Same computation as compute_quantity_takeoff, starting from an already-known
    total wall volume rather than a list of elements -- e.g. for the Groq tool-call
    (Section 5.9), which receives a volume figure from an earlier BOQ call, not raw
    geometry."""
    mortar_volume_cuft = total_volume_cuft * mortar_fraction
    net_brick_volume_cuft = total_volume_cuft - mortar_volume_cuft

    brick_count = int(net_brick_volume_cuft / brick_size.volume_cuft) if brick_size.volume_cuft > 0 else 0

    if cement_sand_ratio.total_parts > 0:
        cement_fraction = cement_sand_ratio.cement_parts / cement_sand_ratio.total_parts
        sand_fraction = cement_sand_ratio.sand_parts / cement_sand_ratio.total_parts
    else:
        cement_fraction = sand_fraction = 0.0

    cement_volume_cuft = mortar_volume_cuft * cement_fraction
    sand_volume_cuft = mortar_volume_cuft * sand_fraction

    return QuantityTakeoff(
        total_wall_volume_cuft=total_volume_cuft,
        mortar_volume_cuft=mortar_volume_cuft,
        net_brick_volume_cuft=net_brick_volume_cuft,
        brick_count=brick_count,
        cement_volume_cuft=cement_volume_cuft,
        sand_volume_cuft=sand_volume_cuft,
        cement_bags=cement_volume_cuft / CUFT_PER_CEMENT_BAG,
    )
