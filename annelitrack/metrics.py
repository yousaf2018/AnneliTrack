"""Locomotion and behavioral metric calculations."""

from __future__ import annotations

from dataclasses import asdict
from typing import List, Tuple
import numpy as np
import pandas as pd

from annelitrack.track import TrackedPoint


def compute_timeseries_metrics(
    points: List[TrackedPoint],
    pixels_per_mm: float,
    fps: float,
) -> pd.DataFrame:
    if not points:
        return pd.DataFrame(
            columns=[
                "frame_idx",
                "timestamp_s",
                "chunk_idx",
                "arena_id",
                "track_id",
                "centroid_x_px",
                "centroid_y_px",
                "area_px",
                "confidence",
                "step_distance_px",
                "step_distance_mm",
                "speed_mm_s",
            ]
        )

    df = pd.DataFrame([asdict(p) for p in points])
    return add_tracking_derived_columns(df, pixels_per_mm, fps)


def add_tracking_derived_columns(df: pd.DataFrame, pixels_per_mm: float, fps: float) -> pd.DataFrame:
    """Add step_distance_px/mm and speed_mm_s columns to any tracking table.

    Shared by the legacy centroid pipeline and the well-engine pipeline so
    both produce identical derived locomotion columns.
    """
    if df.empty:
        for col in ("step_distance_px", "step_distance_mm", "speed_mm_s"):
            df[col] = pd.Series(dtype=float)
        return df
    df = df.sort_values(["arena_id", "track_id", "frame_idx"]).reset_index(drop=True)

    step_px = np.zeros(len(df), dtype=float)
    speed_mm_s = np.zeros(len(df), dtype=float)

    for _, grp_idx in df.groupby(["arena_id", "track_id"]).groups.items():
        idx_list = sorted(grp_idx)
        for i in range(1, len(idx_list)):
            prev_i = idx_list[i - 1]
            curr_i = idx_list[i]
            dx = df.loc[curr_i, "centroid_x_px"] - df.loc[prev_i, "centroid_x_px"]
            dy = df.loc[curr_i, "centroid_y_px"] - df.loc[prev_i, "centroid_y_px"]
            dt = max(1e-6, float(df.loc[curr_i, "timestamp_s"] - df.loc[prev_i, "timestamp_s"]))
            if dt <= 0:
                dt = 1.0 / max(1.0, fps)
            dist_px = float(np.hypot(dx, dy))
            step_px[curr_i] = dist_px
            speed_mm_s[curr_i] = (dist_px / pixels_per_mm) / dt

    df["step_distance_px"] = np.round(step_px, 3)
    df["step_distance_mm"] = np.round(step_px / pixels_per_mm, 4)
    df["speed_mm_s"] = np.round(speed_mm_s, 4)
    return df


def compute_summary_metrics(timeseries_df: pd.DataFrame) -> pd.DataFrame:
    if timeseries_df.empty:
        return pd.DataFrame(
            columns=[
                "arena_id",
                "track_id",
                "frames_tracked",
                "duration_s",
                "total_distance_mm",
                "mean_speed_mm_s",
                "max_speed_mm_s",
                "net_displacement_mm",
                "tortuosity",
                "mean_area_px",
            ]
        )

    rows = []
    for (arena_id, track_id), grp in timeseries_df.groupby(["arena_id", "track_id"]):
        grp = grp.sort_values("frame_idx")
        frames_tracked = int(len(grp))
        duration_s = round(float(grp["timestamp_s"].max() - grp["timestamp_s"].min()), 3)
        total_dist_mm = float(grp["step_distance_mm"].sum())
        mean_speed = float(grp["speed_mm_s"].mean())
        max_speed = float(grp["speed_mm_s"].max())

        x0, y0 = float(grp["centroid_x_px"].iloc[0]), float(grp["centroid_y_px"].iloc[0])
        x1, y1 = float(grp["centroid_x_px"].iloc[-1]), float(grp["centroid_y_px"].iloc[-1])
        # Convert net pixel displacement using step ratio when available
        px_per_mm = (
            float((grp["step_distance_px"] / grp["step_distance_mm"].replace(0, np.nan)).dropna().mean())
            if (grp["step_distance_mm"] > 0).any()
            else 1.0
        )
        net_disp_mm = float(np.hypot(x1 - x0, y1 - y0) / max(1e-6, px_per_mm))
        tortuosity = round(total_dist_mm / net_disp_mm, 3) if net_disp_mm > 1e-4 else 1.0

        rows.append(
            {
                "arena_id": int(arena_id),
                "track_id": int(track_id),
                "frames_tracked": frames_tracked,
                "duration_s": duration_s,
                "total_distance_mm": round(total_dist_mm, 4),
                "mean_speed_mm_s": round(mean_speed, 4),
                "max_speed_mm_s": round(max_speed, 4),
                "net_displacement_mm": round(net_disp_mm, 4),
                "tortuosity": tortuosity,
                "mean_area_px": round(float(grp["area_px"].mean()), 2),
            }
        )

    return pd.DataFrame(rows)
