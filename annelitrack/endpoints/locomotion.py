"""Locomotion endpoints: distance, speed, displacement, immobility bouts."""

from __future__ import annotations

import numpy as np

from .base import EndpointContext, EndpointModule, EndpointRow
from .registry import register_endpoint


@register_endpoint
class LocomotionEndpoints(EndpointModule):
    name = "locomotion"
    description = "Distance travelled, speed statistics, net displacement, tortuosity and immobility/movement bouts."
    required_columns = ("centroid_x_px", "centroid_y_px", "timestamp_s")

    def compute(self, ctx: EndpointContext) -> list[EndpointRow]:
        ppm = max(1e-9, ctx.pixels_per_mm)
        immobile_below = float(ctx.params.get("immobility_speed_mm_s", 0.05))
        rows: list[EndpointRow] = []
        for key, grp in ctx.groups():
            t = grp["timestamp_s"].to_numpy(dtype=float)
            x = grp["centroid_x_px"].to_numpy(dtype=float) / ppm
            y = grp["centroid_y_px"].to_numpy(dtype=float) / ppm
            dt = np.diff(t, prepend=t[0]) if len(t) else np.array([])
            dt[0] = dt[1] if len(dt) > 1 else 1.0 / max(1.0, ctx.fps)
            steps = np.hypot(np.diff(x, prepend=x[0]), np.diff(y, prepend=y[0])) if len(x) else np.array([])
            if len(steps) > 1:
                steps[0] = steps[1]
            speed = steps / np.maximum(dt, 1e-9) if len(steps) else np.array([0.0])
            total = float(np.sum(steps))
            net = float(np.hypot(x[-1] - x[0], y[-1] - y[0])) if len(x) > 1 else 0.0

            rows.append(self._row("total_distance", total, "mm", key, grp))
            rows.append(self._row("mean_speed", float(np.mean(speed)), "mm/s", key, grp))
            rows.append(self._row("max_speed", float(np.max(speed)), "mm/s", key, grp))
            rows.append(self._row("p95_speed", float(np.percentile(speed, 95)), "mm/s", key, grp))
            rows.append(self._row("net_displacement", net, "mm", key, grp))
            rows.append(self._row("tortuosity", total / net if net > 1e-6 else 1.0, "ratio", key, grp))

            immobile = speed < immobile_below
            rows.append(self._row("immobility_fraction", float(np.mean(immobile)), "fraction", key, grp))
            # movement bouts: runs of non-immobile frames
            bouts, in_bout = 0, False
            bout_durations, bout_start = [], 0.0
            for i, (im, ti) in enumerate(zip(immobile, t)):
                if not im and not in_bout:
                    in_bout, bout_start, bouts = True, ti, bouts + 1
                elif im and in_bout:
                    in_bout = False
                    bout_durations.append(float(ti - bout_start))
            if in_bout and len(t):
                bout_durations.append(float(t[-1] - bout_start))
            rows.append(self._row("movement_bout_count", bouts, "count", key, grp))
            rows.append(self._row("mean_bout_duration", float(np.mean(bout_durations)) if bout_durations else 0.0,
                                  "s", key, grp))
        return rows
