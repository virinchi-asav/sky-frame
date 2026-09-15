"""Validates the assembled envelope report (Section 5.4/5.7) and the AI
context it exposes for the Groq orchestrator (Section 5.9/5.10)."""

import pytest

from app.services.envelope_report import build_envelope_report, report_to_ai_context
from app.services.envelope_takeoff import compute_envelope_takeoff
from app.services.plan_analysis import PlanAnalysis
from app.services.quantity_takeoff import BrickSize, CementSandRatio
from app.services.section_analysis import SectionAnalysis


def _report():
    plan = PlanAnalysis(length_in=130.25 * 12.0, width_in=51.5 * 12.0, openings=[])
    section = SectionAnalysis(
        ffl_height_in=4.0 * 12.0, wall_height_in=9.0 * 12.0, steel_extension_in=7.0 * 12.0,
        wall_thickness_in=9.0, roof_rise_in=5.6458 * 12.0, has_ridge_data=True,
        steel_column_size_in=8.6614,
    )
    envelope = compute_envelope_takeoff(plan, section)
    return build_envelope_report(envelope, BrickSize(9, 4, 3), CementSandRatio(1, 5), mason_count=5, helper_count=3)


def test_schedule_has_all_four_sides_with_bricks():
    report = _report()
    names = {s.name for s in report.schedule}
    assert names == {"East Long Wall", "West Long Wall", "North Gable Wall", "South Gable Wall"}
    assert all(s.bricks_required > 0 for s in report.schedule)


def test_ai_context_carries_real_dimensions_and_schedule():
    context = report_to_ai_context(_report())
    assert context["building_length_ft"] == 130.25
    assert context["building_width_ft"] == 51.5
    assert context["wall_top_level_ft"] == 13.0
    assert context["eaves_level_ft"] == 20.0
    assert len(context["wall_schedule"]) == 4
    assert context["total_bricks"] > 0
    assert context["total_cement_bags"] > 0


def test_ai_context_carries_assumptions_through():
    context = report_to_ai_context(_report())
    assert context["assumptions"] == []  # no openings, real ridge data -> nothing assumed


def test_ai_context_carries_cladding_time_breakdown():
    """The real bug being fixed: cladding installation time used to be
    completely absent from the AI's context, so it could never mention or
    account for it."""
    context = report_to_ai_context(_report())
    assert context["cladding_area_sqft"] > 0
    assert context["brick_working_days"] > 0
    assert context["cladding_working_days"] > 0
    assert context["total_working_days"] == pytest.approx(
        context["brick_working_days"] + context["cladding_working_days"]
    )
