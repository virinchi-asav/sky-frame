"""
Assembles the full "4-Sided Envelope Quantity Takeoff" report (BUILD.md
Section 5.4/5.7, new scope), matching the reference image's structure:
Dimension Analysis, 4-Sided Wall Quantities & Schedule (per-side table with
per-side brick count), Total Material Required.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.services.envelope_takeoff import EnvelopeTakeoff
from app.services.material_takeoff import MaterialTakeoff, calculate_brick_count, compute_material_takeoff
from app.services.quantity_takeoff import BrickSize, CementSandRatio


@dataclass
class WallSideSchedule:
    name: str
    length_ft: float
    height_ft: float
    gross_area_sqft: float
    net_area_sqft: float
    bricks_required: int


@dataclass
class EnvelopeReport:
    envelope: EnvelopeTakeoff
    schedule: list[WallSideSchedule]
    material: MaterialTakeoff


def build_envelope_report(
    envelope: EnvelopeTakeoff,
    brick_size: BrickSize,
    cement_sand_ratio: CementSandRatio,
    mason_count: int,
    helper_count: int = 0,
) -> EnvelopeReport:
    schedule = [
        WallSideSchedule(
            name=side.name,
            length_ft=side.length_ft,
            height_ft=side.height_ft,
            gross_area_sqft=side.gross_area_sqft,
            net_area_sqft=side.net_area_sqft,
            bricks_required=calculate_brick_count(side.net_area_sqft, brick_size),
        )
        for side in envelope.sides
    ]
    material = compute_material_takeoff(envelope, brick_size, cement_sand_ratio, mason_count, helper_count)
    return EnvelopeReport(envelope=envelope, schedule=schedule, material=material)


def report_to_ai_context(report: EnvelopeReport) -> dict:
    """The real extracted building, as a plain dict -- passed to the Groq
    orchestrator (pace_prediction.py, suggestions.py) so its output is
    grounded in this specific structure instead of reading the same
    regardless of what was uploaded."""
    envelope = report.envelope
    return {
        "building_length_ft": envelope.building_length_ft,
        "building_width_ft": envelope.building_width_ft,
        "wall_thickness_in": envelope.wall_thickness_in,
        "ffl_level_ft": envelope.ffl_level_ft,
        "wall_top_level_ft": envelope.wall_top_level_ft,
        "eaves_level_ft": envelope.eaves_level_ft,
        "ridge_level_ft": envelope.ridge_level_ft,
        "wall_schedule": [
            {
                "side": s.name,
                "length_ft": s.length_ft,
                "net_area_sqft": s.net_area_sqft,
                "bricks_required": s.bricks_required,
            }
            for s in report.schedule
        ],
        "total_bricks": report.material.brick_count,
        "total_cement_bags": report.material.cement_bags,
        "total_sand_volume_cuft": report.material.sand_volume_cuft,
        "brick_working_days": report.material.brick_working_days,
        "cladding_area_sqft": report.material.cladding_area_sqft,
        "cladding_working_days": report.material.cladding_working_days,
        "total_working_days": report.material.working_days,
        "assumptions": envelope.assumptions,
    }


if __name__ == "__main__":
    from app.services.pdf_parser import parse_pdf
    from app.services.plan_analysis import parse_plan
    from app.services.section_analysis import parse_section

    plan_page = parse_pdf("../samples/PLAN-Model.pdf")[0]
    section_page = parse_pdf("../samples/SECTION -Model.pdf")[0]
    plan = parse_plan(plan_page.words)
    section = parse_section(section_page.words)

    from app.services.envelope_takeoff import compute_envelope_takeoff

    envelope = compute_envelope_takeoff(plan, section)
    report = build_envelope_report(
        envelope,
        brick_size=BrickSize(9.0, 4.0, 3.0),
        cement_sand_ratio=CementSandRatio(1.0, 5.0),
        mason_count=5,
        helper_count=3,
    )

    print("--- 1. Dimension Analysis ---")
    print(f"Wall Top (all 4 sides): +{envelope.wall_top_level_ft:.1f} ft")
    print(f"Eaves Level (E/W sides): +{envelope.eaves_level_ft:.1f} ft")
    print(f"Wall thickness: {envelope.wall_thickness_in}\"")

    print("\n--- 2. 4-Sided Wall Quantities & Schedule ---")
    for s in report.schedule:
        print(f"{s.name:<20} gross={s.gross_area_sqft:8.1f} sqft  net={s.net_area_sqft:8.1f} sqft  bricks={s.bricks_required}")
    print(f"{'Total':<20} gross={envelope.total_gross_area_sqft:8.1f} sqft  net={envelope.total_net_area_sqft:8.1f} sqft  bricks={report.material.brick_count}")

    print("\n--- 3. Total Material Required ---")
    print(f"Bricks: {report.material.brick_count} Nos")
    print(f"Cement: {report.material.cement_bags:.1f} bags (50kg)")
    print(f"Sand: {report.material.sand_volume_cuft:.1f} cu.ft")
    print(f"Working days: {report.material.working_days:.1f}")
