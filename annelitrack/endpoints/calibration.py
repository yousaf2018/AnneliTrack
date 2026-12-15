"""Scale calibration helpers for endpoint extraction (pixels per cm).

Ported/adapted from the fish reference dialog's
``calculate_pixel_cm_ratio(video_path, known_cm, scale_points)``: the ratio
is simply the pixel distance between two clicked points divided by the
known real-world distance between them. AnneliTrack's version is headless
and GUI-agnostic — the calibration dialog only collects the two points.
"""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass
class ArenaConfig:
    """One arena/tank rectangle plus its division-center percentages.

    ``x``/``y``/``w``/``h`` are pixels in the tracking-table coordinate
    space; ``cx_pct``/``cy_pct`` (0-100) position the zone-division center
    inside the rectangle (50/50 = geometric center).
    """

    arena_id: int = 1
    name: str = ""
    x: float = 0.0
    y: float = 0.0
    w: float = 0.0
    h: float = 0.0
    cx_pct: float = 50.0
    cy_pct: float = 50.0

    @property
    def center_x(self) -> float:
        return self.x + self.w * self.cx_pct / 100.0

    @property
    def center_y(self) -> float:
        return self.y + self.h * self.cy_pct / 100.0

    def to_context_arena(self) -> dict:
        """Convert to the ``EndpointContext.arenas`` dict shape (cx/cy/r/ry/shape)."""
        return {
            "cx": self.x + self.w / 2.0,
            "cy": self.y + self.h / 2.0,
            "r": self.w / 2.0,
            "shape": "rect",
            "ry": self.h / 2.0,
            "x": self.x,
            "y": self.y,
            "w": self.w,
            "h": self.h,
        }


def calculate_pixel_cm_ratio(scale_points, known_cm: float) -> float:
    """Return pixels-per-cm from exactly two points ``[(x1,y1),(x2,y2)]``.

    Raises:
        ValueError: if there are not exactly two points, the points are
            identical, or ``known_cm`` is not positive.
    """
    pts = list(scale_points or [])
    if len(pts) != 2:
        raise ValueError(f"Calibration needs exactly 2 points, got {len(pts)}.")
    known = float(known_cm)
    if known <= 0:
        raise ValueError("Known real-world distance (cm) must be positive.")
    (x1, y1), (x2, y2) = ((float(p[0]), float(p[1])) for p in pts)
    dist_px = math.hypot(x2 - x1, y2 - y1)
    if dist_px <= 0:
        raise ValueError("Calibration points are identical — click two different points.")
    return dist_px / known
