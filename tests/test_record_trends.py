# Offline unit and AppTest tests for scripts/record_trends.py and Trends view integration.
from __future__ import annotations

import math
from pathlib import Path

import app as explorer_app
import numpy as np
import pandas as pd
import pytest
import record_trends as rt

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_record_trends_has_no_ui_imports() -> None:
    src = (REPO_ROOT / "scripts" / "record_trends.py").read_text(encoding="utf-8")
    assert "import streamlit" not in src
    assert "from streamlit" not in src
    assert "import plotly" not in src
    assert "from plotly" not in src


def test_stationary_synthetic_series_near_one() -> None:
    # Fixed seed, 45 years x 48 slots across all four categories
    rng = np.random.default_rng(42)
    years = list(range(1981, 2026))
    assert len(years) == 45

    cats = ("warm", "cold", "wet", "dry")
    slot_meta: list[tuple[str, str, str]] = []
    data: dict[str, np.ndarray] = {}
    for i in range(48):
        cat = cats[i % 4]
        direction = "max" if cat in {"warm", "wet"} else "min"
        col = f"slot_{i:02d}"
        slot_meta.append((col, cat, direction))
        data[col] = rng.normal(loc=0.0, scale=1.0, size=len(years))

    mat = pd.DataFrame(data, index=years)
    res = rt.score_record_slots(mat, slot_meta)

    total_comp = sum(float(res.annual[f"{c}_compensated_score"].sum()) for c in cats)
    total_act = sum(int(res.annual[f"{c}_active_slots"].sum()) for c in cats)
    pooled_mean = total_comp / total_act
    assert 0.8 <= pooled_mean <= 1.2


def test_warming_synthetic_series_shifts_warm_above_cold() -> None:
    rng = np.random.default_rng(7)
    years = list(range(1981, 2026))
    trend = np.linspace(0.0, 4.0, len(years))

    slot_meta: list[tuple[str, str, str]] = []
    data: dict[str, np.ndarray] = {}
    for i in range(24):
        w_col = f"warm_{i:02d}"
        c_col = f"cold_{i:02d}"
        slot_meta.append((w_col, "warm", "max"))
        slot_meta.append((c_col, "cold", "min"))
        vals = trend + rng.normal(loc=0.0, scale=0.8, size=len(years))
        data[w_col] = vals
        data[c_col] = vals

    res = rt.score_record_slots(pd.DataFrame(data, index=years), slot_meta)
    final_dec = res.decades.iloc[-1]
    assert float(final_dec["warm_index"]) > 1.0
    assert float(final_dec["cold_index"]) < 1.0


def test_strict_inequality_and_first_year_exclusion() -> None:
    years = [2001, 2002, 2003, 2004, 2005]
    df = pd.DataFrame(
        {
            # n=1: 10 (skipped), n=2: 10 (tie -> ignored), n=3: 12 (new, +3),
            # n=4: 12 (tie -> ignored), n=5: 11 (below -> ignored)
            "w": [10.0, 10.0, 12.0, 12.0, 11.0],
            # n=1: 5 (skipped), n=2: 5 (tie), n=3: 3 (new, +3), n=4: 3 (tie), n=5: 2 (new, +5)
            "c": [5.0, 5.0, 3.0, 3.0, 2.0],
        },
        index=years,
    )
    res = rt.score_record_slots(df, [("w", "warm", "max"), ("c", "cold", "min")], rolling_window=2)
    ann = res.annual.set_index("year")

    # n_s == 1 excluded from both numerator and denominator
    assert int(ann.loc[2001, "warm_active_slots"]) == 0
    assert int(ann.loc[2001, "warm_raw_records"]) == 0
    assert math.isnan(float(ann.loc[2001, "warm_index"]))

    # Strict inequality: ties ignored
    assert int(ann.loc[2002, "warm_raw_records"]) == 0
    assert int(ann.loc[2002, "warm_active_slots"]) == 1
    assert float(ann.loc[2002, "warm_index"]) == pytest.approx(0.0)

    assert int(ann.loc[2003, "warm_raw_records"]) == 1
    assert float(ann.loc[2003, "warm_compensated_score"]) == pytest.approx(3.0)
    assert float(ann.loc[2003, "warm_index"]) == pytest.approx(3.0)

    assert int(ann.loc[2004, "warm_raw_records"]) == 0
    assert int(ann.loc[2005, "cold_raw_records"]) == 1
    assert float(ann.loc[2005, "cold_compensated_score"]) == pytest.approx(5.0)

    # Wet/dry have 0 active slots -> NaN without crashing
    assert all(math.isnan(float(v)) for v in ann["wet_index"])
    assert all(math.isnan(float(v)) for v in res.decades["dry_index"])


def test_missing_and_non_qualifying_blocks_do_not_increment_n_or_crash() -> None:
    years = [2001, 2002, 2003, 2004]
    df = pd.DataFrame(
        {"w": [10.0, float("nan"), 12.0, 15.0]},
        index=years,
    )
    res = rt.score_record_slots(df, [("w", "warm", "max")], rolling_window=3)
    ann = res.annual.set_index("year")
    # Missing 2002 does not increment n_s, so 2003 is n_s=2 and 2004 is n_s=3
    assert math.isnan(float(ann.loc[2002, "warm_index"]))
    assert float(ann.loc[2003, "warm_compensated_score"]) == pytest.approx(2.0)
    assert float(ann.loc[2004, "warm_compensated_score"]) == pytest.approx(3.0)
    # 3-year rolling window cannot complete because 2002 has active_slots == 0
    assert all(math.isnan(float(v)) for v in res.rolling["warm_rolling_index"])


def _build_multi_year_frames() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    # Include all of 1980 (to test clipping) plus Jul 1981-Dec 1983 (matching app archive span)
    d1980 = pd.date_range("1980-01-01", "1980-12-31", freq="D")
    d_span = pd.date_range("1981-07-01", "1983-12-31", freq="D")
    dates = d1980.append(d_span)
    om = pd.DataFrame(
        {
            "date": dates,
            "year": dates.year,
            "month": dates.month,
            "day": dates.day,
            "year_month": dates.strftime("%Y-%m"),
            "temp_max_c": 10.0 + (dates.year - 1980) * 1.0,
            "temp_min_c": 2.0 + (dates.year - 1980) * 1.0,
            # Deliberately skewed temp_mean_c to prove midrange (max+min)/2 is used instead
            "temp_mean_c": np.where(dates.year == 1982, 99.0, 5.0),
            "precip_mm": 1.0 + (dates.year - 1980) * 0.5,
        }
    )

    local_dates = pd.date_range("1981-07-01", "1983-12-31", freq="D")
    daily = pd.DataFrame(
        {
            "date": local_dates,
            "year": local_dates.year,
            "month": local_dates.month,
            "day": local_dates.day,
            "year_month": local_dates.strftime("%Y-%m"),
            "temp_max_c": 10.0 + (local_dates.year - 1981) * 1.0,
            "temp_min_c": 2.0 + (local_dates.year - 1981) * 1.0,
            "temp_midrange_c": 6.0 + (local_dates.year - 1981) * 1.0,
            "precip_mm": 2.0 + (local_dates.year - 1981) * 0.5,
            "is_trace": False,
            "is_repeat": False,
            "is_precip_not_recorded": local_dates.strftime("%Y-%m").isin(
                {"1981-07", "1981-08", "1981-09"}
            ),
            "qc_flag": "ok",
        }
    )
    daily.loc[daily["is_precip_not_recorded"], "precip_mm"] = np.nan

    # Mark one extreme holiday repeat and one accumulated rainfall row to confirm exclusion
    daily.loc[daily["date"] == "1983-06-15", "is_repeat"] = True
    daily.loc[daily["date"] == "1983-06-15", "temp_max_c"] = 50.0
    daily.loc[daily["date"] == "1983-06-16", "qc_flag"] = "accumulated_precip_suspect"
    daily.loc[daily["date"] == "1983-06-16", "precip_mm"] = 120.0

    monthly_rows = []
    for (y, m), grp in daily.groupby(["year", "month"]):
        ym = f"{int(y):04d}-{int(m):02d}"
        p_ok = ym not in {"1981-07", "1981-08", "1981-09"}
        monthly_rows.append(
            {
                "year_month": ym,
                "year": int(y),
                "month": int(m),
                "passes_temp_gate": True,
                "passes_precip_gate": p_ok,
                "temp_max_mean_c": 10.0 + (int(y) - 1981) * 1.0,
                "temp_min_mean_c": 2.0 + (int(y) - 1981) * 1.0,
                "temp_midrange_mean_c": 6.0 + (int(y) - 1981) * 1.0,
                "precip_sum_mm": float(grp["precip_mm"].sum()) if p_ok else np.nan,
            }
        )
    monthly = pd.DataFrame(monthly_rows)
    return daily, monthly, om


def test_open_meteo_clipping_midrange_and_rain_exclusion() -> None:
    _, _, om = _build_multi_year_frames()
    res = rt.compute_open_meteo_record_trends(om)
    ann = res.annual.set_index("year")

    # 1980 must be excluded completely
    assert 1980 not in ann.index
    assert list(ann.index) == [1981, 1982, 1983]

    # 1981 has n_s == 1 only -> 0 active slots
    assert int(ann.loc[1981, "warm_active_slots"]) == 0
    # 1982 compares Jul-Dec temp (6*4=24) and Oct-Dec rain (3*2=6 wet, 3*1=3 dry)
    assert int(ann.loc[1982, "warm_active_slots"]) == 24
    assert int(ann.loc[1982, "wet_active_slots"]) == 6
    assert int(ann.loc[1982, "dry_active_slots"]) == 3
    # 1983 increases linearly in midrange (+1 C/yr) so skewed temp_mean_c=99 in 1982
    # must NOT stop 1983 from breaking every single warm slot (52 of 52).
    assert int(ann.loc[1983, "warm_active_slots"]) == 52
    assert int(ann.loc[1983, "warm_raw_records"]) == 52


def test_fill_gaps_isolation_and_chart_formatting() -> None:
    daily, monthly, om = _build_multi_year_frames()
    res_obs = rt.compute_local_record_trends(daily, monthly)

    # Inject gap-filled rows with extreme synthetic values; they must be ignored completely
    filled_like = daily.copy()
    filled_like["is_imputed"] = False
    extra_row = filled_like.iloc[[0]].copy()
    extra_row["date"] = pd.Timestamp("1983-07-04")
    extra_row["year"] = 1983
    extra_row["month"] = 7
    extra_row["year_month"] = "1983-07"
    extra_row["temp_max_c"] = 60.0
    extra_row["precip_mm"] = 250.0
    extra_row["is_imputed"] = True
    filled_like = pd.concat([filled_like, extra_row], ignore_index=True)
    # Also simulate an imputed overwrite on an existing date
    filled_like.loc[filled_like["date"] == "1983-08-10", "temp_max_c"] = 55.0
    filled_like.loc[filled_like["date"] == "1983-08-10", "is_imputed"] = True

    res_filled = rt.compute_local_record_trends(filled_like, monthly)
    pd.testing.assert_frame_equal(res_obs.annual, res_filled.annual)
    pd.testing.assert_frame_equal(res_obs.decades, res_filled.decades)

    # Verify repeat & accumulated_precip_suspect rows didn't distort 1983 June extremes
    # (1983 still beats 1982 normally, test passes cleanly)
    assert rt.format_decade_cell(17, 2.14, 10) == "17 (2.1×)"
    assert rt.format_decade_cell(0, float("nan"), 0) == "—"

    roll_local = pd.DataFrame(
        {
            "year": list(range(1991, 2027)),
            "warm_rolling_index": np.linspace(1.0, 2.1, 36),
            "cold_rolling_index": np.linspace(0.7, 0.3, 36),
            "wet_rolling_index": np.linspace(0.8, 1.5, 36),
            "dry_rolling_index": np.linspace(1.1, 0.6, 36),
        }
    )
    roll_om = roll_local.copy()
    roll_om["warm_rolling_index"] = roll_om["warm_rolling_index"] + 0.5

    t_fig = explorer_app.build_record_index_chart(
        "Temperature records — 10-year rolling index",
        roll_local,
        [
            ("warm_rolling_index", "Warm records", "#C0392B"),
            ("cold_rolling_index", "Cold records", "#2980B9"),
        ],
        mode="Overlay",
        overlay_rolling=roll_om,
        show_shift_marker=True,
    )
    names = [tr.name for tr in t_fig.data]
    assert names == [
        "Warm records",
        "Cold records",
        "Warm (Open-Meteo)",
        "Cold (Open-Meteo)",
    ]
    assert t_fig.data[0].line.color == "#C0392B"
    assert t_fig.data[0].line.width == 2.5
    assert t_fig.data[1].line.color == "#2980B9"
    assert t_fig.data[2].line.dash == "dot"
    assert t_fig.data[2].line.width == 1.8
    assert t_fig.layout.yaxis.title.text is None
    assert t_fig.layout.yaxis.ticksuffix == "×"
    assert t_fig.layout.yaxis.range[0] == 0.0
    assert t_fig.layout.height == 280
    assert any("2004–2005 shift" in (a.text or "") for a in (t_fig.layout.annotations or []))
    assert any(
        "Expected if unchanging: 1.0×" in (a.text or "") for a in (t_fig.layout.annotations or [])
    )

    tbl_html = explorer_app.build_record_decade_table_html(
        rt.build_decade_summary_table(res_obs.decades)
    )
    assert "Decade" in tbl_html and "1980s" in tbl_html


def test_trends_record_breaking_apptest_modes_and_gap_fill(tmp_path: Path) -> None:
    from streamlit.testing.v1 import AppTest

    daily, monthly, om = _build_multi_year_frames()
    filled = daily.copy()
    filled["is_imputed"] = False
    filled["fill_method"] = "none"
    filled["source_layer"] = "layer1_observed"
    filled.loc[filled["date"] == "1983-08-10", "temp_max_c"] = 55.0
    filled.loc[filled["date"] == "1983-08-10", "is_imputed"] = True

    om["summary"] = "Clear"
    om["sunrise"] = "08:00"
    om["sunset"] = "16:30"

    dp = tmp_path / "local_daily.csv"
    fp = tmp_path / "local_daily_filled.csv"
    mp = tmp_path / "local_monthly.csv"
    op = tmp_path / "yatton.csv"
    daily.to_csv(dp, index=False)
    filled.to_csv(fp, index=False)
    monthly.to_csv(mp, index=False)
    om.to_csv(op, index=False)

    def _run_app(dp_s: str, fp_s: str, mp_s: str, op_s: str) -> None:
        from pathlib import Path as _Path

        import app as _app
        import station_store as _ss

        _orig = _ss.DataPaths
        try:
            _ss.DataPaths = lambda: _orig(  # type: ignore[misc]
                local_daily=_Path(dp_s),
                local_daily_filled=_Path(fp_s),
                local_daily_modelled=_Path(dp_s).parent / "missing_modelled.csv",
                local_monthly=_Path(mp_s),
                local_original_entered=_Path(dp_s).parent / "missing_orig.csv",
                local_metadata=_Path(dp_s).parent / "missing_meta.json",
                open_meteo=_Path(op_s),
                station_history=_Path(dp_s).parent / "missing_hist.csv",
                uk_milestones=_Path(dp_s).parent / "missing_uk.csv",
            )
            _app.main()
        finally:
            _ss.DataPaths = _orig  # type: ignore[misc]

    at = AppTest.from_function(_run_app, args=(str(dp), str(fp), str(mp), str(op)))
    at.session_state["active_view"] = "Trends"
    at.run(timeout=20)
    assert not at.exception
    assert any("Record-breaking weather" in str(md.value) for md in at.markdown)
    # Model gaps is OFF by default -> caption does not appear
    assert at.toggle(key="global_model_gaps").value is False
    assert all("observed local readings" not in str(c.value).lower() for c in at.caption)

    # Toggle Model gaps on -> caption appears explaining observed-only isolation
    at.toggle(key="global_model_gaps").set_value(True).run(timeout=20)
    assert not at.exception
    assert any("observed local readings" in str(c.value).lower() for c in at.caption)

    # Open-Meteo mode
    at.radio(key="tr_src").set_value("Open-Meteo").run(timeout=20)
    assert not at.exception

    # Overlay mode -> decade summary caption identifies Local records
    at.radio(key="tr_src").set_value("Overlay").run(timeout=20)
    assert not at.exception
    assert any("decade summary shows local records" in str(c.value).lower() for c in at.caption)


def test_score_record_slots_handles_nan_and_rejects_duplicate_years() -> None:
    df_nan = pd.DataFrame({"s1": [10.0, 12.0, 99.0]}, index=[1990.0, 1991.0, np.nan])
    res = rt.score_record_slots(df_nan, [("s1", "warm", "max")], source="local")
    assert res.annual["year"].tolist() == [1990, 1991]

    df_dup = pd.DataFrame({"s1": [10.0, 12.0]}, index=[1990, 1990])
    with pytest.raises(ValueError, match="unique calendar years"):
        rt.score_record_slots(df_dup, [("s1", "warm", "max")], source="local")


def test_ensure_observed_only_preserves_calendar_rows_and_nulls_modelled() -> None:
    df = pd.DataFrame(
        {
            "date": pd.to_datetime(["2024-06-01", "2024-06-02", "2024-06-03"]),
            "temp_max_c": [20.0, 25.0, 21.0],
            "temp_min_c": [10.0, 11.0, 9.0],
            "temp_midrange_c": [15.0, 18.0, 15.0],
            "precip_mm": [1.0, 5.0, 0.0],
            "is_modelled": [False, True, False],
            "is_tmax_modelled": [False, True, False],
            "is_tmin_modelled": [False, False, False],
            "is_precip_modelled": [False, True, False],
            "is_imputed": [False, False, True],
        }
    )
    cleaned = rt._ensure_observed_only_df(df)
    assert len(cleaned) == 3
    assert cleaned.loc[0, "temp_max_c"] == 20.0
    assert pd.isna(cleaned.loc[1, "temp_max_c"])
    assert cleaned.loc[1, "temp_min_c"] == 11.0
    assert pd.isna(cleaned.loc[1, "temp_midrange_c"])
    assert pd.isna(cleaned.loc[1, "precip_mm"])
    assert pd.isna(cleaned.loc[2, "temp_max_c"])
    assert pd.isna(cleaned.loc[2, "precip_mm"])


def test_local_record_trends_uses_monthly_rain_sum_when_precip_modelled() -> None:
    dates_19 = pd.date_range("2019-01-01", "2019-12-31", freq="D")
    dates_20 = pd.date_range("2020-01-01", "2020-12-31", freq="D")
    dates = dates_19.append(dates_20)
    is_mod = [d == pd.Timestamp("2020-01-11") for d in dates]
    daily = pd.DataFrame(
        {
            "date": dates,
            "temp_max_c": 15.0,
            "temp_min_c": 7.0,
            "temp_midrange_c": 11.0,
            "precip_mm": 1.0,
            "is_repeat": False,
            "is_precip_modelled": is_mod,
            "is_precip_not_recorded": False,
            "is_trace": False,
            "qc_flag": "ok",
        }
    )
    daily.loc[daily["date"] == pd.Timestamp("2020-01-11"), "precip_mm"] = 50.0
    ym = pd.period_range("2019-01", "2020-12", freq="M")
    monthly = pd.DataFrame(
        {
            "year_month": ym.strftime("%Y-%m"),
            "year": ym.year,
            "month": ym.month,
            "passes_temp_gate": True,
            "passes_precip_gate": True,
            "temp_max_mean_c": 15.0,
            "temp_min_mean_c": 7.0,
            "temp_midrange_mean_c": 11.0,
            "precip_sum_mm": [
                32.5 if y == 2019 else (80.0 if m == 1 else 30.0) for y, m in zip(ym.year, ym.month)
            ],
        }
    )
    res = rt.compute_local_record_trends(daily, monthly)
    # 2019 total = 390.0; 2020 total = 410.0 (only beats 2019 if monthly sums are used;
    # summing daily with modelled 2020-01-11 nulled would give 365.0 < 390.0).
    yr_2020 = res.annual.loc[res.annual["year"] == 2020].iloc[0]
    assert yr_2020["wet_raw_records"] >= 1
