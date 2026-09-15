"""Validates the SQLAlchemy models (Section 5.11) against an isolated in-memory DB."""

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db import Base
from app.models import Element, PaceEstimate, ProgressSnapshot, Project


def _session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    return sessionmaker(bind=engine)()


def test_create_project_with_elements():
    db = _session()
    project = Project(name="Pavithra Loft", pdf_file_path="/uploads/pavithra.pdf")
    db.add(project)
    db.commit()

    element = Element(
        project_id=project.id,
        type="wall",
        geometry_json={"position": {"x": 1, "y": 5, "z": 2}, "rotation": {"y": 0}},
        source="extracted",
        dimensions_json={"length": 10, "thickness": 0.5, "height": 10},
    )
    db.add(element)
    db.commit()

    fetched = db.query(Project).filter_by(id=project.id).one()
    assert fetched.name == "Pavithra Loft"
    assert len(fetched.elements) == 1
    assert fetched.elements[0].source == "extracted"
    assert fetched.elements[0].geometry_json["position"]["x"] == 1


def test_progress_snapshot_and_pace_estimate_relationships():
    db = _session()
    project = Project(name="Test", pdf_file_path="/uploads/test.pdf")
    db.add(project)
    db.commit()

    snapshot = ProgressSnapshot(project_id=project.id, photo_path="/photos/wall1.jpg", detected_value=8.5, on_track=True)
    estimate = PaceEstimate(
        project_id=project.id,
        completion_date=None,
        material_needed_json={"bricks": 1000, "cement_bags": 20},
        narrative="On track for a 45-day completion.",
    )
    db.add_all([snapshot, estimate])
    db.commit()

    fetched = db.query(Project).filter_by(id=project.id).one()
    assert len(fetched.progress_snapshots) == 1
    assert fetched.progress_snapshots[0].on_track is True
    assert len(fetched.pace_estimates) == 1
    assert fetched.pace_estimates[0].material_needed_json["bricks"] == 1000


def test_deleting_project_cascades_to_elements():
    db = _session()
    project = Project(name="Cascade Test", pdf_file_path="/uploads/x.pdf")
    db.add(project)
    db.commit()
    db.add(Element(project_id=project.id, type="wall", geometry_json={}, source="extracted"))
    db.commit()

    db.delete(project)
    db.commit()

    assert db.query(Element).count() == 0
