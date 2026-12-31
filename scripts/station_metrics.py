#!/usr/bin/env python3
# Gap-aware station metrics, completeness gates, Layer 1/2/3 helpers, and streak calculators.
from __future__ import annotations

import argparse
import calendar
import datetime as dt
import json
import math
import statistics
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any


def load_config(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def to_float(val: str | float | None) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        v = float(val)
        return v if math.isfinite(v) else None
    s = str(val).strip()
    if not s:
        return None
    try:
        v = float(s)
        return v if math.isfinite(v) else None
    except ValueError:
        return None


def fmt_num(val: float | None, decimals: int = 2) -> str:
    if val is None:
        return ""
    r = round(val, decimals)
    if r == 0.0:
        return "0.0"
    s = f"{r:.{decimals}f}"
    if "." in s:
        s = s.rstrip("0")
        if s.endswith("."):
            s += "0"
    return s


def max_consecutive_true(flags: list[bool]) -> int:
    best = 0
    cur = 0
    for f in flags:
        if f:
            cur += 1
            if cur > best:
                best = cur
        else:
            cur = 0
    return best


def load_layer1_observed(qc_rows: list[dict[str, str]]) -> list[dict[str, Any]]:
    """Return Layer 1 observed-only view without altering raw QC rows."""
    out: list[dict[str, Any]] = []
    for r in qc_rows:
        fls = set((r.get("qc_flag") or "").split(";"))
        t_max = to_float(r.get("temp_max_c"))
        t_min = to_float(r.get("temp_min_c"))
        t_mid = to_float(r.get("temp_midrange_c"))
        p_mm = to_float(r.get("precip_mm"))
        if "temp_swapped" in fls or r.get("is_repeat") == "True":
            # Exclude swapped temps and multi-day holiday anchor temps from single-day views
            t_max_qc, t_min_qc, t_mid_qc = None, None, None
        else:
            t_max_qc, t_min_qc, t_mid_qc = t_max, t_min, t_mid
        out.append(
            {
                "date": r["date"],
                "temp_max_c": t_max_qc,
                "temp_min_c": t_min_qc,
                "temp_midrange_c": t_mid_qc,
                "precip_mm": p_mm,
                "is_trace": r.get("is_trace") == "True",
                "is_repeat": r.get("is_repeat") == "True",
                "method_era": r.get("method_era", ""),
                "qc_flag": r.get("qc_flag", ""),
            }
        )
    return out


def matched_pairs(
    layer1_rows: list[dict[str, Any]],
    om_map: dict[str, dict[str, float | None]],
    variable: str,
    *,
    exclude_repeat: bool = True,
) -> list[tuple[str, float, float]]:
    """Layer 2 helper: restrict station and Open-Meteo strictly to common valid dates."""
    pairs: list[tuple[str, float, float]] = []
    for r in layer1_rows:
        if exclude_repeat and r.get("is_repeat"):
            continue
        sv = r.get(variable)
        om_r = om_map.get(r["date"])
        if sv is None or om_r is None:
            continue
        ov = om_r.get(variable)
        if ov is None:
            continue
        sf, of = to_float(sv), to_float(ov)
        if sf is None or of is None:
            continue
        pairs.append((r["date"], sf, of))
    return pairs


def build_layer3_filled(
    qc_rows: list[dict[str, str]],
    om_map: dict[str, dict[str, float | None]],
    config: dict[str, Any],
) -> list[dict[str, Any]]:
    """Layer 3 bias-adjusted gap-fill builder (kept strictly separate from Layer 1)."""
    fill_cfg = config["completeness_rules"]["layer3_fill"]
    min_om_sum = float(fill_cfg["precip_min_om_sum_mm"])
    scale_min = float(fill_cfg["precip_scale_min"])
    scale_max = float(fill_cfg["precip_scale_max"])
    decimals = int(config["rounding"]["metric_decimals"])
    layer1 = load_layer1_observed(qc_rows)

    # Monthly additive temperature offsets and multiplicative precip scaling factors
    t_max_diffs: dict[int, list[float]] = defaultdict(list)
    t_min_diffs: dict[int, list[float]] = defaultdict(list)
    p_st_sum: dict[int, float] = defaultdict(float)
    p_om_sum: dict[int, float] = defaultdict(float)

    for r in layer1:
        if r["is_repeat"]:
            continue
        mo = int(r["date"][5:7])
        om_r = om_map.get(r["date"])
        if not om_r:
            continue
        om_tmax = to_float(om_r.get("temp_max_c"))
        om_tmin = to_float(om_r.get("temp_min_c"))
        om_p = to_float(om_r.get("precip_mm"))
        if r["temp_max_c"] is not None and om_tmax is not None:
            t_max_diffs[mo].append(r["temp_max_c"] - om_tmax)
        if r["temp_min_c"] is not None and om_tmin is not None:
            t_min_diffs[mo].append(r["temp_min_c"] - om_tmin)
        if r["precip_mm"] is not None and om_p is not None:
            p_st_sum[mo] += r["precip_mm"]
            p_om_sum[mo] += om_p

    t_max_off = {m: statistics.mean(v) if v else 0.0 for m, v in t_max_diffs.items()}
    t_min_off = {m: statistics.mean(v) if v else 0.0 for m, v in t_min_diffs.items()}
    p_scale: dict[int, float | None] = {}
    for m in range(1, 13):
        if p_om_sum[m] >= min_om_sum and p_st_sum[m] > 0:
            raw_s = p_st_sum[m] / p_om_sum[m]
            p_scale[m] = max(scale_min, min(scale_max, raw_s))
        else:
            p_scale[m] = None

    filled_rows: list[dict[str, Any]] = []
    for raw_r, l1_r in zip(qc_rows, layer1):
        d = l1_r["date"]
        mo = int(d[5:7])
        om_r = om_map.get(d, {})
        methods: list[str] = []
        imputed_any = False

        t_max = l1_r["temp_max_c"]
        t_min = l1_r["temp_min_c"]
        p_mm = l1_r["precip_mm"]
        tmax_imp = False
        tmin_imp = False

        om_tmax_f = to_float(om_r.get("temp_max_c"))
        om_tmin_f = to_float(om_r.get("temp_min_c"))
        om_p_f = to_float(om_r.get("precip_mm"))

        if t_max is None and om_tmax_f is not None:
            t_max = om_tmax_f + t_max_off.get(mo, 0.0)
            tag = (
                "tmax_om_monthly_additive_bias_repeat_anchor"
                if l1_r["is_repeat"] and to_float(raw_r.get("temp_max_c")) is not None
                else "tmax_om_monthly_additive_bias"
            )
            methods.append(tag)
            imputed_any = True
            tmax_imp = True
        if t_min is None and om_tmin_f is not None:
            t_min = om_tmin_f + t_min_off.get(mo, 0.0)
            tag = (
                "tmin_om_monthly_additive_bias_repeat_anchor"
                if l1_r["is_repeat"] and to_float(raw_r.get("temp_min_c")) is not None
                else "tmin_om_monthly_additive_bias"
            )
            methods.append(tag)
            imputed_any = True
            tmin_imp = True
        if p_mm is None and not l1_r["is_trace"] and om_p_f is not None:
            sc = p_scale.get(mo)
            if sc is not None:
                p_mm = max(0.0, om_p_f * sc)
                methods.append("precip_om_monthly_mult_scaled")
            else:
                p_mm = max(0.0, om_p_f)
                methods.append("precip_om_unscaled")
            imputed_any = True

        # Ensure filled temp_max >= temp_min without overwriting observed readings
        if t_max is not None and t_min is not None and t_max < t_min:
            if tmax_imp and tmin_imp:
                t_max, t_min = t_min, t_max
                methods.append("temp_bounds_swapped")
            elif tmax_imp:
                t_max = t_min
                methods.append("tmax_clamped_to_observed_tmin")
            elif tmin_imp:
                t_min = t_max
                methods.append("tmin_clamped_to_observed_tmax")

        t_mid = (t_max + t_min) / 2.0 if (t_max is not None and t_min is not None) else None
        if imputed_any:
            source_layer = "layer3_bias_adjusted_om"
        elif l1_r["is_trace"] and p_mm is None:
            source_layer = "layer1_observed_trace_precip_blank"
        else:
            source_layer = "layer1_observed"

        filled_rows.append(
            {
                "date": d,
                "temp_max_c": fmt_num(t_max, decimals),
                "temp_min_c": fmt_num(t_min, decimals),
                "temp_midrange_c": fmt_num(t_mid, decimals),
                "precip_mm": fmt_num(p_mm, decimals),
                "is_trace": "True" if l1_r["is_trace"] else "False",
                "is_repeat": "True" if l1_r["is_repeat"] else "False",
                "method_era": raw_r.get("method_era", ""),
                "qc_flag": raw_r.get("qc_flag", ""),
                "is_imputed": "True" if imputed_any else "False",
                "fill_method": ";".join(methods) if methods else "none",
                "source_layer": source_layer,
            }
        )
    return filled_rows


def _allocate_largest_remainder(
    total: float,
    weights: list[float],
    decimals: int = 2,
) -> list[float]:
    """Allocate total across weights rounded to decimals with exact sum preservation."""
    n = len(weights)
    if n == 0:
        return []
    scale = 10**decimals
    total_units = int(round(total * scale))
    if total_units <= 0:
        return [0.0] * n
    w_sum = sum(weights)
    if w_sum <= 0.0:
        eff_weights = [1.0] * n
        w_sum = float(n)
    else:
        eff_weights = weights
    exact = [total_units * (w / w_sum) for w in eff_weights]
    floors = [int(math.floor(x)) for x in exact]
    remainder = total_units - sum(floors)
    # Break equal-remainder ties deterministically by earliest index (date).
    order = sorted(range(n), key=lambda i: (-(exact[i] - floors[i]), i))
    for i in range(remainder):
        floors[order[i]] += 1
    return [u / scale for u in floors]


def _group_away_span_indices(rows: list[dict[str, str]]) -> list[list[int]]:
    """Group contiguous is_repeat=True row indices into distinct away spans."""
    spans: list[list[int]] = []
    current: list[int] = []
    prev_date: dt.date | None = None
    for idx, r in enumerate(rows):
        if r.get("is_repeat") != "True":
            if current:
                spans.append(current)
                current = []
            prev_date = None
            continue
        cur_date = dt.date.fromisoformat(r["date"])
        has_anchor_temp = (
            to_float(r.get("temp_max_c")) is not None
            or to_float(r.get("temp_min_c")) is not None
        )
        if prev_date is None or cur_date != prev_date + dt.timedelta(days=1) or has_anchor_temp:
            if current:
                spans.append(current)
            current = [idx]
        else:
            current.append(idx)
        prev_date = cur_date
    if current:
        spans.append(current)
    return spans


def build_layer_modelled_away_spans(
    qc_rows: list[dict[str, str]],
    om_map: dict[str, dict[str, float | None]],
    config: dict[str, Any],
) -> list[dict[str, Any]]:
    """Build modelled companion CSV redistributing local away-span readings via Open-Meteo.

    Non-away rows and non-away gaps (such as any missing month) remain strictly
    unchanged from Layer 1 observed values (with no Open-Meteo substitution).
    Within each multi-day away span:
      - Recorded combined max temperature is placed on the warmest Open-Meteo day
        (ties broken by earliest date); non-peak days are left blank.
      - Recorded combined min temperature is placed on the coldest Open-Meteo day
        (ties broken by earliest date); non-peak days are left blank.
      - Recorded numeric rainfall total is redistributed proportionally to Open-Meteo
        daily rainfall (or evenly across eligible span days when Open-Meteo sums to 0),
        preserving the exact span total using largest-remainder rounding.
    """
    decimals = int(config["rounding"]["metric_decimals"])
    not_rec_months = set(config.get("completeness_rules", {}).get("precip_not_recorded_months", []))
    ordered = sorted(qc_rows, key=lambda x: x["date"])

    out: list[dict[str, Any]] = []
    for r in ordered:
        is_tr = r.get("is_trace") == "True"
        p_val = to_float(r.get("precip_mm"))
        if is_tr and p_val is None:
            src_layer = "layer1_observed_trace_precip_blank"
        else:
            src_layer = "layer1_observed"
        out.append(
            {
                "date": r["date"],
                "temp_max_c": r.get("temp_max_c", ""),
                "temp_min_c": r.get("temp_min_c", ""),
                "temp_midrange_c": r.get("temp_midrange_c", ""),
                "precip_mm": r.get("precip_mm", ""),
                "is_trace": "True" if is_tr else "False",
                "is_repeat": "True" if r.get("is_repeat") == "True" else "False",
                "method_era": r.get("method_era", ""),
                "qc_flag": r.get("qc_flag", ""),
                "is_modelled": "False",
                "is_temp_modelled": "False",
                "is_tmax_modelled": "False",
                "is_tmin_modelled": "False",
                "is_precip_modelled": "False",
                "tmax_model_method": "none",
                "tmin_model_method": "none",
                "precip_model_method": "none",
                "away_span_start": "",
                "away_span_end": "",
                "away_span_days": "",
                "away_span_local_precip_total_mm": "",
                "away_span_om_precip_total_mm": "",
                "source_layer": src_layer,
            }
        )

    for span_idxs in _group_away_span_indices(ordered):
        span_start = ordered[span_idxs[0]]["date"]
        span_end = ordered[span_idxs[-1]]["date"]
        span_days = len(span_idxs)
        anchor = ordered[span_idxs[0]]
        span_tmax = to_float(anchor.get("temp_max_c"))
        span_tmin = to_float(anchor.get("temp_min_c"))

        # Check eligible rainfall rows (never invent rainfall in unrecorded months)
        rain_idxs = [i for i in span_idxs if ordered[i]["date"][:7] not in not_rec_months]
        loc_rain_vals = [to_float(ordered[i].get("precip_mm")) for i in rain_idxs]
        loc_rain_total = sum(v for v in loc_rain_vals if v is not None)
        om_rain_vals = [
            max(0.0, to_float((om_map.get(ordered[i]["date"]) or {}).get("precip_mm")) or 0.0)
            for i in rain_idxs
        ]
        om_rain_total = sum(om_rain_vals)

        for i in span_idxs:
            out[i]["away_span_start"] = span_start
            out[i]["away_span_end"] = span_end
            out[i]["away_span_days"] = str(span_days)
            if rain_idxs:
                out[i]["away_span_local_precip_total_mm"] = fmt_num(loc_rain_total, decimals)
                out[i]["away_span_om_precip_total_mm"] = fmt_num(om_rain_total, decimals)

        if span_days < 2:
            continue

        # 1. Temperatures: clear all days in span, then place max and min on OM peak days
        cleared_tmax_idxs: set[int] = set()
        cleared_tmin_idxs: set[int] = set()
        for i in span_idxs:
            if to_float(out[i]["temp_max_c"]) is not None:
                cleared_tmax_idxs.add(i)
            if to_float(out[i]["temp_min_c"]) is not None:
                cleared_tmin_idxs.add(i)
            out[i]["temp_max_c"] = ""
            out[i]["temp_min_c"] = ""
            out[i]["temp_midrange_c"] = ""

        if span_tmax is not None:
            om_max_pairs = [
                (i, to_float((om_map.get(ordered[i]["date"]) or {}).get("temp_max_c")))
                for i in span_idxs
            ]
            valid_max = [(i, v) for i, v in om_max_pairs if v is not None]
            if valid_max:
                best_max = max(v for _, v in valid_max)
                tied_max = [i for i, v in valid_max if v == best_max]
                chosen_i = tied_max[0]
                method = (
                    "om_max_day_attribution_tie_earliest"
                    if len(tied_max) > 1
                    else "om_max_day_attribution"
                )
                out[chosen_i]["temp_max_c"] = fmt_num(span_tmax, decimals)
                out[chosen_i]["is_tmax_modelled"] = "True"
                out[chosen_i]["is_temp_modelled"] = "True"
                out[chosen_i]["tmax_model_method"] = method
            else:
                out[span_idxs[0]]["temp_max_c"] = fmt_num(span_tmax, decimals)
                out[span_idxs[0]]["tmax_model_method"] = "anchor_fallback_om_missing"

        if span_tmin is not None:
            om_min_pairs = [
                (i, to_float((om_map.get(ordered[i]["date"]) or {}).get("temp_min_c")))
                for i in span_idxs
            ]
            valid_min = [(i, v) for i, v in om_min_pairs if v is not None]
            if valid_min:
                best_min = min(v for _, v in valid_min)
                tied_min = [i for i, v in valid_min if v == best_min]
                chosen_i = tied_min[0]
                method = (
                    "om_min_day_attribution_tie_earliest"
                    if len(tied_min) > 1
                    else "om_min_day_attribution"
                )
                out[chosen_i]["temp_min_c"] = fmt_num(span_tmin, decimals)
                out[chosen_i]["is_tmin_modelled"] = "True"
                out[chosen_i]["is_temp_modelled"] = "True"
                out[chosen_i]["tmin_model_method"] = method
            else:
                out[span_idxs[0]]["temp_min_c"] = fmt_num(span_tmin, decimals)
                out[span_idxs[0]]["tmin_model_method"] = "anchor_fallback_om_missing"

        for i in span_idxs:
            tmax_placed = to_float(out[i]["temp_max_c"])
            tmin_placed = to_float(out[i]["temp_min_c"])
            if tmax_placed is not None and tmin_placed is not None:
                out[i]["temp_midrange_c"] = fmt_num((tmax_placed + tmin_placed) / 2.0, decimals)

        # 2. Rainfall: distribute positive local span total across eligible days
        if rain_idxs and loc_rain_total > 0.0:
            if om_rain_total > 0.0:
                allocs = _allocate_largest_remainder(loc_rain_total, om_rain_vals, decimals)
                base_method = "om_proportional_split"
            else:
                allocs = _allocate_largest_remainder(
                    loc_rain_total, [1.0] * len(rain_idxs), decimals
                )
                base_method = "even_split_om_zero_fallback"
            for i, alloc in zip(rain_idxs, allocs):
                orig_trace = ordered[i].get("is_trace") == "True"
                if alloc == 0.0 and orig_trace:
                    out[i]["precip_mm"] = ""
                    out[i]["is_trace"] = "True"
                    out[i]["precip_model_method"] = f"{base_method}_zero_kept_trace"
                else:
                    out[i]["precip_mm"] = fmt_num(alloc, decimals)
                    out[i]["is_trace"] = "False"
                    out[i]["precip_model_method"] = base_method
                out[i]["is_precip_modelled"] = "True"

        for i in span_idxs:
            if i in cleared_tmax_idxs and out[i]["temp_max_c"] == "":
                out[i]["tmax_model_method"] = "cleared_to_span_peak"
                out[i]["is_temp_modelled"] = "True"
            if i in cleared_tmin_idxs and out[i]["temp_min_c"] == "":
                out[i]["tmin_model_method"] = "cleared_to_span_peak"
                out[i]["is_temp_modelled"] = "True"
            if out[i]["is_temp_modelled"] == "True" or out[i]["is_precip_modelled"] == "True":
                out[i]["is_modelled"] = "True"
                out[i]["source_layer"] = "layer4_modelled_away_span"

    return out


def compute_monthly_summary(
    qc_rows: list[dict[str, str]],
    config: dict[str, Any],
) -> list[dict[str, Any]]:
    """Build monthly summary CSV with WMO-style completeness gates and method diagnostics."""
    comp = config["completeness_rules"]
    t_max_miss = int(comp["temp_max_missing_days"])
    t_max_consec = int(comp["temp_max_consecutive_missing_days"])
    p_max_miss = int(comp["precip_max_missing_days"])
    p_max_consec = int(comp["precip_max_consecutive_missing_days"])
    not_rec_months = set(comp.get("precip_not_recorded_months", []))
    decimals = int(config["rounding"]["metric_decimals"])

    by_ym: dict[str, list[dict[str, str]]] = defaultdict(list)
    for r in qc_rows:
        by_ym[r["date"][:7]].append(r)

    out: list[dict[str, Any]] = []
    for ym in sorted(by_ym):
        rows = sorted(by_ym[ym], key=lambda x: x["date"])
        yr, mo = map(int, ym.split("-"))
        expected_days = calendar.monthrange(yr, mo)[1]
        era_counts = Counter(r["method_era"] for r in rows)
        era_label = era_counts.most_common(1)[0][0]

        valid_tmax: list[float] = []
        valid_tmin: list[float] = []
        valid_tmid: list[float] = []
        valid_precip: list[float] = []
        temp_miss_flags: list[bool] = []
        precip_miss_flags: list[bool] = []

        sentinel_days = 0
        omitted_days = 0
        blank_p_days = 0
        dry_zero_days = 0
        trace_days = 0
        light_lt_1mm = 0
        repeat_days = 0
        wet_ge_1mm = 0
        frost_le_0c = 0

        day_map: dict[int, dict[str, str]] = {}
        for r in rows:
            day_num = int(r["date"][8:10])
            if day_num in day_map:
                raise ValueError(f"Duplicate date in monthly summary input: {r['date']}")
            day_map[day_num] = r

        for day in range(1, expected_days + 1):
            r = day_map.get(day)
            if r is None:
                temp_miss_flags.append(True)
                precip_miss_flags.append(True)
                continue
            fls = set(r["qc_flag"].split(";"))
            if "sentinel_missing_temp" in fls:
                sentinel_days += 1
            if "omitted_row" in fls:
                omitted_days += 1
            if r["is_repeat"] == "True":
                repeat_days += 1

            t_max = to_float(r["temp_max_c"])
            t_min = to_float(r["temp_min_c"])
            t_mid = to_float(r["temp_midrange_c"])
            p_mm = to_float(r["precip_mm"])
            is_tr = r["is_trace"] == "True"

            t_valid = (
                t_max is not None
                and t_min is not None
                and "temp_swapped" not in fls
                and r["is_repeat"] != "True"
            )
            temp_miss_flags.append(not t_valid)
            if t_valid:
                assert t_max is not None and t_min is not None
                valid_tmax.append(t_max)
                valid_tmin.append(t_min)
                if t_mid is not None:
                    valid_tmid.append(t_mid)
                if t_min <= 0.0:
                    frost_le_0c += 1

            if is_tr:
                trace_days += 1
                # Trace counts as observed (<0.1 mm / negligible) for completeness, not blank
                precip_miss_flags.append(False)
            elif p_mm is None:
                if "omitted_row" not in fls:
                    blank_p_days += 1
                precip_miss_flags.append(True)
            else:
                precip_miss_flags.append(False)
                valid_precip.append(p_mm)
                if p_mm == 0.0:
                    dry_zero_days += 1
                elif p_mm < 1.0:
                    light_lt_1mm += 1
                else:
                    wet_ge_1mm += 1

        valid_t_n = len(valid_tmax)
        valid_p_n = len(valid_precip) + trace_days
        miss_t_n = expected_days - valid_t_n
        miss_p_n = expected_days - valid_p_n
        max_c_t = max_consecutive_true(temp_miss_flags)
        max_c_p = max_consecutive_true(precip_miss_flags)

        passes_t = miss_t_n <= t_max_miss and max_c_t <= t_max_consec
        passes_p = (
            (ym not in not_rec_months)
            and (miss_p_n <= p_max_miss)
            and (max_c_p <= p_max_consec)
        )

        # Proportionally scaled counts for qualifying months
        wet_scaled = (
            wet_ge_1mm * (expected_days / valid_p_n) if (passes_p and valid_p_n > 0) else None
        )
        frost_scaled = (
            frost_le_0c * (expected_days / valid_t_n) if (passes_t and valid_t_n > 0) else None
        )

        out.append(
            {
                "year_month": ym,
                "method_era": era_label,
                "expected_days": expected_days,
                "valid_temp_days": valid_t_n,
                "valid_precip_days": valid_p_n,
                "missing_temp_days": miss_t_n,
                "missing_precip_days": miss_p_n,
                "max_consecutive_missing_temp": max_c_t,
                "max_consecutive_missing_precip": max_c_p,
                "sentinel_missing_temp_days": sentinel_days,
                "omitted_row_days": omitted_days,
                "blank_precip_days": blank_p_days,
                "dry_zero_days": dry_zero_days,
                "trace_days": trace_days,
                "light_rain_days_lt_1mm": light_lt_1mm,
                "repeat_days": repeat_days,
                "passes_temp_gate": "True" if passes_t else "False",
                "passes_precip_gate": "True" if passes_p else "False",
                "temp_max_mean_c": fmt_num(statistics.mean(valid_tmax), decimals)
                if (passes_t and valid_tmax)
                else "",
                "temp_min_mean_c": fmt_num(statistics.mean(valid_tmin), decimals)
                if (passes_t and valid_tmin)
                else "",
                "temp_midrange_mean_c": fmt_num(statistics.mean(valid_tmid), decimals)
                if (passes_t and valid_tmid)
                else "",
                "precip_sum_mm": fmt_num(sum(valid_precip), decimals)
                if (passes_p and valid_precip)
                else "",
                "wet_days_ge_1mm": wet_ge_1mm if passes_p else "",
                "frost_days_le_0c": frost_le_0c if passes_t else "",
                "wet_days_ge_1mm_scaled": fmt_num(wet_scaled, decimals)
                if wet_scaled is not None
                else "",
                "frost_days_le_0c_scaled": fmt_num(frost_scaled, decimals)
                if frost_scaled is not None
                else "",
            }
        )
    return out


def compute_baseline_normals(
    monthly_rows: list[dict[str, Any]],
    config: dict[str, Any],
) -> dict[int, dict[str, Any]]:
    """Compute 1991-2020 calendar-month climate normals requiring >= 24/30 valid years."""
    bp = config["completeness_rules"]["baseline_period"]
    y0, y1 = int(bp["start_year"]), int(bp["end_year"])
    min_yrs = int(bp["min_valid_years_per_month"])

    buckets: dict[int, dict[str, list[float]]] = {
        m: {"tmax": [], "tmin": [], "tmid": [], "precip": []} for m in range(1, 13)
    }
    for r in monthly_rows:
        yr = int(r["year_month"][:4])
        mo = int(r["year_month"][5:7])
        if not (y0 <= yr <= y1):
            continue
        if r["passes_temp_gate"] == "True":
            for k, col in (
                ("tmax", "temp_max_mean_c"),
                ("tmin", "temp_min_mean_c"),
                ("tmid", "temp_midrange_mean_c"),
            ):
                v = to_float(r[col])
                if v is not None:
                    buckets[mo][k].append(v)
        if r["passes_precip_gate"] == "True":
            pv = to_float(r["precip_sum_mm"])
            if pv is not None:
                buckets[mo]["precip"].append(pv)

    normals: dict[int, dict[str, Any]] = {}
    for m in range(1, 13):
        b = buckets[m]
        normals[m] = {
            "temp_valid_years": len(b["tmid"]),
            "precip_valid_years": len(b["precip"]),
            "temp_qualifies": len(b["tmid"]) >= min_yrs,
            "precip_qualifies": len(b["precip"]) >= min_yrs,
            "temp_max_normal_c": round(statistics.mean(b["tmax"]), 2)
            if len(b["tmax"]) >= min_yrs
            else None,
            "temp_min_normal_c": round(statistics.mean(b["tmin"]), 2)
            if len(b["tmin"]) >= min_yrs
            else None,
            "temp_midrange_normal_c": round(statistics.mean(b["tmid"]), 2)
            if len(b["tmid"]) >= min_yrs
            else None,
            "precip_normal_mm": round(statistics.mean(b["precip"]), 2)
            if len(b["precip"]) >= min_yrs
            else None,
        }
    return normals


def compute_annual_temp_anomalies(
    monthly_rows: list[dict[str, Any]],
    normals: dict[int, dict[str, Any]],
    min_qualifying_months: int = 10,
) -> dict[int, float | None]:
    """Average qualifying monthly anomalies per year rather than requiring >= 360 daily rows."""
    by_yr: dict[int, list[float]] = defaultdict(list)
    for r in monthly_rows:
        if r["passes_temp_gate"] != "True":
            continue
        yr = int(r["year_month"][:4])
        mo = int(r["year_month"][5:7])
        norm = normals.get(mo, {}).get("temp_midrange_normal_c")
        val = to_float(r["temp_midrange_mean_c"])
        if norm is not None and val is not None:
            by_yr[yr].append(val - norm)
    return {
        yr: (round(statistics.mean(vals), 2) if len(vals) >= min_qualifying_months else None)
        for yr, vals in sorted(by_yr.items())
    }


def compute_matched_window_deltas(
    layer1_rows: list[dict[str, Any]],
    om_map: dict[str, dict[str, float | None]],
    start_date: str,
    end_date: str,
    variable: str,
) -> dict[str, Any]:
    """Compute matched-calendar-window mean delta (station - Open-Meteo)."""
    diffs: list[float] = []
    for r in layer1_rows:
        d = r["date"]
        if not (start_date <= d <= end_date) or r["is_repeat"]:
            continue
        sv = to_float(r.get(variable))
        ov = to_float((om_map.get(d) or {}).get(variable))
        if sv is not None and ov is not None:
            diffs.append(sv - ov)
    return {
        "n": len(diffs),
        "mean_delta": round(statistics.mean(diffs), 2) if diffs else None,
    }


def compute_streaks(
    layer1_rows: list[dict[str, Any]],
    wet_threshold_mm: float = 1.0,
) -> list[dict[str, Any]]:
    """Gap-breaking wet/dry spell calculator marking streaks adjacent to gaps as censored."""
    ordered = sorted(layer1_rows, key=lambda x: x["date"])
    n = len(ordered)
    streaks: list[dict[str, Any]] = []

    def classify(r: dict[str, Any]) -> str:
        if r["is_trace"]:
            return "dry" if wet_threshold_mm >= 0.1 else "gap"
        p = to_float(r["precip_mm"])
        if p is None:
            return "gap"
        return "wet" if p >= wet_threshold_mm else "dry"

    i = 0
    while i < n:
        kind = classify(ordered[i])
        if kind == "gap":
            i += 1
            continue
        start = i
        while i < n:
            if i > start:
                d_prev = dt.date.fromisoformat(ordered[i - 1]["date"])
                d_cur = dt.date.fromisoformat(ordered[i]["date"])
                if (d_cur - d_prev).days != 1:
                    break
            if classify(ordered[i]) != kind:
                break
            i += 1
        end = i - 1
        left_censored = start == 0 or classify(ordered[start - 1]) == "gap" or (
            dt.date.fromisoformat(ordered[start]["date"])
            - dt.date.fromisoformat(ordered[start - 1]["date"])
        ).days != 1
        right_censored = i >= n or classify(ordered[i]) == "gap" or (
            dt.date.fromisoformat(ordered[i]["date"])
            - dt.date.fromisoformat(ordered[end]["date"])
        ).days != 1
        streaks.append(
            {
                "kind": kind,
                "start_date": ordered[start]["date"],
                "end_date": ordered[end]["date"],
                "length_days": end - start + 1,
                "is_censored": left_censored or right_censored,
            }
        )
    return streaks


def run_self_check(config: dict[str, Any]) -> None:
    """Test synthetic holiday gaps, streak censoring, matched deltas, and baseline gating."""
    # Synthetic month with 4-day holiday gap checked against configured completeness rules
    rows: list[dict[str, str]] = []
    for day in range(1, 32):
        d = f"2024-01-{day:02d}"
        if 10 <= day <= 13:
            rows.append(
                {
                    "date": d,
                    "temp_max_c": "",
                    "temp_min_c": "",
                    "temp_midrange_c": "",
                    "precip_mm": "",
                    "is_trace": "False",
                    "is_repeat": "True",
                    "method_era": "era_3_xls_mixed_bool_num",
                    "qc_flag": "sentinel_missing_temp;missing;repeat_entry",
                }
            )
        else:
            p = "2.0" if day in (8, 9, 14) else "0.0"
            rows.append(
                {
                    "date": d,
                    "temp_max_c": "10.0",
                    "temp_min_c": "2.0",
                    "temp_midrange_c": "6.0",
                    "precip_mm": p,
                    "is_trace": "False",
                    "is_repeat": "False",
                    "method_era": "era_3_xls_mixed_bool_num",
                    "qc_flag": "ok",
                }
            )
    rules = config["completeness_rules"]
    expect_temp_pass = 4 <= int(rules["temp_max_missing_days"]) and 4 <= int(
        rules["temp_max_consecutive_missing_days"]
    )
    expect_precip_pass = 4 <= int(rules["precip_max_missing_days"]) and 4 <= int(
        rules["precip_max_consecutive_missing_days"]
    )
    monthly = compute_monthly_summary(rows, config)
    assert len(monthly) == 1
    assert monthly[0]["passes_temp_gate"] == str(expect_temp_pass)
    assert monthly[0]["passes_precip_gate"] == str(expect_precip_pass)
    assert monthly[0]["max_consecutive_missing_temp"] == 4
    if expect_precip_pass:
        assert monthly[0]["wet_days_ge_1mm"] == 3
    else:
        assert monthly[0]["wet_days_ge_1mm"] == ""  # blanked when failing precip gate

    # Streak censoring around the 10-13 gap
    l1 = load_layer1_observed(rows)
    streaks = compute_streaks(l1, wet_threshold_mm=1.0)
    assert streaks[0]["kind"] == "dry" and streaks[0]["length_days"] == 7
    assert streaks[1]["kind"] == "wet" and streaks[1]["length_days"] == 2
    assert streaks[1]["is_censored"] is True
    assert streaks[2]["kind"] == "wet" and streaks[2]["length_days"] == 1
    assert streaks[2]["is_censored"] is True

    # Matched-window delta check
    om_syn = {
        f"2024-01-{d:02d}": {"temp_max_c": 9.0, "temp_min_c": 2.5, "precip_mm": 1.0}
        for d in range(1, 32)
    }
    delta = compute_matched_window_deltas(l1, om_syn, "2024-01-01", "2024-01-31", "temp_max_c")
    assert delta["n"] == 27 and delta["mean_delta"] == 1.0

    # Baseline gating: 23 years fails (>= 24 required), 24 years passes
    syn_months_23 = [
        {
            "year_month": f"{1991 + i}-01",
            "passes_temp_gate": "True",
            "passes_precip_gate": "True",
            "temp_max_mean_c": "8.0",
            "temp_min_mean_c": "2.0",
            "temp_midrange_mean_c": "5.0",
            "precip_sum_mm": "80.0",
        }
        for i in range(23)
    ]
    n23 = compute_baseline_normals(syn_months_23, config)
    assert n23[1]["temp_qualifies"] is False and n23[1]["temp_midrange_normal_c"] is None
    syn_months_24 = syn_months_23 + [
        {
            "year_month": "2014-01",
            "passes_temp_gate": "True",
            "passes_precip_gate": "True",
            "temp_max_mean_c": "8.0",
            "temp_min_mean_c": "2.0",
            "temp_midrange_mean_c": "5.0",
            "precip_sum_mm": "80.0",
        }
    ]
    n24 = compute_baseline_normals(syn_months_24, config)
    assert n24[1]["temp_qualifies"] is True and n24[1]["temp_midrange_normal_c"] == 5.0

    # Layer 3 fill test (additive temp + multiplicative precip)
    filled = build_layer3_filled(rows, om_syn, config)
    assert filled[9]["is_imputed"] == "True"
    assert filled[9]["source_layer"] == "layer3_bias_adjusted_om"
    assert filled[9]["temp_max_c"] == "10.0"  # 9.0 + (+1.0 bias)
    assert filled[0]["is_imputed"] == "False"
    assert filled[0]["source_layer"] == "layer1_observed"

    # Modelled away-span test: max/min placed on OM peak days, rain split proportionally
    mod_rows = [
        {
            "date": "2024-06-01",
            "temp_max_c": "25.0",
            "temp_min_c": "9.0",
            "temp_midrange_c": "17.0",
            "precip_mm": "5.0",
            "is_trace": "False",
            "is_repeat": "True",
            "method_era": "era_4",
            "qc_flag": "repeat_entry",
        },
        {
            "date": "2024-06-02",
            "temp_max_c": "",
            "temp_min_c": "",
            "temp_midrange_c": "",
            "precip_mm": "5.0",
            "is_trace": "False",
            "is_repeat": "True",
            "method_era": "era_4",
            "qc_flag": "sentinel_missing_temp;repeat_entry",
        },
        {
            "date": "2024-06-03",
            "temp_max_c": "",
            "temp_min_c": "",
            "temp_midrange_c": "",
            "precip_mm": "0.0",
            "is_trace": "False",
            "is_repeat": "True",
            "method_era": "era_4",
            "qc_flag": "sentinel_missing_temp;repeat_entry",
        },
    ]
    mod_om = {
        "2024-06-01": {"temp_max_c": 18.0, "temp_min_c": 11.0, "precip_mm": 0.0},
        "2024-06-02": {"temp_max_c": 22.0, "temp_min_c": 10.0, "precip_mm": 2.0},
        "2024-06-03": {"temp_max_c": 19.0, "temp_min_c": 8.0, "precip_mm": 8.0},
    }
    modded = build_layer_modelled_away_spans(mod_rows, mod_om, config)
    assert modded[0]["temp_max_c"] == "" and modded[0]["temp_min_c"] == ""
    assert modded[0]["tmax_model_method"] == "cleared_to_span_peak"
    assert modded[0]["tmin_model_method"] == "cleared_to_span_peak"
    assert modded[0]["is_temp_modelled"] == "True"
    assert modded[0]["is_modelled"] == "True"
    assert modded[0]["source_layer"] == "layer4_modelled_away_span"
    assert modded[1]["temp_max_c"] == "25.0" and modded[1]["temp_min_c"] == ""
    assert modded[2]["temp_max_c"] == "" and modded[2]["temp_min_c"] == "9.0"
    assert [to_float(x["precip_mm"]) for x in modded] == [0.0, 2.0, 8.0]
    assert modded[1]["is_tmax_modelled"] == "True"
    assert modded[2]["is_tmin_modelled"] == "True"
    assert modded[1]["precip_model_method"] == "om_proportional_split"

    # Zero-OM rainfall fallback splits evenly with exact sum
    mod_om_dry = {d: {"temp_max_c": 20.0, "temp_min_c": 10.0, "precip_mm": 0.0} for d in mod_om}
    modded_dry = build_layer_modelled_away_spans(mod_rows, mod_om_dry, config)
    assert modded_dry[0]["tmax_model_method"] == "om_max_day_attribution_tie_earliest"
    assert modded_dry[0]["temp_max_c"] == "25.0" and modded_dry[0]["temp_min_c"] == "9.0"
    assert modded_dry[0]["temp_midrange_c"] == "17.0"
    assert round(sum(to_float(x["precip_mm"]) or 0.0 for x in modded_dry), 2) == 10.0
    assert modded_dry[0]["precip_model_method"] == "even_split_om_zero_fallback"

    print("SELF-CHECK PASSED: all Stage 5 station_metrics invariants verified.")


def main() -> int:
    p = argparse.ArgumentParser(description="Gap-aware weather metrics helper module.")
    p.add_argument("--config", default="scripts/pipeline_config.json")
    p.add_argument("--self-check", action="store_true")
    args = p.parse_args()
    cfg = load_config(Path(args.config))
    if args.self_check:
        run_self_check(cfg)
        return 0
    print("Use scripts/run_pipeline.py to generate products, or pass --self-check.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
