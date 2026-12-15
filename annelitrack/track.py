"""Multi-object centroid tracker with missing-frame persistence."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Tuple
import numpy as np

from annelitrack.config import TrackingConfig
from annelitrack.detect import Detection


@dataclass
class TrackedPoint:
    frame_idx: int
    timestamp_s: float
    chunk_idx: int
    arena_id: int
    track_id: int
    centroid_x_px: float
    centroid_y_px: float
    bbox: List[int]
    area_px: float
    confidence: float


@dataclass
class _ActiveTrack:
    track_id: int
    arena_id: int
    x: float
    y: float
    missed_frames: int = 0
    history: List[Tuple[float, float]] = field(default_factory=list)


class CentroidTracker:
    """Greedy minimum-distance matcher with track persistence across brief gaps."""

    def __init__(self, cfg: TrackingConfig) -> None:
        self.cfg = cfg
        self._next_track_id = 1
        self._tracks: Dict[int, _ActiveTrack] = {}

    def update(
        self,
        detections: List[Detection],
        frame_idx: int,
        timestamp_s: float,
        chunk_idx: int,
    ) -> List[TrackedPoint]:
        records: List[TrackedPoint] = []
        used_detection_indices = set()

        # Match existing active tracks to closest unmatched detection in same arena
        track_ids = list(self._tracks.keys())
        for tid in track_ids:
            track = self._tracks[tid]
            best_idx = -1
            best_dist = self.cfg.max_distance_px

            for idx, det in enumerate(detections):
                if idx in used_detection_indices:
                    continue
                if det.arena_id != track.arena_id:
                    continue
                dist = float(np.hypot(det.centroid_x_px - track.x, det.centroid_y_px - track.y))
                if dist <= best_dist:
                    best_dist = dist
                    best_idx = idx

            if best_idx >= 0:
                det = detections[best_idx]
                used_detection_indices.add(best_idx)
                track.x = det.centroid_x_px
                track.y = det.centroid_y_px
                track.missed_frames = 0
                track.history.append((det.centroid_x_px, det.centroid_y_px))
                records.append(
                    TrackedPoint(
                        frame_idx=frame_idx,
                        timestamp_s=round(timestamp_s, 4),
                        chunk_idx=chunk_idx,
                        arena_id=det.arena_id,
                        track_id=tid,
                        centroid_x_px=det.centroid_x_px,
                        centroid_y_px=det.centroid_y_px,
                        bbox=det.bbox,
                        area_px=det.area_px,
                        confidence=det.confidence,
                    )
                )
            else:
                track.missed_frames += 1
                if track.missed_frames > self.cfg.max_missing_frames:
                    del self._tracks[tid]

        # Register new tracks for unmatched detections
        for idx, det in enumerate(detections):
            if idx in used_detection_indices:
                continue
            tid = self._next_track_id
            self._next_track_id += 1
            self._tracks[tid] = _ActiveTrack(
                track_id=tid,
                arena_id=det.arena_id,
                x=det.centroid_x_px,
                y=det.centroid_y_px,
                missed_frames=0,
                history=[(det.centroid_x_px, det.centroid_y_px)],
            )
            records.append(
                TrackedPoint(
                    frame_idx=frame_idx,
                    timestamp_s=round(timestamp_s, 4),
                    chunk_idx=chunk_idx,
                    arena_id=det.arena_id,
                    track_id=tid,
                    centroid_x_px=det.centroid_x_px,
                    centroid_y_px=det.centroid_y_px,
                    bbox=det.bbox,
                    area_px=det.area_px,
                    confidence=det.confidence,
                )
            )

        return records

    def get_trails(self, max_points: int = 25) -> Dict[int, List[Tuple[float, float]]]:
        return {
            tid: track.history[-max_points:]
            for tid, track in self._tracks.items()
        }
