#!/usr/bin/env python3
# Export a digital-first or duplex-printable multi-page A4 Yatton weather PDF report.
"""Generate a multi-page A4 PDF report for Dad's Yatton garden weather archive.

Uses pure ReportLab vector drawing (zero Chrome or Kaleido dependency), reusing
``scripts/theme.py``, ``scripts/export_data.py``, and shared vector chart helpers
from ``scripts/export_booklet.py``.

Default mode (digital): mixed-orientation A4 (portrait for cover, table of
contents, summaries, records, and back page; landscape for wide daily heatmaps,
long-term garden trends, and wind roses) with clickable TOC links and PDF
outline bookmarks.

Flags:
  --print       Rotate landscape pages 90 degrees counter-clockwise onto portrait
                A4 sheets and strip digital-only links, TOC tip, and bookmarks.
  --duplex      Implies --print; adds a mirrored 18 mm inner / 10 mm outer
                binding gutter, alternates running footers, and pads to a
                multiple of 4 pages with 'About the data' on the back cover.
  --print-safe  Apply ink-saving overrides from scripts/theme.py.
"""

from __future__ import annotations

import argparse
import io
import math
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Callable, Iterable

import export_booklet as eb
import export_data as ed
import record_context as rc
import theme
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

PORTRAIT_W, PORTRAIT_H = A4
LANDSCAPE_W, LANDSCAPE_H = landscape(A4)

MARGIN_X = 14.0 * mm
MARGIN_TOP = 14.0 * mm
MARGIN_BOT = 14.0 * mm
GUTTER_SHIFT = 4.0 * mm  # 18 mm inner / 10 mm outer (content width stays 182 mm)

P_CONTENT_W = PORTRAIT_W - 2.0 * MARGIN_X
L_CONTENT_W = LANDSCAPE_W - 2.0 * MARGIN_X

SEC_OVERVIEW = "Overview and monthly breakdown"
SEC_ANNUAL = "Annual charts"
SEC_TRENDS = "Long-term garden trends"
SEC_RECORDS = "Records and notes"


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


@dataclass
class PageSpec:
    key: str
    section: str
    title: str
    is_landscape: bool
    render_fn: Callable[[canvas.Canvas], None]


def _page_gutter_dx(page_num: int, duplex: bool) -> float:
    if not duplex:
        return 0.0
    return -GUTTER_SHIFT if (page_num % 2 == 0) else GUTTER_SHIFT


def _begin_page(
    c: canvas.Canvas,
    is_landscape: bool,
    print_rotate: bool,
    gutter_dx: float = 0.0,
) -> bool:
    if is_landscape and not print_rotate:
        c.setPageSize((LANDSCAPE_W, LANDSCAPE_H))
        c.setFillColor(theme.C_PAPER)
        c.rect(0, 0, LANDSCAPE_W, LANDSCAPE_H, stroke=0, fill=1)
        if gutter_dx != 0.0:
            c.saveState()
            c.translate(gutter_dx, 0)
            return True
        return False
    if is_landscape and print_rotate:
        c.setPageSize((PORTRAIT_W, PORTRAIT_H))
        c.setFillColor(theme.C_PAPER)
        c.rect(0, 0, PORTRAIT_W, PORTRAIT_H, stroke=0, fill=1)
        c.saveState()
        if gutter_dx != 0.0:
            c.translate(gutter_dx, 0)
        c.translate(PORTRAIT_W, 0)
        c.rotate(90)
        return True
    c.setPageSize((PORTRAIT_W, PORTRAIT_H))
    c.setFillColor(theme.C_PAPER)
    c.rect(0, 0, PORTRAIT_W, PORTRAIT_H, stroke=0, fill=1)
    if gutter_dx != 0.0:
        c.saveState()
        c.translate(gutter_dx, 0)
        return True
    return False


def _draw_running_footer(
    c: canvas.Canvas,
    page_w: float,
    ctx: ed.ExportContext,
    section_name: str,
    page_num: int,
    total_pages: int,
    mirror_even: bool = False,
    rotated_landscape: bool = False,
) -> None:
    rt = _t()
    c.saveState()
    rule_y = rt.footer_rule_y_mm * mm
    text_y = rt.footer_text_y_mm * mm
    if rotated_landscape:
        text_y = max(text_y, MARGIN_BOT)
        rule_y = max(rule_y, text_y + 3.5 * mm)
    c.setStrokeColor(rt.hairline)
    c.setLineWidth(rt.stroke_hairline)
    c.line(MARGIN_X, rule_y, page_w - MARGIN_X, rule_y)

    c.setFont(theme.font("sans"), 7.5)
    c.setFillColor(rt.muted)
    left_label = f"{ctx.station_name} {ctx.selected_year}  |  {section_name}"
    right_label = f"Page {page_num} of {total_pages}"
    if mirror_even and (page_num % 2 == 0):
        c.drawString(MARGIN_X, text_y, right_label)
        c.drawRightString(page_w - MARGIN_X, text_y, left_label)
    else:
        c.drawString(MARGIN_X, text_y, left_label)
        c.drawRightString(page_w - MARGIN_X, text_y, right_label)
    c.restoreState()


def _draw_cover_page(c: canvas.Canvas, ctx: ed.ExportContext) -> None:
    rt = _t()
    theme.draw_forecast_banner(
        c,
        MARGIN_X,
        PORTRAIT_H - MARGIN_TOP - 46.0 * mm,
        P_CONTENT_W,
        46.0 * mm,
        f"{ctx.station_name} weather report {ctx.selected_year}",
        (
            f"{ctx.subtitle}  |  {ctx.coords_label}  |  "
            f"Garden archive {ctx.archive_start_year}–{ctx.archive_end_year}"
        ),
        title_pt=24.0,
        subtitle_pt=9.5,
    )

    icon_key = ed.pick_period_icon(ctx.year_df)
    theme.draw_weather_icon(c, PORTRAIT_W / 2.0, PORTRAIT_H - 96.0 * mm, 26.0 * mm, icon_key)

    hook = ed.build_cover_hook(ctx)
    phrase = ed.build_cover_phrase(ctx)
    c.saveState()
    c.setFont(theme.font("sans_bold"), 15.0)
    c.setFillColor(theme.C_INK)
    c.drawCentredString(PORTRAIT_W / 2.0, PORTRAIT_H - 122.0 * mm, hook)
    c.setFont(theme.font("sans"), 10.5)
    c.setFillColor(rt.muted)
    py = PORTRAIT_H - 131.0 * mm
    for line in theme.wrap_lines(phrase, "sans", 10.5, P_CONTENT_W - 14.0 * mm)[:3]:
        c.drawCentredString(PORTRAIT_W / 2.0, py, line)
        py -= 5.2 * mm
    c.restoreState()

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
        (
            "Sunshine (Open-Meteo)",
            ed.fmt_val(yr.get("om_sunshine_hours"), "h", 0),
            ed.fmt_delta(yr.get("om_sunshine_hours"), base.get("om_sunshine_hours"), "h", 0),
            rt.yellow_line,
        ),
        (
            "Peak wind gust (Open-Meteo)",
            ed.fmt_val(yr.get("om_wind_gusts_max_kmh"), "km/h", 1),
            "Open-Meteo Yatton daily max",
            theme.C_WIND,
        ),
    ]
    gap = 5.0 * mm
    tw = (P_CONTENT_W - gap) / 2.0
    th = 27.0 * mm
    grid_top = PORTRAIT_H - 150.0 * mm
    for idx, (lbl, val, delta, accent) in enumerate(tiles):
        col_i = idx % 2
        row_i = idx // 2
        tx = MARGIN_X + col_i * (tw + gap)
        ty = grid_top - (row_i + 1) * th - row_i * gap
        theme.flat_rect(
            c, tx, ty, tw, th, fill=theme.C_PAPER, stroke=rt.border, line_width=rt.stroke_border
        )
        theme.flat_rect(c, tx, ty + th - 1.4 * mm, tw, 1.4 * mm, fill=accent)
        c.saveState()
        c.setFont(theme.font("sans"), 8.5)
        c.setFillColor(rt.muted)
        c.drawString(tx + 4.0 * mm, ty + th - 6.8 * mm, lbl)
        c.setFont(theme.font("sans_bold"), 18.0)
        c.setFillColor(theme.C_INK)
        c.drawString(tx + 4.0 * mm, ty + 9.5 * mm, val)
        c.setFont(theme.font("sans"), 7.8)
        c.setFillColor(rt.subtle)
        c.drawString(tx + 4.0 * mm, ty + 3.6 * mm, delta)
        c.restoreState()

    c.saveState()
    c.setFont(theme.font("sans"), 8.2)
    c.setFillColor(rt.subtle)
    c.drawCentredString(
        PORTRAIT_W / 2.0,
        MARGIN_BOT + 12.0 * mm,
        (
            f"Latest garden record: {rc.format_uk_date(ctx.latest_recorded_date)}  |  "
            "Metric units (°C, mm, km/h, hPa)"
        ),
    )
    c.drawCentredString(
        PORTRAIT_W / 2.0,
        MARGIN_BOT + 6.0 * mm,
        "Prepared from Dad's Yatton garden records with supplementary Open-Meteo Yatton context",
    )
    c.restoreState()


def _draw_toc_page(
    c: canvas.Canvas,
    toc_entries: list[tuple[PageSpec, int]],
    ctx: ed.ExportContext,
    *,
    print_mode: bool,
) -> None:
    rt = _t()
    bh = theme.draw_forecast_banner(
        c,
        MARGIN_X,
        PORTRAIT_H - MARGIN_TOP - 22.0 * mm,
        P_CONTENT_W,
        22.0 * mm,
        "Contents",
        f"{ctx.station_name} {ctx.selected_year} weather report",
    )
    cur_y = PORTRAIT_H - MARGIN_TOP - bh - 12.0 * mm
    if not print_mode:
        c.saveState()
        c.setFont(theme.font("sans"), 8.5)
        c.setFillColor(rt.muted)
        c.drawString(MARGIN_X, cur_y, "Click any entry below to jump directly to that page.")
        c.restoreState()
        cur_y -= 9.0 * mm

    last_section = ""
    for spec, pnum in toc_entries:
        if spec.section != last_section:
            last_section = spec.section
            cur_y -= 3.5 * mm
            c.saveState()
            c.setFont(theme.font("sans_bold"), 10.0)
            c.setFillColor(theme.C_BLUE)
            c.drawString(MARGIN_X, cur_y, spec.section)
            c.setStrokeColor(rt.yellow)
            c.setLineWidth(1.2)
            c.line(MARGIN_X, cur_y - 2.0 * mm, PORTRAIT_W - MARGIN_X, cur_y - 2.0 * mm)
            c.restoreState()
            cur_y -= 8.0 * mm

        c.saveState()
        c.setFont(theme.font("sans"), 9.5)
        c.setFillColor(theme.C_TEXT)
        c.drawString(MARGIN_X + 3.0 * mm, cur_y, spec.title)
        c.setFont(theme.font("sans_bold"), 9.5)
        c.setFillColor(theme.C_INK)
        c.drawRightString(PORTRAIT_W - MARGIN_X - 2.0 * mm, cur_y, str(pnum))
        c.setStrokeColor(rt.hairline)
        c.setLineWidth(rt.stroke_hairline)
        c.line(
            MARGIN_X + 3.0 * mm,
            cur_y - 2.2 * mm,
            PORTRAIT_W - MARGIN_X - 2.0 * mm,
            cur_y - 2.2 * mm,
        )
        c.restoreState()

        if not print_mode:
            c.linkRect(
                "",
                spec.key,
                (MARGIN_X, cur_y - 2.0 * mm, PORTRAIT_W - MARGIN_X, cur_y + 4.5 * mm),
                relative=0,
                thickness=0,
            )
        cur_y -= 7.8 * mm


def _draw_monthly_seasonal_page(c: canvas.Canvas, ctx: ed.ExportContext) -> None:
    rt = _t()
    bh = theme.draw_forecast_banner(
        c,
        MARGIN_X,
        PORTRAIT_H - MARGIN_TOP - 22.0 * mm,
        P_CONTENT_W,
        22.0 * mm,
        f"Monthly and seasonal summary ({ctx.selected_year})",
        f"Dad's garden readings compared against the {ctx.baseline_label} baseline",
    )
    top_y = PORTRAIT_H - MARGIN_TOP - bh - 7.0 * mm

    # Monthly table.
    cols = [
        ("Month", 0.0, False),
        ("Max °C", 0.24, True),
        ("Min °C", 0.36, True),
        ("Mid °C", 0.48, True),
        ("Rain mm", 0.62, True),
        ("Wet", 0.72, True),
        ("Frost", 0.82, True),
        ("Wind km/h", 0.98, True),
    ]
    c.saveState()
    c.setFont(theme.font("sans_bold"), 8.0)
    c.setFillColor(theme.C_INK)
    for lbl, frac, right in cols:
        cx = MARGIN_X + P_CONTENT_W * frac
        if right:
            c.drawRightString(cx, top_y, lbl)
        else:
            c.drawString(cx + 1.5 * mm, top_y, lbl)
    cur_y = top_y - 2.2 * mm
    c.setStrokeColor(theme.C_BLUE)
    c.setLineWidth(1.0)
    c.line(MARGIN_X, cur_y, PORTRAIT_W - MARGIN_X, cur_y)

    row_h = 6.9 * mm
    m_rows = ed.compute_monthly_rows(ctx)
    for idx, r in enumerate(m_rows):
        rb = cur_y - row_h
        if idx % 2 == 1:
            c.setFillColor(theme.C_TINT)
            c.rect(MARGIN_X, rb, P_CONTENT_W, row_h, stroke=0, fill=1)
        c.setFont(theme.font("sans_bold"), 8.0)
        c.setFillColor(theme.C_INK)
        c.drawString(MARGIN_X + 1.5 * mm, rb + 2.2 * mm, r.get("full_label", r["label"]))
        c.setFont(theme.font("sans"), 8.0)
        c.setFillColor(theme.C_TEXT)
        if r.get("has_data"):
            c.drawRightString(
                MARGIN_X + P_CONTENT_W * 0.24, rb + 2.2 * mm, ed.fmt_num(r["tmax"], 1)
            )
            c.drawRightString(
                MARGIN_X + P_CONTENT_W * 0.36, rb + 2.2 * mm, ed.fmt_num(r["tmin"], 1)
            )
            c.drawRightString(
                MARGIN_X + P_CONTENT_W * 0.48, rb + 2.2 * mm, ed.fmt_num(r["tmid"], 1)
            )
            c.drawRightString(
                MARGIN_X + P_CONTENT_W * 0.62, rb + 2.2 * mm, ed.fmt_num(r["rain"], 1)
            )
            c.drawRightString(
                MARGIN_X + P_CONTENT_W * 0.72, rb + 2.2 * mm, ed.fmt_num(r["wet_days"], 0)
            )
            c.drawRightString(
                MARGIN_X + P_CONTENT_W * 0.82, rb + 2.2 * mm, ed.fmt_num(r["frost_days"], 0)
            )
            c.drawRightString(
                MARGIN_X + P_CONTENT_W * 0.98, rb + 2.2 * mm, ed.fmt_num(r["wind_speed"], 1)
            )
        else:
            c.setFillColor(rt.subtle)
            c.drawString(MARGIN_X + P_CONTENT_W * 0.20, rb + 2.2 * mm, "No recorded data")
        c.setStrokeColor(rt.hairline)
        c.setLineWidth(rt.stroke_hairline)
        c.line(MARGIN_X, rb, PORTRAIT_W - MARGIN_X, rb)
        cur_y = rb
    c.restoreState()

    # 4 seasonal cards.
    cur_y -= 9.0 * mm
    c.saveState()
    c.setFont(theme.font("sans_bold"), 10.0)
    c.setFillColor(theme.C_BLUE)
    c.drawString(MARGIN_X, cur_y, "Meteorological seasons")
    c.restoreState()
    cur_y -= 4.0 * mm

    seasons = ed.compute_seasonal_rows(ctx)
    sgap = 4.0 * mm
    sw = (P_CONTENT_W - 3.0 * sgap) / 4.0
    sh = 34.0 * mm
    for i, s in enumerate(seasons):
        sx = MARGIN_X + i * (sw + sgap)
        sy = cur_y - sh
        theme.flat_rect(
            c, sx, sy, sw, sh, fill=theme.C_PAPER, stroke=rt.border, line_width=rt.stroke_border
        )
        theme.flat_rect(c, sx, sy + sh - 1.2 * mm, sw, 1.2 * mm, fill=theme.C_BLUE)
        c.saveState()
        c.setFont(theme.font("sans_bold"), 8.5)
        c.setFillColor(theme.C_INK)
        c.drawString(sx + 2.5 * mm, sy + sh - 5.5 * mm, f"{s['label']} ({s['abbr']})")
        theme.draw_weather_icon(c, sx + sw - 7.5 * mm, sy + sh - 8.5 * mm, 8.5 * mm, s["icon"])
        c.setFont(theme.font("sans_bold"), 11.0)
        c.setFillColor(theme.C_WARM_DARK)
        c.drawString(sx + 2.5 * mm, sy + 15.5 * mm, ed.fmt_val(s["temp"], "°C", 1))
        c.setFont(theme.font("sans"), 7.0)
        c.setFillColor(rt.muted)
        td = _finite_float(s["temp_delta"])
        c.drawString(
            sx + 2.5 * mm, sy + 11.2 * mm, f"{td:+.1f} °C vs avg" if td is not None else "—"
        )
        c.setFont(theme.font("sans_bold"), 9.5)
        c.setFillColor(theme.C_BLUE_DARK)
        c.drawString(sx + 2.5 * mm, sy + 5.6 * mm, ed.fmt_val(s["rain"], "mm", 0))
        rp = _finite_float(s["rain_pct"])
        c.setFont(theme.font("sans"), 6.8)
        c.setFillColor(rt.muted)
        c.drawRightString(
            sx + sw - 2.5 * mm, sy + 5.6 * mm, f"{rp:+.0f}%" if rp is not None else "—"
        )
        c.restoreState()

    # Recent five years table.
    rec_top = cur_y - sh - 10.0 * mm
    c.saveState()
    c.setFont(theme.font("sans_bold"), 10.0)
    c.setFillColor(theme.C_BLUE)
    c.drawString(MARGIN_X, rec_top, "Recent five years (garden record)")
    rec_top -= 4.5 * mm
    rcols = [
        ("Year", 0.0, False),
        ("Midrange °C", 0.30, True),
        ("Rain mm", 0.50, True),
        ("Wet days", 0.68, True),
        ("Frost days", 0.84, True),
        ("Sunshine h*", 0.98, True),
    ]
    c.setFont(theme.font("sans_bold"), 8.0)
    c.setFillColor(theme.C_INK)
    for lbl, frac, right in rcols:
        cx = MARGIN_X + P_CONTENT_W * frac
        if right:
            c.drawRightString(cx, rec_top, lbl)
        else:
            c.drawString(cx + 1.5 * mm, rec_top, lbl)
    cur_y = rec_top - 2.0 * mm
    c.setStrokeColor(theme.C_BLUE)
    c.setLineWidth(1.0)
    c.line(MARGIN_X, cur_y, PORTRAIT_W - MARGIN_X, cur_y)

    r_rows, r_notes = ed.compute_recent_years_rows(ctx, max_years=5)
    rh = 7.2 * mm
    for idx, r in enumerate(r_rows):
        rb = cur_y - rh
        if r["is_selected"]:
            c.setFillColor(theme.C_BLUE_SOFT)
            c.rect(MARGIN_X, rb, P_CONTENT_W, rh, stroke=0, fill=1)
        elif idx % 2 == 1:
            c.setFillColor(theme.C_TINT)
            c.rect(MARGIN_X, rb, P_CONTENT_W, rh, stroke=0, fill=1)
        c.setFont(theme.font("sans_bold" if r["is_selected"] else "sans"), 8.2)
        c.setFillColor(theme.C_INK)
        c.drawString(MARGIN_X + 1.5 * mm, rb + 2.3 * mm, r["year_label"])
        c.drawRightString(MARGIN_X + P_CONTENT_W * 0.30, rb + 2.3 * mm, r["temp_mid"])
        c.drawRightString(MARGIN_X + P_CONTENT_W * 0.50, rb + 2.3 * mm, r["precip"])
        c.drawRightString(MARGIN_X + P_CONTENT_W * 0.68, rb + 2.3 * mm, r["wet_days"])
        c.drawRightString(MARGIN_X + P_CONTENT_W * 0.84, rb + 2.3 * mm, r["frost_days"])
        c.drawRightString(MARGIN_X + P_CONTENT_W * 0.98, rb + 2.3 * mm, r["sun_hours"])
        c.setStrokeColor(rt.hairline)
        c.setLineWidth(rt.stroke_hairline)
        c.line(MARGIN_X, rb, PORTRAIT_W - MARGIN_X, rb)
        cur_y = rb

    c.setFont(theme.font("sans"), 7.0)
    c.setFillColor(rt.subtle)
    note_txt = "* Sunshine duration from Open-Meteo Yatton."
    if r_notes:
        note_txt += "  Partial year: " + "; ".join(r_notes)
    c.drawString(MARGIN_X, cur_y - 4.2 * mm, note_txt)
    c.restoreState()


def _draw_heatmaps_landscape_page(c: canvas.Canvas, ctx: ed.ExportContext) -> None:
    bh = theme.draw_forecast_banner(
        c,
        MARGIN_X,
        LANDSCAPE_H - MARGIN_TOP - 18.0 * mm,
        L_CONTENT_W,
        18.0 * mm,
        f"Daily calendar heatmaps ({ctx.selected_year})",
        "Yatton Garden observed daily maximum temperature (°C) and rainfall (mm)",
    )
    top_y = LANDSCAPE_H - MARGIN_TOP - bh - 5.0 * mm
    bot_y = MARGIN_BOT + 12.0 * mm
    gap = 5.0 * mm
    h_each = (top_y - bot_y - gap) / 2.0

    eb.draw_calendar_heatmap(
        c,
        MARGIN_X,
        top_y - h_each,
        L_CONTENT_W,
        h_each,
        ctx.year_df,
        ctx.selected_year,
        "temp_max_c",
        title="Daily maximum temperature (°C)",
        subtitle="Warmer days in amber/red, cooler days in cerulean/navy",
        unit="°C",
        mode="temp",
    )
    eb.draw_calendar_heatmap(
        c,
        MARGIN_X,
        bot_y,
        L_CONTENT_W,
        h_each,
        ctx.year_df,
        ctx.selected_year,
        "precip_mm",
        title="Daily rainfall (mm)",
        subtitle="Dry days stay off-white; heavier rainfall deepens to dark blue",
        unit="mm",
        mode="rain",
    )


def _draw_cumulative_and_monthly_page(c: canvas.Canvas, ctx: ed.ExportContext) -> None:
    rt = _t()
    bh = theme.draw_forecast_banner(
        c,
        MARGIN_X,
        PORTRAIT_H - MARGIN_TOP - 22.0 * mm,
        P_CONTENT_W,
        22.0 * mm,
        f"Rainfall progression and monthly comparison ({ctx.selected_year})",
        f"Garden running total and monthly bars versus {ctx.baseline_label}",
    )
    top_y = PORTRAIT_H - MARGIN_TOP - bh - 6.0 * mm
    bot_y = MARGIN_BOT + 13.0 * mm
    gap = 6.0 * mm
    h_cum = (top_y - bot_y - gap) * 0.50
    h_bars = top_y - bot_y - gap - h_cum

    eb.draw_cumulative_rain_panel(c, MARGIN_X, top_y - h_cum, P_CONTENT_W, h_cum, ctx)

    # Monthly rainfall bars vs baseline.
    bx, by, bw, bh_panel = MARGIN_X, bot_y, P_CONTENT_W, h_bars
    theme.flat_rect(
        c, bx, by, bw, bh_panel, fill=theme.C_PAPER, stroke=rt.border, line_width=rt.stroke_border
    )
    c.saveState()
    c.setFont(theme.font("sans_bold"), 9.2)
    c.setFillColor(theme.C_INK)
    c.drawString(
        bx + 3.2 * mm, by + bh_panel - 5.2 * mm, "Monthly garden rainfall vs 1991–2020 average (mm)"
    )
    c.setFont(theme.font("sans"), 7.2)
    c.setFillColor(rt.muted)
    c.drawString(
        bx + 3.2 * mm,
        by + bh_panel - 8.5 * mm,
        "Blue bars: selected year  |  Black line markers: 1991–2020 monthly mean",
    )
    c.restoreState()

    m_rows = ed.compute_monthly_rows(ctx)
    vals = [
        v
        for r in m_rows
        for v in (_finite_float(r.get("rain")), _finite_float(r.get("base_rain")))
        if v is not None and v >= 0.0
    ]
    y_max = max(60.0, math.ceil((max(vals) if vals else 120.0) / 20.0) * 20.0)
    px0, px1 = bx + 11.5 * mm, bx + bw - 4.0 * mm
    py0, py1 = by + 8.5 * mm, by + bh_panel - 12.5 * mm
    pw, ph = px1 - px0, py1 - py0
    slot_w = pw / 12.0

    def _sy(v: float) -> float:
        return py0 + (v / y_max) * ph

    c.saveState()
    c.setFont(theme.font("sans"), 6.8)
    for k in range(5):
        tv = y_max * k / 4.0
        ty = _sy(tv)
        c.setStrokeColor(rt.hairline)
        c.setLineWidth(rt.stroke_hairline)
        c.line(px0, ty, px1, ty)
        c.setFillColor(rt.subtle)
        c.drawRightString(px0 - 1.5 * mm, ty - 2.0, ed.fmt_num(tv, 0))
    c.restoreState()

    for i, r in enumerate(m_rows):
        cx = px0 + (i + 0.5) * slot_w
        rv = _finite_float(r.get("rain"))
        if rv is not None and rv >= 0.0:
            bar_w = slot_w * 0.58
            c.setFillColor(theme.C_BLUE_DROP)
            c.rect(cx - bar_w / 2.0, py0, bar_w, max(0.5, _sy(rv) - py0), stroke=0, fill=1)
        bv = _finite_float(r.get("base_rain"))
        if bv is not None and bv >= 0.0:
            c.saveState()
            c.setStrokeColor(theme.C_INK)
            c.setLineWidth(1.4)
            c.line(cx - slot_w * 0.34, _sy(bv), cx + slot_w * 0.34, _sy(bv))
            c.restoreState()
        c.saveState()
        c.setFont(theme.font("sans"), 7.0)
        c.setFillColor(rt.subtle)
        c.drawCentredString(cx, py0 - 4.0 * mm, r["label"])
        c.restoreState()


def _draw_garden_trends_landscape_page(c: canvas.Canvas, ctx: ed.ExportContext) -> None:
    rt = _t()
    bh = theme.draw_forecast_banner(
        c,
        MARGIN_X,
        LANDSCAPE_H - MARGIN_TOP - 18.0 * mm,
        L_CONTENT_W,
        18.0 * mm,
        f"Long-term garden trends ({ctx.archive_start_year}–{ctx.archive_end_year})",
        "Computed directly from Dad's Yatton Garden archive "
        "(temperature anomaly and annual rainfall)",
    )
    top_y = LANDSCAPE_H - MARGIN_TOP - bh - 5.0 * mm
    bot_y = MARGIN_BOT + 12.0 * mm
    gap = 5.0 * mm
    stripes_h = 18.0 * mm
    main_h = top_y - bot_y - stripes_h - gap
    col_w = (L_CONTENT_W - gap) / 2.0

    # Left: annual temperature anomaly bars + rolling mean.
    eb.draw_anomaly_bar_chart(
        c,
        MARGIN_X,
        bot_y + stripes_h + gap,
        col_w,
        main_h,
        ctx.garden_trend_series,
        ctx.selected_year,
        title="Annual garden temperature anomaly (°C)",
        subtitle=f"Versus {ctx.baseline_label} garden midrange baseline",
        rolling_window=ctx.rolling_window,
    )

    # Right: annual garden rainfall bars.
    rx = MARGIN_X + col_w + gap
    ry = bot_y + stripes_h + gap
    theme.flat_rect(
        c, rx, ry, col_w, main_h, fill=theme.C_PAPER, stroke=rt.border, line_width=rt.stroke_border
    )
    c.saveState()
    c.setFont(theme.font("sans_bold"), 9.2)
    c.setFillColor(theme.C_INK)
    c.drawString(rx + 3.2 * mm, ry + main_h - 5.0 * mm, "Annual garden rainfall totals (mm)")
    c.setFont(theme.font("sans"), 7.2)
    c.setFillColor(rt.muted)
    c.drawString(
        rx + 3.2 * mm, ry + main_h - 8.2 * mm, "Complete rain-gauge years from Yatton Garden"
    )
    c.restoreState()

    r_df = ctx.garden_trend_series[
        ctx.garden_trend_series["passes_rain_year"].astype(bool)
        & ctx.garden_trend_series["precip_mm"].map(
            lambda v: (fv := _finite_float(v)) is not None and fv >= 0.0
        )
    ].sort_values("year")
    if not r_df.empty:
        px0, px1 = rx + 11.5 * mm, rx + col_w - 3.5 * mm
        py0, py1 = ry + 7.5 * mm, ry + main_h - 11.5 * mm
        pw, ph = px1 - px0, py1 - py0
        y_max = max(800.0, math.ceil(float(r_df["precip_mm"].max()) / 200.0) * 200.0)
        c.saveState()
        c.setFont(theme.font("sans"), 6.6)
        for k in range(5):
            tv = y_max * k / 4.0
            ty = py0 + (tv / y_max) * ph
            c.setStrokeColor(rt.hairline)
            c.setLineWidth(rt.stroke_hairline)
            c.line(px0, ty, px1, ty)
            c.setFillColor(rt.subtle)
            c.drawRightString(px0 - 1.4 * mm, ty - 2.0, ed.fmt_num(tv, 0))
        c.restoreState()
        n_yrs = len(r_df)
        slot_w = pw / max(1, n_yrs)
        bar_w = max(1.0, slot_w * 0.72)
        step = 10 if n_yrs >= 25 else (5 if n_yrs >= 12 else 2)
        for i, (_, row) in enumerate(r_df.iterrows()):
            yr = int(row["year"])
            val = float(row["precip_mm"])
            c.setFillColor(theme.C_BLUE_DARK if yr == ctx.selected_year else theme.C_BLUE_DROP)
            c.rect(
                px0 + i * slot_w + (slot_w - bar_w) / 2.0,
                py0,
                bar_w,
                (val / y_max) * ph,
                stroke=0,
                fill=1,
            )
            if yr % step == 0 or i == 0 or i == n_yrs - 1:
                c.saveState()
                c.setFont(theme.font("sans"), 6.6)
                c.setFillColor(rt.subtle)
                c.drawCentredString(px0 + (i + 0.5) * slot_w, py0 - 4.0 * mm, str(yr))
                c.restoreState()

    # Bottom full-width garden warming stripes.
    theme.flat_rect(
        c,
        MARGIN_X,
        bot_y,
        L_CONTENT_W,
        stripes_h,
        fill=theme.C_PAPER,
        stroke=rt.border,
        line_width=rt.stroke_border,
    )
    s_src = ctx.garden_trend_series
    if "passes_temp_year" in s_src.columns and s_src["passes_temp_year"].astype(bool).any():
        s_src = s_src[s_src["passes_temp_year"].astype(bool)]
    elif "is_complete_year" in s_src.columns and s_src["is_complete_year"].astype(bool).any():
        s_src = s_src[s_src["is_complete_year"].astype(bool)]
    s_df = s_src[s_src["temp_anomaly_c"].map(lambda v: _finite_float(v) is not None)].sort_values(
        "year"
    )
    if not s_df.empty:
        sx0, sx1 = MARGIN_X + 3.0 * mm, MARGIN_X + L_CONTENT_W - 3.0 * mm
        sy0, sh = bot_y + 3.0 * mm, stripes_h - 8.2 * mm
        max_abs = max(0.5, float(s_df["temp_anomaly_c"].abs().max()))
        sw = (sx1 - sx0) / len(s_df)
        for i, (_, row) in enumerate(s_df.iterrows()):
            c.setFillColor(theme.stripe_color(float(row["temp_anomaly_c"]), max_abs))
            c.rect(sx0 + i * sw, sy0, sw + 0.15, sh, stroke=0, fill=1)
        c.saveState()
        c.setFont(theme.font("sans_bold"), 7.2)
        c.setFillColor(theme.C_INK)
        c.drawString(
            sx0,
            bot_y + stripes_h - 4.0 * mm,
            f"Garden warming stripes ({int(s_df['year'].min())}–{int(s_df['year'].max())})",
        )
        c.setFont(theme.font("sans"), 6.8)
        c.setFillColor(rt.muted)
        c.drawRightString(
            sx1, bot_y + stripes_h - 4.0 * mm, "Cooler (blue) to warmer (red) vs 1991–2020"
        )
        c.restoreState()


def _draw_wind_context_landscape_page(c: canvas.Canvas, ctx: ed.ExportContext) -> None:
    rt = _t()
    bh = theme.draw_forecast_banner(
        c,
        MARGIN_X,
        LANDSCAPE_H - MARGIN_TOP - 18.0 * mm,
        L_CONTENT_W,
        18.0 * mm,
        f"Wind rose and supplementary context ({ctx.selected_year})",
        "Wind (km/h), pressure (hPa), sunshine (h), and snowfall (cm) from Open-Meteo Yatton",
    )
    top_y = LANDSCAPE_H - MARGIN_TOP - bh - 5.0 * mm
    bot_y = MARGIN_BOT + 12.0 * mm
    gap = 5.0 * mm
    strip_h = 24.0 * mm
    rose_h = top_y - bot_y - strip_h - gap
    col_w = (L_CONTENT_W - gap) / 2.0

    eb.draw_wind_rose_panel(
        c,
        MARGIN_X,
        bot_y + strip_h + gap,
        col_w,
        rose_h,
        ctx.year_df,
        speed_col="om_wind_mean_kmh",
        title="Mean daily wind speed (km/h)",
        subtitle="16-point compass distribution  |  Open-Meteo Yatton",
    )
    eb.draw_wind_rose_panel(
        c,
        MARGIN_X + col_w + gap,
        bot_y + strip_h + gap,
        col_w,
        rose_h,
        ctx.year_df,
        speed_col="om_wind_gusts_max_kmh",
        title="Peak daily wind gusts (km/h)",
        subtitle="16-point compass distribution  |  Open-Meteo Yatton",
    )

    yr_df = ctx.year_df
    pressure = (
        yr_df["om_surface_pressure_mean_hpa"].mean()
        if "om_surface_pressure_mean_hpa" in yr_df.columns
        else None
    )
    sun = (
        yr_df["om_sunshine_hours"].sum(min_count=1)
        if "om_sunshine_hours" in yr_df.columns
        else None
    )
    snow = yr_df["om_snowfall_cm"].sum(min_count=1) if "om_snowfall_cm" in yr_df.columns else None
    peak_gust = (
        yr_df["om_wind_gusts_max_kmh"].max() if "om_wind_gusts_max_kmh" in yr_df.columns else None
    )
    cards = [
        ("Mean surface pressure", ed.fmt_val(pressure, "hPa", 1)),
        ("Total sunshine", ed.fmt_val(sun, "h", 0)),
        ("Total snowfall", ed.fmt_val(snow, "cm", 1)),
        ("Peak daily gust", ed.fmt_val(peak_gust, "km/h", 1)),
    ]
    cw = (L_CONTENT_W - 3.0 * gap) / 4.0
    for i, (lbl, val) in enumerate(cards):
        cx = MARGIN_X + i * (cw + gap)
        theme.flat_rect(
            c,
            cx,
            bot_y,
            cw,
            strip_h,
            fill=theme.C_PAPER,
            stroke=rt.border,
            line_width=rt.stroke_border,
        )
        theme.flat_rect(c, cx, bot_y + strip_h - 1.1 * mm, cw, 1.1 * mm, fill=theme.C_WIND)
        c.saveState()
        c.setFont(theme.font("sans"), 7.8)
        c.setFillColor(rt.muted)
        c.drawString(cx + 3.0 * mm, bot_y + strip_h - 6.0 * mm, lbl)
        c.setFont(theme.font("sans_bold"), 14.0)
        c.setFillColor(theme.C_INK)
        c.drawString(cx + 3.0 * mm, bot_y + 6.5 * mm, val)
        c.restoreState()


def _draw_records_page(c: canvas.Canvas, ctx: ed.ExportContext) -> None:
    bh = theme.draw_forecast_banner(
        c,
        MARGIN_X,
        PORTRAIT_H - MARGIN_TOP - 22.0 * mm,
        P_CONTENT_W,
        22.0 * mm,
        "All-time garden records and notable spells",
        f"Yatton Garden ({ctx.archive_start_year}–{ctx.archive_end_year}), "
        "excluding holiday repeat-span temperatures",
    )
    cur_y = PORTRAIT_H - MARGIN_TOP - bh - 7.0 * mm
    gap = 6.0 * mm
    col_w = (P_CONTENT_W - gap) / 2.0

    def _to_rows(items: list[dict], unit: str, dec: int = 1) -> list[tuple[str, str, str]]:
        return [
            (f"{it['rank']}. {it['label']}", ed.fmt_val(it["value"], unit, dec), "") for it in items
        ]

    warm = rc.compute_top_records(
        ctx.daily,
        ctx.monthly,
        level="days",
        metric="temp_max_c",
        top_n=10,
        use_modelled_gaps=ctx.use_modelled_gaps,
    )
    cold = rc.compute_top_records(
        ctx.daily,
        ctx.monthly,
        level="days",
        metric="temp_min_c",
        ascending=True,
        top_n=10,
        use_modelled_gaps=ctx.use_modelled_gaps,
    )
    wet = rc.compute_top_records(ctx.daily, ctx.monthly, level="days", metric="precip_mm", top_n=10)
    dry_sp = rc.find_dry_spells(
        ctx.daily,
        include_trace_as_dry=True,
        use_modelled_gaps=ctx.use_modelled_gaps,
        top_n=5,
    )
    wet_sp = rc.find_wet_spells(
        ctx.daily,
        threshold_mm=rc.WET_DAY_THRESHOLD_MM,
        use_modelled_gaps=ctx.use_modelled_gaps,
        top_n=5,
    )

    y_l = eb.draw_records_table(
        c, MARGIN_X, cur_y, col_w, "Top 10 warmest days", _to_rows(warm, "°C", 1)
    )
    y_r = eb.draw_records_table(
        c, MARGIN_X + col_w + gap, cur_y, col_w, "Top 10 coldest nights", _to_rows(cold, "°C", 1)
    )
    next_y = min(y_l, y_r) - 7.0 * mm
    y_l2 = eb.draw_records_table(
        c, MARGIN_X, next_y, col_w, "Top 10 wettest days", _to_rows(wet, "mm", 1)
    )

    spell_rows = [
        (f"Dry: {rc.format_uk_date_short(sp.start_date)}", f"{sp.days} days", "")
        for sp in dry_sp[:4]
    ] + [
        (f"Wet: {rc.format_uk_date_short(sp.start_date)}", f"{sp.days} days", "")
        for sp in wet_sp[:4]
    ]
    y_r2 = eb.draw_records_table(
        c, MARGIN_X + col_w + gap, next_y, col_w, "Longest dry and wet spells", spell_rows
    )

    notes_y = min(y_l2, y_r2) - 9.0 * mm
    yr_notes = rc.match_notes_for_year(ctx.selected_year, ctx.optional_notes)
    if yr_notes and notes_y >= MARGIN_BOT + 10.0 * mm:
        c.saveState()
        c.setFont(theme.font("sans_bold"), 9.5)
        c.setFillColor(theme.C_BLUE)
        c.drawString(MARGIN_X, notes_y, f"Milestones and observer notes ({ctx.selected_year})")
        notes_y -= 4.5 * mm
        c.setFont(theme.font("sans"), 8.0)
        c.setFillColor(theme.C_TEXT)
        for note in yr_notes[:6]:
            if notes_y < MARGIN_BOT + 4.0 * mm:
                break
            txt = (
                f"{note.get('date_or_year', '')}: {note.get('title', '')} — {note.get('note', '')}"
            )
            for line in theme.wrap_lines(txt, "sans", 8.0, P_CONTENT_W)[:2]:
                if notes_y < MARGIN_BOT + 4.0 * mm:
                    break
                c.drawString(MARGIN_X, notes_y, line)
                notes_y -= 3.8 * mm
        c.restoreState()


def _draw_notes_page(c: canvas.Canvas, ctx: ed.ExportContext) -> None:
    rt = _t()
    theme.draw_forecast_banner(
        c,
        MARGIN_X,
        PORTRAIT_H - MARGIN_TOP - 18.0 * mm,
        P_CONTENT_W,
        18.0 * mm,
        "Notes",
        f"{ctx.station_name} {ctx.selected_year} weather report",
    )
    c.saveState()
    c.setStrokeColor(rt.hairline)
    c.setLineWidth(rt.stroke_hairline)
    y = PORTRAIT_H - MARGIN_TOP - 32.0 * mm
    while y > MARGIN_BOT + 18.0 * mm:
        c.line(MARGIN_X, y, PORTRAIT_W - MARGIN_X, y)
        y -= 9.5 * mm
    c.restoreState()


def _draw_about_the_data_page(c: canvas.Canvas, ctx: ed.ExportContext) -> None:
    rt = _t()
    bh = theme.draw_forecast_banner(
        c,
        MARGIN_X,
        PORTRAIT_H - MARGIN_TOP - 24.0 * mm,
        P_CONTENT_W,
        24.0 * mm,
        "About the data",
        "Sources, conventions, and archive notes "
        f"({ctx.archive_start_year}–{ctx.archive_end_year})",
    )
    cur_y = PORTRAIT_H - MARGIN_TOP - bh - 10.0 * mm

    for title, body in ed.build_about_the_data_paragraphs(ctx):
        c.saveState()
        c.setFont(theme.font("sans_bold"), 10.5)
        c.setFillColor(theme.C_BLUE)
        c.drawString(MARGIN_X, cur_y, title)
        cur_y -= 2.2 * mm
        c.setStrokeColor(rt.yellow)
        c.setLineWidth(1.2)
        c.line(MARGIN_X, cur_y, PORTRAIT_W - MARGIN_X, cur_y)
        cur_y -= 5.2 * mm
        c.setFont(theme.font("sans"), 9.2)
        c.setFillColor(theme.C_TEXT)
        for line in theme.wrap_lines(body, "sans", 9.2, P_CONTENT_W):
            c.drawString(MARGIN_X, cur_y, line)
            cur_y -= 4.6 * mm
        c.restoreState()
        cur_y -= 6.5 * mm

    c.saveState()
    c.setFont(theme.font("sans"), 8.0)
    c.setFillColor(rt.subtle)
    c.drawString(
        MARGIN_X,
        MARGIN_BOT + 8.0 * mm,
        f"Generated {date.today().isoformat()}  |  Units: metric only (°C, mm, km/h, hPa, h, cm)",
    )
    c.restoreState()


def build_report_pdf_bytes(
    ctx: ed.ExportContext,
    *,
    print_mode: bool = False,
    duplex: bool = False,
    print_safe: bool = False,
    page_compression: int = 1,
) -> bytes:
    """Build the A4 weather report PDF in digital, print, duplex, and/or print-safe mode."""
    theme.register_fonts()
    effective_print = bool(print_mode or duplex)
    with theme.print_safe_context(print_safe):
        specs: list[PageSpec] = [
            PageSpec(
                "monthly_seasonal",
                SEC_OVERVIEW,
                f"Monthly and seasonal summary ({ctx.selected_year})",
                False,
                lambda cv: _draw_monthly_seasonal_page(cv, ctx),
            ),
            PageSpec(
                "heatmaps",
                SEC_ANNUAL,
                "Daily temperature and rainfall calendar heatmaps",
                True,
                lambda cv: _draw_heatmaps_landscape_page(cv, ctx),
            ),
            PageSpec(
                "cumulative_monthly",
                SEC_ANNUAL,
                "Rainfall progression and monthly comparison",
                False,
                lambda cv: _draw_cumulative_and_monthly_page(cv, ctx),
            ),
            PageSpec(
                "garden_trends",
                SEC_TRENDS,
                f"Long-term garden trends ({ctx.archive_start_year}–{ctx.archive_end_year})",
                True,
                lambda cv: _draw_garden_trends_landscape_page(cv, ctx),
            ),
            PageSpec(
                "wind_context",
                SEC_TRENDS,
                "Wind rose (km/h) and supplementary context",
                True,
                lambda cv: _draw_wind_context_landscape_page(cv, ctx),
            ),
            PageSpec(
                "records",
                SEC_RECORDS,
                "All-time garden records and notable spells",
                False,
                lambda cv: _draw_records_page(cv, ctx),
            ),
            PageSpec(
                "about_data",
                SEC_RECORDS,
                "About the data",
                False,
                lambda cv: _draw_about_the_data_page(cv, ctx),
            ),
        ]

        content_specs = specs[:-1]
        about_spec = specs[-1]
        unpadded_total = 2 + len(specs)
        pad_count = (-unpadded_total) % 4 if duplex else 0
        total_pages = unpadded_total + pad_count

        if duplex:
            toc_entries = [(s, idx + 3) for idx, s in enumerate(content_specs)] + [
                (about_spec, total_pages)
            ]
        else:
            toc_entries = [(s, idx + 3) for idx, s in enumerate(specs)]

        buf = io.BytesIO()
        c = canvas.Canvas(buf, pagesize=A4, pageCompression=page_compression)
        c.setTitle(f"{ctx.station_name} weather report {ctx.selected_year}")
        c.setAuthor(ctx.station_name)
        c.setSubject(
            f"A4 weather report comparing {ctx.selected_year} against {ctx.baseline_label}"
        )

        # Page 1: Cover.
        needs_restore = _begin_page(c, False, effective_print, _page_gutter_dx(1, duplex))
        if not effective_print:
            c.bookmarkPage("cover")
            c.addOutlineEntry("Cover", "cover", level=0)
        _draw_cover_page(c, ctx)
        if needs_restore:
            c.restoreState()
        c.showPage()

        # Page 2: Table of contents.
        needs_restore = _begin_page(c, False, effective_print, _page_gutter_dx(2, duplex))
        if not effective_print:
            c.bookmarkPage("toc")
            c.addOutlineEntry("Contents", "toc", level=0)
        _draw_toc_page(c, toc_entries, ctx, print_mode=effective_print)
        _draw_running_footer(c, PORTRAIT_W, ctx, "Contents", 2, total_pages, mirror_even=duplex)
        if needs_restore:
            c.restoreState()
        c.showPage()

        # Content pages.
        seen_sections: set[str] = set()
        render_specs = content_specs if duplex else specs
        for idx, spec in enumerate(render_specs):
            pnum = idx + 3
            needs_restore = _begin_page(
                c, spec.is_landscape, effective_print, _page_gutter_dx(pnum, duplex)
            )
            if not effective_print:
                c.bookmarkPage(spec.key)
                if spec.section not in seen_sections:
                    seen_sections.add(spec.section)
                    c.addOutlineEntry(spec.section, spec.key, level=0, closed=False)
                c.addOutlineEntry(spec.title, spec.key, level=1)
            spec.render_fn(c)
            if spec.key != "about_data":
                logical_w = LANDSCAPE_W if spec.is_landscape else PORTRAIT_W
                _draw_running_footer(
                    c,
                    logical_w,
                    ctx,
                    spec.section,
                    pnum,
                    total_pages,
                    mirror_even=duplex,
                    rotated_landscape=(spec.is_landscape and effective_print),
                )
            if needs_restore:
                c.restoreState()
            c.showPage()

        # Duplex padding Notes pages + final About the data back cover.
        if duplex:
            for pad_idx in range(pad_count):
                pnum = 3 + len(content_specs) + pad_idx
                needs_restore = _begin_page(
                    c, False, effective_print, _page_gutter_dx(pnum, duplex)
                )
                _draw_notes_page(c, ctx)
                _draw_running_footer(
                    c, PORTRAIT_W, ctx, "Notes", pnum, total_pages, mirror_even=duplex
                )
                if needs_restore:
                    c.restoreState()
                c.showPage()

            needs_restore = _begin_page(
                c, False, effective_print, _page_gutter_dx(total_pages, duplex)
            )
            about_spec.render_fn(c)
            if needs_restore:
                c.restoreState()
            c.showPage()

        c.save()
        return buf.getvalue()


def _parse_args(argv: Iterable[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Export a multi-page A4 Yatton weather PDF report."
    )
    parser.add_argument(
        "--year", type=int, default=None, help="Year to export (default: latest full year)"
    )
    parser.add_argument("--out", type=Path, default=ed.DEFAULT_OUTPUT_DIR, help="Output directory")
    parser.add_argument("--output", type=Path, default=None, help="Explicit output PDF path")
    parser.add_argument(
        "--print",
        dest="print_mode",
        action="store_true",
        help="Rotate landscape pages to portrait A4 and strip digital links",
    )
    parser.add_argument(
        "--duplex",
        action="store_true",
        help="Duplex print mode (implies --print, binding gutter, multiple of 4 pages)",
    )
    parser.add_argument(
        "--print-safe", action="store_true", help="Enable ink-saving print-safe overrides"
    )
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
        payload = build_report_pdf_bytes(
            ctx,
            print_mode=args.print_mode,
            duplex=args.duplex,
            print_safe=args.print_safe,
        )
        if args.output is not None:
            out_path = args.output
        else:
            suffix = ""
            if args.duplex:
                suffix += "_duplex"
            elif args.print_mode:
                suffix += "_print"
            if args.print_safe:
                suffix += "_print_safe"
            out_path = (
                args.out
                / f"yatton_report_{ctx.selected_year}{suffix}_{date.today().isoformat()}.pdf"
            )
        ed.atomic_write_bytes(out_path, payload)
    except (ValueError, FileNotFoundError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise SystemExit(1) from None
    print(f"Wrote report: {out_path} ({len(payload) / 1024:.1f} KB)")


if __name__ == "__main__":
    main()
