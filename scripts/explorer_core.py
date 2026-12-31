#!/usr/bin/env python3
# Pure-Python explorer calculations shared by the Streamlit app and static exporter.
from __future__ import annotations

import calendar
import math
import sys
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import record_context as rc  # noqa: E402

OPEN_METEO_MIN_YEAR = 1981
OPEN_METEO_URL = "https://open-meteo.com/"
CC_BY_4_URL = "https://creativecommons.org/licenses/by/4.0/"
TRAILING_MEAN_COLOR = "#2F3640"
OPEN_METEO_OVERLAY_COLOR = "#0f766e"
MISSING_CELL_BG = "#cbd5e1"
UI_RAIN_COLORSCALE = [
    [0.0, "#eff6ff"],
    [0.12, "#93C5FD"],
    [0.45, "#2563EB"],
    [1.0, "#1E3A8A"],
]
HOMOG_ADJUST_START = date(1983, 12, 10)
HOMOG_ADJUST_END = date(2004, 12, 31)
DOCS_DIR = SCRIPTS_DIR.parent / "docs"
USER_GUIDE_PATH = DOCS_DIR / "00_general_user_guide.md"
METHODOLOGICAL_ANNEXES: tuple[dict[str, str], ...] = (
    {
        "id": "annex-1",
        "title": "Annex 1: Data dictionary",
        "summary_label": "Read Annex 1: Data dictionary",
        "filename": "01_annex_data_dictionary.md",
    },
    {
        "id": "annex-2",
        "title": "Annex 2: Homogenisation of the 2004–2005 shift",
        "summary_label": "Read Annex 2: Homogenisation of the 2004–2005 shift",
        "filename": "02_annex_homogenisation_2004_shift.md",
    },
    {
        "id": "annex-3",
        "title": "Annex 3: Record-breaking weather methodology",
        "summary_label": "Read Annex 3: Record-breaking weather methodology",
        "filename": "03_annex_record_breaking_weather.md",
    },
)
MODEL_GAPS_ON_NOTICE = (
    'Temperature extremes and rainfall totals recorded after multi-day "away" periods '
    "are now assigned to individual days based on when Open-Meteo data says these "
    "events are likely to have happened. See About page for more information"
)


def clean_text(val: Any, default: str = "") -> str:
    """Return a stripped string or ``default`` when ``val`` is missing/NaN/blank."""
    if val is None or pd.isna(val):
        return default
    txt = str(val).strip()
    return txt if txt else default


def convert_series(series: pd.Series, kind: str, imperial: bool) -> pd.Series:
    """Convert a metric pandas Series to Imperial units when requested."""
    if not imperial:
        return series
    if kind == "temp":
        return series * 9.0 / 5.0 + 32.0
    if kind == "rain":
        return series / 25.4
    return series


def convert_value(val: float, kind: str, imperial: bool) -> float:
    """Convert a single metric scalar value to Imperial units when requested."""
    if not imperial:
        return val
    if kind == "temp":
        return rc.c_to_f(val)
    if kind == "rain":
        return rc.mm_to_in(val)
    return val


def display_unit(spec: dict[str, Any], imperial: bool) -> str:
    """Return the display unit label for a metric specification."""
    if spec["kind"] == "temp":
        return rc.temp_unit_label(imperial)
    if spec["kind"] == "rain":
        return rc.rain_unit_label(imperial)
    return str(spec["unit"])


def display_decimals(spec: dict[str, Any], imperial: bool) -> int:
    """Return the display decimal precision for a metric specification."""
    if spec["kind"] == "rain" and imperial:
        return 2
    return int(spec["decimals"])


def overlaps_homog_window(start_d: date, end_d: date) -> bool:
    """Return True if [start_d, end_d] overlaps 10 December 1983 to 31 December 2004."""
    return start_d <= HOMOG_ADJUST_END and end_d >= HOMOG_ADJUST_START


def df_overlaps_homog_window(df: pd.DataFrame) -> bool:
    """Return True if any date in df falls within 10 December 1983 to 31 December 2004."""
    if df.empty or "date" not in df.columns:
        return False
    dts = pd.to_datetime(df["date"], errors="coerce").dropna()
    if dts.empty:
        return False
    return overlaps_homog_window(dts.min().date(), dts.max().date())


def count_logged_days(df: pd.DataFrame) -> int:
    """Count non-repeat, non-omitted observation days in a local daily frame."""
    if df.empty:
        return 0
    is_rep = (
        rc._bool_mask(df["is_repeat"])
        if "is_repeat" in df.columns
        else pd.Series(False, index=df.index)
    )
    is_omit = (
        df["qc_flag"].astype(str).str.contains("omitted_row", na=False)
        if "qc_flag" in df.columns
        else pd.Series(False, index=df.index)
    )
    return int((~is_rep & ~is_omit).sum())


def clip_open_meteo(
    om: pd.DataFrame,
    *,
    min_year: int = OPEN_METEO_MIN_YEAR,
    max_year: int | None = None,
) -> pd.DataFrame:
    """Clip Open-Meteo rows strictly to ``min_year..max_year`` (never before 1981)."""
    if om.empty or "year" not in om.columns:
        return om.copy()
    floor_year = max(OPEN_METEO_MIN_YEAR, int(min_year))
    years = pd.to_numeric(om["year"], errors="coerce")
    mask = years >= floor_year
    if max_year is not None:
        mask &= years <= int(max_year)
    return om.loc[mask].copy()


def format_extreme_date_label(
    d_val: Any,
    *,
    short_no_year: bool,
    extra_ties: int = 0,
) -> str:
    """Format an extreme-record date with optional tie suffix (e.g. '14 Jul (+1 tie)')."""
    base = (
        rc.format_day_month(int(d_val.month), int(d_val.day), short_month=True)
        if short_no_year
        else rc.format_uk_date_short(d_val)
    )
    if extra_ties <= 0:
        return base
    noun = "tie" if extra_ties == 1 else "ties"
    return f"{base} (+{extra_ties} {noun})"


def extract_extreme_with_ties(
    df: pd.DataFrame,
    col: str,
    *,
    ascending: bool,
    short_no_year: bool = False,
) -> tuple[float | None, str]:
    """Return (extreme_value, earliest_date_with_ties) for finite values in ``col``."""
    if df.empty or col not in df.columns:
        return (None, "")
    nums = pd.to_numeric(df[col], errors="coerce")
    valid = df.assign(_extreme_val=nums.where(np.isfinite(nums))).dropna(subset=["_extreme_val"])
    if valid.empty:
        return (None, "")
    target = float(valid["_extreme_val"].min() if ascending else valid["_extreme_val"].max())
    tied = valid[
        np.isclose(valid["_extreme_val"].to_numpy(dtype=float), target, rtol=0.0, atol=1e-9)
    ].sort_values("date")
    first_date = tied.iloc[0]["date"]
    extra_ties = max(0, len(tied) - 1)
    return (
        target,
        format_extreme_date_label(first_date, short_no_year=short_no_year, extra_ties=extra_ties),
    )


def collapse_repeat_ties(
    frame: pd.DataFrame,
    col: str,
    *,
    use_modelled_gaps: bool = False,
) -> pd.DataFrame:
    """Drop duplicate repeat-span temperatures when building tie counts in observed mode."""
    if use_modelled_gaps or frame.empty or "is_repeat" not in frame.columns:
        return frame
    spans = rc.find_away_spans(frame)
    if not spans:
        return frame
    vals_by_date = dict(zip(frame["date"].dt.date, pd.to_numeric(frame[col], errors="coerce")))
    drop_dates: set[Any] = set()
    for span in spans:
        seen: set[float] = set()
        for d in span.dates:
            v = vals_by_date.get(d)
            if v is None or not math.isfinite(float(v)):
                continue
            fv = round(float(v), 9)
            if fv in seen:
                drop_dates.add(d)
            else:
                seen.add(fv)
    return frame[~frame["date"].dt.date.isin(drop_dates)] if drop_dates else frame


def extract_wettest_day(
    df: pd.DataFrame,
    *,
    use_gap_fill: bool,
    use_modelled_gaps: bool = False,
    short_no_year: bool,
    period_label: str,
    is_not_recorded: bool = False,
) -> tuple[float | None, str]:
    """Return (max_precip_mm, subtext) for single-day rainfall extremes."""
    if is_not_recorded:
        return (None, "Not recorded")
    if df.empty or "precip_mm" not in df.columns:
        return (None, "")
    wp = df
    if "is_precip_not_recorded" in wp.columns:
        not_rec = wp["is_precip_not_recorded"].eq(True)
        if not_rec.all():
            return (None, "Not recorded")
        wp = wp[~not_rec]
    if not use_gap_fill:
        wp = wp[rc.rain_record_valid_mask(wp, use_modelled_gaps=use_modelled_gaps)]
    if wp.empty:
        return (None, "")
    has_trace = bool(wp["is_trace"].eq(True).any()) if "is_trace" in wp.columns else False
    p_num = pd.to_numeric(wp["precip_mm"], errors="coerce")
    if p_num.notna().any():
        val, sub = extract_extreme_with_ties(
            wp, "precip_mm", ascending=False, short_no_year=short_no_year
        )
        if val is not None and val > 0.0:
            if use_modelled_gaps and "is_precip_modelled" in wp.columns:
                tied = wp[np.isclose(p_num.to_numpy(dtype=float), val, rtol=0.0, atol=1e-9)]
                if bool(tied["is_precip_modelled"].eq(True).any()):
                    sub = f"{sub} · Modelled away span" if sub else "Modelled away span"
            return (val, sub)
        if val is not None and val == 0.0:
            return (None, "Trace only" if has_trace else f"Dry {period_label}")
    if has_trace:
        return (None, "Trace only")
    return (None, "")


def extract_extreme_dates(
    df: pd.DataFrame,
    *,
    short_no_year: bool = False,
) -> tuple[float | None, str, float | None, str]:
    """Return (max_val, max_date_label, min_val, min_date_label) for valid rows in ``df``."""
    t_max: float | None = None
    t_max_sub = ""
    t_min: float | None = None
    t_min_sub = ""
    if df.empty:
        return (t_max, t_max_sub, t_min, t_min_sub)
    if "temp_max_c" in df.columns:
        hi_df = df.dropna(subset=["temp_max_c"]).sort_values("temp_max_c", ascending=False).head(1)
        if not hi_df.empty:
            r = hi_df.iloc[0]
            t_max = float(r["temp_max_c"])
            d_val = r["date"]
            t_max_sub = (
                rc.format_day_month(int(d_val.month), int(d_val.day), short_month=True)
                if short_no_year
                else rc.format_uk_date_short(d_val)
            )
    if "temp_min_c" in df.columns:
        lo_df = df.dropna(subset=["temp_min_c"]).sort_values("temp_min_c", ascending=True).head(1)
        if not lo_df.empty:
            r = lo_df.iloc[0]
            t_min = float(r["temp_min_c"])
            d_val = r["date"]
            t_min_sub = (
                rc.format_day_month(int(d_val.month), int(d_val.day), short_month=True)
                if short_no_year
                else rc.format_uk_date_short(d_val)
            )
    return (t_max, t_max_sub, t_min, t_min_sub)


def compute_month_rain_buckets(mp: pd.DataFrame) -> dict[str, int]:
    """Reconcile monthly rainfall days into wet, light, trace, and dry counts."""
    if mp.empty:
        return {"wet": 0, "light": 0, "trace": 0, "dry": 0}
    precip = pd.to_numeric(mp["precip_mm"], errors="coerce")
    is_trace = (
        rc._bool_mask(mp["is_trace"])
        if "is_trace" in mp.columns
        else pd.Series(False, index=mp.index)
    )
    wet = int((precip >= rc.WET_DAY_THRESHOLD_MM).sum())
    light = int(((precip > 0.0) & (precip < rc.WET_DAY_THRESHOLD_MM) & ~is_trace).sum())
    trace = int(is_trace.sum())
    dry = int(((precip == 0.0) & ~is_trace).sum())
    return {"wet": wet, "light": light, "trace": trace, "dry": dry}


def format_month_om_context(mdf: pd.DataFrame) -> str:
    """Build concise Month View Open-Meteo context without modal WMO sky or 0.0 cm snow."""
    parts: list[str] = []
    if "om_sunshine_hours" in mdf.columns:
        sun_m = mdf["om_sunshine_hours"].sum(min_count=1)
        if pd.notna(sun_m):
            parts.append(f"sunshine {float(sun_m):.0f} h")
    if "om_wind_gusts_max_kmh" in mdf.columns:
        gust_m = mdf["om_wind_gusts_max_kmh"].max()
        if pd.notna(gust_m):
            parts.append(f"peak gust {float(gust_m):.1f} km/h")
    if "om_cloud_cover_mean_pct" in mdf.columns:
        cloud_m = mdf["om_cloud_cover_mean_pct"].mean()
        if pd.notna(cloud_m):
            parts.append(f"mean cloud {float(cloud_m):.0f}%")
    if "om_snowfall_cm" in mdf.columns:
        snow_m = mdf["om_snowfall_cm"].sum(min_count=1)
        if pd.notna(snow_m) and float(snow_m) > 0.0:
            parts.append(f"snowfall {float(snow_m):.1f} cm")
    if not parts:
        return ""
    return "Open-Meteo context: " + " · ".join(parts)


def resolve_on_this_day_target(today: date, min_date: date, max_date: date) -> date:
    """Resolve the latest archive date matching ``today``'s month/day, handling 29 Feb safely."""
    try:
        cand = date(max_date.year, today.month, today.day)
    except ValueError:
        cand = date(max_date.year, 3, 1)
    if cand > max_date:
        try:
            cand = date(max_date.year - 1, cand.month, cand.day)
        except ValueError:
            cand = date(max_date.year - 1, 3, 1)
    return max(min_date, min(max_date, cand))


def compute_om_seasonal_summary(om: pd.DataFrame, s_months: tuple[int, ...]) -> tuple[float, float]:
    """Return (mean_temp_c, seasonal_rain_mm) from complete Open-Meteo months in ``s_months``."""
    if om.empty:
        return (float("nan"), float("nan"))
    sub = om[om["month"].isin(s_months)]
    if sub.empty:
        return (float("nan"), float("nan"))
    t_vals: list[float] = []
    p_vals: list[float] = []
    for (y, m), grp in sub.groupby(["year", "month"]):
        min_days = calendar.monthrange(int(y), int(m))[1] - 2
        if int(grp["temp_mean_c"].notna().sum()) >= min_days:
            t_vals.append(float(grp["temp_mean_c"].mean()))
        if int(grp["precip_mm"].notna().sum()) >= min_days:
            p_vals.append(float(grp["precip_mm"].sum(min_count=1)))
    t_avg = float(np.mean(t_vals)) if t_vals else float("nan")
    p_avg = float(np.mean(p_vals)) * 3.0 if p_vals else float("nan")
    return (t_avg, p_avg)


def compute_om_annual_summary(
    om: pd.DataFrame,
    *,
    min_year: int = OPEN_METEO_MIN_YEAR,
    max_year: int | None = None,
) -> pd.DataFrame:
    """Compute complete-year Open-Meteo annual summary metrics clipped to >= 1981."""
    cols = [
        "year",
        "days_logged",
        "expected_days",
        "is_complete_year",
        "passes_temp_year",
        "passes_rain_year",
        "passes_sun_year",
        "temp_mean_c",
        "temp_max_mean_c",
        "temp_min_mean_c",
        "temp_max_c",
        "temp_min_c",
        "precip_mm",
        "precip_max_mm",
        "wet_days",
        "frost_days",
        "sunshine_hours",
    ]
    clipped = clip_open_meteo(om, min_year=min_year, max_year=max_year)
    if clipped.empty or "year" not in clipped.columns:
        return pd.DataFrame(columns=cols)
    rows: list[dict[str, Any]] = []
    for y_raw, grp in clipped.groupby("year"):
        y = int(y_raw)
        expected = 366 if pd.Timestamp(y, 12, 31).is_leap_year else 365
        days_logged = int(len(grp))
        is_complete = days_logged >= expected - 2
        t_mean_s = (
            pd.to_numeric(grp["temp_mean_c"], errors="coerce")
            if "temp_mean_c" in grp.columns
            else pd.Series(dtype=float)
        )
        t_max_s = (
            pd.to_numeric(grp["temp_max_c"], errors="coerce")
            if "temp_max_c" in grp.columns
            else pd.Series(dtype=float)
        )
        t_min_s = (
            pd.to_numeric(grp["temp_min_c"], errors="coerce")
            if "temp_min_c" in grp.columns
            else pd.Series(dtype=float)
        )
        p_s = (
            pd.to_numeric(grp["precip_mm"], errors="coerce")
            if "precip_mm" in grp.columns
            else pd.Series(dtype=float)
        )
        sun_s = (
            pd.to_numeric(grp["sunshine_hours"], errors="coerce")
            if "sunshine_hours" in grp.columns
            else pd.Series(dtype=float)
        )
        passes_temp = is_complete and int(t_mean_s.notna().sum()) >= expected - 2
        passes_rain = is_complete and int(p_s.notna().sum()) >= expected - 2
        passes_sun = is_complete and int(sun_s.notna().sum()) >= expected - 2
        rows.append(
            {
                "year": y,
                "days_logged": days_logged,
                "expected_days": expected,
                "is_complete_year": is_complete,
                "passes_temp_year": passes_temp,
                "passes_rain_year": passes_rain,
                "passes_sun_year": passes_sun,
                "temp_mean_c": float(t_mean_s.mean()) if t_mean_s.notna().any() else np.nan,
                "temp_max_mean_c": float(t_max_s.mean()) if t_max_s.notna().any() else np.nan,
                "temp_min_mean_c": float(t_min_s.mean()) if t_min_s.notna().any() else np.nan,
                "temp_max_c": float(t_max_s.max()) if t_max_s.notna().any() else np.nan,
                "temp_min_c": float(t_min_s.min()) if t_min_s.notna().any() else np.nan,
                "precip_mm": float(p_s.sum(min_count=1)) if p_s.notna().any() else np.nan,
                "precip_max_mm": float(p_s.max()) if p_s.notna().any() else np.nan,
                "wet_days": int((p_s.dropna() >= rc.WET_DAY_THRESHOLD_MM).sum())
                if p_s.notna().any()
                else np.nan,
                "frost_days": int((t_min_s.dropna() <= 0.0).sum())
                if t_min_s.notna().any()
                else np.nan,
                "sunshine_hours": float(sun_s.sum(min_count=1)) if sun_s.notna().any() else np.nan,
            }
        )
    return pd.DataFrame(rows, columns=cols).sort_values("year").reset_index(drop=True)


def compute_om_annual_anomalies(
    om: pd.DataFrame,
    *,
    min_year: int = OPEN_METEO_MIN_YEAR,
    max_year: int | None = None,
) -> pd.DataFrame:
    """Return complete-year Open-Meteo annual temperature anomalies vs 1991–2020."""
    summary = compute_om_annual_summary(om, min_year=min_year, max_year=max_year)
    if summary.empty:
        return pd.DataFrame(columns=["year", "mean", "count", "anomaly_c"])
    out = pd.DataFrame(
        {
            "year": summary["year"],
            "mean": summary["temp_mean_c"].where(
                rc._bool_mask(summary["passes_temp_year"]), np.nan
            ),
            "count": summary["days_logged"],
        }
    )
    om_base = out[(out["year"] >= rc.BASELINE_START_YEAR) & (out["year"] <= rc.BASELINE_END_YEAR)][
        "mean"
    ].mean()
    out["anomaly_c"] = out["mean"] - om_base
    return out


def enrich_local_annual_summary(
    ann_df: pd.DataFrame,
    daily_df: pd.DataFrame,
    *,
    use_gap_fill: bool = False,
    use_modelled_gaps: bool = False,
) -> pd.DataFrame:
    """Add annual mean max/min temperature and wettest-day columns to a local annual summary."""
    out = ann_df.copy()
    if out.empty:
        out["temp_max_mean_c"] = pd.Series(dtype=float)
        out["temp_min_mean_c"] = pd.Series(dtype=float)
        out["precip_max_mm"] = pd.Series(dtype=float)
        return out
    t_valid = daily_df[rc.single_day_valid_temp_mask(daily_df, use_gap_fill=use_gap_fill)]
    if t_valid.empty:
        out["temp_max_mean_c"] = np.nan
        out["temp_min_mean_c"] = np.nan
    else:
        means = (
            t_valid.groupby("year")[["temp_max_c", "temp_min_c"]]
            .mean()
            .rename(columns={"temp_max_c": "temp_max_mean_c", "temp_min_c": "temp_min_mean_c"})
            .reset_index()
        )
        out = out.merge(means, on="year", how="left")

    if not use_gap_fill:
        p_valid = daily_df[rc.rain_record_valid_mask(daily_df, use_modelled_gaps=use_modelled_gaps)]
    elif "is_precip_not_recorded" in daily_df.columns:
        p_valid = daily_df[~daily_df["is_precip_not_recorded"].eq(True)]
    else:
        p_valid = daily_df
    if p_valid.empty or "precip_mm" not in p_valid.columns:
        out["precip_max_mm"] = np.nan
    else:
        p_max = (
            p_valid.assign(_p_num=pd.to_numeric(p_valid["precip_mm"], errors="coerce"))
            .groupby("year")["_p_num"]
            .max()
            .rename("precip_max_mm")
            .reset_index()
        )
        out = out.merge(p_max, on="year", how="left")
    return out


def compute_trailing_mean(years: pd.Series, values: pd.Series, window: int = 5) -> pd.Series:
    """Compute a calendar-year trailing rolling mean requiring at least 3 valid years."""
    if years.empty:
        return pd.Series(dtype=float)
    y_ints = years.astype(int)
    idx = range(int(y_ints.min()), int(y_ints.max()) + 1)
    aligned = pd.Series(values.to_numpy(dtype=float), index=y_ints).reindex(idx)
    rolled = aligned.rolling(window=window, min_periods=min(3, window)).mean()
    return pd.Series(rolled.reindex(y_ints).to_numpy(dtype=float), index=values.index)


def compute_complete_year_records(
    ann_df: pd.DataFrame,
    *,
    source: str,
    imperial: bool = False,
) -> list[dict[str, str]]:
    """Build complete-year record tiles (6 for Local records, 8 for Open-Meteo)."""
    temp_col = "temp_midrange_c" if source == "garden" else "temp_mean_c"
    t_ok = (
        ann_df[rc._bool_mask(ann_df["passes_temp_year"])]
        if (not ann_df.empty and "passes_temp_year" in ann_df.columns)
        else pd.DataFrame()
    )
    p_ok = (
        ann_df[rc._bool_mask(ann_df["passes_rain_year"])]
        if (not ann_df.empty and "passes_rain_year" in ann_df.columns)
        else pd.DataFrame()
    )
    s_ok = (
        ann_df[rc._bool_mask(ann_df["passes_sun_year"])]
        if (not ann_df.empty and "passes_sun_year" in ann_df.columns)
        else pd.DataFrame()
    )

    def _pick_tile(
        df: pd.DataFrame,
        col: str,
        label: str,
        *,
        ascending: bool,
        kind: str,
    ) -> dict[str, str]:
        if df.empty or col not in df.columns:
            return {"label": label, "value": "—", "subtext": "No complete years"}
        sub = df.dropna(subset=[col]).sort_values(col, ascending=ascending).head(1)
        if sub.empty:
            return {"label": label, "value": "—", "subtext": "No complete years"}
        row = sub.iloc[0]
        raw_val = float(row[col])
        if kind == "temp":
            val_txt = rc.format_temp(raw_val, imperial, decimals=2)
        elif kind == "rain":
            val_txt = rc.format_rain(raw_val, imperial, decimals=2 if imperial else 0)
        elif kind == "sun":
            val_txt = f"{raw_val:.0f} h"
        else:
            val_txt = f"{int(round(raw_val))} days"
        return {"label": label, "value": val_txt, "subtext": str(int(row["year"]))}

    tiles = [
        _pick_tile(t_ok, temp_col, "Warmest year", ascending=False, kind="temp"),
        _pick_tile(t_ok, temp_col, "Coldest year", ascending=True, kind="temp"),
        _pick_tile(p_ok, "precip_mm", "Wettest year", ascending=False, kind="rain"),
        _pick_tile(p_ok, "precip_mm", "Driest year", ascending=True, kind="rain"),
    ]
    if source == "open_meteo":
        tiles.extend(
            [
                _pick_tile(s_ok, "sunshine_hours", "Sunniest year", ascending=False, kind="sun"),
                _pick_tile(s_ok, "sunshine_hours", "Dullest year", ascending=True, kind="sun"),
            ]
        )
    tiles.extend(
        [
            _pick_tile(t_ok, "frost_days", "Most frost days", ascending=False, kind="days"),
            _pick_tile(p_ok, "wet_days", "Most wet days", ascending=False, kind="days"),
        ]
    )
    return tiles


def compute_garden_heatmap_matrix(
    merged: pd.DataFrame,
    monthly: pd.DataFrame,
    col: str,
    *,
    imperial: bool = False,
    use_gap_fill: bool = False,
    use_modelled_gaps: bool = False,
) -> tuple[pd.DataFrame, str, int, Any]:
    """Build the Year x Month matrix and display metadata for a Local records heatmap."""
    if col in {"temp_max_c", "temp_min_c"}:
        year_set: set[int] = set()
        if "year" in merged.columns:
            year_set.update(int(y) for y in merged["year"].dropna().unique())
        if "year" in monthly.columns:
            year_set.update(int(y) for y in monthly["year"].dropna().unique())
        all_years = sorted(year_set)
        if use_modelled_gaps:
            valid_t = merged[rc.temp_extreme_valid_mask(merged, use_modelled_gaps=True, metric=col)]
        else:
            valid_t = merged[rc.single_day_valid_temp_mask(merged, use_gap_fill=use_gap_fill)]
        agg = "max" if col == "temp_max_c" else "min"
        tmp = valid_t.groupby(["year", "month"])[col].agg(agg).reset_index()
        tmp["val"] = convert_series(tmp[col], "temp", imperial)
        matrix = tmp.pivot(index="year", columns="month", values="val").reindex(
            index=all_years, columns=range(1, 13)
        )
        return matrix, rc.temp_unit_label(imperial), 1, "RdYlBu_r"

    piv = monthly.copy()
    if col == "temp_midrange_c":
        piv["val"] = piv["temp_midrange_mean_c"].where(
            rc._bool_mask(piv["passes_temp_gate"]), np.nan
        )
        piv["val"] = convert_series(piv["val"], "temp", imperial)
        unit, dec, cs = rc.temp_unit_label(imperial), 1, "RdYlBu_r"
    elif col == "precip_mm":
        piv["val"] = piv["precip_sum_mm"].where(rc._bool_mask(piv["passes_precip_gate"]), np.nan)
        piv["val"] = convert_series(piv["val"], "rain", imperial)
        unit, dec, cs = rc.rain_unit_label(imperial), (2 if imperial else 0), UI_RAIN_COLORSCALE
    elif col in {"wet_days_ge_1mm", "trace_days"}:
        piv["val"] = piv[col].where(rc._bool_mask(piv["passes_precip_gate"]), np.nan)
        unit, dec, cs = "days", 0, "YlGnBu"
    else:
        piv["val"] = piv[col].where(rc._bool_mask(piv["passes_temp_gate"]), np.nan)
        unit, dec, cs = "days", 0, "YlGnBu"
    matrix = piv.pivot(index="year", columns="month", values="val").reindex(columns=range(1, 13))
    return matrix, unit, dec, cs


def load_user_guide(path: Path = USER_GUIDE_PATH) -> str | None:
    """Read the standalone general user guide Markdown, or return None if unavailable."""
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return None


def load_doc_markdown(filename: str, docs_dir: Path = DOCS_DIR) -> str | None:
    """Read a documentation Markdown file from docs/, or return None if unavailable."""
    return load_user_guide(docs_dir / filename)


def format_about_count(value: int) -> str:
    """Format counts with commas at 10,000 or more per style guide."""
    return f"{value:,}" if abs(value) >= 10_000 else str(value)


def compute_local_archive_counts(daily: pd.DataFrame) -> tuple[int, int] | None:
    """Return (standalone_logged_days, recorded_readings) from observed daily rows."""
    required = {"is_repeat", "parse_status", "temp_max_c", "temp_min_c", "precip_mm", "is_trace"}
    if daily.empty or not required.issubset(daily.columns):
        return None
    parse_status = daily["parse_status"].fillna("").astype(str)
    single_ok = (
        daily["is_repeat"].eq(False)
        & ~parse_status.str.contains("away", na=False)
        & parse_status.ne("missing_source_date")
    )
    rain_ok = daily["precip_mm"].notna() | daily["is_trace"].eq(True)
    if "is_precip_not_recorded" in daily.columns:
        rain_ok &= ~daily["is_precip_not_recorded"].eq(True)
    logged_days = int(single_ok.sum())
    recorded_readings = int(
        (single_ok & daily["temp_max_c"].notna()).sum()
        + (single_ok & daily["temp_min_c"].notna()).sum()
        + (single_ok & rain_ok).sum()
    )
    return logged_days, recorded_readings
