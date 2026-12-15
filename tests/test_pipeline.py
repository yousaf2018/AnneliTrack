"""End-to-end tests for AnneliTrack."""

from pathlib import Path

import pytest

from annelitrack.cli import create_sample_video
from annelitrack.config import load_config
from annelitrack.pipeline import Pipeline, PipelineCancelled


def test_end_to_end_pipeline(tmp_path: Path) -> None:
    video_file = tmp_path / "sample.mp4"
    create_sample_video(video_file, seconds=2.0, fps=15.0)

    cfg_file = tmp_path / "experiment.yaml"
    out_dir = tmp_path / "out"
    cfg_file.write_text(
        f"""project:
  name: "test_run"
  output_dir: "{out_dir.as_posix()}"

input:
  video_path: "{video_file.as_posix()}"
  fps: 15.0
  pixels_per_mm: 2.0
  chunk_seconds: 0
  max_frames: 0

detection:
  method: "background_subtractor"
  confidence_threshold: 0.35
  min_area_px: 30
  max_area_px: 20000
  history: 30
  var_threshold: 12.0

tracking:
  max_distance_px: 80.0
  max_missing_frames: 5

export:
  excel: true
  csv: true
  json_summary: true
  annotated_video: false
  heatmaps: true
""",
        encoding="utf-8",
    )

    cfg = load_config(cfg_file)
    result = Pipeline(cfg).run()

    assert (out_dir / "tracks_timeseries.csv").exists()
    assert (out_dir / "tracks_summary.csv").exists()
    assert (out_dir / "annelitrack_results.xlsx").exists()
    assert (out_dir / "trajectories_and_heatmaps.png").exists()
    assert (out_dir / "run_summary.json").exists()
    assert not result.timeseries_df.empty


def test_pipeline_reports_realtime_frame_progress(tmp_path: Path) -> None:
    from annelitrack.config import AppConfig

    video_file = tmp_path / "sample.mp4"
    create_sample_video(video_file, seconds=2.0, fps=15.0)

    cfg = AppConfig()
    cfg.input.video_path = str(video_file)
    cfg.input.fps = 15.0
    cfg.project.output_dir = str(tmp_path / "out")
    cfg.export.annotated_video = False
    cfg.export.excel = False
    cfg.export.heatmaps = False
    cfg.endpoints.enabled = False

    events = []
    Pipeline(cfg, progress_callback=lambda f, t, m: events.append((f, t, m)),
             progress_interval_s=0.0).run()

    assert events, "pipeline must report progress"
    assert any("starting tracking" in m for _, _, m in events)
    frame_events = [(f, t) for f, t, m in events if m.startswith("Frame ")]
    assert frame_events, "per-frame progress missing"
    assert any("%" in m for _, _, m in events if m.startswith("Frame "))
    dones = [f for f, _, _ in events]
    assert dones == sorted(dones)  # monotonically non-decreasing
    totals = {t for _, t, _ in events if t > 0}
    assert totals and events[-1][0] >= next(iter(totals))  # finishes at 100%


def test_pipeline_progress_callback_failure_is_swallowed(tmp_path: Path) -> None:
    from annelitrack.config import AppConfig

    video_file = tmp_path / "sample.mp4"
    create_sample_video(video_file, seconds=1.0, fps=10.0)

    cfg = AppConfig()
    cfg.input.video_path = str(video_file)
    cfg.project.output_dir = str(tmp_path / "out")
    cfg.export.annotated_video = False
    cfg.export.excel = False
    cfg.export.heatmaps = False
    cfg.endpoints.enabled = False

    def boom(_f, _t, _m):
        raise RuntimeError("progress consumer exploded")

    result = Pipeline(cfg, progress_callback=boom, progress_interval_s=0.0).run()
    assert (tmp_path / "out" / "tracks_timeseries.csv").exists()
    assert result is not None


def test_pipeline_cancel_stops_current_run_midway(tmp_path: Path) -> None:
    from annelitrack.config import AppConfig

    video_file = tmp_path / "sample.mp4"
    create_sample_video(video_file, seconds=3.0, fps=15.0)

    cfg = AppConfig()
    cfg.input.video_path = str(video_file)
    cfg.project.output_dir = str(tmp_path / "out")
    cfg.export.annotated_video = False
    cfg.export.excel = False
    cfg.export.heatmaps = False
    cfg.endpoints.enabled = False

    calls = {"n": 0}

    def cancel_after_a_few_frames() -> bool:
        calls["n"] += 1
        return calls["n"] > 8

    with pytest.raises(PipelineCancelled):
        Pipeline(cfg, cancel_check=cancel_after_a_few_frames,
                 progress_interval_s=0.0).run()
    # Stopped during tracking, long before the run could finish/export.
    assert calls["n"] >= 9
    assert not (tmp_path / "out" / "tracks_timeseries.csv").exists()


def test_pipeline_cancel_during_engine_background_build(tmp_path: Path) -> None:
    import cv2
    import numpy as np

    from annelitrack.config import AppConfig
    from annelitrack.roi import WellROI

    video_file = tmp_path / "worm.mp4"
    writer = cv2.VideoWriter(str(video_file), cv2.VideoWriter_fourcc(*"mp4v"), 10, (320, 240))
    for i in range(30):
        frame = np.full((240, 320, 3), 200, np.uint8)
        cv2.ellipse(frame, (120 + i * 2, 120), (40, 9), 15, 0, 360, (40, 40, 40), -1)
        writer.write(frame)
    writer.release()

    cfg = AppConfig()
    cfg.input.video_path = str(video_file)
    cfg.project.output_dir = str(tmp_path / "out")
    cfg.wells = [WellROI(1, 160, 120, 130, "circle")]
    cfg.engine.proc_w, cfg.engine.proc_h = 320, 240
    cfg.export.annotated_video = False
    cfg.endpoints.enabled = False

    with pytest.raises(PipelineCancelled):
        Pipeline(cfg, cancel_check=lambda: True, progress_interval_s=0.0).run()
    assert not (tmp_path / "out" / "tracks_timeseries.csv").exists()
