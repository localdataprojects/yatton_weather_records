"""Offline unit tests for scripts/homogenise_station.py."""
# Offline pytest suite verifying homogenisation model recovery, sign conventions, and hygiene.
from __future__ import annotations

import json
import math
from pathlib import Path

import homogenise_station as hs
import numpy as np
import pandas as pd
import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = REPO_ROOT / "scripts" / "pipeline_config.json"


def _make_synthetic_merged(n_days: int = 2400, seed: int = 11) -> tuple[pd.DataFrame, pd.Timestamp]:
    rng = np.random.default_rng(seed)
    dates = pd.date_range("2001-01-01", periods=n_days, freq="D")
    t0 = pd.Timestamp("2005-01-01")
    om_tmin = 7.0 + 5.0 * np.sin(2.0 * math.pi * dates.dayofyear.to_numpy() / 365.25)
    om_tmax = om_tmin + rng.uniform(3.0, 12.0, size=n_days)
    cloud = rng.uniform(0.0, 100.0, size=n_days)
    wind = rng.uniform(1.0, 30.0, size=n_days)
    wdir = rng.uniform(0.0, 360.0, size=n_days)
    rh = rng.uniform(45.0, 98.0, size=n_days)
    df = pd.DataFrame(
        {
            "date": dates.strftime("%Y-%m-%d"),
            "temp_min_c_om": om_tmin,
            "temp_max_c_om": om_tmax,
            "temp_min_c_local": om_tmin,
            "temp_max_c_local": om_tmax,
            "temp_midrange_c": (om_tmin + om_tmax) / 2.0,
            "cloud_cover_mean_pct": cloud,
            "wind_mean_kmh": wind,
            "wind_dir_dominant_deg": wdir,
            "rel_humidity_mean_pct": rh,
            "surface_pressure_mean_hpa": 1013.0,
            "is_repeat": False,
            "qc_flag": "ok",
            "qc_note": "",
        }
    )
    return df, t0


def test_locked_config_section_present() -> None:
    cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    hcfg = cfg["homogenisation_2004_shift"]
    assert hcfg["reference_mode"] == "local_open_meteo_era5_pre2017"
    assert hcfg["model"] == "M3b_harm1_cov_ridge"
    assert hcfg["breakpoint_date"] == "2005-01-01"
    assert hcfg["early_era_end_date"] == "1983-12-09"
    assert hcfg["apply_start_date"] == "1983-12-10"
    assert hcfg["anchor_direction"] == "post_break"
    assert hcfg["kernel_weighting"] == "full_equal"
    assert hcfg["variance_weighting"] == "equal_era_weights"
    assert hcfg["tmax_adjustment"] == "none"
    assert len(hcfg["coefficients"]) == 18


def test_radiative_cooling_ridge_recovery() -> None:
    df, t0 = _make_synthetic_merged(n_days=2600, seed=5)
    rng = np.random.default_rng(6)
    post = (pd.to_datetime(df["date"]) >= t0).astype(float)
    cloud_z = (df["cloud_cover_mean_pct"] - df["cloud_cover_mean_pct"].mean()) / df[
        "cloud_cover_mean_pct"
    ].std(ddof=1)
    wind_z = (df["wind_mean_kmh"] - df["wind_mean_kmh"].mean()) / df["wind_mean_kmh"].std(ddof=1)
    true_delta = -1.7 + 0.5 * cloud_z + 0.4 * wind_z
    df["D_tmin"] = 1.0 + post * true_delta + rng.normal(0.0, 0.35, size=len(df))
    df["temp_min_c_local"] = df["temp_min_c_om"] + df["D_tmin"]

    res = hs.fit_m3b_ridge(
        df,
        t0_str="2005-01-01",
        fit_start="2001-01-01",
        fit_end="2007-12-31",
        val_start="2006-06-01",
        val_end="2007-12-31",
        ridge_alpha=10.0,
    )
    assert abs(res["beta_post_c"] - (-1.7)) < 0.08
    assert abs(res["coefficients"]["post_cloud_cover_mean_pct"] - 0.5) < 0.08
    assert abs(res["coefficients"]["post_wind_mean_kmh"] - 0.4) < 0.08
    assert res["beta_post_ci95"][0] <= -1.7 <= res["beta_post_ci95"][1]


def test_hac_se_exceeds_naive_under_ar1() -> None:
    n = 1400
    rng = np.random.default_rng(13)
    eps = np.zeros(n)
    for i in range(1, n):
        eps[i] = 0.75 * eps[i - 1] + rng.normal(0.0, 1.0)
    X = np.column_stack([np.ones(n), (np.arange(n) >= n // 2).astype(float)])
    beta, _, resid = hs.fit_wls_ridge(X, -1.7 * X[:, 1] + eps, ridge_alpha=0.0)
    cov_hac, lag = hs.newey_west_cov(X, resid, ridge_alpha=0.0)
    rho1, n_eff = hs.lag1_autocorr_and_neff(resid)
    s2 = float(np.sum(resid * resid) / (n - 2))
    se_naive = math.sqrt(s2 * float(np.linalg.inv(X.T @ X)[1, 1]))
    se_hac = math.sqrt(float(cov_hac[1, 1]))
    assert lag > 0
    assert rho1 > 0.6
    assert n_eff < n * 0.35
    assert se_hac > se_naive * 1.5
    assert abs(float(beta[1]) - (-1.7)) < 0.6


def test_apply_homogenisation_preserves_early_era_nans_and_raw_columns() -> None:
    dates = pd.Series(["1982-05-01", "1995-05-01", "1995-05-02", "1995-05-03", "2010-05-01"])
    df = pd.DataFrame(
        {
            "date": dates,
            "temp_min_c_om": [5.0, 10.0, 10.0, 10.0, 8.0],
            "temp_max_c_om": [15.0, 20.0, 20.0, 20.0, 18.0],
            "temp_min_c_local": [4.5, 11.7, np.nan, 12.0, 7.3],
            "temp_max_c_local": [14.5, 21.0, np.nan, 22.0, 18.5],
            "temp_midrange_c": [9.5, 16.35, np.nan, 17.0, 12.9],
            "cloud_cover_mean_pct": [50.0] * 5,
            "wind_mean_kmh": [10.0] * 5,
            "wind_dir_dominant_deg": [180.0] * 5,
            "rel_humidity_mean_pct": [80.0] * 5,
            "surface_pressure_mean_hpa": [1013.0] * 5,
            "is_repeat": [False, False, False, True, False],
            "qc_flag": ["ok", "ok", "sentinel_missing_temp", "repeat_entry", "ok"],
            "qc_note": ["", "", "away_sentinel_0_0", "multi_day_span_anchor", ""],
        }
    )
    params = {
        "model": "M3b_harm1_cov_ridge",
        "breakpoint_date": "2005-01-01",
        "early_era_end_date": "1983-12-09",
        "apply_start_date": "1983-12-10",
        "anchor_direction": "post_break",
        "coefficients": {
            "intercept": 1.0,
            "beta_post": -2.0,
            "sin1": 0.0,
            "post_sin1": 0.0,
            "cos1": 0.0,
            "post_cos1": 0.0,
            "cloud_cover_mean_pct": 0.0,
            "post_cloud_cover_mean_pct": 0.0,
            "wind_mean_kmh": 0.0,
            "post_wind_mean_kmh": 0.0,
            "wind_sin": 0.0,
            "post_wind_sin": 0.0,
            "wind_cos": 0.0,
            "post_wind_cos": 0.0,
            "rel_humidity_mean_pct": 0.0,
            "post_rel_humidity_mean_pct": 0.0,
            "dtr_om": 0.0,
            "post_dtr_om": 0.0,
        },
        "covariate_standardisation": {
            c: {"mean": 0.0, "std": 1.0} for c in hs.COV_COLS
        },
    }
    out, counts = hs.apply_homogenisation(df, params)
    assert list(out.columns) == hs.HOMOG_COLUMNS
    assert counts["adjusted_rows"] == 1
    assert counts["early_era_unadjusted_obs_rows"] == 1
    assert counts["anchor_era_unadjusted_obs_rows"] == 1
    assert counts["repeat_unadjusted_rows"] == 1
    assert counts["missing_or_sentinel_nan_rows"] == 1

    # Row 0: early era untouched & flagged
    assert out.loc[0, "homog_era"] == "pre_1983_12_early"
    assert not bool(out.loc[0, "homog_applied"])
    assert out.loc[0, "temp_min_homog_c"] == 4.5
    # Row 1: mid era adjusted forward by -2.0 C (11.7 -> 9.7)
    assert bool(out.loc[1, "homog_applied"])
    assert math.isclose(out.loc[1, "temp_min_homog_c"], 9.7, abs_tol=1e-6)
    assert math.isclose(out.loc[1, "temp_min_c"], 11.7, abs_tol=1e-6)
    assert math.isclose(out.loc[1, "temp_max_homog_c"], 21.0, abs_tol=1e-6)
    # Row 2: sentinel NaN preserved
    assert pd.isna(out.loc[2, "temp_min_homog_c"])
    # Row 3: repeat anchor untouched in raw columns and NaN in single-day homog columns
    assert not bool(out.loc[3, "homog_applied"])
    assert pd.isna(out.loc[3, "temp_min_homog_c"])
    assert out.loc[3, "temp_min_c"] == 12.0
    # Row 4: post-break anchor untouched
    assert not bool(out.loc[4, "homog_applied"])
    assert out.loc[4, "temp_min_homog_c"] == 7.3

    # Check pre_break sign flips cleanly
    params_pre = {**params, "anchor_direction": "pre_break"}
    out_pre, _ = hs.apply_homogenisation(df, params_pre)
    assert not bool(out_pre.loc[1, "homog_applied"])
    assert bool(out_pre.loc[4, "homog_applied"])
    assert math.isclose(out_pre.loc[4, "temp_min_homog_c"], 9.3, abs_tol=1e-6)


def test_update_checksums_append_only_preserves_existing_lines(tmp_path: Path) -> None:
    cs = tmp_path / "local_checksums.sha256"
    existing = "a" * 64 + "  local_daily.csv\n"
    cs.write_text(existing, encoding="utf-8")
    f1 = tmp_path / "local_daily_homogenised.csv"
    f2 = tmp_path / "local_homog_metadata.json"
    f1.write_text("x\n", encoding="utf-8")
    f2.write_text("{}\n", encoding="utf-8")

    hs.update_checksums_append_only(cs, [f1, f2])
    lines = cs.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "a" * 64 + "  local_daily.csv"
    assert len(lines) == 3
    assert lines[1].endswith("  local_daily_homogenised.csv")
    assert lines[2].endswith("  local_homog_metadata.json")

    # Running again updates in place without duplicating lines
    hs.update_checksums_append_only(cs, [f1, f2])
    assert cs.read_text(encoding="utf-8").splitlines() == lines


def test_sha_mismatch_raises(tmp_path: Path) -> None:
    bad_om = tmp_path / "yatton.csv"
    bad_om.write_text("date,temp_max_c\n2000-01-01,10.0\n", encoding="utf-8")
    dummy_local = tmp_path / "local_daily.csv"
    dummy_local.write_text("date\n2000-01-01\n", encoding="utf-8")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        hs.run_homogenisation(
            config_path=CONFIG_PATH,
            local_daily_path=dummy_local,
            om_csv_path=bad_om,
            output_dir=tmp_path / "out",
            update_checksums=False,
        )


def test_allow_updated_reference_flag_writes_metadata(tmp_path: Path) -> None:
    cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    om_cols = hs.REQUIRED_OM_COLS
    om_path = tmp_path / "yatton_updated.csv"
    om_row = ["2010-05-01", "18.0", "8.0", "13.0", "0.0", "50", "80", "10.0", "180", "1013.0"]
    om_path.write_text(
        "\n".join([",".join(om_cols), ",".join(om_row)]) + "\n",
        encoding="utf-8",
    )
    local_cols = [
        "date",
        "temp_max_c",
        "temp_min_c",
        "precip_mm",
        "temp_midrange_c",
        "is_repeat",
        "qc_flag",
        "qc_note",
    ]
    local_path = tmp_path / "local_daily.csv"
    local_path.write_text(
        "\n".join([",".join(local_cols), "2010-05-01,18.5,7.3,0.0,12.9,False,ok,"]) + "\n",
        encoding="utf-8",
    )
    _, _, meta = hs.run_homogenisation(
        config_path=CONFIG_PATH,
        local_daily_path=local_path,
        om_csv_path=om_path,
        output_dir=tmp_path / "out",
        update_checksums=False,
        allow_updated_reference=True,
    )
    assert meta["reference_dataset"]["sha256_matches_locked_fit"] is False
    assert meta["reference_dataset"]["locked_fit_sha256"] == cfg["homogenisation_2004_shift"][
        "reference_sha256"
    ]
    assert meta["reference_dataset"]["sha256"] == hs.sha256_file(om_path)
    assert meta["status"] == "applied_locked_params_updated_reference"


def test_as_bool_series_parses_string_false_correctly() -> None:
    s = pd.Series(["False", "false", "True", "1", "0", ""])
    assert hs._as_bool_series(s).tolist() == [False, False, True, True, False, False]
