"""Background model construction (idtracker.ai-style).

Builds a single reference background image (green channel, processing
resolution) from sampled video frames using median/mean/max/min statistics,
or loads a custom background image. Segmentation then thresholds each frame
against this background, which is far more robust than a rolling subtractor
for static-camera arena recordings.
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable, List, Optional

import cv2
import numpy as np

BACKGROUND_METHODS = ("median", "mean", "max", "min", "custom_image")


def green_channel(frame_bgr: np.ndarray) -> np.ndarray:
    if frame_bgr.ndim == 2:
        return frame_bgr
    return frame_bgr[:, :, 1]


def load_custom_background(path: str | Path, proc_w: int, proc_h: int) -> Optional[np.ndarray]:
    img = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    if img is None or img.size == 0:
        return None
    src = green_channel(img)
    resized = cv2.resize(src, (proc_w, proc_h), interpolation=cv2.INTER_AREA)
    return np.asarray(resized, dtype=np.uint8)


def build_background(
    video_path: str | Path,
    proc_w: int,
    proc_h: int,
    method: str = "median",
    sample_count: int = 50,
    custom_path: Optional[str | Path] = None,
    progress_cb: Optional[Callable[[int, int], None]] = None,
) -> Optional[np.ndarray]:
    """Sample `sample_count` frames evenly through the video and combine them.

    Returns a uint8 green-channel background of shape (proc_h, proc_w), or
    None if the video could not be read / no usable frames were sampled.
    """
    if method == "custom_image":
        if custom_path:
            bg = load_custom_background(custom_path, proc_w, proc_h)
            if bg is not None and progress_cb:
                progress_cb(1, 1)
            return bg
        method = "median"

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return None
    try:
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if total <= 0:
            return None
        use_samples = max(1, int(sample_count))
        samples: List[np.ndarray] = []
        for k in range(use_samples):
            if progress_cb:
                progress_cb(k + 1, use_samples)
            idx = max(0, min(total - 1, int(total * (k + 0.5) / use_samples)))
            cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
            ok, frame = cap.read()
            if not ok or frame is None or frame.size == 0:
                continue
            resized = cv2.resize(green_channel(frame), (proc_w, proc_h), interpolation=cv2.INTER_AREA)
            samples.append(np.asarray(resized, dtype=np.uint8).copy())
    finally:
        cap.release()

    if not samples:
        return None
    stack = np.stack(samples, axis=0)
    if method == "mean":
        bg = np.mean(stack, axis=0)
    elif method == "max":
        bg = np.max(stack, axis=0)
    elif method == "min":
        bg = np.min(stack, axis=0)
    else:  # median (default): robust to the animal covering a given pixel
        bg = np.median(stack, axis=0)
    return np.clip(bg, 0, 255).astype(np.uint8)


def save_background(bg_green: np.ndarray, path: str | Path) -> Path:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    if not cv2.imwrite(str(out), bg_green):
        raise RuntimeError(f"Could not write background image: {out}")
    return out
