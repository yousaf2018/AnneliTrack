"""Behavioral endpoints, calibration, kinetics and the standalone CSV runner."""

import numpy as np
import pandas as pd
import pytest

from annelitrack.config import load_config, save_config
from annelitrack.endpoints import (
    ArenaConfig,
    EndpointContext,
    calculate_pixel_cm_ratio,
    compute_endpoints,
    run_endpoints_extraction,
)
from annelitrack.endpoints.behavioral import (
    compute_behavioral_kinetics,
    fractal_dimension,
    turning_entropy_bits,
)

PARAMS = {
    "pixels_per_cm": 10.0,
    "immobility_threshold_cm_s": 0.1,
    "rapid_threshold_cm_s": 3.0,
    "immobility_threshold_bl_s": 0.05,
    "rapid_threshold_bl_s": 1.0,
    "body_length_cm": 3.0,
    "use_body_length_scaling": True,
}


def _df(x, y, body_px=None):
    n = len(x)
    data = {
        "frame_idx": range(n), "timestamp_s": np.arange(n) / 10.0,
        "arena_id": 1, "track_id": 1,
        "centroid_x_px": np.asarray(x, dtype=float),
        "centroid_y_px": np.asarray(y, dtype=float),
    }
    if body_px is not None:
        data["body_length_px"] = float(body_px)
    return pd.DataFrame(data)


def _behavioral(df, arenas=None, params=None):
    ctx = EndpointContext(
        timeseries_df=df, summary_df=pd.DataFrame(), pixels_per_mm=1.0, fps=10.0,
        arenas=arenas or {1: {"cx": 100.0, "cy": 100.0, "r": 90.0, "shape": "circle"}},
        params={**PARAMS, **(params or {})},
    )
    ep = compute_endpoints(ctx, enabled=["behavioral"])
    return {r.endpoint: r for r in ep.itertuples()}


def test_pixel_cm_ratio_two_points():
    # 3-4-5 triangle: 50 px apart over 2 cm -> 25 px/cm
    assert calculate_pixel_cm_ratio([(0, 0), (30, 40)], 2.0) == pytest.approx(25.0)
    assert calculate_pixel_cm_ratio([(10, 10), (20, 10)], 0.5) == pytest.approx(20.0)


@pytest.mark.parametrize("pts,known", [
    ([(0, 0)], 1.0),
    ([(0, 0), (1, 1), (2, 2)], 1.0),
    ([(5, 5), (5, 5)], 1.0),          # identical points
    ([(0, 0), (10, 0)], 0.0),         # non-positive known length
])
def test_pixel_cm_ratio_rejects_bad_input(pts, known):
    with pytest.raises(ValueError):
        calculate_pixel_cm_ratio(pts, known)


def test_arena_config_center():
    a = ArenaConfig(arena_id=1, x=100, y=50, w=200, h=100, cx_pct=25.0, cy_pct=75.0)
    assert a.center_x == pytest.approx(150.0)
    assert a.center_y == pytest.approx(125.0)


def test_behavioral_state_percentages_and_bl():
    # 30 still frames, then 1 px/frame at 10 fps with 10 px/cm = 1 cm/s (moving).
    x = [100.0] * 30 + [100.0 + float(i) for i in range(1, 31)]
    rows = _behavioral(_df(x, [100.0] * len(x), body_px=30.0))
    assert 45 < rows["immobility_pct"].value < 55
    assert 45 < rows["moving_pct"].value < 55
    assert rows["rapid_movement_pct"].value == pytest.approx(0.0)
    assert rows["mean_speed_cm_s"].value == pytest.approx(0.5, abs=0.1)
    # measured body length 30 px / 10 px/cm = 3 cm -> BL moving states present
    assert rows["mean_body_length_cm"].value == pytest.approx(3.0)
    assert rows["mean_speed_bl_s"].value == pytest.approx(
        rows["mean_speed_cm_s"].value / 3.0, rel=0.05)
    assert rows["moving_bl_pct"].value + rows["immobility_bl_pct"].value == pytest.approx(100.0)


def test_behavioral_bl_fallback_to_config_body_length():
    x = 100.0 + np.arange(20, dtype=float)  # 1 cm/s everywhere
    rows = _behavioral(_df(x, np.full(20, 100.0)))  # no measured body_length_px
    assert "mean_body_length_cm" not in rows  # only emitted when measured
    assert rows["mean_speed_bl_s"].details.startswith("body_length_source=config")
    assert rows["mean_speed_bl_s"].value == pytest.approx(1.0 / 3.0)


def test_behavioral_speed_outlier_excluded():
    x = 100.0 + np.arange(40, dtype=float)
    x[20] += 100000.0  # one-frame tracking glitch: >= 50 cm/s step
    rows = _behavioral(_df(x, np.full(40, 100.0)))
    assert rows["mean_speed_cm_s"].value == pytest.approx(1.0, abs=0.2)
    assert rows["rapid_movement_pct"].value == pytest.approx(0.0)
    kin = compute_behavioral_kinetics(_df(x, np.full(40, 100.0)), 10.0, 10.0, PARAMS)
    assert (kin["state"] == "outlier").sum() >= 1


def test_behavioral_zone_rules():
    # y oscillates above/below centre 100; x constant at centre 100.
    y = np.where(np.arange(40) % 2 == 0, 90.0, 110.0)
    x = np.full(40, 100.0)
    horiz = _behavioral(_df(x, y))
    assert horiz["zone_a_pct"].value == pytest.approx(50.0)
    assert horiz["zone_b_pct"].value == pytest.approx(50.0)
    vert_params = {"division_rule": "Vertical Split (X < Center is Zone A)"}
    vert = _behavioral(_df(x, y), params=vert_params)
    assert vert["zone_a_pct"].value == pytest.approx(0.0)  # x == centre, not left of it


def test_turning_entropy_deterministic():
    straight = turning_entropy_bits(np.arange(20.0), np.full(20, 5.0))
    assert straight == pytest.approx(0.0)
    # Mixed turns (0deg and 90deg) -> entropy strictly between 0 and 1 bit.
    steps = [(2, 0), (2, 0), (0, 2), (2, 0), (2, 0), (0, 2)] * 4
    xs, ys = [0.0], [0.0]
    for dx, dy in steps:
        xs.append(xs[-1] + dx); ys.append(ys[-1] + dy)
    ent1 = turning_entropy_bits(np.array(xs), np.array(ys))
    ent2 = turning_entropy_bits(np.array(xs), np.array(ys))
    assert ent1 == ent2 and 0.0 < ent1 <= 1.0
    assert turning_entropy_bits(np.array([0.0, 1.0]), np.array([0.0, 0.0])) is None


def test_fractal_dimension_omitted_when_short_and_deterministic_when_long():
    assert fractal_dimension(np.arange(10.0), np.zeros(10)) is None
    t = np.arange(300)
    x = 100 + 5 * np.sin(t / 7.0) + t * 0.3
    y = 100 + 5 * np.cos(t / 11.0)
    f1 = fractal_dimension(x, y)
    f2 = fractal_dimension(x, y)
    assert f1 is not None and f1 == f2  # never random/fabricated
    assert 0 < f1[0]


def test_kinetics_columns_and_states():
    df = _df(100.0 + np.arange(30), np.full(30, 100.0), body_px=30.0)
    kin = compute_behavioral_kinetics(df, 10.0, 10.0, PARAMS)
    assert list(kin.columns) == ["arena_id", "track_id", "frame_idx", "timestamp_s",
                                 "centroid_x_px", "centroid_y_px", "speed_cm_s",
                                 "speed_bl_s", "state", "state_bl", "body_length_cm"]
    assert kin["state"].iloc[1:].eq("moving").all()
    assert kin["speed_cm_s"].iloc[1] == pytest.approx(1.0)
    assert kin["speed_bl_s"].iloc[1] == pytest.approx(1.0 / 3.0)


def test_runner_fish_style_csv(tmp_path):
    pytest.importorskip("openpyxl")
    n = 40
    t = np.arange(n)
    fish = pd.DataFrame({
        "frame": t, "track_id": 7,
        "center_x": 100.0 + t, "center_y": np.full(n, 100.0),
        "head_x": 115.0 + t, "head_y": 100.0,
        "tail_x": 85.0 + t, "tail_y": 100.0,
    })
    csv_path = tmp_path / "fish_tracks.csv"
    fish.to_csv(csv_path, index=False)
    out = tmp_path / "ep_out"
    result = run_endpoints_extraction(
        [csv_path], out,
        {**PARAMS, "fps": 10.0,
         "arena_rects": {1: {"x": 10, "y": 10, "w": 300, "h": 180}}},
    )
    assert (out / "endpoints_summary.csv").is_file()
    assert (out / "endpoints_long.csv").is_file()
    assert (out / "endpoints_summary.xlsx").is_file()
    assert (out / "endpoints_kinetics.csv").is_file()
    summary = result["summary_df"]
    assert len(summary) == 1
    assert summary.iloc[0]["track_id"] == 7
    assert summary.iloc[0]["mean_speed_cm_s"] == pytest.approx(1.0, abs=0.1)
    assert summary.iloc[0]["moving_pct"] == pytest.approx(100.0)


def test_endpoints_config_roundtrip_new_fields(tmp_path):
    cfg_path = tmp_path / "exp.yaml"
    cfg_path.write_text(
        "project:\n  name: t\n  output_dir: out\n"
        "input:\n  video_path: v.mp4\n"
        "endpoints:\n  pixels_per_cm: 18.74\n"
        "  immobility_threshold_cm_s: 0.1\n"
        "  rapid_threshold_cm_s: 3.0\n"
        "  division_rule: \"Vertical Split (X < Center is Zone A)\"\n"
        "  arena_centers:\n"
        "    \"2\": [25.0, 75.0]\n"
    )
    cfg = load_config(cfg_path)
    assert cfg.endpoints.pixels_per_cm == pytest.approx(18.74)
    assert cfg.endpoints.arena_centers["2"] == [25.0, 75.0]
    out = tmp_path / "saved.yaml"
    save_config(cfg, out)
    cfg2 = load_config(out)
    assert cfg2.endpoints.division_rule == cfg.endpoints.division_rule
    assert cfg2.endpoints.body_length_cm == pytest.approx(3.0)
