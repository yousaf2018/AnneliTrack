"""Video metadata reading, arena cropping, and chunk frame iteration."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterator, List, Optional, Tuple
import cv2
import numpy as np


@dataclass
class VideoMetadata:
    path: Path
    width: int
    height: int
    fps: float
    frame_count: int


@dataclass
class FrameRecord:
    frame_idx: int
    timestamp_s: float
    chunk_idx: int
    image: np.ndarray


def get_video_metadata(video_path: str | Path, override_fps: Optional[float] = None) -> VideoMetadata:
    path = Path(video_path)
    if not path.exists():
        raise FileNotFoundError(f"Video file not found: {path}")

    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise RuntimeError(f"Unable to open video file: {path}")

    try:
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        raw_fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    finally:
        cap.release()

    fps = float(override_fps) if (override_fps and override_fps > 0) else (raw_fps if raw_fps > 0 else 25.0)
    return VideoMetadata(
        path=path,
        width=width,
        height=height,
        fps=fps,
        frame_count=frame_count,
    )


def crop_arena(frame: np.ndarray, bbox: List[int]) -> Tuple[np.ndarray, int, int]:
    """Crop frame to [x1, y1, x2, y2], returning cropped image and top-left offset."""
    h, w = frame.shape[:2]
    x1, y1, x2, y2 = bbox
    x1_c = max(0, min(w - 1, int(x1)))
    y1_c = max(0, min(h - 1, int(y1)))
    x2_c = max(x1_c + 1, min(w, int(x2)))
    y2_c = max(y1_c + 1, min(h, int(y2)))
    return frame[y1_c:y2_c, x1_c:x2_c], x1_c, y1_c


def iter_video_frames(
    video_path: str | Path,
    fps: float,
    chunk_seconds: float = 0.0,
    max_frames: int = 0,
) -> Iterator[FrameRecord]:
    path = Path(video_path)
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise RuntimeError(f"Unable to open video file: {path}")

    frames_per_chunk = int(round(chunk_seconds * fps)) if (chunk_seconds and chunk_seconds > 0) else 0
    frame_idx = 0

    try:
        while True:
            if max_frames > 0 and frame_idx >= max_frames:
                break
            ok, frame = cap.read()
            if not ok or frame is None:
                break
            chunk_idx = (frame_idx // frames_per_chunk) if frames_per_chunk > 0 else 0
            timestamp_s = frame_idx / fps
            yield FrameRecord(
                frame_idx=frame_idx,
                timestamp_s=timestamp_s,
                chunk_idx=chunk_idx,
                image=frame,
            )
            frame_idx += 1
    finally:
        cap.release()
