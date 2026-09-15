"""FastAPI app entrypoint.

Endpoints implemented so far (BUILD.md Section 5, shed-envelope scope):
  POST /api/import-shed-drawings          -- 5.1-5.4: parse the PLAN + SECTION
                                              sheets, persist, return the raw
                                              dimension/level extraction.
  GET  /api/project/{id}/envelope-report  -- 5.4/5.7: full 4-sided envelope
                                              wall quantities + material takeoff
                                              (Dimension Analysis / Schedule /
                                              Total Material Required).
  GET  /api/project/{id}/model            -- 6.1: element geometry for the renderer.
                                              Optional ?completed_fraction=0-1 runs the
                                              real construction-sequence simulation
                                              (5.8) instead of just returning the
                                              finished building.
  POST /api/project/{id}/predict-pace     -- 5.9: Groq tool-calling pace prediction.
  POST /api/project/{id}/suggestions      -- 5.10: Groq trade-off suggestions.
  POST /api/project/{id}/progress-photo   -- 5.8, phase 1: manual % input + optional
                                              photo (BUILD.md's own phased plan: manual
                                              first, real vision detection as an upgrade).
"""

from __future__ import annotations

import os
import shutil
import smtplib
import uuid
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()  # picks up backend/.env (GROQ_API_KEY, DATABASE_URL, UPLOAD_DIR) if present

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from groq import GroqError
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db import get_db, init_db
from app.models import Element, PaceEstimate, Project, ProgressSnapshot
from app.services.construction_progress import (
    STAGE_DAYS_ASSUMPTION_NOTE,
    apply_progress,
    estimate_stage_days,
    expected_fraction_from_elapsed_days,
)
from app.services.crew_scheduling import DEFAULT_LINEAR_FT_PER_MASON, allocate_crew_to_sides
from app.services.mailer import send_report_email
from app.services.vision_progress import estimate_progress_from_photo
from app.services.envelope_report import build_envelope_report, report_to_ai_context
from app.services.envelope_takeoff import compute_envelope_takeoff
from app.services.extrusion import extrude_envelope
from app.services.foundation_analysis import parse_foundation
from app.services.pace_prediction import predict_pace
from app.services.pdf_parser import parse_pdf
from app.services.plan_analysis import parse_plan
from app.services.quantity_takeoff import BrickSize, CementSandRatio
from app.services.section_analysis import parse_section
from app.services.suggestions import generate_suggestions

UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", "./uploads"))

app = FastAPI(title="BIM Construction Pace Predictor")


@app.on_event("startup")
def _startup() -> None:
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    init_db()


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


def _save_upload(file: UploadFile) -> Path:
    stored_name = f"{uuid.uuid4().hex}_{file.filename}"
    stored_path = UPLOAD_DIR / stored_name
    with stored_path.open("wb") as out:
        shutil.copyfileobj(file.file, out)
    return stored_path


@app.post("/api/import-shed-drawings")
async def import_shed_drawings(
    plan_pdf: UploadFile = File(...),
    section_pdf: UploadFile = File(...),
    foundation_pdf: UploadFile | None = File(None),
    name: str | None = Form(None),
    construction_start_date: str | None = Form(None),
    db: Session = Depends(get_db),
) -> dict:
    """Section 5.1-5.4: parse the PLAN + SECTION sheets of a shed/godown
    drawing set (plus an optional STR-01 Column & Footing sheet, for
    foundation geometry), persist the project, and return the raw
    dimension/level extraction. Call GET /api/project/{id}/envelope-report
    next for the full wall-quantity + material takeoff.

    `construction_start_date` (ISO date, e.g. "2026-08-01") is optional --
    when actual work on site began, for the /report endpoint's planned-vs-
    actual variance timeline. Falls back to this upload's own timestamp
    when not given, which is only right if the plans happen to be uploaded
    the same day ground breaks."""
    required_files = [plan_pdf, section_pdf] + ([foundation_pdf] if foundation_pdf is not None else [])
    for f in required_files:
        if not f.filename or not f.filename.lower().endswith(".pdf"):
            raise HTTPException(status_code=400, detail=f"Expected a .pdf file, got {f.filename!r}")

    parsed_start_date = None
    if construction_start_date:
        try:
            parsed_start_date = datetime.fromisoformat(construction_start_date)
        except ValueError as exc:
            raise HTTPException(
                status_code=400, detail=f"construction_start_date must be an ISO date, got {construction_start_date!r}"
            ) from exc

    plan_path = _save_upload(plan_pdf)
    section_path = _save_upload(section_pdf)
    foundation_path = _save_upload(foundation_pdf) if foundation_pdf is not None else None

    plan_page = parse_pdf(plan_path)[0]
    section_page = parse_pdf(section_path)[0]

    try:
        plan = parse_plan(plan_page.words)
        section = parse_section(section_page.words)
        foundation = parse_foundation(plan_page.words) if foundation_path is not None else None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    project = Project(
        name=name or plan_pdf.filename,
        pdf_file_path=str(plan_path),
        section_pdf_path=str(section_path),
        foundation_pdf_path=str(foundation_path) if foundation_path is not None else None,
        construction_start_date=parsed_start_date,
    )
    db.add(project)
    db.commit()
    db.refresh(project)

    # 5.5: extrude the 4-sided envelope (+ foundation, if that sheet was
    # given) immediately so GET /model has something to serve right away,
    # same as the old per-wall flow used to.
    envelope = compute_envelope_takeoff(plan, section)
    for element in extrude_envelope(envelope, foundation):
        db.add(
            Element(
                project_id=project.id,
                type=element.type,
                geometry_json={
                    "position": element.position,
                    "rotation": element.rotation,
                    "confidence": element.confidence,
                    "label": element.label,
                },
                source=element.source,
                dimensions_json=element.dimensions,
            )
        )
    db.commit()

    return {
        "project_id": project.id,
        "plan": {
            "length_ft": plan.length_ft,
            "width_ft": plan.width_ft,
            "door_count": plan.door_count,
            "window_count": plan.window_count,
        },
        "section": {
            "ffl_level_ft": section.ffl_height_in / 12.0,
            "wall_top_level_ft": section.wall_top_level_in / 12.0,
            "eaves_level_ft": section.eaves_level_in / 12.0,
            "wall_thickness_in": section.wall_thickness_in,
        },
        "foundation": (
            {"column_count": foundation.column_count, "footing_width_ft": foundation.footing_width_ft}
            if foundation is not None
            else None
        ),
    }


@app.get("/api/project/{project_id}/model")
def get_project_model(
    project_id: int, completed_fraction: float | None = None, db: Session = Depends(get_db)
) -> dict:
    """Section 6.1. `completed_fraction` (0-1), if given, doesn't just label the
    render -- it runs the real construction-sequence simulation (Section 5.8)
    and returns the building as it would actually look at that point: earlier
    stages (foundation, then walls, then cladding, then roof) grown from their
    real base, later stages not rendered at all yet."""
    project = _get_project_or_404(project_id, db)

    elements = [
        {
            "id": f"{el.type}-{el.id}",
            "type": el.type,
            "position": el.geometry_json.get("position"),
            "rotation": el.geometry_json.get("rotation"),
            "dimensions": el.dimensions_json,
            "source": el.source,
            "confidence": el.geometry_json.get("confidence"),
            "label": el.geometry_json.get("label"),
            "floor_index": el.geometry_json.get("floor_index"),
        }
        for el in project.elements
    ]
    if completed_fraction is not None:
        elements = apply_progress(elements, completed_fraction)

    return {"project_id": project.id, "name": project.name, "elements": elements}


@app.get("/api/project/{project_id}/envelope-report")
def get_envelope_report(
    project_id: int,
    brick_length_in: float = 9.0,
    brick_width_in: float = 4.0,
    brick_height_in: float = 3.0,
    cement_parts: float = 1.0,
    sand_parts: float = 5.0,
    mason_count: int = 5,
    helper_count: int = 3,
    db: Session = Depends(get_db),
) -> dict:
    """Section 5.4/5.7: the full "4-Sided Envelope Quantity Takeoff" --
    Dimension Analysis, per-side Wall Quantities & Schedule, Total Material
    Required -- matching the reference report structure. Re-parses the
    stored PLAN/SECTION sheets on each call so brick size / mix ratio /
    team size can be tuned without re-uploading."""
    project = _get_project_or_404(project_id, db)
    if not project.section_pdf_path:
        raise HTTPException(status_code=400, detail="This project has no SECTION sheet on file")

    report = _build_report_for_project(
        project,
        BrickSize(brick_length_in, brick_width_in, brick_height_in),
        CementSandRatio(cement_parts, sand_parts),
        mason_count,
        helper_count,
    )

    return {"project_id": project.id, **_envelope_report_payload(report)}


def _envelope_report_payload(report) -> dict:
    """The Dimension Analysis / Wall Schedule / Total Material Required shape
    shared by /envelope-report and /report -- factored out so the consolidated
    report (below) doesn't duplicate this dict literal."""
    envelope = report.envelope
    return {
        "dimension_analysis": {
            "building_length_ft": envelope.building_length_ft,
            "building_width_ft": envelope.building_width_ft,
            "wall_thickness_in": envelope.wall_thickness_in,
            "ffl_level_ft": envelope.ffl_level_ft,
            "wall_top_level_ft": envelope.wall_top_level_ft,
            "eaves_level_ft": envelope.eaves_level_ft,
        },
        "wall_schedule": [
            {
                "side": s.name,
                "length_ft": s.length_ft,
                "height_ft": s.height_ft,
                "gross_area_sqft": s.gross_area_sqft,
                "net_area_sqft": s.net_area_sqft,
                "bricks_required": s.bricks_required,
            }
            for s in report.schedule
        ],
        "total_material_required": {
            "bricks": report.material.brick_count,
            "cement_bags": report.material.cement_bags,
            "sand_volume_cuft": report.material.sand_volume_cuft,
            "brick_working_days": report.material.brick_working_days,
            "cladding_area_sqft": report.material.cladding_area_sqft,
            "cladding_working_days": report.material.cladding_working_days,
            "working_days": report.material.working_days,
        },
        "assumptions": envelope.assumptions,
    }


def _get_project_or_404(project_id: int, db: Session) -> Project:
    project = db.query(Project).filter_by(id=project_id).first()
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def _build_report_for_project(
    project: Project,
    brick_size: BrickSize,
    cement_sand_ratio: CementSandRatio,
    mason_count: int,
    helper_count: int,
):
    plan_page = parse_pdf(project.pdf_file_path)[0]
    section_page = parse_pdf(project.section_pdf_path)[0]
    plan = parse_plan(plan_page.words)
    section = parse_section(section_page.words)
    envelope = compute_envelope_takeoff(plan, section)
    return build_envelope_report(envelope, brick_size, cement_sand_ratio, mason_count, helper_count)


class PredictPaceRequest(BaseModel):
    brick_length_in: float = 9.0
    brick_width_in: float = 4.5
    brick_height_in: float = 3.0
    cement_parts: float = 1.0
    sand_parts: float = 5.0
    team_size: int
    working_hours_per_day: float
    completed_fraction: float | None = None


@app.post("/api/project/{project_id}/predict-pace")
def predict_pace_endpoint(project_id: int, req: PredictPaceRequest, db: Session = Depends(get_db)) -> dict:
    """Section 5.9: quantities come from the extracted BOQ automatically; only
    construction metrics are user-entered (Section 6.3)."""
    project = _get_project_or_404(project_id, db)
    if not project.section_pdf_path:
        raise HTTPException(status_code=400, detail="This project has no SECTION sheet on file")

    report = _build_report_for_project(
        project,
        BrickSize(req.brick_length_in, req.brick_width_in, req.brick_height_in),
        CementSandRatio(req.cement_parts, req.sand_parts),
        mason_count=req.team_size,
        helper_count=0,
    )
    total_volume_cuft = report.material.total_wall_volume_cuft

    try:
        prediction = predict_pace(
            total_wall_volume_cuft=total_volume_cuft,
            brick_size=BrickSize(req.brick_length_in, req.brick_width_in, req.brick_height_in),
            cement_sand_ratio=CementSandRatio(req.cement_parts, req.sand_parts),
            team_size=req.team_size,
            working_hours_per_day=req.working_hours_per_day,
            today_iso=datetime.now(timezone.utc).date().isoformat(),
            completed_fraction=req.completed_fraction,
            building_context=report_to_ai_context(report),
        )
    except (RuntimeError, GroqError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    completion_date = None
    try:
        completion_date = datetime.fromisoformat(prediction.completion_date)
    except ValueError:
        pass  # keep the raw string in the response even if it doesn't parse for storage

    db.add(
        PaceEstimate(
            project_id=project.id,
            completion_date=completion_date,
            material_needed_json=prediction.material_needed,
            narrative=prediction.narrative_summary,
        )
    )
    db.commit()

    return {
        "completion_date": prediction.completion_date,
        "material_needed": prediction.material_needed,
        "narrative_summary": prediction.narrative_summary,
        "days_required": prediction.days_required,
    }


class SuggestionsRequest(BaseModel):
    days_required: float
    team_size: int
    completion_date: str
    narrative_summary: str
    brick_length_in: float = 9.0
    brick_width_in: float = 4.0
    brick_height_in: float = 3.0
    cement_parts: float = 1.0
    sand_parts: float = 5.0


@app.post("/api/project/{project_id}/suggestions")
def suggestions_endpoint(project_id: int, req: SuggestionsRequest, db: Session = Depends(get_db)) -> dict:
    """Section 5.10: 2-4 short trade-off suggestions given the current pace + constraints."""
    project = _get_project_or_404(project_id, db)

    building_context = None
    if project.section_pdf_path:
        report = _build_report_for_project(
            project,
            BrickSize(req.brick_length_in, req.brick_width_in, req.brick_height_in),
            CementSandRatio(req.cement_parts, req.sand_parts),
            mason_count=req.team_size,
            helper_count=0,
        )
        building_context = report_to_ai_context(report)

    try:
        suggestions = generate_suggestions(
            days_required=req.days_required,
            team_size=req.team_size,
            completion_date=req.completion_date,
            narrative_summary=req.narrative_summary,
            building_context=building_context,
        )
    except (RuntimeError, GroqError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    return {"suggestions": suggestions}


@app.post("/api/project/{project_id}/progress-photo")
async def progress_photo_endpoint(
    project_id: int,
    completed_fraction: float | None = Form(None),
    element_id: int | None = Form(None),
    photo: UploadFile | None = File(None),
    db: Session = Depends(get_db),
) -> dict:
    """Section 5.8: manual completed_fraction input (0-1), OR -- checklist
    P2 -- if a photo is given with no completed_fraction, the vision model
    (vision_progress.py) estimates it from the photo instead. An explicit
    completed_fraction always wins over the photo when both are given: a
    human's stated value shouldn't be silently second-guessed by the AI's
    read of the same upload."""
    project = _get_project_or_404(project_id, db)

    if completed_fraction is None and photo is None:
        raise HTTPException(status_code=400, detail="Provide a completed_fraction, a photo, or both")
    if completed_fraction is not None and not (0.0 <= completed_fraction <= 1.0):
        raise HTTPException(status_code=400, detail="completed_fraction must be between 0 and 1")

    photo_path = "manual-entry-no-photo"
    if photo is not None:
        progress_dir = UPLOAD_DIR / "progress"
        progress_dir.mkdir(parents=True, exist_ok=True)
        stored_path = progress_dir / f"{uuid.uuid4().hex}_{photo.filename}"
        with stored_path.open("wb") as out:
            shutil.copyfileobj(photo.file, out)
        photo_path = str(stored_path)

    detection_source = "manual"
    detection_reasoning = None
    if completed_fraction is None:
        try:
            estimate = estimate_progress_from_photo(photo_path)
        except (RuntimeError, GroqError) as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        completed_fraction = estimate.completed_fraction
        detection_reasoning = estimate.reasoning
        detection_source = "vision_ai"

    snapshot = ProgressSnapshot(
        project_id=project.id,
        element_id=element_id,
        photo_path=photo_path,
        detected_value=completed_fraction,
        on_track=None,  # no plan-vs-detection comparison at capture time -- see the
        # /report endpoint's stage-aware variance check (checklist P0.2) for that
        detection_source=detection_source,
        detection_reasoning=detection_reasoning,
    )
    db.add(snapshot)
    db.commit()
    db.refresh(snapshot)

    return {
        "snapshot_id": snapshot.id,
        "completed_fraction": completed_fraction,
        "photo_path": photo_path,
        "detection_source": detection_source,
        "detection_reasoning": detection_reasoning,
        "note": "Manual entry." if detection_source == "manual" else "Estimated from the uploaded photo by vision AI.",
    }


@app.get("/api/project/{project_id}/report")
def get_project_report(
    project_id: int,
    brick_length_in: float = 9.0,
    brick_width_in: float = 4.0,
    brick_height_in: float = 3.0,
    cement_parts: float = 1.0,
    sand_parts: float = 5.0,
    mason_count: int = 5,
    helper_count: int = 3,
    db: Session = Depends(get_db),
) -> dict:
    """Reporting module -- the consolidated project report: the same
    Dimension Analysis / Wall Schedule / Total Material Required as
    /envelope-report, plus every AI pace prediction ever run for this
    project and the full site-progress log. Both of the latter were already
    being written to the database (predict-pace and /progress-photo persist
    a row on every call) but until now there was no endpoint that ever read
    them back -- this is that endpoint."""
    project = _get_project_or_404(project_id, db)
    if not project.section_pdf_path:
        raise HTTPException(status_code=400, detail="This project has no SECTION sheet on file")

    report = _build_report_for_project(
        project,
        BrickSize(brick_length_in, brick_width_in, brick_height_in),
        CementSandRatio(cement_parts, sand_parts),
        mason_count,
        helper_count,
    )

    pace_estimates = (
        db.query(PaceEstimate).filter_by(project_id=project.id).order_by(PaceEstimate.computed_at.desc()).all()
    )
    snapshots = (
        db.query(ProgressSnapshot).filter_by(project_id=project.id).order_by(ProgressSnapshot.timestamp.asc()).all()
    )

    # Planned-vs-actual variance: "expected %" comes from the real
    # STAGE_WEIGHTS timeline (construction_progress.py), anchored at the
    # project's own construction_start_date -- not any one PaceEstimate's
    # completion_date (which can shift call-to-call with a different team
    # size/hours input), and NOT project.created_at either: created_at is
    # when these drawings were uploaded, which is very often a different day
    # than when the build actually started on site. Using created_at as the
    # anchor was the real bug behind every logged snapshot reading "ahead of
    # schedule" -- plans uploaded today with 40% logged today measured
    # against ~0 elapsed days always looks "ahead," regardless of the truth
    # on site. construction_start_date is optional at upload; still falls
    # back to created_at when the user hasn't set it. See
    # estimate_stage_days's docstring for what's real (brickwork/cladding)
    # vs. extrapolated (foundation/steel/roof) in the duration split.
    stage_days = estimate_stage_days(report.material.brick_working_days, report.material.cladding_working_days)
    anchor_date = project.construction_start_date or project.created_at
    created_at = anchor_date.replace(tzinfo=None)
    payload = _envelope_report_payload(report)
    if snapshots:
        payload["assumptions"] = [*payload["assumptions"], STAGE_DAYS_ASSUMPTION_NOTE]

    def _variance_status(actual: float, expected: float) -> str:
        delta = actual - expected
        if delta > 0.05:
            return "ahead"
        if delta < -0.05:
            return "behind"
        return "on_track"

    progress_history = []
    for s in snapshots:
        elapsed_days = (s.timestamp.replace(tzinfo=None) - created_at).total_seconds() / 86400.0
        expected_fraction = expected_fraction_from_elapsed_days(elapsed_days, stage_days)
        progress_history.append(
            {
                "id": s.id,
                "timestamp": s.timestamp.isoformat(),
                "completed_fraction": s.detected_value,
                "expected_fraction": expected_fraction,
                "variance_status": _variance_status(s.detected_value, expected_fraction),
                "has_photo": s.photo_path != "manual-entry-no-photo",
                "on_track": s.on_track,
                "detection_source": s.detection_source,
                "detection_reasoning": s.detection_reasoning,
            }
        )

    return {
        "project_id": project.id,
        "project_name": project.name,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "construction_start_date": project.construction_start_date.isoformat() if project.construction_start_date else None,
        "variance_anchor_date": anchor_date.isoformat(),
        "variance_anchor_is_upload_date": project.construction_start_date is None,
        **payload,
        "pace_history": [
            {
                "computed_at": e.computed_at.isoformat(),
                "completion_date": e.completion_date.isoformat() if e.completion_date else None,
                "material_needed": e.material_needed_json,
                "narrative": e.narrative,
            }
            for e in pace_estimates
        ],
        "progress_history": progress_history,
    }


@app.get("/api/project/{project_id}/crew-plan")
def get_crew_plan(
    project_id: int,
    team_size: int,
    brick_length_in: float = 9.0,
    brick_width_in: float = 4.0,
    brick_height_in: float = 3.0,
    cement_parts: float = 1.0,
    sand_parts: float = 5.0,
    db: Session = Depends(get_db),
) -> dict:
    """Checklist P1 -- worker-capacity-aware crew scheduling for the
    bricklaying stage. Each wall side is treated as its own physical work
    front with a real capacity limit (crew_scheduling.py), and team_size is
    allocated across fronts to minimize the slowest one, rather than the
    flat "more workers always finish faster" assumption everywhere else in
    this app's pace math."""
    project = _get_project_or_404(project_id, db)
    if not project.section_pdf_path:
        raise HTTPException(status_code=400, detail="This project has no SECTION sheet on file")
    if team_size < 0:
        raise HTTPException(status_code=400, detail="team_size cannot be negative")

    report = _build_report_for_project(
        project,
        BrickSize(brick_length_in, brick_width_in, brick_height_in),
        CementSandRatio(cement_parts, sand_parts),
        mason_count=team_size,
        helper_count=0,
    )
    plan = allocate_crew_to_sides(report.schedule, team_size)

    return {
        "team_size": plan.total_team_size,
        "wasted_workers": plan.wasted_workers,
        "overall_working_days": round(plan.overall_working_days, 1),
        "linear_ft_per_mason": DEFAULT_LINEAR_FT_PER_MASON,
        "sides": [
            {
                "side": p.side,
                "net_area_sqft": round(p.net_area_sqft, 1),
                "max_crew": p.max_crew,
                "assigned_crew": p.assigned_crew,
                "working_days": round(p.working_days, 1) if p.working_days != float("inf") else None,
            }
            for p in plan.sides
        ],
    }


class EmailReportRequest(BaseModel):
    recipients: list[str] | None = None  # falls back to REPORT_RECIPIENTS in backend/.env
    brick_length_in: float = 9.0
    brick_width_in: float = 4.0
    brick_height_in: float = 3.0
    cement_parts: float = 1.0
    sand_parts: float = 5.0
    mason_count: int = 5
    helper_count: int = 3


@app.post("/api/project/{project_id}/report/email")
def email_project_report(project_id: int, req: EmailReportRequest, db: Session = Depends(get_db)) -> dict:
    """Reporting module -- emails the same consolidated report /report
    returns, as HTML with a CSV materials attachment (mailer.py). Reuses
    get_project_report directly rather than re-deriving the same payload."""
    report_payload = get_project_report(
        project_id,
        brick_length_in=req.brick_length_in,
        brick_width_in=req.brick_width_in,
        brick_height_in=req.brick_height_in,
        cement_parts=req.cement_parts,
        sand_parts=req.sand_parts,
        mason_count=req.mason_count,
        helper_count=req.helper_count,
        db=db,
    )
    try:
        sent_to = send_report_email(report_payload, recipients=req.recipients)
    except (RuntimeError, smtplib.SMTPException) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    return {"sent_to": sent_to}
