"""Desktop GUI for AnneliTrack (Tkinter, standard library only).

Launch with any of:
    annelitrack gui
    annelitrack-gui
    python -m annelitrack.gui
    run.bat / run.sh            (repo-root launchers)

The GUI is a thin front-end over the existing CLI pipeline: it collects the
video, output folder and the most common settings, then runs
``annelitrack.pipeline.Pipeline`` in a background thread so the window stays
responsive while a video is being processed.
"""

from __future__ import annotations

import os
import platform
import queue
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path
from typing import Optional

try:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    TK_AVAILABLE = True
except Exception:  # pragma: no cover - exercised only without tkinter
    tk = None  # type: ignore[assignment]
    TK_AVAILABLE = False


REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = "config/experiment.yaml"
_CLI_HINT = (
    "You can run AnneliTrack from the terminal instead:\n"
    "  annelitrack run --config config/experiment.yaml\n"
    "  python -m annelitrack run --config config/experiment.yaml"
)


def parse_optional_float(text: str, field_name: str) -> Optional[float]:
    """Parse an optional numeric field; blank means 'leave default/unchanged'."""
    text = (text or "").strip().replace(",", ".")
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        raise ValueError(f"{field_name} must be a number, got: {text!r}") from None


def parse_optional_int(text: str, field_name: str) -> Optional[int]:
    """Parse an optional integer field; blank means 'leave default/unchanged'."""
    text = (text or "").strip()
    if not text:
        return None
    try:
        return int(float(text)) if ("." in text or "," in text) else int(text)
    except ValueError:
        raise ValueError(f"{field_name} must be a whole number, got: {text!r}") from None


def open_folder(path: str | Path) -> None:
    """Open a folder in the OS file manager (Windows Explorer/Finder/xdg-open)."""
    folder = Path(path)
    folder.mkdir(parents=True, exist_ok=True)
    system = platform.system()
    if system == "Windows":
        os.startfile(folder)  # type: ignore[attr-defined]
    elif system == "Darwin":
        subprocess.Popen(["open", str(folder)])
    else:
        subprocess.Popen(["xdg-open", str(folder)])


class AnneliTrackGUI:
    """Main application window. Constructed only when a display is available."""

    def __init__(self, root: "tk.Tk") -> None:
        self.root = root
        self.root.title("AnneliTrack — Worm Tracking & Locomotion Analysis")
        self.root.minsize(820, 600)
        try:
            self.root.geometry("900x680")
        except tk.TclError:
            pass

        self._log_queue: "queue.Queue[tuple[str, object]]" = queue.Queue()
        self._running = False
        self._pb_indeterminate = False

        self._build_vars()
        self._build_widgets()
        self._load_defaults_from_config()
        self.root.after(100, self._drain_log_queue)

    # -- setup -------------------------------------------------------------

    def _build_vars(self) -> None:
        self.config_var = tk.StringVar(value=DEFAULT_CONFIG)
        self.video_var = tk.StringVar(value="")
        self.output_var = tk.StringVar(value="outputs/run_01")
        self.project_var = tk.StringVar(value="")
        self.fps_var = tk.StringVar(value="")
        self.pixels_var = tk.StringVar(value="")
        self.min_area_var = tk.StringVar(value="")
        self.max_area_var = tk.StringVar(value="")
        self.max_distance_var = tk.StringVar(value="")
        self.status_var = tk.StringVar(value="Ready. Choose a video and press “Run Analysis”.")

    def _build_widgets(self) -> None:
        pad = {"padx": 8, "pady": 4}
        main = ttk.Frame(self.root, padding=12)
        main.pack(fill="both", expand=True)

        # Brand header with the project logo when available (Tk PhotoImage
        # guard: older Tk builds without PNG support simply skip it).
        self._logo_image = None
        try:
            from annelitrack.ui.splash import find_logo

            logo_path = find_logo()
            if logo_path is not None:
                img = tk.PhotoImage(file=str(logo_path))
                factor = max(1, img.width() // 220)
                if factor > 1:
                    img = img.subsample(factor, factor)
                self._logo_image = img
                ttk.Label(main, image=img).pack(anchor="w", pady=(0, 4))
        except Exception:
            self._logo_image = None

        title = ttk.Label(main, text="AnneliTrack", font=("TkDefaultFont", 18, "bold"))
        title.pack(anchor="w")
        ttk.Label(
            main,
            text="Track earthworms and Nereis in video: locomotion metrics, heatmaps and Excel/CSV export.",
        ).pack(anchor="w", pady=(0, 10))

        form = ttk.LabelFrame(main, text="Experiment settings", padding=8)
        form.pack(fill="x")
        form.columnconfigure(1, weight=1)

        rows = [
            ("Config file", self.config_var, self._browse_config),
            ("Video file", self.video_var, self._browse_video),
            ("Output folder", self.output_var, self._browse_output),
        ]
        for i, (label, var, browse) in enumerate(rows):
            ttk.Label(form, text=label).grid(row=i, column=0, sticky="w", **pad)
            ttk.Entry(form, textvariable=var).grid(row=i, column=1, sticky="ew", **pad)
            ttk.Button(form, text="Browse…", command=browse).grid(row=i, column=2, **pad)

        num_frame = ttk.Frame(form)
        num_frame.grid(row=3, column=0, columnspan=3, sticky="ew", **pad)
        for col, (label, var, hint) in enumerate(
            [
                ("Project name", self.project_var, "optional"),
                ("FPS (blank = from video)", self.fps_var, ""),
                ("Pixels per mm", self.pixels_var, ""),
            ]
        ):
            cell = ttk.Frame(num_frame)
            cell.pack(side="left", expand=True, fill="x", padx=(0, 8))
            ttk.Label(cell, text=label).pack(anchor="w")
            ttk.Entry(cell, textvariable=var).pack(fill="x")

        adv = ttk.LabelFrame(main, text="Detection & tracking (optional — blank uses config file)", padding=8)
        adv.pack(fill="x", pady=(8, 0))
        for col, (label, var) in enumerate(
            [
                ("Min area (px)", self.min_area_var),
                ("Max area (px)", self.max_area_var),
                ("Max linking distance (px)", self.max_distance_var),
            ]
        ):
            cell = ttk.Frame(adv)
            cell.grid(row=0, column=col, sticky="ew", padx=(0, 8))
            ttk.Label(cell, text=label).pack(anchor="w")
            ttk.Entry(cell, textvariable=var).pack(fill="x")
        adv.columnconfigure(0, weight=1)
        adv.columnconfigure(1, weight=1)
        adv.columnconfigure(2, weight=1)

        buttons = ttk.Frame(main)
        buttons.pack(fill="x", pady=(10, 4))
        self.run_button = ttk.Button(buttons, text="▶  Run Analysis", command=self._on_run)
        self.run_button.pack(side="left")
        ttk.Button(buttons, text="Generate Sample Video", command=self._on_sample).pack(side="left", padx=6)
        ttk.Button(buttons, text="Open Output Folder", command=self._on_open_output).pack(side="left", padx=6)

        ttk.Label(main, textvariable=self.status_var).pack(anchor="w", pady=(4, 0))
        self.progress_bar = ttk.Progressbar(main, mode="determinate", maximum=100, value=0)
        self.progress_bar.pack(fill="x", pady=(2, 0))

        log_frame = ttk.LabelFrame(main, text="Log", padding=6)
        log_frame.pack(fill="both", expand=True, pady=(8, 0))
        self.log_text = tk.Text(log_frame, height=12, wrap="word", state="disabled")
        scrollbar = ttk.Scrollbar(log_frame, command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=scrollbar.set)
        self.log_text.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

    def _load_defaults_from_config(self) -> None:
        cfg_path = Path(self.config_var.get())
        if not cfg_path.is_absolute():
            cfg_path = REPO_ROOT / cfg_path
        if not cfg_path.exists():
            return
        try:
            from annelitrack.config import load_config

            cfg = load_config(cfg_path)
        except Exception:
            return
        if cfg.input.video_path:
            self.video_var.set(cfg.input.video_path)
        if cfg.project.output_dir:
            self.output_var.set(cfg.project.output_dir)
        if cfg.project.name:
            self.project_var.set(cfg.project.name)
        if cfg.input.fps:
            self.fps_var.set(str(cfg.input.fps))
        self.pixels_var.set(str(cfg.input.pixels_per_mm))
        self.min_area_var.set(str(cfg.detection.min_area_px))
        self.max_area_var.set(str(cfg.detection.max_area_px))
        self.max_distance_var.set(str(cfg.tracking.max_distance_px))

    # -- file pickers ------------------------------------------------------

    def _initial_dir(self, current: str) -> str:
        p = Path(current) if current.strip() else Path.cwd()
        return str(p.parent if p.suffix else p) if p.exists() else str(Path.cwd())

    def _browse_config(self) -> None:
        chosen = filedialog.askopenfilename(
            title="Select config file",
            initialdir=self._initial_dir(self.config_var.get()),
            filetypes=[("YAML config", "*.yaml *.yml"), ("All files", "*.*")],
        )
        if chosen:
            self.config_var.set(chosen)

    def _browse_video(self) -> None:
        chosen = filedialog.askopenfilename(
            title="Select video file",
            initialdir=self._initial_dir(self.video_var.get()),
            filetypes=[("Video files", "*.mp4 *.avi *.mov *.mkv"), ("All files", "*.*")],
        )
        if chosen:
            self.video_var.set(chosen)

    def _browse_output(self) -> None:
        chosen = filedialog.askdirectory(
            title="Select output folder",
            initialdir=self._initial_dir(self.output_var.get()),
        )
        if chosen:
            self.output_var.set(chosen)

    # -- logging / status --------------------------------------------------

    def _log(self, message: str) -> None:
        self._log_queue.put(("log", message))

    def _set_status(self, message: str) -> None:
        self._log_queue.put(("status", message))

    def _drain_log_queue(self) -> None:
        try:
            while True:
                kind, payload = self._log_queue.get_nowait()
                if kind == "status":
                    self.status_var.set(str(payload))
                elif kind == "progress":
                    frame_done, frame_total, msg = payload  # type: ignore[misc]
                    self.status_var.set(str(msg))
                    try:
                        if frame_total and int(frame_total) > 0:
                            if self._pb_indeterminate:
                                self.progress_bar.stop(); self._pb_indeterminate = False
                            self.progress_bar.configure(mode="determinate", maximum=100)
                            self.progress_bar["value"] = min(100.0, 100.0 * int(frame_done) / int(frame_total))
                        elif not self._pb_indeterminate:
                            self.progress_bar.configure(mode="indeterminate")
                            self.progress_bar.start(50)
                            self._pb_indeterminate = True
                    except Exception:
                        pass
                elif kind == "done":
                    self._running = False
                    self.run_button.configure(state="normal")
                    self.status_var.set(str(payload))
                    try:
                        self.progress_bar.stop()
                        self._pb_indeterminate = False
                        self.progress_bar.configure(mode="determinate", value=100)
                    except Exception:
                        pass
                elif kind == "set_video":
                    self.video_var.set(str(payload))
                elif kind == "popup":
                    title, text = payload  # type: ignore[misc]
                    messagebox.showinfo(title, text)
                elif kind == "popup_error":
                    messagebox.showerror("AnneliTrack", str(payload))
                else:
                    self.log_text.configure(state="normal")
                    self.log_text.insert("end", f"{payload}\n")
                    self.log_text.see("end")
                    self.log_text.configure(state="disabled")
        except queue.Empty:
            pass
        self.root.after(100, self._drain_log_queue)

    # -- actions -----------------------------------------------------------

    def _on_open_output(self) -> None:
        try:
            open_folder(self.output_var.get() or "outputs")
        except Exception as exc:
            messagebox.showerror("AnneliTrack", f"Could not open output folder:\n{exc}")

    def _collect_settings(self) -> dict:
        video = self.video_var.get().strip()
        if not video:
            raise ValueError("Please choose a video file first (or generate the sample video).")
        if not Path(video).exists():
            raise ValueError(f"Video file not found:\n{video}")
        output = self.output_var.get().strip() or "outputs/run_01"
        settings: dict = {"video_path": video, "output_dir": output}
        project = self.project_var.get().strip()
        if project:
            settings["project_name"] = project
        fps = parse_optional_float(self.fps_var.get(), "FPS")
        if fps is not None:
            if fps <= 0:
                raise ValueError("FPS must be greater than 0 (or blank to use the video FPS).")
            settings["fps"] = fps
        pixels = parse_optional_float(self.pixels_var.get(), "Pixels per mm")
        if pixels is not None:
            if pixels <= 0:
                raise ValueError("Pixels per mm must be greater than 0.")
            settings["pixels_per_mm"] = pixels
        min_area = parse_optional_int(self.min_area_var.get(), "Min area")
        if min_area is not None:
            settings["min_area_px"] = min_area
        max_area = parse_optional_int(self.max_area_var.get(), "Max area")
        if max_area is not None:
            settings["max_area_px"] = max_area
        max_dist = parse_optional_float(self.max_distance_var.get(), "Max linking distance")
        if max_dist is not None:
            settings["max_distance_px"] = max_dist
        return settings

    def _on_run(self) -> None:
        if self._running:
            return
        try:
            settings = self._collect_settings()
            config_path = self.config_var.get().strip() or DEFAULT_CONFIG
            if not Path(config_path).exists():
                raise ValueError(
                    f"Config file not found:\n{config_path}\n\n"
                    "Pick the config/experiment.yaml shipped with AnneliTrack."
                )
        except ValueError as exc:
            messagebox.showerror("AnneliTrack", str(exc))
            return

        self._running = True
        self.run_button.configure(state="disabled")
        self._pb_indeterminate = False
        try:
            self.progress_bar.stop()
            self.progress_bar.configure(mode="determinate", maximum=100, value=0)
        except Exception:
            pass
        self._set_status("Running analysis… large videos may take a while.")
        self._log(f"Starting analysis of {settings['video_path']} → {settings['output_dir']}")
        threading.Thread(target=self._run_worker, args=(config_path, settings), daemon=True).start()

    def _run_worker(self, config_path: str, settings: dict) -> None:
        try:
            from annelitrack.config import load_config
            from annelitrack.pipeline import Pipeline

            cfg = load_config(config_path)
            if "project_name" in settings:
                cfg.project.name = settings["project_name"]
            cfg.project.output_dir = settings["output_dir"]
            cfg.input.video_path = settings["video_path"]
            if "fps" in settings:
                cfg.input.fps = settings["fps"]
            if "pixels_per_mm" in settings:
                cfg.input.pixels_per_mm = settings["pixels_per_mm"]
            if "min_area_px" in settings:
                cfg.detection.min_area_px = settings["min_area_px"]
            if "max_area_px" in settings:
                cfg.detection.max_area_px = settings["max_area_px"]
            if "max_distance_px" in settings:
                cfg.tracking.max_distance_px = settings["max_distance_px"]
            cfg.validate()

            _log_state = {"last_log": 0.0}

            def _progress(frame_done, frame_total, msg):
                # Status bar + progress bar update every callback (throttled by
                # the pipeline); the log is written at most every 2 s so long
                # videos don't flood it.
                self._log_queue.put(("progress", (frame_done, frame_total, msg)))
                now = time.monotonic()
                if now - _log_state["last_log"] >= 2.0:
                    _log_state["last_log"] = now
                    self._log(str(msg))

            result = Pipeline(cfg, progress_callback=_progress, progress_interval_s=0.1).run()
            self._log(f"Done. Outputs saved in: {result.output_dir}")
            for key, value in result.artifacts.items():
                self._log(f"  - {key}: {value}")
            self._log_queue.put(("done", f"Finished. Results in: {result.output_dir}"))
            self._log_queue.put(("popup", ("AnneliTrack", f"Analysis complete.\n\nResults folder:\n{result.output_dir}")))
        except Exception:
            tb = traceback.format_exc()
            self._log("ERROR while running analysis:\n" + tb)
            self._log_queue.put(("done", "Failed — see the log below for details."))
            self._log_queue.put(("popup_error", "AnneliTrack run failed. See the log window for the error details."))

    def _on_sample(self) -> None:
        if self._running:
            return
        out = self.video_var.get().strip() or str(Path("data/raw_videos/sample_worm.mp4"))
        if not out.lower().endswith((".mp4", ".avi", ".mov")):
            out = str(Path(out).with_suffix(".mp4"))
        self.output_var.set(self.output_var.get() or "outputs/run_01")
        self._running = True
        self.run_button.configure(state="disabled")
        self._set_status("Generating sample video…")
        self._log(f"Generating sample video: {out}")
        threading.Thread(target=self._sample_worker, args=(out,), daemon=True).start()

    def _sample_worker(self, out: str) -> None:
        try:
            from annelitrack.cli import create_sample_video

            path = create_sample_video(out, seconds=5.0, fps=20.0)
            self._log_queue.put(("log", f"Sample video written to: {path}"))
            self._log_queue.put(("set_video", str(path)))
            self._log_queue.put(("done", "Sample video ready — press “Run Analysis”."))
        except Exception:
            self._log("ERROR generating sample video:\n" + traceback.format_exc())
            self._log_queue.put(("done", "Sample generation failed — see the log below."))


def main(argv: Optional[list] = None) -> int:
    """Launch the GUI: professional PyQt6 studio if available, else Tkinter.

    Returns 0 on clean exit, 1 if no GUI can be shown (CLI hint is printed).
    """
    try:
        from annelitrack.ui import QT_AVAILABLE, launch_gui

        if QT_AVAILABLE:
            return launch_gui(argv)
    except Exception:
        pass
    if not TK_AVAILABLE:
        print(
            "AnneliTrack GUI needs Tkinter, which is not available in this Python.\n"
            "On Linux install it with e.g.  sudo apt install python3-tk  "
            "(match your Python version), then try again.\n" + _CLI_HINT,
            file=sys.stderr,
        )
        return 1
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        print(
            f"Could not open a window ({exc}).\n"
            "This usually means there is no display (headless/SSH session) "
            "or Tkinter is not installed.\n" + _CLI_HINT,
            file=sys.stderr,
        )
        return 1
    AnneliTrackGUI(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
