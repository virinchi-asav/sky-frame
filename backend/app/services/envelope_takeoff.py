"""
Section 5.4 (new scope) -- Wall Envelope & Opening Takeoff Module.

Combines the PLAN sheet's overall building length/width + door/window tags
(plan_analysis.py) with the SECTION sheet's levels/thickness
(section_analysis.py) into the "4-sided envelope" wall quantities: two long
walls + two gable walls, each with a gross area and a net area (openings
subtracted).

Height used is FFL-to-wall-top (the brick wall height) -- NOT eaves height.
The steel-frame extension above the wall is cladding, a different trade, not
brickwork, per the user's explicit spec for this pivot.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.services.plan_analysis import PlanAnalysis
from app.services.section_analysis import SectionAnalysis

# This drafting office's PLAN sheet tags openings with a bare "D"/"W" letter
# and carries no door/window schedule table -- these are standard assumed
# sizes, used only when no real schedule is available. Override per-project
# once one is.
DEFAULT_DOOR_WIDTH_IN = 42.0  # 3'-6", a common single-shutter door width
DEFAULT_DOOR_HEIGHT_IN = 84.0  # 7'-0"
DEFAULT_WINDOW_WIDTH_IN = 48.0  # 4'-0"
DEFAULT_WINDOW_HEIGHT_IN = 48.0  # 4'-0"

IN_PER_FT = 12.0
SQIN_PER_SQFT = 144.0


@dataclass
class WallSide:
    name: str
    length_ft: float
    height_ft: float
    door_count: float
    window_count: float
    gross_area_sqft: float
    net_area_sqft: float


@dataclass
class EnvelopeTakeoff:
    building_length_ft: float
    building_width_ft: float
    wall_thickness_in: float | None
    ffl_level_ft: float
    wall_top_level_ft: float
    eaves_level_ft: float
    ridge_level_ft: float  # eaves + roof rise; equals eaves_level_ft if has_ridge_data is False
    has_ridge_data: bool  # False -> ridge_level_ft is a flat-roof fallback, not a measurement
    wall_height_ft: float  # FFL -> wall top; the height brickwork is actually built to
    steel_column_size_ft: float | None  # real square CFSHS column cross-section, from the SECTION sheet
    sides: list[WallSide]
    # Plain-English notes on every value in this report that was assumed
    # rather than extracted -- BUILD.md Section 11's "source flag ... so the
    # UI can visually distinguish confidence levels" applies to whole
    # figures here, not just per-element dataclass fields, so it's surfaced
    # as free text the API/UI can show directly rather than silently baked
    # into the numbers.
    assumptions: list[str] = field(default_factory=list)

    @property
    def total_gross_area_sqft(self) -> float:
        return sum(s.gross_area_sqft for s in self.sides)

    @property
    def total_net_area_sqft(self) -> float:
        return sum(s.net_area_sqft for s in self.sides)

    @property
    def cladding_height_ft(self) -> float:
        """Wall-top to eaves -- the rectangular "clear gap" band on all 4
        sides (see extrude_cladding_side()), real height either way."""
        return self.eaves_level_ft - self.wall_top_level_ft

    @property
    def gable_apex_height_ft(self) -> float:
        """Eaves to ridge -- the extra triangular cap unique to the 2 gable
        ends, on top of their share of the rectangular band above (see
        extrude_gable_infill()). 0 when there's no real ridge data."""
        return self.ridge_level_ft - self.eaves_level_ft

    @property
    def total_cladding_area_sqft(self) -> float:
        """Real steel-sheeting area needed to close in every open gap the
        render shows (BUILD.md 5.4's "CLEAR GAP" / "RIDGE GAP" callouts) --
        the rectangular band on all 4 sides, plus the triangular cap on the
        2 gable ends. This is a real, separate trade from brickwork with its
        own installation time (see material_takeoff.py) -- previously
        completely absent from every time/material estimate despite the
        render always having shown it."""
        rectangular_sqft = sum(s.length_ft for s in self.sides) * self.cladding_height_ft
        gable_sides = [s for s in self.sides if "Gable" in s.name]
        triangular_sqft = sum(0.5 * s.length_ft * self.gable_apex_height_ft for s in gable_sides)
        return rectangular_sqft + triangular_sqft


def compute_envelope_takeoff(
    plan: PlanAnalysis,
    section: SectionAnalysis,
    door_width_in: float = DEFAULT_DOOR_WIDTH_IN,
    door_height_in: float = DEFAULT_DOOR_HEIGHT_IN,
    window_width_in: float = DEFAULT_WINDOW_WIDTH_IN,
    window_height_in: float = DEFAULT_WINDOW_HEIGHT_IN,
) -> EnvelopeTakeoff:
    length_ft = plan.length_in / IN_PER_FT
    width_ft = plan.width_in / IN_PER_FT
    wall_height_ft = section.wall_height_in / IN_PER_FT

    # The PLAN sheet doesn't say which side of the building each D/W sits
    # on -- split evenly across the two long walls (the conventional
    # placement on a shed's front/back elevations) as a first-pass default;
    # gable/end walls are assumed blank until real per-side counts exist.
    door_area_sqft = (door_width_in * door_height_in) / SQIN_PER_SQFT
    window_area_sqft = (window_width_in * window_height_in) / SQIN_PER_SQFT
    doors_per_long_wall = plan.door_count / 2.0
    windows_per_long_wall = plan.window_count / 2.0

    def _side(name: str, side_length_ft: float, doors: float, windows: float) -> WallSide:
        gross = side_length_ft * wall_height_ft
        net = gross - doors * door_area_sqft - windows * window_area_sqft
        return WallSide(
            name=name,
            length_ft=side_length_ft,
            height_ft=wall_height_ft,
            door_count=doors,
            window_count=windows,
            gross_area_sqft=gross,
            net_area_sqft=max(net, 0.0),
        )

    sides = [
        _side("East Long Wall", length_ft, doors_per_long_wall, windows_per_long_wall),
        _side("West Long Wall", length_ft, doors_per_long_wall, windows_per_long_wall),
        _side("North Gable Wall", width_ft, 0.0, 0.0),
        _side("South Gable Wall", width_ft, 0.0, 0.0),
    ]

    assumptions = []
    if plan.door_count > 0 or plan.window_count > 0:
        if door_width_in == DEFAULT_DOOR_WIDTH_IN and door_height_in == DEFAULT_DOOR_HEIGHT_IN:
            assumptions.append(
                f"Door size assumed at {door_width_in / 12:.1f}x{door_height_in / 12:.1f} ft "
                f"(no size schedule found on the PLAN sheet -- only bare 'D' tags)."
            )
        if window_width_in == DEFAULT_WINDOW_WIDTH_IN and window_height_in == DEFAULT_WINDOW_HEIGHT_IN:
            assumptions.append(
                f"Window size assumed at {window_width_in / 12:.1f}x{window_height_in / 12:.1f} ft "
                f"(no size schedule found on the PLAN sheet -- only bare 'W' tags)."
            )
        assumptions.append(
            f"{int(plan.door_count)} door(s) and {int(plan.window_count)} window(s) split evenly across "
            f"the two long walls (PLAN sheet doesn't say which side each opening is on); "
            f"gable end walls assumed blank."
        )
    if not section.has_ridge_data:
        assumptions.append(
            "No roof-rise data found past eaves level on the SECTION sheet -- rendered as a flat "
            "roof at eaves height rather than a guessed pitch."
        )
    if section.steel_column_size_in is None:
        assumptions.append(
            "No steel column cross-section note found near a 'BASE PLATE' label on the SECTION "
            "sheet -- the render's steel columns use a default size rather than a measured one."
        )

    return EnvelopeTakeoff(
        building_length_ft=length_ft,
        building_width_ft=width_ft,
        wall_thickness_in=section.wall_thickness_in,
        ffl_level_ft=section.ffl_height_in / IN_PER_FT,
        wall_top_level_ft=section.wall_top_level_in / IN_PER_FT,
        eaves_level_ft=section.eaves_level_in / IN_PER_FT,
        ridge_level_ft=section.ridge_level_in / IN_PER_FT,
        has_ridge_data=section.has_ridge_data,
        wall_height_ft=wall_height_ft,
        steel_column_size_ft=(
            section.steel_column_size_in / IN_PER_FT if section.steel_column_size_in is not None else None
        ),
        sides=sides,
        assumptions=assumptions,
    )
