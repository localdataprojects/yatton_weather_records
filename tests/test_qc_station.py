"""Offline unit tests for scripts/qc_station.py."""
# Offline unit tests covering QC range checks, gap handling, report formatting, and atomic writes.
from __future__ import annotations

from collections import Counter
from pathlib import Path
from unittest.mock import patch

import pytest
import qc_station

REPO_ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = REPO_ROOT / "scripts" / "pipeline_config.json"


def _make_tidy_row(
    cols: list[str],
    date_str: str,
    *,
    tmax: str = "",
    tmin: str = "",
    precip: str = "",
    is_trace: str = "False",
    is_repeat: str = "False",
    era: str = "era_3_xls_mixed_bool_num",
    ps: str = "ok",
) -> dict[str, str]:
    row = {c: "" for c in cols}
    row.update(
        {
            "date": date_str,
            "temp_max_c": tmax,
            "temp_min_c": tmin,
            "precip_mm": precip,
            "is_trace": is_trace,
            "is_repeat": is_repeat,
            "raw_valid_flag": "1",
            "orig_temp_unit": "C",
            "orig_precip_unit": "mm",
            "method_era": era,
            "parse_status": ps,
        }
    )
    return row


def test_qc_self_check() -> None:
    cfg = qc_station.load_config(CONFIG_PATH)
    qc_station.run_self_check(cfg)


def test_write_homogenisation_report_handles_none_bias_and_empty(tmp_path: Path) -> None:
    cfg = qc_station.load_config(CONFIG_PATH)
    cols = cfg["open_meteo_schema_columns"] + cfg["audit_columns"]

    empty_rep = tmp_path / "empty.md"
    qc_station.write_homogenisation_report(
        qc_rows=[],
        om_map={},
        flag_counts=Counter(),
        review_count=0,
        config=cfg,
        report_path=empty_rep,
        profile_path=tmp_path / "missing_profile.csv",
    )
    assert "(empty)" in empty_rep.read_text(encoding="utf-8")

    # 2-day run -> pair_stats returns n=2, bias=None
    rows = [
        _make_tidy_row(cols, "2026-01-01", tmax="10.0", tmin="4.0", precip="1.0"),
        _make_tidy_row(cols, "2026-01-02", tmax="11.0", tmin="5.0", precip="0.0"),
    ]
    om_map = {
        "2026-01-01": {"temp_max_c": 9.5, "temp_min_c": 3.5, "precip_mm": 0.5},
        "2026-01-02": {"temp_max_c": 10.5, "temp_min_c": 4.5, "precip_mm": 0.0},
    }
    qcr, rev, counts = qc_station.evaluate_qc(rows, om_map, cfg)
    two_day_rep = tmp_path / "two_day.md"
    qc_station.write_homogenisation_report(
        qc_rows=qcr,
        om_map=om_map,
        flag_counts=counts,
        review_count=len(rev),
        config=cfg,
        report_path=two_day_rep,
        profile_path=tmp_path / "missing_profile.csv",
    )
    text = two_day_rep.read_text(encoding="utf-8")
    assert "| 2026 | 2 | - | - | - |" in text


def test_evaluate_qc_range_single_sided_prev_reset_and_gap(tmp_path: Path) -> None:
    cfg = qc_station.load_config(CONFIG_PATH)
    cols = cfg["open_meteo_schema_columns"] + cfg["audit_columns"]
    rows = [
        # Single-sided t_max below physical min + extreme vs OM
        _make_tidy_row(cols, "2025-02-01", tmax="-30.0", tmin="", precip="0.0"),
        # Swapped temp resets prev_valid_temp so next day isn't flagged as a jump
        _make_tidy_row(cols, "2025-02-02", tmax="5.0", tmin="15.0", precip="0.0"),
        _make_tidy_row(cols, "2025-02-03", tmax="22.0", tmin="10.0", precip="0.0"),
        # Unconsecutively dated jump (missing 2025-02-04) with heavy post-gap rain
        _make_tidy_row(cols, "2025-02-05", tmax="11.0", tmin="5.0", precip="20.0"),
    ]
    om_map = {
        "2025-02-01": {"temp_max_c": 8.0, "temp_min_c": 3.0, "precip_mm": 0.0},
        "2025-02-03": {"temp_max_c": 20.0, "temp_min_c": 10.0, "precip_mm": 0.0},
        "2025-02-05": {"temp_max_c": 11.0, "temp_min_c": 5.0, "precip_mm": 1.0},
    }
    qcr, _rev, _counts = qc_station.evaluate_qc(rows, om_map, cfg)
    assert "unit_anomaly" in qcr[0]["qc_flag"]
    assert "extreme_vs_reanalysis" in qcr[0]["qc_flag"]
    assert "temp_swapped" in qcr[1]["qc_flag"]
    assert "typo_suspect" not in qcr[2]["qc_flag"]
    assert "accumulated_precip_suspect" in qcr[3]["qc_flag"]

    out_txt = tmp_path / "r.md"
    with patch("qc_station.os.replace", side_effect=OSError("fail")):
        with pytest.raises(OSError):
            qc_station.atomic_write_text(out_txt, "hello")
    assert not (tmp_path / "r.md.part").exists()


def test_to_float_rejects_non_finite_and_blank_vf0_is_not_sentinel() -> None:
    assert qc_station.to_float("inf") is None
    assert qc_station.to_float("-inf") is None
    assert qc_station.to_float("nan") is None
    assert qc_station.to_float("12.5") == 12.5

    cfg = qc_station.load_config(CONFIG_PATH)
    cols = cfg["open_meteo_schema_columns"] + cfg["audit_columns"]
    blank_vf0 = _make_tidy_row(cols, "2025-02-01", tmax="", tmin="", precip="0.0")
    blank_vf0["raw_valid_flag"] = "0"
    blank_vf0["raw_temp_max"] = ""
    blank_vf0["raw_temp_min"] = ""
    zero_vf0 = _make_tidy_row(cols, "2025-02-02", tmax="", tmin="", precip="0.0")
    zero_vf0["raw_valid_flag"] = "0"
    zero_vf0["raw_temp_max"] = "0"
    zero_vf0["raw_temp_min"] = "0"
    qcr, _rev, _counts = qc_station.evaluate_qc([blank_vf0, zero_vf0], {}, cfg)
    assert "sentinel_missing_temp" not in qcr[0]["qc_flag"]
    assert "missing" in qcr[0]["qc_flag"]
    assert "sentinel_missing_temp" in qcr[1]["qc_flag"]
