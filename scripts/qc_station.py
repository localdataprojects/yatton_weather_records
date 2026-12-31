#!/usr/bin/env python3
# Non-destructive quality control, continuity checks, and Open-Meteo diagnostics for V3 records.
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import math
import os
import statistics
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import numpy as np

FLAG_ORDER = [
    "omitted_row",
    "parse_error",
    "unit_anomaly",
    "sentinel_missing_temp",
    "missing",
    "temp_swapped",
    "typo_suspect",
    "accumulated_precip_suspect",
    "extreme_vs_reanalysis",
    "trace",
    "repeat_entry",
]
REVIEW_FLAGS = {
    "parse_error",
    "unit_anomaly",
    "missing",
    "temp_swapped",
    "typo_suspect",
    "accumulated_precip_suspect",
    "extreme_vs_reanalysis",
}


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    try:
        with tmp.open("w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def atomic_write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    try:
        with tmp.open("w", encoding="utf-8", newline="\n") as fh:
            writer = csv.DictWriter(fh, fieldnames=fieldnames, lineterminator="\n")
            writer.writeheader()
            for row in rows:
                writer.writerow(row)
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def load_config(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def to_float(val: str) -> float | None:
    s = (val or "").strip()
    if not s:
        return None
    try:
        v = float(s)
        return v if math.isfinite(v) else None
    except ValueError:
        return None


def rank_average_ties(arr: np.ndarray) -> np.ndarray:
    order = np.argsort(arr, kind="mergesort")
    sorted_vals = arr[order]
    n = len(arr)
    ranks = np.empty(n, dtype=float)
    i = 0
    while i < n:
        j = i
        while j + 1 < n and sorted_vals[j + 1] == sorted_vals[i]:
            j += 1
        avg_rank = 0.5 * (i + j) + 1.0
        for k in range(i, j + 1):
            ranks[order[k]] = avg_rank
        i = j + 1
    return ranks


def pair_stats(xs: list[float], ys: list[float]) -> dict[str, Any]:
    n = len(xs)
    if n < 3:
        return {"n": n, "r": None, "rho": None, "bias": None, "mae": None, "rmse": None}
    x = np.asarray(xs, dtype=float)
    y = np.asarray(ys, dtype=float)
    diff = x - y
    r_val = None
    rho_val = None
    if np.std(x) > 0 and np.std(y) > 0:
        r_val = round(float(np.corrcoef(x, y)[0, 1]), 3)
        rho_val = round(float(np.corrcoef(rank_average_ties(x), rank_average_ties(y))[0, 1]), 3)
    return {
        "n": n,
        "r": r_val,
        "rho": rho_val,
        "bias": round(float(np.mean(diff)), 2),
        "mae": round(float(np.mean(np.abs(diff))), 2),
        "rmse": round(float(np.sqrt(np.mean(diff**2))), 2),
    }


def season_of(month: int) -> str:
    if month in (12, 1, 2):
        return "DJF"
    if month in (3, 4, 5):
        return "MAM"
    if month in (6, 7, 8):
        return "JJA"
    return "SON"


def load_open_meteo(path: Path) -> dict[str, dict[str, float | None]]:
    out: dict[str, dict[str, float | None]] = {}
    with path.open("r", encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            d = row["date"].strip()
            if not d:
                continue
            out[d] = {
                "temp_max_c": to_float(row["temp_max_c"]),
                "temp_min_c": to_float(row["temp_min_c"]),
                "precip_mm": to_float(row["precip_mm"]),
            }
    return out


def format_flags(flag_set: set[str]) -> str:
    if not flag_set:
        return "ok"
    ordered = [f for f in FLAG_ORDER if f in flag_set]
    extras = sorted(flag_set - set(FLAG_ORDER))
    return ";".join(ordered + extras)


def evaluate_qc(
    tidy_rows: list[dict[str, str]],
    om_map: dict[str, dict[str, float | None]],
    config: dict[str, Any],
) -> tuple[list[dict[str, str]], list[dict[str, str]], Counter[str]]:
    """Run non-destructive QC checks and return (qc_rows, review_rows, flag_counts)."""
    qc_cfg = config["qc_thresholds"]
    t_abs_min = float(qc_cfg["temp_abs_min_c"])
    t_abs_max = float(qc_cfg["temp_abs_max_c"])
    t_jump = float(qc_cfg["day_to_day_temp_jump_c"])
    t_om_diff = float(qc_cfg["temp_vs_om_diff_c"])
    p_abs_max = float(qc_cfg["precip_max_mm_day"])
    p_dec_ratio = float(qc_cfg["precip_decimal_shift_ratio"])
    p_dec_min = float(qc_cfg["precip_decimal_shift_min_mm"])
    p_om_diff = float(qc_cfg["precip_vs_om_abs_diff_mm"])
    post_gap_min = float(qc_cfg["post_gap_accum_min_mm"])
    post_gap_ratio = float(qc_cfg["post_gap_accum_om_ratio"])

    qc_rows: list[dict[str, str]] = []
    review_rows: list[dict[str, str]] = []
    flag_counts: Counter[str] = Counter()

    prev_valid_temp: tuple[float, float] | None = None
    prev_was_gap = False
    prev_date: dt.date | None = None

    for row in tidy_rows:
        flags: set[str] = set()
        notes: list[str] = []

        d_str = row["date"]
        d_obj = dt.date.fromisoformat(d_str)
        is_consecutive = prev_date is not None and (d_obj - prev_date).days == 1
        era = row["method_era"]
        ps = row["parse_status"]
        om_r = om_map.get(d_str, {})

        t_max = to_float(row["temp_max_c"])
        t_min = to_float(row["temp_min_c"])
        p_mm = to_float(row["precip_mm"])
        is_trace = row["is_trace"] == "True"
        is_repeat = row["is_repeat"] == "True"
        raw_sum = row.get("raw_summary", "").strip()
        raw_vf = row.get("raw_valid_flag", "").strip()
        orig_tu = row.get("orig_temp_unit", "").strip()
        orig_pu = row.get("orig_precip_unit", "").strip()

        is_omitted = era == "missing_source" or "missing_source_date" in ps
        raw_t_max = to_float(row.get("raw_temp_max", ""))
        raw_t_min = to_float(row.get("raw_temp_min", ""))
        is_sentinel = "sentinel_0_0_away" in ps or (
            raw_vf == "0"
            and t_max is None
            and t_min is None
            and raw_t_max == 0.0
            and raw_t_min == 0.0
            and not is_omitted
        )

        if is_omitted:
            flags.add("omitted_row")
            notes.append("no_source_file_for_date")
            prev_was_gap = True
            prev_valid_temp = None
        else:
            if "unparseable_" in ps or "invalid_" in ps:
                flags.add("parse_error")
                notes.append(f"parse_status={ps}")

            if orig_tu not in ("F", "C", "") or orig_pu not in ("in", "mm", ""):
                flags.add("unit_anomaly")
                notes.append(f"unexpected_units={orig_tu}/{orig_pu}")

            if is_sentinel:
                flags.add("sentinel_missing_temp")
                notes.append(
                    f"away_sentinel_0_0(raw_vf={raw_vf},repeat={row['raw_repeat']})"
                )
            elif t_max is None or t_min is None:
                flags.add("missing")
                notes.append("blank_temp_without_away_sentinel")

            if is_trace:
                flags.add("trace")
                if "trace_with_nonzero_rain" in ps:
                    flags.add("typo_suspect")
                    notes.append(
                        f"trace_flag_with_nonzero_raw_precip={row['raw_precip']}{orig_pu}"
                    )
                else:
                    notes.append("trace_precip_kept_blank")
            elif p_mm is None:
                flags.add("missing")
                om_p_val = om_r.get("precip_mm")
                om_hint = f"om_p={om_p_val}" if om_p_val is not None else "om_p=na"
                sum_hint = f"summary={raw_sum}" if raw_sum else "summary=none"
                notes.append(f"blank_precip({om_hint},{sum_hint},era={era})")

            if is_repeat:
                flags.add("repeat_entry")
                if t_max is not None and t_min is not None and raw_vf == "1":
                    notes.append("multi_day_span_anchor(temp_max_min_cover_entire_span)")
                else:
                    notes.append("multi_day_span_repeat_flag")

            if t_max is not None and (t_max > t_abs_max or t_max < t_abs_min):
                flags.add("unit_anomaly")
                notes.append(f"tmax_out_of_physical_range({t_max}C)")
            if t_min is not None and (t_min < t_abs_min or t_min > t_abs_max):
                flags.add("unit_anomaly")
                notes.append(f"tmin_out_of_physical_range({t_min}C)")

            # Reanalysis extreme comparison (non-repeat, per available variable)
            if not is_repeat and om_r:
                om_max = om_r.get("temp_max_c")
                om_min = om_r.get("temp_min_c")
                if t_max is not None and om_max is not None and abs(t_max - om_max) >= t_om_diff:
                    flags.add("extreme_vs_reanalysis")
                    notes.append(f"tmax_diff_vs_om={t_max - om_max:+.2f}C")
                if t_min is not None and om_min is not None and abs(t_min - om_min) >= t_om_diff:
                    flags.add("extreme_vs_reanalysis")
                    notes.append(f"tmin_diff_vs_om={t_min - om_min:+.2f}C")

            if t_max is not None and t_min is not None:
                if t_max < t_min:
                    flags.add("temp_swapped")
                    notes.append(f"temp_max_c({t_max})<temp_min_c({t_min})")

                # Check unflagged forward-filled identical (max, min) pair
                if (
                    is_consecutive
                    and not is_repeat
                    and prev_valid_temp is not None
                    and prev_valid_temp == (t_max, t_min)
                ):
                    flags.add("typo_suspect")
                    notes.append("unflagged_forward_fill_temp_pair")

                # Single-day jump check
                if is_consecutive and not is_repeat and prev_valid_temp is not None:
                    d_max = abs(t_max - prev_valid_temp[0])
                    d_min = abs(t_min - prev_valid_temp[1])
                    if max(d_max, d_min) >= t_jump:
                        flags.add("typo_suspect")
                        notes.append(f"temp_jump_c(dmax={d_max:.1f},dmin={d_min:.1f})")

                if is_repeat or ("temp_swapped" in flags) or ("unit_anomaly" in flags):
                    prev_valid_temp = None
                else:
                    prev_valid_temp = (t_max, t_min)
            else:
                prev_valid_temp = None

            if p_mm is not None:
                if p_mm < 0.0 or p_mm > p_abs_max:
                    flags.add("unit_anomaly")
                    notes.append(f"precip_out_of_physical_range({p_mm}mm)")
                om_p = om_r.get("precip_mm") if om_r else None
                if (
                    om_p is not None
                    and p_mm >= p_dec_min
                    and om_p > 0.5
                    and (p_mm / om_p) >= p_dec_ratio
                ):
                    flags.add("typo_suspect")
                    notes.append(f"precip_decimal_shift_ratio={p_mm / om_p:.1f}x")
                if (prev_was_gap or (prev_date is not None and not is_consecutive)) and (
                    p_mm >= post_gap_min
                ):
                    denom = max(om_p, 1.0) if om_p is not None else 1.0
                    if p_mm >= post_gap_ratio * denom:
                        flags.add("accumulated_precip_suspect")
                        notes.append(f"post_gap_rain={p_mm}mm_vs_om={om_p}")
                if not is_repeat and om_p is not None and abs(p_mm - om_p) >= p_om_diff:
                    flags.add("extreme_vs_reanalysis")
                    notes.append(f"precip_diff_vs_om={p_mm - om_p:+.2f}mm")

            prev_was_gap = is_sentinel or (t_max is None and t_min is None)

        prev_date = d_obj
        qc_flag_str = format_flags(flags)
        if not flags:
            flag_counts["ok"] += 1
        else:
            for fl in flags:
                flag_counts[fl] += 1

        qc_row = dict(row)
        qc_row["qc_flag"] = qc_flag_str
        qc_row["qc_note"] = "; ".join(notes)
        qc_rows.append(qc_row)

        if (flags & REVIEW_FLAGS) or "rekeyed_from_" in ps or "value_override_" in ps:
            review_rows.append(
                {
                    "date": d_str,
                    "qc_flag": qc_flag_str,
                    "temp_max_c": row["temp_max_c"],
                    "temp_min_c": row["temp_min_c"],
                    "precip_mm": row["precip_mm"],
                    "om_temp_max_c": "" if om_r.get("temp_max_c") is None else om_r["temp_max_c"],
                    "om_temp_min_c": "" if om_r.get("temp_min_c") is None else om_r["temp_min_c"],
                    "om_precip_mm": "" if om_r.get("precip_mm") is None else om_r["precip_mm"],
                    "raw_temp_max": row["raw_temp_max"],
                    "raw_temp_min": row["raw_temp_min"],
                    "raw_precip": row["raw_precip"],
                    "raw_trace": row["raw_trace"],
                    "raw_repeat": row["raw_repeat"],
                    "raw_valid_flag": row["raw_valid_flag"],
                    "method_era": era,
                    "parse_status": ps,
                    "source_file": row["source_file"],
                    "qc_note": "; ".join(notes),
                }
            )

    return qc_rows, review_rows, flag_counts


def write_homogenisation_report(
    *,
    qc_rows: list[dict[str, str]],
    om_map: dict[str, dict[str, float | None]],
    flag_counts: Counter[str],
    review_count: int,
    config: dict[str, Any],
    report_path: Path,
    profile_path: Path,
) -> None:
    # Build annual & seasonal stats (non-repeat valid pairs vs Open-Meteo)
    ann_pairs: dict[str, dict[str, tuple[list[float], list[float]]]] = defaultdict(
        lambda: {
            "tmax": ([], []),
            "tmin": ([], []),
            "precip": ([], []),
        }
    )
    dec_pairs: dict[str, dict[str, tuple[list[float], list[float]]]] = defaultdict(
        lambda: {
            "tmax": ([], []),
            "tmin": ([], []),
            "precip": ([], []),
        }
    )
    sea_pairs: dict[str, dict[str, tuple[list[float], list[float]]]] = defaultdict(
        lambda: {
            "tmax": ([], []),
            "tmin": ([], []),
            "precip": ([], []),
        }
    )
    era_split_pairs: dict[str, dict[str, tuple[list[float], list[float]]]] = defaultdict(
        lambda: {
            "tmax": ([], []),
            "tmin": ([], []),
            "precip": ([], []),
        }
    )
    ann_cont: dict[str, Counter[str]] = defaultdict(Counter)
    ann_min_pos: dict[str, float] = {}
    monthly_trace: Counter[str] = Counter()

    for r in qc_rows:
        d_str = r["date"]
        yr = d_str[:4]
        ym = d_str[:7]
        mo = int(d_str[5:7])
        dec = f"{int(yr[:3]) * 10}s"
        sea = season_of(mo)
        om_r = om_map.get(d_str, {})
        t_max = to_float(r["temp_max_c"])
        t_min = to_float(r["temp_min_c"])
        p_mm = to_float(r["precip_mm"])
        is_tr = r["is_trace"] == "True"
        is_rep = r["is_repeat"] == "True"
        fls = set(r["qc_flag"].split(";"))

        ann_cont[yr]["days"] += 1
        if "omitted_row" in fls:
            ann_cont[yr]["omitted"] += 1
        if "sentinel_missing_temp" in fls:
            ann_cont[yr]["sentinel"] += 1
        if is_rep:
            ann_cont[yr]["repeat"] += 1
        if is_tr:
            ann_cont[yr]["trace"] += 1
            monthly_trace[ym] += 1
        elif p_mm is None and "omitted_row" not in fls:
            ann_cont[yr]["blank_p"] += 1
        elif p_mm == 0.0:
            ann_cont[yr]["dry_zero"] += 1
        elif p_mm is not None and p_mm > 0.0:
            if p_mm < 1.0:
                ann_cont[yr]["light_lt_1mm"] += 1
            else:
                ann_cont[yr]["wet_ge_1mm"] += 1
            if yr not in ann_min_pos or p_mm < ann_min_pos[yr]:
                ann_min_pos[yr] = p_mm

        if is_rep or "omitted_row" in fls:
            continue

        split_key = "pre_2017_era5" if int(yr) < 2017 else "2017_plus_ifs"
        if t_max is not None and om_r.get("temp_max_c") is not None:
            ann_pairs[yr]["tmax"][0].append(t_max)
            ann_pairs[yr]["tmax"][1].append(om_r["temp_max_c"])
            dec_pairs[dec]["tmax"][0].append(t_max)
            dec_pairs[dec]["tmax"][1].append(om_r["temp_max_c"])
            sea_pairs[sea]["tmax"][0].append(t_max)
            sea_pairs[sea]["tmax"][1].append(om_r["temp_max_c"])
            era_split_pairs[split_key]["tmax"][0].append(t_max)
            era_split_pairs[split_key]["tmax"][1].append(om_r["temp_max_c"])
        if t_min is not None and om_r.get("temp_min_c") is not None:
            ann_pairs[yr]["tmin"][0].append(t_min)
            ann_pairs[yr]["tmin"][1].append(om_r["temp_min_c"])
            dec_pairs[dec]["tmin"][0].append(t_min)
            dec_pairs[dec]["tmin"][1].append(om_r["temp_min_c"])
            sea_pairs[sea]["tmin"][0].append(t_min)
            sea_pairs[sea]["tmin"][1].append(om_r["temp_min_c"])
            era_split_pairs[split_key]["tmin"][0].append(t_min)
            era_split_pairs[split_key]["tmin"][1].append(om_r["temp_min_c"])
        if p_mm is not None and om_r.get("precip_mm") is not None:
            ann_pairs[yr]["precip"][0].append(p_mm)
            ann_pairs[yr]["precip"][1].append(om_r["precip_mm"])
            dec_pairs[dec]["precip"][0].append(p_mm)
            dec_pairs[dec]["precip"][1].append(om_r["precip_mm"])
            sea_pairs[sea]["precip"][0].append(p_mm)
            sea_pairs[sea]["precip"][1].append(om_r["precip_mm"])
            era_split_pairs[split_key]["precip"][0].append(p_mm)
            era_split_pairs[split_key]["precip"][1].append(om_r["precip_mm"])

    # Rolling 12-month zero-trace check
    all_yms = sorted({r["date"][:7] for r in qc_rows})
    zero_trace_windows = []
    for i in range(11, len(all_yms)):
        w_sum = sum(monthly_trace[all_yms[j]] for j in range(i - 11, i + 1))
        if w_sum == 0:
            zero_trace_windows.append(f"{all_yms[i - 11]}..{all_yms[i]}")

    # Check Stage 1 profile cross-reference count
    profile_months = 0
    if profile_path.is_file():
        with profile_path.open("r", encoding="utf-8", newline="") as fh:
            profile_months = sum(1 for _ in csv.DictReader(fh))

    # Candidate step shifts in annual tmax bias (compare 5-year before vs after)
    ann_tmax_bias: dict[int, float] = {}
    for yr in sorted(ann_pairs):
        st = pair_stats(*ann_pairs[yr]["tmax"])
        if st["bias"] is not None:
            ann_tmax_bias[int(yr)] = float(st["bias"])
    step_shifts = []
    for yr in range(1987, 2022):
        pre = [ann_tmax_bias[y] for y in range(yr - 5, yr) if y in ann_tmax_bias]
        post = [ann_tmax_bias[y] for y in range(yr, yr + 5) if y in ann_tmax_bias]
        if len(pre) >= 4 and len(post) >= 4:
            diff = statistics.mean(post) - statistics.mean(pre)
            if abs(diff) >= 0.45:
                step_shifts.append(
                    (
                        yr,
                        round(statistics.mean(pre), 2),
                        round(statistics.mean(post), 2),
                        round(diff, 2),
                    )
                )

    def fmt_bias(v: float | None) -> str:
        return "-" if v is None else f"{v:+.2f}"

    def fmt_stat(v: float | None) -> str:
        return "-" if v is None else str(v)

    date_span = f"(`{qc_rows[0]['date']}` to `{qc_rows[-1]['date']}`)" if qc_rows else "(empty)"

    # Write report
    lines: list[str] = []
    lines.append("# Stage 4 QC, Continuity and Homogenisation Report")
    lines.append("")
    lines.append(f"Total calendar days in QC CSV: **{len(qc_rows):,}** {date_span}")
    lines.append(f"Rows queued in manual review CSV: **{review_count}**")
    lines.append(f"Stage 1 monthly profile cross-reference: `{profile_months}` V3 `.xls` months")
    lines.append(
        "Lag convention locked at Gate B: **`lag = 0` days** for "
        "`temp_max_c`, `temp_min_c`, and `precip_mm`."
    )
    lines.append("")

    lines.append("## 1. QC Flag Counts (Multi-Flag Semicolon-Delimited)")
    lines.append("")
    lines.append("| Flag | Days |")
    lines.append("|---|---:|")
    for k in ["ok"] + FLAG_ORDER:
        lines.append(f"| `{k}` | {flag_counts.get(k, 0)} |")
    lines.append("")

    lines.append("## 2. Open-Meteo Comparison Summary (Non-Repeat Valid Pairs)")
    lines.append("")
    lines.append("### A. By Decade (1980s–2020s)")
    lines.append("")
    lines.append(
        "| Decade | Tmax `n` | Tmax Bias (C) | Tmax `r` | Tmax RMSE | "
        "Tmin Bias (C) | Tmin `r` | Tmin RMSE | "
        "Rain Bias (mm) | Rain `r` | Rain `rho` | Rain RMSE |"
    )
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for dec in sorted(dec_pairs):
        mx = pair_stats(*dec_pairs[dec]["tmax"])
        mn = pair_stats(*dec_pairs[dec]["tmin"])
        pr = pair_stats(*dec_pairs[dec]["precip"])
        lines.append(
            f"| {dec} | {mx['n']} | {fmt_bias(mx['bias'])} | {fmt_stat(mx['r'])} | "
            f"{fmt_stat(mx['rmse'])} | {fmt_bias(mn['bias'])} | {fmt_stat(mn['r'])} | "
            f"{fmt_stat(mn['rmse'])} | {fmt_bias(pr['bias'])} | {fmt_stat(pr['r'])} | "
            f"{fmt_stat(pr['rho'])} | {fmt_stat(pr['rmse'])} |"
        )
    lines.append("")

    lines.append("### B. Pre-2017 (ERA5 ~25 km) vs 2017+ (IFS ~9 km) Open-Meteo Split")
    lines.append("")
    lines.append(
        "| Period | Tmax `n` | Tmax Bias (C) | Tmax `r` | Tmax RMSE | "
        "Tmin Bias (C) | Tmin `r` | Tmin RMSE | "
        "Rain Bias (mm) | Rain `r` | Rain `rho` | Rain RMSE |"
    )
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    splits = [
        ("pre_2017_era5", "1981–2016 (ERA5 ~25 km)"),
        ("2017_plus_ifs", "2017–2026 (IFS ~9 km)"),
    ]
    for sk, label in splits:
        mx = pair_stats(*era_split_pairs[sk]["tmax"])
        mn = pair_stats(*era_split_pairs[sk]["tmin"])
        pr = pair_stats(*era_split_pairs[sk]["precip"])
        lines.append(
            f"| {label} | {mx['n']} | {fmt_bias(mx['bias'])} | {fmt_stat(mx['r'])} | "
            f"{fmt_stat(mx['rmse'])} | {fmt_bias(mn['bias'])} | {fmt_stat(mn['r'])} | "
            f"{fmt_stat(mn['rmse'])} | {fmt_bias(pr['bias'])} | {fmt_stat(pr['r'])} | "
            f"{fmt_stat(pr['rho'])} | {fmt_stat(pr['rmse'])} |"
        )
    lines.append("")

    lines.append("### C. By Season (`DJF`, `MAM`, `JJA`, `SON`)")
    lines.append("")
    lines.append(
        "| Season | Tmax Bias (C) | Tmax `r` | Tmax RMSE | "
        "Tmin Bias (C) | Tmin `r` | Tmin RMSE | "
        "Rain Bias (mm) | Rain `rho` | Rain RMSE |"
    )
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for sea in ("DJF", "MAM", "JJA", "SON"):
        mx = pair_stats(*sea_pairs[sea]["tmax"])
        mn = pair_stats(*sea_pairs[sea]["tmin"])
        pr = pair_stats(*sea_pairs[sea]["precip"])
        lines.append(
            f"| {sea} | {fmt_bias(mx['bias'])} | {fmt_stat(mx['r'])} | "
            f"{fmt_stat(mx['rmse'])} | {fmt_bias(mn['bias'])} | {fmt_stat(mn['r'])} | "
            f"{fmt_stat(mn['rmse'])} | {fmt_bias(pr['bias'])} | {fmt_stat(pr['rho'])} | "
            f"{fmt_stat(pr['rmse'])} |"
        )
    lines.append("")

    lines.append("### D. Candidate 5-Year `temp_max_c` Bias Step Shifts (`|delta| >= 0.45 C`)")
    lines.append("")
    if step_shifts:
        lines.append(
            "| Pivot Year | Prior 5-yr Mean Bias (C) | Post 5-yr Mean Bias (C) | Step Delta (C) |"
        )
        lines.append("|---:|---:|---:|---:|")
        for yr, pre_m, post_m, diff in step_shifts:
            lines.append(f"| {yr} | {pre_m:+.2f} | {post_m:+.2f} | {diff:+.2f} |")
    else:
        lines.append("No 5-year `temp_max_c` step shifts >= `0.45 C` detected.")
    lines.append("")

    lines.append("## 3. Annual Data Quality vs Open-Meteo (1981–2026)")
    lines.append("")
    lines.append(
        "| Year | `n` (T) | Tmax Bias | Tmax `r` | Tmax RMSE | "
        "Tmin Bias | Tmin `r` | Tmin RMSE | "
        "Rain Bias | Rain `r` | Rain `rho` |"
    )
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for yr in sorted(ann_pairs):
        mx = pair_stats(*ann_pairs[yr]["tmax"])
        mn = pair_stats(*ann_pairs[yr]["tmin"])
        pr = pair_stats(*ann_pairs[yr]["precip"])
        lines.append(
            f"| {yr} | {mx['n']} | {fmt_bias(mx['bias'])} | {fmt_stat(mx['r'])} | "
            f"{fmt_stat(mx['rmse'])} | {fmt_bias(mn['bias'])} | {fmt_stat(mn['r'])} | "
            f"{fmt_stat(mn['rmse'])} | {fmt_bias(pr['bias'])} | {fmt_stat(pr['r'])} | "
            f"{fmt_stat(pr['rho'])} |"
        )
    lines.append("")

    lines.append("## 4. Trace, Light-Rain and Missing-Day Continuity (1981–2026)")
    lines.append("")
    lines.append(
        f"- Rolling 12-month windows with **zero** trace days: **{len(zero_trace_windows)}**"
    )
    lines.append("")
    lines.append(
        "| Year | Days | Omitted | Away 0/0 | Repeat | Trace | "
        "Light `0.01–0.99 mm` | Wet `>= 1.0 mm` | Dry `0.0` | Blank P | Min+ P (mm) |"
    )
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for yr in sorted(ann_cont):
        c = ann_cont[yr]
        mp = f"{ann_min_pos[yr]:.2f}" if yr in ann_min_pos else "-"
        lines.append(
            f"| {yr} | {c['days']} | {c['omitted']} | {c['sentinel']} | {c['repeat']} | "
            f"{c['trace']} | {c['light_lt_1mm']} | {c['wet_ge_1mm']} | "
            f"{c['dry_zero']} | {c['blank_p']} | {mp} |"
        )
    lines.append("")

    atomic_write_text(report_path, "\n".join(lines) + "\n")


def run_self_check(config: dict[str, Any]) -> None:
    """Verify QC rules across synthetic edge cases."""
    cols = config["open_meteo_schema_columns"] + config["audit_columns"]

    def make_row(
        d: str,
        tmax: str = "",
        tmin: str = "",
        p: str = "",
        is_tr: str = "False",
        is_rep: str = "False",
        vf: str = "1",
        era: str = "era_1_xls_bool_lower",
        ps: str = "ok",
        raw_p: str = "",
    ) -> dict[str, str]:
        r = {c: "" for c in cols}
        r.update(
            {
                "date": d,
                "temp_max_c": tmax,
                "temp_min_c": tmin,
                "precip_mm": p,
                "is_trace": is_tr,
                "is_repeat": is_rep,
                "raw_valid_flag": vf,
                "orig_temp_unit": "F",
                "orig_precip_unit": "in",
                "method_era": era,
                "parse_status": ps,
                "raw_precip": raw_p or p,
            }
        )
        return r

    syn_rows = [
        # 1. Swapped temps
        make_row("2020-01-01", tmax="5.0", tmin="10.0", p="0.0"),
        # 2. Decimal-shift typo (40 mm vs OM 2 mm = 20x)
        make_row("2020-01-02", tmax="11.0", tmin="6.0", p="40.0"),
        # 3. Sentinel 0/0 away row
        make_row("2020-01-03", is_rep="True", vf="0", ps="sentinel_0_0_away", p="0.0"),
        # 4. Post-gap accumulated rainfall jump (18 mm vs OM 2 mm)
        make_row("2020-01-04", tmax="12.0", tmin="7.0", p="18.0"),
        # 5. Trace boolean vs blank vs dry zero
        make_row("2020-01-05", tmax="10.0", tmin="5.0", p="", is_tr="True", raw_p="0.00"),
        make_row("2020-01-06", tmax="9.0", tmin="4.0", p=""),
        # 6. Omitted row
        make_row("2020-01-07", era="missing_source", ps="missing_source_date"),
        # 7. Trace with nonzero rain conflict
        make_row(
            "2020-01-08",
            tmax="11.0",
            tmin="6.0",
            p="",
            is_tr="True",
            ps="trace_with_nonzero_rain",
            raw_p="0.39",
        ),
    ]
    syn_om = {
        "2020-01-01": {"temp_max_c": 10.0, "temp_min_c": 5.0, "precip_mm": 0.0},
        "2020-01-02": {"temp_max_c": 11.0, "temp_min_c": 6.0, "precip_mm": 2.0},
        "2020-01-03": {"temp_max_c": 11.0, "temp_min_c": 6.0, "precip_mm": 1.0},
        "2020-01-04": {"temp_max_c": 12.0, "temp_min_c": 7.0, "precip_mm": 2.0},
        "2020-01-05": {"temp_max_c": 10.0, "temp_min_c": 5.0, "precip_mm": 0.1},
        "2020-01-06": {"temp_max_c": 9.0, "temp_min_c": 4.0, "precip_mm": 0.0},
        "2020-01-08": {"temp_max_c": 11.0, "temp_min_c": 6.0, "precip_mm": 5.0},
    }
    qcr, rev, _ = evaluate_qc(syn_rows, syn_om, config)
    assert "temp_swapped" in qcr[0]["qc_flag"]
    assert "typo_suspect" in qcr[1]["qc_flag"]
    assert "sentinel_missing_temp" in qcr[2]["qc_flag"] and "repeat_entry" in qcr[2]["qc_flag"]
    assert "accumulated_precip_suspect" in qcr[3]["qc_flag"]
    assert qcr[4]["qc_flag"] == "trace"
    assert "missing" in qcr[5]["qc_flag"]
    assert qcr[6]["qc_flag"] == "omitted_row"
    assert "trace" in qcr[7]["qc_flag"] and "typo_suspect" in qcr[7]["qc_flag"]
    assert len(rev) == 5
    # Verify non-destructive: original values preserved verbatim
    assert qcr[0]["temp_max_c"] == "5.0" and qcr[0]["temp_min_c"] == "10.0"
    print("SELF-CHECK PASSED: all Stage 4 QC invariants verified.")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Non-destructive QC and continuity diagnostics.")
    p.add_argument("--config", default="scripts/pipeline_config.json")
    p.add_argument("--input-csv", default="dev/full/local_daily_raw_tidy.csv")
    p.add_argument("--open-meteo-csv", default="example_data/yatton.csv")
    p.add_argument("--output-csv", default="dev/full/local_daily_qc.csv")
    p.add_argument("--review-csv", default="dev/local_qc_review.csv")
    p.add_argument("--report-md", default="dev/qc_homogenisation_report.md")
    p.add_argument("--method-profile", default="dev/local_monthly_method_profile.csv")
    p.add_argument("--self-check", action="store_true")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    config = load_config(Path(args.config))
    if args.self_check:
        run_self_check(config)
        return 0

    in_path = Path(args.input_csv)
    with in_path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        in_cols = list(reader.fieldnames or [])
        tidy_rows = list(reader)

    om_map = load_open_meteo(Path(args.open_meteo_csv))
    qc_rows, review_rows, flag_counts = evaluate_qc(tidy_rows, om_map, config)

    out_cols = in_cols + ["qc_flag", "qc_note"]
    atomic_write_csv(Path(args.output_csv), out_cols, qc_rows)

    review_cols = (
        list(review_rows[0].keys())
        if review_rows
        else ["date", "qc_flag", "qc_note"]
    )
    atomic_write_csv(Path(args.review_csv), review_cols, review_rows)

    write_homogenisation_report(
        qc_rows=qc_rows,
        om_map=om_map,
        flag_counts=flag_counts,
        review_count=len(review_rows),
        config=config,
        report_path=Path(args.report_md),
        profile_path=Path(args.method_profile),
    )
    print(
        f"QC complete: rows={len(qc_rows)}, cols={len(out_cols)}, "
        f"review_rows={len(review_rows)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
