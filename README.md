<div align="center">

<img src="assets/logo-rounded.png" alt="AnneliTrack logo" width="360">

# AnneliTrack

[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](#installation)
[![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20Linux%20%7C%20macOS-lightgrey)](#installation)
[![GUI](https://img.shields.io/badge/GUI-PyQt6-41CD52?logo=qt&logoColor=white)](#how-to-use-annelitrack)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Download ZIP](https://img.shields.io/badge/Download-ZIP%20(bat%20installer)-059669)](https://github.com/yousaf2018/AnneliTrack/archive/refs/heads/main.zip)

</div>

**AnneliTrack** is a modular Python toolkit for tracking, quantifying locomotion and behavior, visualizing trajectories/heatmaps, and exporting structured data for **earthworms** (terrestrial/soil oligochaetes, e.g., *Lumbricus terrestris*, *Eisenia fetida*) and ***Nereis*** (marine/intertidal polychaetes).

It is built for the way annelid assays are actually run — static cameras, multi-tank/well plates, batch cohorts — with an idtracker.ai-style background/thresholding workflow you can tune live in the GUI, a spine/head–tail posture readout that centroid-only and landmark-labeling tools (SLEAP, DeepLabCut) don't produce out of the box, and **zero training/annotation** for standard arena assays. Deep-learning keypoint models remain complementary for occluded or freely interacting animals; AnneliTrack's classical engine is the fast, interpretable, CPU-only default underneath, and its endpoint-module system is where study-specific read-outs plug in.

---

## Download & Run in 60 Seconds (Windows .bat)

No programming experience needed — the `.bat` files do everything:

| Option | How |
| :--- | :--- |
| **⬇️ Easiest: Download ZIP (no Git needed)** | Click **[Download ZIP](https://github.com/yousaf2018/AnneliTrack/archive/refs/heads/main.zip)** — or on GitHub press the green **`< > Code`** button → **Download ZIP** |
| **Git clone** | `git clone https://github.com/yousaf2018/AnneliTrack.git` then `cd AnneliTrack` |
| **GitHub Desktop / `gh` CLI** | Open the repo in GitHub Desktop, or run `gh repo clone yousaf2018/AnneliTrack` |

**Windows step-by-step (double-click only):**

1. Download the ZIP (link above) and **Extract All** it (right-click → *Extract All…*) to a normal folder, e.g. `C:\Users\YourName\AnneliTrack` — do **not** run the `.bat` files from inside the ZIP itself, and keep all files in the folder together.
2. Make sure **Python 3.10 or newer** is installed ([python.org](https://www.python.org/downloads/); tick **“Add python.exe to PATH”** during Python setup). The installer looks for it automatically.
3. Double-click **`install.bat`**. A black window opens, finds Python, creates an isolated `.venv` environment inside the folder, downloads/installs everything (needs internet; first run takes a few minutes), verifies the install, and waits for a keypress — safe to re-run any time. *If Windows SmartScreen warns about a downloaded file, click **More info → Run anyway**.*
4. Double-click **`run.bat`** — the AnneliTrack GUI (PyQt6 studio) opens. That is it.

From a terminal the same thing is:

```bat
cd AnneliTrack
install.bat
run.bat
```

> **Linux/macOS:** after downloading/cloning, run `./install.sh` then `./run.sh` (double-click `run.command` on macOS). See [Installation](#installation) below for all options and troubleshooting.

---

## Video Demos: Click a Thumbnail to Watch

<div align="center">
<table>
<tr>
<td align="center" width="50%">
<a href="https://youtu.be/Sg0rZm6QWws"><img src="assets/videos/demo-annelitrack-app.png" width="480" alt="▶ Watch: Demo AnneliTrack APP"></a>
<br><b>▶ <a href="https://youtu.be/Sg0rZm6QWws">Demo AnneliTrack APP</a></b>
</td>
<td align="center" width="50%">
<a href="https://youtu.be/Y15gGBGveCQ"><img src="assets/videos/earthworm-tracking-annelitrack.png" width="480" alt="▶ Watch: Earthworm Tracking by AnneliTracker APP"></a>
<br><b>▶ <a href="https://youtu.be/Y15gGBGveCQ">Earthworm Tracking by AnneliTracker APP</a></b>
</td>
</tr>
</table>
</div>

---

## Table of Contents

- [Download & Run in 60 Seconds (Windows .bat)](#download--run-in-60-seconds-windows-bat)
- [Video Demos: Click a Thumbnail to Watch](#video-demos-click-a-thumbnail-to-watch)
- [Overview](#overview)
- [Project Structure](#project-structure)
- [Installation](#installation)
- [Configuration](#configuration)
- [How to Use AnneliTrack](#how-to-use-annelitrack)
- [Output Formats & Schema](#output-formats--schema)
- [Species & Substrate Considerations (Earthworms vs. *Nereis*)](#species--substrate-considerations-earthworms-vs-nereis)
- [Running Tests](#running-tests)
- [Troubleshooting](#troubleshooting)
- [Contributing & License](#contributing--license)

---

## Overview

Studying segmented annelids across terrestrial and marine settings introduces distinct visual and behavioral challenges:
- **Earthworms** frequently exhibit burrowing, peristaltic elongation-contraction cycles, body curling, and lower contrast against soil/substrate backgrounds.
- ***Nereis* species** often display rapid bursts, swimming/crawling transitions, parapodial movement, and water glare or suspended particles.

AnneliTrack breaks analysis into clean, inspectable stages:
1. **Ingestion & Preprocessing (`annelitrack/preprocess.py`)**: Validates video files, handles optional time-chunking, applies spatial scale calibration (`px/mm`), and supports arena cropping/masking.
2. **Detection & Segmentation (`annelitrack/detect.py`, `annelitrack/background.py`, `annelitrack/segmentation.py`)**: Two engines share one output contract — a legacy adaptive background-subtractor detector, and the **well engine**: a static background model (median/mean/max/min/custom image, idtracker.ai-style) with multi-method thresholding (`abs_diff`, `signed_diff`, `dual_range`, `adaptive_gaussian`, `otsu`), morphological blob dissection (erode/dilate/closing) and distance-transform watershed splitting of merged blobs, filtered by area bounds.
3. **Spine & Endpoints of the Body (`annelitrack/spine.py`)**: Zhang–Suen thinning + spur pruning + longest-geodesic-path extraction gives an N-point body midline per animal per frame — head/tail endpoints, body length, curvature and straightness (with contour/PCA fallbacks for coiled postures).
4. **Tracking & Identity (`annelitrack/track.py`, `annelitrack/kalman.py`)**: Legacy multi-object nearest-neighbour tracking with missing-frame persistence, or per-tank Kalman-style filtering with jump gating and EMA/weighted smoothing in the well engine.
5. **Locomotion & Behavioral Metrics (`annelitrack/metrics.py`)**: Frame-by-frame displacement, speed (`mm/s`), distance (`mm`), tortuosity, and per-track summaries.
6. **Endpoint Extraction (`annelitrack/endpoints/`)**: Pluggable post-tracking analysis modules (locomotion totals/bouts, posture/spine descriptors, wall-vs-center occupancy, activity time-course, …) — drop in a new module file to add a study endpoint without touching the pipeline. See [Adding an Endpoints Module](#adding-an-endpoints-module--extending-the-analysis).
7. **Visualization (`annelitrack/visualize.py`, `annelitrack/engine.py`)**: Annotated video overlays (boxes/IDs/trails, or spine + head/tail + tank ROIs), trajectory and heatmap figures (`.png`).
8. **Exporters (`annelitrack/export.py`)**: Multi-sheet `.xlsx` workbooks (per-arena sheets, summary, and an `Endpoints` sheet), `.csv` tables (`tracks_*.csv`, `endpoints.csv`), and `.json` run manifests.
9. **Desktop GUI (`annelitrack/ui/`, fallback `annelitrack/gui.py`)**: A professional PyQt6 studio — video playlist with live preview, click-to-draw tank ROIs (circle/rectangle or auto grid), background/threshold/spine parameter panels with instant preview, per-tank telemetry, experiment presets, and one-click batch export of whole folders. Without PyQt6 it falls back to a dependency-free Tkinter GUI; headless machines use the CLI. Launch with `run.bat`/`run.sh` or `annelitrack gui`.

---

## Project Structure

```text
AnneliTrack/
├── README.md
├── pyproject.toml
├── requirements.txt
├── LICENSE
├── .gitignore
├── .gitattributes
├── install.sh            # Linux/macOS installer (one command)
├── install.bat           # Windows installer (double-click)
├── run.sh                # Linux/macOS launcher (GUI by default)
├── run.bat               # Windows launcher (GUI by default)
├── run.command           # macOS launcher (double-clickable)
├── Logo.png              # Original app logo (GUI splash/icon source)
├── assets/               # README media (rounded logo + video thumbnails)
│   ├── logo-rounded.png
│   └── videos/
├── config/
│   └── experiment.yaml
├── annelitrack/
│   ├── __init__.py
│   ├── __main__.py
│   ├── cli.py
│   ├── gui.py            # GUI launcher: PyQt6 studio, Tk fallback
│   ├── ui/               # Professional PyQt6 studio (canvas, panels, workers)
│   │   ├── __init__.py
│   │   ├── main_window.py
│   │   ├── canvas.py     # interactive ROI drawing canvas
│   │   └── workers.py    # BG-build + batch-export threads
│   ├── engine.py         # Well engine: BG + segmentation + spine + Kalman
│   ├── background.py     # Static background models (median/mean/max/min/custom)
│   ├── segmentation.py   # Multi-method thresholding + watershed dissection
│   ├── spine.py          # Zhang-Suen thinning + geodesic spine extraction
│   ├── kalman.py         # Per-animal Kalman-style state filter
│   ├── roi.py            # Tank ROI geometry (circle/rect), grids, JSON I/O
│   ├── endpoints/        # Pluggable endpoint-extraction modules
│   │   ├── base.py       # EndpointModule base class + context
│   │   ├── registry.py   # register / discover / run modules
│   │   ├── locomotion.py
│   │   ├── posture.py
│   │   ├── occupancy.py
│   │   └── activity.py
│   ├── config.py
│   ├── preprocess.py
│   ├── detect.py
│   ├── track.py
│   ├── metrics.py
│   ├── visualize.py
│   ├── export.py
│   └── pipeline.py
├── tests/
│   ├── test_pipeline.py
│   ├── test_engine_endpoints.py
│   ├── test_gui.py
│   └── test_qt_gui.py
└── data/
    └── raw_videos/
```

---

## Installation

### Prerequisites

- **Python**: 3.10 or higher — the installers below find it for you automatically (they probe `python3.13`…`python3.10`/`python3`, the Windows `py` launcher, etc.). If Python is missing, the installer prints the exact download/package-manager command for your OS; it does not install system Python for you.
- **Operating System**: Windows, Linux, or macOS

### Option A — Easy install (recommended)

Clone or download/unzip this repository ([Download ZIP](https://github.com/yousaf2018/AnneliTrack/archive/refs/heads/main.zip) — see [Download & Run in 60 Seconds](#download--run-in-60-seconds-windows-bat)), then run **one** installer for your OS:

| OS | Install | Then launch the GUI |
| :--- | :--- | :--- |
| **Windows** | Double-click **`install.bat`** (or run it from `cmd`/PowerShell) | Double-click **`run.bat`** |
| **Linux** | `./install.sh` (if needed: `bash install.sh`) | `./run.sh` |
| **macOS** | `bash install.sh` in Terminal | Double-click **`run.command`**, or `./run.sh` |

> **macOS note**: if double-clicking an installer/launcher downloaded from the internet is blocked by Gatekeeper, right-click the file → **Open** → **Open** once. If `./install.sh` says "permission denied" (e.g. after unzipping), run `bash install.sh` instead.

What the installer does, on every OS:

1. Finds a Python ≥ 3.10 (respecting `$PYTHON` on Linux/macOS if set).
2. Creates an isolated virtual environment in `.venv/` inside this folder (a broken/incomplete `.venv` is rebuilt automatically; the scripts are safe to re-run).
3. Upgrades `pip`, installs `requirements.txt`, then installs AnneliTrack itself in editable mode (`pip install -e .`).
4. Verifies that all packages import and the CLI runs, and checks whether Tkinter is available for the GUI.

When it finishes it prints the launch commands for your OS.

### Option B — Manual install

1. **Clone or extract the repository**:
   ```bash
   git clone https://github.com/yousaf2018/AnneliTrack.git
   cd AnneliTrack
   ```

2. **Create and activate a virtual environment**:
   ```bash
   python -m venv .venv
   source .venv/bin/activate      # Windows: .venv\Scripts\activate
   ```

3. **Install dependencies and package**:
   ```bash
   pip install --upgrade pip
   pip install -r requirements.txt
   pip install -e .
   ```

### Verify Installation

```bash
annelitrack --help
python -m annelitrack --help
annelitrack gui          # PyQt6 studio (Tkinter fallback), or python -m annelitrack.gui
annelitrack endpoints    # list registered endpoint-extraction modules
pytest
```

Without activating the venv, the launchers work too: `run.bat` / `./run.sh` (GUI), `run.bat cli <args>` / `./run.sh --cli <args>` (CLI).

---

## Configuration

Copy or edit `config/experiment.yaml` before running an experiment:

```yaml
project:
  name: "anneli_experiment"
  output_dir: "outputs/run_01"

input:
  video_path: "data/raw_videos/sample_trial.mp4"
  fps: 30.0
  pixels_per_mm: 2.5
  chunk_seconds: 0          # 0 = full video; >0 = split into N-second chunks
  max_frames: 0             # 0 = all frames; >0 = cap frames for quick testing
  arenas: []                # Optional list of [x1, y1, x2, y2] crops per arena

detection:
  method: "background_subtractor"   # "background_subtractor" or "threshold"
  confidence_threshold: 0.40
  min_area_px: 80
  max_area_px: 25000
  blur_kernel: 5
  history: 300
  var_threshold: 16.0

tracking:
  max_distance_px: 60.0
  max_missing_frames: 10

export:
  excel: true
  csv: true
  json_summary: true
  annotated_video: true
  heatmaps: true
```

**Well-engine sections** (used automatically when `wells:` ROIs are defined — see `config/experiment.yaml` for the annotated template, or just work in the GUI and Save Config):

```yaml
background:            # static background=model
  enabled: true
  method: "median"     # median | mean | max | min | custom_image
  sample_count: 50
  custom_path: ""
segmentation:          # thresholding + blob dissection
  method: "abs_diff"   # abs_diff | signed_diff | dual_range | adaptive_gaussian | otsu
  threshold: 18
  watershed_split: true
  min_area_px: 25
  max_area_px: 25000
spine:
  n_points: 21
  kalman_gain: 0.65
engine:
  proc_w: 480          # 0 = auto
endpoints:
  enabled: true
  modules: []          # [] = all registered modules
wells:                 # tank ROIs in processing coordinates; defining wells
  - well_id: 1         # switches `run` to the well engine (spine + head/tail
    cx: 240            # endpoints, body length, curvature, thigmotaxis)
    cy: 180
    r: 150
    shape: circle      # circle | rect (rect also takes ry)
```

---

## How to Use AnneliTrack

### 0. Run the Desktop GUI (easiest)

| OS | Command / action |
| :--- | :--- |
| **Windows** | Double-click **`run.bat`** |
| **Linux** | `./run.sh` |
| **macOS** | Double-click **`run.command`**, or `./run.sh` |
| **Any OS** (venv activated) | `annelitrack gui` or `annelitrack-gui` or `python -m annelitrack.gui` |

The easy installers install PyQt6, so `annelitrack gui` opens the **professional studio** (`annelitrack/ui/`) — preceded by a 5-second splash screen — the project logo (`Logo.png` in the repo root; falls back to a text splash if missing) presented on a **rounded-corner card with transparent corners**, soft shadow and border, with a live progress bar inside the card — after which the window opens **maximized, full width and height**. Skip/shorten it with `ANNELITRACK_NO_SPLASH=1` or `ANNELITRACK_SPLASH_MS=1500`. On the **first run** a step-by-step **guided tour** appears: each module is highlighted with a yellow border and arrow plus an explanatory card (Back/Next, or **Skip Training** — skipping or finishing remembers your choice in QSettings, so it never auto-shows on later runs; `ANNELITRACK_NO_ONBOARDING=1` opts out entirely, `ANNELITRACK_ONBOARDING=1` forces it). The **Help & Guided Tour** button (top-left) reopens the same detailed text for every module any time and can restart the tour or re-enable/disable the automatic first-run tour. If PyQt6 is missing it falls back to a dependency-free Tkinter window (pick video/config/output, run, view the log), and on headless machines it prints the equivalent CLI commands. All side panels scroll instead of crushing when the window is resized, so the studio stays usable at any size.

**PyQt6 studio workflow** (designed to be usable in minutes, like idtracker.ai/SLEAP, without any model training):

1. **Add videos** to the playlist (left panel) — double-click one to load it; its background model builds automatically.
2. **Define tanks**: draw circle/rectangle ROIs directly on the video canvas (drag to move, corner handle to resize), or auto-generate a grid (Tank 1 = top-right, matching plate layouts). Save/Load ROIs as JSON; calibrate px/cm from a tank's known width.
3. **Tune segmentation live** (right tabs): background statistic (median/mean/max/min/custom image) + sample frames with Recompute/Load/Save-PNG; threshold method (abs/signed diff, dual range, adaptive Gaussian, Otsu), polarity, erode/dilate, watershed split, blob area bounds. The **Detected/Expected badge** and per-tank telemetry tell you instantly when segmentation is right, using the current preview frame — no batch run needed to iterate.
4. **Spine & Kalman tab**: spine points, spur pruning, Kalman gain, processing width. Overlay toggles show spine+head point, trajectory, blob mask, or naive centroid on the preview.
5. **Endpoints tab**: choose which endpoint modules run on your tracking data (see below).
6. **Batch Export All**: processes every queued video on background threads and writes per-video folders with annotated MP4, tracking CSV, trajectory + heatmap PNGs, Excel workbook and `endpoints.csv`. During a run the left panel shows **realtime frame-by-frame progress** (`Frame n/total (%)` — tanks detected / tracks tracked, plus stage messages for background building and endpoint computation) on a dedicated progress bar, so a long video never looks stuck; the Tkinter fallback GUI and the CLI print the same live progress. Pressing **Cancel Batch Export** stops the **current** video immediately (the pipeline polls the cancel flag every frame, including during background building and video writing — no need to wait for the video to finish), removes/resets all progress indicators at once, and skips the remaining videos. Experiment **presets** (Save/Load JSON) capture every parameter, ROI and calibration for reproducibility across cohorts.
7. **Annotated-video overlay (customizable)**: the **Spine & Kalman tab → "Annotated Video Overlay"** group controls everything drawn on the exported annotated video — toggles for tank ROI outlines (**off by default**, so final output is clean), spine, centroid, head/tail dots, trajectory, segmentation mask, naive-centroid link, tank + unique-animal-ID labels, and the frame HUD; a color picker for every element (spine/coiled spine, centroid, head, tail, trajectory, ROI, mask, naive, label text/background, HUD); line thicknesses, dot radii, label font scale/thickness and mask opacity; and a label template (`{tank}`, `{animal}`, `{track}`, `{frame}`, `{frame_total}`). The same settings live in YAML under `overlay:` (BGR `[B,G,R]` triples; trajectory `[0,0,0]` = per-tank palette), in GUI presets, and apply to both tracking engines. The number of animals per tank is editable **per ROI**: select a tank in the **Tank ROIs tab → "Animals in this tank (max)"** (stored as `expected_animals` on each well in YAML/presets; the canvas tag shows e.g. `T3 x2`), or set all tanks at once with **Segmentation → "Max animals / tank (all)"** (`segmentation.expected_worms_per_tank`, also the default inherited by ROIs without their own count). The per-tank cap is never exceeded — extra blobs in a tank are ignored and the primary (nearest-predicted/largest) animal is tracked.

> **Tkinter fallback note**: only used when PyQt6 is unavailable (`pip install "annelitrack[gui]"` restores the studio). On Linux the Tk fallback may additionally need `sudo apt install python3-tk`.
>
> **Headless / SSH / server?** There is no display to open a window on — use the CLI below (`run.sh --cli …` / `run.bat cli …`).

### 1. Generate a Sample Synthetic Video (Quick Demo)

If you do not yet have a test recording handy, you can generate a synthetic test video with moving annelid-like targets using the CLI helper or Python snippet:

```bash
annelitrack make-sample --output data/raw_videos/sample_worm.mp4 --seconds 5 --fps 20
```

### 2. Run via CLI

```bash
annelitrack run --config config/experiment.yaml
```

You can also override key settings directly from the command line:

```bash
annelitrack run --config config/experiment.yaml --video data/raw_videos/trial_02_nereis.mp4 --output outputs/nereis_run
```

### 3. Run via Python API

```python
from annelitrack import Pipeline, load_config

cfg = load_config("config/experiment.yaml")
pipeline = Pipeline(cfg)
result = pipeline.run()

print("Output directory:", result.output_dir)
print("Summary rows:", len(result.summary_df))
print("Endpoint rows:", len(result.endpoints_df))  # tidy endpoint table
```

### 4. Endpoints: Turning Tracks into Study Read-outs

Tracking answers *where*; **endpoints** answer *what changed in the animal*. Every run (both engines) feeds the tracking table into the registered endpoint modules (`annelitrack endpoints` lists them; `endpoints.modules` in YAML or the GUI Endpoints tab selects them) and writes `endpoints.csv` plus an `Endpoints` Excel sheet: one row per `(module, endpoint, arena, track)` with `value`, `unit`, `n_frames`.

Built-in modules:

| Module | Endpoints |
| :--- | :--- |
| `locomotion` | total distance, mean/max/p95 speed, net displacement, tortuosity, immobility fraction, movement-bout count & mean duration |
| `behavioral` | immobility/moving/rapid % in cm/s **and** body-lengths/s (measured body length preferred, configured fallback), mean speed (cm/s, BL/s), mean distance from arena centre (cm), Zone A/B occupancy by division rule, turning-angle entropy (bits), deterministic fractal dimension |
| `posture` *(well engine)* | mean body length, length CV, straightness, curvature (1/mm), coiled fraction, head–tail span |
| `occupancy` | wall time, center time, mean normalized distance from arena center (thigmotaxis) |
| `activity` | active fraction + mean speed per time bin (activity time-course) |

The `behavioral` module adapts the fish reference dialog's state logic to annelids: *freezing → immobility*, *swimming → moving*, and the side-view Top/Bottom split → a generic **Zone A/B** division (horizontal/vertical, configurable centre per arena) suited to top-view choice assays. Speeds ≥ the outlier ceiling (default 50 cm/s) are treated as tracking glitches and excluded. The fractal dimension is fully deterministic and omitted for short/degenerate tracks — it is never fabricated. With `endpoints.export_kinetics: true` (default), runs also write `endpoints_kinetics.csv` (per-frame `speed_cm_s`, `speed_bl_s`, `state`, `state_bl`).

**Calibration & standalone extraction.** The GUI **Endpoints** tab collects pixels-per-cm (or click-calibrate from a video frame: *Calibrate from Video* — two points over a known cm length), FPS override, cm/s + BL/s thresholds, fallback body length, view/division rule, global and per-tank division centres (with a live frame preview of the split line), module selection, and a **standalone extractor** that re-runs endpoints over existing tracking CSVs (AnneliTrack schema or fish-style `center_x/head_x/tail_x/frame/track_id` columns) without re-tracking, writing `endpoints_summary.csv/.xlsx`, `endpoints_long.csv` and `endpoints_kinetics.csv`. All of it maps onto the YAML `endpoints:` section (`pixels_per_cm`, `fps_override`, `immobility_threshold_cm_s`, `rapid_threshold_cm_s`, `immobility_threshold_bl_s`, `rapid_threshold_bl_s`, `body_length_cm`, `use_body_length_scaling`, `export_kinetics`, `speed_outlier_cm_s`, `view_type`, `division_rule`, `center_x_pct`, `center_y_pct`, `arena_centers`) so GUI presets, YAML and the Python API stay interchangeable.

### Adding an Endpoints Module — Extending the Analysis

Endpoint modules are deliberately decoupled from tracking: they only see the tidy tracking table (`EndpointContext`: timeseries/summary DataFrames, calibration, arena geometry, parameters), so new read-outs never touch the CV code. To add one, create `annelitrack/endpoints/my_study.py`:

```python
from .base import EndpointContext, EndpointModule, EndpointRow
from .registry import register_endpoint

@register_endpoint
class BurrowingEndpoints(EndpointModule):
    name = "burrowing"                      # unique id used in config/GUI
    description = "Fraction of frames spent coiled below substrate threshold."
    required_columns = ("is_coiled", "timestamp_s")   # skipped if absent

    def compute(self, ctx: EndpointContext) -> list[EndpointRow]:
        threshold = float(ctx.params.get("immobility_speed_mm_s", 0.05))
        rows = []
        for key, grp in ctx.groups():       # ((arena_id, track_id), frame table)
            coiled_and_still = float(((grp["is_coiled"] > 0)).mean())
            rows.append(self._row("coiled_fraction", coiled_and_still, "fraction", key, grp))
        return rows
```

Then import it once in `annelitrack/endpoints/__init__.py` (next to the built-ins) — it auto-registers, appears in `annelitrack endpoints` and the GUI Endpoints tab, and runs on every pipeline execution. Modules whose `required_columns` are missing (e.g. spine columns only exist on the well-engine path) are skipped automatically, so endpoint sets stay portable across both engines. Shared parameters come from the `endpoints:` config section via `ctx.params`.

This is the intended growth path: **new assays = new endpoint modules** (e.g. wall-following bouts, turning-angle distributions, head-oscillation frequency from spine endpoints, zone-transition matrices), while tracking, GUI and exporters stay unchanged.

---

## Output Formats & Schema

Each run writes artifacts into `project.output_dir`:

- **Excel Workbook (`annelitrack_results.xlsx`)**:
  - `Summary`: Per-track and per-arena aggregated locomotion metrics (`track_id`, `arena_id`, `frames_tracked`, `duration_s`, `total_distance_mm`, `mean_speed_mm_s`, `max_speed_mm_s`, `net_displacement_mm`, `tortuosity`).
  - `Arena_<id>` sheets: Frame-by-frame trajectory and kinematic records (`frame_idx`, `timestamp_s`, `arena_id`, `track_id`, `centroid_x_px`, `centroid_y_px`, `area_px`, `confidence`, `step_distance_mm`, `speed_mm_s`, plus spine/posture columns on the well-engine path).
  - `Endpoints`: The run's endpoint table (same content as `endpoints.csv`).
- **CSV Files**:
  - `tracks_timeseries.csv`: Full frame-by-frame tracking & kinematics table. On the well-engine path this also carries spine endpoints (`head_/tail_x/y_px`, `naive_x/y_px`), `body_length_px`, `mean_curvature`, `thigmotaxis_pct`, `straightness`, `is_coiled`, `blob_count` and per-spine-point columns (`spine_00_x_px` …).
  - `tracks_summary.csv`: Per-track summary statistics.
  - `endpoints.csv`: Tidy endpoint table from the enabled endpoint modules (one row per endpoint × arena × track) — the direct input for statistics/plotting and the easiest place to add new study read-outs.
  - `endpoints_kinetics.csv` *(when `endpoints.export_kinetics` is on)*: Per-frame behavioral kinetics — `speed_cm_s`, `speed_bl_s`, `state`/`state_bl` (immobile/moving/rapid/outlier), and the track's body length used.
- **JSON Manifest (`run_summary.json`)**: Metadata, configuration snapshot, frame count, and output file paths.
- **Visualizations**:
  - `annotated_output.mp4`: Video overlaid per the `overlay:` settings (see below) — by default spine, centroid, head/tail dots, trajectory and a `Tank N - Animal M` label per animal, **without** tank ROI outlines.
  - `trajectories_and_heatmaps.png`: Trajectory plots and 2D spatial density heatmaps per arena.

---

## Species & Substrate Considerations (Earthworms vs. *Nereis*)

| Factor | Earthworms (*Oligochaeta*) | *Nereis* (*Polychaeta*) |
| :--- | :--- | :--- |
| **Typical Environment** | Moist soil, agar, filter paper, or terrarium arenas | Seawater trays, sediment/sand arenas, intertidal setups |
| **Movement Profile** | Slower peristaltic crawling, turning, or burrowing | Faster bursts, swimming/undulation, frequent turns |
| **Visual Pitfalls** | Low contrast against dark soil; curling/folding | Water glare/reflections, turbidity, floating debris |
| **Recommended Tuning** | Tune `min_area_px` / `max_area_px` for elongated posture; moderate `max_distance_px` | Higher `fps` if available; adjust `max_distance_px` for fast bursts; mask specular glare |

---

## Running Tests

```bash
pytest -v
```

---

## Troubleshooting

- **`run.sh`/`run.bat` says AnneliTrack is not installed yet**: run `install.sh` (Linux/macOS) or double-click `install.bat` (Windows) first — it creates the `.venv/` the launchers use.
- **`./install.sh`: permission denied**: the file lost its executable bit (common after downloading a .zip). Run `bash install.sh` (Linux) / `bash install.sh` in Terminal (macOS). The installer re-marks the scripts executable.
- **No Python ≥ 3.10 found**: install Python 3.11+ from [python.org](https://www.python.org/downloads/) — on Windows tick **"Add python.exe to PATH"** (the installer also probes the `py` launcher: `py -3.12`, `py -3.11`, …). If the Microsoft Store opens when you type `python`, close it and use the python.org installer instead. On Linux/macOS the installer prints the exact `apt`/`dnf`/`pacman`/`brew` command.
- **GUI won't open / Qt or Tkinter missing**: the easy installers install PyQt6 (`pip install "annelitrack[gui]"` manually). Without PyQt6, `annelitrack gui` falls back to the Tkinter window, which on Linux may additionally need `sudo apt install python3-tk` (versioned package matching your Python, e.g. `python3.12-tk`). Headless/SSH sessions have no display — use the CLI (`./run.sh --cli run --config config/experiment.yaml`).
- **Well engine detects nothing / wrong tank**: check the GUI badge (Detected/Expected) on the preview frame first — tune threshold method/polarity and blob area bounds there, recompute the background after moving the camera, and make sure each tank ROI contains its animal. A merged blob in one tank is handled by the watershed split; two animals in one tank need one ROI each (or the grid generator).
- **No endpoints for posture**: posture/spine endpoints require the well-engine path (define `wells:` or draw ROIs in the GUI and Save Config); locomotion/activity/occupancy work on legacy tracks too. `annelitrack endpoints` lists what is registered.
- **Windows: `install.bat` window closes instantly**: double-clicking closes the window when it exits; run it from `cmd` instead (`cd` into the folder, then `install.bat`) to read the full error. Re-running is safe.
- **macOS: Gatekeeper blocks `run.command`/`install.sh`**: right-click the file → **Open** → **Open** once to trust it.
- **Broken `.venv` (e.g. copied from another machine/OS)**: delete the `.venv` folder or just re-run the installer — it detects an unusable venv and recreates it. Never copy a `.venv` between operating systems.
- **Antivirus pauses/slows Windows install**: security software sometimes locks files while `pip` unpacks wheels into `.venv`. Wait for it to finish, or temporarily exclude the project folder, then re-run `install.bat`.
- **No detections found**: Verify `video_path` exists and is readable by OpenCV; lower `confidence_threshold`; check `min_area_px` and `max_area_px` against actual specimen pixel area.
- **Fragmented tracks / ID switches**: Increase `max_missing_frames` slightly for brief occlusions or adjust `max_distance_px` to match per-frame displacement.
- **Excel export errors**: Ensure `openpyxl` is installed (`pip install openpyxl`).
- **Video codec issues on Linux/headless systems**: If `mp4v` fails to open in a specific environment, switch codec or output format as needed.

---
## Acknowledgements

This application was developed in the **[Laboratory of Professor Chung-Der Hsiao](https://cdhsiao.weebly.com/pi-cv.html)** in collaboration with **Chung Yuan Christian University, Taiwan 🇹🇼**. Special credit and sincere gratitude are extended to **Professor Hsiao**, who shared his extensive research experience in biology and multiple domains, providing invaluable guidance and supervision throughout the development of this application.

<p align="center">
  <a href="https://www.cycu.edu.tw/">
    <img src="https://raw.githubusercontent.com/yousaf2018/EthoGrid/main/images/cycu.jpg" alt="Chung Yuan Christian University Logo" width="250">
  </a>
</p>
## Contributing & License

Contributions, issues, and feature requests are welcome via GitHub Issues and Pull Requests. Released under the MIT License (see `LICENSE`).
