"""Qt tests for the Endpoints tab additions (offscreen, skipped without PyQt6)."""

import os

import pytest

pytest.importorskip("PyQt6.QtWidgets")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(scope="module")
def qapp():
    from PyQt6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_endpoints_tab_widgets_and_config(qapp, tmp_path):
    from annelitrack.ui.main_window import AnneliTrackWindow

    win = AnneliTrackWindow()
    try:
        assert "behavioral" in win.ep_checks
        assert win.spin_ep_px_per_cm.value() == 0.0
        assert win.spin_ep_immob_cm.value() == pytest.approx(0.1)
        assert win.spin_ep_rapid_cm.value() == pytest.approx(3.0)
        assert win.combo_ep_rule.count() == 4
        assert win.combo_ep_arena.count() == len(win.engine.wells) + 1  # + Global
        # per-tank center flows into the AppConfig
        win.combo_ep_arena.setCurrentIndex(1)  # Tank 1
        win.spin_ep_acx.setValue(25.0)
        win._on_ep_apply_center()
        win.spin_ep_px_per_cm.setValue(18.74)
        cfg = win.make_app_config("video.mp4", str(tmp_path / "out"))
        assert cfg.endpoints.pixels_per_cm == pytest.approx(18.74)
        assert cfg.endpoints.arena_centers == {"1": [25.0, 50.0]}
        assert cfg.endpoints.immobility_threshold_cm_s == pytest.approx(0.1)
        # collect/apply round-trip preserves the settings
        win._apply_ep_dict(win._collect_ep_dict())
        assert win.ep_arena_centers[1][0] == pytest.approx(25.0)
    finally:
        win.close()


def test_calibration_dialog_ratio(qapp):
    from PyQt6.QtGui import QPixmap

    from annelitrack.ui.calibration_dialog import PixelCmCalibrationDialog

    dlg = PixelCmCalibrationDialog(reference_pixmap=QPixmap(200, 100))
    dlg.set_points([(10, 10), (110, 10)])
    dlg.spin_known_cm.setValue(2.0)
    assert dlg.px_per_cm() == pytest.approx(50.0)
    assert dlg.btn_ok.isEnabled()
    dlg.set_points([(10, 10), (10, 10)])  # identical points -> invalid
    assert dlg.px_per_cm() == 0.0
    assert not dlg.btn_ok.isEnabled()


def test_division_preview_paints(qapp):
    import numpy as np

    from annelitrack.ui.division_preview import DivisionPreviewWidget

    pv = DivisionPreviewWidget()
    pv.set_frame_bgr(np.zeros((100, 200, 3), dtype="uint8"))
    pv.set_arena_rect((20, 10, 120, 80))
    pv.set_center_pct(50.0, 50.0)
    pixmap = pv.grab()
    assert pixmap is not None and not pixmap.isNull()


def test_endpoints_extraction_thread_runs(qapp, tmp_path):
    import numpy as np
    import pandas as pd

    from annelitrack.ui.workers import EndpointsExtractionThread

    n = 30
    csv_path = tmp_path / "tracks.csv"
    pd.DataFrame({
        "frame_idx": range(n), "timestamp_s": np.arange(n) / 10.0,
        "arena_id": 1, "track_id": 1,
        "centroid_x_px": 100.0 + np.arange(n),
        "centroid_y_px": np.full(n, 100.0),
    }).to_csv(csv_path, index=False)

    results = []
    thread = EndpointsExtractionThread(
        [str(csv_path)], str(tmp_path / "out"),
        {"pixels_per_cm": 10.0, "fps_override": 10.0, "modules": ["behavioral"]})
    thread.finished_ep.connect(lambda ok, msg, out: results.append((ok, msg, out)))
    thread.run()  # synchronous in tests; signals still emit to slots
    assert results and results[0][0] is True
    assert (tmp_path / "out" / "endpoints_summary.csv").is_file()
