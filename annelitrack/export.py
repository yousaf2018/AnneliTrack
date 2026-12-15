"""Export results to Excel (.xlsx), CSV, and JSON."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Optional
import pandas as pd


def export_csv_tables(
    timeseries_df: pd.DataFrame,
    summary_df: pd.DataFrame,
    output_dir: Path,
) -> Dict[str, str]:
    output_dir.mkdir(parents=True, exist_ok=True)
    ts_path = output_dir / "tracks_timeseries.csv"
    sum_path = output_dir / "tracks_summary.csv"
    timeseries_df.to_csv(ts_path, index=False)
    summary_df.to_csv(sum_path, index=False)
    return {
        "timeseries_csv": str(ts_path),
        "summary_csv": str(sum_path),
    }


def export_endpoints(endpoints_df: pd.DataFrame, output_dir: Path) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / "endpoints.csv"
    endpoints_df.to_csv(path, index=False)
    return path


def export_excel_workbook(
    timeseries_df: pd.DataFrame,
    summary_df: pd.DataFrame,
    output_dir: Path,
    filename: str = "annelitrack_results.xlsx",
    endpoints_df: Optional[pd.DataFrame] = None,
) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    xlsx_path = output_dir / filename

    with pd.ExcelWriter(xlsx_path, engine="openpyxl") as writer:
        summary_to_write = summary_df if not summary_df.empty else pd.DataFrame([{"status": "no_tracks"}])
        summary_to_write.to_excel(writer, sheet_name="Summary", index=False)

        if timeseries_df.empty:
            pd.DataFrame(columns=["frame_idx", "timestamp_s", "arena_id", "track_id"]).to_excel(
                writer, sheet_name="Arena_1", index=False
            )
        else:
            for arena_id, arena_grp in timeseries_df.groupby("arena_id"):
                sheet_name = f"Arena_{arena_id}"[:31]
                arena_grp.to_excel(writer, sheet_name=sheet_name, index=False)

        if endpoints_df is not None:
            ep = endpoints_df if not endpoints_df.empty else pd.DataFrame([{"status": "no_endpoints"}])
            ep.to_excel(writer, sheet_name="Endpoints", index=False)

    return xlsx_path


def export_json_summary(payload: Dict[str, Any], output_dir: Path) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / "run_summary.json"
    with json_path.open("w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)
    return json_path
