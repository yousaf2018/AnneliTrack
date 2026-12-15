"""Zone-occupancy endpoints: wall (thigmotaxis) vs. center time."""

from __future__ import annotations

import numpy as np

from .base import EndpointContext, EndpointModule, EndpointRow
from .registry import register_endpoint


def _norm_distances(ctx: EndpointContext, arena_id, grp) -> np.ndarray | None:
    arena = ctx.arenas.get(int(arena_id)) if ctx.arenas else None
    if not arena:
        return None
    x = grp["centroid_x_px"].to_numpy(dtype=float)
    y = grp["centroid_y_px"].to_numpy(dtype=float)
    cx, cy = float(arena["cx"]), float(arena["cy"])
    if arena.get("shape") == "rect":
        return np.maximum(np.abs(x - cx) / max(1e-9, float(arena["r"])),
                          np.abs(y - cy) / max(1e-9, float(arena.get("ry") or arena["r"])))
    return np.hypot(x - cx, y - cy) / max(1e-9, float(arena["r"]))


@register_endpoint
class OccupancyEndpoints(EndpointModule):
    name = "occupancy"
    description = "Fraction of time near the wall vs. center of each arena/tank (thigmotaxis)."
    required_columns = ("centroid_x_px", "centroid_y_px")

    def is_applicable(self, ctx: EndpointContext) -> bool:
        if ctx.timeseries_df is None or ctx.timeseries_df.empty:
            return False
        return bool(ctx.arenas) or "thigmotaxis_pct" in ctx.timeseries_df.columns

    def compute(self, ctx: EndpointContext) -> list[EndpointRow]:
        wall_edge = float(ctx.params.get("wall_normalized_distance", 0.80))
        rows: list[EndpointRow] = []
        for key, grp in ctx.groups():
            nd = _norm_distances(ctx, key[0], grp)
            if nd is not None:
                rows.append(self._row("wall_time", float(np.mean(nd > wall_edge)), "fraction", key, grp))
                rows.append(self._row("wall_time_outer20", float(np.mean(nd > 0.80)), "fraction", key, grp))
                rows.append(self._row("center_time_inner50", float(np.mean(nd <= 0.50)), "fraction", key, grp))
                rows.append(self._row("mean_distance_from_center_norm", float(np.mean(nd)), "ratio", key, grp))
            elif "thigmotaxis_pct" in grp.columns:
                rows.append(self._row("wall_time", float(grp["thigmotaxis_pct"].mean()) / 100.0, "fraction", key, grp))
        return rows
