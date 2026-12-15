"""Tests for the well engine (background/spine/Kalman) and endpoint modules."""

import cv2
import numpy as np
import pandas as pd
import pytest

from annelitrack.background import build_background
from annelitrack.config import load_config, save_config
from annelitrack.engine import PolychaeteTrackerEngine
from annelitrack.endpoints import EndpointContext, available_endpoints, compute_endpoints
from annelitrack.roi import WellROI, make_grid_rois
from annelitrack.segmentation import SegmentationConfig


def _worm_frame(shape=(240, 320), center=(160, 120), angle=20.0):
    bg = np.full((*shape, 3), 200, np.uint8)
    frame = bg.copy()
    cv2.ellipse(frame, center, (45, 9), angle, 0, 360, (40, 40, 40), -1)
    return bg, frame


def test_engine_detects_worm_and_extracts_spine_endpoints():
    bg, frame = _worm_frame()
    eng = PolychaeteTrackerEngine(proc_w=320, proc_h=240)
    eng.set_wells([WellROI(1, 160, 120, 110, "circle")])
    eng.bg_green = bg[:, :, 1].copy()

    _proc, results = eng.process_frame(frame, dt=1 / 30)
    res = results[0]
    assert res is not None
    assert len(res.spine) == 21
    # endpoints of the ellipse (major axis 45px at 20°) are ~90px apart, straight
    span = float(np.hypot(res.head_x - res.tail_x, res.head_y - res.tail_y))
    assert 70 < span < 100
    assert res.body_length_px > 60
    assert res.straightness > 0.9
    assert res.blob_count >= 1


def test_grid_rois_numbering_top_right_first():
    wells = make_grid_rois(rows=1, cols=3, shape="circle", proc_w=300, proc_h=100)
    assert [w.well_id for w in wells] == [1, 2, 3]
    assert wells[0].cx > wells[1].cx > wells[2].cx  # Tank 1 is rightmost


def test_build_background_median_recovers_static_background(tmp_path):
    video = tmp_path / "bg.mp4"
    writer = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"mp4v"), 10, (160, 120))
    rng = np.random.default_rng(0)
    for i in range(20):
        frame = np.full((120, 160, 3), 180, np.uint8)
        if i % 3 == 0:  # "animal" occludes this spot in only 1/3 of frames
            frame[40:60, 60:100] = (30, 30, 30)
        writer.write(frame)
    writer.release()
    bg = build_background(video, 160, 120, method="median", sample_count=10)
    assert bg is not None and bg.shape == (120, 160)
    assert int(bg[50, 80]) > 150  # median ≈ background (180), not the occluder (30)


def test_segmentation_config_rejects_bad_method():
    with pytest.raises(ValueError):
        SegmentationConfig(method="magic")


def _synthetic_tracking_df() -> pd.DataFrame:
    n = 60
    t = np.arange(n) / 10.0
    return pd.DataFrame({
        "frame_idx": range(n), "timestamp_s": t, "arena_id": 1, "track_id": 1,
        "centroid_x_px": 100 + 10 * t, "centroid_y_px": np.full(n, 120.0),
        "area_px": 500.0, "confidence": 0.9,
        "step_distance_px": 1.0, "step_distance_mm": 0.4,
        "speed_mm_s": np.where(t < 3, 4.0, 0.0),
        "body_length_px": 80.0, "straightness": 0.9, "mean_curvature": 0.01,
        "is_coiled": 0, "thigmotaxis_pct": 85.0,
        "head_x_px": 140.0, "head_y_px": 120.0, "tail_x_px": 60.0, "tail_y_px": 120.0,
    })


def test_all_builtin_endpoints_registered_and_compute():
    assert set(available_endpoints()) == {"activity", "behavioral", "locomotion", "occupancy", "posture"}
    ctx = EndpointContext(timeseries_df=_synthetic_tracking_df(), summary_df=pd.DataFrame(),
                          pixels_per_mm=2.5, fps=10,
                          arenas={1: {"cx": 160, "cy": 120, "r": 110, "shape": "circle"}})
    ep = compute_endpoints(ctx)
    by_module = ep.groupby("module").size().to_dict()
    assert by_module["activity"] == 2
    assert by_module["locomotion"] == 9
    assert by_module["occupancy"] == 4
    assert by_module["posture"] == 6
    # behavioral: speed/state/BL/zone/entropy rows (fractal omitted: 60-frame
    # straight track is degenerate for the step-series estimator)
    beh = ep[ep.module == "behavioral"]
    assert by_module["behavioral"] == len(beh) >= 15
    beh_map = dict(zip(beh.endpoint, beh.value))
    assert beh_map["immobility_pct"] == pytest.approx(0.0)
    assert beh_map["moving_pct"] == pytest.approx(100.0)
    assert beh_map["mean_body_length_cm"] == pytest.approx(3.2)  # 80 px / 25 px/cm
    assert beh_map["zone_a_pct"] == pytest.approx(0.0)  # y == centre, not below it
    total = ep.loc[ep.endpoint == "total_distance", "value"].iloc[0]
    assert total == pytest.approx(24.0, abs=0.5)


def test_endpoints_skip_cleanly_without_spine_columns():
    df = _synthetic_tracking_df().drop(columns=["body_length_px", "straightness", "mean_curvature"])
    ctx = EndpointContext(timeseries_df=df, summary_df=pd.DataFrame(), pixels_per_mm=2.5, fps=10)
    ep = compute_endpoints(ctx)
    assert "posture" not in set(ep["module"])
    assert "locomotion" in set(ep["module"])


def test_config_roundtrip_with_wells_and_endpoints(tmp_path):
    cfg_path = tmp_path / "exp.yaml"
    cfg_path.write_text(
        "project:\n  name: t\n  output_dir: out\n"
        "input:\n  video_path: v.mp4\n  pixels_per_mm: 2.0\n"
        "engine:\n  proc_w: 320\n  proc_h: 240\n"
        "wells:\n  - well_id: 1\n    cx: 160\n    cy: 120\n    r: 100\n    shape: rect\n    ry: 80\n"
        "endpoints:\n  modules: [locomotion, posture]\n  activity_bin_s: 5.0\n"
    )
    cfg = load_config(cfg_path)
    assert cfg.wells[0].shape == "rect" and cfg.wells[0].ry == 80
    assert cfg.endpoints.modules == ["locomotion", "posture"]
    out = tmp_path / "saved.yaml"
    save_config(cfg, out)
    cfg2 = load_config(out)
    assert cfg2.wells[0].cx == 160 and cfg2.segmentation.method == cfg.segmentation.method
