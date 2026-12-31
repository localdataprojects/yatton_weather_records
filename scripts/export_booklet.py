#!/usr/bin/env python3
# Export a foldable 8-page A5 weather booklet imposed onto 2 double-sided A4 landscape sheets.
"""Generate a print-ready 4-page A4 landscape duplex PDF (8-page saddle-stitched A5 booklet).

Styled with the cerulean-and-yellow theme from ``scripts/theme.py`` and driven
by garden-first data from ``scripts/export_data.py``.

Default output (4 A4 landscape PDF pages, flip on short edge, fold down 148.5 mm):
    PDF Page 1 (Sheet 1, Front): [ Page 8: Back cover / data ] | [ Page 1: Front cover ]
    PDF Page 2 (Sheet 1, Back):  [ Page 2: Monthly summary   ] | [ Page 7: Garden trends ]
    PDF Page 3 (Sheet 2, Front): [ Page 6: Wind rose (km/h)  ] | [ Page 3: Seasonal summary ]
    PDF Page 4 (Sheet 2, Back):  [ Page 4: Max temperature*  ] | [ Page 5: Rainfall* ]

    * Centre spread pages 4 and 5 are rotated 90 degrees counter-clockwise so
      turning the open booklet 90 degrees clockwise stacks temperature upright
      directly above rainfall.

Pass ``--reader-order`` for 8 sequential A5 pages (pages 4 and 5 upright as
A5 landscape). Pass ``--print-safe`` for ink-saving print overrides.
"""

from __future__ import annotations

import argparse
import io
import math
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Iterable

import export_data as ed
import numpy as np
import pandas as pd
import record_context as rc
import theme
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

# A4 landscape: 297 mm x 210 mm -> two A5 halves: 148.5 mm x 210 mm.
PAGE_W, PAGE_H = landscape(A4)
A5_W = PAGE_W / 2.0
A5_H = PAGE_H

INNER_MARGIN = 13.5 * mm
OUTER_MARGIN = 11.0 * mm
TOP_MARGIN = 12.0 * mm
BOTTOM_MARGIN = 12.0 * mm
CONTENT_W = A5_W - INNER_MARGIN - OUTER_MARGIN
CONTENT_H = A5_H - TOP_MARGIN - BOTTOM_MARGIN
MIN_FONT_PT = theme.MIN_PRINT_FONT_PT

DAY_LETTERS = ("M", "T", "W", "T", "F", "S", "S")


def _t() -> theme.ReportTheme:
    return theme.get_report_theme()


def _finite_float(val: object) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _y(top_mm: float) -> float:
    return A5_H - (top_mm * mm)


def _page_x0(is_left: bool) -> float:
    return OUTER_MARGIN if is_left else INNER_MARGIN


def _draw_fold_marks(c: canvas.Canvas, enabled: bool) -> None:
    if not enabled:
        return
    c.saveState()
    c.setStrokeColor(theme.C_FOLD_MARK)
    c.setLineWidth(_t().stroke_hairline)
    c.setDash(2, 2)
    c.line(A5_W, PAGE_H, A5_W, PAGE_H - 6.0 * mm)
    c.line(A5_W, 0, A5_W, 6.0 * mm)
    c.restoreState()


def _draw_page_number(c: canvas.Canvas, page_num: int, is_left: bool) -> None:
    if page_num not in range(2, 8):
        return
    c.saveState()
    c.setFont(theme.font("sans"), MIN_FONT_PT)
    c.setFillColor(_t().muted)
    y_pos = 5.5 * mm
    if is_left:
        c.drawString(OUTER_MARGIN, y_pos, str(page_num))
    else:
        c.drawRightString(A5_W - OUTER_MARGIN, y_pos, str(page_num))
    c.restoreState()


def _draw_page_banner(
    c: canvas.Canvas,
    x0: float,
    title: str,
    subtitle: str,
    top_mm: float = 12.0,
) -> float:
    height_pt = theme.measure_forecast_banner_height(CONTENT_W, subtitle)
    height_mm = height_pt / mm
    theme.draw_forecast_banner(c, x0, _y(top_mm + height_mm), CONTENT_W, height_pt, title, subtitle)
    return top_mm + height_mm


def _draw_page_subheading(
    c: canvas.Canvas,
    x0: float,
    title: str,
    subtitle: str,
    top_mm: float = 12.0,
) -> float:
    sub_size = theme.TYPE_SCALE["caption"]
    sub_lines = theme.wrap_lines(subtitle, "sans", sub_size, CONTENT_W)[:2] if subtitle else []
    c.saveState()
    c.setFont(theme.font("sans_bold"), theme.TYPE_SCALE["subheading"])
    c.setFillColor(theme.C_BLUE)
    c.drawString(x0, _y(top_mm + 3.5), title)
    if sub_lines:
        c.setFont(theme.font("sans"), sub_size)
        c.setFillColor(_t().muted)
        sy = top_mm + 8.0
        for line in sub_lines:
            c.drawString(x0, _y(sy), line)
            sy += 3.8
        c.restoreState()
        return top_mm + 8.0 + (len(sub_lines) - 1) * 3.8 + 1.2
    c.restoreState()
    return top_mm + 5.0


# ---------------------------------------------------------------------------
# Reusable pure ReportLab vector chart primitives (shared with export_report)
# ---------------------------------------------------------------------------
def draw_calendar_heatmap(
    c: canvas.Canvas,
    x: float,
    y: float,
    w: float,
    h: float,
    year_df: pd.DataFrame,
    selected_year: int,
    metric_col: str,
    *,
    title: str,
    subtitle: str,
    unit: str,
    mode: str = "temp",
    val_min: float | None = None,
    val_max: float | None = None,
) -> None:
    """Draw a crisp 53-week x 7-day calendar heatmap (bottom-left origin)."""
    rt = _t()
    theme.flat_rect(
        c, x, y, w, h, fill=theme.C_PAPER, stroke=rt.border, line_width=rt.stroke_border
    )

    pad_x = 3.2 * mm
    c.saveState()
    c.setFont(theme.font("sans_bold"), 9.5)
    c.setFillColor(theme.C_INK)
    c.drawString(x + pad_x, y + h - 5.2 * mm, title)
    c.setFont(theme.font("sans"), 7.5)
    c.setFillColor(rt.muted)
    c.drawString(x + pad_x, y + h - 8.6 * mm, subtitle)
    c.restoreState()

    grid_left = x + pad_x + 4.8 * mm
    grid_right = x + w - pad_x
    grid_top = y + h - 13.5 * mm
    grid_bot = y + 9.0 * mm
    grid_w = max(10.0, grid_right - grid_left)
    grid_h = max(10.0, grid_top - grid_bot)

    jan1 = date(selected_year, 1, 1)
    dec31 = date(selected_year, 12, 31)
    first_monday = jan1 - timedelta(days=jan1.weekday())
    total_weeks = int(((dec31 - first_monday).days) // 7) + 1
    cell_w = grid_w / total_weeks
    cell_h = grid_h / 7.0
    gap = min(0.35 * mm, cell_w * 0.08, cell_h * 0.08)

    # Map values by date.
    vals_by_date: dict[date, float] = {}
    if metric_col in year_df.columns:
        valid_df = year_df
        if mode == "temp":
            valid_df = year_df[rc.single_day_valid_temp_mask(year_df, use_gap_fill=False)]
        elif mode == "rain" and "is_precip_not_recorded" in year_df.columns:
            valid_df = year_df[~year_df["is_precip_not_recorded"].astype(bool)]
        for _, r in valid_df.iterrows():
            fv = _finite_float(r.get(metric_col))
            if fv is not None:
                vals_by_date[r["date"].date()] = fv

    all_vals = list(vals_by_date.values())
    if mode == "temp":
        lo = (
            float(val_min)
            if val_min is not None
            else (float(np.nanmin(all_vals)) if all_vals else -2.0)
        )
        hi = (
            float(val_max)
            if val_max is not None
            else (float(np.nanmax(all_vals)) if all_vals else 30.0)
        )
    else:
        lo = 0.0
        cap = float(np.nanpercentile(all_vals, 98)) if all_vals else 25.0
        hi = max(10.0, float(val_max) if val_max is not None else cap)

    # Day labels on left.
    c.saveState()
    c.setFont(theme.font("sans"), 6.8)
    c.setFillColor(rt.subtle)
    for dow, letter in enumerate(DAY_LETTERS):
        cy = grid_top - (dow + 0.5) * cell_h - 2.0
        c.drawRightString(grid_left - 1.3 * mm, cy, letter)

    # Month labels across top.
    for m_idx in range(1, 13):
        md = date(selected_year, m_idx, 1)
        wk = (md - first_monday).days // 7
        mx = grid_left + wk * cell_w
        c.drawString(mx, grid_top + 1.4 * mm, rc.MONTH_NAMES_SHORT[m_idx - 1])
    c.restoreState()

    cur = jan1
    while cur <= dec31:
        wk = (cur - first_monday).days // 7
        dow = cur.weekday()
        cx = grid_left + wk * cell_w + gap / 2.0
        cy = grid_top - (dow + 1) * cell_h + gap / 2.0
        cw = max(0.5, cell_w - gap)
        ch = max(0.5, cell_h - gap)
        if cur in vals_by_date:
            v = vals_by_date[cur]
            fill = theme.temp_color(v, lo, hi) if mode == "temp" else theme.precip_color(v, hi)
        else:
            fill = theme.C_TINT
        c.setFillColor(fill)
        c.rect(cx, cy, cw, ch, stroke=0, fill=1)
        cur += timedelta(days=1)

    # Compact legend bar along bottom.
    hi_lbl = f"{hi:.0f} {unit}" if mode == "temp" else f"{hi:.0f}+ {unit}"
    hi_lbl_w = c.stringWidth(hi_lbl, theme.font("sans"), 6.8)
    leg_w = min(46.0 * mm, max(16.0 * mm, grid_w * 0.45 - hi_lbl_w))
    leg_h = 2.6 * mm
    leg_x = grid_right - hi_lbl_w - 1.4 * mm - leg_w
    leg_y = y + 3.6 * mm
    n_steps = 28
    step_w = leg_w / n_steps
    for i in range(n_steps):
        frac = i / max(1, n_steps - 1)
        col = (
            theme.interp_stops(frac, theme.TEMP_COLOR_STOPS)
            if mode == "temp"
            else theme.interp_stops(frac, theme.PRECIP_LEGEND_STOPS)
        )
        c.setFillColor(col)
        c.rect(leg_x + i * step_w, leg_y, step_w + 0.2, leg_h, stroke=0, fill=1)
    c.saveState()
    c.setStrokeColor(rt.border)
    c.setLineWidth(0.35)
    c.rect(leg_x, leg_y, leg_w, leg_h, stroke=1, fill=0)
    c.setFont(theme.font("sans"), 6.8)
    c.setFillColor(rt.muted)
    c.drawRightString(leg_x - 1.6 * mm, leg_y + 0.2, f"{lo:.0f} {unit}")
    c.drawString(leg_x + leg_w + 1.4 * mm, leg_y + 0.2, hi_lbl)
    c.drawString(x + pad_x, leg_y + 0.2, "Source: Yatton Garden (observed daily readings)")
    c.restoreState()


def draw_annular_wedge(
    c: canvas.Canvas,
    cx: float,
    cy: float,
    r_inner: float,
    r_outer: float,
    deg_start: float,
    deg_end: float,
    fill_color,
) -> None:
    """Draw a polar annular sector using mathematical counter-clockwise degrees."""
    steps = max(4, int(abs(deg_end - deg_start) / 2.5))
    p = c.beginPath()
    for i in range(steps + 1):
        ang = math.radians(deg_start + (deg_end - deg_start) * i / steps)
        px = cx + r_outer * math.cos(ang)
        py = cy + r_outer * math.sin(ang)
        if i == 0:
            p.moveTo(px, py)
        else:
            p.lineTo(px, py)
    for i in range(steps, -1, -1):
        ang = math.radians(deg_start + (deg_end - deg_start) * i / steps)
        p.lineTo(cx + r_inner * math.cos(ang), cy + r_inner * math.sin(ang))
    p.close()
    c.saveState()
    c.setFillColor(fill_color)
    c.setStrokeColor(theme.C_PAPER)
    c.setLineWidth(0.35)
    c.drawPath(p, stroke=1, fill=1)
    c.restoreState()


def draw_wind_rose_panel(
    c: canvas.Canvas,
    x: float,
    y: float,
    w: float,
    h: float,
    year_df: pd.DataFrame,
    *,
    speed_col: str = "om_wind_mean_kmh",
    title: str = "Wind direction and speed",
    subtitle: str = "Open-Meteo Yatton (km/h)",
) -> None:
    """Draw a vector 16-sector polar wind rose inside a flat bordered panel."""
    rt = _t()
    theme.flat_rect(
        c, x, y, w, h, fill=theme.C_PAPER, stroke=rt.border, line_width=rt.stroke_border
    )
    c.saveState()
    c.setFont(theme.font("sans_bold"), 9.5)
    c.setFillColor(theme.C_INK)
    c.drawString(x + 3.2 * mm, y + h - 5.2 * mm, title)
    c.setFont(theme.font("sans"), 7.5)
    c.setFillColor(rt.muted)
    c.drawString(x + 3.2 * mm, y + h - 8.6 * mm, subtitle)
    c.restoreState()

    mat, meta = ed.compute_wind_rose_data(year_df, speed_col=speed_col)
    if mat is None or not meta:
        c.saveState()
        c.setFont(theme.font("sans"), 8.5)
        c.setFillColor(rt.muted)
        c.drawCentredString(x + w / 2.0, y + h / 2.0, "No Open-Meteo wind data for this period.")
        c.restoreState()
        return

    cx = x + w / 2.0
    cy = y + h * 0.50 - 1.5 * mm
    max_r = min(w * 0.34, h * 0.31)
    sector_totals = meta["sector_totals"]
    max_pct = max(10.0, float(math.ceil(float(sector_totals.max()) / 5.0) * 5.0))

    # Concentric grid rings.
    c.saveState()
    for ring_frac in (0.33, 0.67, 1.0):
        rr = max_r * ring_frac
        c.setStrokeColor(rt.hairline)
        c.setLineWidth(rt.stroke_hairline)
        c.circle(cx, cy, rr, stroke=1, fill=0)
        lbl = f"{round(max_pct * ring_frac):.0f}%"
        c.setFont(theme.font("sans"), 6.5)
        c.setFillColor(rt.subtle)
        c.drawString(cx + 1.5, cy + rr - 2.0, lbl)

    # Cardinal labels.
    c.setFont(theme.font("sans_bold"), 7.5)
    c.setFillColor(theme.C_TEXT)
    c.drawCentredString(cx, cy + max_r + 3.0 * mm, "N")
    c.drawCentredString(cx, cy - max_r - 4.8 * mm, "S")
    c.drawString(cx + max_r + 2.4 * mm, cy - 2.2, "E")
    c.drawRightString(cx - max_r - 2.4 * mm, cy - 2.2, "W")
    c.restoreState()

    # Draw 16 sectors x 5 stacked speed bands.
    sector_half = 9.5
    for sec in range(16):
        bearing = sec * 22.5
        math_centre = 90.0 - bearing
        deg_s = math_centre - sector_half
        deg_e = math_centre + sector_half
        r_cur = 0.0
        for b_idx in range(mat.shape[1]):
            pct = float(mat[sec, b_idx])
            if pct <= 0.0:
                continue
            r_next = r_cur + (pct / max_pct) * max_r
            draw_annular_wedge(c, cx, cy, r_cur, r_next, deg_s, deg_e, theme.WIND_BIN_COLORS[b_idx])
            r_cur = r_next

    # Legend along the bottom.
    labels = meta["labels"]
    n_lbl = len(labels)
    leg_y = y + 7.2 * mm
    item_w = (w - 8.0 * mm) / n_lbl
    c.saveState()
    c.setFont(theme.font("sans"), 6.8)
    for i, lbl in enumerate(labels):
        lx = x + 4.0 * mm + i * item_w
        c.setFillColor(theme.WIND_BIN_COLORS[i])
        c.rect(lx, leg_y, 2.8 * mm, 2.8 * mm, stroke=0, fill=1)
        c.setFillColor(rt.muted)
        c.drawString(lx + 3.6 * mm, leg_y + 0.3, f"{lbl}")
    c.setFont(theme.font("sans"), 7.0)
    c.setFillColor(theme.C_TEXT)
    summary_line = (
        f"Prevailing: {meta['prevailing_label']} ({meta['prevailing_pct']:.0f}%)  |  "
        f"Mean: {meta['mean_speed']:.1f} km/h  |  Max: {meta['max_speed']:.1f} km/h"
    )
    c.drawCentredString(cx, y + 3.0 * mm, summary_line)
    c.restoreState()


def draw_anomaly_bar_chart(
    c: canvas.Canvas,
    x: float,
    y: float,
    w: float,
    h: float,
    trend_df: pd.DataFrame,
    selected_year: int,
    *,
    title: str = "Annual garden temperature anomaly",
    subtitle: str = "Versus 1991–2020 garden baseline (°C)",
    rolling_window: int = 5,
) -> None:
    """Draw annual garden temperature anomaly bars and rolling mean (no shift markers)."""
    rt = _t()
    theme.flat_rect(
        c, x, y, w, h, fill=theme.C_PAPER, stroke=rt.border, line_width=rt.stroke_border
    )
    c.saveState()
    c.setFont(theme.font("sans_bold"), 9.2)
    c.setFillColor(theme.C_INK)
    c.drawString(x + 3.2 * mm, y + h - 5.0 * mm, title)
    c.setFont(theme.font("sans"), 7.2)
    c.setFillColor(rt.muted)
    c.drawString(x + 3.2 * mm, y + h - 8.2 * mm, subtitle)
    c.restoreState()

    if "temp_anomaly_c" not in trend_df.columns or "year" not in trend_df.columns:
        return
    src_df = trend_df
    if "passes_temp_year" in src_df.columns and src_df["passes_temp_year"].astype(bool).any():
        src_df = src_df[src_df["passes_temp_year"].astype(bool)]
    elif "is_complete_year" in src_df.columns and src_df["is_complete_year"].astype(bool).any():
        src_df = src_df[src_df["is_complete_year"].astype(bool)]
    anom_num = pd.to_numeric(src_df["temp_anomaly_c"], errors="coerce")
    plot_df = src_df[np.isfinite(anom_num.to_numpy(dtype=float))].sort_values("year")
    if plot_df.empty:
        return

    px0 = x + 10.5 * mm
    px1 = x + w - 3.5 * mm
    py0 = y + 10.5 * mm
    py1 = y + h - 11.5 * mm
    pw = max(10.0, px1 - px0)
    ph = max(10.0, py1 - py0)

    vals = plot_df["temp_anomaly_c"].astype(float)
    y_max = max(1.0, float(math.ceil(max(abs(vals.min()), abs(vals.max())) * 2.0) / 2.0))
    y_min = -y_max

    def _sy(v: float) -> float:
        return py0 + ((v - y_min) / (y_max - y_min)) * ph

    zero_y = _sy(0.0)
    c.saveState()
    c.setFont(theme.font("sans"), 6.6)
    for tick in (-y_max, -y_max / 2.0, 0.0, y_max / 2.0, y_max):
        ty = _sy(tick)
        c.setStrokeColor(rt.muted if tick == 0.0 else rt.hairline)
        c.setLineWidth(0.6 if tick == 0.0 else rt.stroke_hairline)
        c.line(px0, ty, px1, ty)
        c.setFillColor(rt.subtle)
        c.drawRightString(px0 - 1.4 * mm, ty - 2.0, f"{tick:+.1f}")
    c.restoreState()

    years = plot_df["year"].astype(int).tolist()
    n_yrs = len(years)
    slot_w = pw / max(1, n_yrs)
    bar_w = max(1.0, slot_w * 0.72)

    for i, (_, r) in enumerate(plot_df.iterrows()):
        yr = int(r["year"])
        anom = float(r["temp_anomaly_c"])
        bx = px0 + i * slot_w + (slot_w - bar_w) / 2.0
        by = _sy(min(0.0, anom))
        bh = max(0.5, abs(_sy(anom) - zero_y))
        if yr == selected_year:
            col = theme.C_WARM_DARK if anom >= 0 else theme.C_BLUE_DARK
        else:
            col = theme.C_WARM_BAR if anom >= 0 else theme.C_BLUE
        c.setFillColor(col)
        c.rect(bx, by, bar_w, bh, stroke=0, fill=1)

    # Rolling mean line.
    if "rolling_5yr_anomaly_c" in plot_df.columns:
        pts: list[tuple[float, float]] = []
        for i, (_, r) in enumerate(plot_df.iterrows()):
            rv = _finite_float(r.get("rolling_5yr_anomaly_c"))
            if rv is not None:
                pts.append((px0 + (i + 0.5) * slot_w, _sy(rv)))
        if len(pts) >= 2:
            c.saveState()
            c.setStrokeColor(theme.C_INK)
            c.setLineWidth(1.3)
            p = c.beginPath()
            p.moveTo(pts[0][0], pts[0][1])
            for pt in pts[1:]:
                p.lineTo(pt[0], pt[1])
            c.drawPath(p, stroke=1, fill=0)
            c.restoreState()

    # Year ticks.
    step = 10 if n_yrs >= 25 else (5 if n_yrs >= 12 else 2)
    c.saveState()
    c.setFont(theme.font("sans"), 6.6)
    c.setFillColor(rt.subtle)
    for i, yr in enumerate(years):
        if yr % step == 0 or i == 0 or i == n_yrs - 1:
            c.drawCentredString(px0 + (i + 0.5) * slot_w, py0 - 3.8 * mm, str(yr))
    c.setFillColor(rt.muted)
    c.drawRightString(px1, y + 1.8 * mm, f"Black line: {rolling_window}-year rolling mean (garden)")
    c.restoreState()


def draw_cumulative_rain_panel(
    c: canvas.Canvas,
    x: float,
    y: float,
    w: float,
    h: float,
    ctx: ed.ExportContext,
    *,
    title: str = "Cumulative garden rainfall",
    subtitle: str = "Running total vs 1991–2020 typical range (mm)",
) -> None:
    """Draw cumulative daily garden rainfall against the 1991–2020 10th–90th band."""
    rt = _t()
    theme.flat_rect(
        c, x, y, w, h, fill=theme.C_PAPER, stroke=rt.border, line_width=rt.stroke_border
    )
    c.saveState()
    c.setFont(theme.font("sans_bold"), 9.2)
    c.setFillColor(theme.C_INK)
    c.drawString(x + 3.2 * mm, y + h - 5.0 * mm, title)
    c.setFont(theme.font("sans"), 7.2)
    c.setFillColor(rt.muted)
    c.drawString(x + 3.2 * mm, y + h - 8.2 * mm, subtitle)
    c.restoreState()

    curves = ed.compute_cumulative_rain_curves(ctx)
    if not curves:
        return

    px0 = x + 11.5 * mm
    px1 = x + w - 3.5 * mm
    py0 = y + 10.5 * mm
    py1 = y + h - 11.5 * mm
    pw = max(10.0, px1 - px0)
    ph = max(10.0, py1 - py0)

    max_vals: list[float] = []
    for s in curves.values():
        arr = pd.to_numeric(s, errors="coerce").to_numpy(dtype=float)
        fin = arr[np.isfinite(arr)]
        if fin.size > 0:
            max_vals.append(float(fin.max()))
    y_max = max(200.0, math.ceil((max(max_vals) if max_vals else 1000.0) / 200.0) * 200.0)
    n_days = len(ed.REF_DATES)

    def _sx(idx: int) -> float:
        return px0 + (idx / max(1, n_days - 1)) * pw

    def _sy(v: float) -> float:
        return py0 + (v / y_max) * ph

    c.saveState()
    c.setFont(theme.font("sans"), 6.6)
    for k in range(5):
        v = y_max * k / 4.0
        ty = _sy(v)
        c.setStrokeColor(rt.hairline)
        c.setLineWidth(rt.stroke_hairline)
        c.line(px0, ty, px1, ty)
        c.setFillColor(rt.subtle)
        c.drawRightString(px0 - 1.4 * mm, ty - 2.0, ed.fmt_num(v, 0))
    c.restoreState()

    # 10th–90th percentile shaded band.
    if "p10" in curves and "p90" in curves:
        p10 = curves["p10"]
        p90 = curves["p90"]
        valid = [
            i
            for i in range(n_days)
            if _finite_float(p10.iloc[i]) is not None and _finite_float(p90.iloc[i]) is not None
        ]
        if len(valid) >= 2:
            c.saveState()
            c.setFillColor(rt.pct_band)
            p = c.beginPath()
            p.moveTo(_sx(valid[0]), _sy(float(p10.iloc[valid[0]])))
            for i in valid[1:]:
                p.lineTo(_sx(i), _sy(float(p10.iloc[i])))
            for i in reversed(valid):
                p.lineTo(_sx(i), _sy(float(p90.iloc[i])))
            p.close()
            c.drawPath(p, stroke=0, fill=1)
            c.restoreState()

    # Median dashed line.
    if "p50" in curves:
        p50 = curves["p50"]
        valid = [i for i in range(n_days) if _finite_float(p50.iloc[i]) is not None]
        if len(valid) >= 2:
            c.saveState()
            c.setStrokeColor(rt.muted)
            c.setLineWidth(0.9)
            c.setDash(3, 2)
            p = c.beginPath()
            p.moveTo(_sx(valid[0]), _sy(float(p50.iloc[valid[0]])))
            for i in valid[1:]:
                p.lineTo(_sx(i), _sy(float(p50.iloc[i])))
            c.drawPath(p, stroke=1, fill=0)
            c.restoreState()

    # Selected year line.
    if "selected" in curves:
        sel = curves["selected"]
        valid = [i for i in range(n_days) if _finite_float(sel.iloc[i]) is not None]
        if len(valid) >= 2:
            c.saveState()
            c.setStrokeColor(theme.C_BLUE)
            c.setLineWidth(1.8)
            p = c.beginPath()
            p.moveTo(_sx(valid[0]), _sy(float(sel.iloc[valid[0]])))
            for i in valid[1:]:
                p.lineTo(_sx(i), _sy(float(sel.iloc[i])))
            c.drawPath(p, stroke=1, fill=0)
            c.restoreState()

    # Month ticks.
    c.saveState()
    c.setFont(theme.font("sans"), 6.6)
    c.setFillColor(rt.subtle)
    for m_idx in range(1, 13, 2):
        day_idx = (date(ed.REF_YEAR, m_idx, 1) - date(ed.REF_YEAR, 1, 1)).days
        c.drawCentredString(_sx(day_idx), py0 - 3.8 * mm, rc.MONTH_NAMES_SHORT[m_idx - 1])
    c.setFillColor(rt.muted)
    c.drawRightString(
        px1, y + 1.8 * mm, f"Blue: {ctx.selected_year}  |  Dashed: median  |  Band: 10th–90th"
    )
    c.restoreState()


def draw_records_table(
    c: canvas.Canvas,
    x: float,
    y_top: float,
    w: float,
    heading: str,
    rows: list[tuple[str, str, str]],
    *,
    row_h: float = 5.6 * mm,
) -> float:
    """Draw a compact 3-column records table (label, value, date). Returns bottom y."""
    rt = _t()
    c.saveState()
    c.setFont(theme.font("sans_bold"), 8.5)
    c.setFillColor(theme.C_BLUE)
    c.drawString(x, y_top - 3.6 * mm, heading)
    cur_y = y_top - 5.2 * mm
    c.setStrokeColor(theme.C_BLUE)
    c.setLineWidth(0.9)
    c.line(x, cur_y, x + w, cur_y)

    for idx, (lbl, val, when) in enumerate(rows):
        row_bot = cur_y - row_h
        if idx % 2 == 1:
            c.setFillColor(theme.C_TINT)
            c.rect(x, row_bot, w, row_h, stroke=0, fill=1)
        c.setFont(theme.font("sans"), 7.8)
        c.setFillColor(theme.C_TEXT)
        c.drawString(x + 1.5 * mm, row_bot + 1.6 * mm, lbl)
        c.setFont(theme.font("sans_bold"), 7.8)
        c.setFillColor(theme.C_INK)
        c.drawRightString(x + w * 0.68, row_bot + 1.6 * mm, val)
        c.setFont(theme.font("sans"), 7.5)
        c.setFillColor(rt.muted)
        c.drawRightString(x + w - 1.5 * mm, row_bot + 1.6 * mm, when)
        c.setStrokeColor(rt.hairline)
        c.setLineWidth(rt.stroke_hairline)
        c.line(x, row_bot, x + w, row_bot)
        cur_y = row_bot
    c.restoreState()
    return cur_y


# ---------------------------------------------------------------------------
# Booklet pages 1–8
# ---------------------------------------------------------------------------
def _draw_cover_page(c: canvas.Canvas, is_left: bool, ctx: ed.ExportContext) -> None:
    x0 = _page_x0(is_left)
    rt = _t()
    theme.draw_forecast_banner(
        c,
        x0,
        _y(44.0),
        CONTENT_W,
        32.0 * mm,
        f"{ctx.station_name} {ctx.selected_year}",
        f"{ctx.subtitle}  |  {ctx.coords_label}",
        title_pt=20.0,
        subtitle_pt=8.5,
    )

    # Centre icon + hook line + factual phrase.
    icon_key = ed.pick_period_icon(ctx.year_df)
    theme.draw_weather_icon(c, x0 + CONTENT_W / 2.0, _y(68.0), 22.0 * mm, icon_key)

    hook = ed.build_cover_hook(ctx)
    c.saveState()
    c.setFont(theme.font("sans_bold"), 12.0)
    c.setFillColor(theme.C_INK)
    c.drawCentredString(x0 + CONTENT_W / 2.0, _y(88.0), hook)

    phrase = ed.build_cover_phrase(ctx)
    c.setFont(theme.font("sans"), 9.0)
    c.setFillColor(rt.muted)
    py = 96.0
    for line in theme.wrap_lines(phrase, "sans", 9.0, CONTENT_W - 6.0 * mm)[:3]:
        c.drawCentredString(x0 + CONTENT_W / 2.0, _y(py), line)
        py += 4.6
    c.restoreState()

    # 2 x 2 KPI grid.
    yr = ctx.year_row
    base = ctx.year_baseline
    tiles = [
        (
            "Midrange temperature",
            ed.fmt_val(yr.get("temp_midrange_c"), "°C", 1),
            ed.fmt_delta(yr.get("temp_midrange_c"), base.get("temp_mid_mean_c"), "°C", 1),
            theme.C_WARM_BAR,
        ),
        (
            "Total rainfall",
            ed.fmt_val(yr.get("precip_mm"), "mm", 0),
            ed.fmt_delta(yr.get("precip_mm"), base.get("precip_sum_mm"), "mm", 0),
            theme.C_BLUE,
        ),
        (
            "Wet days (>= 1 mm)",
            ed.fmt_num(yr.get("wet_days"), 0),
            ed.fmt_delta(yr.get("wet_days"), base.get("wet_days_mean"), "days", 0),
            theme.C_BLUE_DROP,
        ),
        (
            "Frost days (<= 0 °C)",
            ed.fmt_num(yr.get("frost_days"), 0),
            ed.fmt_delta(yr.get("frost_days"), base.get("frost_days_mean"), "days", 0),
            theme.C_BLUE_DARK,
        ),
    ]
    gap = 4.0 * mm
    tw = (CONTENT_W - gap) / 2.0
    th = 24.0 * mm
    for idx, (lbl, val, delta, accent) in enumerate(tiles):
        col_i = idx % 2
        row_i = idx // 2
        tx = x0 + col_i * (tw + gap)
        ty = _y(114.0 + row_i * (th / mm + 4.0) + th / mm)
        theme.flat_rect(
            c, tx, ty, tw, th, fill=theme.C_PAPER, stroke=rt.border, line_width=rt.stroke_border
        )
        theme.flat_rect(c, tx, ty + th - 1.2 * mm, tw, 1.2 * mm, fill=accent)
        c.saveState()
        c.setFont(theme.font("sans"), 7.8)
        c.setFillColor(rt.muted)
        c.drawString(tx + 3.0 * mm, ty + th - 5.8 * mm, lbl)
        c.setFont(theme.font("sans_bold"), 15.0)
        c.setFillColor(theme.C_INK)
        c.drawString(tx + 3.0 * mm, ty + 8.5 * mm, val)
        c.setFont(theme.font("sans"), 7.2)
        c.setFillColor(rt.subtle)
        c.drawString(tx + 3.0 * mm, ty + 3.2 * mm, delta)
        c.restoreState()

    # Open-Meteo supplementary footnote strip.
    sun_str = ed.fmt_val(yr.get("om_sunshine_hours"), "h", 0)
    gust_str = ed.fmt_val(yr.get("om_wind_gusts_max_kmh"), "km/h", 1)
    c.saveState()
    c.setFont(theme.font("sans"), 7.6)
    c.setFillColor(rt.muted)
    c.drawCentredString(
        x0 + CONTENT_W / 2.0,
        _y(176.0),
        f"Open-Meteo context: sunshine {sun_str}  |  peak gust {gust_str}",
    )
    c.setFont(theme.font("sans"), 7.4)
    c.setFillColor(rt.subtle)
    c.drawCentredString(
        x0 + CONTENT_W / 2.0,
        _y(185.0),
        f"Garden archive: {ctx.archive_start_year}–{ctx.archive_end_year}  |  "
        f"Records through {rc.format_uk_date(ctx.latest_recorded_date)}",
    )
    c.restoreState()


def _draw_monthly_page(c: canvas.Canvas, is_left: bool, ctx: ed.ExportContext) -> None:
    x0 = _page_x0(is_left)
    rt = _t()
    bot_mm = _draw_page_banner(
        c,
        x0,
        f"Monthly summary ({ctx.selected_year})",
        "Garden max/min temperatures, rainfall, and Open-Meteo wind (km/h)",
    )
    rows = ed.compute_monthly_rows(ctx)
    top_mm = bot_mm + 4.5
    avail_h = (195.0 - top_mm) * mm
    row_h = avail_h / 12.0

    for idx, r in enumerate(rows):
        ry_bot = _y(top_mm + (idx + 1) * (row_h / mm))
        if idx % 2 == 1:
            theme.flat_rect(c, x0, ry_bot, CONTENT_W, row_h, fill=theme.C_TINT)
        c.saveState()
        c.setStrokeColor(rt.hairline)
        c.setLineWidth(rt.stroke_hairline)
        c.line(x0, ry_bot, x0 + CONTENT_W, ry_bot)

        cy = ry_bot + row_h / 2.0
        c.setFont(theme.font("sans_bold"), 8.5)
        c.setFillColor(theme.C_INK)
        c.drawString(x0 + 2.0 * mm, cy - 2.6, r["label"])

        if not r.get("has_data"):
            c.setFont(theme.font("sans"), 7.8)
            c.setFillColor(rt.subtle)
            c.drawString(x0 + 18.0 * mm, cy - 2.5, "No garden readings recorded")
            c.restoreState()
            continue

        theme.draw_weather_icon(c, x0 + 18.5 * mm, cy, min(8.2 * mm, row_h * 0.78), r["icon"])

        c.setFont(theme.font("sans_bold"), 8.5)
        c.setFillColor(theme.C_WARM_DARK)
        c.drawRightString(x0 + 44.0 * mm, cy - 2.5, ed.fmt_val(r["tmax"], "°C", 1))
        c.setFont(theme.font("sans"), 8.2)
        c.setFillColor(theme.C_BLUE_DARK)
        c.drawRightString(x0 + 62.0 * mm, cy - 2.5, ed.fmt_val(r["tmin"], "°C", 1))

        # Raindrop + total rainfall.
        theme.draw_raindrop(c, x0 + 70.0 * mm, cy, 4.0 * mm, theme.C_BLUE_DROP)
        c.setFont(theme.font("sans"), 8.2)
        c.setFillColor(theme.C_TEXT)
        c.drawRightString(x0 + 91.0 * mm, cy - 2.5, ed.fmt_val(r["rain"], "mm", 0))

        # Wind badge (Open-Meteo km/h).
        theme.draw_wind_badge(
            c,
            x0 + 105.0 * mm,
            cy,
            min(4.0 * mm, row_h * 0.34),
            r.get("wind_speed"),
            r.get("wind_dir"),
            min_font_pt=6.0,
            max_font_pt=7.5,
        )
        c.setFont(theme.font("sans"), 6.8)
        c.setFillColor(rt.subtle)
        c.drawString(x0 + 111.5 * mm, cy - 2.2, "km/h")
        c.restoreState()


def _draw_seasons_page(c: canvas.Canvas, is_left: bool, ctx: ed.ExportContext) -> None:
    x0 = _page_x0(is_left)
    rt = _t()
    bot_mm = _draw_page_banner(
        c,
        x0,
        f"Seasonal summary ({ctx.selected_year})",
        f"Garden temperature and rainfall vs {ctx.baseline_label}",
    )
    seasons = ed.compute_seasonal_rows(ctx)
    gap = 3.5 * mm
    cw = (CONTENT_W - gap) / 2.0
    ch = 36.0 * mm
    start_mm = bot_mm + 4.5

    for idx, s in enumerate(seasons):
        col_i = idx % 2
        row_i = idx // 2
        tx = x0 + col_i * (cw + gap)
        ty = _y(start_mm + row_i * (ch / mm + 3.5) + ch / mm)
        theme.flat_rect(
            c, tx, ty, cw, ch, fill=theme.C_PAPER, stroke=rt.border, line_width=rt.stroke_border
        )
        theme.flat_rect(c, tx, ty + ch - 1.1 * mm, cw, 1.1 * mm, fill=theme.C_BLUE)

        c.saveState()
        c.setFont(theme.font("sans_bold"), 9.2)
        c.setFillColor(theme.C_INK)
        c.drawString(tx + 3.0 * mm, ty + ch - 6.0 * mm, f"{s['label']} ({s['abbr']})")
        theme.draw_weather_icon(c, tx + cw - 9.0 * mm, ty + ch - 9.5 * mm, 9.5 * mm, s["icon"])

        c.setFont(theme.font("sans_bold"), 12.0)
        c.setFillColor(theme.C_WARM_DARK)
        c.drawString(tx + 3.0 * mm, ty + 17.5 * mm, ed.fmt_val(s["temp"], "°C", 1))
        td = s["temp_delta"]
        td_txt = f"{td:+.1f} °C vs avg" if td is not None else "—"
        c.setFont(theme.font("sans"), 7.0)
        c.setFillColor(rt.muted)
        c.drawString(tx + 3.0 * mm, ty + 13.0 * mm, td_txt)

        c.setFont(theme.font("sans_bold"), 10.5)
        c.setFillColor(theme.C_BLUE_DARK)
        c.drawString(tx + 3.0 * mm, ty + 6.5 * mm, ed.fmt_val(s["rain"], "mm", 0))
        rp = s["rain_pct"]
        rp_txt = f"{rp:+.0f}% vs avg" if rp is not None else "—"
        c.setFont(theme.font("sans"), 7.0)
        c.setFillColor(rt.muted)
        c.drawRightString(tx + cw - 3.0 * mm, ty + 6.5 * mm, rp_txt)
        c.restoreState()

    # Recent 5 years garden summary table.
    rec_top = start_mm + 2 * (ch / mm + 3.5) + 4.0
    sub_bot = _draw_page_subheading(
        c, x0, "Recent five years", "Annual garden readings (* partial year)", top_mm=rec_top
    )
    rows, notes = ed.compute_recent_years_rows(ctx, max_years=5)
    headers = [("Year", 0.0), ("Temp °C", 0.34), ("Rain mm", 0.56), ("Wet", 0.76), ("Frost", 0.94)]
    ty = _y(sub_bot + 3.5)
    c.saveState()
    c.setFont(theme.font("sans_bold"), 7.6)
    c.setFillColor(theme.C_INK)
    for lbl, frac in headers:
        if frac == 0.0:
            c.drawString(x0 + 2.0 * mm, ty, lbl)
        else:
            c.drawRightString(x0 + CONTENT_W * frac, ty, lbl)
    ty -= 2.0 * mm
    c.setStrokeColor(theme.C_BLUE)
    c.setLineWidth(0.9)
    c.line(x0, ty, x0 + CONTENT_W, ty)

    row_h = 7.0 * mm
    for idx, r in enumerate(rows):
        row_bot = ty - row_h
        if r["is_selected"]:
            c.setFillColor(theme.C_BLUE_SOFT)
            c.rect(x0, row_bot, CONTENT_W, row_h, stroke=0, fill=1)
        elif idx % 2 == 1:
            c.setFillColor(theme.C_TINT)
            c.rect(x0, row_bot, CONTENT_W, row_h, stroke=0, fill=1)
        c.setFont(theme.font("sans_bold" if r["is_selected"] else "sans"), 8.0)
        c.setFillColor(theme.C_INK)
        c.drawString(x0 + 2.0 * mm, row_bot + 2.2 * mm, r["year_label"])
        c.drawRightString(x0 + CONTENT_W * 0.34, row_bot + 2.2 * mm, r["temp_mid"])
        c.drawRightString(x0 + CONTENT_W * 0.56, row_bot + 2.2 * mm, r["precip"])
        c.drawRightString(x0 + CONTENT_W * 0.76, row_bot + 2.2 * mm, r["wet_days"])
        c.drawRightString(x0 + CONTENT_W * 0.94, row_bot + 2.2 * mm, r["frost_days"])
        c.setStrokeColor(rt.hairline)
        c.setLineWidth(rt.stroke_hairline)
        c.line(x0, row_bot, x0 + CONTENT_W, row_bot)
        ty = row_bot

    if notes:
        c.setFont(theme.font("sans"), 7.0)
        c.setFillColor(rt.subtle)
        c.drawString(x0, ty - 4.0 * mm, "* " + "; ".join(notes))
    c.restoreState()


def _draw_spread_heatmap_page(
    c: canvas.Canvas,
    ctx: ed.ExportContext,
    *,
    metric_col: str,
    title: str,
    subtitle: str,
    unit: str,
    mode: str,
    rotate_ccw: bool,
) -> None:
    """Draw centre-spread pages 4 and 5 (rotated 90° CCW in folded imposition)."""
    c.saveState()
    if rotate_ccw:
        c.translate(A5_W, 0)
        c.rotate(90)
    # In rotated/landscape coordinates the canvas is A5_H (210 mm) wide x A5_W (148.5 mm) tall.
    mx = 10.0 * mm
    my = 10.0 * mm
    w = A5_H - 2.0 * mx
    h = A5_W - 2.0 * my
    draw_calendar_heatmap(
        c,
        mx,
        my,
        w,
        h,
        ctx.year_df,
        ctx.selected_year,
        metric_col,
        title=title,
        subtitle=subtitle,
        unit=unit,
        mode=mode,
    )
    c.restoreState()


def _draw_wind_rose_page(c: canvas.Canvas, is_left: bool, ctx: ed.ExportContext) -> None:
    x0 = _page_x0(is_left)
    bot_mm = _draw_page_banner(
        c,
        x0,
        f"Wind rose ({ctx.selected_year})",
        "Daily wind speed and prevailing direction from Open-Meteo Yatton (km/h)",
    )
    y_bot = 14.0 * mm
    y_top = _y(bot_mm + 4.5)
    draw_wind_rose_panel(
        c,
        x0,
        y_bot,
        CONTENT_W,
        y_top - y_bot,
        ctx.year_df,
        speed_col="om_wind_mean_kmh",
        title="Mean daily wind speed (km/h)",
        subtitle="16-point compass distribution  |  Source: Open-Meteo Yatton",
    )


def _draw_trends_page(c: canvas.Canvas, is_left: bool, ctx: ed.ExportContext) -> None:
    x0 = _page_x0(is_left)
    bot_mm = _draw_page_banner(
        c,
        x0,
        "Long-term garden trends",
        f"Yatton Garden ({ctx.archive_start_year}–{ctx.archive_end_year}) vs {ctx.baseline_label}",
    )
    top_y = _y(bot_mm + 4.5)
    gap = 4.0 * mm
    avail_h = top_y - 14.0 * mm - gap
    h_each = avail_h / 2.0

    draw_anomaly_bar_chart(
        c,
        x0,
        top_y - h_each,
        CONTENT_W,
        h_each,
        ctx.garden_trend_series,
        ctx.selected_year,
        rolling_window=ctx.rolling_window,
    )
    draw_cumulative_rain_panel(
        c,
        x0,
        top_y - 2.0 * h_each - gap,
        CONTENT_W,
        h_each,
        ctx,
    )


def _draw_back_cover_page(c: canvas.Canvas, is_left: bool, ctx: ed.ExportContext) -> None:
    x0 = _page_x0(is_left)
    rt = _t()
    bot_mm = _draw_page_banner(
        c,
        x0,
        "All-time records and notes",
        f"Yatton Garden ({ctx.archive_start_year}–{ctx.archive_end_year})",
    )

    warm = rc.compute_top_records(
        ctx.daily,
        ctx.monthly,
        level="days",
        metric="temp_max_c",
        top_n=1,
        use_modelled_gaps=ctx.use_modelled_gaps,
    )
    cold = rc.compute_top_records(
        ctx.daily,
        ctx.monthly,
        level="days",
        metric="temp_min_c",
        ascending=True,
        top_n=1,
        use_modelled_gaps=ctx.use_modelled_gaps,
    )
    wet = rc.compute_top_records(ctx.daily, ctx.monthly, level="days", metric="precip_mm", top_n=1)
    dry_sp = rc.find_dry_spells(
        ctx.daily,
        include_trace_as_dry=True,
        use_modelled_gaps=ctx.use_modelled_gaps,
        top_n=1,
    )
    rec_rows: list[tuple[str, str, str]] = []
    if warm:
        rec_rows.append(("Warmest day", ed.fmt_val(warm[0]["value"], "°C", 1), warm[0]["label"]))
    if cold:
        rec_rows.append(("Coldest night", ed.fmt_val(cold[0]["value"], "°C", 1), cold[0]["label"]))
    if wet:
        rec_rows.append(("Wettest day", ed.fmt_val(wet[0]["value"], "mm", 1), wet[0]["label"]))
    if dry_sp:
        sp = dry_sp[0]
        rec_rows.append(
            ("Longest dry spell", f"{sp.days} days", rc.format_uk_date_short(sp.start_date))
        )

    cur_y = draw_records_table(
        c,
        x0,
        _y(bot_mm + 4.5),
        CONTENT_W,
        "Garden archive extremes",
        rec_rows,
        row_h=6.2 * mm,
    )

    # Concise About the data block (all 4 required points).
    cur_y -= 6.5 * mm
    c.saveState()
    c.setFont(theme.font("sans_bold"), 9.5)
    c.setFillColor(theme.C_BLUE)
    c.drawString(x0, cur_y, "About the data")
    cur_y -= 2.0 * mm
    c.setStrokeColor(rt.yellow)
    c.setLineWidth(1.4)
    c.line(x0, cur_y, x0 + CONTENT_W, cur_y)
    cur_y -= 4.5 * mm

    for title, body in ed.build_about_the_data_paragraphs(ctx):
        c.setFont(theme.font("sans_bold"), 7.6)
        c.setFillColor(theme.C_INK)
        c.drawString(x0, cur_y, title)
        cur_y -= 3.5 * mm
        c.setFont(theme.font("sans"), 7.2)
        c.setFillColor(theme.C_TEXT)
        for line in theme.wrap_lines(body, "sans", 7.2, CONTENT_W):
            c.drawString(x0, cur_y, line)
            cur_y -= 3.1 * mm
        cur_y -= 2.2 * mm

    c.setFont(theme.font("sans"), 6.8)
    c.setFillColor(rt.subtle)
    c.drawString(
        x0, 12.0 * mm, f"Generated {date.today().isoformat()}  |  Metric units only (°C, mm, km/h)"
    )
    c.restoreState()


def build_booklet_pdf_bytes(
    ctx: ed.ExportContext,
    *,
    fold_marks: bool = True,
    reader_order: bool = False,
    print_safe: bool = False,
    page_compression: int = 1,
) -> bytes:
    """Build the 8-page A5 booklet PDF (4 imposed A4 landscape pages by default)."""
    theme.register_fonts()
    with theme.print_safe_context(print_safe):

        def render_page(
            c: canvas.Canvas, page_num: int, is_left: bool, rotate_spread: bool = True
        ) -> None:
            if page_num == 1:
                _draw_cover_page(c, is_left, ctx)
            elif page_num == 2:
                _draw_monthly_page(c, is_left, ctx)
            elif page_num == 3:
                _draw_seasons_page(c, is_left, ctx)
            elif page_num == 4:
                _draw_spread_heatmap_page(
                    c,
                    ctx,
                    metric_col="temp_max_c",
                    title=f"Daily maximum temperature ({ctx.selected_year})",
                    subtitle="Yatton Garden thermometer readings (°C)",
                    unit="°C",
                    mode="temp",
                    rotate_ccw=rotate_spread,
                )
            elif page_num == 5:
                _draw_spread_heatmap_page(
                    c,
                    ctx,
                    metric_col="precip_mm",
                    title=f"Daily rainfall ({ctx.selected_year})",
                    subtitle="Yatton Garden copper rain-gauge totals (mm)",
                    unit="mm",
                    mode="rain",
                    rotate_ccw=rotate_spread,
                )
            elif page_num == 6:
                _draw_wind_rose_page(c, is_left, ctx)
            elif page_num == 7:
                _draw_trends_page(c, is_left, ctx)
            elif page_num == 8:
                _draw_back_cover_page(c, is_left, ctx)

        buf = io.BytesIO()
        if reader_order:
            c = canvas.Canvas(buf, pagesize=(A5_W, A5_H), pageCompression=page_compression)
            c.setTitle(f"{ctx.station_name} weather booklet {ctx.selected_year}")
            c.setAuthor(ctx.station_name)
            c.setSubject(
                f"8-page A5 weather booklet for {ctx.selected_year} vs {ctx.baseline_label}"
            )
            for pnum in range(1, 9):
                is_spread = pnum in (4, 5)
                is_left = pnum % 2 == 0
                if is_spread:
                    c.setPageSize((A5_H, A5_W))
                    c.setFillColor(theme.C_PAPER)
                    c.rect(0, 0, A5_H, A5_W, stroke=0, fill=1)
                    render_page(c, pnum, is_left=is_left, rotate_spread=False)
                    c.saveState()
                    c.setFont(theme.font("sans"), MIN_FONT_PT)
                    c.setFillColor(_t().muted)
                    if is_left:
                        c.drawString(BOTTOM_MARGIN, 4.0 * mm, str(pnum))
                    else:
                        c.drawRightString(A5_H - BOTTOM_MARGIN, 4.0 * mm, str(pnum))
                    c.restoreState()
                else:
                    c.setPageSize((A5_W, A5_H))
                    c.setFillColor(theme.C_PAPER)
                    c.rect(0, 0, A5_W, A5_H, stroke=0, fill=1)
                    render_page(c, pnum, is_left=is_left, rotate_spread=False)
                    _draw_page_number(c, pnum, is_left=is_left)
                c.showPage()
            c.save()
            return buf.getvalue()

        c = canvas.Canvas(buf, pagesize=landscape(A4), pageCompression=page_compression)
        c.setTitle(f"{ctx.station_name} weather booklet {ctx.selected_year}")
        c.setAuthor(ctx.station_name)
        c.setSubject(
            f"Foldable 8-page A5 weather booklet for {ctx.selected_year} vs {ctx.baseline_label}"
        )
        sheets = [(8, 1), (2, 7), (6, 3), (4, 5)]
        for left_p, right_p in sheets:
            c.setFillColor(theme.C_PAPER)
            c.rect(0, 0, PAGE_W, PAGE_H, stroke=0, fill=1)
            _draw_fold_marks(c, fold_marks)

            c.saveState()
            render_page(c, left_p, is_left=True, rotate_spread=True)
            _draw_page_number(c, left_p, is_left=True)
            c.restoreState()

            c.saveState()
            c.translate(A5_W, 0)
            render_page(c, right_p, is_left=False, rotate_spread=True)
            _draw_page_number(c, right_p, is_left=False)
            c.restoreState()
            c.showPage()

        c.save()
        return buf.getvalue()


def _parse_args(argv: Iterable[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Export a foldable 8-page A5 Yatton weather booklet on 2 A4 landscape sheets."
    )
    parser.add_argument(
        "--year", type=int, default=None, help="Year to export (default: latest full year)"
    )
    parser.add_argument("--out", type=Path, default=ed.DEFAULT_OUTPUT_DIR, help="Output directory")
    parser.add_argument("--output", type=Path, default=None, help="Explicit output PDF path")
    parser.add_argument(
        "--reader-order", action="store_true", help="Sequential 8-page A5 screen preview"
    )
    parser.add_argument(
        "--print-safe", action="store_true", help="Enable ink-saving print-safe overrides"
    )
    parser.add_argument("--no-fold-marks", action="store_true", help="Omit dashed fold guide ticks")
    return parser.parse_args(list(argv) if argv is not None else None)


def main(argv: Iterable[str] | None = None) -> None:
    args = _parse_args(argv)
    if args.output is not None:
        if not args.output.name or (args.output.exists() and args.output.is_dir()):
            print(
                f"Error: --output must be a file path, not a directory: {args.output}",
                file=sys.stderr,
            )
            raise SystemExit(2)
    elif args.out.exists() and not args.out.is_dir():
        print(f"Error: --out must be a directory path: {args.out}", file=sys.stderr)
        raise SystemExit(2)

    try:
        ctx = ed.load_export_context(selected_year=args.year)
        payload = build_booklet_pdf_bytes(
            ctx,
            fold_marks=not args.no_fold_marks,
            reader_order=args.reader_order,
            print_safe=args.print_safe,
        )
        if args.output is not None:
            out_path = args.output
        else:
            suffix = ""
            if args.reader_order:
                suffix += "_reader"
            if args.print_safe:
                suffix += "_print_safe"
            out_path = (
                args.out
                / f"yatton_booklet_{ctx.selected_year}{suffix}_{date.today().isoformat()}.pdf"
            )
        ed.atomic_write_bytes(out_path, payload)
    except (ValueError, FileNotFoundError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise SystemExit(1) from None
    print(f"Wrote booklet: {out_path} ({len(payload) / 1024:.1f} KB)")


if __name__ == "__main__":
    main()
