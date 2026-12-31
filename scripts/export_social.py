#!/usr/bin/env python3
# Export a 5-card mobile-first 3:4 PNG weather carousel (1080 x 1440 px) with optional ZIP bundle.
"""Generate a 5-card 3:4 (1080 x 1440 px) PNG carousel for Yatton Garden weather.

Uses ONLY the pure-Python layer of ``scripts/theme.py`` (zero ReportLab import),
``scripts/export_data.py`` (garden-first), Plotly + Kaleido (v1 compatible),
and Pillow. Keeps cards uncluttered with metric units only (°C, mm, km/h) and
no inline caveat banners or shift markers.
"""

from __future__ import annotations

import argparse
import io
import math
import os
import sys
import zipfile
from datetime import date
from pathlib import Path
from typing import Iterable

import plotly.graph_objects as go
from PIL import Image, ImageDraw, ImageFont

try:
    import kaleido
except ImportError:  # pragma: no cover - surfaced clearly at render time
    kaleido = None

import export_data as ed
import record_context as rc
import theme

# Fixed 3:4 (grid) canvas preset and inner safe zone.
CANVAS_SIZE: tuple[int, int] = (1080, 1440)
SAFE_ZONE: tuple[int, int, int, int] = (72, 84, 1008, 1356)  # 936 x 1272 px usable
SAFE_W = SAFE_ZONE[2] - SAFE_ZONE[0]
TOTAL_CARDS = 5

CARD_FILENAMES: tuple[str, ...] = (
    "01_cover.png",
    "02_temperature.png",
    "03_rainfall.png",
    "04_monthly.png",
    "05_trends.png",
)

FONT_REGULAR_PATH = theme.resolve_font_path("sans")
FONT_BOLD_PATH = theme.resolve_font_path("sans_bold")


def _hex(token: str) -> str:
    return theme.PALETTE[token]


def _rgb(token: str) -> tuple[int, int, int]:
    return theme.hex_to_rgb(theme.PALETTE[token])


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    path = FONT_BOLD_PATH if bold else FONT_REGULAR_PATH
    if path is not None:
        return ImageFont.truetype(path, size)
    return ImageFont.load_default(size=size)


def _text_w(draw: ImageDraw.ImageDraw, text: str, fnt) -> int:
    box = draw.textbbox((0, 0), text, font=fnt)
    return int(box[2] - box[0])


def _fit_font(
    draw: ImageDraw.ImageDraw,
    text: str,
    start_size: int,
    min_size: int,
    max_w: int,
    bold: bool = True,
) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    size = start_size
    while size >= min_size:
        fnt = _load_font(size, bold=bold)
        if _text_w(draw, text, fnt) <= max_w:
            return fnt
        size -= 2
    return _load_font(min_size, bold=bold)


def _wrap_text(draw: ImageDraw.ImageDraw, text: str, fnt, max_w: int) -> list[str]:
    words = text.split()
    if not words:
        return [""]
    lines: list[str] = []
    cur = words[0]
    for word in words[1:]:
        trial = f"{cur} {word}"
        if _text_w(draw, trial, fnt) <= max_w:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    lines.append(cur)
    return lines


def _apply_layout(
    fig: go.Figure,
    *,
    margin: dict,
    title: str | None = None,
    xaxis: dict | None = None,
    yaxis: dict | None = None,
    bargap: float | None = None,
) -> go.Figure:
    layout: dict = {
        "template": "plotly_white",
        "paper_bgcolor": _hex("paper"),
        "plot_bgcolor": _hex("paper"),
        "margin": margin,
        "font": {"family": "DejaVu Sans, Arial, sans-serif", "size": 22, "color": _hex("text")},
    }
    if title is not None:
        layout["title"] = {"text": title, "x": 0.02, "font": {"size": 24, "color": _hex("ink")}}
    if xaxis is not None:
        layout["xaxis"] = xaxis
    if yaxis is not None:
        layout["yaxis"] = yaxis
    if bargap is not None:
        layout["bargap"] = bargap
    fig.update_layout(**layout)
    return fig


def build_monthly_temp_figure(ctx: ed.ExportContext) -> go.Figure:
    m_rows = ed.compute_monthly_rows(ctx)
    labels = [r["label"][0] for r in m_rows]
    vals = [r.get("tmid") for r in m_rows]
    bases = [r.get("base_tmid") for r in m_rows]
    bar_cols = []
    for v, b in zip(vals, bases):
        if v is None or b is None:
            bar_cols.append(_hex("subtle"))
        elif v >= b:
            bar_cols.append(_hex("warm_bar"))
        else:
            bar_cols.append(_hex("blue"))
    fig = go.Figure()
    fig.add_trace(go.Bar(x=list(range(12)), y=vals, marker={"color": bar_cols}, showlegend=False))
    fig.add_trace(
        go.Scatter(
            x=list(range(12)),
            y=bases,
            mode="lines+markers",
            line={"color": _hex("ink"), "width": 3.5, "dash": "dot"},
            marker={"color": _hex("ink"), "size": 9},
            showlegend=False,
        )
    )
    return _apply_layout(
        fig,
        margin={"l": 76, "r": 24, "t": 54, "b": 48},
        title="Monthly midrange temperature (°C)",
        xaxis={
            "tickmode": "array",
            "tickvals": list(range(12)),
            "ticktext": labels,
            "showgrid": False,
        },
        yaxis={"nticks": 5, "gridcolor": _hex("hairline"), "zeroline": False},
        bargap=0.25,
    )


def build_cumulative_rain_figure(ctx: ed.ExportContext) -> go.Figure:
    curves = ed.compute_cumulative_rain_curves(ctx)
    fig = go.Figure()
    if "p10" in curves and "p90" in curves:
        fig.add_trace(
            go.Scatter(
                x=ed.REF_DATES, y=curves["p10"], mode="lines", line={"width": 0}, showlegend=False
            )
        )
        fig.add_trace(
            go.Scatter(
                x=ed.REF_DATES,
                y=curves["p90"],
                mode="lines",
                line={"width": 0},
                fill="tonexty",
                fillcolor=_hex("blue_soft"),
                showlegend=False,
            )
        )
    if "p50" in curves:
        fig.add_trace(
            go.Scatter(
                x=ed.REF_DATES,
                y=curves["p50"],
                mode="lines",
                line={"color": _hex("muted"), "width": 3.5, "dash": "dash"},
                showlegend=False,
            )
        )
    if "selected" in curves:
        fig.add_trace(
            go.Scatter(
                x=ed.REF_DATES,
                y=curves["selected"],
                mode="lines",
                line={"color": _hex("blue"), "width": 6},
                showlegend=False,
            )
        )
    return _apply_layout(
        fig,
        margin={"l": 88, "r": 24, "t": 44, "b": 54},
        title="Cumulative rainfall (mm)",
        xaxis={"tickformat": "%b", "dtick": "M2", "showgrid": False},
        yaxis={"nticks": 5, "gridcolor": _hex("hairline"), "zeroline": False},
    )


def build_monthly_rain_figure(ctx: ed.ExportContext) -> go.Figure:
    m_rows = ed.compute_monthly_rows(ctx)
    labels = [r["label"][0] for r in m_rows]
    vals = [r.get("rain") for r in m_rows]
    bases = [r.get("base_rain") for r in m_rows]
    fig = go.Figure()
    fig.add_trace(
        go.Bar(x=list(range(12)), y=vals, marker={"color": _hex("blue_drop")}, showlegend=False)
    )
    fig.add_trace(
        go.Scatter(
            x=list(range(12)),
            y=bases,
            mode="lines+markers",
            line={"color": _hex("ink"), "width": 3.2, "dash": "dot"},
            marker={"color": _hex("ink"), "size": 8},
            showlegend=False,
        )
    )
    return _apply_layout(
        fig,
        margin={"l": 76, "r": 24, "t": 54, "b": 46},
        title="Monthly rainfall (mm)",
        xaxis={
            "tickmode": "array",
            "tickvals": list(range(12)),
            "ticktext": labels,
            "showgrid": False,
        },
        yaxis={
            "nticks": 4,
            "gridcolor": _hex("hairline"),
            "zeroline": True,
            "zerolinecolor": _hex("muted"),
        },
        bargap=0.25,
    )


def _complete_trend_df(trend_df):
    """Filter trend rows to complete/qualifying years with finite temperature anomalies."""
    if trend_df.empty or "temp_anomaly_c" not in trend_df.columns or "year" not in trend_df.columns:
        return trend_df.iloc[0:0]
    df = trend_df
    if "passes_temp_year" in df.columns:
        df = df[df["passes_temp_year"].fillna(False).astype(bool)]
    elif "is_complete_year" in df.columns:
        df = df[df["is_complete_year"].fillna(False).astype(bool)]
    if df.empty:
        return df

    def _is_finite_num(v: object) -> bool:
        if v is None or isinstance(v, bool):
            return False
        try:
            return math.isfinite(float(v))  # type: ignore[arg-type]
        except (TypeError, ValueError):
            return False

    finite_mask = df["temp_anomaly_c"].map(_is_finite_num) & df["year"].map(_is_finite_num)
    return df[finite_mask].sort_values("year")


def build_garden_trend_figure(ctx: ed.ExportContext) -> go.Figure:
    """Annual garden temperature anomaly bars and 5-year rolling mean (no shift markers)."""
    plot_df = _complete_trend_df(ctx.garden_trend_series)
    fig = go.Figure()
    if plot_df.empty:
        return _apply_layout(fig, margin={"l": 80, "r": 24, "t": 44, "b": 54})
    bar_cols = [
        (_hex("warm_dark") if a >= 0 else _hex("blue_dark"))
        if int(y) == ctx.selected_year
        else (_hex("warm_bar") if a >= 0 else _hex("blue"))
        for y, a in zip(plot_df["year"], plot_df["temp_anomaly_c"])
    ]
    fig.add_trace(
        go.Bar(
            x=plot_df["year"],
            y=plot_df["temp_anomaly_c"],
            marker={"color": bar_cols},
            showlegend=False,
        )
    )
    if (
        "rolling_5yr_anomaly_c" in plot_df.columns
        and plot_df["rolling_5yr_anomaly_c"].notna().any()
    ):
        fig.add_trace(
            go.Scatter(
                x=plot_df["year"],
                y=plot_df["rolling_5yr_anomaly_c"],
                mode="lines",
                line={"color": _hex("ink"), "width": 4.5},
                showlegend=False,
            )
        )
    fig.add_hline(y=0, line_width=2, line_color=_hex("muted"))
    yr_min = int(plot_df["year"].min())
    yr_max = int(plot_df["year"].max())
    span = max(1, yr_max - yr_min)
    dtick = 10 if span >= 25 else (5 if span >= 12 else 2)
    return _apply_layout(
        fig,
        margin={"l": 82, "r": 24, "t": 48, "b": 54},
        title="Garden temperature anomaly vs 1991–2020 (°C)",
        xaxis={"range": [yr_min - 0.8, yr_max + 0.8], "dtick": dtick, "showgrid": False},
        yaxis={"nticks": 5, "ticksuffix": "°C", "gridcolor": _hex("hairline"), "zeroline": False},
        bargap=0.22,
    )


def _render_fig_png(fig: go.Figure, width: int, height: int, scale: int = 2) -> bytes:
    if kaleido is None:
        raise ImportError(
            "kaleido is required to render 3:4 social PNG charts. "
            "Install optional dependencies with: .venv/bin/pip install -r requirements-exports.txt"
        )
    return fig.to_image(format="png", width=width, height=height, scale=scale)


def _new_card() -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("RGB", CANVAS_SIZE, _rgb("paper"))
    draw = ImageDraw.Draw(img)
    return img, draw


def _draw_chrome(
    draw: ImageDraw.ImageDraw, ctx: ed.ExportContext, card_num: int, title: str, subtitle: str
) -> int:
    """Draw cerulean top banner and subtle footer strictly inside SAFE_ZONE."""
    x0, y0, x1, y1 = SAFE_ZONE
    banner_h = 148
    draw.rectangle((x0, y0, x1, y0 + banner_h), fill=_rgb("blue"))
    draw.rectangle((x0, y0 + banner_h - 8, x1, y0 + banner_h), fill=_rgb("yellow"))

    f_eyebrow = _load_font(22, bold=True)
    draw.text(
        (x0 + 30, y0 + 22),
        f"{ctx.station_name.upper()}  ·  {ctx.selected_year}",
        fill=_rgb("blue_soft"),
        font=f_eyebrow,
    )
    draw.text(
        (x1 - 30 - _text_w(draw, f"{card_num}/{TOTAL_CARDS}", f_eyebrow), y0 + 22),
        f"{card_num}/{TOTAL_CARDS}",
        fill=_rgb("blue_soft"),
        font=f_eyebrow,
    )

    f_title = _fit_font(draw, title, 48, 34, SAFE_W - 60, bold=True)
    draw.text((x0 + 30, y0 + 56), title, fill=_rgb("paper"), font=f_title)
    if subtitle:
        f_sub = _load_font(24, bold=False)
        draw.text((x0 + 30, y0 + 112), subtitle, fill=_rgb("blue_soft"), font=f_sub)

    # Footer inside safe zone.
    draw.line((x0, y1 - 46, x1, y1 - 46), fill=_rgb("hairline"), width=2)
    f_foot = _load_font(20, bold=False)
    draw.text(
        (x0, y1 - 32),
        f"{ctx.subtitle}  ·  Metric units (°C, mm, km/h)",
        fill=_rgb("muted"),
        font=f_foot,
    )
    tag = "Dad's garden record"
    draw.text((x1 - _text_w(draw, tag, f_foot), y1 - 32), tag, fill=_rgb("subtle"), font=f_foot)
    return y0 + banner_h + 26


def _paste_chart(
    img: Image.Image, draw: ImageDraw.ImageDraw, png_bytes: bytes, box: tuple[int, int, int, int]
) -> None:
    x0, y0, x1, y1 = box
    draw.rectangle(box, fill=_rgb("paper"), outline=_rgb("border"), width=2)
    chart = Image.open(io.BytesIO(png_bytes)).convert("RGB")
    pad = 10
    target_w = max(10, (x1 - x0) - 2 * pad)
    target_h = max(10, (y1 - y0) - 2 * pad)
    chart.thumbnail((target_w, target_h), Image.Resampling.LANCZOS)
    px = x0 + (x1 - x0 - chart.width) // 2
    py = y0 + (y1 - y0 - chart.height) // 2
    img.paste(chart, (px, py))


def _save_png(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def _draw_kpi_tile(
    draw: ImageDraw.ImageDraw,
    box: tuple[int, int, int, int],
    label: str,
    value: str,
    delta: str,
    accent: str,
) -> None:
    x0, y0, x1, y1 = box
    draw.rectangle(box, fill=_rgb("paper"), outline=_rgb("border"), width=2)
    draw.rectangle((x0, y0, x1, y0 + 8), fill=_rgb(accent))
    draw.text((x0 + 24, y0 + 26), label, fill=_rgb("muted"), font=_load_font(22, bold=False))
    f_val = _fit_font(draw, value, 56, 36, (x1 - x0) - 48, bold=True)
    draw.text((x0 + 24, y0 + 68), value, fill=_rgb("ink"), font=f_val)
    draw.text((x0 + 24, y1 - 44), delta, fill=_rgb("subtle"), font=_load_font(20, bold=False))


def _compose_cover(ctx: ed.ExportContext) -> bytes:
    img, draw = _new_card()
    x0, y0, x1, y1 = SAFE_ZONE
    # Full cerulean top hero inside safe zone.
    hero_h = 358
    draw.rectangle((x0, y0, x1, y0 + hero_h), fill=_rgb("blue"))
    draw.rectangle((x0, y0 + hero_h - 10, x1, y0 + hero_h), fill=_rgb("yellow"))
    draw.text(
        (x0 + 36, y0 + 30),
        f"{ctx.station_name.upper()}  ·  1/{TOTAL_CARDS}",
        fill=_rgb("blue_soft"),
        font=_load_font(24, bold=True),
    )
    draw.text(
        (x0 + 36, y0 + 76),
        str(ctx.selected_year),
        fill=_rgb("paper"),
        font=_load_font(124, bold=True),
    )
    hook = ed.build_cover_hook(ctx)
    f_hook = _fit_font(draw, hook, 34, 24, SAFE_W - 72, bold=True)
    draw.text((x0 + 36, y0 + 224), hook, fill=_rgb("yellow"), font=f_hook)
    phrase = ed.build_cover_phrase(ctx)
    f_ph = _load_font(24, bold=False)
    py = y0 + 276
    for line in _wrap_text(draw, phrase, f_ph, SAFE_W - 72)[:2]:
        draw.text((x0 + 36, py), line, fill=_rgb("blue_soft"), font=f_ph)
        py += 30

    # 2 x 2 KPI grid.
    yr = ctx.year_row
    base = ctx.year_baseline
    tiles = [
        (
            "Midrange temp",
            ed.fmt_val(yr.get("temp_midrange_c"), "°C", 1),
            ed.fmt_delta(yr.get("temp_midrange_c"), base.get("temp_mid_mean_c"), "°C", 1),
            "warm_bar",
        ),
        (
            "Total rainfall",
            ed.fmt_val(yr.get("precip_mm"), "mm", 0),
            ed.fmt_delta(yr.get("precip_mm"), base.get("precip_sum_mm"), "mm", 0),
            "blue",
        ),
        (
            "Wet days (>= 1 mm)",
            ed.fmt_num(yr.get("wet_days"), 0),
            ed.fmt_delta(yr.get("wet_days"), base.get("wet_days_mean"), "days", 0),
            "blue_drop",
        ),
        (
            "Frost days (<= 0 °C)",
            ed.fmt_num(yr.get("frost_days"), 0),
            ed.fmt_delta(yr.get("frost_days"), base.get("frost_days_mean"), "days", 0),
            "blue_dark",
        ),
    ]
    gap = 24
    tw = (SAFE_W - gap) // 2
    th = 184
    top = y0 + hero_h + 30
    for i, (lbl, val, dlt, acc) in enumerate(tiles):
        cx = x0 + (i % 2) * (tw + gap)
        cy = top + (i // 2) * (th + gap)
        _draw_kpi_tile(draw, (cx, cy, cx + tw, cy + th), lbl, val, dlt, acc)

    # Garden warming stripes strip.
    st_top = top + 2 * (th + gap) + 18
    st_bot = y1 - 82
    draw.rectangle((x0, st_top, x1, st_bot), fill=_rgb("paper"), outline=_rgb("border"), width=2)
    s_df = _complete_trend_df(ctx.garden_trend_series)
    stripe_span = (
        f"{int(s_df['year'].min())}–{int(s_df['year'].max())}"
        if not s_df.empty
        else f"{ctx.archive_start_year}–{ctx.archive_end_year}"
    )
    draw.text(
        (x0 + 20, st_top + 14),
        f"Garden warming stripes ({stripe_span})",
        fill=_rgb("ink"),
        font=_load_font(22, bold=True),
    )
    if not s_df.empty:
        max_abs = max(0.5, float(s_df["temp_anomaly_c"].abs().max()))
        sx0, sx1 = x0 + 20, x1 - 20
        sy0, sy1 = st_top + 52, st_bot - 18
        sw = (sx1 - sx0) / len(s_df)
        for i, (_, r) in enumerate(s_df.iterrows()):
            hx = theme.stripe_color_hex(float(r["temp_anomaly_c"]), max_abs)
            draw.rectangle(
                (sx0 + i * sw, sy0, sx0 + (i + 1) * sw + 1, sy1), fill=theme.hex_to_rgb(hx)
            )

    draw.line((x0, y1 - 46, x1, y1 - 46), fill=_rgb("hairline"), width=2)
    f_foot = _load_font(20, bold=False)
    draw.text(
        (x0, y1 - 32),
        f"{ctx.subtitle}  ·  Metric units (°C, mm, km/h)",
        fill=_rgb("muted"),
        font=f_foot,
    )
    draw.text(
        (x1 - _text_w(draw, "Swipe for recap", f_foot), y1 - 32),
        "Swipe for recap",
        fill=_rgb("subtle"),
        font=f_foot,
    )
    return _save_png(img)


def _compose_temp_card(ctx: ed.ExportContext, chart_png: bytes) -> bytes:
    img, draw = _new_card()
    x0, _, x1, y1 = SAFE_ZONE
    top = _draw_chrome(
        draw, ctx, 2, "Temperature highlights", f"Yatton Garden vs {ctx.baseline_label}"
    )
    yr = ctx.year_row
    base = ctx.year_baseline
    warm = rc.compute_top_records(
        ctx.year_df,
        ctx.monthly,
        level="days",
        metric="temp_max_c",
        top_n=1,
        use_modelled_gaps=ctx.use_modelled_gaps,
    )
    cold = rc.compute_top_records(
        ctx.year_df,
        ctx.monthly,
        level="days",
        metric="temp_min_c",
        ascending=True,
        top_n=1,
        use_modelled_gaps=ctx.use_modelled_gaps,
    )

    gap = 20
    tw = (SAFE_W - gap) // 2
    _draw_kpi_tile(
        draw,
        (x0, top, x0 + tw, top + 178),
        "Midrange mean",
        ed.fmt_val(yr.get("temp_midrange_c"), "°C", 1),
        ed.fmt_delta(yr.get("temp_midrange_c"), base.get("temp_mid_mean_c"), "°C", 1),
        "warm_bar",
    )
    _draw_kpi_tile(
        draw,
        (x0 + tw + gap, top, x1, top + 178),
        "Frost days (<= 0 °C)",
        ed.fmt_num(yr.get("frost_days"), 0),
        ed.fmt_delta(yr.get("frost_days"), base.get("frost_days_mean"), "days", 0),
        "blue_dark",
    )

    # Warmest / coldest pills.
    pill_y = top + 202
    f_p = _load_font(22, bold=True)
    w_txt = (
        f"Warmest: {ed.fmt_val(warm[0]['value'], '°C', 1)} ({warm[0]['label']})"
        if warm
        else "Warmest: —"
    )
    c_txt = (
        f"Coldest: {ed.fmt_val(cold[0]['value'], '°C', 1)} ({cold[0]['label']})"
        if cold
        else "Coldest: —"
    )
    draw.rectangle(
        (x0, pill_y, x0 + tw, pill_y + 56), fill=_rgb("tint"), outline=_rgb("border"), width=1
    )
    draw.text(
        (x0 + 18, pill_y + 15),
        w_txt,
        fill=_rgb("warm_dark"),
        font=_fit_font(draw, w_txt, 22, 16, tw - 36, bold=True),
    )
    draw.rectangle(
        (x0 + tw + gap, pill_y, x1, pill_y + 56), fill=_rgb("tint"), outline=_rgb("border"), width=1
    )
    draw.text(
        (x0 + tw + gap + 18, pill_y + 15),
        c_txt,
        fill=_rgb("blue_dark"),
        font=f_p
        if _text_w(draw, c_txt, f_p) <= tw - 36
        else _fit_font(draw, c_txt, 22, 16, tw - 36, bold=True),
    )

    _paste_chart(img, draw, chart_png, (x0, pill_y + 82, x1, y1 - 70))
    return _save_png(img)


def _compose_rain_card(ctx: ed.ExportContext, chart_png: bytes) -> bytes:
    img, draw = _new_card()
    x0, _, x1, y1 = SAFE_ZONE
    top = _draw_chrome(
        draw, ctx, 3, "Rainfall highlights", f"Running total vs {ctx.baseline_label} typical range"
    )
    yr = ctx.year_row
    base = ctx.year_baseline
    dry_sp = rc.find_dry_spells(
        ctx.year_df,
        include_trace_as_dry=True,
        use_modelled_gaps=ctx.use_modelled_gaps,
        top_n=1,
    )
    wet_day = rc.compute_top_records(
        ctx.year_df, ctx.monthly, level="days", metric="precip_mm", top_n=1
    )

    gap = 20
    tw = (SAFE_W - gap) // 2
    _draw_kpi_tile(
        draw,
        (x0, top, x0 + tw, top + 178),
        "Total rainfall",
        ed.fmt_val(yr.get("precip_mm"), "mm", 0),
        ed.fmt_delta(yr.get("precip_mm"), base.get("precip_sum_mm"), "mm", 0),
        "blue",
    )
    _draw_kpi_tile(
        draw,
        (x0 + tw + gap, top, x1, top + 178),
        "Wet days (>= 1 mm)",
        ed.fmt_num(yr.get("wet_days"), 0),
        ed.fmt_delta(yr.get("wet_days"), base.get("wet_days_mean"), "days", 0),
        "blue_drop",
    )

    pill_y = top + 202
    d_txt = f"Longest dry spell: {dry_sp[0].days} days" if dry_sp else "Longest dry spell: —"
    r_txt = (
        f"Wettest day: {ed.fmt_val(wet_day[0]['value'], 'mm', 1)} ({wet_day[0]['label']})"
        if wet_day
        else "Wettest day: —"
    )
    draw.rectangle(
        (x0, pill_y, x0 + tw, pill_y + 56), fill=_rgb("tint"), outline=_rgb("border"), width=1
    )
    draw.text(
        (x0 + 18, pill_y + 15),
        d_txt,
        fill=_rgb("ink"),
        font=_fit_font(draw, d_txt, 22, 16, tw - 36, bold=True),
    )
    draw.rectangle(
        (x0 + tw + gap, pill_y, x1, pill_y + 56), fill=_rgb("tint"), outline=_rgb("border"), width=1
    )
    draw.text(
        (x0 + tw + gap + 18, pill_y + 15),
        r_txt,
        fill=_rgb("blue_dark"),
        font=_fit_font(draw, r_txt, 22, 16, tw - 36, bold=True),
    )

    _paste_chart(img, draw, chart_png, (x0, pill_y + 82, x1, y1 - 70))
    return _save_png(img)


def _compose_monthly_card(ctx: ed.ExportContext, temp_png: bytes, rain_png: bytes) -> bytes:
    img, draw = _new_card()
    x0, _, x1, y1 = SAFE_ZONE
    top = _draw_chrome(
        draw, ctx, 4, "Seasonal and monthly snapshot", f"{ctx.selected_year} garden overview"
    )

    seasons = ed.compute_seasonal_rows(ctx)
    gap = 14
    sw = (SAFE_W - 3 * gap) // 4
    sh = 148
    for i, s in enumerate(seasons):
        sx = x0 + i * (sw + gap)
        draw.rectangle(
            (sx, top, sx + sw, top + sh), fill=_rgb("paper"), outline=_rgb("border"), width=2
        )
        draw.rectangle((sx, top, sx + sw, top + 6), fill=_rgb("blue"))
        draw.text((sx + 14, top + 18), s["label"], fill=_rgb("ink"), font=_load_font(22, bold=True))
        draw.text(
            (sx + 14, top + 58),
            ed.fmt_val(s["temp"], "°C", 1),
            fill=_rgb("warm_dark"),
            font=_load_font(28, bold=True),
        )
        draw.text(
            (sx + 14, top + 102),
            ed.fmt_val(s["rain"], "mm", 0),
            fill=_rgb("blue_dark"),
            font=_load_font(24, bold=False),
        )

    chart_top = top + sh + 24
    chart_h = (y1 - 70 - chart_top - 20) // 2
    _paste_chart(img, draw, temp_png, (x0, chart_top, x1, chart_top + chart_h))
    _paste_chart(img, draw, rain_png, (x0, chart_top + chart_h + 20, x1, y1 - 70))
    return _save_png(img)


def _compose_trends_card(ctx: ed.ExportContext, trend_png: bytes) -> bytes:
    img, draw = _new_card()
    x0, _, x1, y1 = SAFE_ZONE
    top = _draw_chrome(
        draw,
        ctx,
        5,
        "Long-term garden trends",
        f"Yatton Garden archive ({ctx.archive_start_year}–{ctx.archive_end_year})",
    )
    chart_bot = top + 590
    _paste_chart(img, draw, trend_png, (x0, top, x1, chart_bot))

    # Closing extremes strip (metric only, km/h for Open-Meteo wind).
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
    peak_gust = (
        float(ctx.daily["om_wind_gusts_max_kmh"].max())
        if "om_wind_gusts_max_kmh" in ctx.daily.columns
        and ctx.daily["om_wind_gusts_max_kmh"].notna().any()
        else None
    )
    items = [
        (
            "Warmest day (garden)",
            ed.fmt_val(warm[0]["value"], "°C", 1) if warm else "—",
            warm[0]["label"] if warm else "",
        ),
        (
            "Coldest night (garden)",
            ed.fmt_val(cold[0]["value"], "°C", 1) if cold else "—",
            cold[0]["label"] if cold else "",
        ),
        (
            "Wettest day (garden)",
            ed.fmt_val(wet[0]["value"], "mm", 1) if wet else "—",
            wet[0]["label"] if wet else "",
        ),
        ("Peak wind gust (Open-Meteo)", ed.fmt_val(peak_gust, "km/h", 1), "Yatton reference"),
    ]
    rec_top = chart_bot + 26
    draw.text(
        (x0, rec_top), "All-time highlights", fill=_rgb("blue"), font=_load_font(26, bold=True)
    )
    ry = rec_top + 42
    row_h = 68
    for i, (lbl, val, when) in enumerate(items):
        if i % 2 == 1:
            draw.rectangle((x0, ry, x1, ry + row_h), fill=_rgb("tint"))
        draw.text((x0 + 18, ry + 18), lbl, fill=_rgb("text"), font=_load_font(23, bold=False))
        f_v = _load_font(25, bold=True)
        draw.text((x1 - 240 - _text_w(draw, val, f_v), ry + 17), val, fill=_rgb("ink"), font=f_v)
        draw.text((x1 - 220, ry + 20), when, fill=_rgb("muted"), font=_load_font(20, bold=False))
        draw.line((x0, ry + row_h, x1, ry + row_h), fill=_rgb("hairline"), width=1)
        ry += row_h
    return _save_png(img)


def build_social_carousel(
    ctx: ed.ExportContext,
    *,
    rendered_charts: dict[str, bytes] | None = None,
) -> dict[str, bytes]:
    """Generate the 5-card 3:4 PNG carousel and return ``{filename: png_bytes}``."""
    if rendered_charts is not None:
        charts = rendered_charts
    else:
        charts = {
            "m_temp": _render_fig_png(build_monthly_temp_figure(ctx), 900, 640),
            "cum_rain": _render_fig_png(build_cumulative_rain_figure(ctx), 900, 640),
            "m_rain": _render_fig_png(build_monthly_rain_figure(ctx), 900, 380),
            "m_temp_mini": _render_fig_png(build_monthly_temp_figure(ctx), 900, 380),
            "trend": _render_fig_png(build_garden_trend_figure(ctx), 900, 560),
        }

    return {
        "01_cover.png": _compose_cover(ctx),
        "02_temperature.png": _compose_temp_card(ctx, charts["m_temp"]),
        "03_rainfall.png": _compose_rain_card(ctx, charts["cum_rain"]),
        "04_monthly.png": _compose_monthly_card(ctx, charts["m_temp_mini"], charts["m_rain"]),
        "05_trends.png": _compose_trends_card(ctx, charts["trend"]),
    }


def build_social_carousel_zip_bytes(png_map: dict[str, bytes]) -> bytes:
    """Bundle generated PNG card bytes into an in-memory ZIP archive."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in png_map.items():
            if (
                not name
                or "/" in name
                or "\\" in name
                or Path(name).name != name
                or name in (".", "..")
            ):
                raise ValueError(f"Unsafe ZIP entry name: {name!r}")
            zf.writestr(name, data)
    return buf.getvalue()


def _parse_args(argv: Iterable[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Export a 5-card 3:4 (1080 x 1440 px) PNG weather carousel."
    )
    parser.add_argument(
        "--year", type=int, default=None, help="Year to export (default: latest full year)"
    )
    parser.add_argument("--out", type=Path, default=ed.DEFAULT_OUTPUT_DIR, help="Output directory")
    parser.add_argument(
        "--zip", dest="make_zip", action="store_true", help="Also write a ZIP archive of all 5 PNGs"
    )
    return parser.parse_args(list(argv) if argv is not None else None)


def main(argv: Iterable[str] | None = None) -> None:
    args = _parse_args(argv)
    if args.out.exists() and not args.out.is_dir():
        print(
            f"Error: --out must be a directory, not an existing file: {args.out}",
            file=sys.stderr,
        )
        sys.exit(2)
    try:
        ctx = ed.load_export_context(selected_year=args.year)
        png_map = build_social_carousel(ctx)
    except (ValueError, ImportError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)
    iso = date.today().isoformat()
    out_dir = args.out / f"yatton_social_{ctx.selected_year}_{iso}"
    out_dir.mkdir(parents=True, exist_ok=True)
    staged: list[tuple[Path, Path]] = []
    try:
        for fname, data in png_map.items():
            target = out_dir / fname
            part = out_dir / f"{fname}.part"
            ed.atomic_write_bytes(part, data)
            staged.append((part, target))
        for part, target in staged:
            os.replace(part, target)
    except Exception:
        for part, _target in staged:
            part.unlink(missing_ok=True)
        raise
    print(f"Wrote {len(png_map)} PNG cards (1080 x 1440 px) to: {out_dir}")
    if args.make_zip:
        zip_path = args.out / f"yatton_social_{ctx.selected_year}_{iso}.zip"
        zip_bytes = build_social_carousel_zip_bytes(png_map)
        ed.atomic_write_bytes(zip_path, zip_bytes)
        print(f"Wrote ZIP archive: {zip_path} ({len(zip_bytes) / 1024:.1f} KB)")


if __name__ == "__main__":
    main()
