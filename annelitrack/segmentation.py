"""Multi-method thresholding + morphological blob dissection.

Turns a green-channel ROI crop and its background reference into a binary
worm mask plus a float "salience" map (used to weight the on-body centroid).
Methods: ``abs_diff``, ``signed_diff``, ``dual_range``, ``adaptive_gaussian``
and ``otsu`` — mirroring the idtracker.ai-style segmentation panel.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

THRESHOLD_METHODS = ("abs_diff", "signed_diff", "dual_range", "adaptive_gaussian", "otsu")


@dataclass
class SegmentationConfig:
    method: str = "abs_diff"  # abs_diff | signed_diff | dual_range | adaptive_gaussian | otsu
    threshold: int = 18  # abs/signed diff threshold (0-255)
    contrast_mode: str = "auto"  # auto | dark | bright (for abs_diff)
    signed_polarity: str = "dark"  # dark | bright (signed/adaptive/otsu)
    intensity_min: int = 0  # dual_range lower bound
    intensity_max: int = 120  # dual_range upper bound
    adaptive_block_size: int = 31  # must be odd
    adaptive_c: int = 5
    otsu_bias: int = 0
    erode_px: int = 0  # break thin connections (opening side)
    dilate_px: int = 1  # fill gaps (closing side)
    morph_iters: int = 1  # legacy close iterations (dilate+erode pair)
    watershed_split: bool = True  # split merged blobs via distance-transform watershed
    min_area_px: int = 25
    max_area_px: int = 25000

    def __post_init__(self) -> None:
        if self.method not in THRESHOLD_METHODS:
            raise ValueError(f"threshold method must be one of {THRESHOLD_METHODS}, got {self.method!r}")
        if int(self.adaptive_block_size) % 2 == 0:
            self.adaptive_block_size = int(self.adaptive_block_size) + 1

    @classmethod
    def from_empty_dict(cls) -> "SegmentationConfig":
        return cls()


def compute_roi_mask(
    roi_green: np.ndarray,
    ref_green: np.ndarray,
    in_roi: np.ndarray,
    cfg: SegmentationConfig,
) -> tuple[np.ndarray, np.ndarray]:
    """Return (binary mask 0/1, salience float map) for one ROI crop."""
    mode = cfg.method
    if mode == "dual_range":
        lo = min(cfg.intensity_min, cfg.intensity_max)
        hi = max(cfg.intensity_min, cfg.intensity_max)
        raw = (roi_green >= lo) & (roi_green <= hi) & in_roi
        salience = np.where(raw, 255.0 - np.abs(roi_green.astype(np.float32) - 0.5 * (lo + hi)), 0.0)
    elif mode == "adaptive_gaussian":
        bs = max(5, int(cfg.adaptive_block_size))
        if bs % 2 == 0:
            bs += 1
        inv = cv2.THRESH_BINARY_INV if cfg.signed_polarity == "dark" else cv2.THRESH_BINARY
        adap = cv2.adaptiveThreshold(roi_green, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, inv, bs, float(cfg.adaptive_c))
        raw = (adap > 0) & in_roi
        salience = adap.astype(np.float32)
    elif mode == "otsu":
        inv = cv2.THRESH_BINARY_INV if cfg.signed_polarity == "dark" else cv2.THRESH_BINARY
        otsu_val, _ = cv2.threshold(roi_green, 0, 255, inv + cv2.THRESH_OTSU)
        eff = int(np.clip(otsu_val + cfg.otsu_bias, 1, 254))
        if cfg.signed_polarity == "dark":
            raw = (roi_green <= eff) & in_roi
            salience = np.maximum(0.0, float(eff) - roi_green.astype(np.float32))
        else:
            raw = (roi_green >= eff) & in_roi
            salience = np.maximum(0.0, roi_green.astype(np.float32) - float(eff))
    elif mode == "signed_diff":
        if cfg.signed_polarity == "bright":
            diff = cv2.subtract(roi_green, ref_green)
        else:
            diff = cv2.subtract(ref_green, roi_green)
        raw = (diff >= cfg.threshold) & in_roi
        salience = diff.astype(np.float32)
    else:  # abs_diff
        if cfg.contrast_mode == "dark":
            diff = cv2.subtract(ref_green, roi_green)
        elif cfg.contrast_mode == "bright":
            diff = cv2.subtract(roi_green, ref_green)
        else:
            diff = np.maximum(cv2.subtract(ref_green, roi_green), cv2.subtract(roi_green, ref_green))
        raw = (diff >= cfg.threshold) & in_roi
        salience = diff.astype(np.float32)

    mask = raw.astype(np.uint8)

    if cfg.erode_px > 0:
        ek = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * cfg.erode_px + 1, 2 * cfg.erode_px + 1))
        mask = cv2.erode(mask, ek, iterations=1)
    if cfg.dilate_px > 0:
        dk = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * cfg.dilate_px + 1, 2 * cfg.dilate_px + 1))
        mask = cv2.dilate(mask, dk, iterations=1)
    if cfg.morph_iters > 0:
        kernel_dilate = np.ones((3, 3), dtype=np.uint8)
        kernel_erode = np.array([[0, 1, 0], [1, 1, 1], [0, 1, 0]], dtype=np.uint8)
        mask = cv2.erode(cv2.dilate(mask, kernel_dilate, iterations=cfg.morph_iters),
                         kernel_erode, iterations=cfg.morph_iters)
    return mask, salience


def apply_watershed_if_merged(clean_mask: np.ndarray, area: int, cfg: SegmentationConfig) -> np.ndarray:
    """Split an abnormally large blob with a distance-transform watershed."""
    if not cfg.watershed_split or area < max(cfg.min_area_px * 2, 120):
        return clean_mask
    dist = cv2.distanceTransform(clean_mask, cv2.DIST_L2, 5)
    max_d = float(np.max(dist)) if dist.size else 0.0
    if max_d < 3.0:
        return clean_mask
    sure_fg = (dist >= 0.58 * max_d).astype(np.uint8)
    n_peaks, peaks, _, _ = cv2.connectedComponentsWithStats(sure_fg, connectivity=4)
    if n_peaks <= 2:
        return clean_mask
    kernel = np.ones((3, 3), dtype=np.uint8)
    unknown = cv2.subtract(cv2.dilate(clean_mask, kernel, iterations=1), sure_fg)
    markers = peaks.astype(np.int32) + 1
    markers[unknown > 0] = 0
    dummy = cv2.cvtColor((clean_mask * 255).astype(np.uint8), cv2.COLOR_GRAY2BGR)
    cv2.watershed(dummy, markers)
    split_mask = (markers > 1).astype(np.uint8)
    return split_mask if int(np.count_nonzero(split_mask)) >= cfg.min_area_px else clean_mask
