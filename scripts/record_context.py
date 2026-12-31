#!/usr/bin/env python3
# Pure-Python metric specs, formatting, rankings, baselines, and spell helpers (no Streamlit).
from __future__ import annotations

import calendar
import math
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any, Literal
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

BASELINE_START_YEAR = 1991
BASELINE_END_YEAR = 2020
BASELINE_MIN_VALID_YEARS = 24
SHIFT_MARKER_YEAR = 2004.5
WET_DAY_THRESHOLD_MM = 1.0

MONTH_NAMES_LONG: tuple[str, ...] = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)

MONTH_NAMES_SHORT: tuple[str, ...] = (
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
)

WEEKDAY_NAMES: tuple[str, ...] = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")

SECTOR_LABELS: tuple[str, ...] = (
    "N",
    "NNE",
    "NE",
    "ENE",
    "E",
    "ESE",
    "SE",
    "SSE",
    "S",
    "SSW",
    "SW",
    "WSW",
    "W",
    "WNW",
    "NW",
    "NNW",
)

RAIN_COLORSCALE = [
    [0.0, "rgba(148, 163, 184, 0.20)"],
    [0.12, "#93C5FD"],
    [0.45, "#2563EB"],
    [1.0, "#1E3A8A"],
]

SUN_COLORSCALE = [
    [0.0, "#334155"],
    [0.25, "#64748B"],
    [0.6, "#F59E0B"],
    [1.0, "#FDE047"],
]

METRIC_SPECS: dict[str, dict[str, dict[str, Any]]] = {
    "garden": {
        "precip_mm": {
            "label": "Rainfall",
            "short_label": "Rainfall",
            "unit": "mm",
            "kind": "rain",
            "agg": "sum",
            "decimals": 1,
            "colorscale": RAIN_COLORSCALE,
            "high_adj": "wettest",
            "low_adj": "driest",
            "zero_heavy": True,
        },
        "temp_max_c": {
            "label": "Max temperature",
            "short_label": "Max temp",
            "unit": "°C",
            "kind": "temp",
            "agg": "max",
            "decimals": 1,
            "colorscale": "RdYlBu_r",
            "high_adj": "warmest",
            "low_adj": "coolest",
            "zero_heavy": False,
        },
        "temp_min_c": {
            "label": "Min temperature",
            "short_label": "Min temp",
            "unit": "°C",
            "kind": "temp",
            "agg": "min",
            "decimals": 1,
            "colorscale": "RdYlBu_r",
            "high_adj": "mildest",
            "low_adj": "coldest",
            "zero_heavy": False,
        },
        "temp_midrange_c": {
            "label": "Daily average (midrange)",
            "short_label": "Midrange temp",
            "unit": "°C",
            "kind": "temp",
            "agg": "mean",
            "decimals": 1,
            "colorscale": "RdYlBu_r",
            "high_adj": "warmest",
            "low_adj": "coldest",
            "zero_heavy": False,
        },
    },
    "open_meteo": {
        "precip_mm": {
            "label": "Rainfall",
            "short_label": "Rainfall",
            "unit": "mm",
            "kind": "rain",
            "agg": "sum",
            "decimals": 1,
            "colorscale": RAIN_COLORSCALE,
            "high_adj": "wettest",
            "low_adj": "driest",
            "zero_heavy": True,
        },
        "temp_max_c": {
            "label": "Max temperature",
            "short_label": "Max temp",
            "unit": "°C",
            "kind": "temp",
            "agg": "max",
            "decimals": 1,
            "colorscale": "RdYlBu_r",
            "high_adj": "warmest",
            "low_adj": "coolest",
            "zero_heavy": False,
        },
        "temp_min_c": {
            "label": "Min temperature",
            "short_label": "Min temp",
            "unit": "°C",
            "kind": "temp",
            "agg": "min",
            "decimals": 1,
            "colorscale": "RdYlBu_r",
            "high_adj": "mildest",
            "low_adj": "coldest",
            "zero_heavy": False,
        },
        "temp_mean_c": {
            "label": "Mean temperature",
            "short_label": "Mean temp",
            "unit": "°C",
            "kind": "temp",
            "agg": "mean",
            "decimals": 1,
            "colorscale": "RdYlBu_r",
            "high_adj": "warmest",
            "low_adj": "coldest",
            "zero_heavy": False,
        },
        "sunshine_hours": {
            "label": "Sunshine duration",
            "short_label": "Sunshine",
            "unit": "h",
            "kind": "other",
            "agg": "sum",
            "decimals": 1,
            "colorscale": SUN_COLORSCALE,
            "high_adj": "sunniest",
            "low_adj": "dullest",
            "zero_heavy": False,
        },
        "cloud_cover_mean_pct": {
            "label": "Mean cloud cover",
            "short_label": "Cloud cover",
            "unit": "%",
            "kind": "other",
            "agg": "mean",
            "decimals": 0,
            "colorscale": [[0.0, "#38BDF8"], [0.5, "#94A3B8"], [1.0, "#334155"]],
            "high_adj": "cloudiest",
            "low_adj": "clearest",
            "zero_heavy": False,
        },
        "rel_humidity_mean_pct": {
            "label": "Mean relative humidity",
            "short_label": "Humidity",
            "unit": "%",
            "kind": "other",
            "agg": "mean",
            "decimals": 0,
            "colorscale": [[0.0, "#FDE68A"], [0.5, "#38BDF8"], [1.0, "#1E3A8A"]],
            "high_adj": "most humid",
            "low_adj": "driest",
            "zero_heavy": False,
        },
        "wind_mean_kmh": {
            "label": "Mean wind speed",
            "short_label": "Mean wind",
            "unit": "km/h",
            "kind": "other",
            "agg": "mean",
            "decimals": 1,
            "colorscale": "YlOrRd",
            "high_adj": "windiest",
            "low_adj": "calmest",
            "zero_heavy": False,
        },
        "wind_max_kmh": {
            "label": "Max hourly wind",
            "short_label": "Max wind",
            "unit": "km/h",
            "kind": "other",
            "agg": "max",
            "decimals": 1,
            "colorscale": "OrRd",
            "high_adj": "windiest",
            "low_adj": "calmest",
            "zero_heavy": False,
        },
        "wind_gusts_max_kmh": {
            "label": "Peak wind gust",
            "short_label": "Peak gust",
            "unit": "km/h",
            "kind": "other",
            "agg": "max",
            "decimals": 1,
            "colorscale": "OrRd",
            "high_adj": "gustiest",
            "low_adj": "calmest",
            "zero_heavy": False,
        },
        "surface_pressure_mean_hpa": {
            "label": "Mean surface pressure",
            "short_label": "Mean pressure",
            "unit": "hPa",
            "kind": "other",
            "agg": "mean",
            "decimals": 1,
            "colorscale": "PuOr_r",
            "high_adj": "highest-pressure",
            "low_adj": "lowest-pressure",
            "zero_heavy": False,
        },
        "surface_pressure_min_hpa": {
            "label": "Min surface pressure",
            "short_label": "Min pressure",
            "unit": "hPa",
            "kind": "other",
            "agg": "min",
            "decimals": 1,
            "colorscale": "PuOr_r",
            "high_adj": "highest-pressure",
            "low_adj": "lowest-pressure",
            "zero_heavy": False,
        },
        "surface_pressure_max_hpa": {
            "label": "Max surface pressure",
            "short_label": "Max pressure",
            "unit": "hPa",
            "kind": "other",
            "agg": "max",
            "decimals": 1,
            "colorscale": "PuOr_r",
            "high_adj": "highest-pressure",
            "low_adj": "lowest-pressure",
            "zero_heavy": False,
        },
        "snowfall_cm": {
            "label": "Snowfall",
            "short_label": "Snowfall",
            "unit": "cm",
            "kind": "other",
            "agg": "sum",
            "decimals": 1,
            "colorscale": [[0.0, "rgba(148, 163, 184, 0.18)"], [0.3, "#BAE6FD"], [1.0, "#0284C7"]],
            "high_adj": "snowiest",
            "low_adj": "least snowy",
            "zero_heavy": True,
        },
        "precip_hours": {
            "label": "Precipitation duration",
            "short_label": "Rain hours",
            "unit": "h",
            "kind": "other",
            "agg": "sum",
            "decimals": 1,
            "colorscale": RAIN_COLORSCALE,
            "high_adj": "longest",
            "low_adj": "shortest",
            "zero_heavy": True,
        },
    },
}


@dataclass(frozen=True)
class AwaySpan:
    """Contiguous holiday/repeat span recorded across one or more dates."""

    anchor_date: date
    start_date: date
    end_date: date
    days: int
    combined_max_c: float | None
    combined_min_c: float | None
    split_precip_total_mm: float | None
    dates: tuple[date, ...]


@dataclass(frozen=True)
class SpellRecord:
    """Consecutive-day weather spell with honest gap-border metadata."""

    kind: str
    start_date: date
    end_date: date
    days: int
    borders_gap: bool
    summary_value: float | None
    trace_days: int = 0


def _is_finite(value: Any) -> bool:
    try:
        return value is not None and math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


def _safe_bool(value: Any) -> bool:
    if value is None or pd.isna(value):
        return False
    return bool(value)


def _bool_mask(series: pd.Series) -> pd.Series:
    return series.fillna(False).astype(bool)


def _safe_str(value: Any, default: str = "") -> str:
    if value is None or pd.isna(value):
        return default
    text = str(value)
    return text if text else default


def c_to_f(value_c: float) -> float:
    return value_c * 9.0 / 5.0 + 32.0


def delta_c_to_f(delta_c: float) -> float:
    return delta_c * 9.0 / 5.0


def mm_to_in(value_mm: float) -> float:
    return value_mm / 25.4


def format_temp(
    value_c: float | None,
    imperial: bool = False,
    *,
    signed: bool = False,
    decimals: int = 1,
) -> str:
    """Format a temperature (or delta) in °C or °F."""
    if not _is_finite(value_c):
        return "—"
    raw = float(value_c)
    if imperial:
        val = delta_c_to_f(raw) if signed else c_to_f(raw)
        unit = "°F"
    else:
        val = raw
        unit = "°C"
    spec = f"+.{decimals}f" if signed else f".{decimals}f"
    return f"{val:{spec}} {unit}"


def format_rain(
    value_mm: float | None,
    imperial: bool = False,
    *,
    signed: bool = False,
    decimals: int | None = None,
) -> str:
    """Format a rainfall amount (or delta) in mm or inches."""
    if not _is_finite(value_mm):
        return "—"
    raw = float(value_mm)
    if imperial:
        val = mm_to_in(raw)
        dec = 2 if decimals is None else decimals
        unit = "in"
    else:
        val = raw
        dec = 1 if decimals is None else decimals
        unit = "mm"
    spec = f"+.{dec}f" if signed else f".{dec}f"
    return f"{val:{spec}} {unit}"


def temp_unit_label(imperial: bool) -> str:
    return "°F" if imperial else "°C"


def rain_unit_label(imperial: bool) -> str:
    return "in" if imperial else "mm"


def format_count(value: int) -> str:
    """Format integers with commas only at 10,000 or more (or -10,000 and below)."""
    return f"{int(value):,}" if abs(int(value)) >= 10000 else str(int(value))


def format_uk_date(value: date | datetime | pd.Timestamp) -> str:
    """Format a date as UK prose, e.g. '18 December 2026'."""
    d = value.date() if isinstance(value, (datetime, pd.Timestamp)) else value
    return f"{d.day} {MONTH_NAMES_LONG[d.month - 1]} {d.year}"


def format_uk_date_short(value: date | datetime | pd.Timestamp) -> str:
    """Format a date compactly as e.g. '18 Dec 2026'."""
    d = value.date() if isinstance(value, (datetime, pd.Timestamp)) else value
    return f"{d.day} {MONTH_NAMES_SHORT[d.month - 1]} {d.year}"


def format_day_month(month: int, day: int, *, short_month: bool = False) -> str:
    names = MONTH_NAMES_SHORT if short_month else MONTH_NAMES_LONG
    return f"{day} {names[month - 1]}"


def ordinal(n: int) -> str:
    if 11 <= (n % 100) <= 13:
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def degrees_to_compass(deg: float | None) -> str:
    """Format a meteorological wind bearing in degrees as 16-point compass + degrees."""
    if not _is_finite(deg):
        return "—"
    angle = float(deg) % 360.0
    idx = int((angle + 11.25) // 22.5) % 16
    return f"{SECTOR_LABELS[idx]} ({round(angle)}°)"


def format_gmt_hhmm_to_local(
    target_date: date,
    hhmm: str | None,
    tz_name: str = "Europe/London",
    include_tz: bool = True,
) -> str:
    """Convert a GMT/UTC 'HH:MM' string on target_date to local clock time."""
    if not hhmm:
        return "—"
    text = str(hhmm).strip()
    parts = text.split(":")
    if len(parts) != 2 or not (parts[0].isdigit() and parts[1].isdigit()):
        return "—"
    hour, minute = int(parts[0]), int(parts[1])
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return "—"
    dt_utc = datetime(
        target_date.year, target_date.month, target_date.day, hour, minute, tzinfo=timezone.utc
    )
    dt_local = dt_utc.astimezone(ZoneInfo(tz_name))
    formatted = dt_local.strftime("%H:%M")
    if include_tz:
        tz_label = dt_local.tzname()
        if tz_label:
            return f"{formatted} {tz_label}"
    return formatted


def comparison_month_day(target: date) -> tuple[int, int, bool]:
    """Return (month, day, is_leap_fallback) mapping 29 Feb to 1 Mar for historical cohort."""
    if target.month == 2 and target.day == 29:
        return (3, 1, True)
    return (target.month, target.day, False)


def _get_field(obj: Any, key: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def extract_clicked_date_from_selection(
    selection_event: Any, year: int | None, valid_dates: set[date]
) -> date | None:
    """Extract a clicked calendar date from a Streamlit Plotly selection event."""
    if selection_event is None:
        return None
    selection = _get_field(selection_event, "selection")
    points = _get_field(selection, "points") if selection is not None else None
    if not points:
        return None
    pt = points[0]
    custom = _get_field(pt, "customdata")
    if isinstance(custom, (list, tuple)) and custom:
        custom = custom[0]
    if isinstance(custom, str) and len(custom) >= 10:
        try:
            parsed = date.fromisoformat(custom[:10])
            if parsed in valid_dates:
                return parsed
        except ValueError:
            pass
    if year is not None:
        x_val = _get_field(pt, "x")
        y_val = _get_field(pt, "y")
        if x_val is not None and y_val is not None:
            try:
                week_col = int(round(float(x_val)))
            except (TypeError, ValueError):
                return None
            if isinstance(y_val, str) and y_val in WEEKDAY_NAMES:
                weekday = WEEKDAY_NAMES.index(y_val)
            else:
                try:
                    weekday = int(round(float(y_val)))
                except (TypeError, ValueError):
                    return None
            if 0 <= weekday <= 6:
                jan1 = date(year, 1, 1)
                first_monday = jan1 - timedelta(days=jan1.weekday())
                candidate = first_monday + timedelta(days=week_col * 7 + weekday)
                if candidate.year == year and candidate in valid_dates:
                    return candidate
    return None


def find_away_spans(daily_df: pd.DataFrame) -> list[AwaySpan]:
    """Group contiguous is_repeat=True rows into AwaySpan records."""
    if daily_df.empty or "is_repeat" not in daily_df.columns:
        return []
    rep_df = daily_df[_bool_mask(daily_df["is_repeat"])].sort_values("date")
    if rep_df.empty:
        return []

    spans: list[AwaySpan] = []

    def _flush(rows: list[pd.Series]) -> None:
        if not rows:
            return
        dates = tuple(r["date"].date() for r in rows)
        cmax_vals = [
            float(r["temp_max_c"])
            for r in rows
            if (not _safe_bool(r.get("is_imputed", False)) and _is_finite(r.get("temp_max_c")))
        ]
        cmin_vals = [
            float(r["temp_min_c"])
            for r in rows
            if (not _safe_bool(r.get("is_imputed", False)) and _is_finite(r.get("temp_min_c")))
        ]
        cmax = cmax_vals[0] if cmax_vals else None
        cmin = cmin_vals[0] if cmin_vals else None
        rain_vals = [float(r["precip_mm"]) for r in rows if _is_finite(r.get("precip_mm"))]
        split_rain = sum(rain_vals) if rain_vals else None
        spans.append(
            AwaySpan(
                anchor_date=dates[0],
                start_date=dates[0],
                end_date=dates[-1],
                days=len(dates),
                combined_max_c=cmax,
                combined_min_c=cmin,
                split_precip_total_mm=split_rain,
                dates=dates,
            )
        )

    has_explicit_span = (
        "away_span_start" in rep_df.columns
        and "away_span_end" in rep_df.columns
        and rep_df["away_span_start"].map(_safe_str).str.strip().ne("").any()
    )
    if has_explicit_span:
        current_rows: list[pd.Series] = []
        prev_key: tuple[str, str] | None = None
        for _, row in rep_df.iterrows():
            key = (_safe_str(row.get("away_span_start")), _safe_str(row.get("away_span_end")))
            if prev_key is None or key != prev_key or not key[0]:
                _flush(current_rows)
                current_rows = [row]
            else:
                current_rows.append(row)
            prev_key = key
        _flush(current_rows)
        return spans

    current_rows = []
    prev_date: date | None = None
    for _, row in rep_df.iterrows():
        cur_date = row["date"].date()
        row_imputed = _safe_bool(row.get("is_imputed", False))
        fill_method = _safe_str(row.get("fill_method", ""))
        is_new_anchor = (
            (not row_imputed)
            and (_is_finite(row.get("temp_max_c")) or _is_finite(row.get("temp_min_c")))
        ) or ("repeat_anchor" in fill_method)
        if prev_date is None or cur_date != prev_date + timedelta(days=1) or is_new_anchor:
            _flush(current_rows)
            current_rows = [row]
        else:
            current_rows.append(row)
        prev_date = cur_date
    _flush(current_rows)
    return spans


def get_away_span_for_date(target_date: date, spans: list[AwaySpan]) -> AwaySpan | None:
    """Return the AwaySpan containing target_date, or None."""
    for span in spans:
        if span.start_date <= target_date <= span.end_date:
            return span
    return None


def single_day_valid_temp_mask(df: pd.DataFrame, *, use_gap_fill: bool = False) -> pd.Series:
    """Mask rows eligible for single-day temperature averages, counts, and extreme rankings."""
    if df.empty:
        return pd.Series(dtype=bool)
    mask = pd.Series(True, index=df.index)
    if not use_gap_fill:
        if "is_repeat" in df.columns:
            mask &= ~_bool_mask(df["is_repeat"])
        if "qc_flag" in df.columns:
            mask &= ~df["qc_flag"].astype(str).str.contains("temp_swapped", na=False)
    return mask


def temp_extreme_valid_mask(
    df: pd.DataFrame,
    *,
    use_modelled_gaps: bool = False,
    metric: str | None = None,
) -> pd.Series:
    """Mask rows eligible for temperature extremes, rankings, and spells.

    In modelled mode, includes single-day observed readings plus away-span days where
    the recorded max/min was placed via Open-Meteo (non-peak days stay blank).
    """
    if df.empty:
        return pd.Series(dtype=bool)
    mask = pd.Series(True, index=df.index)
    if "qc_flag" in df.columns:
        mask &= ~df["qc_flag"].astype(str).str.contains("temp_swapped", na=False)
    if "is_repeat" not in df.columns:
        return mask
    non_repeat = ~_bool_mask(df["is_repeat"])
    if not use_modelled_gaps:
        return mask & non_repeat
    if metric == "temp_max_c" and "is_tmax_modelled" in df.columns:
        mod_ok = _bool_mask(df["is_tmax_modelled"])
    elif metric == "temp_min_c" and "is_tmin_modelled" in df.columns:
        mod_ok = _bool_mask(df["is_tmin_modelled"])
    elif metric == "temp_midrange_c" and (
        "is_tmax_modelled" in df.columns and "is_tmin_modelled" in df.columns
    ):
        mod_ok = _bool_mask(df["is_tmax_modelled"]) & _bool_mask(df["is_tmin_modelled"])
    elif "is_temp_modelled" in df.columns:
        mod_ok = _bool_mask(df["is_temp_modelled"])
    else:
        mod_ok = pd.Series(False, index=df.index)
    return mask & (non_repeat | mod_ok)


def rain_record_valid_mask(df: pd.DataFrame, *, use_modelled_gaps: bool = False) -> pd.Series:
    """Mask rows eligible for 'wettest day' rankings.

    When ``use_modelled_gaps`` is False (default), returns strictly observed single-day
    readings. When True, also includes redistributed away-span rainfall while still
    excluding unrecorded months, imputed rows, and unmodelled repeat rows.
    """
    if df.empty:
        return pd.Series(dtype=bool)
    mask = pd.Series(True, index=df.index)
    if "is_precip_not_recorded" in df.columns:
        mask &= ~_bool_mask(df["is_precip_not_recorded"])
    if "is_imputed" in df.columns:
        mask &= ~_bool_mask(df["is_imputed"])
    has_repeat = "is_repeat" in df.columns
    has_mod = "is_precip_modelled" in df.columns
    if not use_modelled_gaps:
        if has_repeat:
            mask &= ~_bool_mask(df["is_repeat"])
        if has_mod:
            mask &= ~_bool_mask(df["is_precip_modelled"])
        return mask
    if has_repeat:
        non_repeat = ~_bool_mask(df["is_repeat"])
        mod_ok = (
            _bool_mask(df["is_precip_modelled"]) if has_mod else pd.Series(False, index=df.index)
        )
        mask &= non_repeat | mod_ok
    return mask


def annual_extreme_temp_mask(
    df: pd.DataFrame,
    *,
    use_gap_fill: bool = False,
    use_modelled_gaps: bool = False,
) -> pd.Series:
    """Mask rows eligible for annual max/min temperature extremes.

    Includes holiday away-span anchors whose span lies entirely within one calendar
    year (since the extreme occurred in that year), while excluding cross-year spans
    and swapped readings (``temp_swapped``) in observed-only mode. When modelled
    away-span dates are active, each placed max/min belongs to its assigned year.
    """
    if df.empty:
        return pd.Series(dtype=bool)
    mask = pd.Series(True, index=df.index)
    if use_gap_fill:
        return mask
    if "qc_flag" in df.columns:
        mask &= ~df["qc_flag"].astype(str).str.contains("temp_swapped", na=False)
    if use_modelled_gaps:
        return mask
    if "is_repeat" in df.columns and "date" in df.columns:
        cross_year_dates = {
            d
            for span in find_away_spans(df)
            if span.start_date.year != span.end_date.year
            for d in span.dates
        }
        if cross_year_dates:
            mask &= ~df["date"].dt.date.isin(cross_year_dates)
    return mask


def format_modelled_label(method: str) -> str:
    """Return a concise plain-English label for a modelled away-span method tag."""
    labels = {
        "om_max_day_attribution": "placed on warmest Open-Meteo day",
        "om_max_day_attribution_tie_earliest": "placed on earliest tied warmest Open-Meteo day",
        "om_min_day_attribution": "placed on coldest Open-Meteo day",
        "om_min_day_attribution_tie_earliest": "placed on earliest tied coldest Open-Meteo day",
        "anchor_fallback_om_missing": "kept on span start day (Open-Meteo unavailable)",
        "om_proportional_split": "split proportionally to Open-Meteo rainfall",
        "om_proportional_split_zero_kept_trace": (
            "kept as trace (0.0 mm share from Open-Meteo rainfall)"
        ),
        "even_split_om_zero_fallback": (
            "split evenly across span (Open-Meteo recorded 0.0 mm)"
        ),
        "even_split_om_zero_fallback_zero_kept_trace": (
            "kept as trace (even-split fallback)"
        ),
    }
    return labels.get(method, method.replace("_", " "))


def get_day_quirk_notices(
    row: pd.Series | dict[str, Any],
    away_span: AwaySpan | None,
    *,
    use_gap_fill: bool = False,
    use_modelled_gaps: bool = False,
) -> list[dict[str, str]]:
    """Build calm, plain-English inline data-quality notices for a single day."""
    notices: list[dict[str, str]] = []
    qc_flag = _safe_str(row.get("qc_flag"))
    parse_status = _safe_str(row.get("parse_status"))
    is_imputed = _safe_bool(row.get("is_imputed", False))
    is_modelled = _safe_bool(row.get("is_modelled", False))
    is_not_rec = _safe_bool(row.get("is_precip_not_recorded", False))
    is_trace = _safe_bool(row.get("is_trace", False))

    if away_span is not None:
        span_txt = (
            f"{format_uk_date_short(away_span.start_date)} to "
            f"{format_uk_date_short(away_span.end_date)} ({away_span.days} days)"
        )
        if use_modelled_gaps and away_span.days > 1:
            parts: list[str] = []
            if _safe_bool(row.get("is_tmax_modelled", False)):
                parts.append(
                    "Max temp: "
                    f"{format_modelled_label(_safe_str(row.get('tmax_model_method')))}."
                )
            if _safe_bool(row.get("is_tmin_modelled", False)):
                parts.append(
                    "Min temp: "
                    f"{format_modelled_label(_safe_str(row.get('tmin_model_method')))}."
                )
            if _safe_bool(row.get("is_precip_modelled", False)):
                parts.append(
                    "Rainfall: "
                    f"{format_modelled_label(_safe_str(row.get('precip_model_method')))}."
                )
            if not parts:
                parts.append(
                    "No temperature placed on this non-peak day (left blank)."
                )
            detail_txt = " ".join(parts)
            notices.append(
                {
                    "kind": "away_span",
                    "title": "Modelled away span",
                    "body": (
                        f"This day falls inside an away span: {span_txt}. {detail_txt} "
                        "Placed temperatures are included in daily views and extremes, "
                        "but excluded from monthly and annual averages. "
                        "Modelled rainfall is included in wettest-day rankings and biggest storms."
                    ),
                }
            )
        else:
            notices.append(
                {
                    "kind": "away_span",
                    "title": "Away span",
                    "body": (
                        f"This day falls inside a holiday repeat span: {span_txt}. "
                        "The combined max/min reading covers the whole span and is excluded "
                        "from single-day temperature averages and top-10 records."
                    ),
                }
            )

    if "value_override_" in parse_status:
        notices.append(
            {
                "kind": "value_override",
                "title": "Approved source typo correction",
                "body": (
                    "This date uses an approved pipeline override for its processed "
                    "metric value or trace flag; the original spreadsheet entry is "
                    "preserved verbatim in the raw audit columns."
                ),
            }
        )

    if "temp_swapped" in qc_flag:
        if use_gap_fill and is_imputed:
            notices.append(
                {
                    "kind": "swapped",
                    "title": "Swapped source reading replaced",
                    "body": (
                        "The original spreadsheet entry had max and min swapped; "
                        "gap-fill mode displays a bias-adjusted Open-Meteo estimate."
                    ),
                }
            )
        else:
            notices.append(
                {
                    "kind": "swapped",
                    "title": "Swapped max/min entry",
                    "body": (
                        "The original spreadsheet entry recorded a maximum lower than "
                        "the minimum. It is kept verbatim here and excluded from "
                        "single-day temperature record rankings."
                    ),
                }
            )

    if "omitted_row" in qc_flag or parse_status == "missing_source_date":
        notices.append(
            {
                "kind": "missing_month",
                "title": "Missing garden record",
                "body": (
                    "No source workbook row exists for this date. "
                    "Open-Meteo Yatton readings are shown below for context."
                ),
            }
        )

    if is_not_rec:
        notices.append(
            {
                "kind": "rain_start",
                "title": "Rain gauge not yet recording",
                "body": (
                    "The copper rain gauge began recording in October 1981. "
                    "July to September 1981 are excluded from rainfall totals, records, "
                    "and dry spells."
                ),
            }
        )

    if is_trace and not is_not_rec:
        notices.append(
            {
                "kind": "trace",
                "title": "Trace rainfall",
                "body": "Recorded as Trace (too small to measure numerically, not zero).",
            }
        )

    if use_gap_fill and is_imputed and not is_modelled:
        method = _safe_str(row.get("fill_method"), "bias-adjusted Open-Meteo")
        notices.append(
            {
                "kind": "imputed",
                "title": "Gap-filled estimate",
                "body": f"Includes a bias-adjusted Open-Meteo estimate ({method}).",
            }
        )

    return notices


def compute_monthly_baselines(
    monthly_df: pd.DataFrame,
    daily_df: pd.DataFrame,
    *,
    use_gap_fill: bool = False,
) -> dict[int, dict[str, Any]]:
    """Compute 1991-2020 monthly baselines for both observed-only and gap-filled modes."""
    result: dict[int, dict[str, Any]] = {}

    if use_gap_fill:
        base_days = daily_df[
            (daily_df["year"] >= BASELINE_START_YEAR) & (daily_df["year"] <= BASELINE_END_YEAR)
        ].copy()
        for m in range(1, 13):
            msub = base_days[base_days["month"] == m]
            if msub.empty:
                result[m] = {
                    "temp_mid_mean_c": None,
                    "temp_max_mean_c": None,
                    "temp_min_mean_c": None,
                    "precip_mean_mm": None,
                    "wet_days_mean": None,
                    "frost_days_mean": None,
                    "temp_valid_years": 0,
                    "precip_valid_years": 0,
                    "low_year_count_note": "",
                }
                continue
            by_year = msub.groupby("year")
            t_mid_yr = by_year["temp_midrange_c"].mean().dropna()
            t_max_yr = by_year["temp_max_c"].mean().dropna()
            t_min_yr = by_year["temp_min_c"].mean().dropna()
            p_sum_yr = by_year["precip_mm"].sum(min_count=1).dropna()
            wet_yr = (
                by_year["precip_mm"]
                .apply(
                    lambda s: float((s.dropna() >= WET_DAY_THRESHOLD_MM).sum())
                    if s.notna().any()
                    else np.nan
                )
                .dropna()
            )
            frost_yr = (
                by_year["temp_min_c"]
                .apply(lambda s: float((s.dropna() <= 0.0).sum()) if s.notna().any() else np.nan)
                .dropna()
            )
            result[m] = {
                "temp_mid_mean_c": float(t_mid_yr.mean()) if not t_mid_yr.empty else None,
                "temp_max_mean_c": float(t_max_yr.mean()) if not t_max_yr.empty else None,
                "temp_min_mean_c": float(t_min_yr.mean()) if not t_min_yr.empty else None,
                "precip_mean_mm": float(p_sum_yr.mean()) if not p_sum_yr.empty else None,
                "wet_days_mean": float(wet_yr.mean()) if not wet_yr.empty else None,
                "frost_days_mean": float(frost_yr.mean()) if not frost_yr.empty else None,
                "temp_valid_years": int(len(t_mid_yr)),
                "precip_valid_years": int(len(p_sum_yr)),
                "low_year_count_note": "",
            }
        return result

    base_m = monthly_df[
        (monthly_df["year"] >= BASELINE_START_YEAR) & (monthly_df["year"] <= BASELINE_END_YEAR)
    ].copy()
    for m in range(1, 13):
        msub = base_m[base_m["month"] == m]
        t_sub = msub[_bool_mask(msub["passes_temp_gate"])]
        p_sub = msub[_bool_mask(msub["passes_precip_gate"])]
        t_years = int(t_sub["temp_midrange_mean_c"].dropna().count())
        p_years = int(p_sub["precip_sum_mm"].dropna().count())
        notes: list[str] = []
        if t_years < BASELINE_MIN_VALID_YEARS:
            notes.append(f"temp uses {t_years} complete yrs")
        if p_years < BASELINE_MIN_VALID_YEARS:
            notes.append(f"rainfall uses {p_years} complete yrs")
        note = (
            f"Observed baseline ({', '.join(notes)}; 1991–2020)"
            if notes
            else ""
        )
        result[m] = {
            "temp_mid_mean_c": (
                float(t_sub["temp_midrange_mean_c"].dropna().mean()) if t_years > 0 else None
            ),
            "temp_max_mean_c": (
                float(t_sub["temp_max_mean_c"].dropna().mean())
                if t_sub["temp_max_mean_c"].notna().any()
                else None
            ),
            "temp_min_mean_c": (
                float(t_sub["temp_min_mean_c"].dropna().mean())
                if t_sub["temp_min_mean_c"].notna().any()
                else None
            ),
            "precip_mean_mm": (
                float(p_sub["precip_sum_mm"].dropna().mean()) if p_years > 0 else None
            ),
            "wet_days_mean": (
                float(p_sub["wet_days_ge_1mm_scaled"].dropna().mean())
                if p_sub["wet_days_ge_1mm_scaled"].notna().any()
                else None
            ),
            "frost_days_mean": (
                float(t_sub["frost_days_le_0c_scaled"].dropna().mean())
                if t_sub["frost_days_le_0c_scaled"].notna().any()
                else None
            ),
            "temp_valid_years": t_years,
            "precip_valid_years": p_years,
            "low_year_count_note": note,
        }
    return result


def compute_partial_year_baseline(
    daily_df: pd.DataFrame,
    target_year: int,
    *,
    use_gap_fill: bool = False,
) -> dict[str, Any]:
    """Compare a year (complete or partial) against the matching MM-DD window in 1991-2020."""
    yr_df = daily_df[daily_df["year"] == target_year].sort_values("date")
    if yr_df.empty:
        return {
            "is_partial": False,
            "day_count": 0,
            "temp_mid_mean_c": None,
            "precip_sum_mm": None,
            "wet_days_mean": None,
            "frost_days_mean": None,
        }

    start_d = yr_df["date"].iloc[0].date()
    end_d = yr_df["date"].iloc[-1].date()
    expected_days = 366 if pd.Timestamp(target_year, 12, 31).is_leap_year else 365
    is_partial = (
        len(yr_df) < expected_days - 2
        or start_d > date(target_year, 1, 2)
        or end_d < date(target_year, 12, 30)
    )

    start_md = (start_d.month, start_d.day)
    end_md = (end_d.month, end_d.day)

    base = daily_df[
        (daily_df["year"] >= BASELINE_START_YEAR) & (daily_df["year"] <= BASELINE_END_YEAR)
    ].copy()
    md_pairs = list(zip(base["month"], base["day"]))
    in_window = pd.Series(
        [start_md <= md <= end_md for md in md_pairs],
        index=base.index,
        dtype=bool,
    )
    base_win = base.loc[in_window].copy()
    if base_win.empty:
        return {
            "is_partial": is_partial,
            "start_date": start_d,
            "end_date": end_d,
            "day_count": int(len(yr_df)),
            "expected_days": expected_days,
            "temp_mid_mean_c": None,
            "precip_sum_mm": None,
            "wet_days_mean": None,
            "frost_days_mean": None,
        }

    t_valid = single_day_valid_temp_mask(base_win, use_gap_fill=use_gap_fill)
    base_t = base_win[t_valid]
    t_mid_yr = base_t.groupby("year")["temp_midrange_c"].mean().dropna()
    p_sum_yr = base_win.groupby("year")["precip_mm"].sum(min_count=1).dropna()
    wet_yr = (
        base_win.groupby("year")["precip_mm"]
        .apply(
            lambda s: float((s.dropna() >= WET_DAY_THRESHOLD_MM).sum())
            if s.notna().any()
            else np.nan
        )
        .dropna()
    )
    frost_yr = (
        base_t.groupby("year")["temp_min_c"]
        .apply(lambda s: float((s.dropna() <= 0.0).sum()) if s.notna().any() else np.nan)
        .dropna()
    )

    return {
        "is_partial": is_partial,
        "start_date": start_d,
        "end_date": end_d,
        "day_count": int(len(yr_df)),
        "expected_days": expected_days,
        "temp_mid_mean_c": float(t_mid_yr.mean()) if not t_mid_yr.empty else None,
        "precip_sum_mm": float(p_sum_yr.mean()) if not p_sum_yr.empty else None,
        "wet_days_mean": float(wet_yr.mean()) if not wet_yr.empty else None,
        "frost_days_mean": float(frost_yr.mean()) if not frost_yr.empty else None,
    }


def _rank_value(
    val: float | None, series: pd.Series, *, high_is_first: bool = True
) -> dict[str, Any]:
    valid = series.dropna().astype(float)
    valid = valid[np.isfinite(valid)]
    n = int(len(valid))
    if val is None or not _is_finite(val) or n == 0:
        return {
            "n": n,
            "rank_high": None,
            "rank_low": None,
            "percentile": None,
            "rank_primary": None,
        }
    v = float(val)
    less = int((valid < v - 1e-9).sum())
    equal = int((np.abs(valid - v) <= 1e-9).sum())
    greater = int((valid > v + 1e-9).sum())
    percentile = round(100.0 * (less + 0.5 * equal) / n)
    return {
        "n": n,
        "rank_high": 1 + greater,
        "rank_low": 1 + less,
        "percentile": percentile,
        "rank_primary": (1 + greater) if high_is_first else (1 + less),
    }


def compute_day_ranks(
    target_date: date,
    daily_df: pd.DataFrame,
    *,
    use_gap_fill: bool = False,
    use_modelled_gaps: bool = False,
) -> dict[str, dict[str, Any]]:
    """Compute calendar-date (MM-DD), month, and all-time ranks for a garden day."""
    target_rows = daily_df[daily_df["date"].dt.date == target_date]
    if target_rows.empty:
        return {}
    row = target_rows.iloc[0]
    cm, cd, is_leap_fb = comparison_month_day(target_date)

    p_all = daily_df[rain_record_valid_mask(daily_df, use_modelled_gaps=use_modelled_gaps)]
    p_date_cohort = p_all[(p_all["month"] == cm) & (p_all["day"] == cd)]
    p_month_cohort = p_all[p_all["month"] == target_date.month]

    out: dict[str, dict[str, Any]] = {}
    for col in ("temp_max_c", "temp_min_c", "temp_midrange_c"):
        if use_modelled_gaps:
            t_mask = temp_extreme_valid_mask(daily_df, use_modelled_gaps=True, metric=col)
            row_col_ok = "temp_swapped" not in _safe_str(row.get("qc_flag")) and (
                not _safe_bool(row.get("is_repeat", False))
                or (
                    col == "temp_max_c"
                    and _safe_bool(row.get("is_tmax_modelled", False))
                )
                or (
                    col == "temp_min_c"
                    and _safe_bool(row.get("is_tmin_modelled", False))
                )
                or (
                    col == "temp_midrange_c"
                    and _safe_bool(row.get("is_tmax_modelled", False))
                    and _safe_bool(row.get("is_tmin_modelled", False))
                )
            )
        else:
            t_mask = single_day_valid_temp_mask(daily_df, use_gap_fill=use_gap_fill)
            row_col_ok = use_gap_fill or (
                not _safe_bool(row.get("is_repeat", False))
                and "temp_swapped" not in _safe_str(row.get("qc_flag"))
            )
        t_all = daily_df[t_mask]
        t_date_cohort = t_all[(t_all["month"] == cm) & (t_all["day"] == cd)]
        t_month_cohort = t_all[t_all["month"] == target_date.month]
        val = float(row[col]) if row_col_ok and _is_finite(row.get(col)) else None
        date_series = (
            pd.concat([t_date_cohort[col], pd.Series([val], dtype=float)], ignore_index=True)
            if is_leap_fb and val is not None
            else t_date_cohort[col]
        )
        out[col] = {
            "date": _rank_value(val, date_series),
            "month": _rank_value(val, t_month_cohort[col]),
            "all_time": _rank_value(val, t_all[col]),
            "is_leap_fallback": is_leap_fb,
        }

    row_rain_ok = (
        not _safe_bool(row.get("is_precip_not_recorded", False))
        and not _safe_bool(row.get("is_imputed", False))
        and (
            not _safe_bool(row.get("is_repeat", False))
            or (use_modelled_gaps and _safe_bool(row.get("is_precip_modelled", False)))
        )
        and (use_modelled_gaps or not _safe_bool(row.get("is_precip_modelled", False)))
    )
    p_val = (
        float(row["precip_mm"])
        if row_rain_ok and _is_finite(row.get("precip_mm"))
        else None
    )
    p_date_series = (
        pd.concat(
            [p_date_cohort["precip_mm"], pd.Series([p_val], dtype=float)], ignore_index=True
        )
        if is_leap_fb and p_val is not None
        else p_date_cohort["precip_mm"]
    )
    out["precip_mm"] = {
        "date": _rank_value(p_val, p_date_series),
        "month": _rank_value(p_val, p_month_cohort["precip_mm"]),
        "all_time": _rank_value(p_val, p_all["precip_mm"]),
        "is_leap_fallback": is_leap_fb,
    }
    return out


def compute_day_baseline(
    target_date: date,
    daily_df: pd.DataFrame,
    *,
    use_gap_fill: bool = False,
    start_year: int = BASELINE_START_YEAR,
    end_year: int = BASELINE_END_YEAR,
) -> dict[str, Any]:
    """Compute same-calendar-date baseline means over 1991–2020 (leap days use 1 Mar)."""
    cm, cd, is_leap_fb = comparison_month_day(target_date)
    sub = daily_df[
        (daily_df["year"] >= start_year)
        & (daily_df["year"] <= end_year)
        & (daily_df["month"] == cm)
        & (daily_df["day"] == cd)
    ]
    if sub.empty:
        return {
            "temp_max_mean_c": None,
            "temp_min_mean_c": None,
            "temp_mid_mean_c": None,
            "precip_mean_mm": None,
            "temp_valid_years": 0,
            "precip_valid_years": 0,
            "is_leap_fallback": is_leap_fb,
        }
    t_sub = sub[single_day_valid_temp_mask(sub, use_gap_fill=use_gap_fill)]
    p_sub = sub[rain_record_valid_mask(sub)]

    def _safe_mean(frame: pd.DataFrame, col: str) -> float | None:
        if col not in frame.columns:
            return None
        s = pd.to_numeric(frame[col], errors="coerce").dropna()
        return float(s.mean()) if not s.empty else None

    return {
        "temp_max_mean_c": _safe_mean(t_sub, "temp_max_c"),
        "temp_min_mean_c": _safe_mean(t_sub, "temp_min_c"),
        "temp_mid_mean_c": _safe_mean(t_sub, "temp_midrange_c"),
        "precip_mean_mm": _safe_mean(p_sub, "precip_mm"),
        "temp_valid_years": int(t_sub["year"].nunique()) if not t_sub.empty else 0,
        "precip_valid_years": int(p_sub["year"].nunique()) if not p_sub.empty else 0,
        "is_leap_fallback": is_leap_fb,
    }


def format_rank_percent(rank: int, total: int) -> str:
    """Format a 1-based rank out of total as a compact percentage (never 0%)."""
    if total <= 0 or rank <= 0:
        return ""
    pct = (float(rank) / float(total)) * 100.0
    if pct < 1.0:
        return "< 1%"
    return f"{min(100, round(pct))}%"


def pick_closer_extreme(
    rank_high: int,
    rank_low: int,
    high_adj: str,
    low_adj: str,
) -> tuple[str, int]:
    """Choose the closer extreme adjective and its 1-based rank (ties favour high_adj)."""
    if rank_low < rank_high:
        return low_adj, rank_low
    return high_adj, rank_high


def compute_month_rank(
    year: int,
    month: int,
    monthly_df: pd.DataFrame,
    *,
    metric: str = "precip_sum_mm",
    high_is_first: bool = True,
) -> dict[str, Any]:
    """Rank a single month against all qualifying instances of the same calendar month."""
    sub = monthly_df[monthly_df["month"] == month].copy()
    gate_col = "passes_precip_gate" if "precip" in metric or "wet" in metric else "passes_temp_gate"
    if gate_col in sub.columns:
        sub = sub[_bool_mask(sub[gate_col])]
    sub = sub.dropna(subset=[metric])
    target = sub[sub["year"] == year]
    if target.empty:
        return {"rank": None, "n": int(len(sub))}
    val = float(target.iloc[0][metric])
    info = _rank_value(val, sub[metric], high_is_first=high_is_first)
    return {
        "rank": info["rank_primary"],
        "rank_high": info["rank_high"],
        "rank_low": info["rank_low"],
        "n": info["n"],
        "value": val,
        "month_name": MONTH_NAMES_LONG[month - 1],
    }


def compute_month_ranks_full(
    year: int,
    month: int,
    monthly_df: pd.DataFrame,
) -> dict[str, dict[str, Any]]:
    """Compute same-calendar-month and all-time ranks for monthly rainfall and midrange temp."""
    out: dict[str, dict[str, Any]] = {}
    month_name = MONTH_NAMES_LONG[month - 1]
    for metric, gate_col in (
        ("precip_sum_mm", "passes_precip_gate"),
        ("temp_midrange_mean_c", "passes_temp_gate"),
    ):
        if monthly_df.empty or metric not in monthly_df.columns:
            out[metric] = {
                "eligible": False,
                "month_name": month_name,
                "same_month": {"n": 0, "rank_high": None, "rank_low": None},
                "all_time": {"n": 0, "rank_high": None, "rank_low": None},
            }
            continue
        qual = monthly_df.copy()
        if gate_col in qual.columns:
            qual = qual[_bool_mask(qual[gate_col])]
        qual = qual.dropna(subset=[metric])
        same = qual[qual["month"] == month]
        target = same[same["year"] == year]
        if target.empty:
            out[metric] = {
                "eligible": False,
                "month_name": month_name,
                "same_month": {"n": int(len(same)), "rank_high": None, "rank_low": None},
                "all_time": {"n": int(len(qual)), "rank_high": None, "rank_low": None},
            }
            continue
        val = float(target.iloc[0][metric])
        out[metric] = {
            "eligible": True,
            "month_name": month_name,
            "value": val,
            "same_month": _rank_value(val, same[metric]),
            "all_time": _rank_value(val, qual[metric]),
        }
    return out


def compute_year_ranks(
    year: int,
    daily_df: pd.DataFrame,
    monthly_df: pd.DataFrame,
    *,
    use_gap_fill: bool = False,
    use_modelled_gaps: bool = False,
) -> dict[str, dict[str, Any]]:
    """Rank a complete year for rainfall and daily average temperature against complete years."""
    annual = compute_annual_summary(
        daily_df,
        monthly_df,
        use_gap_fill=use_gap_fill,
        use_modelled_gaps=use_modelled_gaps,
    )
    out: dict[str, dict[str, Any]] = {}
    for metric, gate_col in (
        ("precip_mm", "passes_rain_year"),
        ("temp_midrange_c", "passes_temp_year"),
    ):
        if annual.empty or metric not in annual.columns:
            out[metric] = {"eligible": False, "n": 0, "rank_high": None, "rank_low": None}
            continue
        qual = annual[_bool_mask(annual[gate_col])].dropna(subset=[metric])
        target = qual[qual["year"] == year]
        if target.empty:
            out[metric] = {
                "eligible": False,
                "n": int(len(qual)),
                "rank_high": None,
                "rank_low": None,
            }
            continue
        val = float(target.iloc[0][metric])
        info = _rank_value(val, qual[metric])
        out[metric] = {
            "eligible": True,
            "value": val,
            "n": info["n"],
            "rank_high": info["rank_high"],
            "rank_low": info["rank_low"],
        }
    return out


def compute_annual_summary(
    daily_df: pd.DataFrame,
    monthly_df: pd.DataFrame,
    *,
    use_gap_fill: bool = False,
    use_modelled_gaps: bool = False,
) -> pd.DataFrame:
    """Compute annual garden summary metrics, respecting completeness gates."""
    years = sorted(int(y) for y in daily_df["year"].unique())
    # Compute once over full daily_df so cross-year away spans are detected reliably.
    extreme_mask = annual_extreme_temp_mask(
        daily_df, use_gap_fill=use_gap_fill, use_modelled_gaps=use_modelled_gaps
    )
    rows: list[dict[str, Any]] = []
    for y in years:
        ydf = daily_df[daily_df["year"] == y]
        t_valid = single_day_valid_temp_mask(ydf, use_gap_fill=use_gap_fill)
        yt = ydf[t_valid]
        yt_ext = ydf[extreme_mask.reindex(ydf.index, fill_value=False)]
        yp = ydf[~_bool_mask(ydf["is_precip_not_recorded"])]

        mdf = monthly_df[monthly_df["year"] == y] if not monthly_df.empty else monthly_df
        temp_months_ok = int(_bool_mask(mdf["passes_temp_gate"]).sum()) if not mdf.empty else 0
        rain_months_ok = int(_bool_mask(mdf["passes_precip_gate"]).sum()) if not mdf.empty else 0
        expected_days = 366 if pd.Timestamp(y, 12, 31).is_leap_year else 365
        is_complete_year = len(ydf) >= expected_days - 2

        if use_gap_fill:
            passes_temp = is_complete_year
            passes_rain = is_complete_year and y > 1981
        else:
            passes_temp = is_complete_year and temp_months_ok >= 10
            passes_rain = is_complete_year and rain_months_ok == 12

        rows.append(
            {
                "year": y,
                "days_logged": int(len(ydf)),
                "expected_days": expected_days,
                "is_complete_year": is_complete_year,
                "passes_temp_year": passes_temp,
                "passes_rain_year": passes_rain,
                "temp_midrange_c": float(yt["temp_midrange_c"].mean())
                if yt["temp_midrange_c"].notna().any()
                else np.nan,
                "temp_max_c": float(yt_ext["temp_max_c"].max())
                if yt_ext["temp_max_c"].notna().any()
                else np.nan,
                "temp_min_c": float(yt_ext["temp_min_c"].min())
                if yt_ext["temp_min_c"].notna().any()
                else np.nan,
                "precip_mm": float(yp["precip_mm"].sum(min_count=1))
                if yp["precip_mm"].notna().any()
                else np.nan,
                "wet_days": int((yp["precip_mm"].dropna() >= WET_DAY_THRESHOLD_MM).sum())
                if yp["precip_mm"].notna().any()
                else np.nan,
                "frost_days": int((yt["temp_min_c"].dropna() <= 0.0).sum())
                if yt["temp_min_c"].notna().any()
                else np.nan,
            }
        )
    return pd.DataFrame(rows)


def _competition_ranks(values: list[float], *, tol: float = 1e-9) -> list[int]:
    """Assign competition ranks (1, 1, 3, ...) to already-sorted values."""
    ranks: list[int] = []
    anchor: float | None = None
    current_rank = 1
    for i, val in enumerate(values):
        if anchor is None or abs(val - anchor) > tol:
            current_rank = i + 1
            anchor = val
        ranks.append(current_rank)
    return ranks


def compute_top_records(
    daily_df: pd.DataFrame,
    monthly_df: pd.DataFrame,
    *,
    level: Literal["days", "months", "years"],
    metric: str,
    ascending: bool = False,
    top_n: int = 10,
    use_gap_fill: bool = False,
    use_modelled_gaps: bool = False,
) -> list[dict[str, Any]]:
    """Return top-N records at Day, Month, or Year level respecting data-quality exclusions."""
    records: list[dict[str, Any]] = []
    if level == "days":
        if metric in {"temp_max_c", "temp_min_c", "temp_midrange_c"}:
            if use_modelled_gaps:
                sub = daily_df[
                    temp_extreme_valid_mask(daily_df, use_modelled_gaps=True, metric=metric)
                ]
            else:
                sub = daily_df[single_day_valid_temp_mask(daily_df, use_gap_fill=use_gap_fill)]
        else:
            sub = daily_df[rain_record_valid_mask(daily_df, use_modelled_gaps=use_modelled_gaps)]
        sub = (
            sub.dropna(subset=[metric])
            .sort_values([metric, "date"], ascending=[ascending, True])
            .head(top_n)
        )
        ranks = _competition_ranks([float(v) for v in sub[metric]])
        for rank, (_, r) in zip(ranks, sub.iterrows()):
            d = r["date"].date()
            if metric == "temp_max_c":
                is_mod = _safe_bool(r.get("is_tmax_modelled", False))
            elif metric == "temp_min_c":
                is_mod = _safe_bool(r.get("is_tmin_modelled", False))
            elif metric == "temp_midrange_c":
                is_mod = _safe_bool(r.get("is_tmax_modelled", False)) and _safe_bool(
                    r.get("is_tmin_modelled", False)
                )
            else:
                is_mod = _safe_bool(r.get("is_precip_modelled", False))
            records.append(
                {
                    "rank": rank,
                    "label": format_uk_date_short(d),
                    "value": float(r[metric]),
                    "date": d,
                    "year": d.year,
                    "month": d.month,
                    "is_imputed": _safe_bool(r.get("is_imputed", False)),
                    "is_modelled": bool(use_modelled_gaps and is_mod),
                }
            )
        return records

    if level == "months":
        if use_gap_fill:
            if daily_df.empty:
                return []
            month_rows: list[dict[str, Any]] = []
            for (y, m), grp in daily_df.groupby(["year", "month"]):
                y_i, m_i = int(y), int(m)
                expected_m_days = calendar.monthrange(y_i, m_i)[1]
                if len(grp) < expected_m_days:
                    continue
                if metric == "precip_mm":
                    if (
                        "is_precip_not_recorded" in grp.columns
                        and _bool_mask(grp["is_precip_not_recorded"]).any()
                    ):
                        continue
                    if int(grp["precip_mm"].notna().sum()) < expected_m_days:
                        continue
                    val = grp["precip_mm"].sum(min_count=1)
                else:
                    if int(grp[metric].notna().sum()) < expected_m_days:
                        continue
                    val = grp[metric].mean()
                if not _is_finite(val):
                    continue
                imp = (
                    bool(grp["is_imputed"].eq(True).any())
                    if "is_imputed" in grp.columns
                    else False
                )
                month_rows.append(
                    {"year": y_i, "month": m_i, "value": float(val), "is_imputed": imp}
                )
            month_rows.sort(
                key=lambda item: (
                    item["value"] if ascending else -item["value"],
                    item["year"],
                    item["month"],
                )
            )
            top_items = month_rows[:top_n]
            ranks = _competition_ranks([float(item["value"]) for item in top_items])
            for rank, item in zip(ranks, top_items):
                y_i, m_i = item["year"], item["month"]
                records.append(
                    {
                        "rank": rank,
                        "label": f"{MONTH_NAMES_SHORT[m_i - 1]} {y_i}",
                        "value": item["value"],
                        "date": date(y_i, m_i, 1),
                        "year": y_i,
                        "month": m_i,
                        "is_imputed": item["is_imputed"],
                    }
                )
            return records

        # At month level, temp_max_c / temp_min_c rank monthly means (gated by completeness).
        if metric == "precip_mm":
            col, gate = "precip_sum_mm", "passes_precip_gate"
        elif metric == "temp_max_c":
            col, gate = "temp_max_mean_c", "passes_temp_gate"
        elif metric == "temp_min_c":
            col, gate = "temp_min_mean_c", "passes_temp_gate"
        else:
            col, gate = "temp_midrange_mean_c", "passes_temp_gate"
        sub = monthly_df[_bool_mask(monthly_df[gate])].dropna(subset=[col])
        sub = sub.sort_values([col, "year", "month"], ascending=[ascending, True, True]).head(top_n)
        ranks = _competition_ranks([float(v) for v in sub[col]])
        for rank, (_, r) in zip(ranks, sub.iterrows()):
            y, m = int(r["year"]), int(r["month"])
            records.append(
                {
                    "rank": rank,
                    "label": f"{MONTH_NAMES_SHORT[m - 1]} {y}",
                    "value": float(r[col]),
                    "date": date(y, m, 1),
                    "year": y,
                    "month": m,
                    "is_imputed": False,
                }
            )
        return records

    ann = compute_annual_summary(
        daily_df, monthly_df, use_gap_fill=use_gap_fill, use_modelled_gaps=use_modelled_gaps
    )
    if ann.empty:
        return []
    # Annual extremes ignore completeness gates; averages, totals, and counts remain gated.
    if metric in {"temp_max_c", "temp_min_c"}:
        gate_col: str | None = None
    elif metric in {"precip_mm", "wet_days"}:
        gate_col = "passes_rain_year"
    else:
        gate_col = "passes_temp_year"
    sub = ann[_bool_mask(ann[gate_col])] if gate_col is not None else ann
    sub = sub.dropna(subset=[metric])
    sub = sub.sort_values([metric, "year"], ascending=[ascending, True]).head(top_n)
    imputed_years: set[int] = set()
    if use_gap_fill and "is_imputed" in daily_df.columns and not daily_df.empty:
        imputed_years = {
            int(y)
            for y in daily_df.loc[_bool_mask(daily_df["is_imputed"]), "year"].unique()
        }
    ranks = _competition_ranks([float(v) for v in sub[metric]])
    for rank, (_, r) in zip(ranks, sub.iterrows()):
        y = int(r["year"])
        records.append(
            {
                "rank": rank,
                "label": str(y),
                "value": float(r[metric]),
                "date": date(y, 1, 1),
                "year": y,
                "month": 1,
                "is_imputed": y in imputed_years,
            }
        )
    return records


def _collect_spells(
    daily_df: pd.DataFrame,
    qualifies_mask: pd.Series,
    gap_mask: pd.Series,
    *,
    kind: str,
    value_col: str | None = None,
    agg: str = "sum",
    trace_mask: pd.Series | None = None,
    top_n: int = 10,
) -> list[SpellRecord]:
    if daily_df.empty:
        return []
    ordered = daily_df.sort_values("date")
    order = ordered.index
    df = ordered.reset_index(drop=True)
    qual = qualifies_mask.reindex(order).fillna(False).astype(bool).reset_index(drop=True)
    gap = gap_mask.reindex(order).fillna(False).astype(bool).reset_index(drop=True)
    tr = (
        trace_mask.reindex(order).fillna(False).astype(bool).reset_index(drop=True)
        if trace_mask is not None
        else pd.Series(False, index=df.index)
    )

    spells: list[SpellRecord] = []
    start_idx: int | None = None
    prev_date: date | None = None

    def _close(s_idx: int, e_idx: int) -> None:
        length = e_idx - s_idx + 1
        if length < 2:
            return
        borders_gap = False
        if s_idx > 0 and (
            bool(gap.iloc[s_idx - 1])
            or df["date"].iloc[s_idx].date()
            != df["date"].iloc[s_idx - 1].date() + timedelta(days=1)
        ):
            borders_gap = True
        if e_idx < len(df) - 1 and (
            bool(gap.iloc[e_idx + 1])
            or df["date"].iloc[e_idx + 1].date()
            != df["date"].iloc[e_idx].date() + timedelta(days=1)
        ):
            borders_gap = True
        val: float | None = None
        if value_col and value_col in df.columns:
            vals = df[value_col].iloc[s_idx : e_idx + 1].dropna()
            if not vals.empty:
                if agg == "sum":
                    val = float(vals.sum())
                elif agg == "max":
                    val = float(vals.max())
                elif agg == "min":
                    val = float(vals.min())
        spells.append(
            SpellRecord(
                kind=kind,
                start_date=df["date"].iloc[s_idx].date(),
                end_date=df["date"].iloc[e_idx].date(),
                days=length,
                borders_gap=borders_gap,
                summary_value=val,
                trace_days=int(tr.iloc[s_idx : e_idx + 1].sum()),
            )
        )

    for i in range(len(df)):
        cur_date = df["date"].iloc[i].date()
        is_q = bool(qual.iloc[i]) and not bool(gap.iloc[i])
        contiguous = prev_date is not None and cur_date == prev_date + timedelta(days=1)
        if is_q:
            if start_idx is None:
                start_idx = i
            elif not contiguous:
                _close(start_idx, i - 1)
                start_idx = i
        else:
            if start_idx is not None:
                _close(start_idx, i - 1)
                start_idx = None
        prev_date = cur_date
    if start_idx is not None:
        _close(start_idx, len(df) - 1)

    spells.sort(key=lambda sp: (sp.days, sp.end_date), reverse=True)
    return spells[:top_n]


def find_dry_spells(
    daily_df: pd.DataFrame,
    *,
    include_trace_as_dry: bool = True,
    use_modelled_gaps: bool = False,
    top_n: int = 10,
) -> list[SpellRecord]:
    """Find longest consecutive dry spells, excluding 1981-07 to 1981-09."""
    not_rec = _bool_mask(daily_df["is_precip_not_recorded"])
    is_trace = _bool_mask(daily_df["is_trace"])
    rain = daily_df["precip_mm"]
    missing_rain = rain.isna() & ~is_trace
    gap_mask = not_rec | missing_rain
    if not use_modelled_gaps:
        gap_mask = gap_mask | _bool_mask(daily_df["is_repeat"])

    if include_trace_as_dry:
        qualifies = (rain == 0.0) | is_trace
    else:
        qualifies = (rain == 0.0) & ~is_trace

    return _collect_spells(
        daily_df,
        qualifies,
        gap_mask,
        kind="dry",
        trace_mask=is_trace,
        top_n=top_n,
    )


def find_wet_spells(
    daily_df: pd.DataFrame,
    *,
    threshold_mm: float = WET_DAY_THRESHOLD_MM,
    use_modelled_gaps: bool = False,
    top_n: int = 10,
) -> list[SpellRecord]:
    """Find longest consecutive wet spells (>= threshold_mm)."""
    not_rec = _bool_mask(daily_df["is_precip_not_recorded"])
    is_trace = _bool_mask(daily_df["is_trace"])
    missing_rain = daily_df["precip_mm"].isna() & ~is_trace
    gap_mask = not_rec | missing_rain
    if not use_modelled_gaps:
        gap_mask = gap_mask | _bool_mask(daily_df["is_repeat"])
    qualifies = daily_df["precip_mm"] >= threshold_mm

    return _collect_spells(
        daily_df,
        qualifies,
        gap_mask,
        kind="wet",
        value_col="precip_mm",
        agg="sum",
        top_n=top_n,
    )


def find_temperature_spells(
    daily_df: pd.DataFrame,
    *,
    mode: Literal["heatwave", "cold_snap", "frost_run"],
    top_n: int = 10,
    use_gap_fill: bool = False,
    use_modelled_gaps: bool = False,
) -> list[SpellRecord]:
    """Find notable consecutive temperature spells, flagging borders adjacent to gaps."""
    if use_modelled_gaps and mode == "cold_snap":
        valid_max = temp_extreme_valid_mask(daily_df, use_modelled_gaps=True, metric="temp_max_c")
        valid_min = temp_extreme_valid_mask(daily_df, use_modelled_gaps=True, metric="temp_min_c")
        tmax_ok = valid_max & (daily_df["temp_max_c"] <= 2.0)
        tmin_ok = valid_min & (daily_df["temp_min_c"] <= -2.0)
        missing = ((daily_df["temp_max_c"].isna() | ~valid_max) & ~tmin_ok) | (
            (daily_df["temp_min_c"].isna() | ~valid_min) & ~tmax_ok
        )
        qualifies = tmax_ok | tmin_ok
        val_col, agg = "temp_min_c", "min"
    elif mode == "cold_snap":
        valid_t = single_day_valid_temp_mask(daily_df, use_gap_fill=use_gap_fill)
        tmax_ok = daily_df["temp_max_c"] <= 2.0
        tmin_ok = daily_df["temp_min_c"] <= -2.0
        missing = (
            (daily_df["temp_max_c"].isna() & ~tmin_ok)
            | (daily_df["temp_min_c"].isna() & ~tmax_ok)
            | ~valid_t
        )
        qualifies = tmax_ok | tmin_ok
        val_col, agg = "temp_min_c", "min"
    elif mode == "heatwave":
        valid_t = (
            temp_extreme_valid_mask(daily_df, use_modelled_gaps=True, metric="temp_max_c")
            if use_modelled_gaps
            else single_day_valid_temp_mask(daily_df, use_gap_fill=use_gap_fill)
        )
        missing = daily_df["temp_max_c"].isna() | ~valid_t
        qualifies = daily_df["temp_max_c"] >= 25.0
        val_col, agg = "temp_max_c", "max"
    else:
        valid_t = (
            temp_extreme_valid_mask(daily_df, use_modelled_gaps=True, metric="temp_min_c")
            if use_modelled_gaps
            else single_day_valid_temp_mask(daily_df, use_gap_fill=use_gap_fill)
        )
        missing = daily_df["temp_min_c"].isna() | ~valid_t
        qualifies = daily_df["temp_min_c"] <= 0.0
        val_col, agg = "temp_min_c", "min"

    return _collect_spells(
        daily_df,
        qualifies,
        missing,
        kind=mode,
        value_col=val_col,
        agg=agg,
        top_n=top_n,
    )


def find_biggest_storms(
    merged_df: pd.DataFrame,
    *,
    top_n: int = 10,
    use_modelled_gaps: bool = False,
) -> list[dict[str, Any]]:
    """Pair Dad's wettest days with Open-Meteo peak wind gust and min pressure."""
    sub = (
        merged_df[rain_record_valid_mask(merged_df, use_modelled_gaps=use_modelled_gaps)]
        .dropna(subset=["precip_mm"])
        .sort_values(["precip_mm", "date"], ascending=[False, True])
        .head(top_n)
    )
    ranks = _competition_ranks([float(v) for v in sub["precip_mm"]])
    out: list[dict[str, Any]] = []
    for rank, (_, r) in zip(ranks, sub.iterrows()):
        d = r["date"].date()
        gust = (
            float(r["om_wind_gusts_max_kmh"])
            if _is_finite(r.get("om_wind_gusts_max_kmh"))
            else None
        )
        pmin = (
            float(r["om_surface_pressure_min_hpa"])
            if _is_finite(r.get("om_surface_pressure_min_hpa"))
            else None
        )
        out.append(
            {
                "rank": rank,
                "date": d,
                "label": format_uk_date_short(d),
                "precip_mm": float(r["precip_mm"]),
                "gust_kmh": gust,
                "pressure_min_hpa": pmin,
                "om_summary": _safe_str(r.get("om_summary")),
                "is_modelled": bool(
                    use_modelled_gaps and _safe_bool(r.get("is_precip_modelled", False))
                ),
            }
        )
    return out


def match_notes_for_date(target_date: date, notes: list[dict[str, str]]) -> list[dict[str, str]]:
    """Return optional notes matching YYYY-MM-DD, YYYY-MM, or YYYY for a date."""
    iso_d = target_date.isoformat()
    iso_ym = iso_d[:7]
    yr = str(target_date.year)
    return [n for n in notes if n.get("date_or_year", "").strip() in {iso_d, iso_ym, yr}]


def match_notes_for_year(year: int, notes: list[dict[str, str]]) -> list[dict[str, str]]:
    """Return optional notes belonging to a calendar year."""
    yr = str(year)
    return [n for n in notes if n.get("date_or_year", "").strip().startswith(yr)]
