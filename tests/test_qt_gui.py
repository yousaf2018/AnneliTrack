"""Offscreen smoke test for the PyQt6 studio window (skipped without PyQt6)."""

import os

import pytest

pytest.importorskip("PyQt6.QtWidgets")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def test_qt_window_constructs_and_builds_config(tmp_path):
    from PyQt6.QtWidgets import QApplication

    from annelitrack.ui.main_window import AnneliTrackWindow

    app = QApplication.instance() or QApplication([])
    win = AnneliTrackWindow()
    try:
        assert win.windowTitle().startswith("AnneliTrack")
        assert len(win.engine.wells) == 6  # default 2x3 grid
        assert set(win.ep_checks) >= {"locomotion", "posture"}
        cfg = win.make_app_config("video.mp4", str(tmp_path / "out"))
        assert cfg.wells and cfg.engine.proc_w == 480
        assert cfg.endpoints.enabled is True
        # annotated-video overlay defaults: ROI outlines OFF on final output
        assert "show_wells" in win.ov_checks
        assert win.ov_checks["show_wells"].isChecked() is False
        assert win.ov_checks["show_spine"].isChecked() is True
        assert cfg.overlay.show_wells is False
        assert cfg.overlay.show_spine is True
        win.ov_checks["show_wells"].setChecked(True)
        win._set_ov_color("spine_color", [0, 0, 255])
        win.txt_ov_template.setText("Tank {tank} - Animal {animal}")
        cfg2 = win.make_app_config("video.mp4", str(tmp_path / "out"))
        assert cfg2.overlay.show_wells is True
        assert cfg2.overlay.spine_color == [0, 0, 255]
        win._apply_overlay_dict(win._collect_overlay_dict())
        assert win.ov_colors["spine_color"] == [0, 0, 255]
        # per-ROI animal count: Tank ROIs tab spin edits only the selected tank
        assert hasattr(win, "spin_roi_animals")
        sel_id = win.canvas.selected_well_id
        assert sel_id is not None
        win.spin_roi_animals.setValue(3)
        by_id = {w.well_id: w.expected_animals for w in win.engine.wells}
        assert by_id[sel_id] == 3
        assert all(v == 1 for k, v in by_id.items() if k != sel_id)
        # bulk Segmentation spin sets every tank, then per-tank spin overrides one
        win.spin_expected.setValue(2)
        assert all(w.expected_animals == 2 for w in win.engine.wells)
        win.spin_roi_animals.setValue(4)
        by_id = {w.well_id: w.expected_animals for w in win.engine.wells}
        assert by_id[sel_id] == 4
        assert all(v == 2 for k, v in by_id.items() if k != sel_id)
        cfg3 = win.make_app_config("video.mp4", str(tmp_path / "out"))
        assert {w.well_id: w.expected_animals for w in cfg3.wells} == by_id
    finally:
        win.close()
        app.processEvents()


def test_batch_thread_forwards_frame_progress(tmp_path):
    from PyQt6.QtWidgets import QApplication

    from annelitrack.cli import create_sample_video
    from annelitrack.config import AppConfig
    from annelitrack.ui.workers import BatchExportThread

    app = QApplication.instance() or QApplication([])
    video = tmp_path / "sample.mp4"
    create_sample_video(video, seconds=1.0, fps=10.0)

    cfg = AppConfig()
    cfg.export.annotated_video = False
    cfg.export.excel = False
    cfg.export.heatmaps = False
    cfg.endpoints.enabled = False

    frames, finished = [], []
    thread = BatchExportThread(cfg, [str(video)], str(tmp_path / "out"),
                               progress_interval_s=0.01)
    thread.frame_progress.connect(lambda f, t, v, n, m: frames.append((f, t, v, n, m)))
    thread.finished_batch.connect(lambda ok, msg: finished.append((ok, msg)))
    thread.run()  # synchronous in tests
    app.processEvents()

    assert frames, "Qt batch run must forward per-frame progress"
    assert any(m.startswith("Frame ") for *_, m in frames)
    assert all(v == 1 and n == 1 for _, _, v, n, _ in frames)
    assert finished and finished[0][0] is True


def _wait_for(predicate, app, timeout=20.0):
    import time

    deadline = time.time() + timeout
    while time.time() < deadline:
        app.processEvents()
        if predicate():
            return True
        time.sleep(0.02)
    app.processEvents()
    return predicate()


def test_batch_thread_cancel_stops_current_video(tmp_path):
    import time

    from PyQt6.QtWidgets import QApplication

    from annelitrack.cli import create_sample_video
    from annelitrack.config import AppConfig
    from annelitrack.ui.workers import BatchExportThread

    app = QApplication.instance() or QApplication([])
    videos = []
    for name in ("a.mp4", "b.mp4"):
        path = tmp_path / name
        create_sample_video(path, seconds=8.0, fps=20.0)
        videos.append(str(path))

    cfg = AppConfig()
    cfg.export.annotated_video = False
    cfg.export.excel = False
    cfg.export.heatmaps = False
    cfg.export.json_summary = False
    cfg.endpoints.enabled = False

    frames, finished = [], []
    thread = BatchExportThread(cfg, videos, str(tmp_path / "out"),
                               progress_interval_s=0.01)
    thread.frame_progress.connect(lambda *a: frames.append(a))
    thread.finished_batch.connect(lambda ok, msg: finished.append((ok, msg)))
    thread.start()
    try:
        assert _wait_for(lambda: bool(frames), app), "no frame progress before cancel"
        assert thread.isRunning()
        thread.cancel()
        assert _wait_for(lambda: bool(finished), app), "thread did not stop after cancel"
    finally:
        if thread.isRunning():
            thread.cancel()
            thread.wait(5000)
    assert finished and finished[0][0] is False
    assert "cancelled" in finished[0][1].lower()
    # The current (first) video was aborted mid-tracking: no completed outputs.
    assert not (tmp_path / "out" / "a" / "tracks_timeseries.csv").exists()
    assert not thread.isRunning()


def test_batch_cancel_button_removes_all_progress(tmp_path):
    from PyQt6.QtWidgets import QApplication

    from annelitrack.cli import create_sample_video
    from annelitrack.config import AppConfig
    from annelitrack.ui.main_window import AnneliTrackWindow
    from annelitrack.ui.workers import BatchExportThread

    app = QApplication.instance() or QApplication([])
    video = tmp_path / "sample.mp4"
    create_sample_video(video, seconds=8.0, fps=20.0)

    cfg = AppConfig()
    cfg.export.annotated_video = False
    cfg.export.excel = False
    cfg.export.heatmaps = False
    cfg.export.json_summary = False
    cfg.endpoints.enabled = False

    win = AnneliTrackWindow()
    thread = BatchExportThread(cfg, [str(video)], str(tmp_path / "out"),
                               progress_interval_s=0.01)
    win._export_thread = thread
    thread.progress.connect(win._on_batch_progress)
    thread.frame_progress.connect(win._on_batch_frame_progress)
    thread.finished_batch.connect(win._on_batch_done)
    win.prog_export.setVisible(True)
    win.prog_frames.setVisible(True)
    win.lbl_export_frame.setVisible(True)
    win.btn_fast_export.setText("Cancel Batch Export")
    thread.start()
    try:
        assert _wait_for(lambda: win.prog_frames.value() > 0, app), "no live progress to cancel"
        win._on_batch_clicked()  # running -> cancel branch
        assert not win.prog_export.isVisible()
        assert not win.prog_frames.isVisible()
        assert not win.lbl_export_frame.isVisible()
        assert win.btn_fast_export.text() == "Cancelling…"
        assert not win.btn_fast_export.isEnabled()
        assert _wait_for(lambda: not thread.isRunning(), app)
        app.processEvents()
        # Finished handler restores the button and keeps every indicator removed/reset.
        assert win.btn_fast_export.isEnabled()
        assert win.btn_fast_export.text().startswith("Batch Export All")
        assert not win.prog_export.isVisible() and win.prog_export.value() == 0
        assert not win.prog_frames.isVisible() and win.prog_frames.value() == 0
    finally:
        if thread.isRunning():
            thread.cancel()
            thread.wait(5000)
        win.close()
        app.processEvents()
