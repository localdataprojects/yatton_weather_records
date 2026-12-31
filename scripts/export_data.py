#!/usr/bin/env python3
# Pure-Python garden-first data loading, summaries, trends, and atomic write helpers for exports.
"""Shared pure-Python export data layer for Yatton weather reports, booklets, and PNG cards.

Zero Streamlit imports and zero ReportLab imports. Reads Phase 1 CSVs via
``station_store.py`` and computes stats/rankings/spells via ``record_context.py``.
Dad's garden archive is strictly primary for temperatures, rainfall, counts,
rankings, and long-term trends. Open-Meteo Yatton fields are kept under ``om_*``
columns strictly for wind (km/h), pressure (hPa), sunshine (h), and snowfall (cm).
"""

from __future__ import annotations

import calendar
import math
import os
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import record_context as rc
import station_store as store
import theme

DEFAULT_OUTPUT_DIR = Path("dev/exports")
BASELINE_LABEL = f"{rc.BASELINE_START_YEAR}–{rc.BASELINE_END_YEAR}"
SEASONS: tuple[tuple[str, str, tuple[int, ...]], ...] = (
    ("Winter", "DJF", (12, 1, 2)),
    ("Spring", "MAM", (3, 4, 5)),
    ("Summer", "JJA", (6, 7, 8)),
    ("Autumn", "SON", (9, 10, 11)),
)
REF_YEAR = 2024  # Leap year so 29 Feb maps cleanly on cumulative curves.
REF_DATES = pd.date_range(f"{REF_YEAR}-01-01", f"{REF_YEAR}-12-31", freq="D")


def atomic_write_bytes(path: Path, payload: bytes) -> Path:
    """Write ``payload`` to ``<path>.part`` and atomically replace ``path``."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f"{path.name}.part")
    try:
        with tmp_path.open("wb") as fh:
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise
    return path


def _is_finite(val: Any) -> bool:
    try:
        return val is not None and math.isfinite(float(val))
    except (TypeError, ValueError):
        return False


def fmt_num(val: float | int | None, decimals: int = 0) -> str:
    """Format numbers with commas only at 10,000 or more (or -10,000 and below)."""
    if not _is_finite(val):
        return "—"
    v = float(val)
    if abs(v) >= 10000:
        return f"{v:,.{decimals}f}"
    return f"{v:.{decimals}f}"


def fmt_val(val: float | int | None, unit: str, decimals: int = 1) -> str:
    """Format a numeric measurement with its metric unit."""
    if not _is_finite(val):
        return "—"
    return f"{fmt_num(val, decimals)} {unit}"


def fmt_delta(
    val: float | None,
    ref: float | None,
    unit: str,
    decimals: int = 1,
    suffix: str = f"vs {BASELINE_LABEL}",
) -> str:
    """Format a signed difference against a baseline reference."""
    if not _is_finite(val) or not _is_finite(ref):
        return "—"
    diff = float(val) - float(ref)
    if abs(diff) < 0.5 * (10 ** (-decimals)):
        diff = 0.0
    sign = "+" if diff > 0 else ("-" if diff < 0 else "")
    num = fmt_num(abs(diff), decimals)
    tail = f" {suffix}" if suffix else ""
    return f"{sign}{num} {unit}{tail}"


def _format_coords_label(metadata: dict[str, Any]) -> str:
    station = metadata.get("station") or {}
    lat = station.get("latitude")
    lon = station.get("longitude")
    elev = station.get("elevation_m")
    parts: list[str] = []
    if _is_finite(lat) and _is_finite(lon):
        lat_f, lon_f = float(lat), float(lon)
        ns = "N" if lat_f >= 0 else "S"
        ew = "E" if lon_f >= 0 else "W"
        parts.append(f"{abs(lat_f):.2f}°{ns}, {abs(lon_f):.2f}°{ew}")
    if _is_finite(elev):
        parts.append(f"{int(round(float(elev)))} m")
    return " · ".join(parts) if parts else "51.39°N, 2.82°W · 9 m"


@dataclass(frozen=True)
class ExportContext:
    """Shared garden-first dataset bundle consumed by booklet, report, and social exporters."""

    daily: pd.DataFrame
    monthly: pd.DataFrame
    annual: pd.DataFrame
    garden_trend_series: pd.DataFrame
    selected_year: int
    year_df: pd.DataFrame
    year_row: pd.Series
    is_partial: bool
    first_date: date
    last_date: date
    latest_recorded_date: date
    archive_start_year: int
    archive_end_year: int
    baseline_label: str
    monthly_baselines: dict[int, dict[str, Any]]
    year_baseline: dict[str, Any]
    station_name: str
    subtitle: str
    coords_label: str
    optional_notes: list[dict[str, str]]
    rolling_window: int = 5
    use_modelled_gaps: bool = False


def _enrich_annual_with_open_meteo(annual: pd.DataFrame, daily: pd.DataFrame) -> pd.DataFrame:
    """Attach Open-Meteo annual context columns strictly under ``om_*`` names."""
    out = annual.copy()
    if out.empty or daily.empty:
        return out
    by_yr = daily.groupby("year")
    agg_map = {
        "om_sunshine_hours": ("sum", True),
        "om_wind_mean_kmh": ("mean", False),
        "om_wind_gusts_max_kmh": ("max", False),
        "om_snowfall_cm": ("sum", True),
        "om_surface_pressure_mean_hpa": ("mean", False),
    }
    for col, (how, use_min_count) in agg_map.items():
        if col in daily.columns:
            if how == "sum" and use_min_count:
                s = by_yr[col].sum(min_count=1)
            elif how == "mean":
                s = by_yr[col].mean()
            else:
                s = by_yr[col].max()
            out[col] = out["year"].map(s)
        else:
            out[col] = np.nan
    return out


def _build_garden_trend_series(
    annual: pd.DataFrame,
    rolling_window: int = 5,
) -> tuple[pd.DataFrame, float | None]:
    """Compute long-term annual trend series strictly from Dad's garden observations."""
    cols = [
        "year",
        "temp_midrange_c",
        "temp_max_c",
        "temp_min_c",
        "precip_mm",
        "wet_days",
        "frost_days",
        "passes_temp_year",
        "passes_rain_year",
        "is_complete_year",
    ]
    present = [c for c in cols if c in annual.columns]
    trend = annual[present].sort_values("year").reset_index(drop=True).copy()

    base_mask = (
        (trend["year"] >= rc.BASELINE_START_YEAR)
        & (trend["year"] <= rc.BASELINE_END_YEAR)
        & trend["temp_midrange_c"].notna()
    )
    if "passes_temp_year" in trend.columns and (base_mask & trend["passes_temp_year"]).any():
        base_mask = base_mask & trend["passes_temp_year"]
    if base_mask.any():
        base_temp = float(trend.loc[base_mask, "temp_midrange_c"].mean())
    elif trend["temp_midrange_c"].notna().any():
        base_temp = float(trend["temp_midrange_c"].mean())
    else:
        base_temp = None

    if "passes_temp_year" in trend.columns and trend["passes_temp_year"].astype(bool).any():
        valid_temp_mask = trend["passes_temp_year"].astype(bool)
    elif "is_complete_year" in trend.columns and trend["is_complete_year"].astype(bool).any():
        valid_temp_mask = trend["is_complete_year"].astype(bool)
    else:
        valid_temp_mask = pd.Series(True, index=trend.index, dtype=bool)

    if base_temp is not None:
        trend["temp_anomaly_c"] = (trend["temp_midrange_c"] - base_temp).where(valid_temp_mask)
    else:
        trend["temp_anomaly_c"] = np.nan

    complete_anom = trend["temp_anomaly_c"].where(valid_temp_mask)
    trend["rolling_5yr_anomaly_c"] = (
        complete_anom.rolling(rolling_window, min_periods=max(1, min(rolling_window, 3)))
        .mean()
        .where(valid_temp_mask)
    )
    trend["source"] = "garden"
    return trend, base_temp


def _compute_year_baseline(
    daily: pd.DataFrame,
    annual: pd.DataFrame,
    target_year: int,
    is_partial: bool,
) -> dict[str, Any]:
    """Compute matching 1991–2020 baseline metrics for a complete or partial year."""
    if is_partial:
        pb = rc.compute_partial_year_baseline(daily, target_year, use_gap_fill=False)
        base_daily = daily[
            (daily["year"] >= rc.BASELINE_START_YEAR) & (daily["year"] <= rc.BASELINE_END_YEAR)
        ]
        yr_df = daily[daily["year"] == target_year]
        if not yr_df.empty and not base_daily.empty:
            s_md = (int(yr_df["month"].iloc[0]), int(yr_df["day"].iloc[0]))
            e_md = (int(yr_df["month"].iloc[-1]), int(yr_df["day"].iloc[-1]))
            md = list(zip(base_daily["month"], base_daily["day"]))
            win = base_daily[[s_md <= pair <= e_md for pair in md]]
            sun_ref = (
                float(win.groupby("year")["om_sunshine_hours"].sum(min_count=1).mean())
                if "om_sunshine_hours" in win.columns and win["om_sunshine_hours"].notna().any()
                else None
            )
            wind_ref = (
                float(win.groupby("year")["om_wind_mean_kmh"].mean().mean())
                if "om_wind_mean_kmh" in win.columns and win["om_wind_mean_kmh"].notna().any()
                else None
            )
        else:
            sun_ref = None
            wind_ref = None
        pb["om_sunshine_hours"] = sun_ref
        pb["om_wind_mean_kmh"] = wind_ref
        return pb

    base_ann = annual[
        (annual["year"] >= rc.BASELINE_START_YEAR) & (annual["year"] <= rc.BASELINE_END_YEAR)
    ]
    t_sub = base_ann[base_ann["passes_temp_year"].astype(bool)]
    if t_sub.empty:
        t_sub = base_ann[base_ann["is_complete_year"].astype(bool)]
    r_sub = base_ann[base_ann["passes_rain_year"].astype(bool)]
    if r_sub.empty:
        r_sub = base_ann[base_ann["is_complete_year"].astype(bool)]

    def _safe_mean(frame: pd.DataFrame, col: str) -> float | None:
        if col not in frame.columns:
            return None
        s = frame[col].dropna()
        return float(s.mean()) if not s.empty else None

    return {
        "is_partial": False,
        "temp_mid_mean_c": _safe_mean(t_sub, "temp_midrange_c"),
        "precip_sum_mm": _safe_mean(r_sub, "precip_mm"),
        "wet_days_mean": _safe_mean(r_sub, "wet_days"),
        "frost_days_mean": _safe_mean(t_sub, "frost_days"),
        "om_sunshine_hours": _safe_mean(base_ann, "om_sunshine_hours"),
        "om_wind_mean_kmh": _safe_mean(base_ann, "om_wind_mean_kmh"),
    }


def build_export_context_from_frames(
    daily_df: pd.DataFrame,
    monthly_df: pd.DataFrame,
    om_df: pd.DataFrame | None = None,
    *,
    metadata: dict[str, Any] | None = None,
    selected_year: int | None = None,
    notes: list[dict[str, str]] | None = None,
    rolling_window: int = 5,
    modelled_df: pd.DataFrame | None = None,
    use_modelled_gaps: bool = False,
) -> ExportContext:
    """Build an :class:`ExportContext` directly from DataFrames (used by tests and loaders)."""
    meta = metadata or {}
    merged = store.build_merged_daily(
        daily_df,
        None,
        om_df,
        modelled_df=modelled_df,
        use_modelled_gaps=use_modelled_gaps,
    )
    if merged.empty:
        raise ValueError("Daily weather dataset is empty.")

    annual = rc.compute_annual_summary(
        merged, monthly_df, use_modelled_gaps=use_modelled_gaps
    )
    annual = _enrich_annual_with_open_meteo(annual, merged)
    trend_series, _ = _build_garden_trend_series(annual, rolling_window=rolling_window)

    all_years = sorted(int(y) for y in annual["year"].unique().tolist())
    complete_years = [
        int(y) for y in annual.loc[annual["is_complete_year"].astype(bool), "year"].tolist()
    ]
    if selected_year is None:
        selected_year = complete_years[-1] if complete_years else all_years[-1]
    if selected_year not in all_years:
        raise ValueError(
            f"Year {selected_year} is not present in the archive ({all_years[0]}–{all_years[-1]})."
        )

    year_df = merged[merged["year"] == selected_year].sort_values("date").reset_index(drop=True)
    year_row = annual[annual["year"] == selected_year].iloc[0]
    is_partial = not bool(year_row["is_complete_year"])
    first_d = year_df["date"].iloc[0].date()
    last_d = year_df["date"].iloc[-1].date()
    latest_d = merged["date"].iloc[-1].date()

    monthly_baselines = rc.compute_monthly_baselines(monthly_df, merged, use_gap_fill=False)
    year_baseline = _compute_year_baseline(merged, annual, selected_year, is_partial)

    return ExportContext(
        daily=merged,
        monthly=monthly_df.copy(),
        annual=annual,
        garden_trend_series=trend_series,
        selected_year=int(selected_year),
        year_df=year_df,
        year_row=year_row,
        is_partial=is_partial,
        first_date=first_d,
        last_date=last_d,
        latest_recorded_date=latest_d,
        archive_start_year=all_years[0],
        archive_end_year=all_years[-1],
        baseline_label=BASELINE_LABEL,
        monthly_baselines=monthly_baselines,
        year_baseline=year_baseline,
        station_name="Yatton Garden",
        subtitle="Yatton, North Somerset",
        coords_label=_format_coords_label(meta),
        optional_notes=list(notes or []),
        rolling_window=rolling_window,
        use_modelled_gaps=use_modelled_gaps,
    )


def load_export_context(
    data_paths: store.DataPaths | None = None,
    *,
    selected_year: int | None = None,
    rolling_window: int = 5,
) -> ExportContext:
    """Load Phase 1 datasets from disk and return a garden-first :class:`ExportContext`."""
    paths = data_paths or store.DataPaths()
    metadata = store.load_metadata(paths.local_metadata)
    not_rec = store.precip_not_recorded_from_metadata(metadata)
    daily_df = store.load_local_daily(paths.local_daily, precip_not_recorded_months=not_rec)
    modelled_df = (
        store.load_local_daily_modelled(
            paths.local_daily_modelled, precip_not_recorded_months=not_rec
        )
        if paths.local_daily_modelled.is_file()
        else None
    )
    monthly_df = store.load_local_monthly(paths.local_monthly)
    om_df = store.load_open_meteo(paths.open_meteo) if paths.open_meteo.is_file() else None
    notes = store.load_optional_notes(paths.station_history)
    notes.extend(store.load_optional_notes(paths.uk_milestones))
    return build_export_context_from_frames(
        daily_df,
        monthly_df,
        om_df,
        metadata=metadata,
        selected_year=selected_year,
        notes=notes,
        rolling_window=rolling_window,
        modelled_df=modelled_df,
        use_modelled_gaps=modelled_df is not None,
    )


def vector_mean_deg(angles: pd.Series) -> float | None:
    """Compute circular vector mean of meteorological wind bearings (degrees)."""
    valid = angles.dropna().astype(float)
    if valid.empty:
        return None
    rads = np.radians(valid.values)
    sin_m = float(np.mean(np.sin(rads)))
    cos_m = float(np.mean(np.cos(rads)))
    if abs(sin_m) < 1e-6 and abs(cos_m) < 1e-6:
        return None
    return (math.degrees(math.atan2(sin_m, cos_m)) + 360.0) % 360.0


def pick_period_icon(sub: pd.DataFrame) -> str:
    """Choose a representative minimalist forecast icon for a month, season, or year."""
    if sub.empty:
        return "cloud"

    n_days = len(sub)
    if "om_snowfall_cm" in sub.columns:
        valid_snow = sub["om_snowfall_cm"].dropna()
        snow_days = int((valid_snow > 0.0).sum()) if not valid_snow.empty else 0
    else:
        snow_days = 0
    t_mean = sub["temp_midrange_c"].mean() if "temp_midrange_c" in sub.columns else np.nan

    if "om_weather_code" in sub.columns:
        valid_wmo = sub["om_weather_code"].dropna().astype(int)
        thunder_days = int((valid_wmo >= 95).sum()) if not valid_wmo.empty else 0
        fog_days = int(valid_wmo.isin([45, 48]).sum()) if not valid_wmo.empty else 0
    else:
        valid_wmo = pd.Series(dtype=int)
        thunder_days = 0
        fog_days = 0

    rain_sub = sub["precip_mm"].dropna() if "precip_mm" in sub.columns else pd.Series(dtype=float)
    wet_pct = (
        float((rain_sub >= rc.WET_DAY_THRESHOLD_MM).mean() * 100.0) if not rain_sub.empty else None
    )
    cloud_mean = (
        sub["om_cloud_cover_mean_pct"].mean()
        if "om_cloud_cover_mean_pct" in sub.columns
        else np.nan
    )

    if snow_days >= max(3, int(round(n_days * 0.10))) and (pd.isna(t_mean) or t_mean <= 4.5):
        return "snow"
    if thunder_days >= 2:
        return "thunder"
    if fog_days >= max(5, int(round(n_days * 0.18))):
        return "fog"
    if wet_pct is not None:
        if wet_pct >= 52.0:
            return "rain"
        if wet_pct >= 38.0:
            return "drizzle"
    if not pd.isna(cloud_mean):
        if cloud_mean >= 72.0:
            return "cloud"
        if cloud_mean >= 44.0:
            return "partly_cloudy"
        return "sun"
    if not valid_wmo.empty:
        if float((valid_wmo == 3).mean()) >= 0.45:
            return "cloud"
        if float(valid_wmo.isin([1, 2]).mean()) >= 0.25:
            return "partly_cloudy"
        if float((valid_wmo == 0).mean()) >= 0.40:
            return "sun"
    return "partly_cloudy"


def _partial_year_info(
    yr: int,
    first_d: date,
    last_d: date,
    days_logged: int,
    archive_end_year: int,
) -> tuple[str, int]:
    """Classify an incomplete year as ``ytd``, ``interior_gap``, or ``truncated``."""
    expected_days = 366 if calendar.isleap(yr) else 365
    if yr == archive_end_year and first_d <= date(yr, 1, 2) and last_d < date(yr, 12, 30):
        return "ytd", expected_days
    if first_d <= date(yr, 1, 2) and last_d >= date(yr, 12, 30):
        return "interior_gap", expected_days
    return "truncated", expected_days


def build_cover_hook(ctx: ExportContext) -> str:
    """Return a concise rank-based headline hook from Dad's garden archive."""
    if ctx.is_partial:
        days_logged = int(ctx.year_df["date"].nunique())
        kind, expected_days = _partial_year_info(
            ctx.selected_year,
            ctx.first_date,
            ctx.last_date,
            days_logged,
            ctx.archive_end_year,
        )
        if kind == "ytd":
            return f"Year to date through {rc.format_uk_date(ctx.last_date)}"
        if kind == "interior_gap":
            return f"Incomplete garden year ({days_logged} of {expected_days} days)"
        return (
            f"Partial garden year ({rc.format_uk_date_short(ctx.first_date)} to "
            f"{rc.format_uk_date_short(ctx.last_date)})"
        )
    valid = ctx.annual[
        ctx.annual["passes_temp_year"].astype(bool) & ctx.annual["temp_midrange_c"].notna()
    ][["year", "temp_midrange_c"]].sort_values("temp_midrange_c", ascending=False)
    if valid.empty or ctx.selected_year not in valid["year"].values:
        valid = ctx.annual[
            ctx.annual["is_complete_year"].astype(bool) & ctx.annual["temp_midrange_c"].notna()
        ][["year", "temp_midrange_c"]].sort_values("temp_midrange_c", ascending=False)
    if valid.empty or ctx.selected_year not in valid["year"].values:
        return f"Garden weather archive ({ctx.archive_start_year}–{ctx.archive_end_year})"
    n_years = len(valid)
    since = int(valid["year"].min())
    rank_hi = int(valid["year"].tolist().index(ctx.selected_year)) + 1
    rank_lo = n_years - rank_hi + 1
    if rank_hi == 1:
        return f"Warmest garden year since {since}"
    if rank_hi <= 5:
        return f"{rc.ordinal(rank_hi)} warmest garden year since {since}"
    if rank_lo == 1:
        return f"Coolest garden year since {since}"
    if rank_lo <= 5:
        return f"{rc.ordinal(rank_lo)} coolest garden year since {since}"
    return f"Ranked {rc.ordinal(rank_hi)} warmest of {n_years} full years"


def build_cover_phrase(ctx: ExportContext) -> str:
    """Build a short factual summary sentence comparing the garden year against baseline."""
    parts: list[str] = []
    t_val = ctx.year_row.get("temp_midrange_c")
    t_ref = ctx.year_baseline.get("temp_mid_mean_c")
    temp_word = ""
    if _is_finite(t_val) and _is_finite(t_ref):
        td = float(t_val) - float(t_ref)
        if td >= 0.4:
            temp_word = "Milder"
        elif td <= -0.4:
            temp_word = "Cooler"
        else:
            temp_word = "near"

    r_val = ctx.year_row.get("precip_mm")
    r_ref = ctx.year_baseline.get("precip_sum_mm")
    rain_word = ""
    has_rain = _is_finite(r_val) and _is_finite(r_ref) and float(r_ref) > 0
    if has_rain:
        rp = (float(r_val) - float(r_ref)) / float(r_ref) * 100.0
        if rp >= 8.0:
            rain_word = "wetter"
        elif rp <= -8.0:
            rain_word = "drier"

    if temp_word in ("Milder", "Cooler") and rain_word:
        parts.append(f"{temp_word} and {rain_word} than the {ctx.baseline_label} average")
    elif temp_word in ("Milder", "Cooler"):
        parts.append(f"{temp_word} than the {ctx.baseline_label} average")
    elif rain_word:
        parts.append(f"{rain_word.capitalize()} than the {ctx.baseline_label} average")
    elif temp_word == "near" and has_rain:
        parts.append(f"Near-average temperature and rainfall ({ctx.baseline_label})")
    elif temp_word == "near":
        parts.append(f"Near-average temperatures ({ctx.baseline_label})")

    s_val = ctx.year_row.get("om_sunshine_hours")
    s_ref = ctx.year_baseline.get("om_sunshine_hours")
    tail = ""
    if _is_finite(s_val) and _is_finite(s_ref) and float(s_ref) > 0:
        sp = (float(s_val) - float(s_ref)) / float(s_ref) * 100.0
        if sp >= 8.0:
            tail = "more sunshine than usual"
        elif sp <= -8.0:
            tail = "less sunshine than usual"
        else:
            tail = "close to normal sunshine"

    if parts and tail:
        return f"{parts[0]}, with {tail}."
    if parts:
        return f"{parts[0]}."
    if tail:
        return f"{tail.capitalize()}."
    return "Summary drawn from the Yatton garden archive."


def compute_monthly_rows(ctx: ExportContext) -> list[dict[str, Any]]:
    """Compute 12-month garden summaries with optional Open-Meteo wind context."""
    yr_df = ctx.year_df
    rows: list[dict[str, Any]] = []
    for m_idx in range(1, 13):
        sub = yr_df[yr_df["month"] == m_idx]
        base = ctx.monthly_baselines.get(m_idx, {})
        if sub.empty:
            rows.append(
                {
                    "month": m_idx,
                    "label": rc.MONTH_NAMES_SHORT[m_idx - 1],
                    "full_label": rc.MONTH_NAMES_LONG[m_idx - 1],
                    "has_data": False,
                    "base_tmid": base.get("temp_mid_mean_c"),
                    "base_rain": base.get("precip_mean_mm"),
                }
            )
            continue
        t_valid = sub[rc.single_day_valid_temp_mask(sub, use_gap_fill=False)]
        p_valid = sub[~sub["is_precip_not_recorded"].astype(bool)]
        tmax = float(t_valid["temp_max_c"].mean()) if t_valid["temp_max_c"].notna().any() else None
        tmin = float(t_valid["temp_min_c"].mean()) if t_valid["temp_min_c"].notna().any() else None
        tmid = (
            float(t_valid["temp_midrange_c"].mean())
            if t_valid["temp_midrange_c"].notna().any()
            else None
        )
        rain = (
            float(p_valid["precip_mm"].sum(min_count=1))
            if p_valid["precip_mm"].notna().any()
            else None
        )
        p_vals = p_valid["precip_mm"].dropna()
        wet_days = int((p_vals >= rc.WET_DAY_THRESHOLD_MM).sum()) if not p_vals.empty else None
        wet_pct = (
            float((p_vals >= rc.WET_DAY_THRESHOLD_MM).mean() * 100.0) if not p_vals.empty else None
        )
        frost_days = (
            int((t_valid["temp_min_c"].dropna() <= 0.0).sum())
            if t_valid["temp_min_c"].notna().any()
            else None
        )
        w_speed = (
            float(sub["om_wind_mean_kmh"].mean())
            if "om_wind_mean_kmh" in sub.columns and sub["om_wind_mean_kmh"].notna().any()
            else None
        )
        w_dir = (
            vector_mean_deg(sub["om_wind_dir_dominant_deg"])
            if "om_wind_dir_dominant_deg" in sub.columns
            else None
        )
        sun_h = (
            float(sub["om_sunshine_hours"].sum(min_count=1))
            if "om_sunshine_hours" in sub.columns and sub["om_sunshine_hours"].notna().any()
            else None
        )
        rows.append(
            {
                "month": m_idx,
                "label": rc.MONTH_NAMES_SHORT[m_idx - 1],
                "full_label": rc.MONTH_NAMES_LONG[m_idx - 1],
                "has_data": True,
                "icon": pick_period_icon(sub),
                "tmax": tmax,
                "tmin": tmin,
                "tmid": tmid,
                "base_tmid": base.get("temp_mid_mean_c"),
                "rain": rain,
                "base_rain": base.get("precip_mean_mm"),
                "wet_days": wet_days,
                "wet_pct": wet_pct,
                "frost_days": frost_days,
                "wind_speed": w_speed,
                "wind_dir": w_dir,
                "sun_hours": sun_h,
            }
        )
    return rows


def compute_seasonal_rows(ctx: ExportContext) -> list[dict[str, Any]]:
    """Compute meteorological seasons (DJF, MAM, JJA, SON) from Dad's garden record."""
    yr_df = ctx.year_df
    base_df = ctx.daily[
        (ctx.daily["year"] >= rc.BASELINE_START_YEAR) & (ctx.daily["year"] <= rc.BASELINE_END_YEAR)
    ]
    out: list[dict[str, Any]] = []
    for label, abbr, months in SEASONS:
        s_yr = yr_df[yr_df["month"].isin(months)]

        t_yr_v = s_yr[rc.single_day_valid_temp_mask(s_yr, use_gap_fill=False)]
        p_yr_v = s_yr[~s_yr["is_precip_not_recorded"].astype(bool)]

        t_md = set(
            zip(
                t_yr_v.loc[t_yr_v["temp_midrange_c"].notna(), "month"].astype(int),
                t_yr_v.loc[t_yr_v["temp_midrange_c"].notna(), "day"].astype(int),
            )
        )
        r_md = set(
            zip(
                p_yr_v.loc[p_yr_v["precip_mm"].notna(), "month"].astype(int),
                p_yr_v.loc[p_yr_v["precip_mm"].notna(), "day"].astype(int),
            )
        )
        base_md = list(zip(base_df["month"].astype(int), base_df["day"].astype(int)))
        s_base_t = (
            base_df[[md in t_md for md in base_md]] if t_md else base_df.iloc[0:0]
        )
        s_base_r = (
            base_df[[md in r_md for md in base_md]] if r_md else base_df.iloc[0:0]
        )
        t_b_v = s_base_t[rc.single_day_valid_temp_mask(s_base_t, use_gap_fill=False)]
        p_b_v = s_base_r[~s_base_r["is_precip_not_recorded"].astype(bool)]

        t_yr = (
            float(t_yr_v["temp_midrange_c"].mean())
            if t_yr_v["temp_midrange_c"].notna().any()
            else None
        )
        t_base = (
            float(t_b_v["temp_midrange_c"].mean())
            if t_b_v["temp_midrange_c"].notna().any()
            else None
        )
        r_yr = (
            float(p_yr_v["precip_mm"].sum(min_count=1))
            if p_yr_v["precip_mm"].notna().any()
            else None
        )
        r_base_s = p_b_v.groupby("year")["precip_mm"].sum(min_count=1).dropna()
        r_base = float(r_base_s.mean()) if not r_base_s.empty else None
        sun_yr = (
            float(s_yr["om_sunshine_hours"].sum(min_count=1))
            if "om_sunshine_hours" in s_yr.columns and s_yr["om_sunshine_hours"].notna().any()
            else None
        )
        w_mean = (
            float(s_yr["om_wind_mean_kmh"].mean())
            if "om_wind_mean_kmh" in s_yr.columns and s_yr["om_wind_mean_kmh"].notna().any()
            else None
        )
        w_dir = (
            vector_mean_deg(s_yr["om_wind_dir_dominant_deg"])
            if "om_wind_dir_dominant_deg" in s_yr.columns
            else None
        )
        out.append(
            {
                "label": label,
                "abbr": abbr,
                "icon": pick_period_icon(s_yr),
                "temp": t_yr,
                "temp_delta": (t_yr - t_base)
                if (t_yr is not None and t_base is not None)
                else None,
                "rain": r_yr,
                "rain_pct": (
                    (r_yr - r_base) / r_base * 100.0
                    if (r_yr is not None and r_base is not None and r_base > 0)
                    else None
                ),
                "sun": sun_yr,
                "wind_speed": w_mean,
                "wind_dir": w_dir,
            }
        )
    return out


def compute_recent_years_rows(
    ctx: ExportContext, max_years: int = 5
) -> tuple[list[dict[str, Any]], list[str]]:
    """Return up to ``max_years`` most recent garden years ending with ``selected_year``."""
    subset = (
        ctx.annual[ctx.annual["year"] <= ctx.selected_year]
        .sort_values("year", ascending=False)
        .head(max_years)
    )
    rows: list[dict[str, Any]] = []
    partial_notes: list[str] = []
    for _, r in subset.iterrows():
        yr = int(r["year"])
        is_part = not bool(r["is_complete_year"])
        yr_label = f"{yr}*" if is_part else str(yr)
        if is_part:
            yr_dates = ctx.daily.loc[ctx.daily["year"] == yr, "date"]
            if not yr_dates.empty:
                first_d = yr_dates.min().date()
                last_d = yr_dates.max().date()
                days_logged = int(yr_dates.nunique())
                kind, expected_days = _partial_year_info(
                    yr, first_d, last_d, days_logged, ctx.archive_end_year
                )
                if kind == "ytd":
                    partial_notes.append(f"{yr}: data to {rc.format_uk_date_short(last_d)}")
                elif kind == "interior_gap":
                    partial_notes.append(f"{yr}: {days_logged} of {expected_days} days logged")
                else:
                    partial_notes.append(
                        f"{yr}: {rc.format_uk_date_short(first_d)} to "
                        f"{rc.format_uk_date_short(last_d)}"
                    )
        rows.append(
            {
                "year": yr,
                "year_label": yr_label,
                "is_selected": yr == ctx.selected_year,
                "is_partial": is_part,
                "temp_mid": fmt_num(r.get("temp_midrange_c"), 1),
                "precip": fmt_num(r.get("precip_mm"), 0),
                "wet_days": fmt_num(r.get("wet_days"), 0),
                "frost_days": fmt_num(r.get("frost_days"), 0),
                "sun_hours": fmt_num(r.get("om_sunshine_hours"), 0),
            }
        )
    return rows, partial_notes


def compute_wind_rose_data(
    year_df: pd.DataFrame, speed_col: str = "om_wind_mean_kmh"
) -> tuple[np.ndarray | None, dict[str, Any]]:
    """Bin daily Open-Meteo wind directions into 16 sectors x 5 speed bands (km/h)."""
    dir_col = "om_wind_dir_dominant_deg"
    if dir_col not in year_df.columns or speed_col not in year_df.columns:
        return None, {}
    sub = year_df[[dir_col, speed_col]].dropna().copy()
    if not sub.empty:
        d_vals = pd.to_numeric(sub[dir_col], errors="coerce")
        s_vals = pd.to_numeric(sub[speed_col], errors="coerce")
        finite = np.isfinite(d_vals) & np.isfinite(s_vals) & (s_vals >= 0.0)
        sub = sub.loc[finite].copy()
        sub[dir_col] = d_vals.loc[finite]
        sub[speed_col] = s_vals.loc[finite]
    if sub.empty:
        return None, {}
    if speed_col == "om_wind_mean_kmh":
        bins = theme.WIND_MEAN_BINS
        bin_labels = theme.WIND_MEAN_BIN_LABELS
    else:
        bins = theme.WIND_BINS
        bin_labels = theme.WIND_BIN_LABELS

    angles = sub[dir_col].astype(float) % 360.0
    sub["sector_idx"] = (((angles + 11.25) // 22.5).astype(int)) % 16
    sub["speed_bin"] = pd.cut(sub[speed_col].astype(float), bins=bins, labels=bin_labels)
    sub = sub.dropna(subset=["speed_bin"])
    if sub.empty:
        return None, {}

    total_days = len(sub)
    mat = np.zeros((16, len(bin_labels)), dtype=float)
    grouped = sub.groupby(["sector_idx", "speed_bin"], observed=False).size()
    for (sec, b_lbl), count in grouped.items():
        if b_lbl in bin_labels:
            mat[int(sec), bin_labels.index(str(b_lbl))] = 100.0 * count / total_days

    sector_totals = mat.sum(axis=1)
    prev_idx = int(np.argmax(sector_totals))
    meta = {
        "n_days": total_days,
        "labels": list(bin_labels),
        "prevailing_label": rc.SECTOR_LABELS[prev_idx],
        "prevailing_pct": float(sector_totals[prev_idx]),
        "mean_speed": float(sub[speed_col].mean()),
        "max_speed": float(sub[speed_col].max()),
        "sector_totals": sector_totals,
    }
    return mat, meta


def compute_cumulative_rain_curves(ctx: ExportContext) -> dict[str, pd.Series]:
    """Compute daily running garden rainfall for selected year vs 1991–2020 range."""
    valid_df = ctx.daily[~ctx.daily["is_precip_not_recorded"].astype(bool)].copy()
    valid_df["ref_date"] = pd.to_datetime(
        {
            "year": REF_YEAR,
            "month": valid_df["month"],
            "day": valid_df["day"],
        },
        errors="coerce",
    )
    valid_df = valid_df.dropna(subset=["ref_date", "precip_mm"])
    pivot = valid_df.pivot_table(
        index="ref_date",
        columns="year",
        values="precip_mm",
        aggfunc=lambda s: s.sum(min_count=1),
    )
    pivot = pivot.reindex(REF_DATES)

    cum = pd.DataFrame(index=REF_DATES, columns=pivot.columns, dtype=float)
    for yr in pivot.columns:
        valid_idx = pivot[yr].dropna().index
        if len(valid_idx) == 0:
            continue
        series = pivot[yr].fillna(0.0).cumsum()
        series.loc[series.index < valid_idx[0]] = np.nan
        series.loc[series.index > valid_idx[-1]] = np.nan
        cum[yr] = series

    all_base_cols = [
        y for y in range(rc.BASELINE_START_YEAR, rc.BASELINE_END_YEAR + 1) if y in cum.columns
    ]
    rain_ok_years: set[int] = set()
    if (
        not ctx.garden_trend_series.empty
        and "year" in ctx.garden_trend_series.columns
        and "passes_rain_year" in ctx.garden_trend_series.columns
    ):
        gt = ctx.garden_trend_series
        rain_ok_years = {
            int(y) for y in gt.loc[gt["passes_rain_year"].fillna(False).astype(bool), "year"]
        }
    gated_base = [y for y in all_base_cols if y in rain_ok_years]
    base_cols = gated_base if gated_base else all_base_cols
    out: dict[str, pd.Series] = {}
    if base_cols:
        out["p10"] = cum[base_cols].quantile(0.10, axis=1)
        out["p50"] = cum[base_cols].quantile(0.50, axis=1)
        out["p90"] = cum[base_cols].quantile(0.90, axis=1)
    if ctx.selected_year in cum.columns:
        out["selected"] = cum[ctx.selected_year]
    return out


def build_about_the_data_paragraphs(ctx: ExportContext) -> list[tuple[str, str]]:
    """Return the single concise plain-English 'About the data' block for back pages."""
    items: list[tuple[str, str]] = [
        (
            "2004–2005 night-time shift",
            "Minimum temperatures shifted roughly -2.0 °C cooler relative to Open-Meteo "
            "starting in 2005, and trace-rain ticks rose from 71 in 2004 to 131 in 2005 "
            "and 154 in 2006. This is consistent with a possible garden screen, thermometer, "
            "or rain-gauge relocation or change rather than corrupted data.",
        ),
        (
            "Holiday spans (Repeat=TRUE)",
            "When away on holiday, cumulative rainfall and extreme temperatures were recorded "
            "on the return day and split across the affected dates. Dry or wet spells spanning "
            "a holiday reflect that recording rule, and repeat-span temperatures are excluded "
            "from single-day rankings.",
        ),
    ]
    if ctx.is_partial:
        days_logged = int(ctx.year_df["date"].nunique())
        kind, expected_days = _partial_year_info(
            ctx.selected_year,
            ctx.first_date,
            ctx.last_date,
            days_logged,
            ctx.archive_end_year,
        )
        if kind == "ytd":
            p_title = "Partial year in progress"
            p_body = (
                f"{ctx.selected_year} is incomplete, with garden records running from "
                f"{rc.format_uk_date(ctx.first_date)} to {rc.format_uk_date(ctx.last_date)}. "
                "Annual comparisons for this year use the matching calendar window in 1991–2020."
            )
        elif kind == "interior_gap":
            p_title = "Incomplete garden year"
            p_body = (
                f"{ctx.selected_year} is incomplete, with {days_logged} of {expected_days} days "
                f"logged between {rc.format_uk_date(ctx.first_date)} and "
                f"{rc.format_uk_date(ctx.last_date)}. Annual comparisons for this year use the "
                "matching calendar window in 1991–2020."
            )
        else:
            p_title = "Incomplete garden year"
            p_body = (
                f"{ctx.selected_year} is a partial archive year with garden records from "
                f"{rc.format_uk_date(ctx.first_date)} to {rc.format_uk_date(ctx.last_date)}. "
                "Annual comparisons for this year use the matching calendar window in 1991–2020."
            )
        items.append((p_title, p_body))
    elif ctx.latest_recorded_date < date(ctx.archive_end_year, 12, 30):
        complete_years = [
            int(y)
            for y in ctx.annual.loc[ctx.annual["is_complete_year"].astype(bool), "year"].tolist()
        ]
        latest_complete = max(complete_years) if complete_years else None
        edition_clause = (
            f"This edition highlights {ctx.selected_year}, the latest complete year."
            if ctx.selected_year == latest_complete
            else f"This edition highlights {ctx.selected_year}."
        )
        items.append(
            (
                "Partial current year",
                f"The latest year in the archive ({ctx.archive_end_year}) is still in progress "
                f"and currently runs to {rc.format_uk_date(ctx.latest_recorded_date)}. "
                f"{edition_clause}",
            )
        )
    items.append(
        (
            "Open-Meteo context",
            "Wind speed and gusts (km/h), surface pressure (hPa), sunshine duration (h), and "
            "snowfall (cm) come from Open-Meteo Yatton (CC BY 4.0) because the garden station "
            "measures temperature and rainfall only.",
        )
    )
    return items
