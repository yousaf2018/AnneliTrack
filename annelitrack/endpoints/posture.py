"""Posture / spine endpoints (require engine spine columns in the table)."""

from __future__ import annotations

import numpy as np

from .base import EndpointContext, EndpointModule, EndpointRow
from .registry import register_endpoint


@register_endpoint
class PostureEndpoints(EndpointModule):
    name = "posture"
    description = "Body length, straightness, curvature and coiling from the extracted spine (engine path only)."
    required_columns = ("body_length_px", "straightness", "mean_curvature")

    def compute(self, ctx: EndpointContext) -> list[EndpointRow]:
        ppm = max(1e-9, ctx.pixels_per_mm)
        rows: list[EndpointRow] = []
        for key, grp in ctx.groups():
            blen_mm = grp["body_length_px"].to_numpy(dtype=float) / ppm
            rows.append(self._row("mean_body_length", float(np.mean(blen_mm)), "mm", key, grp))
            rows.append(self._row("body_length_cv", float(np.std(blen_mm) / np.mean(blen_mm)) if np.mean(blen_mm) > 0 else 0.0,
                                  "ratio", key, grp))
            rows.append(self._row("mean_straightness", float(grp["straightness"].mean()), "ratio (0-1)", key, grp))
            # curvature was computed per-pixel; convert to per-mm
            rows.append(self._row("mean_curvature", float(grp["mean_curvature"].mean()) * ppm, "1/mm", key, grp))
            if "is_coiled" in grp.columns:
                rows.append(self._row("coiled_fraction", float(grp["is_coiled"].astype(float).mean()), "fraction", key, grp))
            if "head_x_px" in grp.columns and "tail_x_px" in grp.columns:
                hx = grp["head_x_px"].to_numpy(dtype=float); hy = grp["head_y_px"].to_numpy(dtype=float)
                tx = grp["tail_x_px"].to_numpy(dtype=float); ty = grp["tail_y_px"].to_numpy(dtype=float)
                # endpoint (head) speed vs. tail speed: direction of travel readout
                rows.append(self._row("mean_head_tail_span", float(np.mean(np.hypot(hx - tx, hy - ty))) / ppm, "mm", key, grp))
        return rows
