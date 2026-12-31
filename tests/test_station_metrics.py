"""Offline unit tests for scripts/station_metrics.py."""
# Offline unit tests for calendar-day gap counting, repeat masking, Layer 3 bounds, and streaks.
from __future__ import annotations

from pathlib import Path

import pytest
import station_metrics

REPO_ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = REPO_ROOT / "scripts" / "pipeline_config.json"


def _make_qc_row(
    d: str,
    *,
    tmax: str = "10.0",
    tmin: str = "4.0",
    tmid: str = "7.0",
    precip: str = "0.0",
    is_trace: str = "False",
    is_repeat: str = "False",
    qc_flag: str = "ok",
) -> dict[str, str]:
    return {
        "date": d,
        "temp_max_c": tmax,
        "temp_min_c": tmin,
        "temp_midrange_c": tmid,
        "precip_mm": precip,
        "is_trace": is_trace,
        "is_repeat": is_repeat,
        "method_era": "era_3_xls_mixed_bool_num",
        "qc_flag": qc_flag,
    }


def test_station_metrics_self_check() -> None:
    cfg = station_metrics.load_config(CONFIG_PATH)
    station_metrics.run_self_check(cfg)


def test_monthly_summary_calendar_day_gaps_and_duplicates() -> None:
    cfg = station_metrics.load_config(CONFIG_PATH)
    # April has 30 days. Missing days 1-2 (2 consec) and days 10-12 (3 consec); total 5 missing.
    # Old end-padding lumped all 5 together -> max_consecutive=5 (failing <=4);
    # Calendar-day indexing must see max_consecutive=3 (passing <=4).
    rows = [
        _make_qc_row(f"2024-04-{day:02d}")
        for day in range(1, 31)
        if day not in {1, 2, 10, 11, 12}
    ]
    monthly = station_metrics.compute_monthly_summary(rows, cfg)
    assert len(monthly) == 1
    assert monthly[0]["missing_temp_days"] == 5
    assert monthly[0]["max_consecutive_missing_temp"] == 3
    assert monthly[0]["passes_temp_gate"] == "True"

    dup_rows = [_make_qc_row("2024-04-01"), _make_qc_row("2024-04-01")]
    with pytest.raises(ValueError, match="Duplicate date"):
        station_metrics.compute_monthly_summary(dup_rows, cfg)


def test_layer1_repeat_masking_layer3_single_sided_clamp_and_trace_streaks() -> None:
    cfg = station_metrics.load_config(CONFIG_PATH)
    # Repeat row with blank temp_max_c and populated temp_min_c must still be masked
    repeat_row = _make_qc_row(
        "2024-05-01", tmax="", tmin="8.0", tmid="", is_repeat="True", qc_flag="repeat_entry"
    )
    l1 = station_metrics.load_layer1_observed([repeat_row])
    assert l1[0]["temp_max_c"] is None
    assert l1[0]["temp_min_c"] is None
    assert l1[0]["temp_midrange_c"] is None

    # Single-sided observed temp_min=15.0 with imputed temp_max=10.0 -> clamp temp_max=15.0,
    # keeping observed temp_min=15.0 untouched
    rows = [
        _make_qc_row("2024-05-01", tmax="12.0", tmin="8.0", tmid="10.0"),
        _make_qc_row("2024-05-02", tmax="", tmin="15.0", tmid="", qc_flag="missing"),
    ]
    om_map = {
        "2024-05-01": {"temp_max_c": 12.0, "temp_min_c": 8.0, "precip_mm": 0.0},
        "2024-05-02": {"temp_max_c": 10.0, "temp_min_c": 4.0, "precip_mm": 0.0},
    }
    filled = station_metrics.build_layer3_filled(rows, om_map, cfg)
    assert filled[1]["temp_min_c"] == "15.0"
    assert filled[1]["temp_max_c"] == "15.0"
    assert "tmax_clamped_to_observed_tmin" in filled[1]["fill_method"]

    # Trace treated as dry under default 1.0 mm wet threshold, gap when threshold < 0.1 mm
    streak_rows = [
        {"date": "2024-05-01", "precip_mm": 0.0, "is_trace": False},
        {"date": "2024-05-02", "precip_mm": None, "is_trace": True},
        {"date": "2024-05-03", "precip_mm": 0.0, "is_trace": False},
    ]
    s_default = station_metrics.compute_streaks(streak_rows, wet_threshold_mm=1.0)
    assert len(s_default) == 1
    assert s_default[0]["kind"] == "dry" and s_default[0]["length_days"] == 3
    s_strict = station_metrics.compute_streaks(streak_rows, wet_threshold_mm=0.05)
    assert len(s_strict) == 2 and all(s["is_censored"] for s in s_strict)


def test_to_float_and_finite_guards_reject_bool_and_non_finite() -> None:
    assert station_metrics.to_float(True) is None
    assert station_metrics.to_float(False) is None
    assert station_metrics.to_float(float("inf")) is None
    assert station_metrics.to_float(float("-inf")) is None
    assert station_metrics.to_float("inf") is None
    assert station_metrics.to_float("nan") is None
    assert station_metrics.to_float(3.5) == 3.5

    streak_rows = [
        {"date": "2024-06-01", "precip_mm": 0.0, "is_trace": False},
        {"date": "2024-06-02", "precip_mm": float("nan"), "is_trace": False},
        {"date": "2024-06-03", "precip_mm": 0.0, "is_trace": False},
    ]
    streaks = station_metrics.compute_streaks(streak_rows, wet_threshold_mm=1.0)
    assert len(streaks) == 2 and all(s["is_censored"] for s in streaks)
