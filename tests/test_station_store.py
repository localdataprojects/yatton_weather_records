# Offline unit tests for scripts/station_store.py loaders, masking, and cache keys.
from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import pandas as pd
import station_store as ss

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_station_store_has_no_streamlit_import() -> None:
    src = (REPO_ROOT / "scripts" / "station_store.py").read_text(encoding="utf-8")
    assert "import streamlit" not in src
    assert "from streamlit" not in src


def test_file_cache_key_updates_on_mtime_or_size(tmp_path: Path) -> None:
    target = tmp_path / "sample.csv"
    assert ss.file_cache_key(target)[1:] == (0, 0)

    target.write_text("a,b\n1,2\n", encoding="utf-8")
    k1 = ss.file_cache_key(target)
    assert k1[2] > 0

    target.write_text("a,b\n1,2\n3,4\n", encoding="utf-8")
    os.utime(target, ns=(k1[1] + 5_000_000, k1[1] + 5_000_000))
    k2 = ss.file_cache_key(target)
    assert k2 != k1


def test_local_daily_masks_1981_07_to_09_and_parses_trace_repeat(tmp_path: Path) -> None:
    p = tmp_path / "local_daily.csv"
    p.write_text(
        "date,temp_max_c,temp_min_c,temp_midrange_c,precip_mm,is_trace,is_repeat,qc_flag,parse_status\n"
        "1981-07-01,20.0,10.0,15.0,0.0,False,False,ok,ok\n"
        "1981-10-05,15.0,8.0,11.5,,True,False,trace,ok\n"
        "1981-10-06,16.0,9.0,12.5,2.5,False,True,repeat_entry,ok\n",
        encoding="utf-8",
    )
    df = ss.load_local_daily(p)
    assert bool(df.loc[0, "is_precip_not_recorded"]) is True
    assert np.isnan(df.loc[0, "precip_mm"])
    assert bool(df.loc[1, "is_trace"]) is True
    assert np.isnan(df.loc[1, "precip_mm"])
    assert bool(df.loc[2, "is_repeat"]) is True
    assert df.loc[2, "precip_mm"] == 2.5


def test_open_meteo_slices_to_ui_start_date(tmp_path: Path) -> None:
    p = tmp_path / "yatton.csv"
    p.write_text(
        "date,temp_max_c,temp_min_c,temp_mean_c,precip_mm,summary\n"
        "1940-01-01,4.2,-3.4,-0.1,0.0,Overcast\n"
        "1981-06-30,18.0,10.0,14.0,0.0,Clear sky\n"
        "1981-07-01,20.0,11.0,15.5,1.2,Partly cloudy\n",
        encoding="utf-8",
    )
    df = ss.load_open_meteo(p)
    assert len(df) == 1
    assert df.loc[0, "date"] == pd.Timestamp("1981-07-01")
    # Original file remains intact.
    assert "1940-01-01" in p.read_text(encoding="utf-8")


def test_optional_notes_handles_missing_and_present(tmp_path: Path) -> None:
    missing = tmp_path / "absent.csv"
    assert ss.load_optional_notes(missing) == []

    present = tmp_path / "notes.csv"
    present.write_text(
        "date_or_year,category,title,note,source\n"
        "2004-05,instrument,Screen moved,Moved to sunnier spot,Dad\n",
        encoding="utf-8",
    )
    notes = ss.load_optional_notes(present)
    assert len(notes) == 1
    assert notes[0]["title"] == "Screen moved"


def test_load_local_monthly_rejects_malformed_and_strips(tmp_path: Path) -> None:
    p = tmp_path / "local_monthly.csv"
    p.write_text(
        "year_month,passes_temp_gate,passes_precip_gate,temp_midrange_mean_c\n"
        " 2024-05 ,True,True,14.2\n"
        "bad-row,True,True,10.0\n"
        "2024-13,True,True,10.0\n",
        encoding="utf-8",
    )
    df = ss.load_local_monthly(p)
    assert len(df) == 1
    assert df.loc[0, "year_month"] == "2024-05"
    assert (df.loc[0, "year"], df.loc[0, "month"]) == (2024, 5)


def test_load_original_entered_handles_extra_columns(tmp_path: Path) -> None:
    p = tmp_path / "local_original_entered.csv"
    p.write_text(
        "date,temp_max,temp_min\n"
        "2024-05-01,20.0,10.0,extra_unheadered_cell\n",
        encoding="utf-8",
    )
    lookup = ss.load_original_entered(p)
    assert lookup["2024-05-01"]["temp_max"] == "20.0"


def test_build_merged_daily_deduplicates_and_guards_optional_cols() -> None:
    garden = pd.DataFrame(
        {
            "date": pd.to_datetime(["2024-05-01", "2024-05-02"]),
            "year": [2024, 2024],
            "month": [5, 5],
            "day": [1, 2],
            "year_month": ["2024-05", "2024-05"],
            "temp_max_c": [20.0, np.nan],
            "temp_min_c": [10.0, np.nan],
            "temp_midrange_c": [15.0, np.nan],
            "precip_mm": [0.0, 1.0],
        }
    )
    filled = pd.DataFrame(
        {
            "date": pd.to_datetime(["2024-05-02", "2024-05-02"]),
            "temp_max_c": [18.0, 19.0],
            "temp_min_c": [8.0, 9.0],
            "temp_midrange_c": [13.0, 14.0],
            "precip_mm": [1.0, 1.0],
            "is_imputed": [True, True],
        }
    )
    om = pd.DataFrame(
        {
            "date": pd.to_datetime(["2024-05-01", "2024-05-01"]),
            "temp_max_c": [19.0, 20.5],
            "summary": ["Cloudy", "Sunny"],
        }
    )
    merged = ss.build_merged_daily(garden, filled, om, use_gap_fill=True)
    assert len(merged) == 2
    assert bool(merged.loc[0, "is_imputed"]) is False
    assert bool(merged.loc[1, "is_imputed"]) is True
    assert merged.loc[1, "temp_max_c"] == 19.0
    assert merged.loc[1, "fill_method"] == "none"
    assert merged.loc[1, "source_layer"] == "layer1_observed"
    assert merged.loc[0, "om_summary"] == "Sunny"


def test_build_merged_daily_modelled_overwrites_non_peak_blanks() -> None:
    dates = pd.to_datetime(["2024-06-01", "2024-06-02"])
    garden = pd.DataFrame(
        {
            "date": dates,
            "year": 2024,
            "month": 6,
            "day": [1, 2],
            "year_month": "2024-06",
            "temp_max_c": [25.0, np.nan],
            "temp_min_c": [9.0, np.nan],
            "temp_midrange_c": [17.0, np.nan],
            "precip_mm": [2.0, 2.0],
            "is_trace": [False, False],
            "is_repeat": [True, True],
            "is_precip_not_recorded": [False, False],
            "qc_flag": ["repeat_entry", "sentinel_missing_temp;repeat_entry"],
            "qc_note": ["", ""],
            "parse_status": ["ok", "ok"],
            "method_era": ["e4", "e4"],
            "raw_comment": ["", ""],
        }
    )
    modelled = pd.DataFrame(
        {
            "date": dates,
            "temp_max_c": [np.nan, 25.0],
            "temp_min_c": [9.0, np.nan],
            "temp_midrange_c": [np.nan, np.nan],
            "precip_mm": [1.0, 3.0],
            "is_trace": [False, False],
            "is_modelled": [True, True],
            "is_temp_modelled": [True, True],
            "is_tmax_modelled": [False, True],
            "is_tmin_modelled": [True, False],
            "is_precip_modelled": [True, True],
            "tmax_model_method": ["none", "om_max_day_attribution"],
            "tmin_model_method": ["om_min_day_attribution", "none"],
            "precip_model_method": ["om_proportional_split", "om_proportional_split"],
            "away_span_start": ["2024-06-01", "2024-06-01"],
            "away_span_end": ["2024-06-02", "2024-06-02"],
            "away_span_days": [2.0, 2.0],
            "away_span_local_precip_total_mm": [4.0, 4.0],
            "away_span_om_precip_total_mm": [4.0, 4.0],
            "source_layer": ["layer4_modelled_away_span", "layer4_modelled_away_span"],
        }
    )
    merged = ss.build_merged_daily(garden, None, None, modelled_df=modelled, use_modelled_gaps=True)
    # Day 1 old anchor max (25.0) must be cleared to NaN when moved to day 2.
    assert pd.isna(merged.loc[0, "temp_max_c"])
    assert merged.loc[1, "temp_max_c"] == 25.0
    assert merged.loc[0, "temp_min_c"] == 9.0
    assert pd.isna(merged.loc[1, "temp_min_c"])
    assert merged["precip_mm"].tolist() == [1.0, 3.0]


def test_build_merged_daily_modelled_is_trace_without_garden_is_trace() -> None:
    dates = pd.to_datetime(["2024-06-01", "2024-06-02"])
    garden = pd.DataFrame(
        {
            "date": dates,
            "temp_max_c": [20.0, 21.0],
            "temp_min_c": [10.0, 11.0],
            "precip_mm": [0.0, 0.0],
        }
    )
    modelled = pd.DataFrame(
        {
            "date": dates,
            "temp_max_c": [20.0, 21.0],
            "temp_min_c": [10.0, 11.0],
            "precip_mm": [np.nan, 2.5],
            "is_trace": [True, False],
            "is_modelled": [True, True],
            "is_precip_modelled": [True, True],
        }
    )
    merged = ss.build_merged_daily(garden, None, None, modelled_df=modelled, use_modelled_gaps=True)
    assert merged["is_trace"].tolist() == [True, False]


def test_build_homogenised_daily_overlay_and_monthly_preserve_inputs() -> None:
    dates = pd.to_datetime(["1983-12-09", "1995-01-10", "1995-01-11", "2006-01-10"])
    daily = pd.DataFrame(
        {
            "date": dates,
            "year": dates.year,
            "month": dates.month,
            "day": dates.day,
            "year_month": dates.strftime("%Y-%m"),
            "temp_max_c": [10.0, 8.0, 7.0, 6.0],
            "temp_min_c": [2.0, 1.0, 0.5, -1.0],
            "temp_midrange_c": [6.0, 4.5, 3.75, 2.5],
            "is_repeat": [False, False, True, False],
            "is_tmin_modelled": [False, False, True, False],
            "is_temp_modelled": [False, False, True, False],
            "qc_flag": ["ok", "ok", "repeat_entry", "ok"],
        }
    )
    daily_orig_min = daily["temp_min_c"].copy()
    homog = pd.DataFrame(
        {
            "date": dates,
            "temp_min_homog_c": [2.0, -0.8, np.nan, -1.0],
            "temp_midrange_homog_c": [6.0, 3.6, np.nan, 2.5],
            "homog_applied": [False, True, False, False],
            "homog_era": ["pre_1983_12_early", "pre_2005_move", "pre_2005_move", "post_2005_move"],
            "homog_note": [
                "pre_1983_12_cool_era_not_adjusted",
                "adjusted_to_post_break_using_M3b_harm1_cov_ridge",
                "multi_day_repeat_anchor_not_adjusted",
                "anchor_era_unadjusted",
            ],
        }
    )
    params = {
        "breakpoint_date": "2005-01-01",
        "apply_start_date": "1983-12-10",
        "anchor_direction": "post_break",
        "coefficients": {
            "beta_post": -1.5,
            "post_sin1": 0.0,
            "post_cos1": 0.0,
            "post_cloud_cover_mean_pct": 0.0,
            "post_rel_humidity_mean_pct": 0.0,
            "post_wind_mean_kmh": 0.0,
            "post_wind_sin": 0.0,
            "post_wind_cos": 0.0,
            "post_dtr_om": 0.0,
        },
        "covariate_standardisation": {
            "cloud_cover_mean_pct": {"mean": 50.0, "std": 20.0},
            "rel_humidity_mean_pct": {"mean": 75.0, "std": 10.0},
            "wind_mean_kmh": {"mean": 15.0, "std": 5.0},
            "wind_sin": {"mean": 0.0, "std": 1.0},
            "wind_cos": {"mean": 0.0, "std": 1.0},
            "dtr_om": {"mean": 6.0, "std": 3.0},
        },
    }
    om = pd.DataFrame(
        {
            "date": dates,
            "temp_max_c": [10.0, 8.0, 7.0, 6.0],
            "temp_min_c": [2.0, 2.0, 1.0, 0.0],
            "cloud_cover_mean_pct": [50.0, 50.0, 50.0, 50.0],
            "rel_humidity_mean_pct": [75.0, 75.0, 75.0, 75.0],
            "wind_mean_kmh": [15.0, 15.0, 15.0, 15.0],
            "wind_dir_dominant_deg": [0.0, 0.0, 0.0, 0.0],
            "surface_pressure_mean_hpa": [1013.0, 1013.0, 1013.0, 1013.0],
        }
    )

    out_mod = ss.build_homogenised_daily_overlay(
        daily, homog, om_df=om, homog_params=params, use_modelled_gaps=True
    )
    # Input frame must stay untouched.
    assert daily["temp_min_c"].equals(daily_orig_min)
    # Early era and post-2005 anchor stay unchanged; 1995-01-10 uses companion CSV.
    assert out_mod["temp_min_c"].tolist() == [2.0, -0.8, -1.0, -1.0]
    assert out_mod["temp_max_c"].tolist() == [10.0, 8.0, 7.0, 6.0]
    assert out_mod.loc[1, "temp_midrange_c"] == 3.6
    # Placed pre-2005 away-span minimum peak receives on-the-fly model offset (-1.5).
    assert out_mod.loc[2, "homog_note"] == "away_span_peak_adjusted_on_the_fly"
    assert bool(out_mod.loc[2, "homog_applied"]) is True

    # Observed-only overlay leaves away-span row untouched.
    out_obs = ss.build_homogenised_daily_overlay(daily, homog, use_modelled_gaps=False)
    assert out_obs["temp_min_c"].tolist() == [2.0, -0.8, 0.5, -1.0]

    monthly = pd.DataFrame(
        {
            "year_month": ["1983-12", "1995-01", "2006-01"],
            "year": [1983, 1995, 2006],
            "month": [12, 1, 1],
            "temp_min_mean_c": [2.0, 1.0, -1.0],
            "temp_midrange_mean_c": [6.0, 4.5, 2.5],
            "frost_days_le_0c": [0.0, 0.0, 1.0],
            "frost_days_le_0c_scaled": [0.0, 0.0, 31.0],
            "expected_days": [31, 31, 31],
            "passes_temp_gate": [False, True, True],
            "precip_sum_mm": [10.0, 20.0, 30.0],
        }
    )
    h_monthly = ss.build_homogenised_monthly(out_obs, monthly)
    # 1983-12 fails passes_temp_gate so its metrics remain untouched.
    assert h_monthly.loc[0, "temp_min_mean_c"] == 2.0
    assert h_monthly.loc[0, "frost_days_le_0c_scaled"] == 0.0
    # 1995-01 excludes repeat row (1995-01-11) and updates Tmin, midrange, and frost days.
    assert h_monthly.loc[1, "temp_min_mean_c"] == -0.8
    assert h_monthly.loc[1, "temp_midrange_mean_c"] == 3.6
    assert h_monthly.loc[1, "frost_days_le_0c"] == 1.0
    assert h_monthly.loc[1, "frost_days_le_0c_scaled"] == 31.0
    # Rainfall and gate flags remain unchanged.
    assert h_monthly["precip_sum_mm"].tolist() == [10.0, 20.0, 30.0]
    assert h_monthly["passes_temp_gate"].tolist() == [False, True, True]
    # Original monthly frame untouched.
    assert monthly.loc[1, "frost_days_le_0c"] == 0.0


def test_build_homogenised_daily_overlay_real_data_has_zero_unadjusted_placed_peaks() -> None:
    paths = ss.DataPaths()
    if not (
        paths.local_daily.is_file()
        and paths.local_daily_modelled.is_file()
        and paths.local_daily_homogenised.is_file()
        and paths.open_meteo.is_file()
        and paths.pipeline_config.is_file()
    ):
        return
    daily = ss.load_local_daily(paths.local_daily)
    modelled = ss.load_local_daily_modelled(paths.local_daily_modelled)
    homog = ss.load_local_daily_homogenised(paths.local_daily_homogenised)
    om = ss.load_open_meteo(paths.open_meteo)
    params = ss.load_homogenisation_params(paths.pipeline_config)
    assert params is not None

    merged = ss.build_merged_daily(daily, None, om, modelled_df=modelled, use_modelled_gaps=True)
    h_merged = ss.build_homogenised_daily_overlay(
        merged, homog, om_df=om, homog_params=params, use_modelled_gaps=True
    )
    pre_placed = h_merged[
        h_merged["is_tmin_modelled"]
        & h_merged["temp_min_c"].notna()
        & (h_merged["date"] >= pd.Timestamp(params["apply_start_date"]))
        & (h_merged["date"] < pd.Timestamp(params["breakpoint_date"]))
    ]
    assert len(pre_placed) > 0
    assert (pre_placed["homog_note"] == "away_span_peak_adjusted_on_the_fly").all()
    assert bool(pre_placed["homog_applied"].all()) is True
    # Adjusted placed lows should be colder on average than raw placed lows.
    raw_pre_mean = float(merged.loc[pre_placed.index, "temp_min_c"].mean())
    adj_pre_mean = float(pre_placed["temp_min_c"].mean())
    assert adj_pre_mean < raw_pre_mean - 1.0
