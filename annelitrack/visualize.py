"""Annotated video rendering and trajectory/heatmap plotting."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Tuple
import cv2
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from annelitrack.track import TrackedPoint


def _overlay_bgr(ov: dict, key: str, default) -> Tuple[int, int, int]:
    try:
        vals = tuple(int(round(float(v))) for v in ov.get(key, default))
    except Exception:
        return tuple(int(v) for v in default)  # type: ignore[return-value]
    if len(vals) != 3:
        return tuple(int(v) for v in default)  # type: ignore[return-value]
    return tuple(max(0, min(255, v)) for v in vals)  # type: ignore[return-value]


def draw_annotations(
    frame: np.ndarray,
    points: List[TrackedPoint],
    trails: Dict[int, List[Tuple[float, float]]],
    overlay: dict | None = None,
) -> np.ndarray:
    """Legacy-path annotations honoring the same overlay settings.

    ``overlay`` is an ``OverlayConfig`` dict; ``None`` keeps the legacy
    all-on defaults. The detection bbox is drawn when ``show_wells`` is on
    (there are no tank ROIs on this path), the centroid dot follows
    ``show_centroid``, trails follow ``show_trajectory``, and labels follow
    ``show_labels`` with the configured template/colors.
    """
    ov = dict(overlay or {})

    class _Safe(dict):
        def __missing__(self, key):
            return "{" + key + "}"

    template = str(ov.get("label_template") or "Tank {tank} - Animal {animal}")
    bbox_color = _overlay_bgr(ov, "well_color", (0, 200, 120))
    centroid_color = _overlay_bgr(ov, "centroid_color", (0, 120, 255))
    traj_color = _overlay_bgr(ov, "trajectory_color", (255, 200, 0))
    if traj_color == (0, 0, 0):
        traj_color = (255, 200, 0)
    label_color = _overlay_bgr(ov, "label_color", (255, 255, 255))
    label_bg = _overlay_bgr(ov, "label_bg_color", (15, 23, 42))
    try:
        font_scale = float(ov.get("label_font_scale", 0.5))
    except Exception:
        font_scale = 0.5
    label_thick = max(1, int(ov.get("label_thickness", 1) or 1))
    show_bbox = bool(ov.get("show_wells", True))
    show_centroid = bool(ov.get("show_centroid", True))
    show_labels = bool(ov.get("show_labels", True))
    show_traj = bool(ov.get("show_trajectory", True))

    annotated = frame.copy()
    for pt in points:
        x1, y1, x2, y2 = pt.bbox
        if show_bbox:
            cv2.rectangle(annotated, (x1, y1), (x2, y2), bbox_color,
                          max(1, int(ov.get("well_thickness", 2) or 2)))
        if show_centroid:
            cx, cy = int(round(pt.centroid_x_px)), int(round(pt.centroid_y_px))
            cv2.circle(annotated, (cx, cy), max(1, int(ov.get("centroid_radius", 4) or 4)),
                       centroid_color, -1)
        if show_labels:
            label = template.format_map(_Safe(
                tank=int(pt.arena_id), animal=int(pt.track_id), track=int(pt.track_id),
                frame=0, frame_total=0))
            (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, font_scale, label_thick)
            ly = max(16, y1 - 6)
            cv2.rectangle(annotated, (max(0, x1 - 3), ly - th - 3),
                          (x1 + tw + 4, ly + 4), label_bg, -1)
            cv2.putText(annotated, label, (x1, ly), cv2.FONT_HERSHEY_SIMPLEX,
                        font_scale, label_color, label_thick, cv2.LINE_AA)

        trail = trails.get(pt.track_id, [])
        if show_traj and len(trail) >= 2:
            pts_arr = np.array([(int(round(px)), int(round(py))) for px, py in trail], dtype=np.int32)
            cv2.polylines(annotated, [pts_arr], isClosed=False, color=traj_color,
                          thickness=max(1, int(ov.get("trajectory_thickness", 2) or 2)))

    return annotated


def save_trajectories_and_heatmaps(
    timeseries_df: pd.DataFrame,
    frame_width: int,
    frame_height: int,
    out_path: str | Path,
) -> Path:
    out_file = Path(out_path)
    out_file.parent.mkdir(parents=True, exist_ok=True)

    fig, axes = plt.subplots(1, 2, figsize=(12, 5), dpi=150)
    ax_traj, ax_heat = axes

    if not timeseries_df.empty:
        for track_id, grp in timeseries_df.groupby("track_id"):
            ax_traj.plot(
                grp["centroid_x_px"],
                grp["centroid_y_px"],
                marker=".",
                markersize=2,
                linewidth=1.5,
                label=f"Track {track_id}",
            )
        ax_traj.legend(loc="best", fontsize=8)

        heatmap, _, _ = np.histogram2d(
            timeseries_df["centroid_x_px"],
            timeseries_df["centroid_y_px"],
            bins=[32, 32],
            range=[[0, max(1, frame_width)], [0, max(1, frame_height)]],
        )
        im = ax_heat.imshow(
            heatmap.T,
            origin="lower",
            aspect="auto",
            extent=[0, frame_width, 0, frame_height],
            cmap="inferno",
        )
        fig.colorbar(im, ax=ax_heat, label="Frames Occupied")
    else:
        ax_traj.text(0.5, 0.5, "No tracks detected", ha="center", va="center")
        ax_heat.text(0.5, 0.5, "No occupancy data", ha="center", va="center")

    ax_traj.set_title("Specimen Trajectories")
    ax_traj.set_xlabel("X (px)")
    ax_traj.set_ylabel("Y (px)")
    ax_traj.set_xlim(0, max(1, frame_width))
    ax_traj.set_ylim(max(1, frame_height), 0)

    ax_heat.set_title("Spatial Density Heatmap")
    ax_heat.set_xlabel("X (px)")
    ax_heat.set_ylabel("Y (px)")

    plt.tight_layout()
    plt.savefig(out_file)
    plt.close(fig)
    return out_file
