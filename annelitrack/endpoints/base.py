"""Base types for endpoint modules."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import pandas as pd

ENDPOINT_COLUMNS = [
    "endpoint",
    "module",
    "arena_id",
    "track_id",
    "value",
    "unit",
    "n_frames",
    "details",
]


@dataclass
class EndpointContext:
    """Everything an endpoint module may need, produced by the pipeline."""

    timeseries_df: pd.DataFrame
    summary_df: pd.DataFrame
    pixels_per_mm: float = 1.0
    fps: float = 30.0
    frame_width: int = 0
    frame_height: int = 0
    # arena/tank geometry in the same pixel space as the tracking table:
    # {arena_id: {"cx":..,"cy":..,"r":..,"shape":"circle"|"rect","ry":..}}
    arenas: Dict[int, Dict[str, Any]] = field(default_factory=dict)
    params: Dict[str, Any] = field(default_factory=dict)  # module params from config
    video_path: str = ""

    def groups(self):
        """Yield ((arena_id, track_id), group_df) sorted by time."""
        if self.timeseries_df is None or self.timeseries_df.empty:
            return
        for key, grp in self.timeseries_df.groupby(["arena_id", "track_id"], sort=True):
            yield key, grp.sort_values("timestamp_s")


@dataclass
class EndpointRow:
    endpoint: str
    value: float
    unit: str = ""
    arena_id: Optional[int] = None
    track_id: Optional[int] = None
    n_frames: int = 0
    details: str = ""

    def to_dict(self, module: str) -> dict:
        return {
            "endpoint": self.endpoint,
            "module": module,
            "arena_id": self.arena_id,
            "track_id": self.track_id,
            "value": self.value,
            "unit": self.unit,
            "n_frames": self.n_frames,
            "details": self.details,
        }


class EndpointModule:
    """Base class. Subclass, set ``name``/``description``, implement ``compute``."""

    name: str = "base"
    description: str = ""
    # columns this module needs in the tracking table (checked before running)
    required_columns: tuple = ()

    def compute(self, ctx: EndpointContext) -> List[EndpointRow]:
        raise NotImplementedError

    def is_applicable(self, ctx: EndpointContext) -> bool:
        if ctx.timeseries_df is None or ctx.timeseries_df.empty:
            return False
        return all(c in ctx.timeseries_df.columns for c in self.required_columns)

    # -- helpers shared by modules -----------------------------------------
    @staticmethod
    def _row(endpoint: str, value: float, unit: str, key, grp, details: str = "") -> EndpointRow:
        arena_id, track_id = key
        return EndpointRow(endpoint=endpoint, value=round(float(value), 6), unit=unit,
                           arena_id=int(arena_id), track_id=int(track_id),
                           n_frames=int(len(grp)), details=details)
