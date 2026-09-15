"""
Shared geometry primitives — a straight-line wall segment in PDF-point
coordinates, and the projection helper used to test whether a point (e.g. a
piece of dimension text) sits near/along that segment.

Split out from the old wall_detection.py (Section 5.2, now retired — see
BUILD.md Section 5.4 history) because these two pieces are generic and still
used by the new envelope takeoff / dimension modules, even though the
double-line offset *detection* logic that used to live alongside them was
tuned specifically for architectural room-plan PDFs and doesn't apply to
industrial shed drawings.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

Point = tuple[float, float]


@dataclass
class WallSegment:
    """A wall centerline + thickness, in original PDF point coordinates."""

    start: Point
    end: Point
    thickness: float
    angle_deg: float
    source_segment_count: int = 0

    @property
    def length(self) -> float:
        return math.hypot(self.end[0] - self.start[0], self.end[1] - self.start[1])


def project_onto_wall(point: Point, wall: WallSegment) -> tuple[float, float]:
    """Return (t, perp): `point` expressed in the wall's own (direction,
    perpendicular) frame, with t=0 at wall.start and t=length at wall.end."""
    theta = math.radians(wall.angle_deg)
    dx, dy = math.cos(theta), math.sin(theta)
    sx, sy = wall.start
    px, py = point[0] - sx, point[1] - sy
    t = px * dx + py * dy
    perp = -px * dy + py * dx
    return t, perp
