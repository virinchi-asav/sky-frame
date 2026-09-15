"""
Section 5.8 (new scope) -- Construction Progress Simulation. Given an overall
completion fraction (0-1), predicts what the building looks like at that
point in the build, by growing each element from its real fixed base toward
its real finished extent, stage by stage: foundation, then brick walls, then
steel cladding, then roof. This is the actual feature behind
"set the bar to 65% and show me what it looks like" -- not a label on an
unchanged render.

Stage order matches how this building actually goes up: footings/pedestals,
then the steel portal frame (columns) erected on them, then brick infill
walls built between/around the standing frame, then cladding, then the roof
that sits on top of it. Stage WEIGHTS (how much of the overall 0-100% each
stage consumes) are a documented construction-estimation rule of thumb for a
simple single-story steel-framed shed -- foundation ~15%, steel frame ~15%,
brickwork ~35%, cladding ~20%, roofing ~15% -- not measured from this
specific project. Tunable, and surfaced as an assumption like every other
rule-of-thumb constant in this codebase.

Geometry: every element type here is a box that grows from a fixed BASE
toward its finished extent along one axis:
  - footing/column/wall/cladding: grow vertically (world Y), base is the
    element's own bottom face (rotation.y doesn't move the Y axis, so this
    is a plain "shrink `height`, recenter" transform).
  - roof: grows along its slope from the eave (its real fixed connection
    point to the wall/cladding below) toward the ridge -- the eave point is
    recovered from the panel's own stored position/rotation/dimensions
    (center - half the slope length, along the rotated axis), then the new
    center is placed so that same eave point stays fixed as the slope
    shortens.
Footings are the one exception -- a footing is poured in one activity, not
"partially poured", so it's all-or-nothing at the start of the foundation
stage rather than growing.
"""

from __future__ import annotations

import math

STAGE_WEIGHTS = {
    "foundation": 0.15,
    "steel_frame": 0.15,
    "wall": 0.35,
    "cladding": 0.20,
    "roof": 0.15,
}
TYPE_TO_STAGE = {
    "footing": "foundation",
    "column": "foundation",
    "steel_column": "steel_frame",  # erected before brick infill, as a real portal frame is
    "wall": "wall",
    "cladding": "cladding",
    "roof": "roof",
    "gable_infill": "roof",  # closed in alongside the roof, real-world-wise
}
STAGE_ASSUMPTION_NOTE = (
    "Construction-stage percentages (foundation 15% / steel frame 15% / walls 35% / cladding "
    "20% / roof 15%) are a typical rule-of-thumb split for a simple single-story steel-framed "
    "shed, not measured from this project's own schedule."
)

MIN_VISIBLE_FRACTION = 0.03  # avoid a literal zero-size mesh once a stage has started at all


def _stage_bounds() -> dict[str, tuple[float, float]]:
    """Cumulative (start, end) per stage. Rounded to 9dp -- floating-point
    drift from repeated addition (0.15 + 0.15 + 0.35 + 0.20 lands a few
    ULPs past 0.85, not exactly on it) would otherwise make a boundary
    value like 0.85 -- a completely plausible thing for a user to actually
    type -- register as "just barely past the start" of the next stage
    instead of "not started", showing a sliver of it a tick early."""
    bounds: dict[str, tuple[float, float]] = {}
    cursor = 0.0
    for stage, weight in STAGE_WEIGHTS.items():
        end = round(cursor + weight, 9)
        bounds[stage] = (cursor, end)
        cursor = end
    return bounds


def stage_progress(stage: str, overall_fraction: float) -> float:
    """0.0 (not started) to 1.0 (finished) for one stage, given the overall
    completion fraction and that stage's slice of the 0-100% timeline."""
    start, end = _stage_bounds()[stage]
    if overall_fraction <= start:
        return 0.0
    if overall_fraction >= end:
        return 1.0
    return (overall_fraction - start) / (end - start)


STAGE_DAYS_ASSUMPTION_NOTE = (
    "Foundation, steel frame, and roof have no labor-time formula anywhere in this codebase "
    "(only bricklaying and cladding installation do), so their duration for the progress-variance "
    "timeline is extrapolated at the same days-per-STAGE_WEIGHTS-point rate as those two known "
    "stages, not a real trade-specific estimate."
)


def estimate_stage_days(brick_working_days: float, cladding_working_days: float) -> dict[str, float]:
    """Per-stage day durations for the expected-progress timeline below.
    Only "wall" (bricklaying) and "cladding" (sheeting installation) have a
    real, formula-based working-days figure anywhere in this codebase
    (material_takeoff.py). The other three stages are extrapolated from
    those two at a shared days-per-weight-point rate -- see
    STAGE_DAYS_ASSUMPTION_NOTE. Callers should surface that note whenever
    this function's output feeds a schedule comparison a user will read."""
    known_weight = STAGE_WEIGHTS["wall"] + STAGE_WEIGHTS["cladding"]
    known_days = brick_working_days + cladding_working_days
    days_per_weight_point = known_days / known_weight if known_weight > 0 else 0.0
    return {
        "wall": brick_working_days,
        "cladding": cladding_working_days,
        **{
            stage: weight * days_per_weight_point
            for stage, weight in STAGE_WEIGHTS.items()
            if stage not in ("wall", "cladding")
        },
    }


def expected_fraction_from_elapsed_days(elapsed_days: float, stage_days: dict[str, float]) -> float:
    """Inverse of the stage timeline: given how many calendar days have
    elapsed since the project's stage-0 start, what overall completion
    fraction (0-1) should a project following `stage_days`'s per-stage
    durations be at by now? Piecewise-linear within each stage, walked in
    the same order/weights as _stage_bounds()."""
    if elapsed_days <= 0:
        return 0.0
    cursor_days = 0.0
    cursor_frac = 0.0
    for stage, weight in STAGE_WEIGHTS.items():
        days = stage_days.get(stage, 0.0)
        if elapsed_days <= cursor_days + days:
            if days <= 0:
                return round(cursor_frac, 4)
            local = (elapsed_days - cursor_days) / days
            return round(cursor_frac + local * weight, 4)
        cursor_days += days
        cursor_frac += weight
    return 1.0


def _grow_vertical(element: dict, progress: float) -> dict:
    dims = dict(element["dimensions"])
    pos = dict(element["position"])
    height = dims["height"]
    base_y = pos["y"] - height / 2.0
    new_height = max(height * progress, height * MIN_VISIBLE_FRACTION)
    pos["y"] = base_y + new_height / 2.0
    dims["height"] = new_height
    return {**element, "position": pos, "dimensions": dims}


def _grow_roof(element: dict, progress: float) -> dict:
    dims = dict(element["dimensions"])
    pos = dict(element["position"])
    slope = dims["height"]  # roof panels store along-slope length as "height", see extrusion.py
    theta = math.radians(element["rotation"].get("x", 0.0))
    cos_t, sin_t = math.cos(theta), math.sin(theta)
    eave_y = pos["y"] - (slope / 2.0) * cos_t
    eave_z = pos["z"] - (slope / 2.0) * sin_t
    new_slope = max(slope * progress, slope * MIN_VISIBLE_FRACTION)
    pos["y"] = eave_y + (new_slope / 2.0) * cos_t
    pos["z"] = eave_z + (new_slope / 2.0) * sin_t
    dims["height"] = new_slope
    return {**element, "position": pos, "dimensions": dims}


def _grow_gable_infill(element: dict, progress: float) -> dict:
    """Unlike the box elements above, a gable-infill triangle's stored
    `position.y` is already its base (eaves level, see
    extrude_gable_infill()), not a box center -- so growing it toward the
    ridge is just shrinking the apex height in place, no recentering needed."""
    dims = dict(element["dimensions"])
    apex_height = dims["height"]
    dims["height"] = max(apex_height * progress, apex_height * MIN_VISIBLE_FRACTION)
    return {**element, "dimensions": dims}


def apply_progress(elements: list[dict], completed_fraction: float) -> list[dict]:
    """Predict which of `elements` (the /model shape: type/position/rotation/
    dimensions/...) exist, and how much of each is built, at
    `completed_fraction` (0-1) overall completion. Elements whose stage
    hasn't started yet are dropped entirely."""
    completed_fraction = max(0.0, min(1.0, completed_fraction))
    result: list[dict] = []

    for element in elements:
        stage = TYPE_TO_STAGE.get(element["type"])
        if stage is None:
            result.append(element)  # unknown type -- pass through unchanged rather than drop
            continue

        progress = stage_progress(stage, completed_fraction)
        if progress <= 0.0:
            continue  # this stage hasn't started -- not built yet, don't render it

        if element["type"] == "footing":
            result.append(element)  # poured in one activity -- present once the stage has begun
        elif element["type"] == "roof":
            result.append(_grow_roof(element, progress))
        elif element["type"] == "gable_infill":
            result.append(_grow_gable_infill(element, progress))
        else:
            result.append(_grow_vertical(element, progress))

    return result
