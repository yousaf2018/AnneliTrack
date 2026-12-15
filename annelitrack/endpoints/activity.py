"""Activity time-course endpoints: speed binned over the recording."""

from __future__ import annotations

import numpy as np

from .base import EndpointContext, EndpointModule, EndpointRow
from .registry import register_endpoint


@register_endpoint
class ActivityEndpoints(EndpointModule):
    name = "activity"
    description = "Mean speed per time bin (activity time-course) plus overall active fraction."
    required_columns = ("speed_mm_s", "timestamp_s")

    def compute(self, ctx: EndpointContext) -> list[EndpointRow]:
        bin_s = float(ctx.params.get("activity_bin_s", 10.0))
        rows: list[EndpointRow] = []
        for key, grp in ctx.groups():
            t = grp["timestamp_s"].to_numpy(dtype=float)
            speed = grp["speed_mm_s"].to_numpy(dtype=float)
            if len(t) == 0:
                continue
            t0, t1 = float(t.min()), float(t.max())
            n_bins = max(1, int(np.ceil((t1 - t0) / bin_s))) if t1 > t0 else 1
            active = float(np.mean(speed >= float(ctx.params.get("immobility_speed_mm_s", 0.05))))
            rows.append(self._row("active_fraction", active, "fraction", key, grp))
            for b in range(n_bins):
                lo, hi = t0 + b * bin_s, t0 + (b + 1) * bin_s
                sel = (t >= lo) & (t < hi) if b < n_bins - 1 else (t >= lo) & (t <= hi)
                if not np.any(sel):
                    continue
                r = self._row("activity_bin_mean_speed", float(np.mean(speed[sel])), "mm/s", key, grp[sel],
                              details=f"bin={b};t_start_s={lo:.2f};t_end_s={hi:.2f}")
                rows.append(r)
        return rows
