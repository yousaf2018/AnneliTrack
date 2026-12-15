"""Command-line interface for AnneliTrack."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import List, Optional
import cv2
import numpy as np

from annelitrack.config import load_config
from annelitrack.pipeline import Pipeline


def create_sample_video(output_path: str | Path, seconds: float = 5.0, fps: float = 20.0) -> Path:
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    w, h = 640, 480
    total_frames = max(1, int(round(seconds * fps)))
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(str(out), fourcc, fps, (w, h))

    try:
        for i in range(total_frames):
            t = i / max(1.0, fps)
            # Light substrate background so dark worm shapes stand out cleanly
            frame = np.full((h, w, 3), (225, 222, 215), dtype=np.uint8)
            cx = int(140 + 320 * (i / max(1, total_frames - 1)))
            cy = int(240 + 45 * np.sin(2.0 * np.pi * 0.6 * t))
            angle = 15.0 * np.cos(2.0 * np.pi * 0.6 * t)
            cv2.ellipse(frame, (cx, cy), (26, 7), angle, 0, 360, (45, 35, 30), -1)
            writer.write(frame)
    finally:
        writer.release()

    return out


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="annelitrack",
        description="AnneliTrack CLI for earthworm and Nereis video tracking and locomotion analysis.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_p = subparsers.add_parser("run", help="Run tracking and behavioral analysis pipeline.")
    run_p.add_argument("--config", default="config/experiment.yaml", help="Path to YAML config file.")
    run_p.add_argument("--video", default=None, help="Override input video path.")
    run_p.add_argument("--output", default=None, help="Override output directory.")

    sample_p = subparsers.add_parser("make-sample", help="Generate a synthetic sample video for testing.")
    sample_p.add_argument("--output", default="data/raw_videos/sample_worm.mp4", help="Output .mp4 path.")
    sample_p.add_argument("--seconds", type=float, default=5.0, help="Duration in seconds.")
    sample_p.add_argument("--fps", type=float, default=20.0, help="Frames per second.")

    subparsers.add_parser("gui", help="Launch the AnneliTrack desktop GUI.")

    ep_p = subparsers.add_parser("endpoints", help="List registered endpoint-extraction modules.")
    ep_p.add_argument("--list", action="store_true", help="List endpoint modules (default action).")

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "make-sample":
        out = create_sample_video(args.output, seconds=args.seconds, fps=args.fps)
        print(f"Sample video written to: {out}")
        return 0

    if args.command == "gui":
        from annelitrack.gui import main as gui_main

        return gui_main()

    if args.command == "endpoints":
        from annelitrack.endpoints import available_endpoints

        print("Registered endpoint modules (enable via 'endpoints.modules' in config):")
        for ep_name, desc in available_endpoints().items():
            print(f"  {ep_name:<14} {desc}")
        return 0

    if args.command == "run":
        cfg = load_config(args.config)
        if args.video:
            cfg.input.video_path = args.video
        if args.output:
            cfg.project.output_dir = args.output

        result = Pipeline(
            cfg,
            progress_callback=lambda _done, _total, msg: print(msg, flush=True),
        ).run()
        print(f"Completed AnneliTrack run. Outputs saved in: {result.output_dir}")
        for key, path_str in result.artifacts.items():
            print(f"  - {key}: {path_str}")
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
