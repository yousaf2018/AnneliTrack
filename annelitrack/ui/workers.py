"""Background-build and batch-export worker threads (Qt signals, no GUI calls)."""

from __future__ import annotations

import copy
import os
import time
from pathlib import Path
from typing import List, Optional

from PyQt6.QtCore import QThread, pyqtSignal

from annelitrack.engine import PolychaeteTrackerEngine


class BgBuildThread(QThread):
    progress = pyqtSignal(int, int)
    finished_bg = pyqtSignal(bool)

    def __init__(self, engine: PolychaeteTrackerEngine, video_path: str, method: str, sample_count: int):
        super().__init__()
        self.engine, self.video_path = engine, video_path
        self.method, self.sample_count = method, int(sample_count)

    def run(self):
        try:
            ok = self.engine.build_background_model(
                self.video_path, sample_count=self.sample_count, method=self.method,
                progress_cb=lambda c, t: self.progress.emit(c, t))
        except Exception:
            ok = False
        self.finished_bg.emit(bool(ok))


class BatchExportThread(QThread):
    """Runs the full Pipeline once per video (in a worker thread)."""

    progress = pyqtSignal(int, int, str)
    # frame_done, frame_total, video_index (1-based), video_count, message
    frame_progress = pyqtSignal(int, int, int, int, str)
    finished_batch = pyqtSignal(bool, str)

    def __init__(self, base_cfg, video_paths: List[str], output_dir: str,
                 progress_interval_s: float = 0.15):
        super().__init__()
        self.base_cfg = base_cfg
        self.video_paths = list(video_paths)
        self.output_dir = str(output_dir)
        self.progress_interval_s = float(progress_interval_s)
        self._cancelled = False

    def cancel(self):
        """Request immediate stop: the pipeline polls this every frame and
        aborts the current video (PipelineCancelled), not just the batch."""
        self._cancelled = True

    def run(self):
        from annelitrack.pipeline import Pipeline, PipelineCancelled

        n = len(self.video_paths)
        done, t0 = 0, time.perf_counter()
        errors: list[str] = []
        multi = n > 1
        for i, vpath in enumerate(self.video_paths, start=1):
            if self._cancelled:
                break
            self.progress.emit(i - 1, n, f"Processing [{i}/{n}] {os.path.basename(vpath)}…")
            cfg = copy.deepcopy(self.base_cfg)
            cfg.input.video_path = vpath
            stem = Path(vpath).stem
            cfg.project.output_dir = str(Path(self.output_dir) / stem) if multi else self.output_dir
            try:
                def _fwd(frame_done, frame_total, msg, _i=i, _n=n):
                    self.frame_progress.emit(frame_done, frame_total, _i, _n, msg)

                Pipeline(cfg, progress_callback=_fwd,
                         progress_interval_s=self.progress_interval_s,
                         cancel_check=lambda: self._cancelled).run()
                done += 1
            except PipelineCancelled:
                break  # stop the current video immediately; no further videos
            except Exception as exc:  # keep going with the remaining videos
                errors.append(f"{os.path.basename(vpath)}: {exc}")
        elapsed = max(1e-4, time.perf_counter() - t0)
        if self._cancelled:
            self.finished_batch.emit(False, f"Batch cancelled after {done}/{n} video(s) → {self.output_dir}")
        elif errors:
            self.finished_batch.emit(False, f"Completed {done}/{n} video(s) with {len(errors)} error(s): " +
                                             "; ".join(errors[:3]))
        else:
            self.finished_batch.emit(True, f"Completed {done}/{n} video(s) in {elapsed:.1f}s → {self.output_dir}")


class EndpointsExtractionThread(QThread):
    """Runs standalone endpoint extraction over tracking CSV(s) off the GUI thread."""

    progress = pyqtSignal(str)
    finished_ep = pyqtSignal(bool, str, str)  # ok, message, output_dir

    def __init__(self, csv_paths, output_dir: str, params: dict):
        super().__init__()
        self.csv_paths = [str(p) for p in csv_paths]
        self.output_dir = str(output_dir)
        self.params = dict(params or {})

    def run(self):
        from annelitrack.endpoints.runner import run_endpoints_extraction

        try:
            result = run_endpoints_extraction(
                self.csv_paths, self.output_dir, self.params,
                progress_cb=lambda m: self.progress.emit(m))
            self.finished_ep.emit(
                True,
                f"Endpoints extracted for {len(self.csv_paths)} file(s) → {self.output_dir} "
                f"(summary: {Path(result['summary_csv']).name})",
                self.output_dir)
        except Exception as exc:
            self.finished_ep.emit(False, f"Endpoints extraction failed: {exc}", self.output_dir)
