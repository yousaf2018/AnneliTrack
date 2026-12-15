"""Annotated-video overlay customization + per-tank animal cap tests."""

from collections import deque
from dataclasses import asdict

import cv2
import numpy as np
import pytest

from annelitrack.config import AppConfig, OverlayConfig, load_config, save_config
from annelitrack.engine import PolychaeteTrackerEngine
from annelitrack.roi import WellROI
from annelitrack.track import TrackedPoint
from annelitrack.visualize import draw_annotations


def _engine_with_worms(centers=(160,), expected=1, well_id=2):
    bg = np.full((240, 320, 3), 200, np.uint8)
    frame = bg.copy()
    axes = (40, 9) if len(centers) == 1 else (16, 6)  # keep multi-worm blobs separated
    for cx in centers:
        cv2.ellipse(frame, (cx, 120), axes, 20, 0, 360, (40, 40, 40), -1)
    eng = PolychaeteTrackerEngine(proc_w=320, proc_h=240, expected_worms_per_tank=expected)
    eng.set_wells([WellROI(well_id, 160, 120, 110, "circle")])
    eng.bg_green = bg[:, :, 1].copy()
    _proc, results = eng.process_frame(frame, dt=0.1, include_mask=True)
    return eng, frame, results


def _traj():
    return {2: deque([(120.0, 120.0), (200.0, 120.0)])}


def test_per_tank_animal_cap_never_exceeded():
    _eng, _frame, results = _engine_with_worms(centers=(110, 160, 210), expected=1)
    res = results[0]
    assert res is not None
    assert res.raw_blob_count == 3
    assert res.blob_count == 1  # capped at expected_worms_per_tank
    assert res.animal_id == 2  # unique: tank 2, primary (only) animal

    _eng2, _f2, results2 = _engine_with_worms(centers=(110, 160, 210), expected=2)
    assert results2[0].blob_count == 2
    assert results2[0].raw_blob_count == 3
    assert results2[0].animal_id == 3  # (tank-1)*cap + rank + 1


def test_overlay_all_off_returns_clean_frame():
    eng, frame, results = _engine_with_worms()
    ov = asdict(OverlayConfig())
    ov.update(show_spine=False, show_centroid=False, show_head_tail=False,
              show_trajectory=False, show_labels=False, show_mask=False,
              show_wells=False, show_naive_centroid=False, show_frame_hud=False)
    out = eng.render_overlays_on_frame(frame, results, _traj(), overlay=ov)
    assert np.array_equal(out, frame)


def test_overlay_roi_off_by_default_and_toggleable():
    assert OverlayConfig().show_wells is False  # no ROI outlines on final output
    eng, frame, results = _engine_with_worms()
    ov = asdict(OverlayConfig())
    default_out = eng.render_overlays_on_frame(frame, results, _traj(), overlay=ov)
    wells_out = eng.render_overlays_on_frame(
        frame, results, _traj(), overlay={**ov, "show_wells": True})
    assert not np.array_equal(default_out, wells_out)


def test_overlay_spine_custom_color_and_thickness():
    eng, frame, results = _engine_with_worms()
    res = results[0]
    assert res is not None
    ov = asdict(OverlayConfig())
    # set both normal and coiled spine colors so the assertion is branch-proof
    ov.update(spine_color=[0, 0, 255], spine_coiled_color=[0, 0, 255], spine_thickness=3,
              show_labels=False, show_trajectory=False, show_centroid=False, show_head_tail=False)
    out = eng.render_overlays_on_frame(frame, results, _traj(), overlay=ov)
    mid = res.spine[len(res.spine) // 2]
    px = out[int(round(mid[1])), int(round(mid[0]))]
    assert px.tolist() == [0, 0, 255]  # custom BGR applied exactly


def test_overlay_labels_mask_and_template_are_customizable():
    eng, frame, results = _engine_with_worms()
    ov = asdict(OverlayConfig())
    no_labels = eng.render_overlays_on_frame(frame, results, _traj(),
                                             overlay={**ov, "show_labels": False})
    with_labels = eng.render_overlays_on_frame(frame, results, _traj(), overlay=ov)
    assert not np.array_equal(no_labels, with_labels)

    custom = eng.render_overlays_on_frame(
        frame, results, _traj(), overlay={**ov, "label_template": "T{tank} A{animal} F{frame}"})
    assert not np.array_equal(custom, with_labels)

    no_mask = eng.render_overlays_on_frame(frame, results, _traj(),
                                           overlay={**ov, "show_mask": False})
    with_mask = eng.render_overlays_on_frame(frame, results, _traj(),
                                             overlay={**ov, "show_mask": True})
    assert not np.array_equal(no_mask, with_mask)


def test_overlay_centroid_color_customizable():
    eng, frame, results = _engine_with_worms()
    res = results[0]
    ov = asdict(OverlayConfig())
    ov.update(centroid_color=[255, 0, 0], show_spine=False, show_labels=False,
              show_trajectory=False, show_head_tail=False)
    out = eng.render_overlays_on_frame(frame, results, _traj(), overlay=ov)
    px = out[int(round(res.mid_y)), int(round(res.mid_x))]
    assert px.tolist() == [255, 0, 0]


def test_legacy_annotations_honor_overlay():
    frame = np.full((120, 200, 3), 180, np.uint8)
    pt = TrackedPoint(frame_idx=0, timestamp_s=0.0, chunk_idx=0, arena_id=3,
                      track_id=7, centroid_x_px=100.0, centroid_y_px=60.0,
                      bbox=[80, 40, 120, 80], area_px=500.0, confidence=0.9)
    off = draw_annotations(frame, [pt], {7: [(90, 60), (110, 60)]},
                           overlay={"show_wells": False, "show_centroid": False,
                                    "show_labels": False, "show_trajectory": False})
    assert np.array_equal(off, frame)
    on = draw_annotations(frame, [pt], {7: [(90, 60), (110, 60)]},
                          overlay={"show_wells": True, "show_centroid": True,
                                   "show_labels": True, "show_trajectory": True,
                                   "label_template": "Tank {tank} - Animal {animal}"})
    assert not np.array_equal(on, frame)


def test_per_roi_expected_animals_overrides_global_cap():
    # Engine global cap is 1, but this ROI allows 2 animals.
    bg = np.full((240, 320, 3), 200, np.uint8)
    frame = bg.copy()
    for cx in (110, 160, 210):
        cv2.ellipse(frame, (cx, 120), (16, 6), 20, 0, 360, (40, 40, 40), -1)
    eng = PolychaeteTrackerEngine(proc_w=320, proc_h=240, expected_worms_per_tank=1)
    well = WellROI(1, 160, 120, 110, "circle", None, 2)
    eng.set_wells([well])
    eng.bg_green = bg[:, :, 1].copy()
    _p, results = eng.process_frame(frame, dt=0.1)
    assert results[0].raw_blob_count == 3
    assert results[0].blob_count == 2  # per-ROI count wins over the global default

    # And an ROI capped at 1 stays at 1 even when the global default is 3.
    eng2 = PolychaeteTrackerEngine(proc_w=320, proc_h=240, expected_worms_per_tank=3)
    eng2.set_wells([WellROI(1, 160, 120, 110, "circle", None, 1)])
    eng2.bg_green = bg[:, :, 1].copy()
    _p2, results2 = eng2.process_frame(frame, dt=0.1)
    assert results2[0].blob_count == 1


def test_roi_expected_animals_roundtrip_and_scaling():
    w = WellROI(3, 100, 80, 40, "rect", 30, 4)
    clone = WellROI.from_dict(w.to_dict())
    assert clone.expected_animals == 4
    assert w.scaled(2.0, 2.0).expected_animals == 4
    # Old payloads without the field inherit the global default (0 = inherit).
    old = WellROI.from_dict({"well_id": 1, "cx": 10, "cy": 10, "r": 5, "shape": "circle"})
    assert old.expected_animals == 0


def test_overlay_config_yaml_roundtrip_and_validation(tmp_path):
    cfg_path = tmp_path / "exp.yaml"
    cfg_path.write_text(
        "project:\n  name: t\n  output_dir: out\n"
        "input:\n  video_path: v.mp4\n"
        "overlay:\n"
        "  show_wells: true\n"
        "  spine_color: [0, 0, 255]\n"
        "  label_template: \"T{tank}-A{animal}\"\n"
        "  spine_thickness: 4\n"
    )
    cfg = load_config(cfg_path)
    assert cfg.overlay.show_wells is True
    assert cfg.overlay.spine_color == [0, 0, 255]
    out = tmp_path / "saved.yaml"
    save_config(cfg, out)
    assert load_config(out).overlay.label_template == "T{tank}-A{animal}"

    bad = AppConfig()
    bad.overlay.spine_color = [0, 0]  # type: ignore[assignment]
    with pytest.raises(ValueError):
        bad.validate()
    bad2 = AppConfig()
    bad2.overlay.mask_alpha = 1.5
    with pytest.raises(ValueError):
        bad2.validate()
