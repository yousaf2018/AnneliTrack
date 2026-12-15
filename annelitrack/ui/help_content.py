"""Detailed help text for every part of the AnneliTrack studio.

Each topic feeds both the first-run guided tour (highlight + arrow +
coach card) and the re-openable Help browser, so the wording stays
consistent between them. ``target_attr`` is the ``AnneliTrackWindow``
attribute the tour arrow points at (``None`` = centered card with no
highlight); ``tab_text`` is the right-panel tab the tour activates;
``side`` is the preferred coach-card position around the target.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional


@dataclass(frozen=True)
class HelpTopic:
    id: str
    title: str
    body: str
    target_attr: Optional[str] = None
    tab_text: Optional[str] = None
    side: str = "below"  # below | above | left | right | center


TOPICS: List[HelpTopic] = [
    HelpTopic(
        id="welcome",
        title="Welcome to AnneliTrack",
        side="center",
        body=(
            "Welcome! This short guided tour walks you through every part of the studio once, "
            "with an arrow pointing at each control while it is explained.\n\n"
            "• You can press Skip Training at any time — the tour will not appear again on the next run.\n"
            "• You can reopen this guide any time later with the Help & Guided Tour button at the top-left.\n"
            "• Use Back / Next to move through the steps at your own pace.\n\n"
            "In one sentence, the workflow is: add a video, draw tank ROIs on it, calibrate the scale, "
            "tune segmentation and spine settings, then Batch Export to get the annotated video, tracking "
            "CSV/Excel workbooks and behavioral endpoints. Let’s start with the video list."
        ),
    ),
    HelpTopic(
        id="videos",
        title="1 · Videos playlist (left panel)",
        target_attr="video_list",
        side="right",
        body=(
            "Everything starts here. Press + Add Videos and choose one or more video files "
            "(mp4/avi/mov/mkv). They appear in the Raw Videos Batch Queue.\n\n"
            "• Double-click a video to load it into the center preview. Loading a video prepares the "
            "processing size and is required before drawing tank ROIs or building a background model.\n"
            "• Batch Export (lower-left) processes every video in this list, each into its own subfolder "
            "named after the video when there is more than one.\n"
            "• Clear empties the queue (it does not delete files from disk).\n"
            "• If the preview looks wrong after switching videos, press Play once — the frame is reprocessed "
            "with the current settings.\n\n"
            "Tip: keep all videos of one experiment at the same resolution and frame rate. The scale "
            "calibration and ROI coordinates assume they match."
        ),
    ),
    HelpTopic(
        id="canvas",
        title="2 · Preview canvas & playback (center)",
        target_attr="canvas",
        side="below",
        body=(
            "This is the live tracking preview. The video is resized to the Processing Width "
            "(Spine & Kalman tab, default 480 px) for speed, and every tank ROI is tracked in real time "
            "as you scrub or play.\n\n"
            "• Play/Pause and the slider scrub through the video; the frame counter shows position/total.\n"
            "• Draw modes (above the canvas): use Draw Circle or Draw Rect, then drag on the preview to create "
            "a tank ROI. In Edit mode (default) drag a tank to move it, drag its handle to resize, and click "
            "a tank to select it — the Tank ROIs tab then edits that tank.\n"
            "• Trails show each animal’s recent path; the colored midline is the spine, the green dot is the "
            "head, and the amber dot is the centroid used for speed measurements.\n"
            "• A tank tag such as T3 (or T3 x2) sits at the tank’s top-left. x2 means that tank’s max-animal "
            "cap is 2 (see the Tank ROIs step).\n\n"
            "The preview is only a preview — final annotated-video appearance is controlled separately in the "
            "Spine & Kalman tab (Annotated Video Overlay), because exported videos are usually kept clean."
        ),
    ),
    HelpTopic(
        id="preview_overlays",
        title="3 · Preview overlay toggles",
        target_attr="chk_spine",
        side="above",
        body=(
            "These checkboxes control only the live preview above — they help you debug tracking while you work:\n\n"
            "• Spine — show/hide the body midline.\n"
            "• Centroid — show/hide the measurement point (speeds and endpoints are computed from it).\n"
            "• Trajectory — show/hide the recent path trail per tank.\n"
            "• Blob Mask — show the segmentation mask. If the mask covers noise or misses the animal, fix the "
            "Segmentation tab settings; this is your main tuning view.\n"
            "• Naive Centroid — draws the raw blob centroid vs the Kalman-filtered centroid, useful when trails jitter.\n"
            "• Tank ROIs — show/hide the tank outlines in the preview. Editing handles still appear in draw modes.\n"
            "• Clear Trails — erases trajectory history without changing any settings.\n\n"
            "Remember: hiding something here does not remove it from the exported annotated video. Export "
            "appearance is configured in the Spine & Kalman tab’s Annotated Video Overlay group."
        ),
    ),
    HelpTopic(
        id="batch_export",
        title="4 · Batch Export — the Run button",
        target_attr="btn_fast_export",
        side="above",
        body=(
            "Batch Export All is the main run action: it processes every video in the playlist through the full "
            "pipeline and writes per-video results (annotated_output.mp4, tracks CSVs, Excel workbook, "
            "trajectory/heatmap PNG, endpoints.csv and kinetics).\n\n"
            "• While it runs, the frame progress bar and the label above it show realtime progress — "
            "Frame n/total (%), tanks detected, and the current stage (background model, tracking, endpoints). "
            "A long video is working, not stuck, as long as the frame counter keeps advancing.\n"
            "• Pressing the button again while running cancels the batch after the current video.\n"
            "• Frame it needs: at least one video in the queue and at least one tank ROI. If either is missing "
            "you will get a message instead of a silent failure.\n\n"
            "Before a long batch, do a quick sanity check: play a few seconds, confirm each tank shows a spine "
            "in the preview, and only then export."
        ),
    ),
    HelpTopic(
        id="presets",
        title="5 · Experiment presets (Save / Load Config)",
        target_attr="btn_save_preset",
        side="right",
        body=(
            "A preset is one JSON file capturing your whole experiment setup, so a cohort run is reproducible "
            "and you never have to re-tune by hand:\n\n"
            "• Save Config stores segmentation, spine/Kalman, background settings, all tank ROIs with their "
            "per-tank animal caps, scale calibrations, endpoint modules and thresholds, the annotated-video "
            "overlay appearance, and the processing width.\n"
            "• Load Config restores everything and reapplies the background model if its image file still exists.\n"
            "• Name the experiment at the top first; the name is only a label inside the preset.\n\n"
            "Workflow advice: tune on one representative video, Save Config, load it for the rest of the cohort, "
            "and keep presets with your raw data. Loading a preset from an older AnneliTrack version is safe — "
            "missing settings fall back to defaults."
        ),
    ),
    HelpTopic(
        id="seg_bg",
        title="6 · Segmentation — background model",
        target_attr="btn_rebuild_bg",
        tab_text="Segmentation",
        side="left",
        body=(
            "Background subtraction is what separates animals from the arena floor. AnneliTrack builds one static "
            "background image per video and compares every frame against it.\n\n"
            "• Enable Background Subtraction — most arena videos should keep this ON. If your arena lighting "
            "changes constantly, turning it off falls back to a blurred-frame reference (less stable).\n"
            "• BG Statistic — median (default, robust), mean, max, min, or custom_image (your own empty-arena photo).\n"
            "• Sample Frames — how many frames are sampled to build the model. More frames = better model, slower build.\n"
            "• Recompute BG — (re)builds the model for the currently loaded video; watch the progress, then check "
            "the Blob Mask preview.\n"
            "• Load BG Img / Save BG PNG — reuse a background across videos shot in the same arena and lighting.\n\n"
            "Good model = empty arena looks empty in Blob Mask view. If the whole tank lights up as foreground, "
            "rebuild the background with this exact video; do not carry a background between different setups."
        ),
    ),
    HelpTopic(
        id="seg_threshold",
        title="7 · Segmentation — thresholding & blob filters",
        target_attr="combo_thresh",
        tab_text="Segmentation",
        side="left",
        body=(
            "After background subtraction, thresholding decides which pixels count as animal:\n\n"
            "• Threshold Method — abs_diff (default) compares absolute difference to the background; signed_diff "
            "requires darker-than-background (good for dark worms on bright floors); dual_range accepts pixels "
            "darker OR brighter than a range; adaptive_gaussian and otsu adapt to uneven lighting.\n"
            "• Diff Threshold / Range Min–Max / Adaptive Block / Otsu Bias — sensitivity knobs for the chosen method. "
            "Raise sensitivity when animals are missed; lower it when floor texture becomes false blobs.\n"
            "• Abs-Diff Contrast and Polarity — which direction of intensity change counts as animal.\n"
            "• Erode / Dilate / Morph Close Iters — clean small specks (erode/dilate in px) and close gaps in bodies.\n"
            "• Watershed Split — splits abnormally large merged blobs (two animals touching) before spine extraction.\n"
            "• Min/Max Blob Area — blobs outside this pixel range (at processing resolution) are ignored.\n"
            "• Max animals / tank (all) — bulk cap applied to every tank; refine per tank in the Tank ROIs tab.\n\n"
            "Tune with Blob Mask preview ON: you want each animal as one clean filled blob and nothing else."
        ),
    ),
    HelpTopic(
        id="spine_kalman",
        title="8 · Spine & Kalman parameters",
        target_attr="spin_spine_pts",
        tab_text="Spine & Kalman",
        side="left",
        body=(
            "Once a blob is found, AnneliTrack thins it to a skeleton (Zhang–Suen), prunes short spurs, and keeps "
            "the longest path as the spine — head, tail, body length, curvature and straightness all come from it.\n\n"
            "• Spine Points (N) — points resampled along the spine (default 21). More points = smoother curves "
            "and richer spine_N_x/y columns, slightly slower.\n"
            "• Spur Prune Max (px) — skeleton branches shorter than this are removed before path finding. Raise it "
            "if body width creates side spurs; lower it if real bends get cut.\n"
            "• Kalman Gain — how strongly the centroid follows new detections vs its prediction. Higher = snappier "
            "but jitterier; lower = smoother but laggier on fast turns. 0.65 is a good default.\n"
            "• Processing Width (px) — frames are resized to this width before tracking. 480 is the recommended "
            "default; lower is faster for preview, higher preserves thin animals but costs speed and changes "
            "pixel-based settings (areas are in processing pixels).\n\n"
            "If head/tail flips orientation between frames, the tracker already penalizes flips; a stubborn case "
            "usually means the blob mask is merging with reflections — fix segmentation first."
        ),
    ),
    HelpTopic(
        id="overlay_export",
        title="9 · Annotated-video overlay (export appearance)",
        target_attr="btn_ov_reset",
        tab_text="Spine & Kalman",
        side="left",
        body=(
            "This group controls everything drawn on the exported annotated_output.mp4 — independently of the "
            "preview toggles, so final videos stay clean and publication-ready:\n\n"
            "• Toggles — tank ROI outlines (OFF by default: no ROI view on final output), spine, centroid, "
            "head/tail dots, trajectory, segmentation mask, naive-centroid link, tank + animal ID labels, "
            "and the frame-number HUD.\n"
            "• Label template — text written per animal, e.g. Tank {tank} - Animal {animal}. Placeholders: "
            "{tank} tank number, {animal} unique animal ID, {track}, {frame}, {frame_total}.\n"
            "• Colors — a picker for every element: spine (and a separate coiled-spine color), centroid, head, "
            "tail, trajectory (black = automatic per-tank palette), ROI/bbox, mask, naive link, label text and "
            "background, HUD text. Colors are stored as BGR triples.\n"
            "• Thicknesses, dot radii, label font scale/thickness, mask opacity — fine-tune legibility at your "
            "export resolution.\n"
            "• Reset Overlay to Defaults — restores the factory appearance above.\n\n"
            "Tip: for figures, usually keep spine + centroid + labels ON and ROI outlines OFF."
        ),
    ),
    HelpTopic(
        id="tank_rois",
        title="10 · Tank ROIs & animals per tank",
        target_attr="spin_roi_animals",
        tab_text="Tank ROIs",
        side="left",
        body=(
            "Tank ROIs define the arenas the engine tracks (one primary animal per tank, Kalman-tracked).\n\n"
            "• Grid Generator — Rows × Columns creates a numbered grid automatically. Numbering starts at the "
            "top-right (Tank 1) and proceeds right-to-left, matching multi-well plates. Shape circle/rect.\n"
            "• Selected Tank ROI Geometry — click a tank on the canvas to select it, then edit its shape, center "
            "and radius/half-width/half-height numerically here.\n"
            "• Animals in this tank (max) — THE per-ROI animal cap, editable for each tank separately. Blobs "
            "beyond this count inside that tank are ignored (nearest-predicted/largest is tracked), so the cap "
            "is never exceeded. The canvas tag shows e.g. T3 x2 when the cap is above 1.\n"
            "• Save ROIs / Load ROIs / Delete ROI — persist just the tank geometry (including per-tank caps) "
            "to a small JSON file, separate from full presets.\n\n"
            "Segmentation tab’s Max animals / tank (all) bulk-sets every tank at once; the per-tank spin here "
            "then overrides individual tanks."
        ),
    ),
    HelpTopic(
        id="scale_calibration",
        title="11 · Scale calibration (pixels per cm)",
        target_attr="btn_calc_scale",
        tab_text="Tank ROIs",
        side="left",
        body=(
            "Speeds, distances and body lengths are meaningless in pixels — calibration converts them to cm:\n\n"
            "• Pick the Reference Tank, choose a feature whose real size you know in cm (tank diameter is easiest), "
            "press Calculate px/cm from Tank ROI, then click two opposite points on that feature in the preview.\n"
            "• Enter Known Width/Diam (cm) and the result shows px/cm for that tank.\n"
            "• Apply to all tanks — copies the same scale to every tank (correct when all tanks are identical "
            "and share optics); uncheck to calibrate each tank with its own value.\n"
            "• Tanks without calibration still track in pixels; their cm outputs are simply not calibrated — "
            "the telemetry and exports show px units for them.\n\n"
            "The Endpoints tab has a second, independent calibration (pixels per cm in original video pixels) "
            "used for standalone CSV extraction — it does not overwrite this processing-scale calibration."
        ),
    ),
    HelpTopic(
        id="endpoints",
        title="12 · Endpoints — turning tracks into read-outs",
        target_attr="spin_ep_px_per_cm",
        tab_text="Endpoints",
        side="left",
        body=(
            "After tracking, endpoint modules summarize behavior per tank/track into endpoints.csv and an "
            "Endpoints Excel sheet (one row per endpoint × arena × track):\n\n"
            "• locomotion — distance, speeds (mm/s), displacement, tortuosity, immobility fraction, movement bouts.\n"
            "• behavioral — immobile/moving/rapid percentages in cm/s and body-lengths/s, mean distance from "
            "center, Zone A/B occupancy, turning entropy, fractal dimension; thresholds are set in this tab.\n"
            "• posture (well engine) — body length, straightness, curvature, coiled fraction, head–tail span.\n"
            "• occupancy — wall vs center time and normalized distance from center (thigmotaxis).\n"
            "• activity — mean speed in time bins (activity time-course).\n\n"
            "• Pixels per cm (0 = auto) derives from the px/mm scale; or click-calibrate from a video frame, "
            "two points over a known cm length. FPS override 0 = use each video’s own fps.\n"
            "• Kinetics export writes per-frame speed/state CSV for plotting individual animals over time.\n\n"
            "New study read-outs = new module files in annelitrack/endpoints/ (see README); they appear here automatically."
        ),
    ),
    HelpTopic(
        id="endpoints_extraction",
        title="13 · Standalone extraction from tracking CSVs",
        target_attr="btn_ep_run_csv",
        tab_text="Endpoints",
        side="left",
        body=(
            "You do not have to re-track to re-analyze. This section recomputes endpoints from existing "
            "tracking CSV files:\n\n"
            "• Choose an output folder, then Extract Endpoints from Tracking CSV(s) and pick one or more CSVs.\n"
            "• Both AnneliTrack’s own tracks_timeseries.csv format and fish-style columns "
            "(center_x/center_y/head_x/head_y/tail_x/tail_y/frame/track_id) are accepted and normalized automatically.\n"
            "• The calibration (px/cm), FPS, thresholds, body-length scaling, view/division rule and center "
            "percentages from the sections above are applied exactly as for a normal run.\n"
            "• The zone-division preview in this tab shows the Zone A/B split line over the current frame so "
            "you can verify centers before extracting.\n"
            "• Outputs: endpoints_summary.csv/.xlsx (one row per track), endpoints_long.csv (tidy long format), "
            "and endpoints_kinetics.csv when kinetics export is on. Progress and errors appear in the console below.\n\n"
            "Useful for re-thresholding old experiments or analyzing tracks produced by other software."
        ),
    ),
    HelpTopic(
        id="telemetry",
        title="14 · Telemetry — live detection readout",
        target_attr="txt_telemetry",
        tab_text="Telemetry",
        side="left",
        body=(
            "Telemetry narrates what the tracker sees right now, per tank, while you play or scrub:\n\n"
            "• NO SIGNAL — no valid blob in that tank on this frame. Check ROI placement, background model and "
            "thresholds (Blob Mask preview in the center panel).\n"
            "• Tags — COILED when the spine is folded, WALL when the animal hugs the tank edge (high thigmotaxis), "
            "otherwise OK. b:N tells how many candidate blobs were inside the tank (capped by the tank’s animal max).\n"
            "• Mid:(x,y) — current centroid; Len — body length; Spd — smoothed centroid speed. Values show cm units "
            "when that tank is calibrated, otherwise raw processing pixels.\n"
            "• The badge above the text counts tanks with detection vs expected (tanks × per-tank cap): green when "
            "all expected animals are found, amber/red when some/all are missing — a fast health check before exporting.\n\n"
            "If telemetry looks right for a few seconds of playback, Batch Export will very likely succeed."
        ),
    ),
    HelpTopic(
        id="finish",
        title="You’re ready — first experiment checklist",
        side="center",
        body=(
            "That is the full studio. A reliable first run looks like this:\n\n"
            "1) Add Videos → double-click your video.\n"
            "2) Draw or generate tank ROIs; set each tank’s Animals (max).\n"
            "3) Recompute BG, then tune Segmentation until Blob Mask shows clean animals.\n"
            "4) Calibrate px/cm per tank and sanity-check speeds in Telemetry.\n"
            "5) Choose endpoint modules and thresholds in the Endpoints tab.\n"
            "6) Set the annotated-video overlay (ROI outlines OFF for clean output).\n"
            "7) Save Config preset, then Batch Export All and watch the frame progress bar.\n\n"
            "Press Finish to close the tour — it will not auto-show again. Reopen it anytime with the "
            "Help & Guided Tour button (top-left), where every module is also listed as detailed searchable text. "
            "Happy tracking!"
        ),
    ),
]

TOPIC_BY_ID: Dict[str, HelpTopic] = {t.id: t for t in TOPICS}
