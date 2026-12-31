#!/usr/bin/env python3
# Deterministic static JSON exporter and verifier for the Yatton weather web explorer.
from __future__ import annotations

import argparse
import calendar
import gzip
import html
import json
import math
import os
import re
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

SCRIPTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPTS_DIR.parent
DEFAULT_OUT_DIR = REPO_ROOT / "site" / "data"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import explorer_core as ec  # noqa: E402
import record_context as rc  # noqa: E402
import record_trends as rt  # noqa: E402
import station_store as ss  # noqa: E402

EPOCH_DATE = date(1981, 7, 1)


def _r(val: Any, decimals: int = 1) -> float | None:
    """Round a finite numeric value or return None."""
    if val is None:
        return None
    try:
        fv = float(val)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(fv):
        return None
    out = round(fv, decimals)
    # Normalise -0.0 to 0.0 for deterministic compact JSON.
    return 0.0 if out == 0.0 else out


def _ri(val: Any) -> int | None:
    """Convert a finite numeric value to int or return None."""
    if val is None:
        return None
    try:
        fv = float(val)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(fv):
        return None
    return int(round(fv))


def _atomic_write_json(path: Path, payload: Any) -> tuple[int, int]:
    """Write deterministic compact UTF-8 JSON atomically; return (raw_bytes, gzip_bytes)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )
    raw_bytes = (text + "\n").encode("utf-8")
    tmp_path = path.with_name(path.name + ".part")
    tmp_path.write_bytes(raw_bytes)
    os.replace(tmp_path, path)
    gz_bytes = len(gzip.compress(raw_bytes, compresslevel=9, mtime=0))
    return len(raw_bytes), gz_bytes


def _extract_brace_group(text: str, start: int) -> tuple[str, int] | None:
    """Extract a balanced {...} group starting at index `start`, or return None."""
    if start >= len(text) or text[start] != "{":
        return None
    depth = 0
    for idx in range(start, len(text)):
        if text[idx] == "{":
            depth += 1
        elif text[idx] == "}":
            depth -= 1
            if depth == 0:
                return text[start + 1 : idx], idx + 1
    return None


def _format_math_plain(expr: str) -> str:
    """Convert the small LaTeX math subset used in docs/ into readable safe HTML."""
    s = html.escape(expr.strip(), quote=True)
    # Replace \text{...} with inner literal text (unescaping \_ inside).
    while "\\text{" in s:
        pos = s.index("\\text{")
        grp = _extract_brace_group(s, pos + 5)
        if grp is None:
            break
        inner, end = grp
        s = s[:pos] + inner.replace("\\_", "_") + s[end:]
    # Replace \frac{num}{den} with readable inline fraction.
    while "\\frac{" in s:
        pos = s.index("\\frac{")
        num_grp = _extract_brace_group(s, pos + 5)
        if num_grp is None:
            break
        num, after_num = num_grp
        den_grp = _extract_brace_group(s, after_num)
        if den_grp is None:
            break
        den, end = den_grp
        s = s[:pos] + f"({num}) / ({den})" + s[end:]
    # Simplify \sum_{sub}^{sup} and \sum_{sub} to Unicode summation notation.
    s = re.sub(
        r"\\sum_\{([^}]+)\}\^\{([^}]+)\}",
        r"∑(\1 to \2) ",
        s,
    )
    while "\\sum_{" in s:
        pos = s.index("\\sum_{")
        grp = _extract_brace_group(s, pos + 5)
        if grp is None:
            break
        sub, end = grp
        s = s[:pos] + f"∑({sub}) " + s[end:]
    # Render superscripts and subscripts before unescaping literal braces.
    s = re.sub(r"\^\{([^}]+)\}", r"<sup>\1</sup>", s)
    s = re.sub(r"([A-Za-z])_([A-Za-z0-9])\b", r"\1<sub>\2</sub>", s)
    for latex, repl in (
        ("\\varepsilon", "ε"),
        ("\\ge", "≥"),
        ("\\le", "≤"),
        ("\\times", "×"),
        ("\\in", "∈"),
        ("\\dots", "…"),
        ("\\{", "{"),
        ("\\}", "}"),
        ("\\_", "_"),
    ):
        s = s.replace(latex, repl)
    return s.replace(" - ", " − ")


def _inline_md(text: str) -> str:
    """Escape HTML and render a safe inline Markdown subset (code, math, bold, italic, links)."""
    escaped = html.escape(text, quote=True)
    code_spans: list[str] = []

    def _stash_code(match: re.Match[str]) -> str:
        idx = len(code_spans)
        code_spans.append(f"<code>{match.group(1)}</code>")
        return f"\x00CODE{idx}\x00"

    escaped = re.sub(r"`([^`]+)`", _stash_code, escaped)

    # Stash inline $...$ math before emphasis passes so symbols like _ or * stay intact.
    def _stash_math(match: re.Match[str]) -> str:
        idx = len(code_spans)
        raw_expr = html.unescape(match.group(1))
        code_spans.append(f'<span class="guide-math">{_format_math_plain(raw_expr)}</span>')
        return f"\x00CODE{idx}\x00"

    escaped = re.sub(r"(?<!\$)\$(?!\$)([^$\n]+?)(?<!\$)\$(?!\$)", _stash_math, escaped)

    # Alternate bold and italic passes so either may nest inside the other.
    for _ in range(2):
        updated = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", escaped)
        updated = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<em>\1</em>", updated)
        if updated == escaped:
            break
        escaped = updated

    def _link_repl(match: re.Match[str]) -> str:
        label, url = match.group(1), match.group(2)
        if url.startswith(("https://", "http://", "#")):
            return f'<a href="{url}" target="_blank" rel="noopener noreferrer">{label}</a>'
        return label

    escaped = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", _link_repl, escaped)
    for idx, code_html in enumerate(code_spans):
        escaped = escaped.replace(f"\x00CODE{idx}\x00", code_html)
    return escaped


def render_markdown_safe(md_text: str) -> str:
    """Convert published docs/ Markdown into safe semantic HTML without third-party deps."""
    lines = md_text.replace("\r\n", "\n").split("\n")
    out: list[str] = []
    list_stack: list[tuple[int, str]] = []
    in_table = False
    table_header_done = False

    def _close_lists(min_indent: int = -1) -> None:
        while list_stack and list_stack[-1][0] > min_indent:
            _, tag = list_stack.pop()
            out.append(f"</li></{tag}>")

    def _push_list_item(indent: int, tag: str, content: str) -> None:
        if list_stack and indent > list_stack[-1][0]:
            out.append(f"<{tag}><li>{_inline_md(content)}")
            list_stack.append((indent, tag))
            return
        _close_lists(indent)
        if list_stack and list_stack[-1][1] != tag:
            _, old_tag = list_stack.pop()
            out.append(f"</li></{old_tag}>")
        if not list_stack:
            out.append(f"<{tag}><li>{_inline_md(content)}")
            list_stack.append((indent, tag))
        else:
            out.append(f"</li><li>{_inline_md(content)}")

    def _close_table() -> None:
        nonlocal in_table, table_header_done
        if in_table:
            out.append("</tbody></table></div>")
            in_table = False
            table_header_done = False

    i = 0
    while i < len(lines):
        raw = lines[i]
        stripped = raw.strip()
        indent = len(raw) - len(raw.lstrip(" "))
        if not stripped:
            _close_lists()
            _close_table()
            i += 1
            continue

        if stripped.startswith("|") and stripped.endswith("|"):
            _close_lists()
            cells = [c.strip() for c in stripped.strip("|").split("|")]
            if all(re.fullmatch(r":?-+:?", c) for c in cells if c):
                i += 1
                continue
            if not in_table:
                out.append('<div class="table-wrap"><table class="guide-table"><thead><tr>')
                out.extend(f"<th>{_inline_md(c)}</th>" for c in cells)
                out.append("</tr></thead><tbody>")
                in_table = True
                table_header_done = True
            else:
                if not table_header_done:
                    out.append("<tbody>")
                    table_header_done = True
                out.append("<tr>")
                out.extend(f"<td>{_inline_md(c)}</td>" for c in cells)
                out.append("</tr>")
            i += 1
            continue
        _close_table()

        if re.fullmatch(r"-{3,}|\*{3,}", stripped):
            _close_lists()
            out.append("<hr>")
            i += 1
            continue

        hm = re.match(r"^(#{1,4})\s+(.*)$", stripped)
        if hm:
            _close_lists()
            level = min(5, len(hm.group(1)) + 2)
            out.append(f"<h{level}>{_inline_md(hm.group(2).strip())}</h{level}>")
            i += 1
            continue

        if stripped.startswith("$$") and stripped.endswith("$$") and len(stripped) > 4:
            _close_lists()
            out.append(f'<p class="guide-formula">{_format_math_plain(stripped[2:-2])}</p>')
            i += 1
            continue

        if stripped.startswith("> "):
            _close_lists()
            out.append(f"<blockquote><p>{_inline_md(stripped[2:].strip())}</p></blockquote>")
            i += 1
            continue

        bm = re.match(r"^[-*]\s+(.*)$", stripped)
        if bm:
            _push_list_item(indent, "ul", bm.group(1).strip())
            i += 1
            continue

        om = re.match(r"^\d+\.\s+(.*)$", stripped)
        if om:
            _push_list_item(indent, "ol", om.group(1).strip())
            i += 1
            continue

        _close_lists()
        para = [stripped]
        while i + 1 < len(lines):
            nxt = lines[i + 1].strip()
            if (
                not nxt
                or nxt.startswith(("#", "- ", "* ", "> ", "|", "$$"))
                or re.match(r"^\d+\.\s+", nxt)
                or re.fullmatch(r"-{3,}|\*{3,}", nxt)
            ):
                break
            para.append(nxt)
            i += 1
        out.append(f"<p>{_inline_md(' '.join(para))}</p>")
        i += 1

    _close_lists()
    _close_table()
    return "\n".join(out)


def _load_source_data(paths: ss.DataPaths | None = None) -> dict[str, Any]:
    p = paths or ss.DataPaths()
    metadata = ss.load_metadata(p.local_metadata)
    not_rec = ss.precip_not_recorded_from_metadata(metadata)
    daily = ss.load_local_daily(p.local_daily, not_rec)
    filled = (
        ss.load_local_daily_filled(p.local_daily_filled, not_rec)
        if p.local_daily_filled.is_file()
        else None
    )
    modelled = (
        ss.load_local_daily_modelled(p.local_daily_modelled, not_rec)
        if p.local_daily_modelled.is_file()
        else None
    )
    homogenised = (
        ss.load_local_daily_homogenised(p.local_daily_homogenised)
        if p.local_daily_homogenised.is_file()
        else None
    )
    homog_params = (
        ss.load_homogenisation_params(p.pipeline_config) if p.pipeline_config.is_file() else None
    )
    monthly = ss.load_local_monthly(p.local_monthly)
    orig = (
        ss.load_original_entered(p.local_original_entered)
        if p.local_original_entered.is_file()
        else {}
    )
    om = (
        ec.clip_open_meteo(ss.load_open_meteo(p.open_meteo, start_date=ss.UI_START_DATE))
        if p.open_meteo.is_file()
        else pd.DataFrame()
    )
    station_notes = ss.load_optional_notes(p.station_history)
    uk_notes = ss.load_optional_notes(p.uk_milestones)

    merged_obs = ss.build_merged_daily(
        daily, filled, om, modelled_df=modelled, use_modelled_gaps=False
    )
    merged_mod = ss.build_merged_daily(
        daily, filled, om, modelled_df=modelled, use_modelled_gaps=True
    )

    has_homog = homogenised is not None and not homogenised.empty
    homog_obs = (
        ss.build_homogenised_daily_overlay(
            merged_obs, homogenised, om_df=om, homog_params=homog_params, use_modelled_gaps=False
        )
        if has_homog
        else None
    )
    homog_mod = (
        ss.build_homogenised_daily_overlay(
            merged_mod, homogenised, om_df=om, homog_params=homog_params, use_modelled_gaps=True
        )
        if has_homog
        else None
    )
    homog_observed_only = (
        ss.build_homogenised_daily_overlay(daily, homogenised, use_modelled_gaps=False)
        if has_homog
        else None
    )
    homog_monthly = (
        ss.build_homogenised_monthly(homog_observed_only, monthly)
        if (has_homog and homog_observed_only is not None)
        else None
    )
    return {
        "metadata": metadata,
        "not_rec": sorted(not_rec),
        "daily": daily,
        "modelled": modelled,
        "homogenised": homogenised,
        "homog_params": homog_params,
        "has_homog": has_homog,
        "monthly": monthly,
        "orig": orig,
        "om": om,
        "notes": station_notes + uk_notes,
        "merged_obs": merged_obs,
        "merged_mod": merged_mod,
        "homog_obs": homog_obs,
        "homog_mod": homog_mod,
        "homog_observed_only": homog_observed_only,
        "homog_monthly": homog_monthly,
    }


def _date_idx(d: date, d0: date = EPOCH_DATE) -> int:
    return (d - d0).days


def _encode_rank_hist(series: pd.Series, decimals: int) -> list[list[float | int]]:
    """Encode a valid numeric Series as sorted parallel arrays [values, counts]."""
    valid = pd.to_numeric(series, errors="coerce").dropna().to_numpy(dtype=float)
    valid = valid[np.isfinite(valid)]
    if valid.size == 0:
        return [[], []]
    rounded = np.round(valid, decimals)
    rounded[rounded == 0.0] = 0.0
    vals, counts = np.unique(rounded, return_counts=True)
    return [[float(v) for v in vals], [int(c) for c in counts]]


def _build_meta(src: dict[str, Any], d0: date) -> tuple[dict[str, Any], dict[str, int]]:
    daily = src["daily"]
    om = src["om"]
    min_date = daily["date"].min().date()
    max_date = daily["date"].max().date()
    om_max_date = om["date"].max().date() if not om.empty else None
    counts = ec.compute_local_archive_counts(daily)
    spans = rc.find_away_spans(src["merged_obs"])

    sky_values: list[str] = []
    if not om.empty and "summary" in om.columns:
        sky_values = sorted({ec.clean_text(v) for v in om["summary"].dropna() if ec.clean_text(v)})
    sky_map = {s: idx for idx, s in enumerate(sky_values)}

    guide_md = ec.load_user_guide()
    guide_html = render_markdown_safe(guide_md) if guide_md else ""
    guide_annexes: list[dict[str, str]] = []
    for entry in ec.METHODOLOGICAL_ANNEXES:
        annex_md = ec.load_doc_markdown(entry["filename"])
        if annex_md:
            guide_annexes.append(
                {
                    "id": entry["id"],
                    "title": entry["title"],
                    "summary_label": entry["summary_label"],
                    "html": render_markdown_safe(annex_md),
                }
            )

    meta = {
        "d0": d0.isoformat(),
        "min_date": min_date.isoformat(),
        "max_date": max_date.isoformat(),
        "min_year": int(min_date.year),
        "max_year": int(max_date.year),
        "n_days": int(len(daily)),
        "logged_days": ec.count_logged_days(src["merged_obs"]),
        "archive_counts": list(counts) if counts is not None else None,
        "open_meteo_max_date": om_max_date.isoformat() if om_max_date else None,
        "has_homog_data": bool(src["has_homog"]),
        "homog_window": [ec.HOMOG_ADJUST_START.isoformat(), ec.HOMOG_ADJUST_END.isoformat()],
        "baseline": [rc.BASELINE_START_YEAR, rc.BASELINE_END_YEAR],
        "shift_marker_year": rc.SHIFT_MARKER_YEAR,
        "wet_day_threshold_mm": rc.WET_DAY_THRESHOLD_MM,
        "precip_not_recorded_months": src["not_rec"],
        "model_gaps_notice": ec.MODEL_GAPS_ON_NOTICE,
        "open_meteo_url": ec.OPEN_METEO_URL,
        "cc_by_4_url": ec.CC_BY_4_URL,
        "month_names_long": list(rc.MONTH_NAMES_LONG),
        "month_names_short": list(rc.MONTH_NAMES_SHORT),
        "weekday_names": list(rc.WEEKDAY_NAMES),
        "ui_rain_colorscale": ec.UI_RAIN_COLORSCALE,
        "missing_cell_bg": ec.MISSING_CELL_BG,
        "trailing_mean_color": ec.TRAILING_MEAN_COLOR,
        "open_meteo_overlay_color": ec.OPEN_METEO_OVERLAY_COLOR,
        "local_metrics": rc.METRIC_SPECS["garden"],
        "om_metrics": rc.METRIC_SPECS["open_meteo"],
        "sky_vocab": sky_values,
        "away_spans": [
            [s.start_date.isoformat(), s.end_date.isoformat(), int(s.days)] for s in spans
        ],
        "notes": src["notes"],
        "quirks": [
            {
                "period": "Jul–Sep 1981",
                "note": (
                    "Copper rain gauge not yet recording; excluded from rainfall totals, "
                    "records, and dry spells."
                ),
            },
            {
                "period": "2004–2005",
                "note": (
                    "Step shift in night-time minimums (~−2.0 °C) and surge in trace days "
                    "(likely screen or gauge change)."
                ),
            },
            {
                "period": "Holiday spans",
                "note": (
                    "Repeat=TRUE anchor rows hold combined multi-day max/min and are "
                    "excluded from single-day averages."
                ),
            },
            {
                "period": "~2017",
                "note": (
                    "Open-Meteo transitioned from ERA5 (~25 km) to IFS (~9 km) grid resolution."
                ),
            },
        ],
        "user_guide_html": guide_html,
        "guide_annexes": guide_annexes,
    }
    return meta, sky_map


def _build_daily_core(src: dict[str, Any], d0: date) -> dict[str, Any]:
    obs = src["merged_obs"].sort_values("date").reset_index(drop=True)
    hobs = (
        src["homog_obs"].sort_values("date").reset_index(drop=True)
        if src["homog_obs"] is not None
        else None
    )
    flags: list[int] = []
    qc_s = obs["qc_flag"].fillna("").astype(str)
    ps_s = obs["parse_status"].fillna("").astype(str)
    for tr, rp, nr, qc, ps in zip(
        obs["is_trace"].eq(True),
        obs["is_repeat"].eq(True),
        obs["is_precip_not_recorded"].eq(True),
        qc_s,
        ps_s,
    ):
        f = 0
        if tr:
            f |= 1
        if rp:
            f |= 2
        if nr:
            f |= 4
        if "temp_swapped" in qc:
            f |= 8
        if "omitted_row" in qc or ps == "missing_source_date":
            f |= 16
        if "value_override_" in ps:
            f |= 32
        flags.append(f)

    return {
        "d0": d0.isoformat(),
        "n": int(len(obs)),
        "tx": [_r(v, 2) for v in obs["temp_max_c"]],
        "tn": [_r(v, 2) for v in obs["temp_min_c"]],
        "tm": [_r(v, 2) for v in obs["temp_midrange_c"]],
        "p": [_r(v, 2) for v in obs["precip_mm"]],
        "f": flags,
        "tn_h": [_r(v, 2) for v in hobs["temp_min_c"]] if hobs is not None else None,
        "tm_h": [_r(v, 2) for v in hobs["temp_midrange_c"]] if hobs is not None else None,
    }


def _build_daily_modelled(src: dict[str, Any], d0: date) -> dict[str, Any]:
    obs = src["merged_obs"].sort_values("date").reset_index(drop=True)
    mod = src["merged_mod"].sort_values("date").reset_index(drop=True)
    hmod = (
        src["homog_mod"].sort_values("date").reset_index(drop=True)
        if src["homog_mod"] is not None
        else None
    )

    diff_mask = mod["is_modelled"].eq(True)
    for col in ("temp_max_c", "temp_min_c", "temp_midrange_c", "precip_mm"):
        a = pd.to_numeric(obs[col], errors="coerce")
        b = pd.to_numeric(mod[col], errors="coerce")
        diff_mask |= (~(a.isna() & b.isna())) & (a.fillna(-9999.0) != b.fillna(-9999.0))
    diff_mask |= obs["is_trace"].eq(True) != mod["is_trace"].eq(True)

    method_vocab: list[str] = []
    method_map: dict[str, int] = {}

    def _m_id(raw: Any) -> int:
        lbl = rc.format_modelled_label(ec.clean_text(raw))
        if lbl not in method_map:
            method_map[lbl] = len(method_vocab)
            method_vocab.append(lbl)
        return method_map[lbl]

    rows: list[list[Any]] = []
    for idx in mod.index[diff_mask]:
        r = mod.loc[idx]
        mf = 0
        if bool(r["is_trace"]):
            mf |= 1
        if bool(r["is_modelled"]):
            mf |= 2
        if bool(r["is_tmax_modelled"]):
            mf |= 4
        if bool(r["is_tmin_modelled"]):
            mf |= 8
        if bool(r["is_precip_modelled"]):
            mf |= 16
        tn_h = _r(hmod.loc[idx, "temp_min_c"], 2) if hmod is not None else None
        tm_h = _r(hmod.loc[idx, "temp_midrange_c"], 2) if hmod is not None else None
        day_offset = _date_idx(r["date"].date(), d0)
        rows.append(
            [
                day_offset,
                _r(r["temp_max_c"], 2),
                _r(r["temp_min_c"], 2),
                _r(r["temp_midrange_c"], 2),
                _r(r["precip_mm"], 2),
                mf,
                tn_h,
                tm_h,
                [
                    _m_id(r.get("tmax_model_method")),
                    _m_id(r.get("tmin_model_method")),
                    _m_id(r.get("precip_model_method")),
                ],
            ]
        )
    return {"method_vocab": method_vocab, "rows": rows}


def _build_daily_orig_imperial(src: dict[str, Any]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for iso, rec in sorted(src["orig"].items()):
        tmax = str(rec.get("temp_max") or "").strip()
        tmin = str(rec.get("temp_min") or "").strip()
        rain = str(rec.get("rainfall") or "").strip()
        if tmax or tmin or rain:
            out[iso] = [tmax, tmin, rain]
    return out


def _build_om_context(src: dict[str, Any], d0: date, sky_map: dict[str, int]) -> dict[str, Any]:
    om = src["om"].sort_values("date").reset_index(drop=True)
    obs = src["merged_obs"]
    monthly_ctx: dict[str, list[float | int | None]] = {}
    for (y, m), grp in obs.groupby(["year", "month"]):
        ym = f"{int(y)}-{int(m):02d}"
        sun = (
            grp["om_sunshine_hours"].sum(min_count=1)
            if "om_sunshine_hours" in grp.columns
            else np.nan
        )
        gust = (
            grp["om_wind_gusts_max_kmh"].max() if "om_wind_gusts_max_kmh" in grp.columns else np.nan
        )
        cloud = (
            grp["om_cloud_cover_mean_pct"].mean()
            if "om_cloud_cover_mean_pct" in grp.columns
            else np.nan
        )
        snow = grp["om_snowfall_cm"].sum(min_count=1) if "om_snowfall_cm" in grp.columns else np.nan
        if (
            pd.notna(sun)
            or pd.notna(gust)
            or pd.notna(cloud)
            or (pd.notna(snow) and float(snow) > 0)
        ):
            monthly_ctx[ym] = [
                _r(sun, 1) if pd.notna(sun) else None,
                _r(gust, 1) if pd.notna(gust) else None,
                _r(cloud, 1) if pd.notna(cloud) else None,
                _r(snow, 1) if (pd.notna(snow) and float(snow) > 0.0) else None,
            ]

    spans = rc.find_away_spans(obs)
    away_indices: set[int] = set()
    for sp in spans:
        for d in sp.dates:
            away_indices.add(_date_idx(d, d0))

    away_days: dict[str, list[Any]] = {}
    if away_indices and {"om_temp_max_c", "om_temp_min_c", "om_precip_mm", "om_summary"}.issubset(
        obs.columns
    ):
        for _, r in obs.iterrows():
            idx = _date_idx(r["date"].date(), d0)
            if idx not in away_indices:
                continue
            sky = ec.clean_text(r.get("om_summary"))
            away_days[str(idx)] = [
                _r(r.get("om_temp_max_c"), 1),
                _r(r.get("om_temp_min_c"), 1),
                _r(r.get("om_precip_mm"), 1),
                sky_map.get(sky, -1),
            ]

    return {
        "p_d0": om["date"].min().date().isoformat() if not om.empty else d0.isoformat(),
        "p": [_r(v, 1) for v in om["precip_mm"]] if not om.empty else [],
        "monthly": monthly_ctx,
        "away_days": away_days,
    }


def _pack_rank_pair(info: dict[str, Any]) -> list[Any]:
    same = info.get("same_month") or {}
    overall = info.get("all_time") or {}
    return [
        bool(info.get("eligible")),
        same.get("rank_high"),
        same.get("rank_low"),
        same.get("n"),
        overall.get("rank_high"),
        overall.get("rank_low"),
        overall.get("n"),
    ]


def _build_monthly(src: dict[str, Any]) -> dict[str, Any]:
    monthly = src["monthly"].sort_values(["year", "month"]).reset_index(drop=True)
    merged_obs = src["merged_obs"]
    merged_mod = src["merged_mod"]
    not_rec_set = set(src["not_rec"])

    baselines_raw = rc.compute_monthly_baselines(monthly, merged_obs, use_gap_fill=False)
    baselines: dict[str, list[Any]] = {}
    for m in range(1, 13):
        bm = baselines_raw[m]
        baselines[str(m)] = [
            _r(bm.get("temp_mid_mean_c"), 3),
            _r(bm.get("precip_mean_mm"), 3),
            int(bm.get("temp_valid_years") or 0),
            str(bm.get("low_year_count_note") or ""),
        ]

    obs_by_ym = {k: g for k, g in merged_obs.groupby(["year", "month"], sort=False)}
    mod_by_ym = {k: g for k, g in merged_mod.groupby(["year", "month"], sort=False)}
    empty_df = merged_obs.iloc[0:0]

    rows: list[list[Any]] = []
    ranks: dict[str, dict[str, list[Any]]] = {}
    kpis: dict[str, dict[str, dict[str, Any]]] = {"obs": {}, "mod": {}}
    for _, r in monthly.iterrows():
        y, m = int(r["year"]), int(r["month"])
        ym = str(r["year_month"])
        rows.append(
            [
                y,
                m,
                bool(r["passes_temp_gate"]),
                bool(r["passes_precip_gate"]),
                _r(r.get("temp_midrange_mean_c"), 2),
                _r(r.get("precip_sum_mm"), 2),
                _ri(r.get("wet_days_ge_1mm")),
                _ri(r.get("light_rain_days_lt_1mm")),
                _ri(r.get("trace_days")),
                _ri(r.get("dry_zero_days")),
                _ri(r.get("frost_days_le_0c")),
            ]
        )
        mr = rc.compute_month_ranks_full(y, m, monthly)
        ranks[ym] = {
            "precip_sum_mm": _pack_rank_pair(mr["precip_sum_mm"]),
            "temp_midrange_mean_c": _pack_rank_pair(mr["temp_midrange_mean_c"]),
        }

        temp_ok = bool(r["passes_temp_gate"])
        is_not_rec_month = ym in not_rec_set
        rain_ok = (not is_not_rec_month) and bool(r["passes_precip_gate"])
        for mode_key, by_ym, use_mod in (("obs", obs_by_ym, False), ("mod", mod_by_ym, True)):
            mdf = by_ym.get((y, m), empty_df)
            mt = mdf[rc.single_day_valid_temp_mask(mdf, use_gap_fill=False)]
            mt_max_ext = mdf[
                rc.temp_extreme_valid_mask(mdf, use_modelled_gaps=use_mod, metric="temp_max_c")
            ]
            mt_min_ext = mdf[
                rc.temp_extreme_valid_mask(mdf, use_modelled_gaps=use_mod, metric="temp_min_c")
            ]
            mp = mdf[~mdf["is_precip_not_recorded"].astype(bool)]
            avg_mid = (
                float(mt["temp_midrange_c"].mean())
                if (temp_ok and mt["temp_midrange_c"].notna().any())
                else None
            )
            rain_sum = (
                float(mp["precip_mm"].sum(min_count=1))
                if (rain_ok and mp["precip_mm"].notna().any())
                else None
            )
            t_hi, t_hi_sub, _, _ = ec.extract_extreme_dates(mt_max_ext, short_no_year=True)
            _, _, t_lo, t_lo_sub = ec.extract_extreme_dates(mt_min_ext, short_no_year=True)
            hi_min, hi_min_sub = ec.extract_extreme_with_ties(
                mt_min_ext, "temp_min_c", ascending=False, short_no_year=True
            )
            lo_max, lo_max_sub = ec.extract_extreme_with_ties(
                mt_max_ext, "temp_max_c", ascending=True, short_no_year=True
            )
            wet_max, wet_max_sub = ec.extract_wettest_day(
                mdf,
                use_gap_fill=False,
                use_modelled_gaps=use_mod,
                short_no_year=True,
                period_label="month",
                is_not_recorded=is_not_rec_month,
            )
            buckets = ec.compute_month_rain_buckets(mp) if rain_ok else None
            frost_d = (
                int((mt["temp_min_c"].dropna() <= 0.0).sum())
                if (temp_ok and mt["temp_min_c"].notna().any())
                else None
            )
            kpis[mode_key][ym] = {
                "temp_ok": temp_ok,
                "rain_ok": rain_ok,
                "not_rec": is_not_rec_month,
                "avg_mid": _r(avg_mid, 2),
                "rain_sum": _r(rain_sum, 2),
                "t_hi": _r(t_hi, 1),
                "t_hi_sub": t_hi_sub,
                "t_lo": _r(t_lo, 1),
                "t_lo_sub": t_lo_sub,
                "hi_min": _r(hi_min, 1),
                "hi_min_sub": hi_min_sub,
                "lo_max": _r(lo_max, 1),
                "lo_max_sub": lo_max_sub,
                "wet_max": _r(wet_max, 1),
                "wet_max_sub": wet_max_sub,
                "buckets": [buckets["wet"], buckets["light"], buckets["trace"], buckets["dry"]]
                if buckets
                else None,
                "frost_d": frost_d,
            }

    return {"rows": rows, "baselines": baselines, "ranks": ranks, "kpis": kpis}


def _pack_annual_local(ann_df: pd.DataFrame) -> dict[str, Any]:
    df = ann_df.sort_values("year").reset_index(drop=True)
    mid_gated = df["temp_midrange_c"].where(df["passes_temp_year"].astype(bool), np.nan)
    base_mid = mid_gated[
        (df["year"] >= rc.BASELINE_START_YEAR) & (df["year"] <= rc.BASELINE_END_YEAR)
    ].dropna()
    ref_mid_c = float(base_mid.mean()) if not base_mid.empty else None
    anom_c = mid_gated - ref_mid_c if ref_mid_c is not None else pd.Series(np.nan, index=df.index)

    rain_gated = df["precip_mm"].where(df["passes_rain_year"].astype(bool), np.nan)
    base_rain = rain_gated[
        (df["year"] >= rc.BASELINE_START_YEAR) & (df["year"] <= rc.BASELINE_END_YEAR)
    ].dropna()
    ref_rain_mm = float(base_rain.mean()) if not base_rain.empty else None

    def _trail(vals: pd.Series, complete_only: bool = False) -> list[float | None]:
        src_vals = (
            vals.where(df["is_complete_year"].astype(bool), np.nan) if complete_only else vals
        )
        tr = ec.compute_trailing_mean(df["year"], src_vals, window=5)
        return [_r(v, 3) for v in tr]

    frost_gated = df["frost_days"].astype(float).where(df["passes_temp_year"].astype(bool), np.nan)
    wet_gated = df["wet_days"].astype(float).where(df["passes_rain_year"].astype(bool), np.nan)

    return {
        "ref_mid_c": _r(ref_mid_c, 4),
        "ref_rain_mm": _r(ref_rain_mm, 2),
        "year": [int(y) for y in df["year"]],
        "is_complete": [bool(x) for x in df["is_complete_year"]],
        "passes_temp": [bool(x) for x in df["passes_temp_year"]],
        "passes_rain": [bool(x) for x in df["passes_rain_year"]],
        "temp_mid": [_r(v, 3) for v in df["temp_midrange_c"]],
        "anom_c": [_r(v, 3) for v in anom_c],
        "anom_trail_c": _trail(anom_c),
        "temp_max": [_r(v, 1) for v in df["temp_max_c"]],
        "temp_max_trail": _trail(df["temp_max_c"].astype(float), complete_only=True),
        "temp_min": [_r(v, 2) for v in df["temp_min_c"]],
        "temp_min_trail": _trail(df["temp_min_c"].astype(float), complete_only=True),
        "frost": [_ri(v) for v in df["frost_days"]],
        "frost_trail": _trail(frost_gated),
        "precip": [_r(v, 2) for v in df["precip_mm"]],
        "precip_trail": _trail(rain_gated),
        "precip_max": [_r(v, 1) for v in df["precip_max_mm"]],
        "precip_max_trail": _trail(df["precip_max_mm"].astype(float), complete_only=True),
        "wet_days": [_ri(v) for v in df["wet_days"]],
        "wet_days_trail": _trail(wet_gated),
    }


def _pack_annual_om(om: pd.DataFrame, max_year: int) -> dict[str, Any]:
    om_max_yr = max(max_year, 2026) if max_year < 2026 else max_year
    om_clip = ec.clip_open_meteo(om, min_year=ec.OPEN_METEO_MIN_YEAR, max_year=om_max_yr)
    s = ec.compute_om_annual_summary(om_clip, min_year=ec.OPEN_METEO_MIN_YEAR, max_year=om_max_yr)
    anom = ec.compute_om_annual_anomalies(
        om_clip, min_year=ec.OPEN_METEO_MIN_YEAR, max_year=om_max_yr
    )
    base_mid = anom[
        (anom["year"] >= rc.BASELINE_START_YEAR) & (anom["year"] <= rc.BASELINE_END_YEAR)
    ]["mean"].dropna()
    ref_mid_c = float(base_mid.mean()) if not base_mid.empty else None
    rain_gated = s["precip_mm"].where(s["passes_rain_year"].astype(bool), np.nan)
    base_rain = rain_gated[
        (s["year"] >= rc.BASELINE_START_YEAR) & (s["year"] <= rc.BASELINE_END_YEAR)
    ].dropna()
    ref_rain_mm = float(base_rain.mean()) if not base_rain.empty else None

    def _trail(vals: pd.Series, complete_only: bool = False) -> list[float | None]:
        src_vals = vals.where(s["is_complete_year"].astype(bool), np.nan) if complete_only else vals
        tr = ec.compute_trailing_mean(s["year"], src_vals, window=5)
        return [_r(v, 3) for v in tr]

    frost_gated = s["frost_days"].astype(float).where(s["passes_temp_year"].astype(bool), np.nan)
    wet_gated = s["wet_days"].astype(float).where(s["passes_rain_year"].astype(bool), np.nan)

    return {
        "ref_mid_c": _r(ref_mid_c, 4),
        "ref_rain_mm": _r(ref_rain_mm, 2),
        "year": [int(y) for y in s["year"]],
        "is_complete": [bool(x) for x in s["is_complete_year"]],
        "passes_temp": [bool(x) for x in s["passes_temp_year"]],
        "passes_rain": [bool(x) for x in s["passes_rain_year"]],
        "temp_mean": [_r(v, 3) for v in s["temp_mean_c"]],
        "anom_c": [_r(v, 3) for v in anom["anomaly_c"]],
        "anom_trail_c": _trail(anom["anomaly_c"]),
        "temp_max": [_r(v, 1) for v in s["temp_max_c"]],
        "temp_max_trail": _trail(s["temp_max_c"].astype(float), complete_only=True),
        "temp_min": [_r(v, 2) for v in s["temp_min_c"]],
        "temp_min_trail": _trail(s["temp_min_c"].astype(float), complete_only=True),
        "frost": [_ri(v) for v in s["frost_days"]],
        "frost_trail": _trail(frost_gated),
        "precip": [_r(v, 2) for v in s["precip_mm"]],
        "precip_trail": _trail(rain_gated),
        "precip_max": [_r(v, 1) for v in s["precip_max_mm"]],
        "precip_max_trail": _trail(s["precip_max_mm"].astype(float), complete_only=True),
        "wet_days": [_ri(v) for v in s["wet_days"]],
        "wet_days_trail": _trail(wet_gated),
    }


def _build_annual(src: dict[str, Any]) -> tuple[dict[str, Any], dict[str, pd.DataFrame]]:
    monthly = src["monthly"]
    obs = src["merged_obs"]
    mod = src["merged_mod"]
    hobs = src["homog_obs"]
    hmod = src["homog_mod"]

    ann_obs = ec.enrich_local_annual_summary(
        rc.compute_annual_summary(obs, monthly, use_modelled_gaps=False), obs, use_gap_fill=False
    )
    ann_mod = ec.enrich_local_annual_summary(
        rc.compute_annual_summary(mod, monthly, use_modelled_gaps=True),
        mod,
        use_gap_fill=False,
        use_modelled_gaps=True,
    )
    ann_obs_h = (
        ec.enrich_local_annual_summary(
            rc.compute_annual_summary(hobs, monthly, use_modelled_gaps=False),
            hobs,
            use_gap_fill=False,
        )
        if hobs is not None
        else ann_obs
    )
    ann_mod_h = (
        ec.enrich_local_annual_summary(
            rc.compute_annual_summary(hmod, monthly, use_modelled_gaps=True),
            hmod,
            use_gap_fill=False,
            use_modelled_gaps=True,
        )
        if hmod is not None
        else ann_mod
    )

    years = sorted(int(y) for y in obs["year"].unique())
    obs_by_y = {int(k): g for k, g in obs.groupby("year", sort=False)}
    mod_by_y = {int(k): g for k, g in mod.groupby("year", sort=False)}
    ext_masks = {
        "obs": rc.annual_extreme_temp_mask(obs, use_gap_fill=False, use_modelled_gaps=False),
        "mod": rc.annual_extreme_temp_mask(mod, use_gap_fill=False, use_modelled_gaps=True),
    }
    year_kpis: dict[str, dict[str, Any]] = {"obs": {}, "mod": {}}
    year_ranks: dict[str, dict[str, Any]] = {"obs": {}, "mod": {}}
    partial_baselines: dict[str, dict[str, Any]] = {}

    for y in years:
        pb = rc.compute_partial_year_baseline(obs, y, use_gap_fill=False)
        if pb.get("is_partial"):
            s_d, e_d = pb["start_date"], pb["end_date"]
            s_txt = (
                rc.format_day_month(s_d.month, s_d.day, short_month=True)
                if s_d.year == e_d.year
                else rc.format_uk_date_short(s_d)
            )
            e_txt = rc.format_uk_date_short(e_d)
            partial_baselines[str(y)] = {
                "is_partial": True,
                "s_txt": s_txt,
                "e_txt": e_txt,
                "temp_mid_mean_c": _r(pb.get("temp_mid_mean_c"), 3),
                "precip_sum_mm": _r(pb.get("precip_sum_mm"), 2),
                "logged_days": ec.count_logged_days(obs_by_y[y]),
            }

        for mode_key, frame, by_y, use_mod in (
            ("obs", obs, obs_by_y, False),
            ("mod", mod, mod_by_y, True),
        ):
            ydf = by_y[y]
            yt = ydf[rc.single_day_valid_temp_mask(ydf, use_gap_fill=False)]
            yt_ext = ydf[ext_masks[mode_key].reindex(ydf.index, fill_value=False)]
            yp = ydf[~ydf["is_precip_not_recorded"].astype(bool)]

            mid_avg = (
                float(yt["temp_midrange_c"].mean()) if yt["temp_midrange_c"].notna().any() else None
            )
            t_max, t_max_sub, t_min, t_min_sub = ec.extract_extreme_dates(
                yt_ext, short_no_year=False
            )
            hi_min, hi_min_sub = ec.extract_extreme_with_ties(
                ec.collapse_repeat_ties(yt_ext, "temp_min_c", use_modelled_gaps=use_mod),
                "temp_min_c",
                ascending=False,
                short_no_year=False,
            )
            lo_max, lo_max_sub = ec.extract_extreme_with_ties(
                ec.collapse_repeat_ties(yt_ext, "temp_max_c", use_modelled_gaps=use_mod),
                "temp_max_c",
                ascending=True,
                short_no_year=False,
            )
            wet_max, wet_max_sub = ec.extract_wettest_day(
                ydf,
                use_gap_fill=False,
                use_modelled_gaps=use_mod,
                short_no_year=False,
                period_label="year",
            )
            rain_sum = (
                float(yp["precip_mm"].sum(min_count=1)) if yp["precip_mm"].notna().any() else None
            )
            wet_days = (
                int((yp["precip_mm"].dropna() >= rc.WET_DAY_THRESHOLD_MM).sum())
                if yp["precip_mm"].notna().any()
                else None
            )
            frost_days = (
                int((yt["temp_min_c"].dropna() <= 0.0).sum())
                if yt["temp_min_c"].notna().any()
                else None
            )

            year_kpis[mode_key][str(y)] = {
                "mid_avg": _r(mid_avg, 3),
                "mid_base": _r(pb.get("temp_mid_mean_c"), 3),
                "t_max": _r(t_max, 1),
                "t_max_sub": t_max_sub,
                "t_min": _r(t_min, 1),
                "t_min_sub": t_min_sub,
                "hi_min": _r(hi_min, 1),
                "hi_min_sub": hi_min_sub,
                "lo_max": _r(lo_max, 1),
                "lo_max_sub": lo_max_sub,
                "frost_days": frost_days,
                "rain_sum": _r(rain_sum, 2),
                "rain_base": _r(pb.get("precip_sum_mm"), 2),
                "wet_max": _r(wet_max, 1),
                "wet_max_sub": wet_max_sub,
                "wet_days": wet_days,
            }

            yr = rc.compute_year_ranks(
                y, frame, monthly, use_gap_fill=False, use_modelled_gaps=use_mod
            )
            year_ranks[mode_key][str(y)] = {
                k: [bool(v.get("eligible")), v.get("rank_high"), v.get("rank_low"), v.get("n")]
                for k, v in yr.items()
            }

    # Day-of-year 1991-2020 normals mapped onto leap year 2000 so leap years never shift Mar-Dec.
    leap_cal = pd.date_range("2000-01-01", "2000-12-31", freq="D")

    def _doy_temp_norm(frame: pd.DataFrame) -> dict[str, list[float | None]]:
        base = frame[
            (frame["year"] >= rc.BASELINE_START_YEAR) & (frame["year"] <= rc.BASELINE_END_YEAR)
        ].copy()
        base = base[rc.single_day_valid_temp_mask(base, use_gap_fill=False)]
        base["cal_key"] = list(zip(base["date"].dt.month, base["date"].dt.day))
        g = base.groupby("cal_key")[["temp_max_c", "temp_min_c"]].mean()
        cal_keys = [(d.month, d.day) for d in leap_cal]
        g = g.reindex(cal_keys)
        return {
            "tx": [_r(v, 2) for v in g["temp_max_c"]],
            "tn": [_r(v, 2) for v in g["temp_min_c"]],
        }

    p_base = obs[
        (obs["year"] >= rc.BASELINE_START_YEAR)
        & (obs["year"] <= rc.BASELINE_END_YEAR)
        & (~obs["is_precip_not_recorded"].astype(bool))
    ].copy()
    p_base["cal_key"] = list(zip(p_base["date"].dt.month, p_base["date"].dt.day))
    cal_keys = [(d.month, d.day) for d in leap_cal]
    p_cum_norm = p_base.groupby("cal_key")["precip_mm"].mean().reindex(cal_keys).cumsum()

    def _cy_records(ann_df: pd.DataFrame) -> list[dict[str, Any]]:
        tiles = ec.compute_complete_year_records(ann_df, source="garden", imperial=False)
        out: list[dict[str, Any]] = []
        t_ok = ann_df[ann_df["passes_temp_year"].astype(bool)]
        p_ok = ann_df[ann_df["passes_rain_year"].astype(bool)]
        specs = [
            (t_ok, "temp_midrange_c", "Warmest year", False, "temp"),
            (t_ok, "temp_midrange_c", "Coldest year", True, "temp"),
            (p_ok, "precip_mm", "Wettest year", False, "rain"),
            (p_ok, "precip_mm", "Driest year", True, "rain"),
            (t_ok, "frost_days", "Most frost days", False, "days"),
            (p_ok, "wet_days", "Most wet days", False, "days"),
        ]
        assert len(tiles) == len(specs)
        for df_s, col, label, asc, kind in specs:
            sub = df_s.dropna(subset=[col]).sort_values(col, ascending=asc).head(1)
            if sub.empty:
                out.append({"label": label, "value": None, "year": None, "kind": kind})
            else:
                r = sub.iloc[0]
                out.append(
                    {
                        "label": label,
                        "value": _r(r[col], 3 if kind == "temp" else (2 if kind == "rain" else 0)),
                        "year": int(r["year"]),
                        "kind": kind,
                    }
                )
        return out

    payload = {
        "local_obs": _pack_annual_local(ann_obs),
        "local_obs_homog": _pack_annual_local(ann_obs_h),
        "local_mod": _pack_annual_local(ann_mod),
        "local_mod_homog": _pack_annual_local(ann_mod_h),
        "om": _pack_annual_om(src["om"], max(years)),
        "year_kpis": year_kpis,
        "year_ranks": year_ranks,
        "partial_baselines": partial_baselines,
        "complete_year_records": {
            "obs": _cy_records(ann_obs),
            "mod": _cy_records(ann_mod),
        },
        "doy_normals": {
            "temp_obs": _doy_temp_norm(obs),
            "temp_homog": _doy_temp_norm(hobs if hobs is not None else obs),
            "rain_cum_mm": [_r(v, 2) for v in p_cum_norm],
        },
    }
    return payload, {"obs": ann_obs, "mod": ann_mod, "obs_h": ann_obs_h, "mod_h": ann_mod_h}


def _build_overview(src: dict[str, Any], anns: dict[str, pd.DataFrame]) -> dict[str, Any]:
    monthly = src["monthly"]
    kpis: dict[str, dict[str, Any]] = {}
    top_tens: dict[str, dict[str, dict[str, list[dict[str, Any]]]]] = {}

    for mode_key, frame, use_mod in (
        ("obs", src["merged_obs"], False),
        ("mod", src["merged_mod"], True),
    ):
        ann = anns[mode_key]
        t_ext_max = frame[
            rc.temp_extreme_valid_mask(frame, use_modelled_gaps=use_mod, metric="temp_max_c")
        ]
        t_ext_min = frame[
            rc.temp_extreme_valid_mask(frame, use_modelled_gaps=use_mod, metric="temp_min_c")
        ]
        p_valid = frame[rc.rain_record_valid_mask(frame, use_modelled_gaps=use_mod)]
        complete_rain = ann[ann["passes_rain_year"].astype(bool)]["precip_mm"].dropna()
        warm = (
            t_ext_max.dropna(subset=["temp_max_c"])
            .sort_values("temp_max_c", ascending=False)
            .head(1)
        )
        cold = (
            t_ext_min.dropna(subset=["temp_min_c"])
            .sort_values("temp_min_c", ascending=True)
            .head(1)
        )
        wet = p_valid.dropna(subset=["precip_mm"]).sort_values("precip_mm", ascending=False).head(1)
        wet_is_mod = bool(
            not wet.empty and use_mod and bool(wet.iloc[0].get("is_precip_modelled", False))
        )
        kpis[mode_key] = {
            "logged_days": ec.count_logged_days(frame),
            "total_days": int(len(frame)),
            "max_date": frame["date"].max().date().isoformat(),
            "warm_c": _r(warm.iloc[0]["temp_max_c"], 1) if not warm.empty else None,
            "warm_sub": rc.format_uk_date_short(warm.iloc[0]["date"]) if not warm.empty else "",
            "cold_c": _r(cold.iloc[0]["temp_min_c"], 1) if not cold.empty else None,
            "cold_sub": rc.format_uk_date_short(cold.iloc[0]["date"]) if not cold.empty else "",
            "wet_mm": _r(wet.iloc[0]["precip_mm"], 1) if not wet.empty else None,
            "wet_sub": rc.format_uk_date_short(wet.iloc[0]["date"]) if not wet.empty else "",
            "wet_is_mod": wet_is_mod,
            "mean_ann_rain_mm": _r(complete_rain.mean(), 2) if not complete_rain.empty else None,
            "n_complete_rain_years": int(len(complete_rain)),
        }

        tt_mode: dict[str, dict[str, list[dict[str, Any]]]] = {}
        for level in ("days", "months", "years"):
            tt_level: dict[str, list[dict[str, Any]]] = {}
            for cat in ("warmest", "coldest", "wettest"):
                if cat == "warmest":
                    metric_key = "temp_midrange_c" if level == "years" else "temp_max_c"
                    asc = False
                elif cat == "coldest":
                    metric_key = "temp_midrange_c" if level == "years" else "temp_min_c"
                    asc = True
                else:
                    metric_key, asc = "precip_mm", False
                recs = rc.compute_top_records(
                    frame,
                    monthly,
                    level=level,  # type: ignore[arg-type]
                    metric=metric_key,
                    ascending=asc,
                    top_n=10,
                    use_modelled_gaps=use_mod,
                )
                packed: list[dict[str, Any]] = []
                for rec in recs:
                    entry: dict[str, Any] = {
                        "rank": int(rec["rank"]),
                        "label": str(rec["label"]),
                        "value": _r(
                            rec["value"], 2 if (cat == "wettest" or level != "days") else 1
                        ),
                        "is_modelled": bool(rec.get("is_modelled", False)),
                    }
                    if level == "days":
                        entry["date"] = rec["date"].isoformat()
                    elif level == "months":
                        entry["year"] = int(rec["year"])
                        entry["month"] = int(rec["month"])
                    else:
                        entry["year"] = int(rec["year"])
                    packed.append(entry)
                tt_level[cat] = packed
            tt_mode[level] = tt_level
        top_tens[mode_key] = tt_mode

    return {"kpis": kpis, "top_tens": top_tens}


def _pack_matrix(matrix: pd.DataFrame, decimals: int) -> dict[str, Any]:
    years = [int(y) for y in matrix.index]
    z = [[_r(v, decimals) for v in row] for row in matrix.to_numpy(dtype=float)]
    return {"years": years, "z": z}


def _build_heatmaps(src: dict[str, Any]) -> dict[str, Any]:
    monthly = src["monthly"]
    hm_monthly = src["homog_monthly"] if src["homog_monthly"] is not None else monthly
    obs = src["merged_obs"]
    mod = src["merged_mod"]
    hobs = src["homog_obs"] if src["homog_obs"] is not None else obs
    hmod = src["homog_mod"] if src["homog_mod"] is not None else mod

    def _mat(
        daily_df: pd.DataFrame, mon_df: pd.DataFrame, col: str, use_mod: bool
    ) -> dict[str, Any]:
        mat, _, dec, _ = ec.compute_garden_heatmap_matrix(
            daily_df, mon_df, col, imperial=False, use_modelled_gaps=use_mod
        )
        return _pack_matrix(mat, 2 if col in {"temp_midrange_c", "precip_mm"} else dec)

    local: dict[str, dict[str, Any]] = {
        "temp_max_c_obs": _mat(obs, monthly, "temp_max_c", False),
        "temp_max_c_mod": _mat(mod, monthly, "temp_max_c", True),
        "temp_min_c_obs": _mat(obs, monthly, "temp_min_c", False),
        "temp_min_c_mod": _mat(mod, monthly, "temp_min_c", True),
        "temp_min_c_obs_homog": _mat(hobs, monthly, "temp_min_c", False),
        "temp_min_c_mod_homog": _mat(hmod, monthly, "temp_min_c", True),
        "temp_midrange_c": _mat(obs, monthly, "temp_midrange_c", False),
        "temp_midrange_c_homog": _mat(obs, hm_monthly, "temp_midrange_c", False),
        "precip_mm": _mat(obs, monthly, "precip_mm", False),
        "wet_days_ge_1mm": _mat(obs, monthly, "wet_days_ge_1mm", False),
        "frost_days_le_0c": _mat(obs, monthly, "frost_days_le_0c", False),
        "frost_days_le_0c_homog": _mat(obs, hm_monthly, "frost_days_le_0c", False),
        "trace_days": _mat(obs, monthly, "trace_days", False),
    }

    local_max_year = int(obs["year"].max())
    om_max_yr = max(local_max_year, 2026) if local_max_year < 2026 else local_max_year
    om_clip = ec.clip_open_meteo(src["om"], min_year=ec.OPEN_METEO_MIN_YEAR, max_year=om_max_yr)
    om_mats: dict[str, dict[str, Any]] = {}
    for col, spec in rc.METRIC_SPECS["open_meteo"].items():
        if om_clip.empty or "year" not in om_clip.columns or "month" not in om_clip.columns:
            om_mats[col] = {"years": [], "z": []}
            continue
        tmp = om_clip.groupby(["year", "month"])[col].agg(spec["agg"]).reset_index()
        mat = tmp.pivot(index="year", columns="month", values=col).reindex(columns=range(1, 13))
        om_mats[col] = _pack_matrix(
            mat, 2 if spec["kind"] == "rain" else max(1, int(spec["decimals"]))
        )

    # Archive quantiles for Year daily calendar "Fixed archive scale" checkbox.
    def _q_bounds(df: pd.DataFrame) -> dict[str, list[float | None]]:
        out: dict[str, list[float | None]] = {}
        for col in ("precip_mm", "temp_max_c", "temp_min_c", "temp_midrange_c"):
            s = pd.to_numeric(df[col], errors="coerce").dropna()
            if s.empty:
                out[col] = [None, None]
            elif col == "precip_mm":
                cap = max(15.0, float(s.quantile(0.98)))
                out[col] = [0.0, _r(cap, 2)]
            else:
                out[col] = [_r(s.quantile(0.01), 2), _r(s.quantile(0.99), 2)]
        return out

    return {
        "local": local,
        "om": om_mats,
        "cal_scales": {
            "obs": _q_bounds(obs),
            "obs_homog": _q_bounds(hobs),
            "mod": _q_bounds(mod),
            "mod_homog": _q_bounds(hmod),
        },
    }


def _pack_record_trends(res: rt.RecordTrendsResult) -> dict[str, Any]:
    roll = res.rolling.sort_values("year") if not res.rolling.empty else pd.DataFrame()
    dec_df = rt.build_decade_summary_table(res.decades)
    cols = ["Decade", "Warm", "Cold", "Wet", "Dry"]
    dec_rows = (
        [[str(r.get(c, "—")) for c in cols] for _, r in dec_df.iterrows()]
        if not dec_df.empty
        else []
    )
    return {
        "rolling": {
            "year": [int(y) for y in roll["year"]] if not roll.empty else [],
            "warm": [_r(v, 3) for v in roll["warm_rolling_index"]] if not roll.empty else [],
            "cold": [_r(v, 3) for v in roll["cold_rolling_index"]] if not roll.empty else [],
            "wet": [_r(v, 3) for v in roll["wet_rolling_index"]] if not roll.empty else [],
            "dry": [_r(v, 3) for v in roll["dry_rolling_index"]] if not roll.empty else [],
        },
        "decades": dec_rows,
    }


def _build_trends_records(src: dict[str, Any]) -> dict[str, Any]:
    monthly = src["monthly"]
    daily = src["daily"]
    h_obs = src["homog_observed_only"]
    h_mon = src["homog_monthly"]
    local_max_year = int(daily["year"].max())
    om_max_yr = max(local_max_year, 2026) if local_max_year < 2026 else local_max_year
    om_clip = ec.clip_open_meteo(src["om"], min_year=ec.OPEN_METEO_MIN_YEAR, max_year=om_max_yr)

    res_obs = rt.compute_local_record_trends(
        daily, monthly, precip_not_recorded_months=src["not_rec"]
    )
    res_homog = (
        rt.compute_local_record_trends(h_obs, h_mon, precip_not_recorded_months=src["not_rec"])
        if (h_obs is not None and h_mon is not None)
        else res_obs
    )
    res_om = rt.compute_open_meteo_record_trends(
        om_clip,
        min_year=ec.OPEN_METEO_MIN_YEAR,
        max_year=min(om_max_yr, rt.OPEN_METEO_MAX_YEAR),
        precip_not_recorded_months=src["not_rec"],
    )
    return {
        "local_obs": _pack_record_trends(res_obs),
        "local_homog": _pack_record_trends(res_homog),
        "open_meteo": _pack_record_trends(res_om),
    }


def _pack_spells(spells: list[rc.SpellRecord]) -> list[dict[str, Any]]:
    return [
        {
            "kind": sp.kind,
            "start_date": sp.start_date.isoformat(),
            "end_date": sp.end_date.isoformat(),
            "days": int(sp.days),
            "borders_gap": bool(sp.borders_gap),
            "summary_value": _r(sp.summary_value, 2),
            "trace_days": int(sp.trace_days),
        }
        for sp in spells
    ]


def _build_events(src: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for mode_key, frame, use_mod in (
        ("obs", src["merged_obs"], False),
        ("mod", src["merged_mod"], True),
    ):
        storms = rc.find_biggest_storms(frame, top_n=10, use_modelled_gaps=use_mod)
        out[mode_key] = {
            "dry_trace_on": _pack_spells(
                rc.find_dry_spells(
                    frame, include_trace_as_dry=True, use_modelled_gaps=use_mod, top_n=10
                )
            ),
            "dry_trace_off": _pack_spells(
                rc.find_dry_spells(
                    frame, include_trace_as_dry=False, use_modelled_gaps=use_mod, top_n=10
                )
            ),
            "wet": _pack_spells(
                rc.find_wet_spells(
                    frame, threshold_mm=rc.WET_DAY_THRESHOLD_MM, use_modelled_gaps=use_mod, top_n=10
                )
            ),
            "heatwave": _pack_spells(
                rc.find_temperature_spells(
                    frame, mode="heatwave", top_n=10, use_modelled_gaps=use_mod
                )
            ),
            "cold_snap": _pack_spells(
                rc.find_temperature_spells(
                    frame, mode="cold_snap", top_n=10, use_modelled_gaps=use_mod
                )
            ),
            "frost_run": _pack_spells(
                rc.find_temperature_spells(
                    frame, mode="frost_run", top_n=10, use_modelled_gaps=use_mod
                )
            ),
            "storms": [
                {
                    "rank": int(s["rank"]),
                    "date": s["date"].isoformat(),
                    "label": str(s["label"]),
                    "precip_mm": _r(s["precip_mm"], 1),
                    "gust_kmh": _r(s["gust_kmh"], 1),
                    "pressure_min_hpa": _r(s["pressure_min_hpa"], 0),
                    "is_modelled": bool(s.get("is_modelled", False)),
                }
                for s in storms
            ],
        }
    return out


def _build_day_stats(src: dict[str, Any]) -> dict[str, Any]:
    obs = src["merged_obs"]
    mod = src["merged_mod"]

    baselines: dict[str, list[float | None]] = {}
    otd_kpis: dict[str, dict[str, list[Any]]] = {"obs": {}, "mod": {}}
    for m in range(1, 13):
        dim = 29 if m == 2 else (30 if m in {4, 6, 9, 11} else 31)
        for d in range(1, dim + 1):
            key = f"{m:02d}-{d:02d}"
            b = rc.compute_day_baseline(date(2000, m, d), obs, use_gap_fill=False)
            baselines[key] = [
                _r(b["temp_max_mean_c"], 2),
                _r(b["temp_min_mean_c"], 2),
                _r(b["temp_mid_mean_c"], 2),
                _r(b["precip_mean_mm"], 2),
            ]
            for mode_key, frame, use_mod in (("obs", obs, False), ("mod", mod, True)):
                cohort = frame[(frame["month"] == m) & (frame["day"] == d)]
                ct = cohort[rc.single_day_valid_temp_mask(cohort, use_gap_fill=False)]
                ct_max = cohort[
                    rc.temp_extreme_valid_mask(
                        cohort, use_modelled_gaps=use_mod, metric="temp_max_c"
                    )
                ]
                ct_min = cohort[
                    rc.temp_extreme_valid_mask(
                        cohort, use_modelled_gaps=use_mod, metric="temp_min_c"
                    )
                ]
                cp = cohort[rc.rain_record_valid_mask(cohort, use_modelled_gaps=use_mod)]
                warm = (
                    ct_max.dropna(subset=["temp_max_c"])
                    .sort_values("temp_max_c", ascending=False)
                    .head(1)
                )
                cold = (
                    ct_min.dropna(subset=["temp_min_c"])
                    .sort_values("temp_min_c", ascending=True)
                    .head(1)
                )
                wet = (
                    cp.dropna(subset=["precip_mm"])
                    .sort_values("precip_mm", ascending=False)
                    .head(1)
                )
                otd_kpis[mode_key][key] = [
                    _r(ct["temp_max_c"].mean(), 2) if ct["temp_max_c"].notna().any() else None,
                    int(ct["temp_max_c"].notna().sum()),
                    _r(ct["temp_min_c"].mean(), 2) if ct["temp_min_c"].notna().any() else None,
                    int(ct["temp_min_c"].notna().sum()),
                    _r(warm.iloc[0]["temp_max_c"], 1) if not warm.empty else None,
                    int(warm.iloc[0]["year"]) if not warm.empty else None,
                    _r(cold.iloc[0]["temp_min_c"], 1) if not cold.empty else None,
                    int(cold.iloc[0]["year"]) if not cold.empty else None,
                    _r(wet.iloc[0]["precip_mm"], 1) if not wet.empty else None,
                    int(wet.iloc[0]["year"]) if not wet.empty else None,
                ]

    rank_pools: dict[str, dict[str, dict[str, list[list[float | int]]]]] = {}
    for mode_key, frame, use_mod in (("obs", obs, False), ("mod", mod, True)):
        mode_pools: dict[str, dict[str, list[list[float | int]]]] = {}
        p_all = frame[rc.rain_record_valid_mask(frame, use_modelled_gaps=use_mod)]
        t_max_all = frame[
            rc.temp_extreme_valid_mask(frame, use_modelled_gaps=use_mod, metric="temp_max_c")
            if use_mod
            else rc.single_day_valid_temp_mask(frame, use_gap_fill=False)
        ]
        t_min_all = frame[
            rc.temp_extreme_valid_mask(frame, use_modelled_gaps=use_mod, metric="temp_min_c")
            if use_mod
            else rc.single_day_valid_temp_mask(frame, use_gap_fill=False)
        ]
        for col, sub_df, dec in (
            ("temp_max_c", t_max_all, 2),
            ("temp_min_c", t_min_all, 2),
            ("precip_mm", p_all, 2),
        ):
            pools: dict[str, list[list[float | int]]] = {"all": _encode_rank_hist(sub_df[col], dec)}
            for m in range(1, 13):
                m_df = sub_df[sub_df["month"] == m]
                pools[f"m{m}"] = _encode_rank_hist(m_df[col], dec)
                dim = 29 if m == 2 else (30 if m in {4, 6, 9, 11} else 31)
                for d in range(1, dim + 1):
                    if (m, d) == (2, 29):
                        continue
                    pools[f"{m:02d}-{d:02d}"] = _encode_rank_hist(m_df[m_df["day"] == d][col], dec)
            mode_pools[col] = pools
        rank_pools[mode_key] = mode_pools

    return {"baselines": baselines, "otd_kpis": otd_kpis, "rank_pools": rank_pools}


def export_all(out_dir: Path = DEFAULT_OUT_DIR) -> list[tuple[str, int, int]]:
    """Build and atomically write all static JSON bundles; return size report."""
    src = _load_source_data()
    d0 = src["daily"]["date"].min().date()

    meta, sky_map = _build_meta(src, d0)
    daily_core = _build_daily_core(src, d0)
    daily_modelled = _build_daily_modelled(src, d0)
    daily_orig = _build_daily_orig_imperial(src)
    om_ctx = _build_om_context(src, d0, sky_map)
    monthly = _build_monthly(src)
    annual, anns = _build_annual(src)
    overview = _build_overview(src, anns)
    heatmaps = _build_heatmaps(src)
    trends_rec = _build_trends_records(src)
    events = _build_events(src)
    day_stats = _build_day_stats(src)

    bundles = [
        ("meta.json", meta),
        ("daily_core.json", daily_core),
        ("daily_modelled.json", daily_modelled),
        ("daily_orig_imperial.json", daily_orig),
        ("om_context.json", om_ctx),
        ("monthly.json", monthly),
        ("annual.json", annual),
        ("overview.json", overview),
        ("heatmaps.json", heatmaps),
        ("trends_records.json", trends_rec),
        ("events.json", events),
        ("day_stats.json", day_stats),
    ]
    sizes: list[tuple[str, int, int]] = []
    for name, payload in bundles:
        raw_sz, gz_sz = _atomic_write_json(out_dir / name, payload)
        sizes.append((name, raw_sz, gz_sz))
    return sizes


def _hist_rank_value(
    val: float | None, hist: list[list[float | int]]
) -> tuple[int | None, int | None, int]:
    """Compute (rank_high, rank_low, n) from an exported [values, counts] histogram."""
    vals, counts = hist
    n = sum(counts)
    if val is None or not math.isfinite(val) or n == 0:
        return None, None, n
    less = 0
    greater = 0
    for v, c in zip(vals, counts):
        if v < val - 1e-9:
            less += c
        elif v > val + 1e-9:
            greater += c
    return 1 + greater, 1 + less, n


def verify_export(out_dir: Path = DEFAULT_OUT_DIR) -> list[str]:
    """Cross-check exported JSON directly against live Python calculations."""
    errors: list[str] = []
    src = _load_source_data()
    d0 = src["daily"]["date"].min().date()

    def _load(name: str) -> Any:
        return json.loads((out_dir / name).read_text(encoding="utf-8"))

    def _close(label: str, got: Any, exp: Any, tol: float = 0.05) -> None:
        if got is None and exp is None:
            return
        if got is None or exp is None:
            errors.append(f"{label}: exported={got!r} != python={exp!r}")
            return
        got_f = float(got)
        exp_f = float(exp)
        if not math.isfinite(got_f) or not math.isfinite(exp_f) or abs(got_f - exp_f) > tol:
            errors.append(f"{label}: exported={got} != python={exp} (tol={tol})")

    meta = _load("meta.json")
    core = _load("daily_core.json")
    mod_ov = _load("daily_modelled.json")
    monthly = _load("monthly.json")
    annual = _load("annual.json")
    overview = _load("overview.json")
    trends_rec = _load("trends_records.json")
    events = _load("events.json")
    day_stats = _load("day_stats.json")

    # 1. Core archive bounds & row counts
    if core["n"] != len(src["merged_obs"]):
        errors.append(f"daily_core row count: {core['n']} != {len(src['merged_obs'])}")
    if meta["min_date"] != src["daily"]["date"].min().date().isoformat():
        errors.append("meta min_date mismatch")
    if meta["max_date"] != src["daily"]["date"].max().date().isoformat():
        errors.append("meta max_date mismatch")

    # 2. Sample daily records (including pre-2005 homog window, recent, and modelled away span)
    sample_dates = [
        date(1981, 7, 1),
        date(1983, 12, 10),
        date(1995, 7, 15),
        date(2004, 12, 31),
        date(2005, 1, 2),
        src["daily"]["date"].max().date(),
    ]
    obs = src["merged_obs"].set_index(src["merged_obs"]["date"].dt.date)
    hobs = (
        src["homog_obs"].set_index(src["homog_obs"]["date"].dt.date)
        if (src["has_homog"] and src["homog_obs"] is not None)
        else None
    )
    for d in sample_dates:
        idx = (d - d0).days
        r = obs.loc[d]
        _close(
            f"daily tx {d}",
            core["tx"][idx],
            r["temp_max_c"] if pd.notna(r["temp_max_c"]) else None,
            0.06,
        )
        _close(
            f"daily tn {d}",
            core["tn"][idx],
            r["temp_min_c"] if pd.notna(r["temp_min_c"]) else None,
            0.06,
        )
        if hobs is not None and core.get("tn_h") is not None:
            hr = hobs.loc[d]
            _close(
                f"daily tn_h {d}",
                core["tn_h"][idx],
                hr["temp_min_c"] if pd.notna(hr["temp_min_c"]) else None,
                0.02,
            )
        _close(
            f"daily p {d}",
            core["p"][idx],
            r["precip_mm"] if pd.notna(r["precip_mm"]) else None,
            0.06,
        )

    # 3. Homogenisation & Model-gaps toggle deltas
    mod_map = {row[0]: row for row in mod_ov["rows"]}
    mod_df = src["merged_mod"]
    hmod_df = src["homog_mod"] if src["has_homog"] else None
    mod_sample = mod_df[mod_df["is_tmin_modelled"].eq(True)].head(5)
    for _, r in mod_sample.iterrows():
        idx = (r["date"].date() - d0).days
        if idx not in mod_map:
            errors.append(f"modelled row missing for {r['date'].date()}")
            continue
        er = mod_map[idx]
        _close(f"mod tn {r['date'].date()}", er[2], r["temp_min_c"], 0.06)
        if hmod_df is not None:
            hm_val = hmod_df.loc[hmod_df["date"] == r["date"], "temp_min_c"].iloc[0]
            _close(
                f"mod homog tn {r['date'].date()}",
                er[6],
                hm_val if pd.notna(hm_val) else None,
                0.02,
            )

    # 4. Overview KPIs (both gap modes)
    for mode_key, frame, use_mod in (
        ("obs", src["merged_obs"], False),
        ("mod", src["merged_mod"], True),
    ):
        ann = ec.enrich_local_annual_summary(
            rc.compute_annual_summary(frame, src["monthly"], use_modelled_gaps=use_mod),
            frame,
            use_gap_fill=False,
            use_modelled_gaps=use_mod,
        )
        t_max_df = frame[
            rc.temp_extreme_valid_mask(frame, use_modelled_gaps=use_mod, metric="temp_max_c")
        ]
        t_min_df = frame[
            rc.temp_extreme_valid_mask(frame, use_modelled_gaps=use_mod, metric="temp_min_c")
        ]
        p_df = frame[rc.rain_record_valid_mask(frame, use_modelled_gaps=use_mod)]
        _close(
            f"overview warm {mode_key}",
            overview["kpis"][mode_key]["warm_c"],
            float(t_max_df["temp_max_c"].max()),
            0.06,
        )
        _close(
            f"overview cold {mode_key}",
            overview["kpis"][mode_key]["cold_c"],
            float(t_min_df["temp_min_c"].min()),
            0.06,
        )
        _close(
            f"overview wet {mode_key}",
            overview["kpis"][mode_key]["wet_mm"],
            float(p_df["precip_mm"].max()),
            0.06,
        )
        _close(
            f"overview mean rain {mode_key}",
            overview["kpis"][mode_key]["mean_ann_rain_mm"],
            float(ann[ann["passes_rain_year"].astype(bool)]["precip_mm"].mean()),
            0.05,
        )

    # 5. Baselines (1991-2020)
    mb_py = rc.compute_monthly_baselines(src["monthly"], src["merged_obs"], use_gap_fill=False)
    for m in (1, 7, 12):
        _close(
            f"monthly base temp m{m}",
            monthly["baselines"][str(m)][0],
            mb_py[m]["temp_mid_mean_c"],
            0.01,
        )
        _close(
            f"monthly base rain m{m}",
            monthly["baselines"][str(m)][1],
            mb_py[m]["precip_mean_mm"],
            0.02,
        )

    for d_check in (date(1995, 1, 15), date(2005, 7, 20), date(2020, 2, 29)):
        py_r = rc.compute_day_ranks(d_check, src["merged_obs"], use_modelled_gaps=False)
        row = obs.loc[d_check]
        idx = (d_check - d0).days
        _, _, is_fb = rc.comparison_month_day(d_check)
        exp_map = {
            "temp_max_c": core["tx"][idx],
            "temp_min_c": core["tn"][idx],
            "precip_mm": core["p"][idx],
        }
        for col in ("temp_max_c", "temp_min_c", "precip_mm"):
            if col == "precip_mm" and bool(row["is_precip_not_recorded"]):
                continue
            if is_fb:
                continue
            rh, rl, n = _hist_rank_value(exp_map[col], day_stats["rank_pools"]["obs"][col]["all"])
            exp = py_r[col]["all_time"]
            if (rh, rl, n) != (exp["rank_high"], exp["rank_low"], exp["n"]):
                errors.append(
                    f"day rank {d_check} {col} all: {(rh, rl, n)} != "
                    f"{(exp['rank_high'], exp['rank_low'], exp['n'])}"
                )

    # 6. Event rankings parity (top 3 across categories & modes)
    for mode_key, frame, use_mod in (
        ("obs", src["merged_obs"], False),
        ("mod", src["merged_mod"], True),
    ):
        py_dry = rc.find_dry_spells(
            frame, include_trace_as_dry=True, use_modelled_gaps=use_mod, top_n=10
        )
        for i, sp in enumerate(py_dry[:3]):
            exp_e = events[mode_key]["dry_trace_on"][i]
            if (exp_e["start_date"], exp_e["days"]) != (sp.start_date.isoformat(), sp.days):
                errors.append(f"dry spell mismatch {mode_key}[{i}]")
        py_storms = rc.find_biggest_storms(frame, top_n=10, use_modelled_gaps=use_mod)
        for i, st_row in enumerate(py_storms[:3]):
            exp_s = events[mode_key]["storms"][i]
            if exp_s["date"] != st_row["date"].isoformat():
                errors.append(f"storm rank mismatch {mode_key}[{i}]")
            _close(f"storm precip {mode_key}[{i}]", exp_s["precip_mm"], st_row["precip_mm"], 0.06)

    # 7. Record-breaking trends parity (latest year & decade count)
    rt_obs = rt.compute_local_record_trends(
        src["daily"], src["monthly"], precip_not_recorded_months=src["not_rec"]
    )
    if trends_rec["local_obs"]["rolling"]["year"][-1] != int(rt_obs.rolling["year"].iloc[-1]):
        errors.append("trends_records local_obs last year mismatch")
    _close(
        "trends_records local_obs warm last",
        trends_rec["local_obs"]["rolling"]["warm"][-1],
        rt_obs.rolling["warm_rolling_index"].iloc[-1],
        0.01,
    )
    if (
        src["has_homog"]
        and src["homog_observed_only"] is not None
        and src["homog_monthly"] is not None
    ):
        rt_h = rt.compute_local_record_trends(
            src["homog_observed_only"],
            src["homog_monthly"],
            precip_not_recorded_months=src["not_rec"],
        )
        _close(
            "trends_records local_homog cold last",
            trends_rec["local_homog"]["rolling"]["cold"][-1],
            rt_h.rolling["cold_rolling_index"].iloc[-1],
            0.01,
        )

    # 8. Annual ref baseline parity
    ann_obs = ec.enrich_local_annual_summary(
        rc.compute_annual_summary(src["merged_obs"], src["monthly"], use_modelled_gaps=False),
        src["merged_obs"],
    )
    base_mid = ann_obs[
        ann_obs["passes_temp_year"].astype(bool)
        & (ann_obs["year"] >= rc.BASELINE_START_YEAR)
        & (ann_obs["year"] <= rc.BASELINE_END_YEAR)
    ]["temp_midrange_c"].mean()
    _close("annual local_obs ref_mid_c", annual["local_obs"]["ref_mid_c"], base_mid, 0.01)

    # Ensure date sanity for any future year check
    _ = timedelta
    _ = calendar
    return errors


def _format_bytes(num_bytes: int) -> str:
    return f"{num_bytes / 1024.0:6.1f} KB"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Export deterministic static JSON bundles for the Yatton weather explorer."
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=DEFAULT_OUT_DIR,
        help="Output directory (default: site/data).",
    )
    parser.add_argument(
        "--verify",
        action="store_true",
        help="Verify exported JSON against Python calculations and report sizes.",
    )
    args = parser.parse_args(argv)

    sizes = export_all(args.out_dir)
    total_raw = sum(r for _, r, _ in sizes)
    total_gz = sum(g for _, _, g in sizes)

    print(f"Exported {len(sizes)} JSON files to {args.out_dir}:")
    for name, raw_sz, gz_sz in sizes:
        print(f"  {name:28s} raw={_format_bytes(raw_sz)}  gzip={_format_bytes(gz_sz)}")
    print(f"  {'TOTAL':28s} raw={_format_bytes(total_raw)}  gzip={_format_bytes(total_gz)}")

    if args.verify:
        errors = verify_export(args.out_dir)
        if errors:
            print(f"\nVerification FAILED ({len(errors)} issue(s)):", file=sys.stderr)
            for err in errors:
                print(f"  - {err}", file=sys.stderr)
            return 1
        print(
            "\nVerification PASSED: KPIs, baselines, sample days, model/homog deltas, "
            "ranks, trends, and events match Python."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
