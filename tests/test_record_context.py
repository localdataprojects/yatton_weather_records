# Offline unit tests for scripts/record_context.py formatting, spans, baselines, and spells.
from __future__ import annotations

from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import record_context as rc

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_record_context_has_no_streamlit_import() -> None:
    src = (REPO_ROOT / "scripts" / "record_context.py").read_text(encoding="utf-8")
    assert "import streamlit" not in src
    assert "from streamlit" not in src


def test_formatting_and_unit_conversions() -> None:
    assert rc.format_count(9999) == "9999"
    assert rc.format_count(10000) == "10,000"
    assert rc.format_count(-12345) == "-12,345"
    assert rc.format_uk_date(date(2026, 12, 18)) == "18 December 2026"
    assert rc.ordinal(1) == "1st"
    assert rc.ordinal(11) == "11th"
    assert rc.ordinal(22) == "22nd"
    assert rc.format_temp(20.0, imperial=False) == "20.0 °C"
    assert rc.format_temp(20.0, imperial=True) == "68.0 °F"
    assert rc.format_rain(25.4, imperial=True) == "1.00 in"
    assert rc.comparison_month_day(date(2024, 2, 29)) == (3, 1, True)
    assert rc.comparison_month_day(date(2024, 3, 1)) == (3, 1, False)


def test_away_span_grouping_and_quirk_notices() -> None:
    df = pd.DataFrame(
        {
            "date": pd.to_datetime(["2020-08-10", "2020-08-11", "2020-08-12", "2020-08-13"]),
            "temp_max_c": [25.0, np.nan, np.nan, 20.0],
            "temp_min_c": [12.0, np.nan, np.nan, 11.0],
            "precip_mm": [1.0, 1.0, 1.0, 0.0],
            "is_repeat": [True, True, True, False],
            "is_trace": [False, False, False, False],
            "is_precip_not_recorded": [False, False, False, False],
            "qc_flag": [
                "repeat_entry",
                "sentinel_missing_temp;repeat_entry",
                "sentinel_missing_temp;repeat_entry",
                "ok",
            ],
            "parse_status": ["ok", "ok", "ok", "ok"],
        }
    )
    spans = rc.find_away_spans(df)
    assert len(spans) == 1
    sp = spans[0]
    assert sp.start_date == date(2020, 8, 10)
    assert sp.end_date == date(2020, 8, 12)
    assert sp.days == 3
    assert sp.combined_max_c == 25.0
    assert sp.split_precip_total_mm == 3.0
    assert rc.get_away_span_for_date(date(2020, 8, 11), spans) == sp
    assert rc.get_away_span_for_date(date(2020, 8, 13), spans) is None

    notices = rc.get_day_quirk_notices(df.iloc[1], sp, use_gap_fill=False)
    assert any(n["kind"] == "away_span" for n in notices)

    swap_row = {
        "qc_flag": "temp_swapped",
        "parse_status": "min_gt_max",
        "is_imputed": False,
        "is_precip_not_recorded": False,
        "is_trace": False,
    }
    swap_notices = rc.get_day_quirk_notices(swap_row, None, use_gap_fill=False)
    assert any(n["kind"] == "swapped" for n in swap_notices)


def test_dry_and_wet_spells_respect_trace_and_gaps() -> None:
    dates = pd.date_range("2022-05-01", "2022-05-08", freq="D")
    df = pd.DataFrame(
        {
            "date": dates,
            "precip_mm": [0.0, np.nan, 0.0, 0.0, 2.0, 3.0, 0.0, np.nan],
            "is_trace": [False, True, False, False, False, False, False, False],
            "is_repeat": [False] * 8,
            "is_precip_not_recorded": [False] * 8,
        }
    )
    dry_inc = rc.find_dry_spells(df, include_trace_as_dry=True, top_n=5)
    assert dry_inc[0].days == 4
    assert dry_inc[0].trace_days == 1
    assert dry_inc[0].borders_gap is False

    dry_exc = rc.find_dry_spells(df, include_trace_as_dry=False, top_n=5)
    assert dry_exc[0].days == 2
    assert dry_exc[0].start_date == date(2022, 5, 3)

    wet = rc.find_wet_spells(df, threshold_mm=1.0, top_n=5)
    assert wet[0].days == 2
    assert wet[0].summary_value == 5.0


def test_monthly_baseline_low_year_count_note() -> None:
    m_rows = []
    for yr in range(1991, 2021):
        m_rows.append(
            {
                "year": yr,
                "month": 8,
                "passes_temp_gate": yr <= 2001,  # 11 valid years (< 24)
                "passes_precip_gate": True,
                "temp_midrange_mean_c": 17.0,
                "temp_max_mean_c": 22.0,
                "temp_min_mean_c": 12.0,
                "precip_sum_mm": 60.0,
                "wet_days_ge_1mm_scaled": 10.0,
                "frost_days_le_0c_scaled": 0.0,
            }
        )
    mdf = pd.DataFrame(m_rows)
    base = rc.compute_monthly_baselines(mdf, pd.DataFrame(), use_gap_fill=False)
    assert base[8]["temp_valid_years"] == 11
    assert "11 complete yrs" in base[8]["low_year_count_note"]


def test_collect_spells_on_unsorted_daily_df_and_borders_gap() -> None:
    dates = pd.to_datetime(["2022-05-03", "2022-05-01", "2022-05-04", "2022-05-02"])
    df = pd.DataFrame(
        {
            "date": dates,
            "precip_mm": [0.0, np.nan, 0.0, 0.0],
            "is_trace": [False, False, False, False],
            "is_repeat": [False, False, False, False],
            "is_precip_not_recorded": [False, False, False, False],
        }
    )
    spells = rc.find_dry_spells(df, top_n=5)
    assert len(spells) == 1
    assert spells[0].start_date == date(2022, 5, 2)
    assert spells[0].end_date == date(2022, 5, 4)
    assert spells[0].days == 3
    assert spells[0].borders_gap is True


def test_partial_year_baseline_empty_and_all_nan_years() -> None:
    df_only_2024 = pd.DataFrame(
        {
            "date": pd.to_datetime(["2024-01-01", "2024-01-02"]),
            "year": [2024, 2024],
            "month": [1, 1],
            "day": [1, 2],
            "temp_max_c": [10.0, 11.0],
            "temp_min_c": [4.0, 5.0],
            "temp_midrange_c": [7.0, 8.0],
            "precip_mm": [0.0, 2.0],
            "is_repeat": [False, False],
            "qc_flag": ["ok", "ok"],
        }
    )
    empty_base = rc.compute_partial_year_baseline(df_only_2024, 2024)
    assert empty_base["day_count"] == 2
    assert empty_base["temp_mid_mean_c"] is None
    assert empty_base["wet_days_mean"] is None

    # Year 1991 valid (2 wet, 1 frost); year 1992 all-NaN must not dilute means.
    base_df = pd.DataFrame(
        {
            "date": pd.to_datetime(
                ["1991-01-01", "1991-01-02", "1992-01-01", "1992-01-02", "2024-01-01", "2024-01-02"]
            ),
            "year": [1991, 1991, 1992, 1992, 2024, 2024],
            "month": [1, 1, 1, 1, 1, 1],
            "day": [1, 2, 1, 2, 1, 2],
            "temp_max_c": [8.0, 9.0, np.nan, np.nan, 10.0, 11.0],
            "temp_min_c": [-1.0, 2.0, np.nan, np.nan, 4.0, 5.0],
            "temp_midrange_c": [3.5, 5.5, np.nan, np.nan, 7.0, 8.0],
            "precip_mm": [2.0, 3.0, np.nan, np.nan, 0.0, 1.0],
            "is_repeat": [False] * 6,
            "qc_flag": ["ok"] * 6,
        }
    )
    pb = rc.compute_partial_year_baseline(base_df, 2024, use_gap_fill=True)
    assert pb["wet_days_mean"] == 2.0
    assert pb["frost_days_mean"] == 1.0
    mb = rc.compute_monthly_baselines(pd.DataFrame(), base_df, use_gap_fill=True)
    assert mb[1]["wet_days_mean"] == 2.0
    assert mb[1]["frost_days_mean"] == 1.0


def test_find_away_spans_gap_fill_preserves_multiday_span() -> None:
    df = pd.DataFrame(
        {
            "date": pd.to_datetime(["2020-08-10", "2020-08-11", "2020-08-12"]),
            "temp_max_c": [24.0, 22.0, 23.0],
            "temp_min_c": [12.0, 11.0, 10.0],
            "precip_mm": [0.0, 1.5, 0.5],
            "is_repeat": [True, True, True],
            "is_imputed": [True, True, True],
            "fill_method": [
                "tmax_om_monthly_additive_bias_repeat_anchor",
                "tmax_om_monthly_additive_bias",
                "tmax_om_monthly_additive_bias",
            ],
        }
    )
    spans = rc.find_away_spans(df)
    assert len(spans) == 1
    assert spans[0].days == 3
    assert spans[0].combined_max_c is None


def test_day_ranks_leap_day_and_rank_value_tolerance() -> None:
    df = pd.DataFrame(
        {
            "date": pd.to_datetime(["2023-03-01", "2024-02-29", "2024-03-01"]),
            "year": [2023, 2024, 2024],
            "month": [3, 2, 3],
            "day": [1, 29, 1],
            "temp_max_c": [10.0, 20.0, 12.0],
            "temp_min_c": [4.0, 8.0, 5.0],
            "temp_midrange_c": [7.0, 14.0, 8.5],
            "precip_mm": [0.0, 5.0, 1.0],
            "is_repeat": [False, False, False],
            "is_precip_not_recorded": [False, False, False],
            "qc_flag": ["ok", "ok", "ok"],
        }
    )
    ranks = rc.compute_day_ranks(date(2024, 2, 29), df)
    d_rank = ranks["temp_max_c"]["date"]
    assert ranks["temp_max_c"]["is_leap_fallback"] is True
    assert 1 <= d_rank["rank_high"] <= d_rank["n"]
    assert 1 <= d_rank["rank_low"] <= d_rank["n"]

    nan_res = rc._rank_value(float("inf"), pd.Series([1.0, 2.0]))
    assert nan_res["rank_primary"] is None

    large_res = rc._rank_value(10000.0, pd.Series([10000.0 - 5e-6]))
    assert large_res["percentile"] <= 100


def test_top_records_months_gap_fill_and_nan_text_safety() -> None:
    dates = pd.date_range("2023-10-01", "2023-10-31", freq="D")
    daily = pd.DataFrame(
        {
            "date": dates,
            "year": 2023,
            "month": 10,
            "day": dates.day,
            "temp_max_c": 15.0,
            "temp_min_c": 8.0,
            "temp_midrange_c": 11.5,
            "precip_mm": 2.0,
            "is_imputed": True,
            "is_precip_not_recorded": False,
            "fill_method": np.nan,
            "qc_flag": np.nan,
            "parse_status": np.nan,
            "is_trace": False,
            "om_wind_gusts_max_kmh": np.nan,
            "om_surface_pressure_min_hpa": np.nan,
            "om_summary": np.nan,
        }
    )
    recs = rc.compute_top_records(
        daily, pd.DataFrame(), level="months", metric="precip_mm", top_n=5, use_gap_fill=True
    )
    assert len(recs) == 1
    assert recs[0]["label"] == "Oct 2023"
    assert recs[0]["value"] == 62.0
    assert recs[0]["is_imputed"] is True

    # Modelled/imputed rows are excluded from biggest storms (observed-only wettest days).
    assert rc.find_biggest_storms(daily, top_n=1) == []

    obs_storm_df = daily.copy()
    obs_storm_df.loc[0, "is_imputed"] = False
    storms = rc.find_biggest_storms(obs_storm_df, top_n=1)
    assert storms[0]["om_summary"] == ""

    notices = rc.get_day_quirk_notices(daily.iloc[0], None, use_gap_fill=True)
    assert any("bias-adjusted Open-Meteo" in n["body"] for n in notices)


def test_modelled_away_span_masks_spells_and_notices() -> None:
    dates = pd.date_range("2024-06-01", "2024-06-05", freq="D")
    df = pd.DataFrame(
        {
            "date": dates,
            "year": 2024,
            "month": 6,
            "day": dates.day,
            "temp_max_c": [20.0, np.nan, 28.0, np.nan, 21.0],
            "temp_min_c": [10.0, 6.0, np.nan, np.nan, 11.0],
            "temp_midrange_c": [15.0, np.nan, np.nan, np.nan, 16.0],
            "precip_mm": [0.0, 0.0, 0.0, 0.0, 0.0],
            "is_trace": [False] * 5,
            "is_repeat": [False, True, True, True, False],
            "is_precip_not_recorded": [False] * 5,
            "is_modelled": [False, True, True, True, False],
            "is_temp_modelled": [False, True, True, False, False],
            "is_tmax_modelled": [False, False, True, False, False],
            "is_tmin_modelled": [False, True, False, False, False],
            "is_precip_modelled": [False, True, True, True, False],
            "tmax_model_method": ["none", "none", "om_max_day_attribution", "none", "none"],
            "tmin_model_method": ["none", "om_min_day_attribution", "none", "none", "none"],
            "precip_model_method": [
                "none",
                "om_proportional_split",
                "om_proportional_split",
                "om_proportional_split",
                "none",
            ],
            "away_span_start": ["", "2024-06-02", "2024-06-02", "2024-06-02", ""],
            "away_span_end": ["", "2024-06-04", "2024-06-04", "2024-06-04", ""],
            "qc_flag": [
                "ok",
                "repeat_entry",
                "sentinel_missing_temp;repeat_entry",
                "sentinel_missing_temp;repeat_entry",
                "ok",
            ],
            "parse_status": ["ok"] * 5,
            "is_imputed": [False] * 5,
        }
    )

    spans = rc.find_away_spans(df)
    assert len(spans) == 1
    assert spans[0].start_date == date(2024, 6, 2)
    assert spans[0].end_date == date(2024, 6, 4)
    assert spans[0].combined_max_c == 28.0
    assert spans[0].combined_min_c == 6.0

    # Averages mask stays strictly single-day observed; extreme masks include placed peaks.
    assert rc.single_day_valid_temp_mask(df).tolist() == [True, False, False, False, True]
    assert rc.temp_extreme_valid_mask(df, use_modelled_gaps=True, metric="temp_max_c").tolist() == [
        True,
        False,
        True,
        False,
        True,
    ]
    assert rc.temp_extreme_valid_mask(df, use_modelled_gaps=True, metric="temp_min_c").tolist() == [
        True,
        True,
        False,
        False,
        True,
    ]

    # Observed-only excludes modelled rainfall from wettest-day rankings; modelled mode includes it.
    assert rc.rain_record_valid_mask(df).tolist() == [True, False, False, False, True]
    assert rc.rain_record_valid_mask(df, use_modelled_gaps=True).tolist() == [
        True,
        True,
        True,
        True,
        True,
    ]
    assert rc.find_dry_spells(df, use_modelled_gaps=False, top_n=1) == []
    mod_dry = rc.find_dry_spells(df, use_modelled_gaps=True, top_n=1)
    assert len(mod_dry) == 1 and mod_dry[0].days == 5

    # Day notice explains placed max/min and rainfall rule.
    notices = rc.get_day_quirk_notices(df.iloc[2], spans[0], use_modelled_gaps=True)
    assert any(n["title"] == "Modelled away span" for n in notices)
    body = next(n["body"] for n in notices if n["title"] == "Modelled away span")
    assert "warmest Open-Meteo day" in body
    assert "proportionally to Open-Meteo rainfall" in body
    assert "included in wettest-day rankings and biggest storms" in body


def test_modelled_rainfall_rankings_day_ranks_and_storms() -> None:
    dates = pd.date_range("2024-06-01", "2024-06-05", freq="D")
    df = pd.DataFrame(
        {
            "date": dates,
            "year": 2024,
            "month": 6,
            "day": dates.day,
            "temp_max_c": [20.0, np.nan, 28.0, np.nan, 21.0],
            "temp_min_c": [10.0, 6.0, np.nan, np.nan, 11.0],
            "temp_midrange_c": [15.0, np.nan, np.nan, np.nan, 16.0],
            "precip_mm": [10.0, 35.0, 0.0, 2.0, 5.0],
            "is_trace": [False] * 5,
            "is_repeat": [False, True, True, True, False],
            "is_precip_not_recorded": [False, False, False, False, True],
            "is_imputed": [False] * 5,
            "is_modelled": [False, True, True, True, False],
            "is_precip_modelled": [False, True, True, True, False],
            "om_wind_gusts_max_kmh": [30.0, 72.0, 20.0, 25.0, 15.0],
            "om_surface_pressure_min_hpa": [1010.0, 988.0, 1020.0, 1018.0, 1022.0],
            "om_summary": ["", "Heavy rain", "", "", ""],
        }
    )
    # Observed-only excludes modelled rainfall day (35.0 mm on 2 Jun).
    assert rc.rain_record_valid_mask(df, use_modelled_gaps=False).tolist() == [
        True,
        False,
        False,
        False,
        False,
    ]
    assert rc.rain_record_valid_mask(df, use_modelled_gaps=True).tolist() == [
        True,
        True,
        True,
        True,
        False,
    ]
    obs_top = rc.compute_top_records(
        df, pd.DataFrame(), level="days", metric="precip_mm", top_n=2, use_modelled_gaps=False
    )
    assert [r["value"] for r in obs_top] == [10.0]
    assert obs_top[0]["is_modelled"] is False

    mod_top = rc.compute_top_records(
        df, pd.DataFrame(), level="days", metric="precip_mm", top_n=2, use_modelled_gaps=True
    )
    assert [r["value"] for r in mod_top] == [35.0, 10.0]
    assert mod_top[0]["is_modelled"] is True
    assert mod_top[1]["is_modelled"] is False

    # Day ranks include modelled rainfall when opted in, omitted when observed-only.
    obs_ranks = rc.compute_day_ranks(date(2024, 6, 2), df, use_modelled_gaps=False)
    assert obs_ranks["precip_mm"]["all_time"]["rank_high"] is None
    mod_ranks = rc.compute_day_ranks(date(2024, 6, 2), df, use_modelled_gaps=True)
    assert mod_ranks["precip_mm"]["all_time"]["rank_high"] == 1

    # Biggest storms include modelled rainfall when opted in and flag is_modelled.
    obs_storms = rc.find_biggest_storms(df, top_n=2, use_modelled_gaps=False)
    assert [s["precip_mm"] for s in obs_storms] == [10.0]
    assert obs_storms[0]["is_modelled"] is False

    mod_storms = rc.find_biggest_storms(df, top_n=2, use_modelled_gaps=True)
    assert [s["precip_mm"] for s in mod_storms] == [35.0, 10.0]
    assert mod_storms[0]["is_modelled"] is True
    assert mod_storms[1]["is_modelled"] is False


def test_annual_extreme_temp_mask_and_top_records_years() -> None:
    rows: list[dict[str, object]] = []
    # Full 2018 with a within-year away-span anchor holding the annual minimum (-7.8 C).
    for d in pd.date_range("2018-01-01", "2018-12-31", freq="D"):
        is_anchor = d == pd.Timestamp("2018-02-23")
        is_cont = pd.Timestamp("2018-02-24") <= d <= pd.Timestamp("2018-02-25")
        rows.append(
            {
                "date": d,
                "year": 2018,
                "month": int(d.month),
                "day": int(d.day),
                "temp_max_c": 26.0 if d == pd.Timestamp("2018-07-01") else 15.0,
                "temp_min_c": -7.8 if is_anchor else (np.nan if is_cont else -3.3),
                "temp_midrange_c": 10.0 if not is_cont else np.nan,
                "precip_mm": 1.0,
                "is_repeat": is_anchor or is_cont,
                "is_precip_not_recorded": False,
                "qc_flag": "repeat_entry" if (is_anchor or is_cont) else "ok",
            }
        )
    # Partial 2019 (only Jan–Feb) with a swapped reading and a cross-year away span starting Dec 31.
    for d in pd.date_range("2019-01-01", "2019-01-10", freq="D"):
        is_swap = d == pd.Timestamp("2019-01-05")
        rows.append(
            {
                "date": d,
                "year": 2019,
                "month": 1,
                "day": int(d.day),
                "temp_max_c": 42.0 if is_swap else 12.0,
                "temp_min_c": -2.0,
                "temp_midrange_c": 5.0,
                "precip_mm": 0.5,
                "is_repeat": False,
                "is_precip_not_recorded": False,
                "qc_flag": "temp_swapped" if is_swap else "ok",
            }
        )
    for d, tmin in [
        (pd.Timestamp("2019-12-31"), -12.0),
        (pd.Timestamp("2020-01-01"), np.nan),
    ]:
        rows.append(
            {
                "date": d,
                "year": int(d.year),
                "month": int(d.month),
                "day": int(d.day),
                "temp_max_c": 8.0 if pd.notna(tmin) else np.nan,
                "temp_min_c": tmin,
                "temp_midrange_c": np.nan,
                "precip_mm": 0.0,
                "is_repeat": True,
                "is_precip_not_recorded": False,
                "qc_flag": "repeat_entry",
            }
        )
    daily = pd.DataFrame(rows)
    # Force 2018 to fail passes_temp_year (only 8 passing months) while remaining complete.
    monthly = pd.DataFrame(
        [
            {
                "year_month": f"2018-{m:02d}",
                "year": 2018,
                "month": m,
                "passes_temp_gate": m <= 8,
                "passes_precip_gate": True,
            }
            for m in range(1, 13)
        ]
    )

    ann = rc.compute_annual_summary(daily, monthly, use_gap_fill=False).set_index("year")
    assert not bool(ann.loc[2018, "passes_temp_year"])
    # Within-year holiday anchor (-7.8 C) is included in annual min, NOT in frost_days count.
    assert float(ann.loc[2018, "temp_min_c"]) == pytest.approx(-7.8)
    assert float(ann.loc[2018, "temp_max_c"]) == pytest.approx(26.0)
    assert int(ann.loc[2018, "frost_days"]) == 362
    # Swapped row (42.0 C) and cross-year span (-12.0 C) are excluded in observed-only mode.
    assert float(ann.loc[2019, "temp_max_c"]) == pytest.approx(12.0)
    assert float(ann.loc[2019, "temp_min_c"]) == pytest.approx(-2.0)

    # Gap-fill mode includes swapped and cross-year rows.
    ann_gf = rc.compute_annual_summary(daily, monthly, use_gap_fill=True).set_index("year")
    assert float(ann_gf.loc[2019, "temp_max_c"]) == pytest.approx(42.0)
    assert float(ann_gf.loc[2019, "temp_min_c"]) == pytest.approx(-12.0)

    # compute_top_records at year level ignores passes_temp_year for single extremes,
    # but keeps it for averages (temp_midrange_c).
    top_max = rc.compute_top_records(
        daily, monthly, level="years", metric="temp_max_c", ascending=False, top_n=5
    )
    assert [r["year"] for r in top_max] == [2018, 2019]
    top_min = rc.compute_top_records(
        daily, monthly, level="years", metric="temp_min_c", ascending=True, top_n=5
    )
    assert top_min[0]["year"] == 2018 and top_min[0]["value"] == pytest.approx(-7.8)
    top_mid = rc.compute_top_records(
        daily, monthly, level="years", metric="temp_midrange_c", ascending=False, top_n=5
    )
    assert top_mid == []

    # wet_days must use passes_rain_year (2018 has 12 rain-passing months, 8 temp-passing).
    top_wet = rc.compute_top_records(
        daily, monthly, level="years", metric="wet_days", ascending=False, top_n=5
    )
    assert [r["year"] for r in top_wet] == [2018]


def test_pass3_record_context_edge_cases() -> None:
    # Empty target year returns consistent baseline schema.
    empty = pd.DataFrame(
        {
            "date": pd.to_datetime(["2020-01-01"]),
            "year": [2020],
            "month": [1],
            "day": [1],
            "temp_max_c": [10.0],
            "temp_min_c": [2.0],
            "temp_midrange_c": [6.0],
            "precip_mm": [0.0],
            "is_repeat": [False],
            "is_trace": [False],
            "is_precip_not_recorded": [False],
            "qc_flag": ["ok"],
        }
    )
    pb = rc.compute_partial_year_baseline(empty, 2025)
    assert "wet_days_mean" in pb and pb["wet_days_mean"] is None
    assert "frost_days_mean" in pb and pb["frost_days_mean"] is None

    # Cold snap treats single-column NaN as a gap when the other column is not cold enough.
    snap_df = pd.DataFrame(
        {
            "date": pd.to_datetime(
                ["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]
            ),
            "year": [2024] * 5,
            "month": [1] * 5,
            "day": [1, 2, 3, 4, 5],
            "temp_max_c": [1.0, 1.0, 5.0, 1.0, 1.0],
            "temp_min_c": [-3.0, -3.0, np.nan, -3.0, -3.0],
            "is_repeat": [False] * 5,
            "qc_flag": ["ok"] * 5,
        }
    )
    snaps = rc.find_temperature_spells(snap_df, mode="cold_snap", top_n=5)
    assert len(snaps) == 2
    assert all(s.borders_gap for s in snaps)

    # Gap-filled monthly records require full non-NaN day count, not just row count.
    jan_dates = pd.date_range("2024-01-01", "2024-01-31", freq="D")
    sparse_jan = pd.DataFrame(
        {
            "date": jan_dates,
            "year": 2024,
            "month": 1,
            "day": jan_dates.day,
            "temp_max_c": [20.0] + [np.nan] * 30,
            "temp_min_c": [10.0] + [np.nan] * 30,
            "temp_midrange_c": [15.0] + [np.nan] * 30,
            "precip_mm": [5.0] + [np.nan] * 30,
            "is_repeat": False,
            "is_trace": False,
            "is_precip_not_recorded": False,
            "is_imputed": True,
            "qc_flag": "ok",
        }
    )
    assert (
        rc.compute_top_records(
            sparse_jan,
            pd.DataFrame(),
            level="months",
            metric="precip_mm",
            ascending=False,
            use_gap_fill=True,
        )
        == []
    )
    # Gap-filled annual record propagates is_imputed=True when any day in the year is imputed.
    year_dates = pd.date_range("2024-01-01", "2024-12-31", freq="D")
    imp_year = pd.DataFrame(
        {
            "date": year_dates,
            "year": 2024,
            "month": year_dates.month,
            "day": year_dates.day,
            "temp_max_c": 15.0,
            "temp_min_c": 5.0,
            "temp_midrange_c": 10.0,
            "precip_mm": 1.0,
            "is_repeat": False,
            "is_trace": False,
            "is_precip_not_recorded": False,
            "is_imputed": [True] + [False] * (len(year_dates) - 1),
            "qc_flag": "ok",
        }
    )
    top_yr = rc.compute_top_records(
        imp_year,
        pd.DataFrame(),
        level="years",
        metric="temp_midrange_c",
        ascending=False,
        use_gap_fill=True,
    )
    assert len(top_yr) == 1 and top_yr[0]["is_imputed"] is True


def test_top_records_oldest_first_competition_ranking() -> None:
    tie_df = pd.DataFrame(
        {
            "date": pd.to_datetime(["2022-07-01", "2019-07-01", "2024-07-01"]),
            "year": [2022, 2019, 2024],
            "month": [7, 7, 7],
            "day": [1, 1, 1],
            "temp_max_c": [30.0, 30.0, 28.0],
            "temp_min_c": [15.0, 15.0, 14.0],
            "temp_midrange_c": [22.5, 22.5, 21.0],
            "precip_mm": [10.0, 10.0, 5.0],
            "is_repeat": [False, False, False],
            "is_trace": [False, False, False],
            "is_precip_not_recorded": [False, False, False],
            "qc_flag": ["ok", "ok", "ok"],
        }
    )
    top_days = rc.compute_top_records(
        tie_df, pd.DataFrame(), level="days", metric="temp_max_c", ascending=False, top_n=5
    )
    assert [r["year"] for r in top_days] == [2019, 2022, 2024]
    assert [r["rank"] for r in top_days] == [1, 1, 3]

    storms = rc.find_biggest_storms(tie_df, top_n=5)
    assert [r["date"].year for r in storms] == [2019, 2022, 2024]
    assert [r["rank"] for r in storms] == [1, 1, 3]


def test_find_away_spans_ignores_nan_explicit_span_cols() -> None:
    df = pd.DataFrame(
        {
            "date": pd.to_datetime(["2024-08-01", "2024-08-02", "2024-08-03"]),
            "temp_max_c": [24.0, np.nan, np.nan],
            "temp_min_c": [12.0, np.nan, np.nan],
            "precip_mm": [0.0, 0.0, 0.0],
            "is_repeat": [True, True, True],
            "away_span_start": [np.nan, None, np.nan],
            "away_span_end": [np.nan, None, np.nan],
        }
    )
    spans = rc.find_away_spans(df)
    assert len(spans) == 1
    assert spans[0].days == 3


def test_cold_snap_modelled_gaps_accepts_tmax_only_modelled_day() -> None:
    df = pd.DataFrame(
        {
            "date": pd.to_datetime(["2024-01-10", "2024-01-11"]),
            "temp_max_c": [1.0, 1.5],
            "temp_min_c": [-3.0, np.nan],
            "is_repeat": [False, True],
            "is_tmax_modelled": [False, True],
            "is_tmin_modelled": [False, False],
            "is_temp_modelled": [False, True],
            "qc_flag": ["ok", "ok"],
        }
    )
    snaps = rc.find_temperature_spells(df, mode="cold_snap", use_modelled_gaps=True, top_n=5)
    assert len(snaps) == 1
    assert snaps[0].days == 2


def test_format_rank_percent_and_closer_extreme() -> None:
    assert rc.format_rank_percent(1, 15197) == "< 1%"
    assert rc.format_rank_percent(1, 100) == "1%"
    assert rc.format_rank_percent(28, 100) == "28%"
    assert rc.format_rank_percent(0, 100) == ""
    assert rc.pick_closer_extreme(2, 40, "wettest", "driest") == ("wettest", 2)
    assert rc.pick_closer_extreme(40, 2, "wettest", "driest") == ("driest", 2)
    assert rc.pick_closer_extreme(5, 5, "warmest", "coolest") == ("warmest", 5)


def test_compute_day_baseline_leap_fallback_and_validity() -> None:
    df = pd.DataFrame(
        {
            "date": pd.to_datetime(["1995-03-01", "2000-03-01", "2020-03-01", "2024-02-29"]),
            "year": [1995, 2000, 2020, 2024],
            "month": [3, 3, 3, 2],
            "day": [1, 1, 1, 29],
            "temp_max_c": [10.0, 12.0, 20.0, 14.0],
            "temp_min_c": [2.0, 4.0, 6.0, 3.0],
            "temp_midrange_c": [6.0, 8.0, 13.0, 8.5],
            "precip_mm": [0.0, 4.0, 2.0, 5.0],
            "is_repeat": [False, False, True, False],
            "is_precip_not_recorded": [False, False, False, False],
            "is_precip_modelled": [False, False, False, False],
            "qc_flag": ["ok", "ok", "ok", "ok"],
        }
    )
    base = rc.compute_day_baseline(date(2024, 2, 29), df)
    assert base["is_leap_fallback"] is True
    assert base["temp_valid_years"] == 2
    assert base["temp_max_mean_c"] == pytest.approx(11.0)
    assert base["temp_min_mean_c"] == pytest.approx(3.0)
    assert base["temp_mid_mean_c"] == pytest.approx(7.0)
    assert base["precip_valid_years"] == 2
    assert base["precip_mean_mm"] == pytest.approx(2.0)


def test_compute_month_ranks_full_and_year_ranks() -> None:
    monthly = pd.DataFrame(
        {
            "year": [2020, 2021, 2022, 2020, 2021],
            "month": [6, 6, 6, 1, 1],
            "precip_sum_mm": [50.0, 120.0, 30.0, 150.0, 80.0],
            "temp_midrange_mean_c": [15.0, 16.5, 14.0, 5.0, 4.0],
            "passes_precip_gate": [True, True, False, True, True],
            "passes_temp_gate": [True, True, True, True, True],
        }
    )
    mr = rc.compute_month_ranks_full(2021, 6, monthly)
    assert mr["precip_sum_mm"]["eligible"] is True
    assert mr["precip_sum_mm"]["same_month"]["rank_high"] == 1
    assert mr["precip_sum_mm"]["same_month"]["n"] == 2
    assert mr["precip_sum_mm"]["all_time"]["rank_high"] == 2
    assert mr["precip_sum_mm"]["all_time"]["n"] == 4

    mr_inc = rc.compute_month_ranks_full(2022, 6, monthly)
    assert mr_inc["precip_sum_mm"]["eligible"] is False
    assert mr_inc["temp_midrange_mean_c"]["eligible"] is True

    # Build two complete years + one partial year for compute_year_ranks.
    dates_2020 = pd.date_range("2020-01-01", "2020-12-31", freq="D")
    dates_2021 = pd.date_range("2021-01-01", "2021-12-31", freq="D")
    dates_2022 = pd.date_range("2022-01-01", "2022-06-30", freq="D")
    all_dates = dates_2020.tolist() + dates_2021.tolist() + dates_2022.tolist()
    daily = pd.DataFrame(
        {
            "date": all_dates,
            "year": [d.year for d in all_dates],
            "month": [d.month for d in all_dates],
            "day": [d.day for d in all_dates],
            "temp_max_c": [12.0 if d.year == 2020 else 15.0 for d in all_dates],
            "temp_min_c": [4.0 if d.year == 2020 else 6.0 for d in all_dates],
            "temp_midrange_c": [8.0 if d.year == 2020 else 10.5 for d in all_dates],
            "precip_mm": [2.0 if d.year == 2020 else 1.0 for d in all_dates],
            "is_repeat": [False] * len(all_dates),
            "is_precip_not_recorded": [False] * len(all_dates),
            "qc_flag": ["ok"] * len(all_dates),
        }
    )
    m_rows = []
    for y in (2020, 2021):
        for m in range(1, 13):
            m_rows.append(
                {
                    "year": y,
                    "month": m,
                    "passes_temp_gate": True,
                    "passes_precip_gate": True,
                }
            )
    for m in range(1, 7):
        m_rows.append(
            {"year": 2022, "month": m, "passes_temp_gate": True, "passes_precip_gate": True}
        )
    mdf = pd.DataFrame(m_rows)

    yr_2020 = rc.compute_year_ranks(2020, daily, mdf)
    assert yr_2020["precip_mm"]["eligible"] is True
    assert yr_2020["precip_mm"]["rank_high"] == 1
    assert yr_2020["precip_mm"]["n"] == 2
    assert yr_2020["temp_midrange_c"]["rank_low"] == 1

    yr_2022 = rc.compute_year_ranks(2022, daily, mdf)
    assert yr_2022["precip_mm"]["eligible"] is False
    assert yr_2022["temp_midrange_c"]["eligible"] is False

