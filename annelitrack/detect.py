"""Specimen detection and centroid extraction for earthworms and Nereis."""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional
import cv2
import numpy as np

from annelitrack.config import DetectionConfig


@dataclass
class Detection:
    arena_id: int
    centroid_x_px: float
    centroid_y_px: float
    bbox: List[int]  # [x1, y1, x2, y2] in full-frame pixel coordinates
    area_px: float
    confidence: float


class SpecimenDetector:
    """Detects segmented worm/annelid specimens within a frame or arena crop."""

    def __init__(self, cfg: DetectionConfig) -> None:
        self.cfg = cfg
        self._bg_subtractor = cv2.createBackgroundSubtractorMOG2(
            history=cfg.history,
            varThreshold=cfg.var_threshold,
            detectShadows=False,
        )

    def detect_in_region(
        self,
        region_bgr: np.ndarray,
        arena_id: int = 1,
        offset_x: int = 0,
        offset_y: int = 0,
    ) -> List[Detection]:
        if region_bgr.size == 0:
            return []

        gray = cv2.cvtColor(region_bgr, cv2.COLOR_BGR2GRAY)
        k = int(self.cfg.blur_kernel)
        if k >= 3 and k % 2 == 1:
            gray = cv2.GaussianBlur(gray, (k, k), 0)

        if self.cfg.method == "threshold":
            _, mask = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
        else:
            mask = self._bg_subtractor.apply(gray)

        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel, iterations=1)
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel, iterations=2)

        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        detections: List[Detection] = []

        for cnt in contours:
            area = float(cv2.contourArea(cnt))
            if area < self.cfg.min_area_px or area > self.cfg.max_area_px:
                continue

            x, y, w, h = cv2.boundingRect(cnt)
            moments = cv2.moments(cnt)
            if moments["m00"] > 0:
                cx = float(moments["m10"] / moments["m00"]) + offset_x
                cy = float(moments["m01"] / moments["m00"]) + offset_y
            else:
                cx = float(x + w / 2.0) + offset_x
                cy = float(y + h / 2.0) + offset_y

            # Heuristic confidence normalized around expected area scale
            scale_mid = np.sqrt(self.cfg.min_area_px * self.cfg.max_area_px)
            raw_conf = min(0.99, max(0.35, 0.5 + 0.45 * np.tanh((area - self.cfg.min_area_px) / max(1.0, scale_mid))))
            confidence = round(float(raw_conf), 3)

            if confidence < self.cfg.confidence_threshold:
                continue

            detections.append(
                Detection(
                    arena_id=arena_id,
                    centroid_x_px=round(cx, 2),
                    centroid_y_px=round(cy, 2),
                    bbox=[int(x + offset_x), int(y + offset_y), int(x + w + offset_x), int(y + h + offset_y)],
                    area_px=round(area, 2),
                    confidence=confidence,
                )
            )

        return detections
