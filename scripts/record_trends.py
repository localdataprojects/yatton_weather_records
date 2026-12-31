#!/usr/bin/env python3
# Pure-Python record-breaking weather index calculator for local and Open-Meteo archives.
from __future__ import annotations

import calendar
import math
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd
import record_context as rc
import station_store as ss

CATEGORIES: tuple[str, ...] = ("warm", "cold", "wet", "dry")
CATEGORY_LABELS: dict[str, str] = {
    "warm": "Warm",
    "cold": "Cold",
    "wet": "Wet",
    "dry": "Dry",
}
OPEN_METEO_MIN_YEAR = 1981
OPEN_METEO_MAX_YEAR = 2026
ROLLING_WINDOW_YEARS = 10
STRICT_TIE_TOL = 1e-9


@dataclass(frozen=True)
class RecordSlotDef:
    """Definition of a single record-breaking slot tracked within a calendar block."""

    key: str
    category: str
    direction: str  # "max" (strict >) or "min" (strict <)
    label: str


RECORD_SLOT_DEFS: tuple[RecordSlotDef, ...] = (
    # Warm (4 slots per qualifying block)
    RecordSlotDef("warm_day_max", "warm", "max", "Highest single-day max temperature"),
    RecordSlotDef("warm_day_min", "warm", "max", "Highest single-day min temperature"),
    RecordSlotDef("warm_block_max_mean", "warm", "max", "Warmest block mean daily max"),
    RecordSlotDef("warm_block_mid_mean", "warm", "max", "Warmest block mean midrange"),
    # Cold (4 slots per qualifying block)
    RecordSlotDef("cold_day_min", "cold", "min", "Lowest single-day min temperature"),
    RecordSlotDef("cold_day_max", "cold", "min", "Lowest single-day max temperature"),
    RecordSlotDef("cold_block_min_mean", "cold", "min", "Coldest block mean daily min"),
    RecordSlotDef("cold_block_mid_mean", "cold", "min", "Coldest block mean midrange"),
    # Wet (2 slots per qualifying block)
    RecordSlotDef("wet_block_total", "wet", "max", "Highest block rainfall total"),
    RecordSlotDef("wet_day_max", "wet", "max", "Wettest single day"),
    # Dry (1 slot per qualifying block)
    RecordSlotDef("dry_block_total", "dry", "min", "Lowest block rainfall total"),
)


@dataclass(frozen=True)
class RecordTrendsResult:
    """Structured output of annual, rolling 10-year, and decade record-breaking metrics."""

    source: str
    annual: pd.DataFrame
    rolling: pd.DataFrame
    decades: pd.DataFrame
    slot_summary: dict[str, int]


def _bool_mask(series: pd.Series) -> pd.Series:
    return series.astype(str).str.strip().str.lower().isin({"true", "1", "yes", "t"})


def _safe_year_month_set(months: set[str] | frozenset[str] | None) -> frozenset[str]:
    if months is None:
        return ss.DEFAULT_PRECIP_NOT_RECORDED_MONTHS
    return frozenset(str(m).strip() for m in months if str(m).strip())


def _single_day_valid_rain_mask(
    df: pd.DataFrame,
    not_rec_months: frozenset[str],
) -> pd.Series:
    """Mask single-day QC-passed rainfall observations (no multi-day/holiday accumulations)."""
    if df.empty:
        return pd.Series(dtype=bool)
    mask = pd.Series(True, index=df.index)
    if "is_precip_not_recorded" in df.columns:
        mask &= ~_bool_mask(df["is_precip_not_recorded"])
    if "year_month" in df.columns:
        mask &= ~df["year_month"].astype(str).isin(not_rec_months)
    if "is_repeat" in df.columns:
        mask &= ~_bool_mask(df["is_repeat"])
    if "qc_flag" in df.columns:
        mask &= ~df["qc_flag"].astype(str).str.contains("accumulated_precip_suspect", na=False)
    if "is_imputed" in df.columns:
        mask &= ~_bool_mask(df["is_imputed"])
    if "is_precip_modelled" in df.columns:
        mask &= ~_bool_mask(df["is_precip_modelled"])
    return mask


def _ensure_observed_only_df(df: pd.DataFrame) -> pd.DataFrame:
    """Defensively null out imputed/modelled values while retaining calendar rows."""
    if df.empty:
        return df.copy()
    out = df.copy()
    for col in ("temp_max_c", "temp_min_c", "temp_midrange_c", "precip_mm"):
        if col in out.columns:
            out[col] = pd.to_numeric(out[col], errors="coerce")
    if "is_imputed" in out.columns:
        imp_mask = _bool_mask(out["is_imputed"])
        for col in ("temp_max_c", "temp_min_c", "temp_midrange_c", "precip_mm"):
            if col in out.columns:
                out.loc[imp_mask, col] = np.nan
    has_granular_mod = any(
        c in out.columns
        for c in ("is_tmax_modelled", "is_tmin_modelled", "is_temp_modelled", "is_precip_modelled")
    )
    if "is_tmax_modelled" in out.columns and "temp_max_c" in out.columns:
        tmax_mod = _bool_mask(out["is_tmax_modelled"])
        out.loc[tmax_mod, "temp_max_c"] = np.nan
        if "temp_midrange_c" in out.columns:
            out.loc[tmax_mod, "temp_midrange_c"] = np.nan
    if "is_tmin_modelled" in out.columns and "temp_min_c" in out.columns:
        tmin_mod = _bool_mask(out["is_tmin_modelled"])
        out.loc[tmin_mod, "temp_min_c"] = np.nan
        if "temp_midrange_c" in out.columns:
            out.loc[tmin_mod, "temp_midrange_c"] = np.nan
    if "is_temp_modelled" in out.columns:
        t_mod = _bool_mask(out["is_temp_modelled"])
        for col in ("temp_max_c", "temp_min_c", "temp_midrange_c"):
            if col in out.columns:
                out.loc[t_mod, col] = np.nan
    if "is_precip_modelled" in out.columns and "precip_mm" in out.columns:
        out.loc[_bool_mask(out["is_precip_modelled"]), "precip_mm"] = np.nan
    if not has_granular_mod and "is_modelled" in out.columns:
        mod_mask = _bool_mask(out["is_modelled"])
        for col in ("temp_max_c", "temp_min_c", "temp_midrange_c", "precip_mm"):
            if col in out.columns:
                out.loc[mod_mask, col] = np.nan
    if "date" in out.columns:
        out["date"] = pd.to_datetime(out["date"], errors="coerce")
        out = out.dropna(subset=["date"])
        if "year" not in out.columns:
            out["year"] = out["date"].dt.year.astype(int)
        if "month" not in out.columns:
            out["month"] = out["date"].dt.month.astype(int)
        if "year_month" not in out.columns:
            out["year_month"] = out["date"].dt.strftime("%Y-%m")
    if "temp_max_c" in out.columns and "temp_min_c" in out.columns:
        computed_mid = (out["temp_max_c"] + out["temp_min_c"]) / 2.0
        if "temp_midrange_c" not in out.columns:
            out["temp_midrange_c"] = computed_mid
        else:
            out["temp_midrange_c"] = out["temp_midrange_c"].where(
                out["temp_midrange_c"].notna(), computed_mid
            )
    return out.sort_values("date").reset_index(drop=True) if "date" in out.columns else out


def _empty_result(source: str) -> RecordTrendsResult:
    ann_cols = ["year"]
    roll_cols = ["year"]
    dec_cols = ["decade_start", "decade"]
    for cat in CATEGORIES:
        ann_cols.extend(
            [
                f"{cat}_raw_records",
                f"{cat}_active_slots",
                f"{cat}_compensated_score",
                f"{cat}_index",
            ]
        )
        roll_cols.extend(
            [
                f"{cat}_raw_records",
                f"{cat}_active_slots",
                f"{cat}_compensated_score",
                f"{cat}_rolling_index",
            ]
        )
        dec_cols.extend(
            [
                f"{cat}_raw_records",
                f"{cat}_active_slots",
                f"{cat}_compensated_score",
                f"{cat}_index",
            ]
        )
    return RecordTrendsResult(
        source=source,
        annual=pd.DataFrame(columns=ann_cols),
        rolling=pd.DataFrame(columns=roll_cols),
        decades=pd.DataFrame(columns=dec_cols),
        slot_summary={"total_slots": 0, "active_slot_years": 0},
    )


def score_record_slots(
    slot_values: pd.DataFrame,
    slot_meta: list[tuple[str, str, str]],
    *,
    rolling_window: int = ROLLING_WINDOW_YEARS,
    source: str = "synthetic",
    tie_tol: float = STRICT_TIE_TOL,
) -> RecordTrendsResult:
    """Compute exact stationary-climate-compensated record counts and indices.

    Parameters
    ----------
    slot_values:
        DataFrame indexed by integer calendar year (need not be contiguous) with one
        column per slot name. Missing/non-qualifying entries must be ``NaN``.
    slot_meta:
        Iterable of ``(slot_col_name, category, direction)`` where ``category`` is in
        ``{"warm", "cold", "wet", "dry"}`` and ``direction`` is ``"max"`` or ``"min"``.
    rolling_window:
        Consecutive-year trailing window length for slot-weighted pooling (default 10).
    """
    if slot_values.empty or not slot_meta:
        return _empty_result(source)

    years_present = sorted({int(y) for y in slot_values.index if pd.notna(y)})
    if not years_present:
        return _empty_result(source)

    min_year, max_year = years_present[0], years_present[-1]
    all_years = list(range(min_year, max_year + 1))
    year_to_idx = {y: i for i, y in enumerate(all_years)}
    n_years = len(all_years)

    raw_counts = {cat: np.zeros(n_years, dtype=int) for cat in CATEGORIES}
    active_slots = {cat: np.zeros(n_years, dtype=int) for cat in CATEGORIES}
    comp_scores = {cat: np.zeros(n_years, dtype=float) for cat in CATEGORIES}

    aligned = slot_values.loc[slot_values.index.notna()].copy()
    aligned.index = [int(y) for y in aligned.index]
    if aligned.index.has_duplicates:
        raise ValueError("slot_values index must contain unique calendar years.")
    aligned = aligned.sort_index()

    valid_slot_count = 0
    for col, cat, direction in slot_meta:
        if col not in aligned.columns:
            continue
        if cat not in CATEGORIES:
            raise ValueError(f"Unknown category: {cat!r}")
        if direction not in {"max", "min"}:
            raise ValueError(f"Unknown direction: {direction!r}")
        valid_slot_count += 1

        n_seen = 0
        best: float | None = None
        series = pd.to_numeric(aligned[col], errors="coerce")
        for yr in years_present:
            val = float(series.loc[yr])
            if not math.isfinite(val):
                continue
            n_seen += 1
            if n_seen == 1:
                best = val
                continue
            assert best is not None
            idx = year_to_idx[yr]
            active_slots[cat][idx] += 1
            is_new = (val > best + tie_tol) if direction == "max" else (val < best - tie_tol)
            if is_new:
                best = val
                raw_counts[cat][idx] += 1
                comp_scores[cat][idx] += float(n_seen)

    # Annual table
    ann_data: dict[str, Any] = {"year": all_years}
    for cat in CATEGORIES:
        rc_arr = raw_counts[cat]
        as_arr = active_slots[cat]
        cs_arr = comp_scores[cat]
        idx_arr = np.where(as_arr > 0, cs_arr / np.where(as_arr > 0, as_arr, 1), np.nan)
        ann_data[f"{cat}_raw_records"] = rc_arr
        ann_data[f"{cat}_active_slots"] = as_arr
        ann_data[f"{cat}_compensated_score"] = cs_arr
        ann_data[f"{cat}_index"] = idx_arr
    annual_df = pd.DataFrame(ann_data)

    # Trailing rolling slot-weighted index (requires rolling_window consecutive active years)
    roll_data: dict[str, Any] = {"year": all_years}
    win = max(1, int(rolling_window))
    for cat in CATEGORIES:
        rc_arr = raw_counts[cat]
        as_arr = active_slots[cat]
        cs_arr = comp_scores[cat]
        r_raw = np.zeros(n_years, dtype=int)
        r_act = np.zeros(n_years, dtype=int)
        r_comp = np.zeros(n_years, dtype=float)
        r_idx = np.full(n_years, np.nan, dtype=float)
        for i in range(win - 1, n_years):
            act_slice = as_arr[i - win + 1 : i + 1]
            if act_slice.size == win and bool(np.all(act_slice > 0)):
                act_sum = int(act_slice.sum())
                comp_sum = float(cs_arr[i - win + 1 : i + 1].sum())
                r_raw[i] = int(rc_arr[i - win + 1 : i + 1].sum())
                r_act[i] = act_sum
                r_comp[i] = comp_sum
                if act_sum > 0:
                    r_idx[i] = comp_sum / act_sum
        roll_data[f"{cat}_raw_records"] = r_raw
        roll_data[f"{cat}_active_slots"] = r_act
        roll_data[f"{cat}_compensated_score"] = r_comp
        roll_data[f"{cat}_rolling_index"] = r_idx
    rolling_df = pd.DataFrame(roll_data)

    # Decade summary table (slot-weighted pooling)
    decade_starts = sorted({(y // 10) * 10 for y in all_years})
    dec_rows: list[dict[str, Any]] = []
    years_arr = np.asarray(all_years, dtype=int)
    for dec_start in decade_starts:
        mask = (years_arr >= dec_start) & (years_arr <= dec_start + 9)
        row: dict[str, Any] = {
            "decade_start": dec_start,
            "decade": f"{dec_start}s",
        }
        for cat in CATEGORIES:
            raw_sum = int(raw_counts[cat][mask].sum())
            act_sum = int(active_slots[cat][mask].sum())
            comp_sum = float(comp_scores[cat][mask].sum())
            row[f"{cat}_raw_records"] = raw_sum
            row[f"{cat}_active_slots"] = act_sum
            row[f"{cat}_compensated_score"] = comp_sum
            row[f"{cat}_index"] = (comp_sum / act_sum) if act_sum > 0 else float("nan")
        dec_rows.append(row)
    decades_df = pd.DataFrame(dec_rows)

    total_active_slot_years = int(sum(int(active_slots[cat].sum()) for cat in CATEGORIES))
    return RecordTrendsResult(
        source=source,
        annual=annual_df,
        rolling=rolling_df,
        decades=decades_df,
        slot_summary={
            "total_slots": valid_slot_count,
            "active_slot_years": total_active_slot_years,
        },
    )


def _populate_block_metrics(
    target: dict[str, dict[int, float]],
    year: int,
    block_id: int,
    *,
    temp_ok: bool,
    rain_ok: bool,
    temp_single_df: pd.DataFrame,
    rain_total_mm: float | None,
    rain_single_df: pd.DataFrame,
    block_max_mean: float | None = None,
    block_min_mean: float | None = None,
    block_mid_mean: float | None = None,
) -> None:
    if temp_ok and not temp_single_df.empty:
        tmax_s = pd.to_numeric(temp_single_df["temp_max_c"], errors="coerce").dropna()
        tmin_s = pd.to_numeric(temp_single_df["temp_min_c"], errors="coerce").dropna()
        tmid_s = pd.to_numeric(temp_single_df["temp_midrange_c"], errors="coerce").dropna()

        if not tmax_s.empty:
            target[f"b{block_id:02d}_warm_day_max"][year] = float(tmax_s.max())
            target[f"b{block_id:02d}_cold_day_max"][year] = float(tmax_s.min())
        if not tmin_s.empty:
            target[f"b{block_id:02d}_warm_day_min"][year] = float(tmin_s.max())
            target[f"b{block_id:02d}_cold_day_min"][year] = float(tmin_s.min())

        mx_m = (
            block_max_mean
            if (block_max_mean is not None and math.isfinite(block_max_mean))
            else (float(tmax_s.mean()) if not tmax_s.empty else None)
        )
        mn_m = (
            block_min_mean
            if (block_min_mean is not None and math.isfinite(block_min_mean))
            else (float(tmin_s.mean()) if not tmin_s.empty else None)
        )
        md_m = (
            block_mid_mean
            if (block_mid_mean is not None and math.isfinite(block_mid_mean))
            else (float(tmid_s.mean()) if not tmid_s.empty else None)
        )
        if mx_m is not None:
            target[f"b{block_id:02d}_warm_block_max_mean"][year] = mx_m
        if mn_m is not None:
            target[f"b{block_id:02d}_cold_block_min_mean"][year] = mn_m
        if md_m is not None:
            target[f"b{block_id:02d}_warm_block_mid_mean"][year] = md_m
            target[f"b{block_id:02d}_cold_block_mid_mean"][year] = md_m

    if rain_ok:
        if rain_total_mm is not None and math.isfinite(rain_total_mm):
            target[f"b{block_id:02d}_wet_block_total"][year] = float(rain_total_mm)
            target[f"b{block_id:02d}_dry_block_total"][year] = float(rain_total_mm)
        if not rain_single_df.empty:
            p_s = pd.to_numeric(rain_single_df["precip_mm"], errors="coerce").dropna()
            if not p_s.empty:
                target[f"b{block_id:02d}_wet_day_max"][year] = float(p_s.max())


def _build_slot_matrix_and_meta(
    years: list[int],
    values_by_slot: dict[str, dict[int, float]],
) -> tuple[pd.DataFrame, list[tuple[str, str, str]]]:
    slot_meta: list[tuple[str, str, str]] = []
    cols: dict[str, list[float]] = {}
    for block_id in range(0, 13):  # 0 = annual, 1..12 = Jan..Dec
        for sdef in RECORD_SLOT_DEFS:
            col = f"b{block_id:02d}_{sdef.key}"
            slot_meta.append((col, sdef.category, sdef.direction))
            yr_map = values_by_slot.get(col, {})
            cols[col] = [yr_map.get(y, float("nan")) for y in years]
    return pd.DataFrame(cols, index=years), slot_meta


def _init_slot_buckets() -> dict[str, dict[int, float]]:
    return {
        f"b{block_id:02d}_{sdef.key}": {}
        for block_id in range(0, 13)
        for sdef in RECORD_SLOT_DEFS
    }


def _to_optional_float(val: Any) -> float | None:
    try:
        f = float(val)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


def compute_local_record_trends(
    daily_df: pd.DataFrame,
    monthly_df: pd.DataFrame,
    *,
    precip_not_recorded_months: set[str] | frozenset[str] | None = None,
    rolling_window: int = ROLLING_WINDOW_YEARS,
) -> RecordTrendsResult:
    """Compute record-breaking trends strictly from observed, QC-passed local readings."""
    if daily_df.empty:
        return _empty_result("local")

    not_rec = _safe_year_month_set(precip_not_recorded_months)
    df = _ensure_observed_only_df(daily_df)
    if df.empty or "year" not in df.columns or "month" not in df.columns:
        return _empty_result("local")

    if "is_precip_not_recorded" in df.columns:
        p_not_rec_mask = _bool_mask(df["is_precip_not_recorded"]) | df["year_month"].isin(not_rec)
    else:
        p_not_rec_mask = df["year_month"].isin(not_rec)

    temp_single_mask = rc.single_day_valid_temp_mask(df, use_gap_fill=False)
    rain_single_mask = _single_day_valid_rain_mask(df, not_rec)

    # Index monthly gate rows by (year, month)
    monthly_gates: dict[tuple[int, int], pd.Series] = {}
    if not monthly_df.empty:
        m_work = monthly_df.copy()
        if "year" not in m_work.columns or "month" not in m_work.columns:
            ym_dt = pd.to_datetime(
                m_work["year_month"].astype(str), format="%Y-%m", errors="coerce"
            )
            m_work = m_work.loc[ym_dt.notna()].copy()
            m_work["year"] = ym_dt.loc[ym_dt.notna()].dt.year.astype(int)
            m_work["month"] = ym_dt.loc[ym_dt.notna()].dt.month.astype(int)
        for _, mrow in m_work.iterrows():
            monthly_gates[(int(mrow["year"]), int(mrow["month"]))] = mrow

    years = sorted(int(y) for y in df["year"].unique())
    buckets = _init_slot_buckets()

    for y in years:
        ydf = df[df["year"] == y]
        yt_single = ydf[temp_single_mask.reindex(ydf.index, fill_value=False)]
        yr_single = ydf[rain_single_mask.reindex(ydf.index, fill_value=False)]
        yr_all = ydf[~p_not_rec_mask.reindex(ydf.index, fill_value=False)]

        temp_months_ok = 0
        rain_months_ok = 0
        monthly_rain_sums: list[float] = []

        for m in range(1, 13):
            ym = f"{y:04d}-{m:02d}"
            mrow = monthly_gates.get((y, m))
            if mrow is None:
                continue
            t_ok = bool(_bool_mask(pd.Series([mrow.get("passes_temp_gate", False)])).iloc[0])
            p_ok = (ym not in not_rec) and bool(
                _bool_mask(pd.Series([mrow.get("passes_precip_gate", False)])).iloc[0]
            )
            if t_ok:
                temp_months_ok += 1
            if p_ok:
                rain_months_ok += 1
            if not (t_ok or p_ok):
                continue

            mt_single = yt_single[yt_single["month"] == m]
            mr_single = yr_single[yr_single["month"] == m]
            mr_all = yr_all[yr_all["month"] == m]

            rain_total = _to_optional_float(mrow.get("precip_sum_mm"))
            if rain_total is None and p_ok and not mr_all.empty:
                m_has_mod = (
                    _bool_mask(mr_all["is_precip_modelled"]).any()
                    if "is_precip_modelled" in mr_all.columns
                    else False
                )
                if not m_has_mod:
                    p_vals = pd.to_numeric(mr_all["precip_mm"], errors="coerce")
                    rain_total = float(p_vals.sum(min_count=1)) if p_vals.notna().any() else None
            if p_ok and rain_total is not None:
                monthly_rain_sums.append(rain_total)

            _populate_block_metrics(
                buckets,
                y,
                m,
                temp_ok=t_ok,
                rain_ok=p_ok,
                temp_single_df=mt_single,
                rain_total_mm=rain_total,
                rain_single_df=mr_single,
                block_max_mean=_to_optional_float(mrow.get("temp_max_mean_c")),
                block_min_mean=_to_optional_float(mrow.get("temp_min_mean_c")),
                block_mid_mean=_to_optional_float(mrow.get("temp_midrange_mean_c")),
            )

        # Annual block (id 0), matching rc.compute_annual_summary completeness gates
        expected_days = 366 if pd.Timestamp(y, 12, 31).is_leap_year else 365
        is_complete_year = len(ydf) >= expected_days - 2
        passes_temp_year = is_complete_year and temp_months_ok >= 10
        passes_rain_year = is_complete_year and rain_months_ok == 12

        ann_rain_total = None
        if passes_rain_year:
            if len(monthly_rain_sums) == 12:
                ann_rain_total = float(sum(monthly_rain_sums))
            elif not yr_all.empty:
                yr_has_mod = (
                    _bool_mask(yr_all["is_precip_modelled"]).any()
                    if "is_precip_modelled" in yr_all.columns
                    else False
                )
                if not yr_has_mod:
                    p_vals = pd.to_numeric(yr_all["precip_mm"], errors="coerce")
                    ann_rain_total = (
                        float(p_vals.sum(min_count=1)) if p_vals.notna().any() else None
                    )

        _populate_block_metrics(
            buckets,
            y,
            0,
            temp_ok=passes_temp_year,
            rain_ok=passes_rain_year,
            temp_single_df=yt_single,
            rain_total_mm=ann_rain_total,
            rain_single_df=yr_single,
        )

    slot_matrix, slot_meta = _build_slot_matrix_and_meta(years, buckets)
    return score_record_slots(
        slot_matrix,
        slot_meta,
        rolling_window=rolling_window,
        source="local",
    )


def compute_open_meteo_record_trends(
    om_df: pd.DataFrame,
    *,
    min_year: int = OPEN_METEO_MIN_YEAR,
    max_year: int = OPEN_METEO_MAX_YEAR,
    precip_not_recorded_months: set[str] | frozenset[str] | None = None,
    rolling_window: int = ROLLING_WINDOW_YEARS,
) -> RecordTrendsResult:
    """Compute record-breaking trends from Open-Meteo clipped strictly to 1981–2026."""
    if om_df.empty:
        return _empty_result("open_meteo")

    not_rec = _safe_year_month_set(precip_not_recorded_months)
    df = _ensure_observed_only_df(om_df)
    if df.empty or "year" not in df.columns or "month" not in df.columns:
        return _empty_result("open_meteo")

    # Strictly enforce local archive span floor (never 1980) and ceiling
    floor_year = max(OPEN_METEO_MIN_YEAR, int(min_year))
    ceil_year = min(OPEN_METEO_MAX_YEAR, int(max_year))
    df = df[(df["year"] >= floor_year) & (df["year"] <= ceil_year)].copy()
    if df.empty:
        return _empty_result("open_meteo")

    # Always use midrange = (temp_max_c + temp_min_c) / 2 to match local definition
    df["temp_midrange_c"] = (df["temp_max_c"] + df["temp_min_c"]) / 2.0

    # Apply the same July–September 1981 rainfall exclusion
    not_rec_mask = df["year_month"].isin(not_rec)
    df.loc[not_rec_mask, "precip_mm"] = np.nan

    years = sorted(int(y) for y in df["year"].unique())
    buckets = _init_slot_buckets()

    for y in years:
        ydf = df[df["year"] == y]
        temp_months_ok = 0
        rain_months_ok = 0

        for m in range(1, 13):
            ym = f"{y:04d}-{m:02d}"
            mdf = ydf[ydf["month"] == m]
            expected_m_days = calendar.monthrange(y, m)[1]
            t_valid_n = int((mdf["temp_max_c"].notna() & mdf["temp_min_c"].notna()).sum())
            p_valid_n = int(mdf["precip_mm"].notna().sum())

            t_ok = len(mdf) == expected_m_days and t_valid_n == expected_m_days
            p_ok = (
                (ym not in not_rec)
                and len(mdf) == expected_m_days
                and p_valid_n == expected_m_days
            )
            if t_ok:
                temp_months_ok += 1
            if p_ok:
                rain_months_ok += 1
            if not (t_ok or p_ok):
                continue

            rain_total = float(mdf["precip_mm"].sum(min_count=1)) if p_ok else None
            _populate_block_metrics(
                buckets,
                y,
                m,
                temp_ok=t_ok,
                rain_ok=p_ok,
                temp_single_df=mdf,
                rain_total_mm=rain_total,
                rain_single_df=mdf,
            )

        expected_days = 366 if pd.Timestamp(y, 12, 31).is_leap_year else 365
        is_complete_year = len(ydf) >= expected_days - 2
        passes_temp_year = is_complete_year and temp_months_ok >= 10
        passes_rain_year = is_complete_year and rain_months_ok == 12

        ann_rain_total = None
        if passes_rain_year and not ydf.empty:
            p_vals = pd.to_numeric(ydf["precip_mm"], errors="coerce")
            ann_rain_total = float(p_vals.sum(min_count=1)) if p_vals.notna().any() else None

        _populate_block_metrics(
            buckets,
            y,
            0,
            temp_ok=passes_temp_year,
            rain_ok=passes_rain_year,
            temp_single_df=ydf,
            rain_total_mm=ann_rain_total,
            rain_single_df=ydf,
        )

    slot_matrix, slot_meta = _build_slot_matrix_and_meta(years, buckets)
    return score_record_slots(
        slot_matrix,
        slot_meta,
        rolling_window=rolling_window,
        source="open_meteo",
    )


def format_decade_cell(raw_records: int, index_val: float, active_slots: int) -> str:
    """Format a decade summary table cell concisely (e.g. ``17 (2.1×)`` or ``—``)."""
    if active_slots <= 0 or not math.isfinite(index_val):
        return "—"
    return f"{int(raw_records)} ({index_val:.1f}×)"


def build_decade_summary_table(decades_df: pd.DataFrame) -> pd.DataFrame:
    """Return a mobile-compact DataFrame with columns Decade, Warm, Cold, Wet, Dry."""
    if decades_df.empty:
        return pd.DataFrame(columns=["Decade", "Warm", "Cold", "Wet", "Dry"])
    rows: list[dict[str, str]] = []
    for _, r in decades_df.iterrows():
        entry: dict[str, str] = {"Decade": str(r["decade"])}
        for cat in CATEGORIES:
            label = CATEGORY_LABELS[cat]
            entry[label] = format_decade_cell(
                int(r[f"{cat}_raw_records"]),
                float(r[f"{cat}_index"]),
                int(r[f"{cat}_active_slots"]),
            )
        rows.append(entry)
    return pd.DataFrame(rows)
