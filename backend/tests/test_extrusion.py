"""Validates the 3D extrusion module (Section 5.5, shed-envelope scope):
EnvelopeTakeoff (real feet) -> box elements ready for a Three.js renderer."""

import math

import pytest

from app.services.envelope_takeoff import compute_envelope_takeoff
from app.services.extrusion import (
    DEFAULT_STEEL_COLUMN_SIZE_FT,
    DEFAULT_WALL_THICKNESS_FT,
    extrude_cladding_side,
    extrude_envelope,
    extrude_foundation,
    extrude_gable_infill,
    extrude_roof_panels,
    extrude_steel_columns,
    extrude_wall_side,
)
from app.services.foundation_analysis import FoundationAnalysis
from app.services.plan_analysis import PlanAnalysis
from app.services.section_analysis import SectionAnalysis


def _envelope(
    length_ft=130.25,
    width_ft=51.5,
    ffl_ft=4.0,
    wall_height_ft=9.0,
    steel_ext_ft=7.0,
    thickness_in=9.0,
    roof_rise_ft=0.0,
    steel_column_size_in=None,
):
    plan = PlanAnalysis(length_in=length_ft * 12.0, width_in=width_ft * 12.0, openings=[])
    section = SectionAnalysis(
        ffl_height_in=ffl_ft * 12.0,
        wall_height_in=wall_height_ft * 12.0,
        steel_extension_in=steel_ext_ft * 12.0,
        wall_thickness_in=thickness_in,
        roof_rise_in=roof_rise_ft * 12.0,
        has_ridge_data=roof_rise_ft > 0.0,
        steel_column_size_in=steel_column_size_in,
    )
    return compute_envelope_takeoff(plan, section)


def test_extrude_envelope_produces_walls_cladding_roof_and_gable_infill():
    envelope = _envelope()
    elements = extrude_envelope(envelope)
    assert len(elements) == 12
    walls = [e for e in elements if e.type == "wall"]
    cladding = [e for e in elements if e.type == "cladding"]
    roof = [e for e in elements if e.type == "roof"]
    gable_infill = [e for e in elements if e.type == "gable_infill"]
    assert len(walls) == 4
    assert len(cladding) == 4
    assert len(roof) == 2
    assert len(gable_infill) == 2
    assert all(e.source == "extracted" for e in walls + cladding)


def test_cladding_spans_wall_top_to_eaves():
    envelope = _envelope(ffl_ft=4.0, wall_height_ft=9.0, steel_ext_ft=7.0)
    cladding = extrude_cladding_side(envelope.sides[0], 0, envelope)
    assert cladding.type == "cladding"
    assert cladding.dimensions["height"] == 7.0  # steel extension height
    # center = wall_top + height/2 -> box spans exactly [13, 20]
    assert math.isclose(cladding.position["y"], 13.0 + 7.0 / 2.0)
    assert cladding.confidence == "illustrative"


def test_long_walls_run_along_x_and_gable_walls_along_z():
    envelope = _envelope(length_ft=100.0, width_ft=50.0)
    elements = extrude_envelope(envelope)
    by_name = dict(zip((s.name for s in envelope.sides), elements))

    east = by_name["East Long Wall"]
    assert east.rotation["y"] == 0.0
    assert east.dimensions["length"] == 100.0
    assert math.isclose(east.position["z"], 25.0)  # half of building width
    assert east.position["x"] == 0.0  # centered along the length axis

    north = by_name["North Gable Wall"]
    assert north.rotation["y"] == 90.0
    assert north.dimensions["length"] == 50.0
    assert math.isclose(north.position["x"], 50.0)  # half of building length
    assert north.position["z"] == 0.0


def test_long_and_gable_walls_sit_on_opposite_sides():
    envelope = _envelope(length_ft=100.0, width_ft=50.0)
    elements = extrude_envelope(envelope)
    by_name = dict(zip((s.name for s in envelope.sides), elements))
    assert by_name["East Long Wall"].position["z"] == -by_name["West Long Wall"].position["z"]
    assert by_name["North Gable Wall"].position["x"] == -by_name["South Gable Wall"].position["x"]


def test_wall_vertical_center_spans_ffl_to_wall_top():
    envelope = _envelope(ffl_ft=4.0, wall_height_ft=9.0)
    elements = extrude_envelope(envelope)
    element = elements[0]
    assert element.dimensions["height"] == 9.0
    # center = ffl + height/2 -> box spans exactly [ffl, ffl+height] = [4, 13]
    assert math.isclose(element.position["y"], 4.0 + 9.0 / 2.0)


def test_thickness_comes_from_section_sheet_note():
    envelope = _envelope(thickness_in=9.0)
    walls = [e for e in extrude_envelope(envelope) if e.type == "wall"]
    assert all(math.isclose(e.dimensions["thickness"], 0.75) for e in walls)  # 9in = 0.75ft


def test_falls_back_to_default_thickness_when_missing():
    envelope = _envelope(thickness_in=None)
    # compute_envelope_takeoff raises for material takeoff without thickness, but
    # extrusion should still degrade gracefully to a default rather than crash.
    element = extrude_wall_side(envelope.sides[0], 0, envelope)
    assert element.dimensions["thickness"] == DEFAULT_WALL_THICKNESS_FT


def test_rejects_unknown_side_name():
    import pytest

    from app.services.envelope_takeoff import WallSide

    envelope = _envelope()
    bad_side = WallSide(
        name="Mystery Wall", length_ft=10, height_ft=9, door_count=0, window_count=0,
        gross_area_sqft=90, net_area_sqft=90,
    )
    with pytest.raises(ValueError):
        extrude_wall_side(bad_side, 0, envelope)


def test_flat_roof_when_no_ridge_data_is_flush_with_eaves():
    envelope = _envelope(roof_rise_ft=0.0)
    panels = extrude_roof_panels(envelope)
    assert len(panels) == 2
    for p in panels:
        assert p.rotation["x"] == pytest.approx(-90.0) or p.rotation["x"] == pytest.approx(90.0)
        assert math.isclose(p.position["y"], envelope.eaves_level_ft)  # rise=0 -> flush at eaves
        assert p.source == "ai_estimated"  # flagged, since there's no real ridge data
        assert p.confidence == "no_area_reference"


def test_pitched_roof_rises_to_the_real_ridge_height():
    envelope = _envelope(width_ft=51.5, roof_rise_ft=5.6458)  # matches the real sample's rise
    panels = extrude_roof_panels(envelope)
    for p in panels:
        assert p.source == "extracted"
        assert p.confidence == "calibrated"
        # slope length = hypot(half_width, rise)
        assert math.isclose(p.dimensions["height"], math.hypot(51.5 / 2.0, 5.6458))
        # vertical center sits midway between eaves and ridge
        assert math.isclose(p.position["y"], envelope.eaves_level_ft + 5.6458 / 2.0)


def test_roof_panels_are_mirror_images_pitched_oppositely():
    envelope = _envelope(width_ft=50.0, roof_rise_ft=5.0)
    east, west = extrude_roof_panels(envelope)
    assert math.isclose(east.rotation["x"], -west.rotation["x"])
    assert math.isclose(east.position["z"], -west.position["z"])


def test_roof_spans_the_full_building_length():
    envelope = _envelope(length_ft=100.0, roof_rise_ft=5.0)
    for p in extrude_roof_panels(envelope):
        assert p.dimensions["length"] == 100.0
        assert p.position["x"] == 0.0


def test_gable_infill_apex_height_matches_eaves_to_ridge_rise():
    envelope = _envelope(roof_rise_ft=5.6458)
    panels = extrude_gable_infill(envelope)
    assert len(panels) == 2
    for p in panels:
        assert math.isclose(p.dimensions["height"], 5.6458)
        assert p.dimensions["length"] == envelope.building_width_ft


def test_gable_infill_base_sits_at_eaves_level():
    envelope = _envelope(ffl_ft=4.0, wall_height_ft=9.0, steel_ext_ft=7.0)
    panels = extrude_gable_infill(envelope)
    for p in panels:
        assert p.position["y"] == 20.0  # eaves level


def test_gable_infill_sits_at_the_two_gable_ends():
    envelope = _envelope(length_ft=100.0)
    panels = extrude_gable_infill(envelope)
    xs = sorted(p.position["x"] for p in panels)
    assert xs == pytest.approx([-50.0, 50.0])
    assert all(p.position["z"] == 0.0 for p in panels)
    assert all(p.rotation["y"] == 90.0 for p in panels)


def test_gable_infill_flagged_when_no_real_ridge_data():
    envelope = _envelope(roof_rise_ft=0.0)  # has_ridge_data=False
    panels = extrude_gable_infill(envelope)
    assert all(p.source == "ai_estimated" and p.confidence == "no_area_reference" for p in panels)


def _foundation(column_count=5):
    return FoundationAnalysis(
        column_count=column_count, footing_width_ft=3.0, footing_depth_ft=1.0,
        pedestal_width_in=18.0, pedestal_depth_in=9.0,
    )


def test_extrude_foundation_produces_two_footings_and_columns_per_gridline():
    envelope = _envelope(length_ft=100.0, width_ft=50.0)
    elements = extrude_foundation(envelope, _foundation(column_count=5))
    footings = [e for e in elements if e.type == "footing"]
    columns = [e for e in elements if e.type == "column"]
    assert len(footings) == 10  # 5 gridlines x 2 long walls
    assert len(columns) == 10


def test_foundation_columns_span_the_full_length_uniformly():
    envelope = _envelope(length_ft=100.0, width_ft=50.0)
    elements = extrude_foundation(envelope, _foundation(column_count=5))
    xs = sorted({e.position["x"] for e in elements if e.type == "footing" and e.position["z"] > 0})
    assert xs == pytest.approx([-50.0, -25.0, 0.0, 25.0, 50.0])


def test_footing_sits_below_ngl_and_pedestal_rises_to_ffl():
    envelope = _envelope(ffl_ft=4.0)
    elements = extrude_foundation(envelope, _foundation())
    footing = next(e for e in elements if e.type == "footing")
    column = next(e for e in elements if e.type == "column")
    assert footing.dimensions["height"] == 1.0
    assert math.isclose(footing.position["y"], -0.5)  # centered in [-1, 0]
    assert column.dimensions["height"] == 4.0
    assert math.isclose(column.position["y"], 2.0)  # centered in [0, 4]


def test_footings_sit_under_both_long_walls():
    envelope = _envelope(width_ft=50.0)
    elements = extrude_foundation(envelope, _foundation())
    zs = {e.position["z"] for e in elements if e.type == "footing"}
    assert zs == {25.0, -25.0}


def test_steel_columns_span_ffl_to_eaves():
    envelope = _envelope(ffl_ft=4.0, wall_height_ft=9.0, steel_ext_ft=7.0, steel_column_size_in=8.6614)
    elements = extrude_steel_columns(envelope, _foundation())
    col = elements[0]
    assert col.dimensions["height"] == pytest.approx(16.0)  # eaves(20) - ffl(4)
    assert col.position["y"] == pytest.approx(4.0 + 16.0 / 2.0)  # centered in [4, 20]


def test_steel_column_uses_real_cross_section_when_available():
    envelope = _envelope(steel_column_size_in=8.6614, thickness_in=9.0)
    col = extrude_steel_columns(envelope, _foundation())[0]
    assert col.dimensions["length"] == pytest.approx(8.6614 / 12.0)
    assert col.dimensions["thickness"] == pytest.approx(8.6614 / 12.0)
    assert col.source == "extracted"


def test_steel_column_falls_back_to_default_size_when_missing():
    envelope = _envelope(steel_column_size_in=None)
    col = extrude_steel_columns(envelope, _foundation())[0]
    assert col.dimensions["length"] == DEFAULT_STEEL_COLUMN_SIZE_FT
    assert col.source == "ai_estimated"


def test_steel_columns_offset_to_the_wall_exterior_face_not_the_centerline():
    # A column sitting exactly on the wall centerline (same z as the wall
    # mesh, similar cross-section size) would be visually swallowed by the
    # opaque wall -- it must sit outboard of the wall's own outer face.
    envelope = _envelope(width_ft=50.0, thickness_in=9.0, steel_column_size_in=8.6614)
    elements = extrude_steel_columns(envelope, _foundation())
    half_width = 25.0
    wall_thickness_ft = 9.0 / 12.0
    column_size_ft = 8.6614 / 12.0
    expected_offset = wall_thickness_ft / 2.0 + column_size_ft / 2.0

    east = next(e for e in elements if e.position["z"] > 0)
    west = next(e for e in elements if e.position["z"] < 0)
    assert east.position["z"] == pytest.approx(half_width + expected_offset)
    assert west.position["z"] == pytest.approx(-(half_width + expected_offset))


def test_steel_columns_span_the_length_at_both_long_walls():
    envelope = _envelope(length_ft=100.0, width_ft=50.0)
    elements = extrude_steel_columns(envelope, _foundation(column_count=5))
    assert len(elements) == 10  # 5 gridlines x 2 long walls
    xs = sorted({e.position["x"] for e in elements})
    assert xs == pytest.approx([-50.0, -25.0, 0.0, 25.0, 50.0])


def test_to_dict_is_json_serializable():
    import json

    envelope = _envelope()
    element = extrude_envelope(envelope)[0]
    json.dumps(element.to_dict())  # must not raise
