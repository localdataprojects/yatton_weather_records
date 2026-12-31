#!/usr/bin/env python3
# Pure-Python mtime-keyed data loaders for Yatton garden and Open-Meteo datasets.
from __future__ import annotations

import csv
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

UI_START_DATE = "1981-07-01"
DEFAULT_PRECIP_NOT_RECORDED_MONTHS: frozenset[str] = frozenset({"1981-07", "1981-08", "1981-09"})

OPEN_METEO_NUMERIC_COLUMNS: tuple[str, ...] = (
    "temp_max_c",
    "temp_min_c",
    "temp_mean_c",
    "rel_humidity_mean_pct",
    "precip_mm",
    "snowfall_cm",
    "precip_hours",
    "wind_max_kmh",
    "wind_mean_kmh",
    "wind_gusts_max_kmh",
    "wind_gusts_mean_kmh",
    "wind_gusts_min_kmh",
    "wind_dir_dominant_deg",
    "cloud_cover_mean_pct",
    "surface_pressure_mean_hpa",
    "surface_pressure_max_hpa",
    "surface_pressure_min_hpa",
    "daylight_hours",
    "sunshine_hours",
    "weather_code",
)

LOCAL_DAILY_NUMERIC_COLUMNS: tuple[str, ...] = (
    "temp_max_c",
    "temp_min_c",
    "temp_midrange_c",
    "precip_mm",
)

LOCAL_MONTHLY_NUMERIC_COLUMNS: tuple[str, ...] = (
    "expected_days",
    "valid_temp_days",
    "valid_precip_days",
    "missing_temp_days",
    "missing_precip_days",
    "max_consecutive_missing_temp",
    "max_consecutive_missing_precip",
    "sentinel_missing_temp_days",
    "omitted_row_days",
    "blank_precip_days",
    "dry_zero_days",
    "trace_days",
    "light_rain_days_lt_1mm",
    "repeat_days",
    "temp_max_mean_c",
    "temp_min_mean_c",
    "temp_midrange_mean_c",
    "precip_sum_mm",
    "wet_days_ge_1mm",
    "frost_days_le_0c",
    "wet_days_ge_1mm_scaled",
    "frost_days_le_0c_scaled",
)


LOCAL_DAILY_HOMOGENISED_NUMERIC_COLUMNS: tuple[str, ...] = (
    "temp_min_c",
    "temp_max_c",
    "temp_midrange_c",
    "temp_min_homog_c",
    "temp_max_homog_c",
    "temp_midrange_homog_c",
    "homog_adj_tmin_c",
    "homog_adj_tmax_c",
    "homog_weight",
)

HOMOG_REQUIRED_OM_COLUMNS: tuple[str, ...] = (
    "temp_max_c",
    "temp_min_c",
    "cloud_cover_mean_pct",
    "rel_humidity_mean_pct",
    "wind_mean_kmh",
    "wind_dir_dominant_deg",
    "surface_pressure_mean_hpa",
)

_REPO_ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class DataPaths:
    """Repository-root-anchored paths for all datasets consumed by the explorer."""

    local_daily: Path = _REPO_ROOT / "data/local/local_daily.csv"
    local_daily_filled: Path = _REPO_ROOT / "data/local/local_daily_filled.csv"
    local_daily_modelled: Path = _REPO_ROOT / "data/local/local_daily_modelled.csv"
    local_daily_homogenised: Path = _REPO_ROOT / "data/local/local_daily_homogenised.csv"
    local_monthly: Path = _REPO_ROOT / "data/local/local_monthly.csv"
    local_original_entered: Path = _REPO_ROOT / "data/local/local_original_entered.csv"
    local_metadata: Path = _REPO_ROOT / "data/local/local_metadata.json"
    open_meteo: Path = _REPO_ROOT / "data/open_meteo/yatton.csv"
    pipeline_config: Path = _REPO_ROOT / "scripts/pipeline_config.json"
    station_history: Path = _REPO_ROOT / "config/station_history.csv"
    uk_milestones: Path = _REPO_ROOT / "config/uk_weather_milestones.csv"


def file_cache_key(path: Path) -> tuple[str, int, int]:
    """Return a cache key combining resolved path, mtime_ns, and byte size."""
    try:
        stat = path.stat()
        return (str(path.resolve()), int(stat.st_mtime_ns), int(stat.st_size))
    except OSError:
        return (str(path), 0, 0)


def _to_bool_series(series: pd.Series) -> pd.Series:
    return series.astype(str).str.strip().str.lower().isin({"true", "1", "yes", "t"})


def _resolve_precip_not_recorded_months(
    precip_not_recorded_months: set[str] | frozenset[str] | None,
) -> frozenset[str]:
    if precip_not_recorded_months is None:
        return DEFAULT_PRECIP_NOT_RECORDED_MONTHS
    return frozenset(precip_not_recorded_months)


def load_metadata(path: Path) -> dict[str, Any]:
    """Load local_metadata.json, returning an empty dict if missing."""
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def precip_not_recorded_from_metadata(metadata: dict[str, Any]) -> frozenset[str]:
    """Extract precip_not_recorded_months from metadata with safe defaults."""
    rules = metadata.get("completeness_rules") or {}
    months = rules.get("precip_not_recorded_months")
    if isinstance(months, list) and months:
        return frozenset(str(m).strip() for m in months if str(m).strip())
    return DEFAULT_PRECIP_NOT_RECORDED_MONTHS


def load_local_daily(
    path: Path,
    precip_not_recorded_months: set[str] | frozenset[str] | None = None,
) -> pd.DataFrame:
    """Load observed-only local_daily.csv and mask placeholder rainfall months."""
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    df["date"] = pd.to_datetime(df["date"], format="%Y-%m-%d", errors="coerce")
    df = df.dropna(subset=["date"]).sort_values("date").reset_index(drop=True)

    for col in LOCAL_DAILY_NUMERIC_COLUMNS:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
        else:
            df[col] = np.nan

    for bool_col in ("is_trace", "is_repeat"):
        if bool_col in df.columns:
            df[bool_col] = _to_bool_series(df[bool_col])
        else:
            df[bool_col] = False

    for text_col in ("qc_flag", "qc_note", "parse_status", "method_era", "raw_comment"):
        if text_col not in df.columns:
            df[text_col] = ""

    df["year"] = df["date"].dt.year.astype(int)
    df["month"] = df["date"].dt.month.astype(int)
    df["day"] = df["date"].dt.day.astype(int)
    df["year_month"] = df["date"].dt.strftime("%Y-%m")

    not_rec = _resolve_precip_not_recorded_months(precip_not_recorded_months)
    df["is_precip_not_recorded"] = df["year_month"].isin(not_rec)
    df.loc[df["is_precip_not_recorded"], "precip_mm"] = np.nan
    return df


def load_local_daily_filled(
    path: Path,
    precip_not_recorded_months: set[str] | frozenset[str] | None = None,
) -> pd.DataFrame:
    """Load bias-adjusted gap-filled local_daily_filled.csv with imputation flags."""
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    df["date"] = pd.to_datetime(df["date"], format="%Y-%m-%d", errors="coerce")
    df = df.dropna(subset=["date"]).sort_values("date").reset_index(drop=True)

    for col in LOCAL_DAILY_NUMERIC_COLUMNS:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
        else:
            df[col] = np.nan

    for bool_col in ("is_trace", "is_repeat", "is_imputed"):
        if bool_col in df.columns:
            df[bool_col] = _to_bool_series(df[bool_col])
        else:
            df[bool_col] = False

    for text_col in ("fill_method", "source_layer", "qc_flag", "method_era"):
        if text_col not in df.columns:
            df[text_col] = ""

    df["year"] = df["date"].dt.year.astype(int)
    df["month"] = df["date"].dt.month.astype(int)
    df["day"] = df["date"].dt.day.astype(int)
    df["year_month"] = df["date"].dt.strftime("%Y-%m")

    not_rec = _resolve_precip_not_recorded_months(precip_not_recorded_months)
    df["is_precip_not_recorded"] = df["year_month"].isin(not_rec)
    df.loc[df["is_precip_not_recorded"], "precip_mm"] = np.nan
    return df


def load_local_daily_modelled(
    path: Path,
    precip_not_recorded_months: set[str] | frozenset[str] | None = None,
) -> pd.DataFrame:
    """Load away-span modelled local_daily_modelled.csv with provenance flags."""
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    df["date"] = pd.to_datetime(df["date"], format="%Y-%m-%d", errors="coerce")
    df = df.dropna(subset=["date"]).sort_values("date").reset_index(drop=True)

    for col in (
        *LOCAL_DAILY_NUMERIC_COLUMNS,
        "away_span_days",
        "away_span_local_precip_total_mm",
        "away_span_om_precip_total_mm",
    ):
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
        else:
            df[col] = np.nan

    for bool_col in (
        "is_trace",
        "is_repeat",
        "is_modelled",
        "is_temp_modelled",
        "is_tmax_modelled",
        "is_tmin_modelled",
        "is_precip_modelled",
    ):
        if bool_col in df.columns:
            df[bool_col] = _to_bool_series(df[bool_col])
        else:
            df[bool_col] = False

    for text_col in (
        "tmax_model_method",
        "tmin_model_method",
        "precip_model_method",
        "away_span_start",
        "away_span_end",
        "source_layer",
        "qc_flag",
        "method_era",
    ):
        if text_col not in df.columns:
            df[text_col] = ""

    df["year"] = df["date"].dt.year.astype(int)
    df["month"] = df["date"].dt.month.astype(int)
    df["day"] = df["date"].dt.day.astype(int)
    df["year_month"] = df["date"].dt.strftime("%Y-%m")

    not_rec = _resolve_precip_not_recorded_months(precip_not_recorded_months)
    df["is_precip_not_recorded"] = df["year_month"].isin(not_rec)
    df.loc[df["is_precip_not_recorded"], "precip_mm"] = np.nan
    return df


def load_local_daily_homogenised(path: Path) -> pd.DataFrame:
    """Load standalone homogenised companion CSV read-only with typed columns."""
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    df["date"] = pd.to_datetime(df["date"], format="%Y-%m-%d", errors="coerce")
    df = df.dropna(subset=["date"]).sort_values("date").reset_index(drop=True)

    for col in LOCAL_DAILY_HOMOGENISED_NUMERIC_COLUMNS:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
        else:
            df[col] = np.nan

    df["homog_applied"] = (
        _to_bool_series(df["homog_applied"]) if "homog_applied" in df.columns else False
    )
    for text_col in ("homog_model", "homog_anchor", "homog_era", "homog_note"):
        if text_col not in df.columns:
            df[text_col] = ""
    return df


def load_homogenisation_params(path: Path) -> dict[str, Any] | None:
    """Load locked homogenisation_2004_shift parameters from pipeline_config.json."""
    if not path.is_file():
        return None
    try:
        cfg = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    params = cfg.get("homogenisation_2004_shift")
    if not isinstance(params, dict):
        return None
    required = (
        "breakpoint_date",
        "apply_start_date",
        "anchor_direction",
        "coefficients",
        "covariate_standardisation",
    )
    return params if all(k in params for k in required) else None


def _compute_homog_deltas(
    dates: pd.Series,
    om_df: pd.DataFrame,
    params: dict[str, Any],
) -> pd.Series:
    """Predict daily Delta_t offsets from locked homogenisation parameters and Open-Meteo."""
    if dates.empty or om_df.empty:
        return pd.Series(np.nan, index=dates.index, dtype=float)
    import homogenise_station as hs

    req_cols = [c for c in HOMOG_REQUIRED_OM_COLUMNS if c in om_df.columns]
    if len(req_cols) < len(HOMOG_REQUIRED_OM_COLUMNS):
        return pd.Series(np.nan, index=dates.index, dtype=float)

    om_sub = om_df[["date", *HOMOG_REQUIRED_OM_COLUMNS]].copy()
    om_sub["date"] = pd.to_datetime(om_sub["date"], errors="coerce")
    om_sub = om_sub.dropna(subset=["date"]).drop_duplicates(subset=["date"], keep="last")
    om_sub = om_sub.rename(
        columns={
            "temp_max_c": "temp_max_c_om",
            "temp_min_c": "temp_min_c_om",
        }
    )
    req_frame = pd.DataFrame({"_idx": dates.index, "date": pd.to_datetime(dates, errors="coerce")})
    joined = req_frame.merge(om_sub, on="date", how="left", validate="many_to_one")
    cov_cols = [
        "temp_max_c_om",
        "temp_min_c_om",
        "cloud_cover_mean_pct",
        "rel_humidity_mean_pct",
        "wind_mean_kmh",
        "wind_dir_dominant_deg",
        "surface_pressure_mean_hpa",
    ]
    valid = joined[cov_cols].notna().all(axis=1)
    out = pd.Series(np.nan, index=dates.index, dtype=float)
    if not valid.any():
        return out
    sub = joined.loc[valid].copy()
    sub["date"] = sub["date"].dt.strftime("%Y-%m-%d")
    deltas = hs.predict_delta_from_params(params, sub)
    out.loc[joined.loc[valid, "_idx"].to_numpy()] = deltas
    return out


def build_homogenised_daily_overlay(
    daily_df: pd.DataFrame,
    homog_df: pd.DataFrame | None,
    *,
    om_df: pd.DataFrame | None = None,
    homog_params: dict[str, Any] | None = None,
    use_modelled_gaps: bool = False,
) -> pd.DataFrame:
    """Return a copy of daily_df with homogenised minimum and midrange temperatures for charts.

    Never mutates ``daily_df``. When ``use_modelled_gaps`` is True and both ``om_df`` and
    ``homog_params`` are supplied, pre-2005 placed away-span minimum peaks are adjusted on
    the fly using that placed day's locked model offset (read-only in memory).
    """
    if daily_df.empty or homog_df is None or homog_df.empty:
        return daily_df.copy()

    out = daily_df.copy()
    h_sub = homog_df[
        [
            c
            for c in (
                "date",
                "temp_min_homog_c",
                "temp_midrange_homog_c",
                "homog_applied",
                "homog_era",
                "homog_note",
            )
            if c in homog_df.columns
        ]
    ].copy()
    h_sub["date"] = pd.to_datetime(h_sub["date"], errors="coerce")
    h_sub = h_sub.dropna(subset=["date"]).drop_duplicates(subset=["date"], keep="last")
    out = out.merge(h_sub, on="date", how="left", validate="many_to_one")

    is_tmin_mod = (
        _to_bool_series(out["is_tmin_modelled"])
        if ("is_tmin_modelled" in out.columns and use_modelled_gaps)
        else pd.Series(False, index=out.index)
    )
    if "temp_min_homog_c" in out.columns:
        has_h = out["temp_min_homog_c"].notna()
        # Preserve placed away-span minimums from modelled mode rather than pre-model values.
        use_h = has_h & (~is_tmin_mod)
        out["temp_min_c"] = out["temp_min_homog_c"].where(use_h, out["temp_min_c"])

    if use_modelled_gaps and is_tmin_mod.any() and om_df is not None and homog_params is not None:
        anchor = str(homog_params.get("anchor_direction", "post_break"))
        apply_start = pd.Timestamp(str(homog_params["apply_start_date"]))
        t0 = pd.Timestamp(str(homog_params["breakpoint_date"]))
        raw_tmin = pd.to_numeric(out["temp_min_c"], errors="coerce")
        if anchor == "post_break":
            target = (
                is_tmin_mod
                & raw_tmin.notna()
                & (out["date"] >= apply_start)
                & (out["date"] < t0)
            )
            sign = 1.0
        else:
            target = is_tmin_mod & raw_tmin.notna() & (out["date"] >= t0)
            sign = -1.0
        if target.any():
            deltas = _compute_homog_deltas(out.loc[target, "date"], om_df, homog_params)
            valid_d = deltas.notna()
            if valid_d.any():
                idx = deltas.index[valid_d]
                out.loc[idx, "temp_min_c"] = np.round(
                    raw_tmin.loc[idx].to_numpy(dtype=float)
                    + sign * deltas.loc[idx].to_numpy(dtype=float),
                    2,
                )
                if "homog_applied" in out.columns:
                    out.loc[idx, "homog_applied"] = True
                if "homog_note" in out.columns:
                    out.loc[idx, "homog_note"] = "away_span_peak_adjusted_on_the_fly"

    if "temp_midrange_homog_c" in out.columns:
        is_temp_mod = (
            _to_bool_series(out["is_temp_modelled"])
            if ("is_temp_modelled" in out.columns and use_modelled_gaps)
            else pd.Series(False, index=out.index)
        )
        has_hm = out["temp_midrange_homog_c"].notna() & (~is_temp_mod)
        if "temp_midrange_c" in out.columns:
            out["temp_midrange_c"] = out["temp_midrange_homog_c"].where(
                has_hm, out["temp_midrange_c"]
            )
            if "temp_max_c" in out.columns and "temp_min_c" in out.columns:
                recompute_mid = (~has_hm) & out["temp_max_c"].notna() & out["temp_min_c"].notna()
                if recompute_mid.any():
                    out.loc[recompute_mid, "temp_midrange_c"] = np.round(
                        (
                            pd.to_numeric(out.loc[recompute_mid, "temp_max_c"], errors="coerce")
                            + pd.to_numeric(out.loc[recompute_mid, "temp_min_c"], errors="coerce")
                        )
                        / 2.0,
                        2,
                    )

    drop_cols = [c for c in ("temp_min_homog_c", "temp_midrange_homog_c") if c in out.columns]
    if drop_cols:
        out = out.drop(columns=drop_cols)
    return out


def build_homogenised_monthly(
    homog_daily_df: pd.DataFrame,
    monthly_df: pd.DataFrame,
) -> pd.DataFrame:
    """Return a copy of monthly_df with Tmin, midrange, and frost days from homogenised daily data.

    Preserves all existing completeness gates and rainfall metrics untouched.
    """
    if homog_daily_df.empty or monthly_df.empty:
        return monthly_df.copy()

    import record_context as rc

    out = monthly_df.copy()
    valid_mask = rc.single_day_valid_temp_mask(homog_daily_df, use_gap_fill=False)
    valid = homog_daily_df.loc[valid_mask].copy()
    if "temp_max_c" in valid.columns and "temp_min_c" in valid.columns:
        valid = valid.loc[valid["temp_max_c"].notna() & valid["temp_min_c"].notna()].copy()
    if valid.empty:
        return out

    grp = valid.groupby("year_month", as_index=False).agg(
        _h_tmin=("temp_min_c", "mean"),
        _h_tmid=("temp_midrange_c", "mean"),
        _h_valid_n=("temp_min_c", lambda s: int(s.notna().sum())),
        _h_frost=(
            "temp_min_c",
            lambda s: int((s.dropna() <= 0.0).sum()) if s.notna().any() else np.nan,
        ),
    )
    merged = out.merge(grp, on="year_month", how="left", validate="many_to_one")
    gate_ok = (
        _to_bool_series(merged["passes_temp_gate"])
        if "passes_temp_gate" in merged.columns
        else pd.Series(True, index=merged.index)
    )
    has_g = gate_ok & (
        merged["_h_tmin"].notna() | merged["_h_tmid"].notna() | merged["_h_frost"].notna()
    )
    if "temp_min_mean_c" in merged.columns:
        merged["temp_min_mean_c"] = np.round(merged["_h_tmin"], 2).where(
            gate_ok & merged["_h_tmin"].notna(), merged["temp_min_mean_c"]
        )
    if "temp_midrange_mean_c" in merged.columns:
        merged["temp_midrange_mean_c"] = np.round(merged["_h_tmid"], 2).where(
            gate_ok & merged["_h_tmid"].notna(), merged["temp_midrange_mean_c"]
        )
    if "frost_days_le_0c" in merged.columns:
        merged["frost_days_le_0c"] = merged["_h_frost"].where(
            has_g & merged["_h_frost"].notna(), merged["frost_days_le_0c"]
        )
    if "frost_days_le_0c_scaled" in merged.columns and "expected_days" in merged.columns:
        valid_n = pd.to_numeric(merged["_h_valid_n"], errors="coerce")
        exp_days = pd.to_numeric(merged["expected_days"], errors="coerce")
        can_scale = has_g & merged["_h_frost"].notna() & (valid_n > 0) & exp_days.notna()
        scaled_vals = np.round(merged["_h_frost"] * (exp_days / valid_n.where(valid_n > 0)), 2)
        merged["frost_days_le_0c_scaled"] = scaled_vals.where(
            can_scale, merged["frost_days_le_0c_scaled"]
        )
    return merged.drop(columns=["_h_tmin", "_h_tmid", "_h_valid_n", "_h_frost"])


def load_local_monthly(path: Path) -> pd.DataFrame:
    """Load pre-computed local_monthly.csv with typed completeness gates."""
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    ym_dt = pd.to_datetime(df["year_month"].str.strip(), format="%Y-%m", errors="coerce")
    df = df.loc[ym_dt.notna()].copy()
    ym_valid = ym_dt.loc[ym_dt.notna()]
    df["year_month"] = ym_valid.dt.strftime("%Y-%m")
    df["year"] = ym_valid.dt.year.astype(int)
    df["month"] = ym_valid.dt.month.astype(int)

    for col in LOCAL_MONTHLY_NUMERIC_COLUMNS:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
        else:
            df[col] = np.nan

    for bool_col in ("passes_temp_gate", "passes_precip_gate"):
        if bool_col in df.columns:
            df[bool_col] = _to_bool_series(df[bool_col])
        else:
            df[bool_col] = False

    df = df.sort_values("year_month").reset_index(drop=True)
    return df


def load_original_entered(path: Path) -> dict[str, dict[str, str]]:
    """Load verbatim entered F / in readings keyed by ISO date string."""
    if not path.is_file():
        return {}
    lookup: dict[str, dict[str, str]] = {}
    with path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            d = (row.get("date") or "").strip()
            if d:
                lookup[d] = {k.strip(): (v or "").strip() for k, v in row.items() if k}
    return lookup


def load_open_meteo(
    path: Path,
    start_date: str = UI_START_DATE,
    end_date: str | None = None,
) -> pd.DataFrame:
    """Load Open-Meteo Yatton daily CSV, sliced to start_date..end_date in memory."""
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    df["date"] = pd.to_datetime(df["date"], format="%Y-%m-%d", errors="coerce")
    df = df.dropna(subset=["date"]).sort_values("date")

    if start_date:
        df = df[df["date"] >= pd.Timestamp(start_date)]
    if end_date:
        df = df[df["date"] <= pd.Timestamp(end_date)]

    for col in OPEN_METEO_NUMERIC_COLUMNS:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
        else:
            df[col] = np.nan

    for text_col in ("summary", "sunrise", "sunset"):
        if text_col not in df.columns:
            df[text_col] = ""

    df["year"] = df["date"].dt.year.astype(int)
    df["month"] = df["date"].dt.month.astype(int)
    df["day"] = df["date"].dt.day.astype(int)
    df["year_month"] = df["date"].dt.strftime("%Y-%m")
    return df.reset_index(drop=True)


def load_optional_notes(path: Path) -> list[dict[str, str]]:
    """Load optional station_history.csv or uk_weather_milestones.csv; empty list if absent."""
    if not path.is_file():
        return []
    notes: list[dict[str, str]] = []
    with path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            cleaned = {k.strip(): (v or "").strip() for k, v in row.items() if k}
            if cleaned.get("date_or_year") or cleaned.get("title"):
                notes.append(cleaned)
    return notes


def build_merged_daily(
    garden_df: pd.DataFrame,
    filled_df: pd.DataFrame | None,
    om_df: pd.DataFrame | None,
    *,
    use_gap_fill: bool = False,
    modelled_df: pd.DataFrame | None = None,
    use_modelled_gaps: bool = False,
) -> pd.DataFrame:
    """Combine active garden layer (observed, modelled away-spans, or filled) with Open-Meteo."""
    base_cols = [
        "date",
        "year",
        "month",
        "day",
        "year_month",
        "temp_max_c",
        "temp_min_c",
        "temp_midrange_c",
        "precip_mm",
        "is_trace",
        "is_repeat",
        "is_precip_not_recorded",
        "qc_flag",
        "qc_note",
        "parse_status",
        "method_era",
        "raw_comment",
    ]
    present_cols = [c for c in base_cols if c in garden_df.columns]
    merged = garden_df[present_cols].copy()

    if use_modelled_gaps and modelled_df is not None and not modelled_df.empty:
        mod_cols = [
            "date",
            "temp_max_c",
            "temp_min_c",
            "temp_midrange_c",
            "precip_mm",
            "is_trace",
            "is_modelled",
            "is_temp_modelled",
            "is_tmax_modelled",
            "is_tmin_modelled",
            "is_precip_modelled",
            "tmax_model_method",
            "tmin_model_method",
            "precip_model_method",
            "away_span_start",
            "away_span_end",
            "away_span_days",
            "away_span_local_precip_total_mm",
            "away_span_om_precip_total_mm",
            "source_layer",
        ]
        mod_sub = (
            modelled_df[[c for c in mod_cols if c in modelled_df.columns]]
            .drop_duplicates(subset=["date"], keep="last")
            .rename(
                columns={
                    "temp_max_c": "_m_temp_max_c",
                    "temp_min_c": "_m_temp_min_c",
                    "temp_midrange_c": "_m_temp_midrange_c",
                    "precip_mm": "_m_precip_mm",
                    "is_trace": "_m_is_trace",
                }
            )
        )
        mod_sub["_has_mod_row"] = True
        merged = merged.merge(mod_sub, on="date", how="left", validate="many_to_one")
        has_mod = merged["_has_mod_row"].eq(True)
        # Overwrite modelled rows unconditionally so non-peak away days remain blank.
        for col in ("temp_max_c", "temp_min_c", "temp_midrange_c", "precip_mm"):
            mcol = f"_m_{col}"
            if mcol in merged.columns:
                if col in merged.columns:
                    merged[col] = merged[mcol].where(has_mod, merged[col])
                else:
                    merged[col] = merged[mcol]
                merged = merged.drop(columns=[mcol])
        if "_m_is_trace" in merged.columns:
            if "is_trace" in merged.columns:
                merged["is_trace"] = (
                    merged["_m_is_trace"].eq(True).where(has_mod, merged["is_trace"])
                )
            else:
                merged["is_trace"] = merged["_m_is_trace"].eq(True)
            merged = merged.drop(columns=["_m_is_trace"])
        merged = merged.drop(columns=["_has_mod_row"])

        for bool_col in (
            "is_modelled",
            "is_temp_modelled",
            "is_tmax_modelled",
            "is_tmin_modelled",
            "is_precip_modelled",
        ):
            merged[bool_col] = (
                merged[bool_col].eq(True) if bool_col in merged.columns else False
            )
        for text_col in ("tmax_model_method", "tmin_model_method", "precip_model_method"):
            merged[text_col] = (
                merged[text_col].fillna("none") if text_col in merged.columns else "none"
            )
        for text_col in ("away_span_start", "away_span_end"):
            merged[text_col] = (
                merged[text_col].fillna("") if text_col in merged.columns else ""
            )
        for num_col in (
            "away_span_days",
            "away_span_local_precip_total_mm",
            "away_span_om_precip_total_mm",
        ):
            if num_col not in merged.columns:
                merged[num_col] = np.nan
        merged["source_layer"] = (
            merged["source_layer"].fillna("layer1_observed")
            if "source_layer" in merged.columns
            else "layer1_observed"
        )
        merged["is_imputed"] = False
        merged["fill_method"] = "none"
    elif use_gap_fill and filled_df is not None and not filled_df.empty:
        fill_cols = [
            "date",
            "temp_max_c",
            "temp_min_c",
            "temp_midrange_c",
            "precip_mm",
            "is_imputed",
            "fill_method",
            "source_layer",
        ]
        fill_sub = (
            filled_df[[c for c in fill_cols if c in filled_df.columns]]
            .drop_duplicates(subset=["date"], keep="last")
            .rename(
                columns={
                    "temp_max_c": "_f_temp_max_c",
                    "temp_min_c": "_f_temp_min_c",
                    "temp_midrange_c": "_f_temp_midrange_c",
                    "precip_mm": "_f_precip_mm",
                }
            )
        )
        merged = merged.merge(fill_sub, on="date", how="left", validate="many_to_one")
        for col in ("temp_max_c", "temp_min_c", "temp_midrange_c", "precip_mm"):
            fcol = f"_f_{col}"
            if fcol in merged.columns:
                if col in merged.columns:
                    merged[col] = merged[fcol].where(merged[fcol].notna(), merged[col])
                else:
                    merged[col] = merged[fcol]
                merged = merged.drop(columns=[fcol])
        merged["is_imputed"] = (
            merged["is_imputed"].eq(True) if "is_imputed" in merged.columns else False
        )
        merged["fill_method"] = (
            merged["fill_method"].fillna("none") if "fill_method" in merged.columns else "none"
        )
        merged["source_layer"] = (
            merged["source_layer"].fillna("layer1_observed")
            if "source_layer" in merged.columns
            else "layer1_observed"
        )
        for bool_col in (
            "is_modelled",
            "is_temp_modelled",
            "is_tmax_modelled",
            "is_tmin_modelled",
            "is_precip_modelled",
        ):
            merged[bool_col] = False
        for text_col in ("tmax_model_method", "tmin_model_method", "precip_model_method"):
            merged[text_col] = "none"
        merged["away_span_start"] = ""
        merged["away_span_end"] = ""
        merged["away_span_days"] = np.nan
        merged["away_span_local_precip_total_mm"] = np.nan
        merged["away_span_om_precip_total_mm"] = np.nan
    else:
        merged["is_imputed"] = False
        merged["fill_method"] = "none"
        merged["source_layer"] = "layer1_observed"
        for bool_col in (
            "is_modelled",
            "is_temp_modelled",
            "is_tmax_modelled",
            "is_tmin_modelled",
            "is_precip_modelled",
        ):
            merged[bool_col] = False
        for text_col in ("tmax_model_method", "tmin_model_method", "precip_model_method"):
            merged[text_col] = "none"
        merged["away_span_start"] = ""
        merged["away_span_end"] = ""
        merged["away_span_days"] = np.nan
        merged["away_span_local_precip_total_mm"] = np.nan
        merged["away_span_om_precip_total_mm"] = np.nan

    if om_df is not None and not om_df.empty:
        om_value_cols = [
            c
            for c in (*OPEN_METEO_NUMERIC_COLUMNS, "summary", "sunrise", "sunset")
            if c in om_df.columns
        ]
        om_sub = (
            om_df[["date"] + om_value_cols]
            .drop_duplicates(subset=["date"], keep="last")
            .rename(columns={c: f"om_{c}" for c in om_value_cols})
        )
        merged = merged.merge(om_sub, on="date", how="left", validate="many_to_one")

    return merged.sort_values("date").reset_index(drop=True)
