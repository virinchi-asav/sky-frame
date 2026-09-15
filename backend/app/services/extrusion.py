"""
Section 5.5 (new scope) — 3D Extrusion Module, rebuilt for the shed-envelope
geometry (BUILD.md's pivot away from room-plan wall segments).

Input: an EnvelopeTakeoff (envelope_takeoff.py) — 4 WallSide entries already
in real-world feet, no PDF-point scale calibration needed here since
plan_analysis.py / section_analysis.py produced real feet directly.
Output: a flat list of wall "elements" — position, rotation, dimensions,
type, source, confidence — ready for a Three.js renderer to build box
meshes from directly (Section 6.1 fetches this from
`GET /api/project/{id}/model`).

Coordinate convention (Y-up, matching Three.js default):
  building length -> world X
  building width  -> world Z
  wall height     -> world Y

The footprint is centered on the world origin's X/Z. World Y=0 is NGL (the
section sheet's own datum) — a wall's vertical center sits at
`ffl_level_ft + wall_height_ft / 2`, so the box starts exactly at FFL and
ends exactly at wall-top, matching the real elevation (the plinth between
NGL and FFL, and the steel-frame/cladding above wall-top, aren't brickwork
and aren't extruded here).
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass

from app.services.envelope_takeoff import EnvelopeTakeoff, WallSide
from app.services.foundation_analysis import FoundationAnalysis

DEFAULT_WALL_THICKNESS_FT = 0.75  # 9" — used only if a project's SECTION sheet had no thickness note
CLADDING_NOMINAL_THICKNESS_FT = 0.1  # steel sheeting is much thinner than brick; illustrative only —
# this drawing set gives no real cladding thickness, and it carries no BOQ weight (see
# envelope_takeoff.py's note: the steel-frame portion above the wall is a different trade)
ROOF_NOMINAL_THICKNESS_FT = 0.15  # roofing sheet + purlin depth is real but not itemized on this
# drawing set at wall-takeoff scale; illustrative, like the cladding thickness above
DEFAULT_STEEL_COLUMN_SIZE_FT = 0.75  # 9" square, used only if the SECTION sheet had no
# column-size note near a "BASE PLATE" label (see section_analysis.py)


@dataclass
class WallElement:
    id: str
    type: str
    position: dict  # {x, y, z} feet, Y-up; position is the box's CENTER
    rotation: dict  # {x, y: degrees} rotation about each axis (x = roof pitch tilt, y = yaw)
    dimensions: dict  # {length, thickness, height} feet -- for a roof panel, "height" is the
    # along-slope panel length before rotation.x tilts it into place, not a vertical height
    source: str  # "extracted" | "ai_estimated" (BUILD.md Section 11's confidence flag)
    confidence: str  # "calibrated" | "uncalibrated" | ...
    label: str | None = None  # human-readable side/element name, for 3D-space annotations
    # (Section 6.1) -- the renderer derives the actual annotation TEXT (gap height, levels)
    # from this element's own position/dimensions, so only the identity needs to travel here

    def to_dict(self) -> dict:
        return asdict(self)


# Each side's rotation about Y (0 = long axis along world X) and its box
# center's (x, z) offset from the footprint center, given the building's
# half-length/half-width.
_SIDE_LAYOUT = {
    "East Long Wall": (0.0, lambda half_length, half_width: (0.0, half_width)),
    "West Long Wall": (0.0, lambda half_length, half_width: (0.0, -half_width)),
    "North Gable Wall": (90.0, lambda half_length, half_width: (half_length, 0.0)),
    "South Gable Wall": (90.0, lambda half_length, half_width: (-half_length, 0.0)),
}


def extrude_wall_side(
    side: WallSide,
    index: int,
    envelope: EnvelopeTakeoff,
    thickness_ft: float | None = None,
    confidence: str = "calibrated",
) -> WallElement:
    """Convert one WallSide of a calibrated EnvelopeTakeoff into a 3D box element."""
    if side.name not in _SIDE_LAYOUT:
        raise ValueError(f"Unknown wall side name: {side.name!r}")

    if thickness_ft is None:
        thickness_ft = (
            envelope.wall_thickness_in / 12.0 if envelope.wall_thickness_in is not None else DEFAULT_WALL_THICKNESS_FT
        )

    rotation_y, position_fn = _SIDE_LAYOUT[side.name]
    half_length = envelope.building_length_ft / 2.0
    half_width = envelope.building_width_ft / 2.0
    cx, cz = position_fn(half_length, half_width)
    cy = envelope.ffl_level_ft + side.height_ft / 2.0

    return WallElement(
        id=f"wall-{index}",
        type="wall",
        position={"x": cx, "y": cy, "z": cz},
        rotation={"y": rotation_y},
        dimensions={"length": side.length_ft, "thickness": thickness_ft, "height": side.height_ft},
        source="extracted",
        confidence=confidence,
        label=side.name,
    )


def extrude_cladding_side(
    side: WallSide,
    index: int,
    envelope: EnvelopeTakeoff,
    thickness_ft: float = CLADDING_NOMINAL_THICKNESS_FT,
) -> WallElement:
    """The steel-frame + sheeting portion above the brick wall, from wall-top
    to eaves level -- purely illustrative (see BUILD.md 5.4: it's a different
    trade, not brickwork, and carries no material-takeoff weight), but real
    in extent: its height comes directly from the SECTION sheet's own steel
    column extension figure, not a guess."""
    if side.name not in _SIDE_LAYOUT:
        raise ValueError(f"Unknown wall side name: {side.name!r}")

    cladding_height_ft = envelope.eaves_level_ft - envelope.wall_top_level_ft
    rotation_y, position_fn = _SIDE_LAYOUT[side.name]
    half_length = envelope.building_length_ft / 2.0
    half_width = envelope.building_width_ft / 2.0
    cx, cz = position_fn(half_length, half_width)
    cy = envelope.wall_top_level_ft + cladding_height_ft / 2.0

    return WallElement(
        id=f"cladding-{index}",
        type="cladding",
        position={"x": cx, "y": cy, "z": cz},
        rotation={"y": rotation_y},
        dimensions={"length": side.length_ft, "thickness": thickness_ft, "height": cladding_height_ft},
        source="extracted",
        confidence="illustrative",
        label=side.name,
    )


def extrude_roof_panels(
    envelope: EnvelopeTakeoff, thickness_ft: float = ROOF_NOMINAL_THICKNESS_FT
) -> list[WallElement]:
    """A simple symmetric gable roof: two sloped rectangular panels running
    the full building length, each rising from an eave (over a long wall)
    to the centered ridge line. Rise/run come straight from the SECTION
    sheet's own ridge chain (envelope.ridge_level_ft) -- a flat
    envelope.has_ridge_data=False project still gets a (zero-slope, flush)
    pair of panels here rather than a special case, since rise=0 degrades
    to a flat roof automatically.

    Geometry: each panel is a thin box, (length=building length) x
    (height=slope length) x (thickness), rotated about the X axis so its
    local "height" axis (initially vertical) points from eave to ridge.
    Rotating a local +Y vector by angle theta about X gives
    (cos theta, sin theta) in (y, z); solving for that to equal the
    normalized (rise, -run) [East panel, ridge at lower z] or (rise, +run)
    [West panel, ridge at higher z] gives theta = atan2(-+run, rise)."""
    half_length = envelope.building_length_ft / 2.0
    half_width = envelope.building_width_ft / 2.0
    rise_ft = envelope.ridge_level_ft - envelope.eaves_level_ft
    run_ft = half_width
    slope_length_ft = math.hypot(run_ft, rise_ft)

    panels = []
    for i, (label, eave_z, run_sign) in enumerate(
        [("East Roof Panel", half_width, -1.0), ("West Roof Panel", -half_width, 1.0)]
    ):
        pitch_deg = math.degrees(math.atan2(run_sign * run_ft, rise_ft))
        panels.append(
            WallElement(
                id=f"roof-{i}",
                type="roof",
                position={
                    "x": 0.0,
                    "y": envelope.eaves_level_ft + rise_ft / 2.0,
                    "z": eave_z / 2.0,  # midpoint between the eave (at eave_z) and the ridge (at z=0)
                },
                rotation={"x": pitch_deg, "y": 0.0},
                dimensions={
                    "length": envelope.building_length_ft,
                    "thickness": thickness_ft,
                    "height": slope_length_ft,
                },
                source="extracted" if envelope.has_ridge_data else "ai_estimated",
                confidence="calibrated" if envelope.has_ridge_data else "no_area_reference",
                label=label,
            )
        )
    return panels


def extrude_gable_infill(
    envelope: EnvelopeTakeoff, thickness_ft: float = CLADDING_NOMINAL_THICKNESS_FT
) -> list[WallElement]:
    """The triangular OPEN GAP above the gable-end cladding, from eaves up to
    the roof ridge -- not a box like every other element here, a real
    triangle: per the reference render's own "RIDGE GAP" callout, the gap
    above a gable wall is "clear-gap height" (eaves - wall-top) at its outer
    edges and grows to the full ridge height at the center, tracing the same
    roof pitch as the roof panels above it. That shape is exactly the
    rectangle already covered by extrude_cladding_side() plus this triangle
    on top -- apex height equals the same roof rise used for the roof
    panels, not a separate guess.

    `dimensions` reuses the {length, thickness, height} keys other elements
    use for a plain box, but the renderer must treat this type specially:
    `length` is the triangle's base (the building width) and `height` is
    its apex height, not a box height."""
    apex_height_ft = envelope.ridge_level_ft - envelope.eaves_level_ft
    half_length = envelope.building_length_ft / 2.0

    panels = []
    for i, (label, x) in enumerate([("North Gable Infill", half_length), ("South Gable Infill", -half_length)]):
        panels.append(
            WallElement(
                id=f"gable-infill-{i}",
                type="gable_infill",
                position={"x": x, "y": envelope.eaves_level_ft, "z": 0.0},
                rotation={"y": 90.0},
                dimensions={
                    "length": envelope.building_width_ft,
                    "thickness": thickness_ft,
                    "height": apex_height_ft,
                },
                source="extracted" if envelope.has_ridge_data else "ai_estimated",
                confidence="calibrated" if envelope.has_ridge_data else "no_area_reference",
                label=label,
            )
        )
    return panels


def extrude_foundation(envelope: EnvelopeTakeoff, foundation: FoundationAnalysis) -> list[WallElement]:
    """One footing + one pedestal per column, along BOTH long walls (2x
    foundation.column_count elements of each type). Columns are spaced
    uniformly along the length (see foundation_analysis.py's docstring for
    why exact bay-by-bay spacing isn't trustworthy here -- this is the
    module's one flagged assumption; footing/pedestal sizes and the column
    count itself are real).

    Y=0 is NGL (the section sheet's datum, same convention as the walls):
    footing sits from -footing_depth to 0, pedestal rises from 0 to FFL."""
    half_length = envelope.building_length_ft / 2.0
    half_width = envelope.building_width_ft / 2.0
    count = foundation.column_count
    spacing_ft = envelope.building_length_ft / (count - 1) if count > 1 else 0.0
    pedestal_length_ft = foundation.pedestal_width_in / 12.0
    pedestal_thickness_ft = foundation.pedestal_depth_in / 12.0

    elements: list[WallElement] = []
    for wall_z in (half_width, -half_width):
        for i in range(count):
            cx = -half_length + i * spacing_ft
            elements.append(
                WallElement(
                    id=f"footing-{wall_z}-{i}",
                    type="footing",
                    position={"x": cx, "y": -foundation.footing_depth_ft / 2.0, "z": wall_z},
                    rotation={"y": 0.0},
                    dimensions={
                        "length": foundation.footing_width_ft,
                        "thickness": foundation.footing_width_ft,
                        "height": foundation.footing_depth_ft,
                    },
                    source="extracted",
                    confidence="uncalibrated" if foundation.spacing_is_uniform_assumed else "calibrated",
                )
            )
            elements.append(
                WallElement(
                    id=f"column-{wall_z}-{i}",
                    type="column",
                    position={"x": cx, "y": envelope.ffl_level_ft / 2.0, "z": wall_z},
                    rotation={"y": 0.0},
                    dimensions={
                        "length": pedestal_length_ft,
                        "thickness": pedestal_thickness_ft,
                        "height": envelope.ffl_level_ft,
                    },
                    source="extracted",
                    confidence="uncalibrated" if foundation.spacing_is_uniform_assumed else "calibrated",
                )
            )
    return elements


def extrude_steel_columns(envelope: EnvelopeTakeoff, foundation: FoundationAnalysis) -> list[WallElement]:
    """The actual steel-frame columns (not the concrete pedestal below them,
    see extrude_foundation's "column" type) -- one per gridline, along both
    long walls, running from FFL up to eaves (a portal-frame column connects
    the base plate at its foot to the rafter at the knee/eaves, per the
    SECTION sheet's own 'ELEVATION OF FRAME' drawing). Cross-section is the
    real "<W>x<D>x<t> (CFSHS)" note found next to a BASE PLATE label on the
    SECTION sheet, converted from mm to feet; falls back to a default only
    when that note wasn't found (flagged in envelope_takeoff.py's
    assumptions). Same gridline positions and uniform-spacing caveat as
    extrude_foundation().

    Positioned on the wall's OUTER face, not its centerline: a column this
    close in size to the wall's own thickness sitting exactly on the wall
    centerline is visually swallowed by the (opaque) brick wall mesh --
    invisible even though it's "there", which defeats the entire point of
    modeling it. Offsetting it flush against the exterior face is a
    rendering choice for legibility, not a structural claim about which
    face the real column sits on (the sheets don't say)."""
    half_length = envelope.building_length_ft / 2.0
    half_width = envelope.building_width_ft / 2.0
    count = foundation.column_count
    spacing_ft = envelope.building_length_ft / (count - 1) if count > 1 else 0.0
    size_ft = envelope.steel_column_size_ft or DEFAULT_STEEL_COLUMN_SIZE_FT
    column_height_ft = envelope.eaves_level_ft - envelope.ffl_level_ft
    confidence = "uncalibrated" if (foundation.spacing_is_uniform_assumed or envelope.steel_column_size_ft is None) else "calibrated"
    wall_thickness_ft = (envelope.wall_thickness_in / 12.0) if envelope.wall_thickness_in is not None else DEFAULT_WALL_THICKNESS_FT
    face_offset_ft = wall_thickness_ft / 2.0 + size_ft / 2.0

    elements: list[WallElement] = []
    for wall_z in (half_width, -half_width):
        column_z = wall_z + math.copysign(face_offset_ft, wall_z)
        for i in range(count):
            cx = -half_length + i * spacing_ft
            elements.append(
                WallElement(
                    id=f"steel-column-{wall_z}-{i}",
                    type="steel_column",
                    position={"x": cx, "y": envelope.ffl_level_ft + column_height_ft / 2.0, "z": column_z},
                    rotation={"y": 0.0},
                    dimensions={"length": size_ft, "thickness": size_ft, "height": column_height_ft},
                    source="extracted" if envelope.steel_column_size_ft is not None else "ai_estimated",
                    confidence=confidence,
                )
            )
    return elements


def extrude_envelope(
    envelope: EnvelopeTakeoff, foundation: FoundationAnalysis | None = None, confidence: str = "calibrated"
) -> list[WallElement]:
    """Extrude all 4 brick wall sides, their steel-frame/cladding portion
    above (wall-top to eaves), the gable roof above that, the triangular
    gable-end infill above the gable cladding, and (if a FoundationAnalysis
    is given) the footing/pedestal line plus the real steel-frame columns
    (FFL to eaves) along both long walls."""
    walls = [extrude_wall_side(side, i, envelope, confidence=confidence) for i, side in enumerate(envelope.sides)]
    cladding = [extrude_cladding_side(side, i, envelope) for i, side in enumerate(envelope.sides)]
    roof = extrude_roof_panels(envelope)
    gable_infill = extrude_gable_infill(envelope)
    elements = walls + cladding + roof + gable_infill
    if foundation is not None:
        elements += extrude_foundation(envelope, foundation)
        elements += extrude_steel_columns(envelope, foundation)
    return elements


if __name__ == "__main__":
    import json

    from app.services.envelope_takeoff import compute_envelope_takeoff
    from app.services.pdf_parser import parse_pdf
    from app.services.plan_analysis import parse_plan
    from app.services.section_analysis import parse_section

    plan_page = parse_pdf("../samples/PLAN-Model.pdf")[0]
    section_page = parse_pdf("../samples/SECTION -Model.pdf")[0]
    plan = parse_plan(plan_page.words)
    section = parse_section(section_page.words)
    envelope = compute_envelope_takeoff(plan, section)

    elements = extrude_envelope(envelope)
    print(json.dumps([e.to_dict() for e in elements], indent=2))
