"""Arena / tank ROI geometry for the (multi-well) tracking engine.

An ROI is a circle or rectangle in *processing* coordinates (the resized
frame the engine works on). Coordinates can be scaled to/from the original
video resolution with :meth:`WellROI.scaled`.
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Dict, List, Optional


@dataclass
class WellROI:
    """One tank/well/arena. ``well_id`` is 1-based (Tank 1, 2, 3, ...)."""

    well_id: int
    cx: float  # center X, processing-resolution px
    cy: float  # center Y, processing-resolution px
    r: float  # circle radius, or rect half-width (rx)
    shape: str = "circle"  # "circle" | "rect"
    ry: Optional[float] = None  # rect half-height; defaults to r for circles
    expected_animals: int = 0  # max animals in this ROI; 0 = inherit the global default (1)

    def __post_init__(self) -> None:
        if self.shape not in ("circle", "rect"):
            raise ValueError(f"ROI shape must be 'circle' or 'rect', got {self.shape!r}")
        if self.shape == "circle":
            self.ry = None
        self.expected_animals = max(0, int(self.expected_animals))

    @property
    def half_w(self) -> float:
        return float(self.r)

    @property
    def half_h(self) -> float:
        if self.shape == "rect" and self.ry is not None:
            return float(self.ry)
        return float(self.r)

    @property
    def span_x_px(self) -> float:
        return 2.0 * self.half_w

    @property
    def span_y_px(self) -> float:
        return 2.0 * self.half_h

    @property
    def bbox(self) -> tuple[int, int, int, int]:
        """(x1, y1, x2, y2) bounding box, clamped at 0 on the low side."""
        return (
            max(0, int(math.floor(self.cx - self.half_w))),
            max(0, int(math.floor(self.cy - self.half_h))),
            int(math.ceil(self.cx + self.half_w)) + 1,
            int(math.ceil(self.cy + self.half_h)) + 1,
        )

    def contains(self, x: float, y: float) -> bool:
        if self.shape == "rect":
            return abs(x - self.cx) <= self.half_w and abs(y - self.cy) <= self.half_h
        return math.hypot(x - self.cx, y - self.cy) <= self.half_w

    def normalized_distance(self, x: float, y: float) -> float:
        """Distance from center as a fraction of the ROI radius (0=center, 1=edge)."""
        if self.shape == "rect":
            return max(abs(x - self.cx) / max(1e-9, self.half_w),
                       abs(y - self.cy) / max(1e-9, self.half_h))
        return math.hypot(x - self.cx, y - self.cy) / max(1e-9, self.half_w)

    def scaled(self, sx: float, sy: float) -> "WellROI":
        """Return a copy scaled by (sx, sy) — e.g. processing px -> original px."""
        if self.shape == "rect":
            return WellROI(self.well_id, self.cx * sx, self.cy * sy,
                           self.half_w * sx, "rect", self.half_h * sy, self.expected_animals)
        s = min(sx, sy)
        return WellROI(self.well_id, self.cx * sx, self.cy * sy, self.half_w * s, "circle",
                       None, self.expected_animals)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "WellROI":
        return cls(
            well_id=int(data["well_id"]),
            cx=float(data["cx"]),
            cy=float(data["cy"]),
            r=float(data["r"]),
            shape=str(data.get("shape", "circle")),
            ry=float(data["ry"]) if data.get("ry") is not None else None,
            expected_animals=int(data.get("expected_animals") or 0),
        )


def make_grid_rois(
    rows: int,
    cols: int,
    shape: str,
    proc_w: int,
    proc_h: int,
    margin: float = 0.03,
    inset: float = 0.90,
    start_id: int = 1,
    reverse_columns: bool = True,
    expected_animals: int = 0,
) -> List[WellROI]:
    """Generate a rows x cols grid of tank ROIs.

    Numbering follows the reference experiment layout: Tank 1 is top-right,
    then numbering proceeds right-to-left, top row first (``reverse_columns``).
    """
    rows = max(1, int(rows))
    cols = max(1, int(cols))
    usable_w = proc_w * (1.0 - 2.0 * margin)
    usable_h = proc_h * (1.0 - 2.0 * margin)
    start_x = proc_w * margin
    start_y = proc_h * margin
    cell_w = usable_w / cols
    cell_h = usable_h / rows

    wells: List[WellROI] = []
    tank_num = int(start_id)
    col_order = range(cols - 1, -1, -1) if reverse_columns else range(cols)
    for row in range(rows):
        for col in col_order:
            cx = start_x + (col + 0.5) * cell_w
            cy = start_y + (row + 0.5) * cell_h
            if shape == "rect":
                wells.append(WellROI(tank_num, cx, cy, cell_w * 0.48 * inset, "rect", cell_h * 0.48 * inset, expected_animals))
            else:
                wells.append(WellROI(tank_num, cx, cy, min(cell_w, cell_h) * 0.47 * inset, "circle", None, expected_animals))
            tank_num += 1
    return wells


def save_rois(path: str | Path, wells: List[WellROI], proc_w: int, proc_h: int,
              extra: Optional[dict] = None) -> Path:
    payload: dict = {
        "proc_w": int(proc_w),
        "proc_h": int(proc_h),
        "wells": [w.to_dict() for w in wells],
    }
    if extra:
        payload.update(extra)
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return out


def load_rois(path: str | Path, target_w: Optional[int] = None,
              target_h: Optional[int] = None) -> tuple[List[WellROI], dict]:
    """Load ROIs, optionally rescaling from the saved proc size to a target size."""
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    wells = [WellROI.from_dict(w) for w in payload.get("wells", [])]
    src_w, src_h = payload.get("proc_w"), payload.get("proc_h")
    if target_w and target_h and src_w and src_h and (src_w != target_w or src_h != target_h):
        wells = [w.scaled(target_w / src_w, target_h / src_h) for w in wells]
    return wells, payload


def roi_mask(well: WellROI, x1: int, y1: int, x2: int, y2: int):
    """Boolean mask of `well` inside the bbox (x1..x2, y1..y2) — cached by the engine."""
    import numpy as np

    yy, xx = np.ogrid[y1:y2 + 1, x1:x2 + 1]
    if well.shape == "rect":
        return (np.abs(xx - well.cx) <= well.half_w) & (np.abs(yy - well.cy) <= well.half_h)
    return ((xx - well.cx) ** 2 + (yy - well.cy) ** 2) <= (well.half_w * well.half_w)
