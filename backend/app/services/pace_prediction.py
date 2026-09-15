"""
Phase 7 / Section 5.9 — Groq LLM Tool-Calling Orchestrator.

The LLM orchestrates a small set of deterministic tool functions rather than
computing final numbers itself -- arithmetic stays exact; the LLM's job is
interpreting ambiguous/missing inputs and writing the narrative summary
(BUILD.md Section 11: "Keep all material/date arithmetic in deterministic
tool functions called by the LLM -- never let the LLM compute final numbers
freehand.").

The Groq client is dependency-injected (`client` param) so the orchestration
loop itself -- tool dispatch, forcing a final structured answer -- is fully
unit-testable with a fake client, without a live GROQ_API_KEY or network call.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass

from app.services.construction_progress import stage_progress
from app.services.quantity_takeoff import (
    BrickSize,
    CementSandRatio,
    compute_quantity_takeoff_from_volume,
)

GROQ_MODEL = "openai/gpt-oss-120b"  # llama-3.3-70b-versatile (BUILD.md's original pick) has
# since been retired from Groq's hosted lineup; this is the largest currently-available
# model confirmed to support tool calling (checked live against the account's model list).
MAX_TOOL_ROUNDS = 10  # backstop against a runaway tool-calling loop. The real sequence needs up
# to 8 rounds now: material, water, [get_remaining x2 when a completed_fraction is given],
# brick days, cladding days, total days, submit -- 6 was exactly enough for the no-progress
# path and too tight for the completed_fraction one, which timed out in practice (confirmed
# live) once it needed a second get_remaining_quantity call for the added cladding trade.

# --- Deterministic tools (each directly callable and unit-testable on its own) ---

DEFAULT_BRICKS_PER_WORKER_PER_HOUR = 12.0  # a commonly cited masonry productivity
# rate for one mason laying standard bricks with mortar; varies a lot by wall
# type/skill in reality -- a documented, overridable default, not measured.
DEFAULT_CLADDING_SQFT_PER_WORKER_PER_HOUR = 15.0  # fixing corrugated steel sheeting
# (screwed to purlins/girts, no mortar curing) -- a separate, faster-per-sqft rule
# of thumb than bricklaying; tunable, not measured from this project.
DEFAULT_WATER_CEMENT_RATIO = 0.5  # by weight; standard practical range is ~0.4-0.6
CUFT_PER_CUM = 35.3147
KG_PER_CEMENT_BAG = 50.0
LITERS_PER_CUM_WATER = 1000.0


def calculate_material_needed(
    total_wall_volume_cuft: float,
    brick_length_in: float,
    brick_width_in: float,
    brick_height_in: float,
    cement_parts: float,
    sand_parts: float,
) -> dict:
    """Section 5.7's deterministic BOQ, exposed as an LLM tool."""
    result = compute_quantity_takeoff_from_volume(
        total_wall_volume_cuft,
        BrickSize(brick_length_in, brick_width_in, brick_height_in),
        CementSandRatio(cement_parts, sand_parts),
    )
    return {
        "brick_count": result.brick_count,
        "cement_bags": round(result.cement_bags, 1),
        "sand_volume_cuft": round(result.sand_volume_cuft, 2),
        "cement_volume_cuft": round(result.cement_volume_cuft, 2),
    }


def calculate_water_required(cement_bags: float, water_cement_ratio: float = DEFAULT_WATER_CEMENT_RATIO) -> dict:
    """Water needed for mixing, from the cement quantity (by weight ratio)."""
    cement_kg = cement_bags * KG_PER_CEMENT_BAG
    water_kg = cement_kg * water_cement_ratio
    return {"water_liters": round(water_kg, 1)}  # 1kg water ~= 1 liter


def calculate_days_required(
    brick_count: float,
    team_size: int,
    working_hours_per_day: float,
    bricks_per_worker_per_hour: float | None = None,
) -> dict:
    """Days to lay `brick_count` bricks with `team_size` workers.

    `brick_count` is a float, not an int: when a completed_fraction was
    given, the LLM feeds this the (rounded-to-2dp, still fractional) result
    of get_remaining_quantity, not a fresh whole-building count -- the tool
    schema used to require a strict JSON integer here, which made every
    live call in that path fail Groq's own argument validation before this
    function ever ran.

    `bricks_per_worker_per_hour` defaults to None, not the constant directly:
    since it's an optional tool parameter, Groq's model sometimes emits it as
    an explicit JSON null rather than omitting the key, which a `"type":
    "number"` schema rejects -- confirmed live (400 tool_use_failed on every
    completed_fraction call once brick_count could legitimately be 0). The
    schema below now allows null and this coerces it to the default."""
    if bricks_per_worker_per_hour is None:
        bricks_per_worker_per_hour = DEFAULT_BRICKS_PER_WORKER_PER_HOUR
    if team_size <= 0 or working_hours_per_day <= 0 or bricks_per_worker_per_hour <= 0:
        return {"days_required": None, "error": "team_size, working_hours_per_day must be positive"}
    bricks_per_day = team_size * working_hours_per_day * bricks_per_worker_per_hour
    days = brick_count / bricks_per_day
    return {"days_required": round(days, 1)}


def calculate_cladding_installation_days(
    cladding_area_sqft: float,
    team_size: int,
    working_hours_per_day: float,
    sqft_per_worker_per_hour: float | None = None,
) -> dict:
    """Days to install `cladding_area_sqft` of steel sheeting (the real
    long-wall clear-gap + gable-ridge-gap area, see envelope_takeoff.py's
    total_cladding_area_sqft) with a team of a given size. This trade is a
    real, separate quantity the render has always shown and labeled --
    previously never priced into any time estimate here, brick-only.

    `sqft_per_worker_per_hour` defaults to None (see calculate_days_required's
    docstring for why -- same null-vs-omitted tool-schema issue)."""
    if sqft_per_worker_per_hour is None:
        sqft_per_worker_per_hour = DEFAULT_CLADDING_SQFT_PER_WORKER_PER_HOUR
    if team_size <= 0 or working_hours_per_day <= 0 or sqft_per_worker_per_hour <= 0:
        return {"cladding_days_required": None, "error": "team_size, working_hours_per_day must be positive"}
    sqft_per_day = team_size * working_hours_per_day * sqft_per_worker_per_hour
    return {"cladding_days_required": round(cladding_area_sqft / sqft_per_day, 1)}


def calculate_total_days_required(brick_days_required: float, cladding_days_required: float) -> dict:
    """The two trades run sequentially (cladding needs the wall it sits on
    built first) -- a plain sum, but still routed through a tool rather than
    left to the model's own arithmetic, per this module's standing rule that
    every number is computed deterministically, never freehand."""
    return {"total_days_required": round(brick_days_required + cladding_days_required, 1)}


def calculate_remaining_brick_count(total_brick_count: float, completed_fraction: float) -> dict:
    """Real remaining brick count at `completed_fraction` (0-1) overall
    building completion -- NOT a flat (1 - completed_fraction) applied to
    the whole-building total. Brickwork maps to the real "wall" stage in
    the construction sequence (construction_progress.py); its window is
    30-65% of the overall build. At 65% overall, for example, the wall
    stage is already 100% done, so 0 bricks remain -- not 35% of the total,
    which a stage-blind calculation would wrongly report (confirmed live:
    this was the exact bug before this fix)."""
    completed_fraction = max(0.0, min(1.0, completed_fraction))
    wall_progress = stage_progress("wall", completed_fraction)
    return {"remaining_brick_count": round(total_brick_count * (1.0 - wall_progress), 1)}


def calculate_remaining_cladding_area(total_cladding_area_sqft: float, completed_fraction: float) -> dict:
    """Real remaining cladding area at `completed_fraction` (0-1) overall
    building completion. Cladding maps to the real "cladding" stage
    (65-85% of the overall build) -- at 65% overall, cladding hasn't
    started at all, so the FULL area remains, not 35% of it."""
    completed_fraction = max(0.0, min(1.0, completed_fraction))
    cladding_progress = stage_progress("cladding", completed_fraction)
    return {"remaining_cladding_area_sqft": round(total_cladding_area_sqft * (1.0 - cladding_progress), 1)}


TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "calculate_material_needed",
            "description": "Compute brick count and cement/sand volumes from a total wall volume, brick size, and cement:sand ratio.",
            "parameters": {
                "type": "object",
                "properties": {
                    "total_wall_volume_cuft": {"type": "number"},
                    "brick_length_in": {"type": "number"},
                    "brick_width_in": {"type": "number"},
                    "brick_height_in": {"type": "number"},
                    "cement_parts": {"type": "number"},
                    "sand_parts": {"type": "number"},
                },
                "required": [
                    "total_wall_volume_cuft",
                    "brick_length_in",
                    "brick_width_in",
                    "brick_height_in",
                    "cement_parts",
                    "sand_parts",
                ],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "calculate_water_required",
            "description": "Compute water (liters) needed for the mortar mix from the cement quantity.",
            "parameters": {
                "type": "object",
                "properties": {
                    "cement_bags": {"type": "number"},
                    "water_cement_ratio": {"type": "number"},
                },
                "required": ["cement_bags"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "calculate_days_required",
            "description": "Compute days required to lay a given brick count with a team of a given size working a given number of hours per day.",
            "parameters": {
                "type": "object",
                "properties": {
                    "brick_count": {
                        "type": "number",
                        "description": "May be fractional when this is a remaining quantity (from get_remaining_quantity), not a fresh whole-building count.",
                    },
                    "team_size": {"type": "integer"},
                    "working_hours_per_day": {"type": "number"},
                    "bricks_per_worker_per_hour": {
                        "type": ["number", "null"],
                        "description": "Omit or pass null to use the standard productivity default.",
                    },
                },
                "required": ["brick_count", "team_size", "working_hours_per_day"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "calculate_cladding_installation_days",
            "description": "Compute days required to install a given area of steel cladding/sheeting (the building's real long-wall clear-gap + gable-ridge-gap area, from the 'building' context's cladding_area_sqft) with a team of a given size.",
            "parameters": {
                "type": "object",
                "properties": {
                    "cladding_area_sqft": {"type": "number"},
                    "team_size": {"type": "integer"},
                    "working_hours_per_day": {"type": "number"},
                    "sqft_per_worker_per_hour": {
                        "type": ["number", "null"],
                        "description": "Omit or pass null to use the standard productivity default.",
                    },
                },
                "required": ["cladding_area_sqft", "team_size", "working_hours_per_day"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "calculate_total_days_required",
            "description": "Sum the bricklaying days and cladding installation days into the total days required (the two trades run sequentially).",
            "parameters": {
                "type": "object",
                "properties": {
                    "brick_days_required": {"type": "number"},
                    "cladding_days_required": {"type": "number"},
                },
                "required": ["brick_days_required", "cladding_days_required"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "calculate_remaining_brick_count",
            "description": "Compute the REAL remaining brick count at a given overall completion fraction, using the actual construction sequence (brickwork maps to the wall-building stage, not a flat fraction of the whole project). Use this instead of applying completed_fraction directly to the brick total.",
            "parameters": {
                "type": "object",
                "properties": {
                    "total_brick_count": {"type": "number"},
                    "completed_fraction": {"type": "number"},
                },
                "required": ["total_brick_count", "completed_fraction"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "calculate_remaining_cladding_area",
            "description": "Compute the REAL remaining cladding area (sqft) at a given overall completion fraction, using the actual construction sequence (cladding is its own later stage, not a flat fraction of the whole project). Use this instead of applying completed_fraction directly to cladding_area_sqft.",
            "parameters": {
                "type": "object",
                "properties": {
                    "total_cladding_area_sqft": {"type": "number"},
                    "completed_fraction": {"type": "number"},
                },
                "required": ["total_cladding_area_sqft", "completed_fraction"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "submit_prediction",
            "description": "Submit the final pace prediction. Call this exactly once, after using the other tools to compute every number it references.",
            "parameters": {
                "type": "object",
                "properties": {
                    "completion_date": {
                        "type": "string",
                        "description": "ISO 8601 date (YYYY-MM-DD) the work is predicted to complete.",
                    },
                    "material_needed": {
                        "type": "object",
                        "description": "The material_needed dict returned by calculate_material_needed (plus water_liters if computed).",
                    },
                    "narrative_summary": {
                        "type": "string",
                        "description": "A short (2-4 sentence) plain-language summary of the pace prediction and any assumptions made.",
                    },
                },
                "required": ["completion_date", "material_needed", "narrative_summary"],
            },
        },
    },
]

TOOL_IMPLEMENTATIONS = {
    "calculate_material_needed": calculate_material_needed,
    "calculate_water_required": calculate_water_required,
    "calculate_days_required": calculate_days_required,
    "calculate_cladding_installation_days": calculate_cladding_installation_days,
    "calculate_total_days_required": calculate_total_days_required,
    "calculate_remaining_brick_count": calculate_remaining_brick_count,
    "calculate_remaining_cladding_area": calculate_remaining_cladding_area,
}

SYSTEM_PROMPT = """You are a construction pace-prediction assistant for an
industrial shed/godown structural drawing set (a 4-sided rectangular
envelope -- two long walls, two gable end walls -- not a room-based
architectural floor plan). You are given a bill of quantities (total wall
volume) and construction metrics (brick size, cement:sand ratio, water
requirement, team size, working hours/day), a "building" object describing
the real extracted structure (overall length/width, wall-top/eaves/ridge
levels, wall thickness, the per-side wall schedule, and cladding_area_sqft
-- the real steel-sheeting area for the long-wall clear gaps and gable
ridge gaps above the brick wall, a separate trade from bricklaying), and
possibly a completed_fraction from site progress photos.

The building has TWO real trades with their own time cost: bricklaying
(the wall sides) AND cladding installation (cladding_area_sqft, in the
"building" context) -- they run sequentially, since cladding needs the
wall it sits on built first. NEVER report a completion date based on
bricklaying time alone; the render and the report both show the cladding
gaps as real quantities, and skipping them silently understates the
schedule.

If a completed_fraction is given, it is OVERALL building completion, not
per-trade -- the two trades do NOT progress together, and applying the
same fraction to both is wrong. Brickwork and cladding happen at
DIFFERENT points in the real construction sequence (foundation, then
steel frame, then brickwork, then cladding, then roof), so e.g. at 65%
overall complete, brickwork can already be 100% done (0 bricks left) while
cladding hasn't started at all (100% of it left) -- never assume they move
together. calculate_remaining_brick_count and calculate_remaining_cladding_area
already know this real sequence internally; always call them (never
compute a "remaining fraction" yourself) whenever completed_fraction is
given.

You MUST use the provided tools for every calculation -- never compute a
number yourself. Work in this order:
  1. calculate_material_needed -- get brick_count and cement_bags.
  2. calculate_water_required -- using the cement_bags from step 1.
  3. If a completed_fraction is given, call calculate_remaining_brick_count
     on the brick_count from step 1, and use the remaining amount in step 4.
  4. calculate_days_required -- using the (remaining, if applicable) brick_count.
  5. If a completed_fraction is given, call calculate_remaining_cladding_area
     on cladding_area_sqft from the "building" context, and use the
     remaining amount in step 6. If no completed_fraction was given, use
     cladding_area_sqft as-is.
  6. calculate_cladding_installation_days -- using the (remaining, if
     applicable) cladding area from step 5.
  7. calculate_total_days_required -- using the brick days from step 4 and
     the cladding days from step 6. This total, not step 4 alone, is the
     real days_required.
  8. Call submit_prediction exactly once with the completion date (today's
     date, provided in the user message, plus the total days_required from
     step 7), the material_needed dict, and a short narrative summary.

The narrative summary MUST reference the actual building it's describing
(its real length/width and wall height, and the per-side schedule when
relevant -- e.g. that the two long walls carry most of the brick count) --
never write a generic summary that would read the same for a building of
any other size.
"""


@dataclass
class PacePrediction:
    completion_date: str
    material_needed: dict
    narrative_summary: str
    tool_calls_made: list[str]
    days_required: float | None = None  # captured from calculate_days_required's
    # result during orchestration -- useful to callers (e.g. the suggestions
    # endpoint) beyond what's in material_needed/narrative_summary alone.


def _default_client():
    """Lazily import + construct the real Groq client, so importing this module
    doesn't require the `groq` package's API key to be set unless it's actually used."""
    from groq import Groq

    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        raise RuntimeError(
            "GROQ_API_KEY is not set. Set it in the environment (see BUILD.md Section 9) "
            "before calling predict_pace, or pass an explicit `client`."
        )
    return Groq(api_key=api_key)


def predict_pace(
    total_wall_volume_cuft: float,
    brick_size: BrickSize,
    cement_sand_ratio: CementSandRatio,
    team_size: int,
    working_hours_per_day: float,
    today_iso: str,
    completed_fraction: float | None = None,
    building_context: dict | None = None,
    client=None,
    model: str = GROQ_MODEL,
) -> PacePrediction:
    """Run the tool-calling loop to completion and return the structured prediction.

    `building_context` is the real extracted building (dimension analysis +
    per-side wall schedule from envelope_report.py), passed through so the
    model's narrative is grounded in this specific structure instead of
    reading the same regardless of what was uploaded."""
    client = client or _default_client()

    user_message = {
        "role": "user",
        "content": json.dumps(
            {
                "today": today_iso,
                "total_wall_volume_cuft": total_wall_volume_cuft,
                "brick_length_in": brick_size.length_in,
                "brick_width_in": brick_size.width_in,
                "brick_height_in": brick_size.height_in,
                "cement_parts": cement_sand_ratio.cement_parts,
                "sand_parts": cement_sand_ratio.sand_parts,
                "team_size": team_size,
                "working_hours_per_day": working_hours_per_day,
                "completed_fraction": completed_fraction,
                "building": building_context,
            }
        ),
    }
    messages = [{"role": "system", "content": SYSTEM_PROMPT}, user_message]

    tool_calls_made: list[str] = []
    last_brick_days_required: float | None = None
    last_total_days_required: float | None = None
    # Once the deterministic math is done (calculate_total_days_required has
    # run, or there's no cladding to account for and calculate_days_required
    # alone is the final number), force submit_prediction instead of leaving
    # the next call to tool_choice="auto" -- confirmed live that the model
    # will sometimes just narrate the already-computed answer as plain text
    # at that point instead of calling the tool, which this loop treats as a
    # hard failure (no partial-answer fallback, per this file's "never let
    # the LLM compute final numbers freehand" rule -- the tool call is what
    # carries the structured completion_date/material_needed/narrative).
    has_cladding_data = bool((building_context or {}).get("cladding_area_sqft"))

    for _round in range(MAX_TOOL_ROUNDS):
        ready_to_submit = last_total_days_required is not None or (
            not has_cladding_data and last_brick_days_required is not None
        )
        tool_choice = (
            {"type": "function", "function": {"name": "submit_prediction"}} if ready_to_submit else "auto"
        )
        response = client.chat.completions.create(
            model=model,
            messages=messages,
            tools=TOOLS,
            tool_choice=tool_choice,
        )
        choice = response.choices[0].message
        tool_calls = getattr(choice, "tool_calls", None)

        if not tool_calls:
            raise RuntimeError(
                "Model returned no tool call and didn't submit a prediction "
                f"(round {_round}); last content: {choice.content!r}"
            )

        messages.append({"role": "assistant", "content": choice.content, "tool_calls": tool_calls})

        for call in tool_calls:
            name = call.function.name
            args = json.loads(call.function.arguments)
            tool_calls_made.append(name)

            if name == "submit_prediction":
                # Prefer the combined brick+cladding total; fall back to
                # brick-only only if the model somehow never combined them
                # (e.g. a building_context with no cladding_area_sqft).
                final_days_required = (
                    last_total_days_required if last_total_days_required is not None else last_brick_days_required
                )
                return PacePrediction(
                    completion_date=args["completion_date"],
                    material_needed=args["material_needed"],
                    narrative_summary=args["narrative_summary"],
                    tool_calls_made=tool_calls_made,
                    days_required=final_days_required,
                )

            impl = TOOL_IMPLEMENTATIONS.get(name)
            if impl is None:
                result = {"error": f"unknown tool {name!r}"}
            else:
                result = impl(**args)
                if name == "calculate_days_required":
                    last_brick_days_required = result.get("days_required")
                elif name == "calculate_total_days_required":
                    last_total_days_required = result.get("total_days_required")

            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call.id,
                    "name": name,
                    "content": json.dumps(result),
                }
            )

    raise RuntimeError(f"Exceeded {MAX_TOOL_ROUNDS} tool-calling rounds without a submit_prediction call")
