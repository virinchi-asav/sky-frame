"""
Section 5.11 — Database Models.

- Project: one uploaded floor-plan PDF.
- Element: one extracted/extruded geometric element (wall, room, ...), tagged
  with its `source` (extracted vs. ai_estimated) per BUILD.md Section 11's
  confidence-flagging guidance.
- ProgressSnapshot: one site-photo comparison against a planned element.
- PaceEstimate: one Groq-orchestrated completion/material prediction run.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    pdf_file_path: Mapped[str] = mapped_column(String, nullable=False)
    # Shed-envelope scope (BUILD.md pivot): a project now comes from a PLAN +
    # SECTION sheet pair rather than one floor-plan PDF. `pdf_file_path`
    # above is kept (holds the PLAN path) for backward-compat call sites;
    # `section_pdf_path` is the new one.
    section_pdf_path: Mapped[str | None] = mapped_column(String, nullable=True)
    foundation_pdf_path: Mapped[str | None] = mapped_column(String, nullable=True)  # STR-01 sheet, optional
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    # When the actual build began on site -- NOT when these drawings were
    # uploaded into the app. The planned-vs-actual variance timeline
    # (construction_progress.py's expected_fraction_from_elapsed_days) needs
    # this as its "day 0" anchor; using created_at instead was the real bug
    # behind every logged snapshot reading "ahead of schedule" -- plans are
    # very often uploaded well after (or before) ground actually breaks, so
    # created_at could be days/weeks off from when the clock should start.
    # Nullable: falls back to created_at (the old behavior) when not given.
    construction_start_date: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    elements: Mapped[list["Element"]] = relationship(
        "Element", back_populates="project", cascade="all, delete-orphan"
    )
    progress_snapshots: Mapped[list["ProgressSnapshot"]] = relationship(
        "ProgressSnapshot", back_populates="project", cascade="all, delete-orphan"
    )
    pace_estimates: Mapped[list["PaceEstimate"]] = relationship(
        "PaceEstimate", back_populates="project", cascade="all, delete-orphan"
    )


class Element(Base):
    __tablename__ = "elements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), nullable=False)
    type: Mapped[str] = mapped_column(String, nullable=False)  # "wall" | "room" | ...
    geometry_json: Mapped[dict] = mapped_column(JSON, nullable=False)  # position + rotation
    source: Mapped[str] = mapped_column(String, nullable=False)  # "extracted" | "ai_estimated"
    dimensions_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    project: Mapped["Project"] = relationship("Project", back_populates="elements")


class ProgressSnapshot(Base):
    __tablename__ = "progress_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), nullable=False)
    element_id: Mapped[int | None] = mapped_column(ForeignKey("elements.id"), nullable=True)
    photo_path: Mapped[str] = mapped_column(String, nullable=False)
    detected_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    on_track: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    # "manual" (typed into the slider) or "vision_ai" (checklist P2 --
    # detected from the uploaded photo by vision_progress.py). Mirrors
    # Element.source's extracted/ai_estimated transparency pattern above.
    detection_source: Mapped[str] = mapped_column(String, nullable=False, default="manual")
    detection_reasoning: Mapped[str | None] = mapped_column(String, nullable=True)

    project: Mapped["Project"] = relationship("Project", back_populates="progress_snapshots")


class PaceEstimate(Base):
    __tablename__ = "pace_estimates"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), nullable=False)
    computed_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    completion_date: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    material_needed_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    narrative: Mapped[str | None] = mapped_column(String, nullable=True)

    project: Mapped["Project"] = relationship("Project", back_populates="pace_estimates")
