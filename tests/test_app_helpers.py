# Offline unit and AppTest tests for scripts/app.py helpers, loaders, and navigation.
from __future__ import annotations

import html
import math
from datetime import date
from pathlib import Path

import app as explorer_app
import numpy as np
import pandas as pd
import pytest
import record_context as rc
import station_store as ss


def _synthetic_daily() -> pd.DataFrame:
    dates = pd.date_range("2025-01-01", "2025-01-10", freq="D")
    return pd.DataFrame(
        {
            "date": dates,
            "year": dates.year,
            "month": dates.month,
            "day": dates.day,
            "temp_max_c": [8.0, 9.0, 7.5, 6.0, 5.0, 8.5, 10.0, 11.0, 9.5, 7.0],
            "temp_min_c": [2.0, 3.0, 1.0, -1.0, -2.0, 2.0, 4.0, 5.0, 3.0, 1.0],
            "temp_midrange_c": [5.0, 6.0, 4.25, 2.5, 1.5, 5.25, 7.0, 8.0, 6.25, 4.0],
            "precip_mm": [0.0, 2.5, 12.0, 0.0, 0.0, 1.2, 5.0, 0.0, 0.0, 3.1],
            "is_trace": [False, False, False, True, False, False, False, False, False, False],
            "is_repeat": [False, False, False, False, True, False, False, False, False, False],
            "is_precip_not_recorded": [
                True,
                False,
                False,
                False,
                False,
                False,
                False,
                False,
                False,
                False,
            ],
            "om_precip_mm": [0.1, 2.0, 11.0, 0.0, 0.0, 1.0, 4.5, 0.0, 0.0, 2.8],
            "om_summary": [
                np.nan,
                "<b>Storm & rain</b>",
                "Overcast",
                "Clear",
                "Clear",
                "Rain",
                "Rain",
                "Cloudy",
                "Cloudy",
                "Showers",
            ],
            "wind_dir_dominant_deg": [225.0] * 10,
        }
    )


def test_build_metric_grid_html_escapes_content() -> None:
    html_out = explorer_app.build_metric_grid_html(
        [
            {
                "label": "Max <temp>",
                "value": '<script>"20" & 1</script>',
                "subtext": "1 Jul <2025>",
            },
            {"label": "Blank sub", "value": "5.0 mm", "subtext": None},
        ],
        columns=0,
    )
    assert "Max &lt;temp&gt;" in html_out
    assert "&lt;script&gt;&quot;20&quot; &amp; 1&lt;/script&gt;" in html_out
    assert "1 Jul &lt;2025&gt;" in html_out
    assert "<script>" not in html_out
    assert "--kpi-cols: 1;" in html_out
    assert explorer_app.build_metric_grid_html([], columns=3) == (
        '<div class="kpi-grid" style="--kpi-cols: 3;"></div>'
    )


def test_figure_builders_smoke() -> None:
    df = _synthetic_daily()
    base_dates = pd.date_range("2000-01-01", "2000-01-10", freq="D")
    base_df = pd.DataFrame(
        {
            "date": base_dates,
            "year": base_dates.year,
            "month": base_dates.month,
            "day": base_dates.day,
            "precip_mm": [1.0] * 10,
            "is_precip_not_recorded": [False] * 10,
        }
    )
    all_df = pd.concat([base_df, df], ignore_index=True)

    cal_fig = explorer_app.build_calendar_heatmap(
        df, 2025, "precip_mm", source="garden", imperial=False
    )
    assert cal_fig.layout.plot_bgcolor == "rgba(0,0,0,0)"
    assert cal_fig.layout.paper_bgcolor == "rgba(0,0,0,0)"
    assert len(cal_fig.data) == 2
    assert cal_fig.data[0].hoverinfo == "skip"
    hover_flat = " ".join(str(x) for row in cal_fig.data[-1].text for x in row if x)
    assert "Rain gauge not yet recording" in hover_flat
    assert "Rainfall: Trace" in hover_flat
    assert "Holiday repeat span" in hover_flat

    # Out-of-year padding cells (e.g. Mon 30 Dec 2024 before Wed 1 Jan 2025) stay transparent.
    assert math.isnan(float(cal_fig.data[0].z[0][0]))
    assert float(cal_fig.data[0].z[2][0]) == pytest.approx(1.0)  # 1 Jan 2025: gauge not recording
    assert math.isnan(float(cal_fig.data[0].z[3][0]))  # 2 Jan 2025: has data

    om_cal = explorer_app.build_calendar_heatmap(
        df, 2025, "precip_mm", source="open_meteo", imperial=False
    )
    om_hover_flat = " ".join(str(x) for row in om_cal.data[-1].text for x in row if x)
    assert "&lt;b&gt;Storm &amp; rain&lt;/b&gt;" in om_hover_flat
    assert "<br>nan" not in om_hover_flat

    rib_fig = explorer_app.build_year_temp_ribbon(df, 2025, imperial=True)
    # Max, Min, plus single legend entry for Away / missing shading (is_repeat row in fixture)
    assert len(rib_fig.data) == 3
    assert any(t.name == "Away / missing" for t in rib_fig.data)
    assert rib_fig.data[0].y[0] == pytest.approx(46.4)  # 8.0 C -> 46.4 F

    cum_fig = explorer_app.build_cumulative_rain_chart(df, all_df, 2025, imperial=False)
    assert len(cum_fig.data) == 3  # 1991-2020 normal, Open-Meteo, 2025 garden

    mat = pd.DataFrame({m: [float(m)] for m in range(1, 13)}, index=[2025])
    m_fig = explorer_app.build_month_by_year_heatmap(mat, "Test", "°C", "RdYlBu_r")
    assert m_fig.layout.plot_bgcolor == "rgba(0,0,0,0)"
    assert m_fig.layout.yaxis.type == "category"
    assert len(m_fig.data) == 1

    mat_missing = mat.copy()
    mat_missing.loc[2025, 3] = float("nan")
    m_fig_missing = explorer_app.build_month_by_year_heatmap(
        mat_missing, "Test", "°C", "RdYlBu_r"
    )
    assert m_fig_missing.layout.plot_bgcolor == "rgba(0,0,0,0)"
    assert len(m_fig_missing.data) == 2
    assert float(m_fig_missing.data[0].z[0][2]) == pytest.approx(1.0)
    assert math.isnan(float(m_fig_missing.data[0].z[0][0]))

    stripes = explorer_app.build_warming_stripes(
        [2003, 2004, 2005, 2006], [-0.5, float("nan"), 0.8, 0.2], show_shift_marker=True
    )
    assert stripes.layout.plot_bgcolor == "rgba(0,0,0,0)"
    assert stripes.layout.xaxis.type == "category"
    assert len(stripes.data) == 2
    assert float(stripes.data[0].z[0][1]) == pytest.approx(1.0)
    assert math.isnan(float(stripes.data[0].z[0][0]))
    assert "Incomplete" in stripes.data[-1].text[0][1]
    assert any("2004–2005 shift" in (a.text or "") for a in (stripes.layout.annotations or []))
    assert not hasattr(explorer_app, "build_wind_rose")

    # Static figure enforcement and global styling checks
    assert explorer_app.STATIC_PLOT_CONFIG["staticPlot"] is True
    assert explorer_app.STATIC_PLOT_CONFIG["displayModeBar"] is False
    static_rib = explorer_app._enforce_static_figure(rib_fig)
    assert static_rib.layout.dragmode is False
    assert static_rib.layout.xaxis.fixedrange is True
    assert static_rib.layout.yaxis.fixedrange is True
    assert static_rib.layout.yaxis.title.text is None
    assert not any(
        (ann.text or "") == "Away" for ann in (rib_fig.layout.annotations or [])
    )

    otd_rain = explorer_app._build_on_this_day_rain_chart(
        df, 1, 1, years=[2024, 2025], imperial=False
    )
    assert "rainfall" in (otd_rain.layout.title.text or "").lower()
    assert otd_rain.layout.yaxis.title.text is None
    assert otd_rain.layout.yaxis.range[0] < 0.0

    # Non-leap years must not be shaded as missing on 29 February.
    leap_df = pd.DataFrame(
        {
            "year": [2024],
            "precip_mm": [2.5],
            "is_trace": [False],
            "is_precip_not_recorded": [False],
        }
    )
    leap_fig = explorer_app._build_on_this_day_rain_chart(
        leap_df, 2, 29, years=[2023, 2024, 2025], imperial=False
    )
    assert not list(leap_fig.layout.shapes or [])
    assert not any((t.name or "") == "Away / missing" for t in leap_fig.data)


def test_extract_clicked_date_from_selection() -> None:
    valid = {date(2025, 1, 3), date(2025, 1, 4)}
    event = {"selection": {"points": [{"customdata": "2025-01-03"}]}}
    assert rc.extract_clicked_date_from_selection(event, 2025, valid) == date(2025, 1, 3)
    assert rc.extract_clicked_date_from_selection(None, 2025, valid) is None
    assert (
        rc.extract_clicked_date_from_selection({"selection": {"points": []}}, 2025, valid) is None
    )
    assert (
        rc.extract_clicked_date_from_selection(
            {"selection": {"points": [{"customdata": "2025-01-09"}]}}, 2025, valid
        )
        is None
    )
    assert (
        rc.extract_clicked_date_from_selection(
            {"selection": {"points": [{"customdata": "not-a-date"}]}}, 2025, valid
        )
        is None
    )


def test_resolve_on_this_day_target_handles_leap_day_and_bounds() -> None:
    assert explorer_app._resolve_on_this_day_target(
        date(2028, 2, 29), date(1981, 7, 1), date(2028, 2, 15)
    ) == date(2027, 3, 1)
    assert explorer_app._resolve_on_this_day_target(
        date(2025, 6, 15), date(2025, 1, 1), date(2025, 1, 10)
    ) == date(2025, 1, 1)


def test_om_annual_anomalies_and_seasonal_summary_exclude_partial_periods() -> None:
    # 1981 has only Jul-Dec (partial), 2000 is full year (baseline), 2025 is full year (+2 C)
    d1981 = pd.date_range("1981-07-01", "1981-12-31", freq="D")
    d2000 = pd.date_range("2000-01-01", "2000-12-31", freq="D")
    d2025 = pd.date_range("2025-01-01", "2025-12-31", freq="D")
    om = pd.DataFrame(
        {
            "date": d1981.tolist() + d2000.tolist() + d2025.tolist(),
            "year": [1981] * len(d1981) + [2000] * len(d2000) + [2025] * len(d2025),
            "month": (
                list(d1981.month) + list(d2000.month) + list(d2025.month)
            ),
            "temp_mean_c": [20.0] * len(d1981) + [10.0] * len(d2000) + [12.0] * len(d2025),
            "precip_mm": [1.0] * len(d1981) + [2.0] * len(d2000) + [2.0] * len(d2025),
        }
    )
    ann = explorer_app._compute_om_annual_anomalies(om).set_index("year")
    assert math.isnan(float(ann.loc[1981, "anomaly_c"]))
    assert float(ann.loc[2000, "anomaly_c"]) == pytest.approx(0.0)
    assert float(ann.loc[2025, "anomaly_c"]) == pytest.approx(2.0)

    # Winter months (Dec, Jan, Feb): add a partial 5-day Jan 2026 that must be excluded
    extra_jan = pd.date_range("2026-01-01", "2026-01-05", freq="D")
    om_with_partial = pd.concat(
        [
            om,
            pd.DataFrame(
                {
                    "date": extra_jan,
                    "year": [2026] * 5,
                    "month": [1] * 5,
                    "temp_mean_c": [-30.0] * 5,
                    "precip_mm": [0.0] * 5,
                }
            ),
        ],
        ignore_index=True,
    )
    t_win, p_win = explorer_app._compute_om_seasonal_summary(om_with_partial, (12, 1, 2))
    # Complete Winter months are Dec 1981 (20 C, 31 mm), Jan/Feb/Dec 2000 (10 C),
    # and Jan/Feb/Dec 2025 (12 C) -> partial Jan 2026 (-30 C) excluded.
    assert t_win > 10.0
    assert p_win > 140.0


def test_load_all_datasets_missing_secondary_and_cache_invalidation(tmp_path: Path) -> None:
    daily_p = tmp_path / "local_daily.csv"
    monthly_p = tmp_path / "local_monthly.csv"
    daily_p.write_text(
        "date,temp_max_c,temp_min_c,temp_midrange_c,precip_mm,is_trace,is_repeat\n"
        "2025-01-01,8.0,2.0,5.0,1.0,False,False\n",
        encoding="utf-8",
    )
    monthly_p.write_text(
        "year_month,passes_temp_gate,passes_precip_gate,temp_max_mean_c,temp_min_mean_c,"
        "temp_midrange_mean_c,precip_sum_mm,wet_days_ge_1mm,frost_days_le_0c,trace_days\n"
        "2025-01,True,True,8.0,2.0,5.0,1.0,1,0,0\n",
        encoding="utf-8",
    )
    paths = ss.DataPaths(
        local_daily=daily_p,
        local_daily_filled=tmp_path / "missing_filled.csv",
        local_daily_modelled=tmp_path / "missing_modelled.csv",
        local_monthly=monthly_p,
        local_original_entered=tmp_path / "missing_orig.csv",
        local_metadata=tmp_path / "missing_meta.json",
        open_meteo=tmp_path / "missing_om.csv",
        station_history=tmp_path / "missing_hist.csv",
        uk_milestones=tmp_path / "missing_uk.csv",
    )

    first = explorer_app.load_all_datasets(paths)
    assert len(first["daily"]) == 1
    assert first["filled"] is None
    assert first["om"].empty

    # Modify local_daily.csv and confirm cache_key invalidates @st.cache_data
    daily_p.write_text(
        "date,temp_max_c,temp_min_c,temp_midrange_c,precip_mm,is_trace,is_repeat\n"
        "2025-01-01,8.0,2.0,5.0,1.0,False,False\n"
        "2025-01-02,10.0,3.0,6.5,2.5,False,False\n",
        encoding="utf-8",
    )
    second = explorer_app.load_all_datasets(paths)
    assert len(second["daily"]) == 2


def test_streamlit_navigation_and_empty_daily_guard(tmp_path: Path) -> None:
    from streamlit.testing.v1 import AppTest

    daily_p = tmp_path / "local_daily.csv"
    monthly_p = tmp_path / "local_monthly.csv"
    daily_p.write_text(
        "date,temp_max_c,temp_min_c,temp_midrange_c,precip_mm,is_trace,is_repeat\n"
        "2025-01-01,8.0,2.0,5.0,1.0,False,False\n"
        "2025-01-02,15.0,4.0,9.5,0.0,False,False\n"
        "2025-01-03,9.0,1.0,5.0,3.0,False,False\n",
        encoding="utf-8",
    )
    monthly_p.write_text(
        "year_month,passes_temp_gate,passes_precip_gate,temp_max_mean_c,temp_min_mean_c,"
        "temp_midrange_mean_c,precip_sum_mm,wet_days_ge_1mm,frost_days_le_0c,trace_days\n"
        "2025-01,True,True,10.7,2.3,6.5,4.0,2,0,0\n",
        encoding="utf-8",
    )

    def _run_app(dp_str: str, mp_str: str) -> None:
        from pathlib import Path as _Path

        import app as _app
        import station_store as _ss

        dp = _Path(dp_str)
        mp = _Path(mp_str)
        _orig = _ss.DataPaths
        try:
            _ss.DataPaths = lambda: _orig(  # type: ignore[misc]
                local_daily=dp,
                local_daily_filled=dp.parent / "missing_filled.csv",
                local_daily_modelled=dp.parent / "missing_modelled.csv",
                local_monthly=mp,
                local_original_entered=dp.parent / "missing_orig.csv",
                local_metadata=dp.parent / "missing_meta.json",
                open_meteo=dp.parent / "missing_om.csv",
                station_history=dp.parent / "missing_hist.csv",
                uk_milestones=dp.parent / "missing_uk.csv",
            )
            _app.main()
        finally:
            _ss.DataPaths = _orig  # type: ignore[misc]

    # 1) Normal synthetic data: Overview -> Record book Open -> Prev day -> Up to Month -> Year
    at = AppTest.from_function(_run_app, args=(str(daily_p), str(monthly_p)))
    at.run(timeout=15)
    assert not at.exception
    assert at.session_state["active_view"] == "Overview"
    assert [b.key for b in at.button if (b.key or "").startswith("ov_")] == ["ov_otd"]
    assert all("dad" not in str(md.value).lower() for md in at.markdown)
    assert any("Top tens" in str(md.value) for md in at.markdown)
    ov_md = [str(md.value) for md in at.markdown]
    cy_idx = next(i for i, txt in enumerate(ov_md) if "## Complete-year records" in txt)
    tr_idx = next(i for i, txt in enumerate(ov_md) if "## Long-term trends" in txt)
    top_idx = next(i for i, txt in enumerate(ov_md) if "### Top tens" in txt)
    assert cy_idx < tr_idx < top_idx
    assert all("max temperature (" not in txt.lower() for txt in ov_md)

    at.button(key="rb_days_Warmest_1").click().run(timeout=15)
    assert not at.exception
    assert at.session_state["active_view"] == "Day"
    assert at.session_state["selected_date"] == date(2025, 1, 2)
    assert at.session_state["d_picker"] == date(2025, 1, 2)

    at.button(key="d_prev").click().run(timeout=15)
    assert not at.exception
    assert at.session_state["active_view"] == "Day"
    assert at.session_state["selected_date"] == date(2025, 1, 1)
    assert at.session_state["d_picker"] == date(2025, 1, 1)

    at.button(key="d_up").click().run(timeout=15)
    assert not at.exception
    assert at.session_state["active_view"] == "Month"
    assert at.session_state["selected_year"] == 2025
    assert at.session_state["selected_month"] == 1

    at.button(key="mo_up").click().run(timeout=15)
    assert not at.exception
    assert at.session_state["active_view"] == "Year"
    assert at.session_state["selected_year"] == 2025
    assert not any(r.key == "yr_hm_src" for r in at.radio)
    assert not any((s.key or "").startswith("yr_hm_metric_") for s in at.selectbox)
    assert any(c.key == "yr_hm_fixed" for c in at.checkbox)
    yr_md_nav = " ".join(str(m.value) for m in at.markdown)
    assert "More annual context" not in yr_md_nav
    assert "2025 daily calendar — Rainfall" in yr_md_nav
    assert "2025 daily calendar — Max temperature" in yr_md_nav
    assert "2025 daily calendar — Min temperature" in yr_md_nav
    assert "2025 daily calendar — Daily average (midrange)" in yr_md_nav
    assert (
        yr_md_nav.index("2025 daily calendar — Rainfall")
        < yr_md_nav.index("2025 daily calendar — Max temperature")
        < yr_md_nav.index("2025 daily calendar — Min temperature")
        < yr_md_nav.index("2025 daily calendar — Daily average (midrange)")
    )

    # 2) Empty local_daily.csv surfaces st.error without crashing
    empty_daily_p = tmp_path / "empty_daily.csv"
    empty_daily_p.write_text(
        "date,temp_max_c,temp_min_c,temp_midrange_c,precip_mm,is_trace,is_repeat\n",
        encoding="utf-8",
    )
    at_empty = AppTest.from_function(_run_app, args=(str(empty_daily_p), str(monthly_p)))
    at_empty.run(timeout=15)
    assert not at_empty.exception
    assert len(at_empty.error) == 1


def test_garden_heatmap_temp_extremes_ignore_completeness_gate() -> None:
    merged = pd.DataFrame(
        {
            "date": pd.to_datetime(
                [
                    "2024-08-01",
                    "2024-08-02",
                    "2024-08-03",
                    "2024-08-04",
                    "2024-09-01",
                ]
            ),
            "year": [2024, 2024, 2024, 2024, 2024],
            "month": [8, 8, 8, 8, 9],
            "day": [1, 2, 3, 4, 1],
            "temp_max_c": [31.0, 24.0, 40.0, 39.0, 20.0],
            "temp_min_c": [14.0, 12.0, 1.0, 2.0, 10.0],
            "is_repeat": [False, False, True, False, False],
            "qc_flag": ["", "", "", "temp_swapped", ""],
        }
    )
    monthly = pd.DataFrame(
        {
            "year_month": ["2024-08", "2024-09", "2024-10"],
            "year": [2024, 2024, 2024],
            "month": [8, 9, 10],
            "passes_temp_gate": [False, True, False],
            "passes_precip_gate": [True, True, False],
            "temp_max_mean_c": [25.0, 20.0, np.nan],
            "temp_min_mean_c": [13.0, 10.0, np.nan],
            "temp_midrange_mean_c": [19.0, 15.0, np.nan],
        }
    )

    # Observed-only: Aug 2024 fails passes_temp_gate, yet valid single-day extremes appear.
    # Repeat anchor (40.0 / 1.0) and temp_swapped row (39.0 / 2.0) are excluded.
    max_mat, unit, dec, _ = explorer_app._compute_garden_heatmap_matrix(
        merged, monthly, "temp_max_c", imperial=False, use_gap_fill=False
    )
    assert unit == "°C"
    assert dec == 1
    assert float(max_mat.loc[2024, 8]) == pytest.approx(31.0)
    assert float(max_mat.loc[2024, 9]) == pytest.approx(20.0)
    assert math.isnan(float(max_mat.loc[2024, 10]))

    min_mat, _, _, _ = explorer_app._compute_garden_heatmap_matrix(
        merged, monthly, "temp_min_c", imperial=False, use_gap_fill=False
    )
    assert float(min_mat.loc[2024, 8]) == pytest.approx(12.0)
    assert float(min_mat.loc[2024, 9]) == pytest.approx(10.0)
    assert math.isnan(float(min_mat.loc[2024, 10]))

    # Gap-fill mode includes rows previously masked by single_day_valid_temp_mask.
    max_gf, unit_gf, _, _ = explorer_app._compute_garden_heatmap_matrix(
        merged, monthly, "temp_max_c", imperial=True, use_gap_fill=True
    )
    assert unit_gf == "°F"
    assert float(max_gf.loc[2024, 8]) == pytest.approx(104.0)  # 40.0 C -> 104.0 F

    # Monthly mean (midrange) remains gated by passes_temp_gate.
    mid_mat, _, _, _ = explorer_app._compute_garden_heatmap_matrix(
        merged, monthly, "temp_midrange_c", imperial=False, use_gap_fill=False
    )
    assert math.isnan(float(mid_mat.loc[2024, 8]))
    assert float(mid_mat.loc[2024, 9]) == pytest.approx(15.0)


def _synthetic_om_multi_year() -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    # Full years 1991-1996 plus partial 2026 (only 10 days)
    for y in range(1991, 1997):
        ds = pd.date_range(f"{y}-01-01", f"{y}-12-31", freq="D")
        t_shift = (y - 1991) * 0.5
        rain_val = 2.0 if y % 2 == 0 else 1.0
        sun_val = 4.0 + (y - 1991) * 0.5
        for d in ds:
            rows.append(
                {
                    "date": d,
                    "year": y,
                    "month": int(d.month),
                    "day": int(d.day),
                    "temp_mean_c": 10.0 + t_shift,
                    "temp_max_c": 14.0 + t_shift,
                    "temp_min_c": -1.0 if y == 1991 else 2.0 + t_shift,
                    "precip_mm": rain_val,
                    "sunshine_hours": sun_val,
                }
            )
    for d in pd.date_range("2026-01-01", "2026-01-10", freq="D"):
        rows.append(
            {
                "date": d,
                "year": 2026,
                "month": 1,
                "day": int(d.day),
                "temp_mean_c": 30.0,
                "temp_max_c": 35.0,
                "temp_min_c": -10.0,
                "precip_mm": 100.0,
                "sunshine_hours": 12.0,
            }
        )
    return pd.DataFrame(rows)


def test_om_annual_summary_and_complete_year_records() -> None:
    om = _synthetic_om_multi_year()
    summary = explorer_app._compute_om_annual_summary(om)
    assert "precip_max_mm" in summary.columns
    assert float(summary[summary["year"] == 2026].iloc[0]["precip_max_mm"]) == pytest.approx(100.0)
    partial_row = summary[summary["year"] == 2026].iloc[0]
    assert not bool(partial_row["is_complete_year"])
    assert not bool(partial_row["passes_temp_year"])
    assert not bool(partial_row["passes_rain_year"])
    assert not bool(partial_row["passes_sun_year"])

    om_tiles = explorer_app._compute_complete_year_records(
        summary, source="open_meteo", imperial=False
    )
    assert len(om_tiles) == 8
    labels = [t["label"] for t in om_tiles]
    assert "Sunniest year" in labels and "Dullest year" in labels
    by_lbl = {t["label"]: t for t in om_tiles}
    assert by_lbl["Warmest year"]["subtext"] == "1996"
    assert by_lbl["Coldest year"]["subtext"] == "1991"
    assert by_lbl["Most frost days"]["subtext"] == "1991"

    local_ann = summary.rename(columns={"temp_mean_c": "temp_midrange_c"}).copy()
    local_tiles = explorer_app._compute_complete_year_records(
        local_ann, source="garden", imperial=False
    )
    assert len(local_tiles) == 6
    local_labels = [t["label"] for t in local_tiles]
    assert "Sunniest year" not in local_labels and "Dullest year" not in local_labels


def test_annual_trend_chart_builders_smoke() -> None:
    om = _synthetic_om_multi_year()
    summary = explorer_app._compute_om_annual_summary(om)

    anom_fig = explorer_app.build_annual_temp_anomaly_chart(
        summary, value_col="temp_mean_c", source="open_meteo", imperial=False
    )
    trace_names = [t.name for t in anom_fig.data]
    assert "Warmer than baseline" in trace_names
    assert "Cooler than baseline" in trace_names
    assert "5-year trailing mean" in trace_names
    assert "°C" in (anom_fig.layout.title.text or "")

    anom_om_only = explorer_app.build_annual_temp_anomaly_chart(
        pd.DataFrame(),
        source="open_meteo",
        imperial=True,
        show_primary=False,
        overlay_ann_df=explorer_app._compute_om_annual_anomalies(om),
    )
    assert "°F" in (anom_om_only.layout.title.text or "")
    assert "5-year trailing mean" in [t.name for t in anom_om_only.data]

    om_only_traces = {t.name: t for t in anom_om_only.data}
    assert om_only_traces["Open-Meteo anomaly"].line.color == explorer_app.OPEN_METEO_OVERLAY_COLOR
    assert om_only_traces["Open-Meteo anomaly"].line.dash == "dash"
    assert om_only_traces["Open-Meteo anomaly"].line.color != (
        om_only_traces["5-year trailing mean"].line.color
    )
    assert om_only_traces["Open-Meteo anomaly"].line.dash != (
        om_only_traces["5-year trailing mean"].line.dash
    )

    local_ann = summary.rename(columns={"temp_mean_c": "temp_midrange_c"}).copy()
    local_ann["passes_temp_year"] = True
    anom_overlay = explorer_app.build_annual_temp_anomaly_chart(
        local_ann,
        value_col="temp_midrange_c",
        source="garden",
        imperial=False,
        show_primary=True,
        overlay_ann_df=explorer_app._compute_om_annual_anomalies(om),
    )
    overlay_traces = {t.name: t for t in anom_overlay.data}
    assert overlay_traces["Open-Meteo anomaly"].line.color == explorer_app.OPEN_METEO_OVERLAY_COLOR
    assert overlay_traces["Open-Meteo anomaly"].line.dash == "dash"
    assert overlay_traces["Open-Meteo anomaly"].line.color != (
        overlay_traces["5-year trailing mean"].line.color
    )
    assert overlay_traces["Open-Meteo anomaly"].line.dash != (
        overlay_traces["5-year trailing mean"].line.dash
    )

    rain_fig = explorer_app.build_annual_rainfall_trend_chart(
        summary, source="open_meteo", imperial=False
    )
    r_names = [t.name for t in rain_fig.data]
    assert "Above baseline" in r_names
    assert "Below baseline" in r_names
    assert "5-year trailing mean" in r_names
    assert any("2017: IFS shift" in str(a.text) for a in (rain_fig.layout.annotations or []))

    rain_garden_fig = explorer_app.build_annual_rainfall_trend_chart(
        summary, source="garden", imperial=False
    )
    assert not any(
        "2004–2005 shift" in str(a.text) for a in (rain_garden_fig.layout.annotations or [])
    )
    assert not any(
        getattr(s, "type", None) == "line" and getattr(s, "x0", None) == 2004.5
        for s in (rain_garden_fig.layout.shapes or [])
    )

    sec_fig = explorer_app.build_annual_metric_trend_chart(
        summary, "sunshine_hours", imperial=False
    )
    assert len(sec_fig.data) == 2
    assert "sunshine" in (sec_fig.layout.title.text or "").lower()

    max_fig = explorer_app.build_annual_metric_trend_chart(summary, "temp_max_c", imperial=False)
    assert max_fig.layout.title.text == "Annual warmest day (°C)"
    max_by_year = dict(zip(max_fig.data[0].x, max_fig.data[0].y, strict=True))
    assert float(max_by_year[2026]) == pytest.approx(35.0)

    min_fig = explorer_app.build_annual_metric_trend_chart(summary, "temp_min_c", imperial=False)
    assert min_fig.layout.title.text == "Annual coldest night (°C)"
    min_by_year = dict(zip(min_fig.data[0].x, min_fig.data[0].y, strict=True))
    assert float(min_by_year[2026]) == pytest.approx(-10.0)

    local_daily = pd.DataFrame(
        {
            "year": [1995, 1995, 1995, 1995],
            "temp_max_c": [10.0, 12.0, 11.0, 9.0],
            "temp_min_c": [2.0, 3.0, 1.0, 0.0],
            "precip_mm": [5.0, 40.0, 12.5, 99.0],
            "is_repeat": [False, True, False, False],
            "is_precip_not_recorded": [False, False, False, True],
            "qc_flag": ["", "", "", ""],
        }
    )
    enriched = explorer_app._enrich_local_annual_summary(
        pd.DataFrame({"year": [1995], "is_complete_year": [True]}),
        local_daily,
        use_gap_fill=False,
    )
    assert float(enriched.iloc[0]["precip_max_mm"]) == pytest.approx(12.5)
    wet_fig = explorer_app.build_annual_metric_trend_chart(
        enriched, "precip_max_mm", imperial=False
    )
    assert wet_fig.layout.title.text == "Annual wettest day (mm)"
    assert float(wet_fig.data[0].y[0]) == pytest.approx(12.5)

    mean_max_fig = explorer_app.build_annual_metric_trend_chart(
        summary, "temp_max_mean_c", imperial=False
    )
    assert mean_max_fig.layout.title.text == "Annual mean daily max temperature (°C)"
    mean_max_by_year = dict(zip(mean_max_fig.data[0].x, mean_max_fig.data[0].y, strict=True))
    assert math.isnan(float(mean_max_by_year[2026]))

    # An incomplete year adjacent to complete years still appears as a bar for temp_max_c,
    # but must not skew the 5-year trailing mean line.
    extra = pd.DataFrame(
        [
            {
                "year": 1997,
                "days_logged": 100,
                "expected_days": 365,
                "is_complete_year": False,
                "passes_temp_year": False,
                "passes_rain_year": False,
                "passes_sun_year": False,
                "temp_mean_c": 20.0,
                "temp_max_mean_c": 30.0,
                "temp_min_mean_c": 10.0,
                "temp_max_c": 50.0,
                "temp_min_c": -20.0,
                "precip_mm": 10.0,
                "wet_days": 2,
                "frost_days": 5,
                "sunshine_hours": 100.0,
            }
        ]
    )
    ext_summary = pd.concat([summary, extra], ignore_index=True)
    ext_fig = explorer_app.build_annual_metric_trend_chart(
        ext_summary, "temp_max_c", imperial=False
    )
    ext_bars = dict(zip(ext_fig.data[0].x, ext_fig.data[0].y, strict=True))
    ext_trail = dict(zip(ext_fig.data[1].x, ext_fig.data[1].y, strict=True))
    assert float(ext_bars[1997]) == pytest.approx(50.0)
    # 1997 trailing mean averages 1993-1996 only (15.0, 15.5, 16.0, 16.5 -> 15.75).
    assert float(ext_trail[1997]) == pytest.approx(15.75)


def test_overview_open_meteo_toggle_and_trends_tab(tmp_path: Path) -> None:
    from streamlit.testing.v1 import AppTest

    daily_p = tmp_path / "local_daily.csv"
    monthly_p = tmp_path / "local_monthly.csv"
    om_p = tmp_path / "yatton.csv"
    daily_p.write_text(
        "date,temp_max_c,temp_min_c,temp_midrange_c,precip_mm,is_trace,is_repeat\n"
        "1991-01-01,8.0,2.0,5.0,1.0,False,False\n"
        "1991-01-02,15.0,4.0,9.5,0.0,False,False\n"
        "1991-01-03,9.0,1.0,5.0,3.0,False,False\n",
        encoding="utf-8",
    )
    monthly_p.write_text(
        "year_month,passes_temp_gate,passes_precip_gate,temp_max_mean_c,temp_min_mean_c,"
        "temp_midrange_mean_c,precip_sum_mm,wet_days_ge_1mm,frost_days_le_0c,trace_days\n"
        "1991-01,True,True,10.7,2.3,6.5,4.0,2,0,0\n",
        encoding="utf-8",
    )
    om_df = _synthetic_om_multi_year()
    om_df["summary"] = "Clear"
    om_df["sunrise"] = "08:00"
    om_df["sunset"] = "16:30"
    om_df.to_csv(om_p, index=False)

    def _run_with_om(dp_str: str, mp_str: str, om_str: str) -> None:
        from pathlib import Path as _Path

        import app as _app
        import station_store as _ss

        dp, mp, op = _Path(dp_str), _Path(mp_str), _Path(om_str)
        _orig = _ss.DataPaths
        try:
            _ss.DataPaths = lambda: _orig(  # type: ignore[misc]
                local_daily=dp,
                local_daily_filled=dp.parent / "missing_filled.csv",
                local_daily_modelled=dp.parent / "missing_modelled.csv",
                local_monthly=mp,
                local_original_entered=dp.parent / "missing_orig.csv",
                local_metadata=dp.parent / "missing_meta.json",
                open_meteo=op,
                station_history=dp.parent / "missing_hist.csv",
                uk_milestones=dp.parent / "missing_uk.csv",
            )
            _app.main()
        finally:
            _ss.DataPaths = _orig  # type: ignore[misc]

    at = AppTest.from_function(_run_with_om, args=(str(daily_p), str(monthly_p), str(om_p)))
    at.run(timeout=20)
    assert not at.exception
    assert not any(r.key == "ov_trend_src" for r in at.radio)
    assert all("Sunniest year" not in str(md.value) for md in at.markdown)
    ov_md = " ".join(str(md.value) for md in at.markdown)
    assert (
        ov_md.index("Annual midrange temperature anomaly")
        < ov_md.index("Annual trend — Total rainfall")
        < ov_md.index("Annual warmest day")
        < ov_md.index("Annual coldest night")
    )
    assert "Annual wettest day" not in ov_md
    assert "Annual frost days (min ≤ 0 °C)" not in ov_md
    assert "Annual wet days (≥ 1.0 mm)" not in ov_md
    assert not any(s.key == "ov_other_trend_garden" for s in at.selectbox)

    # Switch to Trends tab and confirm no exceptions with Local records / Open-Meteo / Overlay.
    at.session_state["active_view"] = "Trends"
    at.run(timeout=20)
    assert not at.exception
    assert at.radio(key="tr_src").options == ["Local records", "Open-Meteo", "Overlay"]
    assert "tr_sec" not in [s.key for s in at.selectbox]
    tr_md = " ".join(str(md.value) for md in at.markdown)
    assert (
        tr_md.index("Annual midrange temperature anomaly")
        < tr_md.index("Annual warmest day")
        < tr_md.index("Annual coldest night")
        < tr_md.index("Annual frost days (min ≤ 0 °C)")
        < tr_md.index("Annual trend — Total rainfall")
        < tr_md.index("Annual wettest day")
        < tr_md.index("Annual wet days (≥ 1.0 mm)")
    )
    assert all("warming stripes" not in str(md.value).lower() for md in at.markdown)
    at.radio(key="tr_src").set_value("Open-Meteo").run(timeout=20)
    assert not at.exception
    assert all("warming stripes" not in str(md.value).lower() for md in at.markdown)
    at.radio(key="tr_src").set_value("Overlay").run(timeout=20)
    assert not at.exception
    assert all("warming stripes" not in str(md.value).lower() for md in at.markdown)

    # Switch to About tab to ensure st.dataframe (pyarrow) renders cleanly.
    at.session_state["active_view"] = "About"
    at.run(timeout=20)
    assert not at.exception
    assert len(at.dataframe) >= 1


def test_open_meteo_clipping_excludes_1980() -> None:
    d1980 = pd.date_range("1980-01-01", "1980-12-31", freq="D")
    d1981 = pd.date_range("1981-07-01", "1981-12-31", freq="D")
    d1982 = pd.date_range("1982-01-01", "1982-12-31", freq="D")
    d2027 = pd.date_range("2027-01-01", "2027-01-10", freq="D")
    all_d = d1980.tolist() + d1981.tolist() + d1982.tolist() + d2027.tolist()
    om = pd.DataFrame(
        {
            "date": all_d,
            "year": [d.year for d in all_d],
            "month": [d.month for d in all_d],
            "day": [d.day for d in all_d],
            "temp_mean_c": [10.0] * len(all_d),
            "temp_max_c": [14.0] * len(all_d),
            "temp_min_c": [6.0] * len(all_d),
            "precip_mm": [2.0] * len(all_d),
            "sunshine_hours": [4.0] * len(all_d),
        }
    )
    clipped = explorer_app._clip_open_meteo(om, max_year=2026)
    assert 1980 not in set(clipped["year"])
    assert 2027 not in set(clipped["year"])
    assert set(clipped["year"]) == {1981, 1982}

    summary = explorer_app._compute_om_annual_summary(om, max_year=2026)
    assert 1980 not in set(summary["year"])
    assert 2027 not in set(summary["year"])

    anoms = explorer_app._compute_om_annual_anomalies(om, max_year=2026)
    assert 1980 not in set(anoms["year"])

    # Overlay chart must also strip any 1980 rows passed directly (need >=3 yrs for trailing mean).
    overlay = pd.DataFrame(
        {
            "year": [1980, 1981, 1982, 1983],
            "anomaly_c": [-1.0, 0.0, 0.5, 0.8],
            "mean": [9.0, 10.0, 10.5, 10.8],
        }
    )
    fig = explorer_app.build_annual_temp_anomaly_chart(
        pd.DataFrame(),
        source="open_meteo",
        show_primary=False,
        overlay_ann_df=overlay,
    )
    assert 1980 not in list(fig.data[0].x)
    assert any(
        t.line.color == explorer_app.TRAILING_MEAN_COLOR
        for t in fig.data
        if t.name == "5-year trailing mean"
    )


def test_extreme_dates_and_month_reconciliation_helpers() -> None:
    df = pd.DataFrame(
        {
            "date": pd.to_datetime(
                ["1995-06-01", "1995-06-02", "1995-06-03", "1995-06-04", "1995-06-05"]
            ),
            "year": [1995] * 5,
            "month": [6] * 5,
            "day": [1, 2, 3, 4, 5],
            "temp_max_c": [20.0, 29.5, 22.0, 19.0, 21.0],
            "temp_min_c": [11.0, 12.0, 5.5, 10.0, 9.0],
            "precip_mm": [2.5, 0.4, np.nan, 0.0, 0.0],
            "is_trace": [False, False, True, False, False],
            "is_repeat": [False, False, False, False, False],
            "is_precip_not_recorded": [False, False, False, False, False],
            "om_sunshine_hours": [10.0, 12.0, 8.0, 9.0, 11.0],
            "om_wind_gusts_max_kmh": [30.0, 49.7, 25.0, 20.0, 28.0],
            "om_cloud_cover_mean_pct": [60.0, 62.0, 64.0, 58.0, 66.0],
            "om_snowfall_cm": [0.0, 0.0, 0.0, 0.0, 0.0],
            "om_summary": ["Overcast"] * 5,
        }
    )
    t_hi, hi_full, t_lo, lo_full = explorer_app._extract_extreme_dates(df, short_no_year=False)
    assert t_hi == pytest.approx(29.5) and hi_full == "2 Jun 1995"
    assert t_lo == pytest.approx(5.5) and lo_full == "3 Jun 1995"

    _, hi_short, _, lo_short = explorer_app._extract_extreme_dates(df, short_no_year=True)
    assert hi_short == "2 Jun"
    assert lo_short == "3 Jun"

    buckets = explorer_app._compute_month_rain_buckets(df)
    assert buckets == {"wet": 1, "light": 1, "trace": 1, "dry": 2}
    assert sum(buckets.values()) == len(df)

    rank_dry = explorer_app._format_month_rank_caption(
        {"rank": 44, "n": 45, "month_name": "June"}
    )
    assert "2nd driest June" in rank_dry
    rank_wet = explorer_app._format_month_rank_caption(
        {"rank": 3, "n": 45, "month_name": "January"}
    )
    assert "3rd wettest January" in rank_wet

    om_ctx = explorer_app._format_month_om_context(df)
    assert "snowfall" not in om_ctx
    assert "most common sky" not in om_ctx.lower()
    assert "mean cloud 62%" in om_ctx

    # Non-zero snowfall should appear.
    df_snow = df.copy()
    df_snow["om_snowfall_cm"] = [1.5, 0.0, 0.0, 0.0, 0.0]
    assert "snowfall 1.5 cm" in explorer_app._format_month_om_context(df_snow)

    # Month day-by-day table formatting in metric and imperial.
    tbl_c = explorer_app._build_month_daily_table(df, imperial=False)
    assert list(tbl_c.columns) == ["Date", "Max", "Min", "Rain", "Status / Notes"]
    assert tbl_c.iloc[2]["Rain"] == "Trace"
    assert "°C" in tbl_c.iloc[0]["Max"]
    tbl_f = explorer_app._build_month_daily_table(df, imperial=True)
    assert "°F" in tbl_f.iloc[0]["Max"]
    assert "in" in tbl_f.iloc[0]["Rain"]


def test_stories_conditional_trace_and_labels() -> None:
    assert explorer_app._shows_trace_dry_checkbox("Dry spells") is True
    assert explorer_app._shows_trace_dry_checkbox("Wet spells") is True
    for cat in ("Heatwaves", "Cold snaps", "Frost runs", "Biggest storms"):
        assert explorer_app._shows_trace_dry_checkbox(cat) is False

    assert explorer_app._format_story_metric_label("wet", 42.3, False) == "total 42.3 mm"
    assert explorer_app._format_story_metric_label("heatwave", 31.2, False) == "peak 31.2 °C"
    assert explorer_app._format_story_metric_label("frost_run", -6.7, False) == "lowest -6.7 °C"
    assert explorer_app._format_story_metric_label("cold_snap", -4.1, False) == "lowest -4.1 °C"


def test_views_meet_polish_contract(tmp_path: Path) -> None:
    from streamlit.testing.v1 import AppTest

    daily_p = tmp_path / "local_daily.csv"
    monthly_p = tmp_path / "local_monthly.csv"
    dates = pd.date_range("2025-06-01", "2025-06-05", freq="D")
    daily_df = pd.DataFrame(
        {
            "date": dates.strftime("%Y-%m-%d"),
            "temp_max_c": [20.0, 29.0, 22.0, 18.0, 21.0],
            "temp_min_c": [10.0, 12.0, 5.0, 11.0, 9.0],
            "temp_midrange_c": [15.0, 20.5, 13.5, 14.5, 15.0],
            "precip_mm": [2.0, 0.4, "", 0.0, 0.0],
            "is_trace": [False, False, True, False, False],
            "is_repeat": [False, False, False, False, False],
        }
    )
    daily_df.to_csv(daily_p, index=False)
    monthly_p.write_text(
        "year_month,passes_temp_gate,passes_precip_gate,temp_max_mean_c,temp_min_mean_c,"
        "temp_midrange_mean_c,precip_sum_mm,wet_days_ge_1mm,frost_days_le_0c,trace_days\n"
        "2025-06,True,True,22.0,9.4,15.7,2.4,1,0,1\n",
        encoding="utf-8",
    )

    def _run_app(dp_str: str, mp_str: str) -> None:
        from pathlib import Path as _Path

        import app as _app
        import station_store as _ss

        dp, mp = _Path(dp_str), _Path(mp_str)
        _orig = _ss.DataPaths
        try:
            _ss.DataPaths = lambda: _orig(  # type: ignore[misc]
                local_daily=dp,
                local_daily_filled=dp.parent / "missing_filled.csv",
                local_daily_modelled=dp.parent / "missing_modelled.csv",
                local_monthly=mp,
                local_original_entered=dp.parent / "missing_orig.csv",
                local_metadata=dp.parent / "missing_meta.json",
                open_meteo=dp.parent / "missing_om.csv",
                station_history=dp.parent / "missing_hist.csv",
                uk_milestones=dp.parent / "missing_uk.csv",
            )
            _app.main()
        finally:
            _ss.DataPaths = _orig  # type: ignore[misc]

    at = AppTest.from_function(_run_app, args=(str(daily_p), str(monthly_p)))
    at.run(timeout=20)
    assert not at.exception
    # Overview: includes anomaly chart, no wind rose; logged count distinguishes from span.
    all_md = " ".join(str(m.value) for m in at.markdown)
    assert "temperature anomaly" in all_md.lower()
    assert "wind rose" not in all_md.lower()
    assert "5 logged" in all_md

    # Month view: day-by-day rendered directly as table (no expander), extreme dates visible.
    at.session_state["active_view"] = "Month"
    at.session_state["selected_year"] = 2025
    at.session_state["selected_month"] = 6
    at.run(timeout=20)
    assert not at.exception
    assert len(at.expander) == 0
    assert len(at.dataframe) >= 1
    mo_md = " ".join(str(m.value) for m in at.markdown)
    assert "Highest minimum" in mo_md
    assert "Lowest maximum" in mo_md
    assert "Wettest day" in mo_md
    assert "Wet / light / trace / dry" in mo_md
    assert "1 / 1 / 1 / 2" in mo_md
    assert "2 Jun" in mo_md and "3 Jun" in mo_md and "4 Jun" in mo_md and "1 Jun" in mo_md
    assert (
        mo_md.index("Daily average (midrange)")
        < mo_md.index("Warmest day")
        < mo_md.index("Coldest night")
        < mo_md.index("Highest minimum")
        < mo_md.index("Lowest maximum")
        < mo_md.index("Frost days (min ≤ 0 °C)")
        < mo_md.index("Total rainfall")
        < mo_md.index("Wettest day")
        < mo_md.index("Wet / light / trace / dry")
    )

    # Year view: Warmest day / Coldest night show dates, not Stevenson screen.
    at.session_state["active_view"] = "Year"
    at.session_state["selected_year"] = 2025
    at.run(timeout=20)
    assert not at.exception
    yr_md = " ".join(str(m.value) for m in at.markdown)
    assert "Stevenson screen" not in yr_md
    assert "Highest minimum" in yr_md
    assert "Lowest maximum" in yr_md
    assert "Wettest day" in yr_md
    assert "2 Jun 2025" in yr_md and "3 Jun 2025" in yr_md
    assert "4 Jun 2025" in yr_md and "1 Jun 2025" in yr_md
    assert "5 recorded days across 1 Jun to 5 Jun 2025" in yr_md
    assert (
        yr_md.index("Daily average (midrange)")
        < yr_md.index("Warmest day")
        < yr_md.index("Coldest night")
        < yr_md.index("Highest minimum")
        < yr_md.index("Lowest maximum")
        < yr_md.index("Frost days (min ≤ 0 °C)")
        < yr_md.index("Total rainfall")
        < yr_md.index("Wettest day")
        < yr_md.index("Wet days (≥ 1.0 mm)")
    )

    # Day view (Specific day): Open-Meteo parallel context removed.
    at.session_state["active_view"] = "Day"
    at.session_state["day_mode"] = "Specific day"
    at.session_state["selected_date"] = date(2025, 6, 2)
    at.run(timeout=20)
    assert not at.exception
    assert all("Open-Meteo Yatton parallel context" not in str(e.label) for e in at.expander)
    assert "Open-Meteo Yatton parallel context" not in " ".join(str(m.value) for m in at.markdown)

    # On this day: Coldest recorded day KPI, rainfall bar chart, and prev/next navigation.
    at.session_state["active_view"] = "Day"
    at.session_state["day_mode"] = "On this day"
    at.session_state["otd_month"] = 6
    at.session_state["otd_day"] = 2
    at.run(timeout=20)
    assert not at.exception
    otd_md = " ".join(str(m.value) for m in at.markdown)
    assert "Coldest recorded day" in otd_md
    assert "rainfall across all years" in otd_md.lower()
    assert at.selectbox(key="otd_d").value == 2
    assert at.selectbox(key="otd_m").value == 6
    at.button(key="otd_prev").click().run(timeout=20)
    assert not at.exception
    assert at.session_state["otd_month"] == 6
    assert at.session_state["otd_day"] == 1
    assert at.selectbox(key="otd_d").value == 1
    at.button(key="otd_next").click().run(timeout=20)
    assert not at.exception
    assert at.session_state["otd_month"] == 6
    assert at.session_state["otd_day"] == 2
    assert at.selectbox(key="otd_d").value == 2

    # Heatmaps: renamed heading, no seasonal summary, no wind rose.
    at.session_state["active_view"] = "Heatmaps"
    at.run(timeout=20)
    assert not at.exception
    hm_md = " ".join(str(m.value) for m in at.markdown)
    assert "### Heatmaps" in hm_md
    assert "Heatmaps and seasons" not in hm_md
    assert "Seasonal summary" not in hm_md
    assert "wind rose" not in hm_md.lower()

    # Events: conditional 'Count trace days as dry' checkbox.
    at.session_state["active_view"] = "Events"
    at.run(timeout=20)
    assert not at.exception
    assert any("### Notable events" in str(m.value) for m in at.markdown)
    assert any(c.key == "st_trace" for c in at.checkbox)
    at.radio(key="st_cat").set_value("Heatwaves").run(timeout=20)
    assert not at.exception
    assert not any(c.key == "st_trace" for c in at.checkbox)


def test_story_card_parts_move_gap_note_to_subtext() -> None:
    dry_gap = rc.SpellRecord(
        kind="dry",
        start_date=date(2023, 5, 24),
        end_date=date(2023, 6, 16),
        days=24,
        borders_gap=True,
        summary_value=None,
        trace_days=2,
    )
    title, value, sub = explorer_app._format_story_card_parts(2, dry_gap, imperial=False)
    assert title == "2. 24 May 2023 to 16 Jun 2023"
    assert value == "24 days"
    assert sub == "2 trace · borders gap"

    dry_clean = rc.SpellRecord(
        kind="dry",
        start_date=date(1996, 8, 29),
        end_date=date(1996, 9, 23),
        days=26,
        borders_gap=False,
        summary_value=None,
        trace_days=0,
    )
    assert explorer_app._format_story_card_parts(1, dry_clean, imperial=False) == (
        "1. 29 Aug 1996 to 23 Sep 1996",
        "26 days",
        "",
    )

    wet_gap = rc.SpellRecord(
        kind="wet",
        start_date=date(2012, 11, 1),
        end_date=date(2012, 11, 10),
        days=10,
        borders_gap=True,
        summary_value=84.5,
    )
    title, value, sub = explorer_app._format_story_card_parts(3, wet_gap, imperial=False)
    assert title == "3. 10 days"
    assert value == "total 84.5 mm"
    assert sub == "1 Nov 2012 to 10 Nov 2012 · borders gap"

    # Rank-row CSS must stretch cards, clear markdown negative margin, and keep buttons unshrunk.
    assert "margin-bottom: 0 !important;" in explorer_app.APP_CSS
    assert 'div[data-testid="stHorizontalBlock"]:has(.rank-row)' in explorer_app.APP_CSS
    assert "box-sizing: border-box;" in explorer_app.APP_CSS
    # Overview "On this day" button should carry toned-down muted blue styling.
    assert 'div[data-testid="stElementContainer"].st-key-ov_otd' in explorer_app.APP_CSS
    assert "background-color: #4b6f9c;" in explorer_app.APP_CSS


def test_tied_rank_rows_use_unique_button_keys(tmp_path: Path) -> None:
    from streamlit.testing.v1 import AppTest

    daily_p = tmp_path / "local_daily.csv"
    monthly_p = tmp_path / "local_monthly.csv"
    daily_p.write_text(
        "date,temp_max_c,temp_min_c,temp_midrange_c,precip_mm,is_trace,is_repeat\n"
        "2025-01-01,15.0,2.0,8.5,12.0,False,False\n"
        "2025-01-02,15.0,4.0,9.5,12.0,False,False\n"
        "2025-01-03,9.0,1.0,5.0,3.0,False,False\n",
        encoding="utf-8",
    )
    monthly_p.write_text(
        "year_month,passes_temp_gate,passes_precip_gate,temp_max_mean_c,temp_min_mean_c,"
        "temp_midrange_mean_c,precip_sum_mm,wet_days_ge_1mm,frost_days_le_0c,trace_days\n"
        "2025-01,True,True,13.0,2.3,7.7,27.0,3,0,0\n",
        encoding="utf-8",
    )

    def _run_app(dp_str: str, mp_str: str) -> None:
        from pathlib import Path as _Path

        import app as _app
        import station_store as _ss

        dp = _Path(dp_str)
        mp = _Path(mp_str)
        _orig = _ss.DataPaths
        try:
            _ss.DataPaths = lambda: _orig(  # type: ignore[misc]
                local_daily=dp,
                local_daily_filled=dp.parent / "missing_filled.csv",
                local_daily_modelled=dp.parent / "missing_modelled.csv",
                local_monthly=mp,
                local_original_entered=dp.parent / "missing_orig.csv",
                local_metadata=dp.parent / "missing_meta.json",
                open_meteo=dp.parent / "missing_om.csv",
                station_history=dp.parent / "missing_hist.csv",
                uk_milestones=dp.parent / "missing_uk.csv",
            )
            _app.main()
        finally:
            _ss.DataPaths = _orig  # type: ignore[misc]

    at = AppTest.from_function(_run_app, args=(str(daily_p), str(monthly_p)))
    at.run(timeout=15)
    assert not at.exception
    assert [b.key for b in at.button if (b.key or "").startswith("rb_days_Warmest_")] == [
        "rb_days_Warmest_1",
        "rb_days_Warmest_2",
        "rb_days_Warmest_3",
    ]
    md_text = "\n".join(str(md.value) for md in at.markdown)
    assert "1. 1 Jan 2025" in md_text
    assert "1. 2 Jan 2025" in md_text

    # Switch to Events -> Biggest storms with tied precip_mm values.
    at.session_state["active_view"] = "Events"
    at.run(timeout=15)
    assert not at.exception
    at.radio(key="st_cat").set_value("Biggest storms").run(timeout=15)
    assert not at.exception
    assert [b.key for b in at.button if (b.key or "").startswith("st_storm_")] == [
        "st_storm_1",
        "st_storm_2",
        "st_storm_3",
    ]


def test_about_tab_shows_user_guide_expander_without_tech_doc_links(tmp_path: Path) -> None:
    from streamlit.testing.v1 import AppTest

    assert explorer_app._load_user_guide(tmp_path / "missing.md") is None
    guide = explorer_app._load_user_guide()
    assert guide is not None
    assert "Yatton weather explorer: general user guide" in guide

    def _run_about() -> None:
        import app as _app
        import pandas as _pd

        daily = _pd.DataFrame({"date": _pd.to_datetime(["2025-01-01"])})
        om = _pd.DataFrame({"date": _pd.to_datetime(["2025-01-01"])})
        _app._render_about(daily, om)

    at = AppTest.from_function(_run_about)
    at.run(timeout=15)
    assert not at.exception
    md_text = "\n".join(str(md.value) for md in at.markdown)
    assert "Technical documentation:" not in md_text
    assert "phase1_data_quality_vs_open_meteo_report.md" not in md_text
    assert "phase1_data_dictionary.md" not in md_text
    assert "#### General user guide" in md_text
    assert any(exp.label == "Read the general user guide" for exp in at.expander)
    assert "Archive at a glance" in md_text
    assert ".csv" not in md_text
    assert "scripts/" not in md_text
    assert "historical reanalysis" in md_text
    assert "25 km (ERA5)" in md_text
    assert "9 km (IFS)" in md_text
    assert "adds extra context the garden station does not measure" not in md_text
    assert "Model gaps off (default, strictly observed):" in md_text
    assert "Model gaps on:" in md_text
    assert "Garden weather station" in md_text
    assert "Historical reanalysis (Yatton grid)" in md_text
    assert "https://open-meteo.com/" in md_text
    assert "https://creativecommons.org/licenses/by/4.0/" in md_text
    assert "Copernicus Climate Change Service" in md_text
    assert "does not endorse" in md_text
    # Ensure attribution sits below Known quirks and milestones and above General user guide.
    quirks_pos = md_text.index("#### Known quirks and milestones")
    attrib_pos = md_text.index("**Data attribution:**")
    guide_pos = md_text.index("#### General user guide")
    assert quirks_pos < attrib_pos < guide_pos


def test_about_tab_renders_dynamic_counts_and_paragraph_order() -> None:
    from streamlit.testing.v1 import AppTest

    assert explorer_app._format_about_count(9999) == "9999"
    assert explorer_app._format_about_count(10_000) == "10,000"

    sample_daily = pd.DataFrame(
        {
            "date": pd.to_datetime(
                ["1981-07-01", "2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04"]
            ),
            "is_repeat": [False, False, False, True, False],
            "parse_status": [
                "ok",
                "ok",
                "ok",
                "sentinel_0_0_away",
                "missing_source_date",
            ],
            "temp_max_c": [20.0, 10.0, 9.0, None, None],
            "temp_min_c": [12.0, 5.0, 4.0, None, None],
            "precip_mm": [None, 2.5, None, 0.0, None],
            "is_trace": [False, False, True, False, False],
            "is_precip_not_recorded": [True, False, False, False, False],
        }
    )
    assert explorer_app._compute_local_archive_counts(sample_daily) == (3, 8)

    def _run_about_with_counts(daily_df) -> None:  # type: ignore[no-untyped-def]
        import app as _app
        import pandas as _pd

        om = _pd.DataFrame({"date": _pd.to_datetime(["2024-01-04"])})
        _app._render_about(daily_df, om)

    at = AppTest.from_function(_run_about_with_counts, args=(sample_daily,))
    at.run(timeout=15)
    assert not at.exception
    blocks = [str(md.value) for md in at.markdown]
    intro_idx = next(i for i, b in enumerate(blocks) if "brings together" in b)
    counts_idx = next(i for i, b in enumerate(blocks) if "The local observations cover" in b)
    reanalysis_idx = next(
        i for i, b in enumerate(blocks) if b.startswith("Open-Meteo provides")
    )
    quirks_idx = next(i for i, b in enumerate(blocks) if "#### Known quirks and milestones" in b)
    attrib_idx = next(i for i, b in enumerate(blocks) if b.startswith("**Data attribution:**"))
    guide_idx = next(i for i, b in enumerate(blocks) if "#### General user guide" in b)
    assert intro_idx < counts_idx < reanalysis_idx < quirks_idx < attrib_idx < guide_idx
    assert "3 standalone logged days, comprising 8 recorded readings" in blocks[counts_idx]
    assert "from October 1981" in blocks[counts_idx]


def test_model_gaps_on_warning_callout_and_escaping(tmp_path: Path) -> None:
    from streamlit.testing.v1 import AppTest

    def _run_helper() -> None:
        import app as _app

        _app.render_warning_callout("Observed <only> & raw")

    helper_at = AppTest.from_function(_run_helper)
    helper_at.run(timeout=15)
    assert not helper_at.exception
    helper_md = "\n".join(str(md.value) for md in helper_at.markdown)
    assert 'class="warning-callout"' in helper_md
    assert "Observed &lt;only&gt; &amp; raw" in helper_md

    # Full app smoke: banner hidden when Model gaps is off (default), shown across tabs when on.
    daily_p = tmp_path / "local_daily.csv"
    monthly_p = tmp_path / "local_monthly.csv"
    daily_p.write_text(
        "date,temp_max_c,temp_min_c,temp_midrange_c,precip_mm,is_trace,is_repeat\n"
        "2025-01-01,8.0,2.0,5.0,1.0,False,False\n"
        "2025-01-02,10.0,4.0,7.0,0.0,False,False\n"
        "2025-01-03,9.0,1.0,5.0,3.0,False,False\n",
        encoding="utf-8",
    )
    monthly_p.write_text(
        "year_month,passes_temp_gate,passes_precip_gate,temp_max_mean_c,temp_min_mean_c,"
        "temp_midrange_mean_c,precip_sum_mm,wet_days_ge_1mm,frost_days_le_0c,trace_days\n"
        "2025-01,True,True,9.0,2.3,5.7,4.0,2,0,0\n",
        encoding="utf-8",
    )

    def _run_app(dp_str: str, mp_str: str) -> None:
        from pathlib import Path as _Path

        import app as _app
        import station_store as _ss

        dp, mp = _Path(dp_str), _Path(mp_str)
        _orig = _ss.DataPaths
        try:
            _ss.DataPaths = lambda: _orig(  # type: ignore[misc]
                local_daily=dp,
                local_daily_filled=dp.parent / "missing_filled.csv",
                local_daily_modelled=dp.parent / "missing_modelled.csv",
                local_monthly=mp,
                local_original_entered=dp.parent / "missing_orig.csv",
                local_metadata=dp.parent / "missing_meta.json",
                open_meteo=dp.parent / "missing_om.csv",
                station_history=dp.parent / "missing_hist.csv",
                uk_milestones=dp.parent / "missing_uk.csv",
            )
            _app.main()
        finally:
            _ss.DataPaths = _orig  # type: ignore[misc]

    at = AppTest.from_function(_run_app, args=(str(daily_p), str(monthly_p)))
    at.run(timeout=20)
    assert not at.exception
    assert at.toggle(key="global_model_gaps").value is False
    off_md = "\n".join(str(md.value) for md in at.markdown)
    assert 'class="warning-callout"' not in off_md

    at.toggle(key="global_model_gaps").set_value(True).run(timeout=20)
    assert not at.exception
    on_md = "\n".join(str(md.value) for md in at.markdown)
    assert 'class="warning-callout"' in on_md
    expected_html = html.escape(explorer_app.MODEL_GAPS_ON_NOTICE)
    assert expected_html in on_md

    # Banner remains visible after navigating to another tab (e.g. About).
    at.session_state["active_view"] = "About"
    at.run(timeout=20)
    assert not at.exception
    about_md = "\n".join(str(md.value) for md in at.markdown)
    assert 'class="warning-callout"' in about_md
    assert expected_html in about_md


def test_extract_extreme_with_ties_and_wettest_day_edge_cases() -> None:
    dates = pd.date_range("2025-07-10", "2025-07-14", freq="D")
    df = pd.DataFrame(
        {
            "date": dates,
            "temp_max_c": [20.0, 15.0, 15.0, 15.0, 22.0],
            "temp_min_c": [12.0, 14.0, 14.0, 9.0, 10.0],
            "precip_mm": [5.0, 18.4, 25.0, 18.4, 0.0],
            "is_trace": [False, False, False, False, False],
            "is_repeat": [False, False, True, False, False],
            "is_precip_not_recorded": [False, False, False, False, False],
        }
    )

    hi_min, hi_min_sub = explorer_app._extract_extreme_with_ties(
        df, "temp_min_c", ascending=False, short_no_year=True
    )
    assert hi_min == pytest.approx(14.0)
    assert hi_min_sub == "11 Jul (+1 tie)"

    lo_max, lo_max_sub = explorer_app._extract_extreme_with_ties(
        df, "temp_max_c", ascending=True, short_no_year=False
    )
    assert lo_max == pytest.approx(15.0)
    assert lo_max_sub == "11 Jul 2025 (+2 ties)"

    # Observed-only excludes the repeat day (25.0 mm on 12 Jul) and flags the 18.4 mm tie.
    wet_obs, wet_obs_sub = explorer_app._extract_wettest_day(
        df, use_gap_fill=False, short_no_year=True, period_label="month"
    )
    assert wet_obs == pytest.approx(18.4)
    assert wet_obs_sub == "11 Jul (+1 tie)"

    # Gap-fill mode includes all non-not-recorded rows.
    wet_gf, wet_gf_sub = explorer_app._extract_wettest_day(
        df, use_gap_fill=True, short_no_year=False, period_label="year"
    )
    assert wet_gf == pytest.approx(25.0)
    assert wet_gf_sub == "12 Jul 2025"

    # Dry month (0.0 mm only, no trace).
    dry_df = df.copy()
    dry_df["precip_mm"] = [0.0, 0.0, 0.0, 0.0, 0.0]
    assert explorer_app._extract_wettest_day(
        dry_df, use_gap_fill=False, short_no_year=True, period_label="month"
    ) == (None, "Dry month")
    assert explorer_app._extract_wettest_day(
        dry_df, use_gap_fill=False, short_no_year=False, period_label="year"
    ) == (None, "Dry year")

    # Trace only (0.0 mm or NaN with trace flag).
    trace_df = dry_df.copy()
    trace_df["is_trace"] = [False, True, False, False, False]
    assert explorer_app._extract_wettest_day(
        trace_df, use_gap_fill=False, short_no_year=True, period_label="month"
    ) == (None, "Trace only")
    trace_nan = trace_df.copy()
    trace_nan["precip_mm"] = [np.nan] * 5
    assert explorer_app._extract_wettest_day(
        trace_nan, use_gap_fill=False, short_no_year=True, period_label="month"
    ) == (None, "Trace only")

    # Pre-gauge / not recorded.
    assert explorer_app._extract_wettest_day(
        df, use_gap_fill=False, short_no_year=True, period_label="month", is_not_recorded=True
    ) == (None, "Not recorded")
    not_rec_df = df.copy()
    not_rec_df["is_precip_not_recorded"] = [True] * 5
    assert explorer_app._extract_wettest_day(
        not_rec_df, use_gap_fill=False, short_no_year=False, period_label="year"
    ) == (None, "Not recorded")

    # Empty / missing workbook.
    assert explorer_app._extract_wettest_day(
        df.iloc[0:0], use_gap_fill=False, short_no_year=True, period_label="month"
    ) == (None, "")


def test_open_meteo_attribution_links() -> None:
    assert "href=\"https://open-meteo.com/\"" in explorer_app.OPEN_METEO_ATTRIBUTION_HTML
    assert (
        "href=\"https://creativecommons.org/licenses/by/4.0/\""
        in explorer_app.OPEN_METEO_ATTRIBUTION_HTML
    )
    assert "rel=\"noopener noreferrer\"" in explorer_app.OPEN_METEO_ATTRIBUTION_HTML
    assert "Weather data by Open-Meteo.com" in explorer_app.OPEN_METEO_ATTRIBUTION_HTML
    assert "CC BY 4.0" in explorer_app.OPEN_METEO_ATTRIBUTION_HTML


def test_load_sibling_module_reloads_stale_module_in_streamlit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import importlib
    import sys

    mod_name = "_tmp_yatton_stale_sibling"
    mod_file = tmp_path / f"{mod_name}.py"
    mod_file.write_text("VALUE = 1\n", encoding="utf-8")

    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.setattr(explorer_app, "SCRIPTS_DIR", tmp_path)
    monkeypatch.delitem(sys.modules, mod_name, raising=False)
    try:
        # Initial import outside Streamlit loads v1 without reloading.
        monkeypatch.setattr(explorer_app.st.runtime, "exists", lambda: False)
        mod, reloaded = explorer_app._load_sibling_module(mod_name)
        assert mod.VALUE == 1
        assert reloaded is False

        # Update file on disk and clear signature to mimic a pre-deploy module in sys.modules.
        mod_file.write_text("VALUE = 2\nEXTRA = 'local_daily_modelled'\n", encoding="utf-8")
        delattr(mod, "_yatton_file_sig")
        importlib.invalidate_caches()

        # Outside Streamlit runtime: still does not reload.
        mod_no_rt, reloaded_no_rt = explorer_app._load_sibling_module(mod_name)
        assert mod_no_rt.VALUE == 1
        assert reloaded_no_rt is False

        # Inside Streamlit runtime: detects stale module and reloads it.
        delattr(mod_no_rt, "_yatton_file_sig")
        monkeypatch.setattr(explorer_app.st.runtime, "exists", lambda: True)
        mod_fresh, reloaded_fresh = explorer_app._load_sibling_module(mod_name)
        assert reloaded_fresh is True
        assert mod_fresh.VALUE == 2
        assert mod_fresh.EXTRA == "local_daily_modelled"

        # Subsequent rerun with unchanged file: skips reload.
        mod_again, reloaded_again = explorer_app._load_sibling_module(mod_name)
        assert reloaded_again is False
        assert mod_again is mod_fresh

        # Dependency-triggered force reload still reloads inside Streamlit.
        mod_forced, reloaded_forced = explorer_app._load_sibling_module(
            mod_name, force_reload=True
        )
        assert reloaded_forced is True
        assert mod_forced.VALUE == 2
    finally:
        sys.modules.pop(mod_name, None)
    assert (
        "[Weather data by Open-Meteo.com](https://open-meteo.com/)"
        in explorer_app.OPEN_METEO_ATTRIBUTION_MD
    )
    assert (
        "[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)"
        in explorer_app.OPEN_METEO_ATTRIBUTION_MD
    )


def test_extreme_and_chart_helpers_ignore_non_finite_and_nullable_flags() -> None:
    ext_df = pd.DataFrame(
        {
            "date": pd.to_datetime(["2024-07-01", "2024-07-02", "2024-07-03"]),
            "temp_max_c": [25.0, float("inf"), float("-inf")],
        }
    )
    val, sub = explorer_app._extract_extreme_with_ties(
        ext_df, "temp_max_c", ascending=False, short_no_year=False
    )
    assert val == 25.0
    assert "1 Jul 2024" in sub

    wet_df = pd.DataFrame(
        {
            "date": pd.to_datetime(["2024-07-01", "2024-07-02", "2024-07-03"]),
            "precip_mm": [12.0, 50.0, 40.0],
            "is_precip_not_recorded": [np.nan, False, False],
            "is_repeat": [False, False, False],
            "is_precip_modelled": [False, True, False],
            "is_imputed": [False, False, True],
            "is_trace": [np.nan, False, False],
        }
    )
    r_val, r_sub = explorer_app._extract_wettest_day(
        wet_df, use_gap_fill=False, short_no_year=False, period_label="month"
    )
    assert r_val == 12.0
    assert "1 Jul 2024" in r_sub
    assert "Modelled away span" not in r_sub

    # With use_modelled_gaps=True, modelled away-span rainfall wins (still excludes is_imputed)
    # and carries the inline 'Modelled away span' label.
    rm_val, rm_sub = explorer_app._extract_wettest_day(
        wet_df,
        use_gap_fill=False,
        use_modelled_gaps=True,
        short_no_year=False,
        period_label="month",
    )
    assert rm_val == 50.0
    assert rm_sub == "2 Jul 2024 · Modelled away span"

    # Tied between an observed day and a modelled day flags 'Modelled away span'.
    tie_wet_df = wet_df.copy()
    tie_wet_df.loc[0, "precip_mm"] = 50.0
    tie_val, tie_sub = explorer_app._extract_wettest_day(
        tie_wet_df,
        use_gap_fill=False,
        use_modelled_gaps=True,
        short_no_year=True,
        period_label="month",
    )
    assert tie_val == 50.0
    assert tie_sub == "1 Jul (+1 tie) · Modelled away span"

    rolling = pd.DataFrame(
        {
            "year": [1990, 1991, 1992],
            "warm_rolling_index": [1.0, float("inf"), 1.5],
            "cold_rolling_index": [0.8, 0.9, float("nan")],
        }
    )
    fig = explorer_app.build_record_index_chart(
        "Temperature records",
        rolling,
        [
            ("warm_rolling_index", "Warm records", "#C0392B"),
            ("cold_rolling_index", "Cold records", "#2980B9"),
        ],
        mode="Local records",
    )
    assert len(fig.data) == 2
    assert list(fig.data[0].x) == [1990, 1992]


def test_step_otd_day_handles_leap_day_and_year_wrap() -> None:
    assert explorer_app._step_otd_day(6, 2, -1) == (6, 1)
    assert explorer_app._step_otd_day(6, 2, 1) == (6, 3)
    assert explorer_app._step_otd_day(1, 1, -1) == (12, 31)
    assert explorer_app._step_otd_day(12, 31, 1) == (1, 1)
    assert explorer_app._step_otd_day(2, 28, 1) == (2, 29)
    assert explorer_app._step_otd_day(2, 29, 1) == (3, 1)
    assert explorer_app._step_otd_day(3, 1, -1) == (2, 29)
    assert explorer_app._step_otd_day(2, 31, 1) == (3, 1)


def test_rank_summary_formatters_year_month_and_day() -> None:
    yr = {
        "precip_mm": {"eligible": True, "n": 40, "rank_high": 2, "rank_low": 39},
        "temp_midrange_c": {"eligible": True, "n": 40, "rank_high": 35, "rank_low": 6},
    }
    yr_s = explorer_app._format_year_rank_summary(yr)
    assert len(yr_s["lines_html"]) == 2
    assert "2nd wettest year ever" in yr_s["lines_html"][0]
    assert "Top 10 wettest" in yr_s["lines_html"][0]
    assert "6th coolest year ever" in yr_s["lines_html"][1]
    assert "2nd wettest year ever" in yr_s["top3_notes"]
    assert yr_s["note"] == ""

    yr_partial = {
        "precip_mm": {"eligible": False, "n": 40, "rank_high": None, "rank_low": None},
        "temp_midrange_c": {"eligible": False, "n": 40, "rank_high": None, "rank_low": None},
    }
    assert explorer_app._format_year_rank_summary(yr_partial)["note"] == (
        "Rank shown for complete years only."
    )

    mo = {
        "precip_sum_mm": {
            "eligible": True,
            "month_name": "June",
            "same_month": {"n": 40, "rank_high": 3, "rank_low": 38},
            "all_time": {"n": 500, "rank_high": 8, "rank_low": 493},
        },
        "temp_midrange_mean_c": {
            "eligible": False,
            "month_name": "June",
            "same_month": {"n": 40, "rank_high": None, "rank_low": None},
            "all_time": {"n": 500, "rank_high": None, "rank_low": None},
        },
    }
    mo_s = explorer_app._format_month_rank_summary(mo)
    assert len(mo_s["lines_html"]) == 1
    assert "3rd wettest June ever, and 8th wettest month overall" in mo_s["lines_html"][0]
    assert "Top 10 June" in mo_s["lines_html"][0]
    assert "Top 10 all-time" in mo_s["lines_html"][0]
    assert mo_s["all_time_notes"] == ["8th wettest month overall"]
    assert mo_s["note"] == "Rank shown for complete months only."

    dry_row = pd.Series({"precip_mm": 0.0, "is_precip_not_recorded": False, "is_trace": False})
    day_ranks = {
        "temp_max_c": {
            "date": {"n": 40, "rank_high": 2, "rank_low": 39},
            "month": {"n": 1326, "rank_high": 370, "rank_low": 957},
            "all_time": {"n": 15197, "rank_high": 5, "rank_low": 15193},
        },
        "temp_min_c": {
            "date": {"n": 40, "rank_high": 30, "rank_low": 11},
            "month": {"n": 1326, "rank_high": 900, "rank_low": 427},
            "all_time": {"n": 15197, "rank_high": 12000, "rank_low": 3198},
        },
        "precip_mm": {
            "date": {"n": 40, "rank_high": 25, "rank_low": 1},
            "month": {"n": 1326, "rank_high": 700, "rank_low": 1},
            "all_time": {"n": 15197, "rank_high": 8000, "rank_low": 1},
        },
    }
    day_s = explorer_app._format_day_rank_summary(date(2024, 12, 14), dry_row, day_ranks)
    # Dry day shows share of dry days per pool without implying a top-10 record.
    assert len(day_s["lines_html"]) == 3
    assert "2nd warmest of 40 14 December dates (top 5%)" in day_s["lines_html"][0]
    assert "in warmest 28% of December days" in day_s["lines_html"][0]
    assert "5th warmest of 15,197 days overall (top &lt; 1%)" in day_s["lines_html"][0]
    assert "Top 10 14 December" in day_s["lines_html"][0]
    assert "Top 10 all-time" in day_s["lines_html"][0]
    assert day_s["all_time_notes"] == ["5th warmest day overall (max temp)"]
    assert "in coldest 28% of 14 December dates" in day_s["lines_html"][1]
    assert (
        "dry (40% of 14 December dates · 47% of December days · 47% of days overall)"
        in day_s["lines_html"][2]
    )
    assert "Top 10" not in day_s["lines_html"][2]

    wet_row = pd.Series({"precip_mm": 10.4, "is_precip_not_recorded": False, "is_trace": False})
    wet_ranks = {
        **day_ranks,
        "precip_mm": {
            "date": {"n": 30, "rank_high": 4, "rank_low": 27},
            "month": {"n": 837, "rank_high": 125, "rank_low": 709},
            "all_time": {"n": 10926, "rank_high": 1070, "rank_low": 9832},
        },
    }
    wet_s = explorer_app._format_day_rank_summary(date(2024, 12, 14), wet_row, wet_ranks)
    assert len(wet_s["lines_html"]) == 3
    assert "4th wettest of 30 14 December dates (top 13%)" in wet_s["lines_html"][2]
    assert "in wettest 15% of December days" in wet_s["lines_html"][2]
    assert "in wettest 10% of days overall" in wet_s["lines_html"][2]
    assert "Top 10 14 December" in wet_s["lines_html"][2]


def test_homog_chart_note_and_shift_marker_controls() -> None:
    note_c = explorer_app._homog_chart_note(False, kind="temps")
    assert "−1.7 °C" in note_c
    assert "10 December 1983" in note_c
    assert "1981–1983" in note_c
    assert note_c.count(". ") == 0 and note_c.endswith(".")

    note_f = explorer_app._homog_chart_note(True, kind="frost")
    assert "32 °F" in note_f
    assert "−3.0 °F" in note_f

    ann = pd.DataFrame(
        {
            "year": [2003, 2004, 2005, 2006],
            "temp_midrange_c": [10.0, 10.5, 9.5, 10.1],
            "temp_min_c": [-3.0, -2.5, -5.0, -4.5],
            "frost_days": [25, 27, 41, 40],
            "passes_temp_year": [True, True, True, True],
            "is_complete_year": [True, True, True, True],
        }
    )

    anom_on = explorer_app.build_annual_temp_anomaly_chart(ann, show_shift_marker=False)
    anom_off = explorer_app.build_annual_temp_anomaly_chart(ann, show_shift_marker=True)
    assert not any("2004–2005 shift" in str(a.text) for a in anom_on.layout.annotations)
    assert any("2004–2005 shift" in str(a.text) for a in anom_off.layout.annotations)

    metric_on = explorer_app.build_annual_metric_trend_chart(
        ann, "temp_min_c", show_shift_marker=False
    )
    metric_off = explorer_app.build_annual_metric_trend_chart(
        ann, "frost_days", show_shift_marker=True
    )
    assert not any("2004–2005 shift" in str(a.text) for a in metric_on.layout.annotations)
    assert any("2004–2005 shift" in str(a.text) for a in metric_off.layout.annotations)


def test_about_page_explains_homogenisation_and_separates_read_only_paragraph() -> None:
    from streamlit.testing.v1 import AppTest

    def _run_about() -> None:
        import app as _app
        import pandas as _pd

        daily = _pd.DataFrame({"date": _pd.to_datetime(["2025-01-01"])})
        om = _pd.DataFrame({"date": _pd.to_datetime(["2025-01-01"])})
        _app._render_about(daily, om)

    at = AppTest.from_function(_run_about)
    at.run(timeout=15)
    assert not at.exception
    blocks = [str(md.value) for md in at.markdown]
    homog_idx = next(
        i for i, b in enumerate(blocks) if b.startswith("**Adjusting pre-2005 overnight lows")
    )
    ro_idx = next(i for i, b in enumerate(blocks) if b.startswith("**Read-only explorer:**"))
    assert homog_idx < ro_idx
    assert not blocks[ro_idx].lstrip().startswith("-")
    full_text = "\n".join(blocks)
    assert "10 December 1983" in full_text
    assert "1981–1983" in full_text
    assert ".csv" not in full_text
    assert "M3b_harm1_cov_ridge" not in full_text


def test_heatmaps_adjust_tmin_midrange_and_frost_independently() -> None:
    from streamlit.testing.v1 import AppTest

    def _run_hm() -> None:
        import app as _app
        import pandas as _pd

        dates = _pd.to_datetime(["2000-01-01", "2000-01-02"])
        raw = _pd.DataFrame(
            {
                "date": dates,
                "year": [2000, 2000],
                "month": [1, 1],
                "temp_max_c": [8.0, 9.0],
                "temp_min_c": [2.0, 3.0],
                "temp_midrange_c": [5.0, 6.0],
                "is_repeat": [False, False],
                "is_tmin_modelled": [False, False],
                "qc_flag": ["ok", "ok"],
            }
        )
        homog = raw.copy()
        homog["temp_min_c"] = [-1.0, 0.0]
        homog["temp_midrange_c"] = [3.5, 4.5]
        monthly = _pd.DataFrame(
            {
                "year_month": ["2000-01"],
                "year": [2000],
                "month": [1],
                "temp_midrange_mean_c": [5.5],
                "frost_days_le_0c": [0.0],
                "passes_temp_gate": [True],
                "passes_precip_gate": [True],
                "precip_sum_mm": [10.0],
                "wet_days_ge_1mm": [1.0],
                "trace_days": [0.0],
            }
        )
        homog_monthly = monthly.copy()
        homog_monthly["temp_midrange_mean_c"] = [4.0]
        homog_monthly["frost_days_le_0c"] = [2.0]
        om = _pd.DataFrame(columns=["date", "year", "month"])
        _app._render_heatmaps(
            raw,
            monthly,
            om,
            False,
            False,
            homog_merged=homog,
            homog_monthly=homog_monthly,
            has_homog_data=True,
        )

    at = AppTest.from_function(_run_hm)
    at.run(timeout=15)
    assert not at.exception

    # Min temperature toggle on by default, turning it off leaves midrange/frost on.
    at.selectbox(key="hm_g_metric").set_value("Min temperature").run(timeout=15)
    t_min = at.toggle(key="homog_hm_temp_min_c")
    assert t_min.value is True
    assert any("10 December 1983 to 31 December 2004" in str(c.value) for c in at.caption)
    t_min.set_value(False).run(timeout=15)
    assert not any("10 December 1983 to 31 December 2004" in str(c.value) for c in at.caption)
    assert not any("Adjusted lows" in str(md.value) for md in at.markdown)
    assert not any("Unadjusted" in str(md.value) for md in at.markdown)

    at.selectbox(key="hm_g_metric").set_value("Frost days (min ≤ 0 °C)").run(timeout=15)
    assert at.toggle(key="homog_hm_frost_days_le_0c").value is True
    assert any("10 December 1983 to 31 December 2004" in str(c.value) for c in at.caption)

    at.selectbox(key="hm_g_metric").set_value("Daily average (midrange)").run(timeout=15)
    assert at.toggle(key="homog_hm_temp_midrange_c").value is True
    assert any("10 December 1983 to 31 December 2004" in str(c.value) for c in at.caption)

    # Returning to Min temperature preserves the off state independently.
    at.selectbox(key="hm_g_metric").set_value("Min temperature").run(timeout=15)
    assert at.toggle(key="homog_hm_temp_min_c").value is False


def test_app_has_no_global_homog_toggle_and_independent_chart_toggles(tmp_path: Path) -> None:
    from streamlit.testing.v1 import AppTest

    dates = pd.date_range("1991-01-01", "2020-12-31", freq="D")
    daily_df = pd.DataFrame(
        {
            "date": dates.strftime("%Y-%m-%d"),
            "temp_max_c": 15.0,
            "temp_min_c": 5.0,
            "temp_midrange_c": 10.0,
            "precip_mm": 1.0,
            "is_trace": False,
            "is_repeat": False,
        }
    )
    ym_idx = pd.period_range("1991-01", "2020-12", freq="M")
    monthly_df = pd.DataFrame(
        {
            "year_month": ym_idx.strftime("%Y-%m"),
            "passes_temp_gate": True,
            "passes_precip_gate": True,
            "temp_max_mean_c": 15.0,
            "temp_min_mean_c": 5.0,
            "temp_midrange_mean_c": 10.0,
            "precip_sum_mm": 30.0,
            "wet_days_ge_1mm": 10,
            "frost_days_le_0c": 2,
            "frost_days_le_0c_scaled": 2.0,
            "expected_days": ym_idx.days_in_month,
            "trace_days": 0,
        }
    )
    homog_df = pd.DataFrame(
        {
            "date": dates.strftime("%Y-%m-%d"),
            "temp_min_homog_c": [4.0 if d.year < 2005 else 5.0 for d in dates],
            "temp_midrange_homog_c": [9.5 if d.year < 2005 else 10.0 for d in dates],
            "homog_applied": [d.year < 2005 for d in dates],
            "homog_era": ["pre_2005_move" if d.year < 2005 else "post_2005_move" for d in dates],
            "homog_note": "ok",
        }
    )
    om_df = pd.DataFrame(
        {
            "date": dates.strftime("%Y-%m-%d"),
            "temp_max_c": 15.0,
            "temp_min_c": 5.0,
            "temp_mean_c": 10.0,
            "precip_mm": 1.0,
            "sunshine_hours": 4.0,
        }
    )
    daily_p = tmp_path / "local_daily.csv"
    monthly_p = tmp_path / "local_monthly.csv"
    homog_p = tmp_path / "local_daily_homogenised.csv"
    om_p = tmp_path / "yatton.csv"
    daily_df.to_csv(daily_p, index=False)
    monthly_df.to_csv(monthly_p, index=False)
    homog_df.to_csv(homog_p, index=False)
    om_df.to_csv(om_p, index=False)

    def _run_app(dp_str: str, mp_str: str, hp_str: str, om_str: str) -> None:
        from pathlib import Path as _Path

        import app as _app
        import station_store as _ss

        dp = _Path(dp_str)
        mp = _Path(mp_str)
        hp = _Path(hp_str)
        op = _Path(om_str)
        _orig = _ss.DataPaths
        try:
            _ss.DataPaths = lambda: _orig(  # type: ignore[misc]
                local_daily=dp,
                local_daily_filled=dp.parent / "missing_filled.csv",
                local_daily_modelled=dp.parent / "missing_modelled.csv",
                local_daily_homogenised=hp,
                local_monthly=mp,
                local_original_entered=dp.parent / "missing_orig.csv",
                local_metadata=dp.parent / "missing_meta.json",
                open_meteo=op,
                pipeline_config=dp.parent / "missing_cfg.json",
                station_history=dp.parent / "missing_hist.csv",
                uk_milestones=dp.parent / "missing_uk.csv",
            )
            _app.main()
        finally:
            _ss.DataPaths = _orig  # type: ignore[misc]

    at = AppTest.from_function(
        _run_app, args=(str(daily_p), str(monthly_p), str(homog_p), str(om_p))
    )
    at.run(timeout=30)
    assert not at.exception
    toggle_keys = [t.key for t in at.toggle]
    assert "global_homog_tmin" not in toggle_keys
    assert "homog_ov_anom" in toggle_keys
    assert "homog_ov_coldest" in toggle_keys
    assert "homog_ov_frost" not in toggle_keys
    assert at.toggle(key="homog_ov_anom").value is True
    assert at.toggle(key="homog_ov_coldest").value is True
    assert any(
        "More annual trends (frost days, wettest day, and wet days)" in str(c.value)
        for c in at.caption
    )
    ov_headings = [
        str(md.value)
        for md in at.markdown
        if 'class="chart-heading"' in str(md.value) or "class='chart-heading'" in str(md.value)
    ]
    assert len(ov_headings) == 4
    assert "Annual midrange temperature anomaly (°C) vs 1991–2020 baseline" in ov_headings[0]
    assert "9.77 °C" in ov_headings[0]
    assert "— adjusted" in ov_headings[0]
    assert "Annual trend — Total rainfall (mm)" in ov_headings[1]
    assert "Annual warmest day (°C)" in ov_headings[2]
    assert "Annual coldest night (°C) — adjusted" in ov_headings[3]

    # Turning one chart off leaves the other on and shows no warning callout banner.
    at.toggle(key="homog_ov_coldest").set_value(False).run(timeout=30)
    assert not at.exception
    assert at.toggle(key="homog_ov_coldest").value is False
    assert at.toggle(key="homog_ov_anom").value is True
    all_md = "\n".join(str(md.value) for md in at.markdown)
    assert "Minimum-temperature charts are showing unadjusted readings" not in all_md
    assert "Unadjusted" not in all_md
    assert "Adjusted lows" in all_md

    # Switch to Trends and back: selector is removed, all 9 charts render, toggles stay independent.
    at.session_state["active_view"] = "Trends"
    at.run(timeout=30)
    assert not at.exception
    assert "tr_sec" not in [sb.key for sb in at.selectbox]
    tr_headings = [
        str(md.value)
        for md in at.markdown
        if 'class="chart-heading"' in str(md.value) or "class='chart-heading'" in str(md.value)
    ]
    assert len(tr_headings) == 9
    assert "Annual midrange temperature anomaly (°C) vs 1991–2020 baseline" in tr_headings[0]
    assert "9.77 °C" in tr_headings[0]
    assert "Annual warmest day (°C)" in tr_headings[1]
    assert "Annual coldest night (°C) — Local records — adjusted" in tr_headings[2]
    assert "Annual frost days (min ≤ 0 °C) — Local records — adjusted" in tr_headings[3]
    assert "Annual trend — Total rainfall (mm)" in tr_headings[4]
    assert "Annual wettest day (mm)" in tr_headings[5]
    assert "Annual wet days (≥ 1.0 mm)" in tr_headings[6]
    assert "Temperature records — 10-year rolling index — adjusted" in tr_headings[7]
    assert "Rainfall records — 10-year rolling index" in tr_headings[8]
    tr_toggles = [t.key for t in at.toggle]
    assert "homog_tr_anom" in tr_toggles
    assert "homog_tr_coldest" in tr_toggles
    assert "homog_tr_frost" in tr_toggles
    assert "homog_tr_rec_temp" in tr_toggles
    assert at.toggle(key="homog_tr_anom").value is True
    assert at.toggle(key="homog_tr_coldest").value is True
    assert at.toggle(key="homog_tr_frost").value is True
    assert at.toggle(key="homog_tr_rec_temp").value is True

    # Open-Meteo mode renders cleanly without local-only homogenisation toggles.
    at.radio(key="tr_src").set_value("Open-Meteo").run(timeout=30)
    assert not at.exception
    om_toggles = [t.key for t in at.toggle]
    assert "homog_tr_anom" not in om_toggles
    assert "homog_tr_coldest" not in om_toggles
    assert "homog_tr_frost" not in om_toggles
    assert "homog_tr_rec_temp" not in om_toggles

    # Return to Local records and verify independent toggle changes persist.
    at.radio(key="tr_src").set_value("Local records").run(timeout=30)
    assert not at.exception
    at.toggle(key="homog_tr_rec_temp").set_value(False).run(timeout=30)
    assert not any("All columns: unadjusted" in str(c.value) for c in at.caption)

    at.session_state["active_view"] = "Overview"
    at.run(timeout=30)
    assert at.toggle(key="homog_ov_coldest").value is False
    assert at.toggle(key="homog_ov_anom").value is True


def test_enrich_local_annual_summary_forwards_use_modelled_gaps() -> None:
    import explorer_core as _ec

    daily = pd.DataFrame(
        {
            "date": pd.to_datetime(["2024-05-01", "2024-05-02"]),
            "year": [2024, 2024],
            "temp_max_c": [20.0, 21.0],
            "temp_min_c": [10.0, 11.0],
            "precip_mm": [2.0, 45.0],
            "is_repeat": [False, True],
            "is_precip_modelled": [False, True],
            "is_precip_not_recorded": [False, False],
        }
    )
    ann = pd.DataFrame({"year": [2024]})
    obs_out = _ec.enrich_local_annual_summary(
        ann, daily, use_gap_fill=False, use_modelled_gaps=False
    )
    mod_out = _ec.enrich_local_annual_summary(
        ann, daily, use_gap_fill=False, use_modelled_gaps=True
    )
    assert obs_out.loc[0, "precip_max_mm"] == 2.0
    assert mod_out.loc[0, "precip_max_mm"] == 45.0


def test_detail_views_homog_toggles_off_by_default_and_date_scoped() -> None:
    from streamlit.testing.v1 import AppTest

    def _run_month_window() -> None:
        import datetime as _dt

        import app as _app
        import pandas as _pd
        import streamlit as _st

        dates = _pd.to_datetime(["2000-01-01", "2000-01-02", "2020-01-01", "2020-01-02"])
        raw = _pd.DataFrame(
            {
                "date": dates,
                "year": dates.year,
                "month": dates.month,
                "day": dates.day,
                "year_month": dates.strftime("%Y-%m"),
                "temp_max_c": [8.0, 9.0, 10.0, 11.0],
                "temp_min_c": [2.0, 3.0, 4.0, 5.0],
                "temp_midrange_c": [5.0, 6.0, 7.0, 8.0],
                "precip_mm": [0.0, 1.0, 0.0, 2.0],
                "is_trace": [False, False, False, False],
                "is_repeat": [False, False, False, False],
                "is_precip_not_recorded": [False, False, False, False],
                "qc_flag": ["ok"] * 4,
            }
        )
        homog = raw.copy()
        homog.loc[homog["year"] == 2000, "temp_min_c"] = [0.0, 1.0]
        monthly = _pd.DataFrame(
            {
                "year_month": ["2000-01", "2020-01"],
                "year": [2000, 2020],
                "month": [1, 1],
                "temp_max_mean_c": [8.5, 10.5],
                "temp_min_mean_c": [2.5, 4.5],
                "temp_midrange_mean_c": [5.5, 7.5],
                "precip_sum_mm": [1.0, 2.0],
                "wet_days_ge_1mm": [1.0, 1.0],
                "wet_days_ge_1mm_scaled": [1.0, 1.0],
                "frost_days_le_0c": [0.0, 0.0],
                "frost_days_le_0c_scaled": [0.0, 0.0],
                "precip_sum_mm_scaled": [1.0, 2.0],
                "trace_days": [0.0, 0.0],
                "passes_temp_gate": [True, True],
                "passes_precip_gate": [True, True],
            }
        )
        sel_y = int(_st.session_state.get("test_sel_year", 2000))
        _st.session_state["selected_year"] = sel_y
        _st.session_state["selected_month"] = 1
        _app._render_month(
            raw,
            monthly,
            _dt.date(2020, 1, 2),
            False,
            False,
            homog_merged=homog,
            has_homog_data=True,
        )

    at = AppTest.from_function(_run_month_window)
    at.run(timeout=15)
    assert not at.exception
    assert at.toggle(key="homog_mo_temp").value is False
    assert not any("Adjusted lows" in str(md.value) for md in at.markdown)
    assert not any("Unadjusted" in str(md.value) for md in at.markdown)

    # Post-2005 month hides the toggle entirely with no Unadjusted label.
    at.session_state["test_sel_year"] = 2020
    at.run(timeout=15)
    assert not at.exception
    assert "homog_mo_temp" not in [t.key for t in at.toggle]
    assert not any("Unadjusted" in str(md.value) for md in at.markdown)


def test_year_view_hides_homog_toggle_for_post_2005_years() -> None:
    from streamlit.testing.v1 import AppTest

    def _run_year_view() -> None:
        import datetime as _dt

        import app as _app
        import pandas as _pd
        import streamlit as _st

        dates = _pd.to_datetime(["2000-01-01", "2000-01-02", "2023-01-01", "2023-01-02"])
        raw = _pd.DataFrame(
            {
                "date": dates,
                "year": dates.year,
                "month": dates.month,
                "day": dates.day,
                "year_month": dates.strftime("%Y-%m"),
                "temp_max_c": [8.0, 9.0, 10.0, 11.0],
                "temp_min_c": [2.0, 3.0, 4.0, 5.0],
                "temp_midrange_c": [5.0, 6.0, 7.0, 8.0],
                "precip_mm": [0.0, 1.0, 0.0, 2.0],
                "is_trace": [False, False, False, False],
                "is_repeat": [False, False, False, False],
                "is_precip_not_recorded": [False, False, False, False],
                "qc_flag": ["ok"] * 4,
                "parse_status": ["ok"] * 4,
            }
        )
        homog = raw.copy()
        homog.loc[homog["year"] == 2000, "temp_min_c"] = [0.0, 1.0]
        monthly = _pd.DataFrame(
            {
                "year_month": ["2000-01", "2023-01"],
                "year": [2000, 2023],
                "month": [1, 1],
                "temp_max_mean_c": [8.5, 10.5],
                "temp_min_mean_c": [2.5, 4.5],
                "temp_midrange_mean_c": [5.5, 7.5],
                "precip_sum_mm": [1.0, 2.0],
                "precip_sum_mm_scaled": [1.0, 2.0],
                "wet_days_ge_1mm": [1.0, 1.0],
                "wet_days_ge_1mm_scaled": [1.0, 1.0],
                "frost_days_le_0c": [0.0, 0.0],
                "frost_days_le_0c_scaled": [0.0, 0.0],
                "trace_days": [0.0, 0.0],
                "passes_temp_gate": [True, True],
                "passes_precip_gate": [True, True],
            }
        )
        _st.session_state["selected_year"] = int(_st.session_state.get("test_year", 2023))
        _app._render_year(
            raw,
            monthly,
            _dt.date(2023, 1, 2),
            False,
            False,
            homog_merged=homog,
            has_homog_data=True,
        )

    at = AppTest.from_function(_run_year_view)
    at.run(timeout=15)
    assert not at.exception
    assert "homog_yr_temp" not in [t.key for t in at.toggle]
    assert "homog_yr_cal_temp_min_c" not in [t.key for t in at.toggle]
    assert "homog_yr_cal_temp_midrange_c" not in [t.key for t in at.toggle]

    at.session_state["test_year"] = 2000
    at.run(timeout=15)
    assert not at.exception
    assert at.toggle(key="homog_yr_temp").value is False
    # Heading sits above the toggle, with no duplicate internal figure title.
    assert any("2000 daily temperatures" in str(md.value) for md in at.markdown)
    yr_heading_idx = next(
        i for i, md in enumerate(at.markdown) if "2000 daily temperatures" in str(md.value)
    )
    assert "chart-heading" in str(at.markdown[yr_heading_idx].value)


def test_missing_homog_data_hides_toggles() -> None:
    from streamlit.testing.v1 import AppTest

    def _run_missing() -> None:
        import datetime as _dt

        import app as _app
        import pandas as _pd

        dates = _pd.to_datetime(["2000-01-01", "2005-01-01"])
        raw = _pd.DataFrame(
            {
                "date": dates,
                "year": dates.year,
                "month": dates.month,
                "day": dates.day,
                "year_month": dates.strftime("%Y-%m"),
                "temp_max_c": [8.0, 9.0],
                "temp_min_c": [2.0, 3.0],
                "temp_midrange_c": [5.0, 6.0],
                "precip_mm": [1.0, 2.0],
                "is_trace": [False, False],
                "is_repeat": [False, False],
                "is_precip_not_recorded": [False, False],
                "qc_flag": ["ok", "ok"],
                "parse_status": ["ok", "ok"],
            }
        )
        monthly = _pd.DataFrame(
            {
                "year_month": ["2000-01", "2005-01"],
                "year": [2000, 2005],
                "month": [1, 1],
                "temp_max_mean_c": [8.0, 9.0],
                "temp_min_mean_c": [2.0, 3.0],
                "temp_midrange_mean_c": [5.0, 6.0],
                "precip_sum_mm": [1.0, 2.0],
                "wet_days_ge_1mm": [1.0, 1.0],
                "wet_days_ge_1mm_scaled": [1.0, 1.0],
                "frost_days_le_0c": [0.0, 0.0],
                "frost_days_le_0c_scaled": [0.0, 0.0],
                "precip_sum_mm_scaled": [1.0, 2.0],
                "trace_days": [0.0, 0.0],
                "passes_temp_gate": [True, True],
                "passes_precip_gate": [True, True],
            }
        )
        _app._render_overview(
            raw,
            monthly,
            _dt.date(2000, 1, 1),
            _dt.date(2005, 1, 1),
            False,
            False,
            homog_merged=None,
            has_homog_data=False,
        )

    at = AppTest.from_function(_run_missing)
    at.run(timeout=15)
    assert not at.exception
    assert len(at.toggle) == 0
    assert not any("Adjusted lows" in str(md.value) for md in at.markdown)
    assert not any("Unadjusted" in str(md.value) for md in at.markdown)


def test_modelled_away_span_labels_on_overview_and_storms() -> None:
    from streamlit.testing.v1 import AppTest

    def _run_views(use_mod: bool) -> None:
        import datetime as _dt

        import app as _app
        import pandas as _pd

        dates = _pd.to_datetime(["2024-06-01", "2024-06-02", "2024-06-03"])
        merged = _pd.DataFrame(
            {
                "date": dates,
                "year": [2024, 2024, 2024],
                "month": [6, 6, 6],
                "day": [1, 2, 3],
                "temp_max_c": [20.0, 29.0, 19.0],
                "temp_min_c": [10.0, 11.0, 9.0],
                "temp_midrange_c": [15.0, 20.0, 14.0],
                "precip_mm": [10.0, 42.0, 0.0],
                "is_trace": [False, False, False],
                "is_repeat": [False, True, False],
                "is_precip_not_recorded": [False, False, False],
                "is_imputed": [False, False, False],
                "is_modelled": [False, True, False],
                "is_tmax_modelled": [False, True, False],
                "is_tmin_modelled": [False, False, False],
                "is_precip_modelled": [False, True, False],
                "om_wind_gusts_max_kmh": [25.0, 68.0, 15.0],
                "om_surface_pressure_min_hpa": [1012.0, 991.0, 1020.0],
                "om_summary": ["", "Heavy rain", ""],
                "qc_flag": ["", "", ""],
            }
        )
        monthly = _pd.DataFrame(
            {
                "year_month": ["2024-06"],
                "year": [2024],
                "month": [6],
                "temp_max_mean_c": [19.5],
                "temp_min_mean_c": [9.5],
                "temp_midrange_mean_c": [14.5],
                "precip_sum_mm": [52.0],
                "wet_days_ge_1mm": [2.0],
                "frost_days_le_0c": [0.0],
                "trace_days": [0.0],
                "passes_temp_gate": [True],
                "passes_precip_gate": [True],
            }
        )
        _app._render_overview(
            merged,
            monthly,
            _dt.date(2024, 6, 1),
            _dt.date(2024, 6, 3),
            False,
            use_mod,
        )
        _app._render_stories(merged, False, use_mod)

    # Off (observed only): no modelled away-span labels, observed 10.0 mm wins.
    at_off = AppTest.from_function(_run_views, args=(False,))
    at_off.run(timeout=15)
    assert not at_off.exception
    at_off.radio(key="st_cat").set_value("Biggest storms").run(timeout=15)
    off_md = "\n".join(str(md.value) for md in at_off.markdown)
    assert "42.0 mm" not in off_md
    assert "10.0 mm" in off_md

    # On: Wettest day ever tile, Top-10 card, and Biggest storms row show 42.0 mm + label.
    at_on = AppTest.from_function(_run_views, args=(True,))
    at_on.run(timeout=15)
    assert not at_on.exception
    at_on.radio(key="rb_level").set_value("Days").run(timeout=15)
    at_on.radio(key="rb_cat").set_value("Wettest").run(timeout=15)
    at_on.radio(key="st_cat").set_value("Biggest storms").run(timeout=15)
    on_md = "\n".join(str(md.value) for md in at_on.markdown)
    assert "42.0 mm" in on_md
    assert "2 Jun 2024 · Modelled away span" in on_md
    assert "Gust 68.0 km/h · Min press 991 hPa · Modelled away span" in on_md
    assert on_md.count("Modelled away span") >= 3
