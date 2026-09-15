"""Validates the Groq tool-calling orchestrator (Section 5.9): the deterministic
tool functions on their own, and the orchestration loop against a fake Groq
client (no network call / API key needed)."""

import json
import math

import pytest

from app.services.quantity_takeoff import BrickSize, CementSandRatio
from app.services.pace_prediction import (
    calculate_cladding_installation_days,
    calculate_days_required,
    calculate_material_needed,
    calculate_remaining_brick_count,
    calculate_remaining_cladding_area,
    calculate_total_days_required,
    calculate_water_required,
    predict_pace,
)
from tests.fake_groq import FakeGroqClient, FakeMessage, FakeResponse, FakeToolCall


# --- Deterministic tool functions ------------------------------------------


def test_calculate_material_needed():
    result = calculate_material_needed(
        total_wall_volume_cuft=100.0,
        brick_length_in=9,
        brick_width_in=4.5,
        brick_height_in=3,
        cement_parts=1,
        sand_parts=5,
    )
    assert result["brick_count"] > 0
    assert result["cement_bags"] > 0
    assert result["sand_volume_cuft"] > result["cement_volume_cuft"]  # 1:5 ratio


def test_calculate_water_required():
    result = calculate_water_required(cement_bags=10, water_cement_ratio=0.5)
    # 10 bags * 50kg = 500kg cement; water = 500*0.5 = 250kg ~= 250 liters
    assert math.isclose(result["water_liters"], 250.0)


def test_calculate_days_required():
    result = calculate_days_required(brick_count=1200, team_size=2, working_hours_per_day=8, bricks_per_worker_per_hour=12)
    # bricks/day = 2*8*12 = 192; days = 1200/192 = 6.25 (rounded to 1 decimal in the result)
    assert math.isclose(result["days_required"], 6.25, abs_tol=0.05)


def test_calculate_days_required_accepts_fractional_brick_count():
    # Real bug this guards against: get_remaining_quantity always returns a
    # rounded-but-fractional float (e.g. 7326.2), never a whole number --
    # calculate_days_required must not choke on that.
    result = calculate_days_required(brick_count=7326.2, team_size=5, working_hours_per_day=8)
    assert result["days_required"] is not None
    assert result["days_required"] > 0


def test_calculate_days_required_tool_schema_accepts_fractional_brick_count():
    """Guards the actual failure mode: Groq validates tool-call arguments
    against this schema server-side, before calculate_days_required's own
    Python body ever runs. A brick_count declared as a strict JSON
    "integer" made every live call with a completed_fraction (which always
    produces a fractional remaining quantity) fail with a 400 from Groq --
    confirmed live, not hypothetical."""
    from app.services.pace_prediction import TOOLS

    days_tool = next(t for t in TOOLS if t["function"]["name"] == "calculate_days_required")
    assert days_tool["function"]["parameters"]["properties"]["brick_count"]["type"] == "number"


def test_calculate_days_required_rejects_invalid_inputs():
    result = calculate_days_required(brick_count=1000, team_size=0, working_hours_per_day=8)
    assert result["days_required"] is None
    assert "error" in result


def test_remaining_brick_count_is_zero_once_wall_stage_is_done():
    # wall stage window is 30-65% -- at 65% overall it's fully finished
    result = calculate_remaining_brick_count(total_brick_count=20932, completed_fraction=0.65)
    assert result["remaining_brick_count"] == 0.0


def test_remaining_brick_count_is_full_before_wall_stage_starts():
    # wall stage hasn't started at all before 30% overall
    result = calculate_remaining_brick_count(total_brick_count=20932, completed_fraction=0.20)
    assert result["remaining_brick_count"] == 20932.0


def test_remaining_brick_count_partway_through_wall_stage():
    # wall stage is 30-65% (35 points wide); at 47.5% we're exactly halfway through it
    result = calculate_remaining_brick_count(total_brick_count=1000, completed_fraction=0.475)
    assert math.isclose(result["remaining_brick_count"], 500.0, abs_tol=0.5)


def test_remaining_cladding_area_is_full_before_cladding_stage_starts():
    # cladding stage window is 65-85% -- at 65% overall it hasn't started,
    # even though brickwork (wall stage, 30-65%) is already fully done.
    # This is the exact bug being fixed: the two trades do NOT move together.
    result = calculate_remaining_cladding_area(total_cladding_area_sqft=2835.0, completed_fraction=0.65)
    assert result["remaining_cladding_area_sqft"] == 2835.0


def test_remaining_cladding_area_is_zero_once_cladding_stage_is_done():
    result = calculate_remaining_cladding_area(total_cladding_area_sqft=2835.0, completed_fraction=0.85)
    assert result["remaining_cladding_area_sqft"] == 0.0


def test_remaining_quantities_clamp_fraction_outside_0_1():
    assert calculate_remaining_brick_count(1000, -0.5)["remaining_brick_count"] == 1000.0
    assert calculate_remaining_brick_count(1000, 1.5)["remaining_brick_count"] == 0.0


def test_calculate_cladding_installation_days():
    result = calculate_cladding_installation_days(
        cladding_area_sqft=2835.0, team_size=5, working_hours_per_day=8, sqft_per_worker_per_hour=15.0
    )
    # sqft/day = 5*8*15 = 600; days = 2835/600 = 4.725
    assert math.isclose(result["cladding_days_required"], 4.725, abs_tol=0.05)


def test_calculate_cladding_installation_days_rejects_invalid_inputs():
    result = calculate_cladding_installation_days(cladding_area_sqft=1000, team_size=0, working_hours_per_day=8)
    assert result["cladding_days_required"] is None
    assert "error" in result


def test_calculate_total_days_required_sums_both_trades():
    result = calculate_total_days_required(brick_days_required=43.6, cladding_days_required=4.7)
    assert math.isclose(result["total_days_required"], 48.3, abs_tol=0.01)


# --- Orchestration loop, against a fake Groq client -------------------------


def test_predict_pace_runs_full_tool_sequence_and_parses_submission():
    responses = [
        FakeResponse(
            FakeMessage(None, [FakeToolCall("call_1", "calculate_material_needed", {
                "total_wall_volume_cuft": 100.0,
                "brick_length_in": 9, "brick_width_in": 4.5, "brick_height_in": 3,
                "cement_parts": 1, "sand_parts": 5,
            })])
        ),
        FakeResponse(
            FakeMessage(None, [FakeToolCall("call_2", "calculate_water_required", {"cement_bags": 5})])
        ),
        FakeResponse(
            FakeMessage(None, [FakeToolCall("call_3", "calculate_days_required", {
                "brick_count": 1000, "team_size": 4, "working_hours_per_day": 8,
            })])
        ),
        FakeResponse(
            FakeMessage(None, [FakeToolCall("call_4", "submit_prediction", {
                "completion_date": "2026-10-01",
                "material_needed": {"brick_count": 1000, "cement_bags": 5},
                "narrative_summary": "On track for early October completion.",
            })])
        ),
    ]
    client = FakeGroqClient(responses)

    result = predict_pace(
        total_wall_volume_cuft=100.0,
        brick_size=BrickSize(9, 4.5, 3),
        cement_sand_ratio=CementSandRatio(1, 5),
        team_size=4,
        working_hours_per_day=8,
        today_iso="2026-08-20",
        client=client,
    )

    assert result.completion_date == "2026-10-01"
    assert result.material_needed["brick_count"] == 1000
    assert "October" in result.narrative_summary
    # brick_count=1000, team_size=4, hours=8, default 12 bricks/worker/hr -> 1000/384=2.6
    assert math.isclose(result.days_required, 2.6, abs_tol=0.05)
    assert result.tool_calls_made == [
        "calculate_material_needed",
        "calculate_water_required",
        "calculate_days_required",
        "submit_prediction",
    ]
    assert client.chat.completions.calls == 4


def test_predict_pace_days_required_is_brick_plus_cladding_total():
    """The real fix: days_required must reflect BOTH trades, not just
    bricklaying -- previously the render/report showed a real cladding
    quantity that the pace prediction silently never accounted for."""
    responses = [
        FakeResponse(
            FakeMessage(None, [FakeToolCall("call_1", "calculate_material_needed", {
                "total_wall_volume_cuft": 100.0,
                "brick_length_in": 9, "brick_width_in": 4.5, "brick_height_in": 3,
                "cement_parts": 1, "sand_parts": 5,
            })])
        ),
        FakeResponse(
            FakeMessage(None, [FakeToolCall("call_2", "calculate_water_required", {"cement_bags": 5})])
        ),
        FakeResponse(
            FakeMessage(None, [FakeToolCall("call_3", "calculate_days_required", {
                "brick_count": 1000, "team_size": 4, "working_hours_per_day": 8,
            })])
        ),
        FakeResponse(
            FakeMessage(None, [FakeToolCall("call_4", "calculate_cladding_installation_days", {
                "cladding_area_sqft": 2835.0, "team_size": 4, "working_hours_per_day": 8,
            })])
        ),
        FakeResponse(
            FakeMessage(None, [FakeToolCall("call_5", "calculate_total_days_required", {
                "brick_days_required": 2.6, "cladding_days_required": 5.9,
            })])
        ),
        FakeResponse(
            FakeMessage(None, [FakeToolCall("call_6", "submit_prediction", {
                "completion_date": "2026-10-08",
                "material_needed": {"brick_count": 1000, "cement_bags": 5},
                "narrative_summary": "Brickwork plus cladding installation, done by October 8.",
            })])
        ),
    ]
    client = FakeGroqClient(responses)

    result = predict_pace(
        total_wall_volume_cuft=100.0,
        brick_size=BrickSize(9, 4.5, 3),
        cement_sand_ratio=CementSandRatio(1, 5),
        team_size=4,
        working_hours_per_day=8,
        today_iso="2026-08-20",
        building_context={"cladding_area_sqft": 2835.0},
        client=client,
    )

    # Must be the combined total (8.5), not just the brick days (2.6) from
    # calculate_days_required alone.
    assert math.isclose(result.days_required, 8.5, abs_tol=0.01)
    assert "calculate_cladding_installation_days" in result.tool_calls_made
    assert "calculate_total_days_required" in result.tool_calls_made


def test_predict_pace_includes_building_context_in_the_prompt():
    responses = [
        FakeResponse(
            FakeMessage(None, [FakeToolCall("call_1", "calculate_material_needed", {
                "total_wall_volume_cuft": 100.0,
                "brick_length_in": 9, "brick_width_in": 4.5, "brick_height_in": 3,
                "cement_parts": 1, "sand_parts": 5,
            })])
        ),
        FakeResponse(
            FakeMessage(None, [FakeToolCall("call_2", "calculate_water_required", {"cement_bags": 5})])
        ),
        FakeResponse(
            FakeMessage(None, [FakeToolCall("call_3", "calculate_days_required", {
                "brick_count": 1000, "team_size": 4, "working_hours_per_day": 8,
            })])
        ),
        FakeResponse(
            FakeMessage(None, [FakeToolCall("call_4", "submit_prediction", {
                "completion_date": "2026-10-01",
                "material_needed": {"brick_count": 1000, "cement_bags": 5},
                "narrative_summary": "On track.",
            })])
        ),
    ]
    client = FakeGroqClient(responses)
    building_context = {"building_length_ft": 130.25, "building_width_ft": 51.5}

    predict_pace(
        total_wall_volume_cuft=100.0,
        brick_size=BrickSize(9, 4.5, 3),
        cement_sand_ratio=CementSandRatio(1, 5),
        team_size=4,
        working_hours_per_day=8,
        today_iso="2026-08-20",
        building_context=building_context,
        client=client,
    )

    # messages[1] is the original user message -- untouched by the loop, which
    # only appends further messages after it.
    sent_user_message = json.loads(client.chat.completions.last_kwargs["messages"][1]["content"])
    assert sent_user_message["building"] == building_context


def test_predict_pace_raises_if_model_never_calls_a_tool():
    responses = [FakeResponse(FakeMessage("I refuse to use tools.", None))]
    client = FakeGroqClient(responses)

    with pytest.raises(RuntimeError, match="no tool call"):
        predict_pace(
            total_wall_volume_cuft=100.0,
            brick_size=BrickSize(9, 4.5, 3),
            cement_sand_ratio=CementSandRatio(1, 5),
            team_size=4,
            working_hours_per_day=8,
            today_iso="2026-08-20",
            client=client,
        )


def test_predict_pace_raises_if_it_never_submits(monkeypatch):
    import app.services.pace_prediction as pp

    monkeypatch.setattr(pp, "MAX_TOOL_ROUNDS", 2)
    loop_response = FakeResponse(
        FakeMessage(None, [FakeToolCall("call_x", "calculate_water_required", {"cement_bags": 1})])
    )
    client = FakeGroqClient([loop_response, loop_response])

    with pytest.raises(RuntimeError, match="Exceeded"):
        predict_pace(
            total_wall_volume_cuft=100.0,
            brick_size=BrickSize(9, 4.5, 3),
            cement_sand_ratio=CementSandRatio(1, 5),
            team_size=4,
            working_hours_per_day=8,
            today_iso="2026-08-20",
            client=client,
        )


def test_predict_pace_requires_api_key_when_no_client_given(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="GROQ_API_KEY"):
        predict_pace(
            total_wall_volume_cuft=100.0,
            brick_size=BrickSize(9, 4.5, 3),
            cement_sand_ratio=CementSandRatio(1, 5),
            team_size=4,
            working_hours_per_day=8,
            today_iso="2026-08-20",
        )
