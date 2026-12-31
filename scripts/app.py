#!/usr/bin/env python3
# Read-only, zero-sidebar Streamlit and Plotly dashboard for exploring Yatton garden weather data.
from __future__ import annotations

import calendar
import html
import importlib
import inspect
import math
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

SCRIPTS_DIR = Path(__file__).resolve().parent
USER_GUIDE_PATH = SCRIPTS_DIR.parent / "docs" / "general_user_guide.md"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

def _load_sibling_module(name: str, *, force_reload: bool = False) -> tuple[Any, bool]:
    """Import a sibling script, reloading if it changed while Streamlit is running."""
    mod_path = SCRIPTS_DIR / f"{name}.py"
    try:
        stat = mod_path.stat()
        sig: tuple[int, int] | None = (int(stat.st_mtime_ns), int(stat.st_size))
    except OSError:
        sig = None
    was_loaded = name in sys.modules
    mod = importlib.import_module(name)
    prev_sig = getattr(mod, "_yatton_file_sig", None)
    reloaded = False
    if (
        was_loaded
        and st.runtime.exists()
        and (force_reload or (sig is not None and prev_sig != sig))
    ):
        # Streamlit Cloud hot-pulls scripts/app.py without restarting Python, so
        # sibling modules in sys.modules can otherwise stay stale across commits.
        mod = importlib.reload(mod)
        reloaded = True
    if sig is not None:
        setattr(mod, "_yatton_file_sig", sig)
    return mod, reloaded


rc, _rc_reloaded = _load_sibling_module("record_context")
ss, _ss_reloaded = _load_sibling_module("station_store")
rt, _rt_reloaded = _load_sibling_module(
    "record_trends", force_reload=_rc_reloaded or _ss_reloaded
)
ec, _ec_reloaded = _load_sibling_module("explorer_core", force_reload=_rc_reloaded)
if _rc_reloaded or _ss_reloaded or _rt_reloaded or _ec_reloaded:
    st.cache_data.clear()

NAV_VIEWS: tuple[str, ...] = (
    "Overview",
    "Year",
    "Month",
    "Day",
    "Heatmaps",
    "Trends",
    "Events",
    "About",
)

OPEN_METEO_MIN_YEAR = ec.OPEN_METEO_MIN_YEAR
OPEN_METEO_URL = ec.OPEN_METEO_URL
CC_BY_4_URL = ec.CC_BY_4_URL
OPEN_METEO_ATTRIBUTION_HTML = (
    f'<a href="{OPEN_METEO_URL}" target="_blank" rel="noopener noreferrer">'
    "Weather data by Open-Meteo.com</a> "
    f'(<a href="{CC_BY_4_URL}" target="_blank" rel="noopener noreferrer">CC BY 4.0</a>)'
)
OPEN_METEO_ATTRIBUTION_MD = (
    f"[Weather data by Open-Meteo.com]({OPEN_METEO_URL}) "
    f"([CC BY 4.0]({CC_BY_4_URL}))"
)
TRAILING_MEAN_COLOR = ec.TRAILING_MEAN_COLOR
OPEN_METEO_OVERLAY_COLOR = ec.OPEN_METEO_OVERLAY_COLOR
MISSING_CELL_BG = ec.MISSING_CELL_BG
UI_RAIN_COLORSCALE = ec.UI_RAIN_COLORSCALE
STATIC_PLOT_CONFIG: dict[str, Any] = {
    "staticPlot": True,
    "displayModeBar": False,
    "displaylogo": False,
    "scrollZoom": False,
}

APP_CSS = """
<style>
section[data-testid="stSidebar"],
div[data-testid="collapsedControl"],
button[data-testid="stSidebarCollapseButton"] {
    display: none !important;
}
.block-container {
    padding-top: 1.1rem;
    padding-bottom: 2.2rem;
    max-width: 1120px;
}
.app-eyebrow {
    font-size: 0.82rem;
    font-weight: 600;
    color: #475569;
    margin-bottom: 0.1rem;
    letter-spacing: 0.01em;
}
.app-title {
    font-size: 1.95rem;
    font-weight: 800;
    line-height: 1.15;
    margin: 0 0 0.2rem 0;
    color: #0f172a;
}
.app-subtitle {
    font-size: 0.92rem;
    color: #475569;
    margin: 0 0 0.65rem 0;
}
.info-callout {
    background-color: #eff6ff;
    border: 1px solid #bfdbfe;
    color: #1d4ed8;
    border-radius: 10px;
    padding: 0.65rem 0.9rem;
    font-size: 0.9rem;
    line-height: 1.38;
    margin: 0.45rem 0 0.75rem 0;
}
.warning-callout {
    background-color: #fffbeb;
    border: 1px solid #fde68a;
    color: #92400e;
    border-radius: 10px;
    padding: 0.65rem 0.9rem;
    font-size: 0.9rem;
    line-height: 1.38;
    margin: 0.45rem 0 0.75rem 0;
}
.note-callout {
    background-color: #f8fafc;
    border: 1px solid #e2e8f0;
    color: #334155;
    border-radius: 10px;
    padding: 0.6rem 0.85rem;
    font-size: 0.88rem;
    line-height: 1.38;
    margin: 0.4rem 0 0.65rem 0;
}
.rank-lines {
    display: flex;
    flex-direction: column;
    gap: 0.3rem;
    margin: 0.1rem 0 0.7rem 0;
}
.rank-line {
    font-size: 0.88rem;
    line-height: 1.4;
    color: #334155;
}
.rank-badge {
    display: inline-block;
    font-size: 0.72rem;
    font-weight: 700;
    letter-spacing: 0.01em;
    padding: 0.1rem 0.45rem;
    border-radius: 999px;
    margin-left: 0.35rem;
    vertical-align: middle;
    background-color: #e0f2fe;
    color: #0369a1;
    border: 1px solid #bae6fd;
}
.rank-badge-alltime {
    background-color: #fef3c7;
    color: #92400e;
    border: 1px solid #fcd34d;
}
.homog-pill {
    display: inline-block;
    font-size: 0.72rem;
    font-weight: 700;
    letter-spacing: 0.01em;
    padding: 0.14rem 0.5rem;
    border-radius: 999px;
    vertical-align: middle;
    white-space: nowrap;
}
.homog-pill-adjusted {
    background-color: #dcfce7;
    color: #166534;
    border: 1px solid #86efac;
}
.top-record-banner {
    background-color: #fffbeb;
    border: 1px solid #fcd34d;
    color: #78350f;
    border-radius: 10px;
    padding: 0.55rem 0.85rem;
    font-size: 0.88rem;
    line-height: 1.38;
    margin: 0.35rem 0 0.65rem 0;
}
.chart-heading {
    font-size: 1rem;
    font-weight: 700;
    color: #0f172a;
    margin: 0.45rem 0 0.15rem 0;
}
.kpi-grid {
    display: grid;
    grid-template-columns: repeat(var(--kpi-cols, 3), minmax(0, 1fr));
    gap: 0.5rem;
    margin: 0.25rem 0 0.75rem 0;
}
.kpi-tile {
    background-color: rgba(128, 128, 128, 0.06);
    border: 1px solid rgba(128, 128, 128, 0.22);
    border-radius: 9px;
    padding: 10px 13px;
    display: flex;
    flex-direction: column;
    justify-content: center;
    gap: 2px;
    min-width: 0;
}
.kpi-label {
    font-size: 0.84rem;
    line-height: 1.25;
    color: #334155;
    font-weight: 600;
    overflow-wrap: break-word;
}
.kpi-value {
    font-size: 1.22rem;
    font-weight: 700;
    line-height: 1.2;
    color: #0f172a;
    font-variant-numeric: tabular-nums;
    overflow-wrap: break-word;
}
.kpi-sub {
    font-size: 0.79rem;
    line-height: 1.25;
    color: #475569;
    overflow-wrap: break-word;
}
.footer-provenance {
    border-top: 1px solid #e2e8f0;
    margin-top: 1.8rem;
    padding-top: 0.8rem;
    font-size: 0.8rem;
    color: #64748b;
}
.footer-provenance a {
    color: #475569;
    text-decoration: underline;
    text-underline-offset: 2px;
}
.footer-provenance a:hover {
    color: #0f172a;
}
.record-table {
    width: 100%;
    border-collapse: collapse;
    margin: 0.35rem 0 0.5rem 0;
    font-size: 0.82rem;
    font-variant-numeric: tabular-nums;
    color: #0f172a;
}
.record-table th,
.record-table td {
    padding: 6px 5px;
    border-bottom: 1px solid rgba(128, 128, 128, 0.22);
    text-align: right;
    white-space: nowrap;
}
.record-table th:first-child,
.record-table td:first-child {
    text-align: left;
    font-weight: 600;
}
.record-table thead th {
    font-size: 0.78rem;
    font-weight: 700;
    color: #334155;
    border-bottom: 1px solid rgba(128, 128, 128, 0.38);
}
.rank-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    box-sizing: border-box;
    background-color: rgba(128, 128, 128, 0.05);
    border: 1px solid rgba(128, 128, 128, 0.20);
    border-radius: 8px;
    padding: 8px 12px;
    width: 100%;
    min-width: 0;
}
.rank-main {
    min-width: 0;
    flex: 1 1 auto;
    display: flex;
    flex-direction: column;
    gap: 2px;
}
.rank-title {
    font-size: 0.92rem;
    font-weight: 600;
    line-height: 1.28;
    color: #0f172a;
    overflow-wrap: break-word;
}
.rank-sub {
    font-size: 0.79rem;
    line-height: 1.28;
    color: #475569;
    overflow-wrap: break-word;
}
.rank-value {
    font-size: 0.96rem;
    font-weight: 700;
    line-height: 1.2;
    color: #0f172a;
    font-variant-numeric: tabular-nums;
    white-space: nowrap;
    flex: 0 0 auto;
    text-align: right;
}
div[data-testid="stHorizontalBlock"]:has(.rank-row) {
    align-items: center !important;
    flex-wrap: nowrap !important;
    gap: 8px !important;
    width: 100% !important;
}
div[data-testid="stElementContainer"]:has(.rank-row) {
    flex: 1 1 0% !important;
    min-width: 0 !important;
    width: 100% !important;
    overflow: visible !important;
}
div[data-testid="stElementContainer"]:has(.rank-row) > div[data-testid="stMarkdown"],
div[data-testid="stElementContainer"]:has(.rank-row) div[data-testid="stMarkdownContainer"] {
    width: 100% !important;
    max-width: 100% !important;
    min-width: 0 !important;
    margin-bottom: 0 !important;
    overflow: visible !important;
}
div[data-testid="stHorizontalBlock"]:has(.rank-row)
    > div[data-testid="stElementContainer"]:has(button) {
    flex: 0 0 auto !important;
    width: auto !important;
}
div[data-testid="stHorizontalBlock"]:has(.rank-row) button {
    white-space: nowrap !important;
}
div[data-testid="stElementContainer"].st-key-ov_otd {
    margin: 0.25rem 0 0.5rem 0;
}
div[data-testid="stElementContainer"].st-key-ov_otd div[data-testid="stButton"] button {
    background-color: #4b6f9c;
    border: 1px solid #3f628c;
    border-radius: 9px;
    color: #ffffff;
    min-height: 2.85rem;
    padding: 0.55rem 1rem;
    font-weight: 600;
    box-shadow: 0 1px 2px rgba(53, 84, 122, 0.14);
    transition: background-color 0.15s ease, border-color 0.15s ease, box-shadow 0.15s ease;
}
div[data-testid="stElementContainer"].st-key-ov_otd div[data-testid="stButton"] button p,
div[data-testid="stElementContainer"].st-key-ov_otd div[data-testid="stButton"] button span {
    color: #ffffff;
    font-size: 1rem;
    font-weight: 600;
    letter-spacing: 0.01em;
}
div[data-testid="stElementContainer"].st-key-ov_otd
    div[data-testid="stButton"]
    button:focus:not(:active):not(:disabled) {
    background-color: #4b6f9c;
    border-color: #3f628c;
    color: #ffffff;
    box-shadow: 0 1px 2px rgba(53, 84, 122, 0.14);
}
div[data-testid="stElementContainer"].st-key-ov_otd
    div[data-testid="stButton"]
    button:hover:not(:disabled) {
    background-color: #3f628c;
    border-color: #35547a;
    color: #ffffff;
    box-shadow: 0 2px 6px rgba(53, 84, 122, 0.20);
}
div[data-testid="stElementContainer"].st-key-ov_otd
    div[data-testid="stButton"]
    button:hover:not(:disabled) p,
div[data-testid="stElementContainer"].st-key-ov_otd
    div[data-testid="stButton"]
    button:hover:not(:disabled) span {
    color: #ffffff;
}
div[data-testid="stElementContainer"].st-key-ov_otd
    div[data-testid="stButton"]
    button:active:not(:disabled) {
    background-color: #35547a;
    border-color: #2b4564;
    color: #ffffff;
    box-shadow: none;
}
div[data-testid="stElementContainer"].st-key-ov_otd
    div[data-testid="stButton"]
    button:focus-visible {
    outline: 2px solid #9fb7d4;
    outline-offset: 2px;
}
@media (max-width: 900px) {
    .kpi-grid {
        grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
    }
}
@media (max-width: 640px) {
    .app-title {
        font-size: 1.55rem;
    }
    .kpi-grid {
        grid-template-columns: minmax(0, 1fr);
        gap: 0.42rem;
    }
    .kpi-tile {
        display: grid;
        grid-template-columns: minmax(0, 1fr) auto;
        grid-template-areas:
            "label value"
            "sub value";
        align-items: center;
        column-gap: 12px;
        row-gap: 2px;
        padding: 9px 12px;
    }
    .kpi-label { grid-area: label; }
    .kpi-sub { grid-area: sub; }
    .kpi-value {
        grid-area: value;
        text-align: right;
        font-size: 1.12rem;
    }
    .rank-row {
        gap: 8px;
        padding: 8px 10px;
    }
    .rank-title {
        font-size: 0.87rem;
    }
    .rank-sub {
        font-size: 0.76rem;
    }
    .rank-value {
        font-size: 0.9rem;
    }
}
</style>
"""


def _streamlit_version_tuple() -> tuple[int, ...]:
    parts: list[int] = []
    for token in getattr(st, "__version__", "0.0.0").split(".")[:3]:
        digits = "".join(ch for ch in token if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts)


def _stretch_kwargs(widget_fn: Any) -> dict[str, Any]:
    params = inspect.signature(widget_fn).parameters
    if "use_container_width" not in params or _streamlit_version_tuple() >= (1, 50, 0):
        if "width" in params:
            return {"width": "stretch"}
    return {"use_container_width": True}


def _content_width_kwargs(widget_fn: Any) -> dict[str, Any]:
    params = inspect.signature(widget_fn).parameters
    if "width" in params:
        return {"width": "content"}
    return {}


def _markdown_stretch_kwargs() -> dict[str, Any]:
    """Request full-width Markdown rendering when supported by Streamlit."""
    params = inspect.signature(st.markdown).parameters
    if "width" in params:
        return {"width": "stretch"}
    return {}


def _rank_list_container() -> Any:
    """Return a compact vertical container for ranked card lists."""
    params = inspect.signature(st.container).parameters
    if "gap" in params:
        return st.container(gap="xsmall")
    return st.container()


def _horizontal_nav_container(*, wrap: bool = False) -> Any:
    """Return a compact non-wrapping horizontal flex container when supported by Streamlit."""
    params = inspect.signature(st.container).parameters
    if "horizontal" in params:
        return st.container(horizontal=True, wrap=wrap, vertical_alignment="center", gap="small")
    return st.container()


def _enforce_static_figure(fig: go.Figure) -> go.Figure:
    """Return a copy of ``fig`` configured as a fixed, non-interactive graphic."""
    render_fig = go.Figure(fig)
    render_fig.update_layout(
        dragmode=False,
        hovermode=False,
    )
    render_fig.update_xaxes(fixedrange=True, automargin=True)
    render_fig.update_yaxes(fixedrange=True, automargin=True)
    return render_fig


def show_plotly_chart(
    fig: go.Figure,
    *,
    key: str | None = None,
    on_select: str = "ignore",
    selection_mode: tuple[str, ...] = ("points",),
) -> Any:
    """Render a Plotly figure as a static, full-width, non-interactive graphic."""
    _ = (on_select, selection_mode)
    title_text = (fig.layout.title.text or "").strip() if fig.layout.title else ""
    render_fig = _enforce_static_figure(fig)
    if title_text:
        st.markdown(
            f"<div class='chart-heading'>{html.escape(title_text)}</div>",
            unsafe_allow_html=True,
        )
        render_fig.update_layout(title=None)
    kwargs = _stretch_kwargs(st.plotly_chart)
    if key is not None:
        kwargs["key"] = key
    if "config" in inspect.signature(st.plotly_chart).parameters:
        kwargs["config"] = dict(STATIC_PLOT_CONFIG)
    return st.plotly_chart(render_fig, **kwargs)


def _render_rank_card_html(title: str, value: str, subtext: str = "") -> str:
    """Build compact single-row HTML for ranked list entries in Local records and Events."""
    sub_html = f'<div class="rank-sub">{html.escape(subtext)}</div>' if subtext else ""
    return (
        '<div class="rank-row">'
        f'<div class="rank-main"><div class="rank-title">{html.escape(title)}</div>{sub_html}</div>'
        f'<div class="rank-value">{html.escape(value)}</div>'
        "</div>"
    )


def _daily_rain_yaxis_range(values: pd.Series | list[float], *, imperial: bool) -> list[float]:
    """Return [low, high] y-axis range with slight negative padding for trace markers."""
    arr = np.asarray(values, dtype=float)
    finite = arr[np.isfinite(arr)]
    ymax = float(finite.max()) if finite.size else 0.0
    min_pad = _convert_value(0.35, "rain", imperial)
    low = -max(0.05 * ymax, min_pad)
    high = max(ymax * 1.12, _convert_value(1.0, "rain", imperial))
    return [low, high]


def _temp_extreme_yaxis_range(values: pd.Series, *, imperial: bool) -> list[float] | None:
    """Return a data-driven temperature y-axis range padded by ~2 °C (or ~3.6 °F)."""
    arr = pd.to_numeric(values, errors="coerce").to_numpy(dtype=float)
    finite = arr[np.isfinite(arr)]
    if finite.size == 0:
        return None
    pad = 3.6 if imperial else 2.0
    return [float(math.floor(finite.min() - pad)), float(math.ceil(finite.max() + pad))]


_count_logged_days = ec.count_logged_days
_clip_open_meteo = ec.clip_open_meteo
_format_extreme_date_label = ec.format_extreme_date_label
_extract_extreme_with_ties = ec.extract_extreme_with_ties
_extract_wettest_day = ec.extract_wettest_day
_extract_extreme_dates = ec.extract_extreme_dates
_compute_month_rain_buckets = ec.compute_month_rain_buckets


def _format_month_rank_caption(m_rank: dict[str, Any]) -> str:
    """Format a monthly rainfall rank naturally from the wet or dry end."""
    rank = m_rank.get("rank")
    total = m_rank.get("n")
    month_name = m_rank.get("month_name")
    if rank is None or not total or not month_name:
        return ""
    rank_i = int(rank)
    total_i = int(total)
    if rank_i > total_i / 2:
        dry_rank = total_i - rank_i + 1
        return (
            f"Rainfall rank: **{rc.ordinal(dry_rank)} driest {month_name}** "
            f"out of {total_i} qualifying years."
        )
    return (
        f"Rainfall rank: **{rc.ordinal(rank_i)} wettest {month_name}** "
        f"out of {total_i} qualifying years."
    )


def _format_rank_badge_html(label: str, *, all_time: bool = False) -> str:
    """Render a compact text-only badge for top-10 records."""
    cls = "rank-badge rank-badge-alltime" if all_time else "rank-badge"
    return f'<span class="{cls}">{html.escape(label)}</span>'


def _format_year_rank_summary(year_ranks: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Build HTML rank lines and top-3 banner notes for a complete year."""
    specs = (
        ("precip_mm", "Rainfall", "wettest", "driest"),
        ("temp_midrange_c", "Temperature", "warmest", "coolest"),
    )
    lines: list[str] = []
    top3_notes: list[str] = []
    any_ineligible = False
    for col, label, high_adj, low_adj in specs:
        info = year_ranks.get(col) or {}
        if not info.get("eligible") or info.get("rank_high") is None or not info.get("n"):
            any_ineligible = True
            continue
        r_hi = int(info["rank_high"])
        r_lo = int(info["rank_low"])
        n = int(info["n"])
        adj, r = rc.pick_closer_extreme(r_hi, r_lo, high_adj, low_adj)
        badge = ""
        if r <= 10:
            badge = _format_rank_badge_html(f"Top 10 {adj}", all_time=True)
        if r <= 3:
            top3_notes.append(f"{rc.ordinal(r)} {adj} year ever")
        text = (
            f"<strong>{html.escape(label)}:</strong> "
            f"{html.escape(rc.ordinal(r))} {html.escape(adj)} year ever "
            f"(of {html.escape(rc.format_count(n))} complete years){badge}"
        )
        lines.append(f'<div class="rank-line">{text}</div>')
    note = "Rank shown for complete years only." if any_ineligible else ""
    return {"lines_html": lines, "top3_notes": top3_notes, "note": note}


def _format_month_rank_summary(month_ranks: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Build HTML rank lines and all-time top-10 banner notes for a complete month."""
    specs = (
        ("precip_sum_mm", "Rainfall", "wettest", "driest"),
        ("temp_midrange_mean_c", "Temperature", "warmest", "coolest"),
    )
    lines: list[str] = []
    all_time_notes: list[str] = []
    any_ineligible = False
    for col, label, high_adj, low_adj in specs:
        info = month_ranks.get(col) or {}
        same = info.get("same_month") or {}
        overall = info.get("all_time") or {}
        month_name = info.get("month_name") or ""
        if (
            not info.get("eligible")
            or same.get("rank_high") is None
            or overall.get("rank_high") is None
            or not same.get("n")
            or not overall.get("n")
        ):
            any_ineligible = True
            continue
        s_adj, s_r = rc.pick_closer_extreme(
            int(same["rank_high"]), int(same["rank_low"]), high_adj, low_adj
        )
        a_adj, a_r = rc.pick_closer_extreme(
            int(overall["rank_high"]), int(overall["rank_low"]), high_adj, low_adj
        )
        badges: list[str] = []
        if s_r <= 10:
            badges.append(_format_rank_badge_html(f"Top 10 {month_name}"))
        if a_r <= 10:
            badges.append(_format_rank_badge_html("Top 10 all-time", all_time=True))
            all_time_notes.append(f"{rc.ordinal(a_r)} {a_adj} month overall")
        text = (
            f"<strong>{html.escape(label)}:</strong> "
            f"{html.escape(rc.ordinal(s_r))} {html.escape(s_adj)} {html.escape(month_name)} ever, "
            f"and {html.escape(rc.ordinal(a_r))} {html.escape(a_adj)} month overall"
            f"{''.join(badges)}"
        )
        lines.append(f'<div class="rank-line">{text}</div>')
    note = "Rank shown for complete months only." if any_ineligible else ""
    return {"lines_html": lines, "all_time_notes": all_time_notes, "note": note}


def _format_day_rank_summary(
    sel_date: date,
    row: pd.Series,
    ranks: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Build percentage-based HTML rank lines and all-time top-10 banner notes for a day."""
    if not ranks:
        return {"lines_html": [], "all_time_notes": []}
    month_name = rc.MONTH_NAMES_LONG[sel_date.month - 1]
    date_label = rc.format_day_month(sel_date.month, sel_date.day)
    precip_val = pd.to_numeric(pd.Series([row.get("precip_mm")]), errors="coerce").iloc[0]
    is_dry_day = (
        not bool(row.get("is_precip_not_recorded", False))
        and not bool(row.get("is_trace", False))
        and pd.notna(precip_val)
        and float(precip_val) == 0.0
    )

    specs = (
        ("temp_max_c", "Max temp", "warmest", "coolest", True),
        ("temp_min_c", "Min temp", "mildest", "coldest", True),
        ("precip_mm", "Rainfall", "wettest", "driest", False),
    )
    lines: list[str] = []
    all_time_notes: list[str] = []
    for col, label, high_adj, low_adj, allow_low in specs:
        rm = ranks.get(col) or {}
        if (rm.get("date") or {}).get("rank_high") is None:
            continue
        parts: list[str] = []
        badges: list[str] = []
        if col == "precip_mm" and is_dry_day:
            # Show the share of dry days per pool without implying a unique top-10 record.
            for pool_key, pool_desc in (
                ("date", f"{date_label} dates"),
                ("month", f"{month_name} days"),
                ("all_time", "days overall"),
            ):
                pool = rm.get(pool_key) or {}
                r_hi = pool.get("rank_high")
                n = pool.get("n")
                if r_hi is None or not n:
                    continue
                r_hi_i, n_i = int(r_hi), int(n)
                dry_count = max(0, n_i - r_hi_i + 1)
                if dry_count <= 0:
                    continue
                pct_txt = rc.format_rank_percent(dry_count, n_i)
                parts.append(f"{pct_txt} of {pool_desc}")
            if parts:
                lines.append(
                    f'<div class="rank-line"><strong>{html.escape(label)}:</strong> '
                    f"dry ({html.escape(' · '.join(parts))})</div>"
                )
            continue
        for pool_key, pool_desc, badge_prefix in (
            ("date", f"{date_label} dates", f"Top 10 {date_label}"),
            ("month", f"{month_name} days", f"Top 10 {month_name}"),
            ("all_time", "days overall", "Top 10 all-time"),
        ):
            pool = rm.get(pool_key) or {}
            r_hi = pool.get("rank_high")
            r_lo = pool.get("rank_low")
            n = pool.get("n")
            if r_hi is None or r_lo is None or not n:
                continue
            r_hi_i, r_lo_i, n_i = int(r_hi), int(r_lo), int(n)
            if allow_low:
                adj, r = rc.pick_closer_extreme(r_hi_i, r_lo_i, high_adj, low_adj)
            else:
                adj, r = high_adj, r_hi_i
            pct_txt = rc.format_rank_percent(r, n_i)
            if r <= 10:
                parts.append(
                    f"{rc.ordinal(r)} {adj} of {rc.format_count(n_i)} {pool_desc} (top {pct_txt})"
                )
                is_all_time = pool_key == "all_time"
                badges.append(_format_rank_badge_html(badge_prefix, all_time=is_all_time))
                if is_all_time:
                    all_time_notes.append(f"{rc.ordinal(r)} {adj} day overall ({label.lower()})")
            else:
                parts.append(f"in {adj} {pct_txt} of {pool_desc}")
        if parts:
            lines.append(
                f'<div class="rank-line"><strong>{html.escape(label)}:</strong> '
                f"{html.escape(' · '.join(parts))}{''.join(badges)}</div>"
            )
    return {"lines_html": lines, "all_time_notes": all_time_notes}


def _render_rank_lines(lines_html: list[str], *, note: str = "") -> None:
    if lines_html:
        st.markdown(
            f'<div class="rank-lines">{"".join(lines_html)}</div>',
            unsafe_allow_html=True,
        )
    if note:
        st.caption(note)


def _render_top_record_banner(notes: list[str], *, heading: str = "Top 10 record") -> None:
    if not notes:
        return
    body = " · ".join(notes)
    st.markdown(
        f'<div class="top-record-banner"><strong>{html.escape(heading)}:</strong> '
        f"{html.escape(body)}</div>",
        unsafe_allow_html=True,
    )


_format_month_om_context = ec.format_month_om_context


def _build_month_daily_table(mdf: pd.DataFrame, *, imperial: bool = False) -> pd.DataFrame:
    """Build the clean, British-formatted day-by-day observations table for Month View."""
    rows: list[dict[str, str]] = []
    for _, r in mdf.sort_values("date").iterrows():
        d_val = r["date"]
        d_lbl = rc.format_day_month(int(d_val.month), int(d_val.day), short_month=True)
        is_rep = bool(r.get("is_repeat", False))
        is_tr = bool(r.get("is_trace", False))
        is_not_rec = bool(r.get("is_precip_not_recorded", False))
        is_imp = bool(r.get("is_imputed", False))
        is_mod = bool(r.get("is_modelled", False))
        qc_flag = _clean_text(r.get("qc_flag"))

        hi_txt = (
            rc.format_temp(float(r["temp_max_c"]), imperial)
            if pd.notna(r.get("temp_max_c"))
            else "—"
        )
        lo_txt = (
            rc.format_temp(float(r["temp_min_c"]), imperial)
            if pd.notna(r.get("temp_min_c"))
            else "—"
        )
        if is_not_rec:
            rain_txt = "Not recorded"
        elif is_tr:
            rain_txt = "Trace"
        elif pd.notna(r.get("precip_mm")):
            rain_txt = rc.format_rain(float(r["precip_mm"]), imperial)
        else:
            rain_txt = "—"

        notes: list[str] = []
        if "omitted_row" in qc_flag:
            notes.append("Missing workbook")
        elif is_mod:
            notes.append("Modelled away span")
        elif is_rep:
            notes.append("Away / holiday span")
        elif hi_txt == "—" and lo_txt == "—" and rain_txt == "—":
            notes.append("Away / missing")
        if "temp_swapped" in qc_flag:
            notes.append("Swapped temps")
        if is_imp:
            notes.append("Gap-filled")
        if is_not_rec:
            notes.append("Gauge not yet active")

        rows.append(
            {
                "Date": d_lbl,
                "Max": hi_txt,
                "Min": lo_txt,
                "Rain": rain_txt,
                "Status / Notes": "; ".join(notes),
            }
        )
    return pd.DataFrame(rows, columns=["Date", "Max", "Min", "Rain", "Status / Notes"])


def _shows_trace_dry_checkbox(category: str) -> bool:
    """Return True when the Events category uses the 'Count trace days as dry' option."""
    return category in {"Dry spells", "Wet spells"}


def _format_story_metric_label(kind: str, summary_value: float | None, imperial: bool) -> str:
    """Return metric-specific British prose label for an Events spell entry."""
    if summary_value is None:
        return ""
    if kind == "wet":
        return f"total {rc.format_rain(summary_value, imperial)}"
    if kind == "heatwave":
        return f"peak {rc.format_temp(summary_value, imperial)}"
    if kind in {"cold_snap", "frost_run"}:
        return f"lowest {rc.format_temp(summary_value, imperial)}"
    return rc.format_temp(summary_value, imperial)


def _format_story_card_parts(idx: int, sp: Any, imperial: bool) -> tuple[str, str, str]:
    """Return (title, value, subtext) for an Events spell card with gap notes in subtext."""
    s_lbl = rc.format_uk_date_short(sp.start_date)
    e_lbl = rc.format_uk_date_short(sp.end_date)
    meta_parts: list[str] = []
    if sp.kind == "dry" and sp.trace_days > 0:
        meta_parts.append(f"{sp.trace_days} trace")
    if sp.borders_gap:
        meta_parts.append("borders gap")
    metric_lbl = _format_story_metric_label(sp.kind, sp.summary_value, imperial)
    value_txt = metric_lbl if metric_lbl else f"{sp.days} days"
    title_txt = f"{idx}. {sp.days} days" if metric_lbl else f"{idx}. {s_lbl} to {e_lbl}"
    sub_parts = [f"{s_lbl} to {e_lbl}", *meta_parts] if metric_lbl else meta_parts
    return title_txt, value_txt, " · ".join(sub_parts)


def build_metric_grid_html(
    tiles: list[dict[str, str | None]],
    columns: int = 3,
) -> str:
    """Build compact, responsive CSS-grid HTML for bordered KPI and summary tiles."""
    cols = max(1, int(columns))
    parts = [f'<div class="kpi-grid" style="--kpi-cols: {cols};">']
    for tile in tiles:
        label = html.escape(str(tile.get("label") or ""))
        value = html.escape(str(tile.get("value") or ""))
        subtext_raw = tile.get("subtext")
        sub_html = (
            f'<div class="kpi-sub">{html.escape(str(subtext_raw))}</div>' if subtext_raw else ""
        )
        parts.append(
            f'<div class="kpi-tile">'
            f'<div class="kpi-label">{label}</div>'
            f'<div class="kpi-value">{value}</div>'
            f"{sub_html}"
            f"</div>"
        )
    parts.append("</div>")
    return "".join(parts)


def render_metric_grid(tiles: list[dict[str, str | None]], columns: int = 3) -> None:
    st.markdown(build_metric_grid_html(tiles, columns=columns), unsafe_allow_html=True)


MODEL_GAPS_ON_NOTICE = ec.MODEL_GAPS_ON_NOTICE
HOMOG_ADJUST_START = ec.HOMOG_ADJUST_START
HOMOG_ADJUST_END = ec.HOMOG_ADJUST_END
_overlaps_homog_window = ec.overlaps_homog_window
_df_overlaps_homog_window = ec.df_overlaps_homog_window


def _homog_title_suffix(adjusted: bool) -> str:
    """Return a concise chart title suffix when minimum temperatures are adjusted."""
    return " — adjusted" if adjusted else ""


def _homog_adjusted_pill_html(text: str = "Adjusted lows") -> str:
    """Return an inline HTML status pill for adjusted minimum temperatures."""
    return f'<span class="homog-pill homog-pill-adjusted">{html.escape(text)}</span>'


def _on_homog_toggle_change(widget_key: str, pref_key: str) -> None:
    """Persist a per-chart homogenisation choice across tab navigation."""
    prefs = st.session_state.setdefault("homog_prefs", {})
    prefs[pref_key] = bool(st.session_state.get(widget_key, False))


def _extract_fig_title(fig: go.Figure) -> str:
    """Return the figure's title text, or an empty string if unset."""
    title_obj = getattr(fig.layout, "title", None)
    text = getattr(title_obj, "text", None) if title_obj is not None else None
    return str(text) if text else ""


def _render_chart_heading(title_text: str) -> None:
    """Render an HTML chart heading placed above a chart-local control."""
    if title_text:
        st.markdown(
            f'<div class="chart-heading">{html.escape(title_text)}</div>',
            unsafe_allow_html=True,
        )


def _strip_fig_title(fig: go.Figure) -> None:
    """Remove a figure's internal title when rendered externally above its toggle."""
    has_top_annot = any(
        getattr(a, "yref", None) == "paper" and (getattr(a, "y", 0) or 0) >= 1.0
        for a in (fig.layout.annotations or ())
    )
    has_top_axis = getattr(fig.layout.xaxis, "side", None) == "top"
    existing_margin = fig.layout.margin.to_plotly_json() if fig.layout.margin else {}
    existing_margin["t"] = 24 if (has_top_annot or has_top_axis) else 10
    fig.update_layout(title={"text": ""}, margin=existing_margin)


def _show_homog_headed_chart(
    title_slot: Any,
    fig: go.Figure,
    *,
    key: str,
    toggle_shown: bool,
) -> None:
    """Place fig's title above its toggle when shown, otherwise render fig normally."""
    if toggle_shown:
        title_text = _extract_fig_title(fig)
        if title_text:
            with title_slot:
                _render_chart_heading(title_text)
            _strip_fig_title(fig)
    show_plotly_chart(fig, key=key)


def _render_chart_homog_control(
    key: str,
    *,
    default: bool,
    has_homog_data: bool,
    show_toggle: bool = True,
) -> bool:
    """Render a chart-local Adjust pre-2005 lows toggle with an Adjusted lows pill when on."""
    if not has_homog_data or not show_toggle:
        return False
    prefs = st.session_state.setdefault("homog_prefs", {})
    initial = bool(prefs.get(key, default))
    if key not in st.session_state:
        st.session_state[key] = initial
    with _horizontal_nav_container(wrap=True):
        val = bool(
            st.toggle(
                "Adjust pre-2005 lows",
                key=key,
                on_change=_on_homog_toggle_change,
                args=(key, key),
            )
        )
        if val:
            st.markdown(_homog_adjusted_pill_html(), unsafe_allow_html=True)
    prefs[key] = val
    return val


def _homog_chart_note(
    imperial: bool,
    *,
    kind: str = "temps",
    use_modelled_gaps: bool = False,
    overlay: bool = False,
) -> str:
    """Return a single plain-English sentence explaining homogenised minimum temperatures."""
    avg_shift = "−3.0 °F" if imperial else "−1.7 °C"
    overlay_tail = "; Open-Meteo is unchanged." if overlay else "."
    if kind == "frost":
        thresh = "32 °F" if imperial else "0 °C"
        return (
            f"Frost days count nights at or below {thresh} after adjusting minimum temperatures "
            f"from 10 December 1983 to 31 December 2004 (by around {avg_shift} on average) to "
            "match the cooler spot used since 2005; earlier readings (1981–1983) are left "
            f"unchanged{overlay_tail}"
        )
    if kind == "frost_heatmap":
        thresh = "32 °F" if imperial else "0 °C"
        return (
            f"Monthly frost-day totals count nights at or below {thresh} after adjusting minimum "
            f"temperatures from 10 December 1983 to 31 December 2004 (by around {avg_shift} on "
            "average) to match the cooler spot used since 2005; earlier readings (1981–1983) "
            f"are left unchanged{overlay_tail}"
        )
    if kind == "midrange_heatmap":
        return (
            "Monthly midrange averages use minimum temperatures adjusted from "
            f"10 December 1983 to 31 December 2004 (by around {avg_shift} on average) to match "
            "the cooler spot used since 2005; earlier readings (1981–1983) are left "
            f"unchanged{overlay_tail}"
        )
    if kind == "records":
        return (
            "Warm and Cold record counts are based on minimum temperatures adjusted from "
            f"10 December 1983 to 31 December 2004 (by around {avg_shift} on average) to match "
            "the cooler spot used since 2005; earlier readings (1981–1983) are left "
            f"unchanged{overlay_tail}"
        )
    if kind == "heatmap":
        prefix = (
            "Single-day monthly lows include placed away-span peaks and adjust minimum "
            "temperatures"
            if use_modelled_gaps
            else "Single-day monthly lows exclude holiday spans and adjust minimum temperatures"
        )
        return (
            f"{prefix} from 10 December 1983 to 31 December 2004 (by around {avg_shift} on "
            "average) to match the cooler spot used since 2005; earlier readings (1981–1983) "
            f"are left unchanged{overlay_tail}"
        )
    return (
        "Minimum temperatures from 10 December 1983 to 31 December 2004 are adjusted "
        f"(by around {avg_shift} on average) to match the cooler spot used since 2005; "
        f"earlier readings (1981–1983) are left unchanged{overlay_tail}"
    )


def render_info_callout(text: str) -> None:
    st.markdown(f'<div class="info-callout">{html.escape(text)}</div>', unsafe_allow_html=True)


def render_warning_callout(text: str) -> None:
    st.markdown(f'<div class="warning-callout">{html.escape(text)}</div>', unsafe_allow_html=True)


def render_note_callout(title: str, body: str) -> None:
    st.markdown(
        f'<div class="note-callout"><strong>{html.escape(title)}:</strong> '
        f"{html.escape(body)}</div>",
        unsafe_allow_html=True,
    )


_clean_text = ec.clean_text
_resolve_on_this_day_target = ec.resolve_on_this_day_target
_compute_om_seasonal_summary = ec.compute_om_seasonal_summary
_compute_om_annual_summary = ec.compute_om_annual_summary
_compute_om_annual_anomalies = ec.compute_om_annual_anomalies
_enrich_local_annual_summary = ec.enrich_local_annual_summary
_compute_trailing_mean = ec.compute_trailing_mean
_compute_complete_year_records = ec.compute_complete_year_records
_convert_series = ec.convert_series
_convert_value = ec.convert_value
_display_unit = ec.display_unit
_display_decimals = ec.display_decimals


# ---------------------------------------------------------------------------
# Pure-ish Plotly figure builders (also imported and smoke-tested offline)
# ---------------------------------------------------------------------------


def _missing_cell_heatmap_trace(
    z_missing: np.ndarray,
    x: list[Any],
    y: list[Any],
    *,
    xgap: int = 0,
    ygap: int = 0,
) -> go.Heatmap:
    """Build a non-interactive grey heatmap layer for missing cells only."""
    return go.Heatmap(
        z=z_missing,
        x=x,
        y=y,
        colorscale=[[0.0, MISSING_CELL_BG], [1.0, MISSING_CELL_BG]],
        zmin=0.0,
        zmax=1.0,
        showscale=False,
        hoverinfo="skip",
        xgap=xgap,
        ygap=ygap,
    )


def build_calendar_heatmap(
    df: pd.DataFrame,
    year: int,
    metric: str,
    *,
    source: str = "garden",
    imperial: bool = False,
    fixed_scale: bool = False,
    selected_date: date | None = None,
    scale_df: pd.DataFrame | None = None,
    title_suffix: str = "",
) -> go.Figure:
    """Build a horizontal Mon-Sun daily calendar heatmap for a single year."""
    spec = rc.METRIC_SPECS[source][metric]
    col_name = (
        f"om_{metric}" if (source == "open_meteo" and f"om_{metric}" in df.columns) else metric
    )
    unit = _display_unit(spec, imperial)
    dec = _display_decimals(spec, imperial)

    year_df = df[df["year"] == year].copy()
    cal_dates = pd.date_range(f"{year}-01-01", f"{year}-12-31", freq="D")
    jan1 = pd.Timestamp(year, 1, 1)
    first_monday = jan1 - pd.Timedelta(days=jan1.weekday())

    week_cols = [((d - first_monday).days) // 7 for d in cal_dates]
    day_rows = [d.weekday() for d in cal_dates]
    n_weeks = max(week_cols) + 1

    z = np.full((7, n_weeks), np.nan, dtype=float)
    hover = np.full((7, n_weeks), "", dtype=object)
    customdata = np.full((7, n_weeks), "", dtype=object)
    selected_coords: tuple[int, int] | None = None

    day_lookup: dict[date, tuple[Any, bool, bool, bool, str]] = {}
    for _, r in year_df.iterrows():
        d_date = r["date"].date()
        val = r.get(col_name)
        is_tr = bool(r.get("is_trace", False))
        is_rep = bool(r.get("is_repeat", False))
        is_not_rec = bool(r.get("is_precip_not_recorded", False))
        summ = _clean_text(r.get("om_summary")) or _clean_text(r.get("summary"))
        day_lookup[d_date] = (val, is_tr, is_rep, is_not_rec, summ)

    for d, col_idx, row_idx in zip(cal_dates, week_cols, day_rows):
        d_date = d.date()
        rec = day_lookup.get(d_date)
        if rec is None:
            continue
        customdata[row_idx, col_idx] = d_date.isoformat()
        if selected_date == d_date:
            selected_coords = (col_idx, row_idx)
        raw_val, is_tr, is_rep, is_not_rec, summ = rec
        date_str = d.strftime("%a %d %b %Y")
        if source == "garden" and metric == "precip_mm" and is_not_rec:
            hover[row_idx, col_idx] = f"<b>{date_str}</b><br>Rain gauge not yet recording"
        elif source == "garden" and metric == "precip_mm" and is_tr:
            z[row_idx, col_idx] = 0.0
            hover[row_idx, col_idx] = f"<b>{date_str}</b><br>Rainfall: Trace"
        elif pd.notna(raw_val):
            v = _convert_value(float(raw_val), spec["kind"], imperial)
            z[row_idx, col_idx] = v
            extra = "<br>Holiday repeat span" if (source == "garden" and is_rep) else ""
            if summ and source == "open_meteo":
                extra += f"<br>{html.escape(summ)}"
            hover[row_idx, col_idx] = (
                f"<b>{date_str}</b><br>{spec['label']}: {v:.{dec}f} {unit}{extra}"
            )
        else:
            hover[row_idx, col_idx] = f"<b>{date_str}</b><br>No data"

    month_positions = [
        float(np.mean([col_idx for d, col_idx in zip(cal_dates, week_cols) if d.month == m]))
        for m in range(1, 13)
    ]

    ref_df = scale_df if scale_df is not None else df
    ref_series = (
        _convert_series(ref_df[col_name].dropna().astype(float), spec["kind"], imperial)
        if col_name in ref_df.columns
        else pd.Series(dtype=float)
    )

    zmin: float | None = None
    zmax: float | None = None
    colorbar_title = unit
    if metric == "precip_mm":
        zmin = 0.0
        if not ref_series.empty:
            cap = max(_convert_value(15.0, "rain", imperial), float(ref_series.quantile(0.98)))
            zmax = round(cap, 2 if imperial else 0)
            cap_str = f"{zmax:.2f}" if imperial else f"{zmax:.0f}"
            colorbar_title = f"{unit} (cap {cap_str})"
    elif fixed_scale and not ref_series.empty:
        zmin = float(ref_series.quantile(0.01))
        zmax = float(ref_series.quantile(0.99))

    hm_colorscale = UI_RAIN_COLORSCALE if metric == "precip_mm" else spec["colorscale"]
    hm_kwargs: dict[str, Any] = {
        "z": z,
        "x": list(range(n_weeks)),
        "y": list(rc.WEEKDAY_NAMES),
        "colorscale": hm_colorscale,
        "text": hover,
        "customdata": customdata,
        "hoverinfo": "text",
        "hoverongaps": False,
        "xgap": 1,
        "ygap": 2,
        "colorbar": {
            "orientation": "h",
            "x": 0.5,
            "xanchor": "center",
            "y": -0.14,
            "yanchor": "top",
            "len": 0.92,
            "thickness": 12,
            "title": {"text": colorbar_title, "side": "top", "font": {"size": 11}},
        },
    }
    if zmin is not None:
        hm_kwargs["zmin"] = zmin
    if zmax is not None:
        hm_kwargs["zmax"] = zmax

    z_missing = np.full((7, n_weeks), np.nan, dtype=float)
    for col_idx, row_idx in zip(week_cols, day_rows):
        if np.isnan(z[row_idx, col_idx]):
            z_missing[row_idx, col_idx] = 1.0

    traces: list[go.BaseTraceType] = []
    if np.isfinite(z_missing).any():
        traces.append(
            _missing_cell_heatmap_trace(
                z_missing,
                list(range(n_weeks)),
                list(rc.WEEKDAY_NAMES),
                xgap=1,
                ygap=2,
            )
        )
    traces.append(go.Heatmap(**hm_kwargs))
    fig = go.Figure(data=traces)
    if selected_coords is not None:
        cx, cy = selected_coords
        fig.add_shape(
            type="rect",
            x0=cx - 0.5,
            x1=cx + 0.5,
            y0=cy - 0.5,
            y1=cy + 0.5,
            line={"color": "#0f172a", "width": 2},
        )

    source_tag = "Local records" if source == "garden" else "Open-Meteo Yatton"
    fig.update_layout(
        title={
            "text": (
                f"{year} daily calendar — {spec['label']} ({unit}) · {source_tag}{title_suffix}"
            ),
            "x": 0.0,
        },
        height=295,
        margin={"l": 8, "r": 8, "t": 28, "b": 74},
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        dragmode=False,
        xaxis={
            "tickmode": "array",
            "tickvals": month_positions,
            "ticktext": list(rc.MONTH_NAMES_SHORT),
            "side": "top",
            "showgrid": False,
            "zeroline": False,
            "fixedrange": True,
            "automargin": True,
            "autorange": False,
            "range": [-0.55, n_weeks - 0.45],
        },
        yaxis={
            "type": "category",
            "autorange": False,
            "range": [6.55, -0.55],
            "showticklabels": False,
            "showgrid": False,
            "zeroline": False,
            "fixedrange": True,
            "automargin": True,
        },
    )
    return fig


def build_year_temp_ribbon(
    year_df: pd.DataFrame,
    year: int,
    *,
    imperial: bool = False,
    normal_df: pd.DataFrame | None = None,
    title_suffix: str = "",
) -> go.Figure:
    """Build daily max/min temperature range chart with subtle away-span shading."""
    unit = rc.temp_unit_label(imperial)
    df = year_df.sort_values("date").copy()
    tmax = _convert_series(df["temp_max_c"], "temp", imperial)
    tmin = _convert_series(df["temp_min_c"], "temp", imperial)
    custom = df["date"].dt.strftime("%Y-%m-%d")

    fig = go.Figure()
    if normal_df is not None and not normal_df.empty:
        n_hi = _convert_series(normal_df["temp_max_c"], "temp", imperial)
        n_lo = _convert_series(normal_df["temp_min_c"], "temp", imperial)
        fig.add_trace(
            go.Scatter(
                x=normal_df["date"],
                y=n_hi,
                mode="lines",
                line={"width": 0},
                showlegend=False,
                hoverinfo="skip",
            )
        )
        fig.add_trace(
            go.Scatter(
                x=normal_df["date"],
                y=n_lo,
                mode="lines",
                line={"width": 0},
                fill="tonexty",
                fillcolor="rgba(148, 163, 184, 0.22)",
                name="1991–2020 typical range",
                hoverinfo="skip",
            )
        )

    fig.add_trace(
        go.Scatter(
            x=df["date"],
            y=tmax,
            mode="lines",
            line={"color": "#dc2626", "width": 1.4},
            name=f"Max ({unit})",
            customdata=custom,
            hovertemplate=f"%{{x|%d %b %Y}}<br>Max: %{{y:.1f}} {unit}<extra></extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=df["date"],
            y=tmin,
            mode="lines",
            line={"color": "#2563eb", "width": 1.4},
            fill="tonexty",
            fillcolor="rgba(251, 191, 36, 0.16)",
            name=f"Min ({unit})",
            customdata=custom,
            hovertemplate=f"%{{x|%d %b %Y}}<br>Min: %{{y:.1f}} {unit}<extra></extra>",
        )
    )

    away_spans = rc.find_away_spans(df)
    for span in away_spans:
        fig.add_vrect(
            x0=pd.Timestamp(span.start_date) - pd.Timedelta(hours=12),
            x1=pd.Timestamp(span.end_date) + pd.Timedelta(hours=12),
            fillcolor="rgba(148, 163, 184, 0.24)",
            line_width=0,
        )
    if away_spans:
        fig.add_trace(
            go.Scatter(
                x=[None],
                y=[None],
                mode="markers",
                marker={"symbol": "square", "size": 10, "color": "rgba(148, 163, 184, 0.45)"},
                name="Away / missing",
                showlegend=True,
                hoverinfo="skip",
            )
        )

    fig.update_layout(
        title={"text": f"{year} daily temperatures ({unit}){title_suffix}"},
        height=290,
        margin={"l": 8, "r": 8, "t": 28, "b": 42},
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        legend={"orientation": "h", "y": -0.22, "x": 0.0},
        yaxis={
            "title": None,
            "gridcolor": "rgba(148,163,184,0.22)",
            "fixedrange": True,
            "automargin": True,
        },
        xaxis={
            "tickformat": "%-d %b",
            "gridcolor": "rgba(148,163,184,0.12)",
            "fixedrange": True,
            "automargin": True,
        },
    )
    return fig


def build_cumulative_rain_chart(
    year_df: pd.DataFrame,
    all_df: pd.DataFrame,
    year: int,
    *,
    imperial: bool = False,
    show_open_meteo: bool = True,
) -> go.Figure:
    """Build cumulative annual rainfall vs 1991-2020 normal (plus optional Open-Meteo)."""
    unit = rc.rain_unit_label(imperial)
    dec = 2 if imperial else 0
    df = year_df.sort_values("date").copy()
    df["cum_garden"] = df["precip_mm"].fillna(0.0).cumsum()
    cum_g = _convert_series(df["cum_garden"], "rain", imperial)

    fig = go.Figure()
    base = all_df[
        (all_df["year"] >= rc.BASELINE_START_YEAR)
        & (all_df["year"] <= rc.BASELINE_END_YEAR)
        & (~all_df["is_precip_not_recorded"].astype(bool))
    ].copy()
    if not base.empty:
        base["doy"] = base["date"].dt.day_of_year
        norm_daily = base.groupby("doy")["precip_mm"].mean().cumsum()
        norm_dates = [date(year, 1, 1) + timedelta(days=int(d) - 1) for d in norm_daily.index]
        # Clamp leap-day overflow when target year is non-leap.
        valid_pairs = [
            (dt_val, _convert_value(float(v), "rain", imperial))
            for dt_val, v in zip(norm_dates, norm_daily.values)
            if dt_val.year == year
        ]
        if valid_pairs:
            fig.add_trace(
                go.Scatter(
                    x=[p[0] for p in valid_pairs],
                    y=[p[1] for p in valid_pairs],
                    mode="lines",
                    line={"color": "#94a3b8", "width": 1.6, "dash": "dot"},
                    name="1991–2020 normal",
                    hovertemplate=f"%{{x|%d %b}}<br>Normal: %{{y:.{dec}f}} {unit}<extra></extra>",
                )
            )

    if show_open_meteo and "om_precip_mm" in df.columns and df["om_precip_mm"].notna().any():
        om_cum = _convert_series(df["om_precip_mm"].fillna(0.0).cumsum(), "rain", imperial)
        fig.add_trace(
            go.Scatter(
                x=df["date"],
                y=om_cum,
                mode="lines",
                line={"color": "#64748b", "width": 1.4, "dash": "dash"},
                name="Open-Meteo Yatton",
                hovertemplate=f"%{{x|%d %b}}<br>Open-Meteo: %{{y:.{dec}f}} {unit}<extra></extra>",
            )
        )

    fig.add_trace(
        go.Scatter(
            x=df["date"],
            y=cum_g,
            mode="lines",
            line={"color": "#2563eb", "width": 2.4},
            name=f"{year} local records",
            hovertemplate=f"%{{x|%d %b %Y}}<br>Cumulative: %{{y:.{dec}f}} {unit}<extra></extra>",
        )
    )
    fig.update_layout(
        title={"text": f"{year} cumulative rainfall ({unit})"},
        height=275,
        margin={"l": 8, "r": 8, "t": 28, "b": 38},
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        legend={"orientation": "h", "y": -0.22, "x": 0.0},
        yaxis={
            "title": None,
            "gridcolor": "rgba(148,163,184,0.22)",
            "fixedrange": True,
            "automargin": True,
        },
        xaxis={
            "tickformat": "%-d %b",
            "gridcolor": "rgba(148,163,184,0.12)",
            "fixedrange": True,
            "automargin": True,
        },
    )
    return fig


def build_month_by_year_heatmap(
    matrix_df: pd.DataFrame,
    title: str,
    unit: str,
    colorscale: Any,
    decimals: int = 1,
) -> go.Figure:
    """Build a clickable Year x Month heatmap grid (1981-present x Jan-Dec)."""
    years = list(matrix_df.index)
    z = matrix_df.to_numpy(dtype=float)
    hover = []
    customdata = []
    for yi, y in enumerate(years):
        h_row = []
        c_row = []
        for mi in range(12):
            v = z[yi, mi]
            c_row.append(f"{y}-{mi + 1:02d}-01")
            if math.isfinite(v):
                h_row.append(f"<b>{rc.MONTH_NAMES_LONG[mi]} {y}</b><br>{v:.{decimals}f} {unit}")
            else:
                h_row.append(f"<b>{rc.MONTH_NAMES_LONG[mi]} {y}</b><br>Incomplete or unavailable")
        hover.append(h_row)
        customdata.append(c_row)

    x_months = list(rc.MONTH_NAMES_SHORT)
    y_years = [str(y) for y in years]
    z_missing = np.where(np.isfinite(z), np.nan, 1.0)
    traces: list[go.BaseTraceType] = []
    if np.isfinite(z_missing).any():
        traces.append(_missing_cell_heatmap_trace(z_missing, x_months, y_years, xgap=1, ygap=1))
    traces.append(
        go.Heatmap(
            z=z,
            x=x_months,
            y=y_years,
            colorscale=colorscale,
            text=hover,
            customdata=customdata,
            hoverinfo="text",
            hoverongaps=False,
            xgap=1,
            ygap=1,
            colorbar={
                "orientation": "h",
                "x": 0.5,
                "xanchor": "center",
                "y": -0.05,
                "yanchor": "top",
                "len": 0.92,
                "thickness": 12,
                "title": {"text": unit, "side": "top", "font": {"size": 11}},
            },
        )
    )
    fig = go.Figure(data=traces)
    height = max(360, min(920, 128 + len(years) * 16))
    yaxis_cfg: dict[str, Any] = {
        "type": "category",
        "fixedrange": True,
        "automargin": True,
    }
    if y_years:
        yaxis_cfg["autorange"] = False
        yaxis_cfg["range"] = [len(y_years) - 0.5, -0.5]
    else:
        yaxis_cfg["autorange"] = "reversed"
    fig.update_layout(
        title={"text": title},
        height=height,
        margin={"l": 8, "r": 8, "t": 30, "b": 74},
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        xaxis={
            "type": "category",
            "side": "top",
            "fixedrange": True,
            "automargin": True,
            "autorange": False,
            "range": [-0.5, len(x_months) - 0.5],
        },
        yaxis=yaxis_cfg,
    )
    return fig


def build_warming_stripes(
    years: list[int],
    anomalies_c: list[float],
    *,
    imperial: bool = False,
    source_label: str = "",
    show_shift_marker: bool = False,
    x_range: tuple[int, int] | None = None,
) -> go.Figure:
    """Build climate warming stripes from annual temperature anomalies."""
    unit = rc.temp_unit_label(imperial)
    vals = [rc.delta_c_to_f(a) if (imperial and math.isfinite(a)) else a for a in anomalies_c]
    finite = [v for v in vals if math.isfinite(v)]
    span = max(abs(min(finite)), abs(max(finite)), 1.0) if finite else 1.0
    hover = [
        f"<b>{y}</b><br>{v:+.2f} {unit} vs 1991–2020"
        if math.isfinite(v)
        else f"<b>{y}</b><br>Incomplete"
        for y, v in zip(years, vals)
    ]
    x_years = [str(y) for y in years]
    z_arr = np.array([vals], dtype=float)
    z_missing = np.where(np.isfinite(z_arr), np.nan, 1.0)
    traces: list[go.BaseTraceType] = []
    if np.isfinite(z_missing).any():
        traces.append(_missing_cell_heatmap_trace(z_missing, x_years, [""], xgap=1))
    traces.append(
        go.Heatmap(
            z=[vals],
            x=x_years,
            y=[""],
            colorscale="RdBu_r",
            zmin=-span,
            zmax=span,
            showscale=False,
            text=[hover],
            hoverinfo="text",
            xgap=1,
        )
    )
    fig = go.Figure(data=traces)
    top_margin = 26
    if show_shift_marker and 2004 in years and 2005 in years:
        x_pos = (years.index(2004) + years.index(2005)) / 2.0
        fig.add_vline(
            x=x_pos,
            line_width=1.8,
            line_dash="dash",
            line_color="#d97706",
        )
        fig.add_annotation(
            x=x_pos,
            y=1.03,
            xref="x",
            yref="paper",
            text="2004–2005 shift",
            showarrow=False,
            xanchor="center",
            yanchor="bottom",
            font={"size": 10, "color": "#b45309"},
        )
        top_margin = 42
    xaxis_cfg: dict[str, Any] = {
        "type": "category",
        "fixedrange": True,
        "automargin": True,
    }
    if x_range is not None and years:
        lo_y, hi_y = x_range
        if lo_y in years and hi_y in years:
            xaxis_cfg["autorange"] = False
            xaxis_cfg["range"] = [years.index(lo_y) - 0.5, years.index(hi_y) + 0.5]
    elif years:
        xaxis_cfg["autorange"] = False
        xaxis_cfg["range"] = [-0.5, len(years) - 0.5]
    suffix = f" — {source_label}" if source_label else ""
    fig.update_layout(
        title={"text": f"Warming stripes (annual anomaly, {unit} vs 1991–2020){suffix}"},
        height=148 if top_margin > 26 else 135,
        margin={"l": 8, "r": 8, "t": top_margin, "b": 28},
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        yaxis={
            "type": "category",
            "showticklabels": False,
            "fixedrange": True,
            "automargin": True,
            "autorange": False,
            "range": [-0.5, 0.5],
        },
        xaxis=xaxis_cfg,
    )
    return fig


def build_annual_temp_anomaly_chart(
    ann_df: pd.DataFrame,
    *,
    value_col: str = "temp_midrange_c",
    source: str = "garden",
    imperial: bool = False,
    show_primary: bool = True,
    overlay_ann_df: pd.DataFrame | None = None,
    overlay_label: str = "Open-Meteo anomaly",
    notes: list[dict[str, str]] | None = None,
    x_range: tuple[int, int] | None = None,
    show_shift_marker: bool = True,
    title_suffix: str = "",
) -> go.Figure:
    """Build annual temperature anomaly bar chart vs 1991–2020 with 5-year trailing mean."""
    unit = rc.temp_unit_label(imperial)
    df = ann_df.sort_values("year").copy() if not ann_df.empty else pd.DataFrame()
    fig = go.Figure()
    temp_kind_lbl = "mean" if source == "open_meteo" else "midrange"
    title_text = f"Annual {temp_kind_lbl} temperature anomaly ({unit}) vs 1991–2020 baseline"

    if (
        show_primary
        and not df.empty
        and value_col in df.columns
        and "passes_temp_year" in df.columns
    ):
        vals = df[value_col].where(df["passes_temp_year"].astype(bool), np.nan)
        base_vals = vals[
            (df["year"] >= rc.BASELINE_START_YEAR) & (df["year"] <= rc.BASELINE_END_YEAR)
        ].dropna()
        ref_c = float(base_vals.mean()) if not base_vals.empty else float("nan")
        if math.isfinite(ref_c):
            ref_disp = _convert_value(ref_c, "temp", imperial)
            title_text = (
                f"Annual {temp_kind_lbl} temperature anomaly ({unit}) vs 1991–2020 baseline "
                f"({ref_disp:.2f} {unit})"
            )
            anom_c = vals - ref_c
            anom = anom_c * 9.0 / 5.0 if imperial else anom_c
            warm_y = anom.where(anom >= 0, np.nan)
            cool_y = anom.where(anom < 0, np.nan)
            fig.add_trace(
                go.Bar(
                    x=df["year"],
                    y=warm_y,
                    marker_color="#dc2626",
                    name="Warmer than baseline",
                    hovertemplate=f"%{{x}}<br>%{{y:+.2f}} {unit}<extra></extra>",
                )
            )
            fig.add_trace(
                go.Bar(
                    x=df["year"],
                    y=cool_y,
                    marker_color="#2563eb",
                    name="Cooler than baseline",
                    hovertemplate=f"%{{x}}<br>%{{y:+.2f}} {unit}<extra></extra>",
                )
            )
            trail = _compute_trailing_mean(df["year"], anom, window=5)
            if trail.notna().any():
                fig.add_trace(
                    go.Scatter(
                        x=df["year"],
                        y=trail,
                        mode="lines",
                        line={"color": TRAILING_MEAN_COLOR, "width": 2.2},
                        name="5-year trailing mean",
                        hovertemplate=f"%{{x}}<br>5-yr mean: %{{y:+.2f}} {unit}<extra></extra>",
                    )
                )

    if overlay_ann_df is not None and not overlay_ann_df.empty:
        om_df = _clip_open_meteo(overlay_ann_df).sort_values("year").copy()
        if not om_df.empty:
            if not show_primary and "mean" in om_df.columns:
                om_base_vals = om_df[
                    (om_df["year"] >= rc.BASELINE_START_YEAR)
                    & (om_df["year"] <= rc.BASELINE_END_YEAR)
                ]["mean"].dropna()
                if not om_base_vals.empty:
                    om_ref_disp = _convert_value(float(om_base_vals.mean()), "temp", imperial)
                    title_text = (
                        f"Annual mean temperature anomaly ({unit}) vs 1991–2020 baseline "
                        f"({om_ref_disp:.2f} {unit})"
                    )
            om_anoms = om_df["anomaly_c"]
            if imperial:
                om_anoms = om_anoms * 9.0 / 5.0
            fig.add_trace(
                go.Scatter(
                    x=om_df["year"],
                    y=om_anoms,
                    mode="lines",
                    line={"color": OPEN_METEO_OVERLAY_COLOR, "width": 2.0, "dash": "dash"},
                    name=overlay_label,
                    hovertemplate=f"%{{x}}<br>{overlay_label}: %{{y:+.2f}} {unit}<extra></extra>",
                )
            )
            if not show_primary:
                om_trail = _compute_trailing_mean(om_df["year"], om_anoms, window=5)
                if om_trail.notna().any():
                    fig.add_trace(
                        go.Scatter(
                            x=om_df["year"],
                            y=om_trail,
                            mode="lines",
                            line={"color": TRAILING_MEAN_COLOR, "width": 2.2},
                            name="5-year trailing mean",
                            hovertemplate=(
                                f"%{{x}}<br>5-yr mean: %{{y:+.2f}} {unit}<extra></extra>"
                            ),
                        )
                    )

    fig.add_hline(y=0, line_width=1, line_color="rgba(100,116,139,0.55)")
    if source == "open_meteo":
        fig.add_vline(x=2017, line_width=1.6, line_dash="dash", line_color="#d97706")
        fig.add_annotation(
            x=2017,
            y=1.02,
            xref="x",
            yref="paper",
            text="2017: IFS model shift",
            showarrow=False,
            xanchor="right",
            yanchor="bottom",
            font={"size": 10, "color": "#b45309"},
        )
    elif show_shift_marker:
        fig.add_vline(
            x=rc.SHIFT_MARKER_YEAR, line_width=1.6, line_dash="dash", line_color="#d97706"
        )
        fig.add_annotation(
            x=rc.SHIFT_MARKER_YEAR,
            y=1.02,
            xref="x",
            yref="paper",
            text="2004–2005 shift",
            showarrow=False,
            xanchor="center",
            yanchor="bottom",
            font={"size": 10, "color": "#b45309"},
        )
    if notes:
        for n in notes:
            d_txt = n.get("date_or_year", "").strip()
            if len(d_txt) >= 4 and d_txt[:4].isdigit():
                fig.add_vline(
                    x=int(d_txt[:4]),
                    line_width=1.0,
                    line_dash="dash",
                    line_color="#94a3b8",
                )

    xaxis_cfg: dict[str, Any] = {
        "gridcolor": "rgba(148,163,184,0.12)",
        "fixedrange": True,
        "automargin": True,
    }
    if x_range is not None:
        xaxis_cfg["range"] = [x_range[0] - 0.6, x_range[1] + 0.6]

    fig.update_layout(
        title={"text": f"{title_text}{title_suffix}"},
        barmode="overlay",
        height=320,
        margin={"l": 8, "r": 8, "t": 42, "b": 46},
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        legend={"orientation": "h", "y": -0.22, "x": 0.0},
        yaxis={
            "title": None,
            "gridcolor": "rgba(148,163,184,0.22)",
            "fixedrange": True,
            "automargin": True,
        },
        xaxis=xaxis_cfg,
    )
    return fig


def build_annual_rainfall_trend_chart(
    ann_df: pd.DataFrame,
    *,
    source: str = "garden",
    imperial: bool = False,
    x_range: tuple[int, int] | None = None,
) -> go.Figure:
    """Build annual rainfall bar chart vs 1991–2020 baseline with 5-year trailing mean."""
    unit = rc.rain_unit_label(imperial)
    dec = 2 if imperial else 0
    df = ann_df.sort_values("year").copy() if not ann_df.empty else pd.DataFrame()
    fig = go.Figure()

    if not df.empty and "precip_mm" in df.columns and "passes_rain_year" in df.columns:
        raw_p = df["precip_mm"].where(df["passes_rain_year"].astype(bool), np.nan)
        vals = _convert_series(raw_p, "rain", imperial)
        base_vals = vals[
            (df["year"] >= rc.BASELINE_START_YEAR) & (df["year"] <= rc.BASELINE_END_YEAR)
        ].dropna()
        ref = float(base_vals.mean()) if not base_vals.empty else float("nan")
        if math.isfinite(ref):
            above_y = vals.where(vals >= ref, np.nan)
            below_y = vals.where(vals < ref, np.nan)
            fig.add_trace(
                go.Bar(
                    x=df["year"],
                    y=above_y,
                    marker_color="#2563eb",
                    name="Above baseline",
                    hovertemplate=f"%{{x}}<br>%{{y:.{dec}f}} {unit}<extra></extra>",
                )
            )
            fig.add_trace(
                go.Bar(
                    x=df["year"],
                    y=below_y,
                    marker_color="#f59e0b",
                    name="Below baseline",
                    hovertemplate=f"%{{x}}<br>%{{y:.{dec}f}} {unit}<extra></extra>",
                )
            )
            ref_lbl = (
                f"1991–2020 baseline: {ref:.2f} {unit}"
                if imperial
                else f"1991–2020 baseline: {ref:.0f} {unit}"
            )
            fig.add_hline(
                y=ref,
                line_width=1.4,
                line_dash="dot",
                line_color="#475569",
            )
            # Keep baseline label left-aligned in the top margin so it never obscures bars.
            fig.add_annotation(
                x=0.0,
                y=1.02,
                xref="paper",
                yref="paper",
                text=ref_lbl,
                showarrow=False,
                xanchor="left",
                yanchor="bottom",
                bgcolor="#334155",
                borderpad=3,
                font={"size": 10, "color": "#ffffff"},
            )
        else:
            fig.add_trace(
                go.Bar(
                    x=df["year"],
                    y=vals,
                    marker_color="#2563eb",
                    name="Total rainfall",
                    hovertemplate=f"%{{x}}<br>%{{y:.{dec}f}} {unit}<extra></extra>",
                )
            )

        trail = _compute_trailing_mean(df["year"], vals, window=5)
        if trail.notna().any():
            fig.add_trace(
                go.Scatter(
                    x=df["year"],
                    y=trail,
                    mode="lines",
                    line={"color": TRAILING_MEAN_COLOR, "width": 2.2},
                    name="5-year trailing mean",
                    hovertemplate=f"%{{x}}<br>5-yr mean: %{{y:.{dec}f}} {unit}<extra></extra>",
                )
            )

    if source == "open_meteo":
        fig.add_vline(x=2017, line_width=1.6, line_dash="dash", line_color="#d97706")
        fig.add_annotation(
            x=2017,
            y=1.02,
            xref="x",
            yref="paper",
            text="2017: IFS shift",
            showarrow=False,
            xanchor="right",
            yanchor="bottom",
            font={"size": 10, "color": "#b45309"},
        )

    xaxis_cfg: dict[str, Any] = {
        "gridcolor": "rgba(148,163,184,0.12)",
        "fixedrange": True,
        "automargin": True,
    }
    if x_range is not None:
        xaxis_cfg["range"] = [x_range[0] - 0.6, x_range[1] + 0.6]

    fig.update_layout(
        title={"text": f"Annual trend — Total rainfall ({unit})"},
        barmode="overlay",
        height=325,
        margin={"l": 8, "r": 8, "t": 44, "b": 46},
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        legend={"orientation": "h", "y": -0.22, "x": 0.0},
        yaxis={
            "title": None,
            "gridcolor": "rgba(148,163,184,0.22)",
            "fixedrange": True,
            "automargin": True,
        },
        xaxis=xaxis_cfg,
    )
    return fig


def build_annual_metric_trend_chart(
    ann_df: pd.DataFrame,
    metric: str,
    *,
    imperial: bool = False,
    source_label: str = "",
    x_range: tuple[int, int] | None = None,
    show_shift_marker: bool = False,
    title_suffix: str = "",
) -> go.Figure:
    """Build annual bar chart with 5-year trailing mean for a chosen secondary metric."""
    meta: dict[str, tuple[str, str, str, int]] = {
        "temp_max_mean_c": ("Mean daily max temperature", "temp", "#dc2626", 1),
        "temp_min_mean_c": ("Mean daily min temperature", "temp", "#2563eb", 1),
        "temp_max_c": ("Warmest day", "temp", "#dc2626", 1),
        "temp_min_c": ("Coldest night", "temp", "#2563eb", 1),
        "frost_days": ("Frost days (min ≤ 0 °C)", "days", "#0ea5e9", 0),
        "wet_days": ("Wet days (≥ 1.0 mm)", "days", "#2563eb", 0),
        "precip_mm": ("Total rainfall", "rain", "#2563eb", 2 if imperial else 0),
        "precip_max_mm": ("Wettest day", "rain", "#2563eb", 2 if imperial else 1),
        "sunshine_hours": ("Total sunshine", "sun", "#f59e0b", 0),
    }
    label, kind, bar_color, dec = meta.get(
        metric, (metric.replace("_", " "), "other", "#2563eb", 1)
    )
    if kind == "temp":
        unit = rc.temp_unit_label(imperial)
        gate_col: str | None = (
            None if metric in {"temp_max_c", "temp_min_c"} else "passes_temp_year"
        )
    elif kind == "rain":
        unit = rc.rain_unit_label(imperial)
        gate_col = None if metric == "precip_max_mm" else "passes_rain_year"
    elif kind == "sun":
        unit = "h"
        gate_col = "passes_sun_year"
    else:
        unit = "days"
        gate_col = "passes_rain_year" if metric == "wet_days" else "passes_temp_year"

    fig = go.Figure()
    yaxis_cfg: dict[str, Any] = {
        "title": None,
        "gridcolor": "rgba(148,163,184,0.22)",
        "fixedrange": True,
        "automargin": True,
    }
    df = ann_df.sort_values("year").copy() if not ann_df.empty else pd.DataFrame()
    if not df.empty and metric in df.columns:
        raw = df[metric].astype(float)
        if gate_col is not None and gate_col in df.columns:
            raw = raw.where(df[gate_col].astype(bool), np.nan)
        vals = _convert_series(raw, kind, imperial)
        fig.add_trace(
            go.Bar(
                x=df["year"],
                y=vals,
                marker_color=bar_color,
                name=label,
                hovertemplate=f"%{{x}}<br>%{{y:.{dec}f}} {unit}<extra></extra>",
            )
        )
        # Exclude incomplete boundary years (e.g. partial 1981) from the trailing mean
        # for ungated annual extremes so partial coverage does not skew the trend line.
        trail_vals = (
            vals.where(df["is_complete_year"].astype(bool), np.nan)
            if (gate_col is None and "is_complete_year" in df.columns)
            else vals
        )
        trail = _compute_trailing_mean(df["year"], trail_vals, window=5)
        if trail.notna().any():
            fig.add_trace(
                go.Scatter(
                    x=df["year"],
                    y=trail,
                    mode="lines",
                    line={"color": TRAILING_MEAN_COLOR, "width": 2.1},
                    name="5-year trailing mean",
                    hovertemplate=f"%{{x}}<br>5-yr mean: %{{y:.{dec}f}} {unit}<extra></extra>",
                )
            )
        if kind == "temp":
            tight_range = _temp_extreme_yaxis_range(vals, imperial=imperial)
            if tight_range is not None:
                yaxis_cfg["range"] = tight_range

    xaxis_cfg: dict[str, Any] = {
        "gridcolor": "rgba(148,163,184,0.12)",
        "fixedrange": True,
        "automargin": True,
    }
    if x_range is not None:
        xaxis_cfg["range"] = [x_range[0] - 0.6, x_range[1] + 0.6]

    marker_drawn = False
    if show_shift_marker and not df.empty:
        yrs = df["year"].dropna().astype(int).tolist()
        if yrs and min(yrs) <= rc.SHIFT_MARKER_YEAR <= max(yrs):
            fig.add_vline(
                x=rc.SHIFT_MARKER_YEAR,
                line_width=1.6,
                line_dash="dash",
                line_color="#d97706",
            )
            fig.add_annotation(
                x=rc.SHIFT_MARKER_YEAR,
                y=1.02,
                xref="x",
                yref="paper",
                text="2004–2005 shift",
                showarrow=False,
                xanchor="center",
                yanchor="bottom",
                font={"size": 10, "color": "#b45309"},
            )
            marker_drawn = True

    suffix = f" — {source_label}" if source_label else ""
    title_unit = "" if kind == "days" else f" ({unit})"
    title_label = label[0].lower() + label[1:] if label else label
    fig.update_layout(
        title={"text": f"Annual {title_label}{title_unit}{suffix}{title_suffix}"},
        height=275,
        margin={"l": 8, "r": 8, "t": 42 if marker_drawn else 30, "b": 42},
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        legend={"orientation": "h", "y": -0.22, "x": 0.0},
        yaxis=yaxis_cfg,
        xaxis=xaxis_cfg,
    )
    return fig


def _pick_ref_label_position(
    series_list: list[pd.Series],
) -> tuple[float, str, str, int]:
    """Choose whitespace placement near y=1.0 for the expected-rate reference label."""
    candidates = (
        # (x_paper, xanchor, yanchor, yshift)
        (0.01, "left", "bottom", 4),
        (0.99, "right", "top", -4),
        (0.99, "right", "bottom", 4),
        (0.01, "left", "top", -4),
    )
    non_empty = [s.dropna() for s in series_list if s is not None and not s.dropna().empty]
    if not non_empty:
        return candidates[0]

    best_choice = candidates[0]
    best_dist = -1.0
    for x_p, x_anc, y_anc, y_sh in candidates:
        target_y = 1.25 if y_anc == "bottom" else 0.75
        min_d = float("inf")
        for s in non_empty:
            n = len(s)
            span = max(1, min(n, 8))
            slice_s = s.iloc[:span] if x_anc == "left" else s.iloc[-span:]
            if not slice_s.empty:
                d = float(np.min(np.abs(slice_s.to_numpy(dtype=float) - target_y)))
                if d < min_d:
                    min_d = d
        if min_d > best_dist:
            best_dist = min_d
            best_choice = (x_p, x_anc, y_anc, y_sh)
    return best_choice


def build_record_index_chart(
    title: str,
    primary_rolling: pd.DataFrame | None,
    series_specs: list[tuple[str, str, str]],
    *,
    mode: str = "Local records",
    overlay_rolling: pd.DataFrame | None = None,
    show_shift_marker: bool = False,
) -> go.Figure:
    """Build a compact mobile-first 10-year rolling Record-Breaking Index line chart.

    Parameters
    ----------
    series_specs:
        List of ``(column_name, display_label, hex_colour)`` pairs, e.g.
        ``[("warm_rolling_index", "Warm records", "#C0392B"), ...]``.
    mode:
        One of ``"Local records"``, ``"Open-Meteo"``, or ``"Overlay"``.
    """
    fig = go.Figure()
    all_y_vals: list[float] = [1.0]
    ref_check_series: list[pd.Series] = []
    valid_years: list[int] = []

    if primary_rolling is not None and not primary_rolling.empty:
        df = primary_rolling.sort_values("year")
        for col, label, colour in series_specs:
            if col not in df.columns:
                continue
            vals = pd.to_numeric(df[col], errors="coerce")
            mask = vals.notna() & np.isfinite(vals)
            if not mask.any():
                continue
            sub_y = df.loc[mask, "year"].astype(int)
            sub_v = vals.loc[mask]
            valid_years.extend(sub_y.tolist())
            all_y_vals.extend(sub_v.tolist())
            ref_check_series.append(sub_v)
            fig.add_trace(
                go.Scatter(
                    x=sub_y,
                    y=sub_v,
                    mode="lines",
                    name=label,
                    line={"color": colour, "width": 2.5},
                    hovertemplate=f"%{{x}}<br>{label}: %{{y:.2f}}×<extra></extra>",
                )
            )

    if mode == "Overlay" and overlay_rolling is not None and not overlay_rolling.empty:
        odf = overlay_rolling.sort_values("year")
        for col, label, colour in series_specs:
            if col not in odf.columns:
                continue
            vals = pd.to_numeric(odf[col], errors="coerce")
            mask = vals.notna() & np.isfinite(vals)
            if not mask.any():
                continue
            short_lbl = label.replace(" records", "")
            om_label = f"{short_lbl} (Open-Meteo)"
            sub_y = odf.loc[mask, "year"].astype(int)
            sub_v = vals.loc[mask]
            valid_years.extend(sub_y.tolist())
            all_y_vals.extend(sub_v.tolist())
            ref_check_series.append(sub_v)
            fig.add_trace(
                go.Scatter(
                    x=sub_y,
                    y=sub_v,
                    mode="lines",
                    name=om_label,
                    line={"color": colour, "width": 1.8, "dash": "dot"},
                    hovertemplate=f"%{{x}}<br>{om_label}: %{{y:.2f}}×<extra></extra>",
                )
            )

    # Horizontal neutral-grey reference line at 1.0× (expected if unchanging)
    fig.add_hline(y=1.0, line_width=1.4, line_dash="dash", line_color="#64748b")
    rx, rx_anc, ry_anc, ry_sh = _pick_ref_label_position(ref_check_series)
    fig.add_annotation(
        x=rx,
        y=1.0,
        xref="paper",
        yref="y",
        text="Expected if unchanging: 1.0×",
        showarrow=False,
        xanchor=rx_anc,
        yanchor=ry_anc,
        yshift=ry_sh,
        bgcolor="rgba(255,255,255,0.85)",
        borderpad=2,
        font={"size": 9.5, "color": "#475569"},
    )

    if show_shift_marker and valid_years:
        y_lo, y_hi = min(valid_years), max(valid_years)
        if y_lo <= rc.SHIFT_MARKER_YEAR <= y_hi:
            fig.add_vline(
                x=rc.SHIFT_MARKER_YEAR,
                line_width=1.6,
                line_dash="dash",
                line_color="#d97706",
            )
            fig.add_annotation(
                x=rc.SHIFT_MARKER_YEAR,
                y=1.02,
                xref="x",
                yref="paper",
                text="2004–2005 shift",
                showarrow=False,
                xanchor="center",
                yanchor="bottom",
                font={"size": 10, "color": "#b45309"},
            )

    finite_y_vals = [float(v) for v in all_y_vals if math.isfinite(float(v))]
    raw_max = max(finite_y_vals) if finite_y_vals else 2.0
    y_upper = max(2.0, math.ceil((raw_max * 1.12) * 2.0) / 2.0)
    dtick_val = 1.0 if y_upper >= 2.5 else 0.5

    xaxis_cfg: dict[str, Any] = {
        "gridcolor": "rgba(148,163,184,0.12)",
        "fixedrange": True,
        "automargin": True,
    }
    if valid_years:
        y_lo, y_hi = min(valid_years), max(valid_years)
        if y_hi > y_lo:
            xaxis_cfg["range"] = [y_lo - 0.5, y_hi + 0.5]

    fig.update_layout(
        title={"text": title},
        height=280,
        margin={"l": 8, "r": 8, "t": 36, "b": 8},
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        legend={
            "orientation": "h",
            "x": 0.0,
            "y": -0.22,
            "yanchor": "top",
            "font": {"size": 10.5},
        },
        yaxis={
            "title": None,
            "range": [0.0, y_upper],
            "dtick": dtick_val,
            "ticksuffix": "×",
            "gridcolor": "rgba(148,163,184,0.22)",
            "fixedrange": True,
            "automargin": True,
        },
        xaxis=xaxis_cfg,
    )
    return fig


def build_record_decade_table_html(table_df: pd.DataFrame) -> str:
    """Build a compact mobile-friendly HTML table for the record-breaking decade summary."""
    cols = ["Decade", "Warm", "Cold", "Wet", "Dry"]
    header_cells = "".join(f"<th>{html.escape(c)}</th>" for c in cols)
    body_rows: list[str] = []
    if not table_df.empty:
        for _, r in table_df.iterrows():
            cells = "".join(f"<td>{html.escape(str(r.get(c, '—')))}</td>" for c in cols)
            body_rows.append(f"<tr>{cells}</tr>")
    return (
        '<table class="record-table">'
        f"<thead><tr>{header_cells}</tr></thead>"
        f"<tbody>{''.join(body_rows)}</tbody>"
        "</table>"
    )


def _build_on_this_day_rain_chart(
    cohort: pd.DataFrame,
    month: int,
    day: int,
    *,
    years: list[int],
    imperial: bool = False,
) -> go.Figure:
    """Build static full-width rainfall bar chart for a single calendar date across years."""
    if (month, day) == (2, 29):
        years = [yr for yr in years if calendar.isleap(yr)]
    r_unit = rc.rain_unit_label(imperial)
    dec = 2 if imperial else 1
    by_year: dict[int, Any] = {}
    if not cohort.empty:
        for _, r in cohort.iterrows():
            by_year[int(r["year"])] = r

    bar_x: list[int] = []
    bar_y: list[float] = []
    trace_x: list[int] = []
    missing_x: list[int] = []
    for yr in years:
        r = by_year.get(yr)
        if r is None or bool(r.get("is_precip_not_recorded", False)):
            missing_x.append(yr)
            continue
        if bool(r.get("is_trace", False)):
            trace_x.append(yr)
            continue
        val = r.get("precip_mm")
        if pd.notna(val):
            bar_x.append(yr)
            bar_y.append(_convert_value(float(val), "rain", imperial))
        else:
            missing_x.append(yr)

    fig = go.Figure()
    for yr in missing_x:
        fig.add_vrect(
            x0=yr - 0.4,
            x1=yr + 0.4,
            fillcolor="rgba(148, 163, 184, 0.24)",
            line_width=0,
        )
    if bar_x:
        fig.add_trace(
            go.Bar(
                x=bar_x,
                y=bar_y,
                marker_color="#2563eb",
                name=f"Rainfall ({r_unit})",
                hovertemplate=f"%{{x}}: %{{y:.{dec}f}} {r_unit}<extra></extra>",
            )
        )
    if trace_x:
        fig.add_trace(
            go.Scatter(
                x=trace_x,
                y=[0.0] * len(trace_x),
                mode="markers",
                marker={"symbol": "triangle-up", "size": 7, "color": "#64748b"},
                name="Trace",
                hovertemplate="%{x}: Trace rainfall<extra></extra>",
            )
        )
    if missing_x:
        fig.add_trace(
            go.Scatter(
                x=[None],
                y=[None],
                mode="markers",
                marker={"symbol": "square", "size": 10, "color": "rgba(148, 163, 184, 0.45)"},
                name="Away / missing",
                showlegend=True,
                hoverinfo="skip",
            )
        )

    y_range = _daily_rain_yaxis_range(bar_y, imperial=imperial)
    x_cfg: dict[str, Any] = {"fixedrange": True, "automargin": True}
    if years:
        x_cfg["range"] = [min(years) - 0.6, max(years) + 0.6]
    fig.update_layout(
        title={"text": f"{rc.format_day_month(month, day)} rainfall across all years ({r_unit})"},
        height=245,
        margin={"l": 8, "r": 8, "t": 28, "b": 38},
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        legend={"orientation": "h", "y": -0.25, "x": 0.0},
        yaxis={"title": None, "range": y_range, "fixedrange": True, "automargin": True},
        xaxis=x_cfg,
    )
    return fig


# ---------------------------------------------------------------------------
# Cached dataset loaders (keyed on resolved file path, mtime_ns, and size)
# ---------------------------------------------------------------------------


def _empty_open_meteo_df() -> pd.DataFrame:
    cols = ["date", "year", "month", "day", "year_month", "summary", "sunrise", "sunset"]
    cols.extend(ss.OPEN_METEO_NUMERIC_COLUMNS)
    return pd.DataFrame(columns=cols)


def _empty_local_monthly_df() -> pd.DataFrame:
    cols = ["year_month", "year", "month", "passes_temp_gate", "passes_precip_gate"]
    cols.extend(ss.LOCAL_MONTHLY_NUMERIC_COLUMNS)
    return pd.DataFrame(columns=cols)


@st.cache_data(show_spinner=False)
def _cached_metadata(cache_key: tuple[str, int, int], path_str: str) -> dict[str, Any]:
    return ss.load_metadata(Path(path_str))


@st.cache_data(show_spinner=False)
def _cached_local_daily(
    cache_key: tuple[str, int, int], path_str: str, not_rec: tuple[str, ...]
) -> pd.DataFrame:
    return ss.load_local_daily(Path(path_str), frozenset(not_rec))


@st.cache_data(show_spinner=False)
def _cached_local_filled(
    cache_key: tuple[str, int, int], path_str: str, not_rec: tuple[str, ...]
) -> pd.DataFrame:
    return ss.load_local_daily_filled(Path(path_str), frozenset(not_rec))


@st.cache_data(show_spinner=False)
def _cached_local_modelled(
    cache_key: tuple[str, int, int], path_str: str, not_rec: tuple[str, ...]
) -> pd.DataFrame:
    return ss.load_local_daily_modelled(Path(path_str), frozenset(not_rec))


@st.cache_data(show_spinner=False)
def _cached_local_homogenised(cache_key: tuple[str, int, int], path_str: str) -> pd.DataFrame:
    return ss.load_local_daily_homogenised(Path(path_str))


@st.cache_data(show_spinner=False)
def _cached_homog_params(
    cache_key: tuple[str, int, int], path_str: str
) -> dict[str, Any] | None:
    return ss.load_homogenisation_params(Path(path_str))


@st.cache_data(show_spinner=False)
def _cached_local_monthly(cache_key: tuple[str, int, int], path_str: str) -> pd.DataFrame:
    return ss.load_local_monthly(Path(path_str))


@st.cache_data(show_spinner=False)
def _cached_original_entered(
    cache_key: tuple[str, int, int], path_str: str
) -> dict[str, dict[str, str]]:
    return ss.load_original_entered(Path(path_str))


@st.cache_data(show_spinner=False)
def _cached_open_meteo(cache_key: tuple[str, int, int], path_str: str) -> pd.DataFrame:
    return _clip_open_meteo(ss.load_open_meteo(Path(path_str), start_date=ss.UI_START_DATE))


@st.cache_data(show_spinner=False)
def _cached_notes(cache_key: tuple[str, int, int], path_str: str) -> list[dict[str, str]]:
    return ss.load_optional_notes(Path(path_str))


@st.cache_data(show_spinner=False)
def _cached_derived_frames(
    cache_keys: tuple[Any, ...],
    use_modelled_gaps: bool,
    _daily: pd.DataFrame,
    _filled: pd.DataFrame | None,
    _modelled: pd.DataFrame | None,
    _homogenised: pd.DataFrame | None,
    _monthly: pd.DataFrame,
    _om: pd.DataFrame,
    _homog_params: dict[str, Any] | None,
) -> dict[str, pd.DataFrame | None]:
    """Cache merged and homogenised overlay DataFrames keyed by source file metadata."""
    del cache_keys
    merged = ss.build_merged_daily(
        _daily,
        _filled,
        _om,
        modelled_df=_modelled,
        use_modelled_gaps=use_modelled_gaps,
    )
    homog_merged: pd.DataFrame | None = None
    homog_observed: pd.DataFrame | None = None
    homog_monthly: pd.DataFrame | None = None
    if _homogenised is not None and not _homogenised.empty:
        homog_merged = ss.build_homogenised_daily_overlay(
            merged,
            _homogenised,
            om_df=_om,
            homog_params=_homog_params,
            use_modelled_gaps=use_modelled_gaps,
        )
        homog_observed = ss.build_homogenised_daily_overlay(
            _daily,
            _homogenised,
            use_modelled_gaps=False,
        )
        homog_monthly = ss.build_homogenised_monthly(homog_observed, _monthly)
    return {
        "merged": merged,
        "homog_merged": homog_merged,
        "homog_observed": homog_observed,
        "homog_monthly": homog_monthly,
    }


def load_all_datasets(paths: ss.DataPaths) -> dict[str, Any]:
    meta_key = ss.file_cache_key(paths.local_metadata)
    daily_key = ss.file_cache_key(paths.local_daily)
    filled_key = ss.file_cache_key(paths.local_daily_filled)
    modelled_key = ss.file_cache_key(paths.local_daily_modelled)
    homog_key = ss.file_cache_key(paths.local_daily_homogenised)
    params_key = ss.file_cache_key(paths.pipeline_config)
    monthly_key = ss.file_cache_key(paths.local_monthly)
    orig_key = ss.file_cache_key(paths.local_original_entered)
    om_key = ss.file_cache_key(paths.open_meteo)

    metadata = _cached_metadata(meta_key, str(paths.local_metadata))
    not_rec = tuple(sorted(ss.precip_not_recorded_from_metadata(metadata)))
    daily = _cached_local_daily(daily_key, str(paths.local_daily), not_rec)
    filled = (
        _cached_local_filled(filled_key, str(paths.local_daily_filled), not_rec)
        if paths.local_daily_filled.is_file()
        else None
    )
    modelled = (
        _cached_local_modelled(modelled_key, str(paths.local_daily_modelled), not_rec)
        if paths.local_daily_modelled.is_file()
        else None
    )
    homogenised = (
        _cached_local_homogenised(homog_key, str(paths.local_daily_homogenised))
        if paths.local_daily_homogenised.is_file()
        else None
    )
    homog_params = (
        _cached_homog_params(params_key, str(paths.pipeline_config))
        if paths.pipeline_config.is_file()
        else None
    )
    monthly = (
        _cached_local_monthly(monthly_key, str(paths.local_monthly))
        if paths.local_monthly.is_file()
        else _empty_local_monthly_df()
    )
    orig = _cached_original_entered(orig_key, str(paths.local_original_entered))
    om = (
        _cached_open_meteo(om_key, str(paths.open_meteo))
        if paths.open_meteo.is_file()
        else _empty_open_meteo_df()
    )
    station_notes = _cached_notes(
        ss.file_cache_key(paths.station_history), str(paths.station_history)
    )
    uk_notes = _cached_notes(ss.file_cache_key(paths.uk_milestones), str(paths.uk_milestones))
    return {
        "metadata": metadata,
        "daily": daily,
        "filled": filled,
        "modelled": modelled,
        "homogenised": homogenised,
        "homog_params": homog_params,
        "monthly": monthly,
        "orig": orig,
        "om": om,
        "om_full": om,
        "notes": station_notes + uk_notes,
        "station_notes": station_notes,
        "uk_notes": uk_notes,
        "_cache_keys": (
            meta_key,
            daily_key,
            filled_key,
            modelled_key,
            homog_key,
            params_key,
            monthly_key,
            om_key,
            not_rec,
        ),
    }


# ---------------------------------------------------------------------------
# Navigation state & query-param sync
# ---------------------------------------------------------------------------


def _sync_query_params() -> None:
    view = st.session_state.get("active_view", "Overview")
    try:
        qp = st.query_params
        if view == "Day":
            qp["view"] = "day"
            qp["date"] = st.session_state["selected_date"].isoformat()
            for k in ("ym", "year"):
                if k in qp:
                    del qp[k]
        elif view == "Month":
            qp["view"] = "month"
            qp["ym"] = (
                f"{st.session_state['selected_year']}-{st.session_state['selected_month']:02d}"
            )
            for k in ("date", "year"):
                if k in qp:
                    del qp[k]
        elif view == "Year":
            qp["view"] = "year"
            qp["year"] = str(st.session_state["selected_year"])
            for k in ("date", "ym"):
                if k in qp:
                    del qp[k]
        else:
            qp["view"] = view.lower()
            for k in ("date", "ym", "year"):
                if k in qp:
                    del qp[k]
    except Exception:
        pass


def _on_nav_change(widget_key: str) -> None:
    picked = st.session_state.get(widget_key)
    if picked in NAV_VIEWS:
        st.session_state["active_view"] = picked
        _sync_query_params()


def _on_year_widget_change(widget_key: str, *, sync_qp: bool = False) -> None:
    picked = st.session_state.get(widget_key)
    if picked is not None:
        st.session_state["selected_year"] = int(picked)
        if sync_qp:
            _sync_query_params()


def _on_month_year_change() -> None:
    picked = st.session_state.get("mo_y")
    if picked is not None:
        st.session_state["selected_year"] = int(picked)
        _sync_query_params()


def _on_month_num_change() -> None:
    picked = st.session_state.get("mo_m")
    if picked is not None:
        st.session_state["selected_month"] = int(picked)
        _sync_query_params()


def _on_day_mode_change() -> None:
    picked = st.session_state.get("day_mode_radio")
    if picked in {"Specific day", "On this day"}:
        st.session_state["day_mode"] = picked


def _on_otd_month_change() -> None:
    picked = st.session_state.get("otd_m")
    if picked is not None:
        st.session_state["otd_month"] = int(picked)


_OTD_LEAP_YEAR = 2000


def _step_otd_day(month: int, day: int, delta_days: int) -> tuple[int, int]:
    """Step a month/day pair across a 366-day leap year, wrapping at year boundaries."""
    max_day = 29 if month == 2 else (30 if month in {4, 6, 9, 11} else 31)
    safe_day = min(max(1, int(day)), max_day)
    anchor = date(_OTD_LEAP_YEAR, int(month), safe_day)
    start_of_year = date(_OTD_LEAP_YEAR, 1, 1)
    day_index = (anchor - start_of_year).days
    stepped = start_of_year + timedelta(days=(day_index + delta_days) % 366)
    return stepped.month, stepped.day


def _on_otd_day_change() -> None:
    picked = st.session_state.get("otd_d")
    if picked is not None:
        st.session_state["otd_day"] = int(picked)


def _on_day_picker_change() -> None:
    picked = st.session_state.get("d_picker")
    if isinstance(picked, date):
        st.session_state["selected_date"] = picked
        st.session_state["selected_year"] = picked.year
        st.session_state["selected_month"] = picked.month
        _sync_query_params()


def go_to_day(target: date, *, mode: str = "Specific day") -> None:
    st.session_state["selected_date"] = target
    st.session_state["selected_year"] = target.year
    st.session_state["selected_month"] = target.month
    st.session_state["otd_month"] = target.month
    st.session_state["otd_day"] = target.day
    st.session_state["day_mode"] = mode
    st.session_state["active_view"] = "Day"
    _sync_query_params()
    st.rerun()


def go_to_month(year: int, month: int) -> None:
    st.session_state["selected_year"] = year
    st.session_state["selected_month"] = month
    st.session_state["active_view"] = "Month"
    _sync_query_params()
    st.rerun()


def go_to_year(year: int) -> None:
    st.session_state["selected_year"] = year
    st.session_state["active_view"] = "Year"
    _sync_query_params()
    st.rerun()


def _init_state(min_date: date, max_date: date) -> None:
    if "active_view" not in st.session_state:
        st.session_state["active_view"] = "Overview"
        st.session_state["selected_date"] = max_date
        st.session_state["selected_year"] = max_date.year
        st.session_state["selected_month"] = max_date.month
        st.session_state["otd_month"] = max_date.month
        st.session_state["otd_day"] = max_date.day
        st.session_state["day_mode"] = "Specific day"
        try:
            qp = st.query_params
            v = str(qp.get("view", "")).strip().lower()
            view_map = {n.lower(): n for n in NAV_VIEWS}
            if v in view_map:
                st.session_state["active_view"] = view_map[v]
            if "date" in qp:
                d = date.fromisoformat(str(qp["date"])[:10])
                if min_date <= d <= max_date:
                    st.session_state["selected_date"] = d
                    st.session_state["selected_year"] = d.year
                    st.session_state["selected_month"] = d.month
                    st.session_state["otd_month"] = d.month
                    st.session_state["otd_day"] = d.day
            elif "ym" in qp:
                ym = str(qp["ym"])
                y, m = int(ym[:4]), int(ym[5:7])
                if min_date.year <= y <= max_date.year and 1 <= m <= 12:
                    st.session_state["selected_year"] = y
                    st.session_state["selected_month"] = m
            elif "year" in qp:
                y = int(str(qp["year"]))
                if min_date.year <= y <= max_date.year:
                    st.session_state["selected_year"] = y
        except Exception:
            pass


# ---------------------------------------------------------------------------
# View renderers
# ---------------------------------------------------------------------------


def _render_daily_calendar_section(
    merged: pd.DataFrame,
    sel_year: int,
    imperial: bool,
    *,
    homog_merged: pd.DataFrame | None = None,
    has_homog_data: bool = False,
) -> None:
    """Render all four single-year Mon–Sun daily calendar heatmaps for local records."""
    st.markdown(f"### Daily calendar — {sel_year}")
    fixed_scale = st.checkbox("Fixed archive scale", value=False, key="yr_hm_fixed")
    show_cal_toggle = _df_overlaps_homog_window(merged[merged["year"] == sel_year])
    can_cal_homog = has_homog_data and homog_merged is not None

    for hm_metric in ("precip_mm", "temp_max_c", "temp_min_c", "temp_midrange_c"):
        cal_df = merged
        cal_suffix = ""
        adj_cal = False
        cal_toggle_shown = (
            hm_metric in {"temp_min_c", "temp_midrange_c"}
            and can_cal_homog
            and show_cal_toggle
        )
        cal_title_slot = st.container() if cal_toggle_shown else None
        if cal_toggle_shown:
            adj_cal = _render_chart_homog_control(
                f"homog_yr_cal_{hm_metric}",
                default=False,
                has_homog_data=can_cal_homog,
                show_toggle=show_cal_toggle,
            )
            if adj_cal and homog_merged is not None:
                cal_df = homog_merged
            cal_suffix = _homog_title_suffix(adj_cal)
        fig = build_calendar_heatmap(
            cal_df,
            sel_year,
            hm_metric,
            source="garden",
            imperial=imperial,
            fixed_scale=fixed_scale,
            selected_date=st.session_state.get("selected_date"),
            title_suffix=cal_suffix,
        )
        _show_homog_headed_chart(
            cal_title_slot,
            fig,
            key=f"yr_cal_garden_{hm_metric}_{sel_year}",
            toggle_shown=cal_toggle_shown,
        )
        if adj_cal:
            st.caption(_homog_chart_note(imperial, kind="temps"))

    st.caption(
        "Grey cells indicate missing or unrecorded days. "
        "Local records daily average is the midrange of max and min temperatures."
    )


def _render_overview(
    merged: pd.DataFrame,
    monthly: pd.DataFrame,
    min_date: date,
    max_date: date,
    imperial: bool,
    use_modelled_gaps: bool,
    homog_merged: pd.DataFrame | None = None,
    has_homog_data: bool = False,
) -> None:
    t_ext_max = merged[
        rc.temp_extreme_valid_mask(merged, use_modelled_gaps=use_modelled_gaps, metric="temp_max_c")
    ]
    t_ext_min = merged[
        rc.temp_extreme_valid_mask(merged, use_modelled_gaps=use_modelled_gaps, metric="temp_min_c")
    ]
    p_valid = merged[rc.rain_record_valid_mask(merged, use_modelled_gaps=use_modelled_gaps)]
    ann_local = _enrich_local_annual_summary(
        rc.compute_annual_summary(merged, monthly, use_modelled_gaps=use_modelled_gaps),
        merged,
        use_gap_fill=False,
        use_modelled_gaps=use_modelled_gaps,
    )
    complete_rain_yrs = ann_local[ann_local["passes_rain_year"].astype(bool)]["precip_mm"].dropna()
    avg_ann_rain = float(complete_rain_yrs.mean()) if not complete_rain_yrs.empty else None
    logged_days = _count_logged_days(merged)

    warm_row = (
        t_ext_max.dropna(subset=["temp_max_c"]).sort_values("temp_max_c", ascending=False).head(1)
    )
    cold_row = (
        t_ext_min.dropna(subset=["temp_min_c"]).sort_values("temp_min_c", ascending=True).head(1)
    )
    wet_row = p_valid.dropna(subset=["precip_mm"]).sort_values("precip_mm", ascending=False).head(1)
    wet_sub = rc.format_uk_date_short(wet_row.iloc[0]["date"]) if not wet_row.empty else ""
    if (
        not wet_row.empty
        and use_modelled_gaps
        and bool(wet_row.iloc[0].get("is_precip_modelled", False))
    ):
        wet_sub = f"{wet_sub} · Modelled away span"

    tiles = [
        {
            "label": "Records logged",
            "value": f"{rc.format_count(logged_days)} logged",
            "subtext": f"Jul 1981 to {rc.format_uk_date_short(max_date)} "
            f"({rc.format_count(len(merged))} days)",
        },
        {
            "label": "Warmest day ever",
            "value": rc.format_temp(float(warm_row.iloc[0]["temp_max_c"]), imperial)
            if not warm_row.empty
            else "—",
            "subtext": rc.format_uk_date_short(warm_row.iloc[0]["date"])
            if not warm_row.empty
            else "",
        },
        {
            "label": "Coldest night ever",
            "value": rc.format_temp(float(cold_row.iloc[0]["temp_min_c"]), imperial)
            if not cold_row.empty
            else "—",
            "subtext": rc.format_uk_date_short(cold_row.iloc[0]["date"])
            if not cold_row.empty
            else "",
        },
        {
            "label": "Wettest day ever",
            "value": rc.format_rain(float(wet_row.iloc[0]["precip_mm"]), imperial)
            if not wet_row.empty
            else "—",
            "subtext": wet_sub,
        },
        {
            "label": f"{len(complete_rain_yrs)}-year archive mean rainfall",
            "value": rc.format_rain(avg_ann_rain, imperial, decimals=2 if imperial else 0),
            "subtext": "Complete calendar years",
        },
    ]
    render_metric_grid(tiles, columns=3)

    if st.button("On this day", key="ov_otd", **_stretch_kwargs(st.button)):
        cand = _resolve_on_this_day_target(date.today(), min_date, max_date)
        go_to_day(cand, mode="On this day")

    st.markdown("## Complete-year records")
    cy_tiles = _compute_complete_year_records(ann_local, source="garden", imperial=imperial)
    render_metric_grid(cy_tiles, columns=3)
    st.caption(
        "Note: Night-time minimum temperatures shifted by about −2.0 °C between 2004 and "
        "2005 (likely linked to a screen change), which is why pre-2005 years such as 1984 "
        "can rank warmer than recent years."
    )

    st.markdown("## Long-term trends")
    can_homog = has_homog_data and homog_merged is not None
    ann_homog_cache: pd.DataFrame | None = None

    def _get_ann_homog() -> pd.DataFrame:
        nonlocal ann_homog_cache
        if ann_homog_cache is None:
            ann_homog_cache = (
                rc.compute_annual_summary(
                    homog_merged, monthly, use_modelled_gaps=use_modelled_gaps
                )
                if homog_merged is not None
                else ann_local
            )
        return ann_homog_cache

    anom_title_slot = st.container() if can_homog else None
    adj_anom = _render_chart_homog_control(
        "homog_ov_anom", default=True, has_homog_data=can_homog
    )
    anom_fig = build_annual_temp_anomaly_chart(
        _get_ann_homog() if adj_anom else ann_local,
        value_col="temp_midrange_c",
        source="garden",
        imperial=imperial,
        show_primary=True,
        show_shift_marker=(not adj_anom),
        title_suffix=_homog_title_suffix(adj_anom),
    )
    _show_homog_headed_chart(
        anom_title_slot, anom_fig, key="ov_tr_anom_garden", toggle_shown=can_homog
    )
    if adj_anom:
        st.caption(_homog_chart_note(imperial, kind="temps"))
    else:
        st.caption(
            "Note on 2004–2005: night-time minimum temperatures shifted by around −2.0 °C and "
            "trace-day counts rose between 2004 and 2005 (likely linked to a screen or "
            "gauge change)."
        )

    show_plotly_chart(
        build_annual_rainfall_trend_chart(
            ann_local,
            source="garden",
            imperial=imperial,
        ),
        key="ov_tr_rain_garden",
    )
    incomplete_rain_years = [
        int(y)
        for y in ann_local.loc[~ann_local["passes_rain_year"].astype(bool), "year"].tolist()
    ]
    if incomplete_rain_years:
        yr_labels = [str(y) for y in incomplete_rain_years]
        st.caption(
            "Annual totals omit incomplete years: "
            + ", ".join(yr_labels)
            + ". Compare the 1991–2020 baseline line above with the full-archive mean card."
        )

    show_plotly_chart(
        build_annual_metric_trend_chart(ann_local, "temp_max_c", imperial=imperial),
        key="ov_tr_warmest_garden",
    )

    cold_title_slot = st.container() if can_homog else None
    adj_coldest = _render_chart_homog_control(
        "homog_ov_coldest", default=True, has_homog_data=can_homog
    )
    cold_fig = build_annual_metric_trend_chart(
        _get_ann_homog() if adj_coldest else ann_local,
        "temp_min_c",
        imperial=imperial,
        show_shift_marker=(not adj_coldest),
        title_suffix=_homog_title_suffix(adj_coldest),
    )
    _show_homog_headed_chart(
        cold_title_slot, cold_fig, key="ov_tr_coldest_garden", toggle_shown=can_homog
    )
    if adj_coldest:
        st.caption(_homog_chart_note(imperial, kind="temps"))

    st.caption(
        "More annual trends (frost days, wettest day, and wet days), record-breaking indices, "
        "and Open-Meteo comparisons are on the **Trends** tab."
    )

    st.markdown("### Top tens")
    level_choice = st.radio(
        "Level",
        ["Days", "Months", "Years"],
        horizontal=True,
        label_visibility="collapsed",
        key="rb_level",
    )
    level = level_choice.lower()
    cat_choice = st.radio(
        "Record type",
        ["Warmest", "Coldest", "Wettest"],
        horizontal=True,
        label_visibility="collapsed",
        key="rb_cat",
    )
    if cat_choice == "Warmest":
        metric_key = "temp_midrange_c" if level == "years" else "temp_max_c"
        asc, kind = False, "temp"
    elif cat_choice == "Coldest":
        metric_key = "temp_midrange_c" if level == "years" else "temp_min_c"
        asc, kind = True, "temp"
    else:
        metric_key, asc, kind = "precip_mm", False, "rain"

    if level == "years":
        st.caption(
            "Complete qualifying years only (partial years such as 1981 and 2026 excluded). "
            "Warmest and coldest rank annual mean daily midrange temperature."
        )
    elif level == "months":
        st.caption(
            "Respects completeness gates; holiday spans excluded from single-day temperature "
            "lists. Warmest and coldest rank monthly mean daily max and min (not overall "
            "monthly midrange)."
        )
    else:
        st.caption(
            "Single-day extremes. When 'Model gaps' is on, placed away-span temperatures and "
            "redistributed rainfall totals are included and marked 'Modelled away span'."
        )

    recs = rc.compute_top_records(
        merged,
        monthly,
        level=level,  # type: ignore[arg-type]
        metric=metric_key,
        ascending=asc,
        top_n=10,
        use_modelled_gaps=use_modelled_gaps,
    )
    with _rank_list_container():
        for idx, rec in enumerate(recs, start=1):
            val_txt = (
                rc.format_temp(rec["value"], imperial)
                if kind == "temp"
                else rc.format_rain(
                    rec["value"],
                    imperial,
                    decimals=2 if imperial else (0 if level == "years" else 1),
                )
            )
            with _horizontal_nav_container(wrap=False):
                rec_sub = "Modelled away span" if rec.get("is_modelled") else ""
                st.markdown(
                    _render_rank_card_html(f"{rec['rank']}. {rec['label']}", val_txt, rec_sub),
                    unsafe_allow_html=True,
                    **_markdown_stretch_kwargs(),
                )
                if st.button(
                    "View",
                    key=f"rb_{level}_{cat_choice}_{idx}",
                    **_content_width_kwargs(st.button),
                ):
                    if level == "days":
                        go_to_day(rec["date"])
                    elif level == "months":
                        go_to_month(rec["year"], rec["month"])
                    else:
                        go_to_year(rec["year"])


def _render_year(
    merged: pd.DataFrame,
    monthly: pd.DataFrame,
    max_date: date,
    imperial: bool,
    use_modelled_gaps: bool,
    homog_merged: pd.DataFrame | None = None,
    has_homog_data: bool = False,
) -> None:
    years = sorted(int(y) for y in merged["year"].unique())
    sel_year = int(st.session_state.get("selected_year", max_date.year))
    if sel_year not in years:
        sel_year = years[-1]
    st.session_state["selected_year"] = sel_year
    st.session_state["yr_sel"] = sel_year
    y_idx = years.index(sel_year)

    with _horizontal_nav_container(wrap=False):
        if st.button(
            "◀ Prev",
            disabled=(y_idx == 0),
            key="yr_prev",
            **_content_width_kwargs(st.button),
        ):
            go_to_year(years[y_idx - 1])
        st.selectbox(
            "Year",
            years,
            label_visibility="collapsed",
            key="yr_sel",
            on_change=_on_year_widget_change,
            args=("yr_sel",),
            kwargs={"sync_qp": True},
        )
        if st.button(
            "Next ▶",
            disabled=(y_idx == len(years) - 1),
            key="yr_next",
            **_content_width_kwargs(st.button),
        ):
            go_to_year(years[y_idx + 1])

    ydf = merged[merged["year"] == sel_year].copy()
    part_base = rc.compute_partial_year_baseline(merged, sel_year, use_gap_fill=False)
    if part_base.get("is_partial"):
        rec_days = _count_logged_days(ydf)
        s_d = part_base["start_date"]
        e_d = part_base["end_date"]
        s_txt = (
            rc.format_day_month(s_d.month, s_d.day, short_month=True)
            if s_d.year == e_d.year
            else rc.format_uk_date_short(s_d)
        )
        e_txt = rc.format_uk_date_short(e_d)
        render_info_callout(
            f"{sel_year} is a partial year ({rec_days} recorded days across {s_txt} to {e_txt}). "
            "KPI deltas compare against the matching calendar window across 1991–2020."
        )

    yt = ydf[rc.single_day_valid_temp_mask(ydf, use_gap_fill=False)]
    extreme_mask = rc.annual_extreme_temp_mask(
        merged, use_gap_fill=False, use_modelled_gaps=use_modelled_gaps
    )
    yt_ext = ydf[extreme_mask.reindex(ydf.index, fill_value=False)]
    yp = ydf[~ydf["is_precip_not_recorded"].astype(bool)]

    def _collapse_repeat_ties(frame: pd.DataFrame, col: str) -> pd.DataFrame:
        return ec.collapse_repeat_ties(frame, col, use_modelled_gaps=use_modelled_gaps)

    mid_avg = float(yt["temp_midrange_c"].mean()) if yt["temp_midrange_c"].notna().any() else None
    t_max, t_max_sub, t_min, t_min_sub = _extract_extreme_dates(yt_ext, short_no_year=False)
    hi_min, hi_min_sub = _extract_extreme_with_ties(
        _collapse_repeat_ties(yt_ext, "temp_min_c"),
        "temp_min_c",
        ascending=False,
        short_no_year=False,
    )
    lo_max, lo_max_sub = _extract_extreme_with_ties(
        _collapse_repeat_ties(yt_ext, "temp_max_c"),
        "temp_max_c",
        ascending=True,
        short_no_year=False,
    )
    wet_max, wet_max_sub = _extract_wettest_day(
        ydf,
        use_gap_fill=False,
        use_modelled_gaps=use_modelled_gaps,
        short_no_year=False,
        period_label="year",
    )
    rain_sum = float(yp["precip_mm"].sum(min_count=1)) if yp["precip_mm"].notna().any() else None
    wet_days = (
        int((yp["precip_mm"].dropna() >= rc.WET_DAY_THRESHOLD_MM).sum())
        if yp["precip_mm"].notna().any()
        else None
    )
    frost_days = (
        int((yt["temp_min_c"].dropna() <= 0.0).sum()) if yt["temp_min_c"].notna().any() else None
    )

    mid_sub = (
        f"{rc.format_temp(mid_avg - part_base['temp_mid_mean_c'], imperial, signed=True)} "
        "vs baseline"
        if (mid_avg is not None and part_base.get("temp_mid_mean_c") is not None)
        else "Midrange of max and min"
    )
    rain_dec = 2 if imperial else 0
    if rain_sum is not None and part_base.get("precip_sum_mm") is not None:
        r_delta = rc.format_rain(
            rain_sum - part_base["precip_sum_mm"],
            imperial,
            signed=True,
            decimals=rain_dec,
        )
        rain_sub = f"{r_delta} vs baseline"
    else:
        rain_sub = "Rain gauge started Oct 1981" if sel_year == 1981 else ""

    year_ranks = rc.compute_year_ranks(
        sel_year, merged, monthly, use_gap_fill=False, use_modelled_gaps=use_modelled_gaps
    )
    year_rank_summary = _format_year_rank_summary(year_ranks)
    _render_top_record_banner(year_rank_summary["top3_notes"], heading="Top 3 year")

    render_metric_grid(
        [
            {
                "label": "Daily average (midrange)",
                "value": rc.format_temp(mid_avg, imperial, decimals=2),
                "subtext": mid_sub,
            },
            {
                "label": "Warmest day",
                "value": rc.format_temp(t_max, imperial),
                "subtext": t_max_sub,
            },
            {
                "label": "Coldest night",
                "value": rc.format_temp(t_min, imperial),
                "subtext": t_min_sub,
            },
            {
                "label": "Highest minimum",
                "value": rc.format_temp(hi_min, imperial),
                "subtext": hi_min_sub,
            },
            {
                "label": "Lowest maximum",
                "value": rc.format_temp(lo_max, imperial),
                "subtext": lo_max_sub,
            },
            {
                "label": "Frost days (min ≤ 0 °C)",
                "value": f"{frost_days} days" if frost_days is not None else "—",
                "subtext": "Single-day readings",
            },
            {
                "label": "Total rainfall",
                "value": rc.format_rain(rain_sum, imperial, decimals=2 if imperial else 0),
                "subtext": rain_sub,
            },
            {
                "label": "Wettest day",
                "value": rc.format_rain(wet_max, imperial),
                "subtext": wet_max_sub,
            },
            {
                "label": "Wet days (≥ 1.0 mm)",
                "value": f"{wet_days} days" if wet_days is not None else "—",
                "subtext": "Excluding trace",
            },
        ],
        columns=3,
    )
    _render_rank_lines(year_rank_summary["lines_html"], note=year_rank_summary["note"])

    base_raw = merged[
        (merged["year"] >= rc.BASELINE_START_YEAR) & (merged["year"] <= rc.BASELINE_END_YEAR)
    ].copy()
    base_raw = base_raw[rc.single_day_valid_temp_mask(base_raw, use_gap_fill=False)]
    yr_overlaps = _df_overlaps_homog_window(ydf)
    yr_toggle_shown = has_homog_data and homog_merged is not None and yr_overlaps
    yr_title_slot = st.container() if yr_toggle_shown else None
    adj_yr_temp = _render_chart_homog_control(
        "homog_yr_temp",
        default=False,
        has_homog_data=(has_homog_data and homog_merged is not None),
        show_toggle=yr_overlaps,
    )
    yr_temp_src = homog_merged if (adj_yr_temp and homog_merged is not None) else merged
    ydf_chart = yr_temp_src[yr_temp_src["year"] == sel_year].copy() if adj_yr_temp else ydf
    base = (
        yr_temp_src[
            (yr_temp_src["year"] >= rc.BASELINE_START_YEAR)
            & (yr_temp_src["year"] <= rc.BASELINE_END_YEAR)
        ].copy()
        if adj_yr_temp
        else base_raw
    )
    if adj_yr_temp:
        base = base[rc.single_day_valid_temp_mask(base, use_gap_fill=False)]
    norm_df = None
    if not base.empty:
        base["doy"] = base["date"].dt.day_of_year
        g = base.groupby("doy")[["temp_max_c", "temp_min_c"]].mean().reset_index()
        g["date"] = [date(sel_year, 1, 1) + timedelta(days=int(d) - 1) for d in g["doy"]]
        norm_df = g[g["date"].apply(lambda x: x.year == sel_year)]

    t_fig = build_year_temp_ribbon(
        ydf_chart,
        sel_year,
        imperial=imperial,
        normal_df=norm_df,
        title_suffix=_homog_title_suffix(adj_yr_temp),
    )
    _show_homog_headed_chart(
        yr_title_slot, t_fig, key=f"yr_temp_{sel_year}", toggle_shown=yr_toggle_shown
    )
    if adj_yr_temp:
        st.caption(_homog_chart_note(imperial, kind="temps"))

    r_fig = build_cumulative_rain_chart(
        ydf, merged, sel_year, imperial=imperial, show_open_meteo=True
    )
    show_plotly_chart(r_fig, key=f"yr_rain_{sel_year}")
    if "om_precip_mm" in merged.columns and merged["om_precip_mm"].notna().any():
        st.caption(f"Dashed line: {OPEN_METEO_ATTRIBUTION_MD}.")

    _render_daily_calendar_section(
        merged,
        sel_year,
        imperial,
        homog_merged=homog_merged,
        has_homog_data=has_homog_data,
    )

    st.markdown(f"### Monthly breakdown — {sel_year}")
    cols = st.columns(3)
    for m in range(1, 13):
        mrow = monthly[(monthly["year"] == sel_year) & (monthly["month"] == m)]
        with cols[(m - 1) % 3]:
            if mrow.empty:
                label = f"{rc.MONTH_NAMES_SHORT[m - 1]} — Missing"
            else:
                r = mrow.iloc[0]
                t_val = r["temp_midrange_mean_c"] if bool(r["passes_temp_gate"]) else np.nan
                p_val = r["precip_sum_mm"] if bool(r["passes_precip_gate"]) else np.nan
                t_txt = rc.format_temp(float(t_val), imperial) if pd.notna(t_val) else "n/a"
                p_txt = (
                    rc.format_rain(float(p_val), imperial, decimals=2 if imperial else 0)
                    if pd.notna(p_val)
                    else "n/a"
                )
                label = f"{rc.MONTH_NAMES_SHORT[m - 1]} · {t_txt} · {p_txt}"
            if st.button(label, key=f"yr_m_{sel_year}_{m}", **_stretch_kwargs(st.button)):
                go_to_month(sel_year, m)


def _render_month(
    merged: pd.DataFrame,
    monthly: pd.DataFrame,
    max_date: date,
    imperial: bool,
    use_modelled_gaps: bool,
    homog_merged: pd.DataFrame | None = None,
    has_homog_data: bool = False,
) -> None:
    years = sorted(int(y) for y in merged["year"].unique())
    sel_year = int(st.session_state.get("selected_year", max_date.year))
    if sel_year not in years:
        sel_year = years[-1]
    sel_month = int(st.session_state.get("selected_month", max_date.month))
    if not (1 <= sel_month <= 12):
        sel_month = max_date.month
    st.session_state["selected_year"] = sel_year
    st.session_state["selected_month"] = sel_month
    st.session_state["mo_y"] = sel_year
    st.session_state["mo_m"] = sel_month
    ym_str = f"{sel_year}-{sel_month:02d}"

    prev_y, prev_m = (sel_year - 1, 12) if sel_month == 1 else (sel_year, sel_month - 1)
    next_y, next_m = (sel_year + 1, 1) if sel_month == 12 else (sel_year, sel_month + 1)
    can_prev = (prev_y, prev_m) >= (1981, 7)
    can_next = (next_y, next_m) <= (max_date.year, max_date.month)

    with _horizontal_nav_container(wrap=False):
        if st.button(
            "◀",
            disabled=not can_prev,
            key="mo_prev",
            help="Previous month",
            **_content_width_kwargs(st.button),
        ):
            go_to_month(prev_y, prev_m)
        st.selectbox(
            "Month",
            list(range(1, 13)),
            format_func=lambda m: rc.MONTH_NAMES_SHORT[m - 1],
            label_visibility="collapsed",
            key="mo_m",
            on_change=_on_month_num_change,
        )
        st.selectbox(
            "Year",
            years,
            label_visibility="collapsed",
            key="mo_y",
            on_change=_on_month_year_change,
        )
        if st.button(
            "▶",
            disabled=not can_next,
            key="mo_next",
            help="Next month",
            **_content_width_kwargs(st.button),
        ):
            go_to_month(next_y, next_m)
        if st.button(
            f"↑ {sel_year}",
            key="mo_up",
            help=f"Up to {sel_year}",
            **_content_width_kwargs(st.button),
        ):
            go_to_year(sel_year)

    st.markdown(f"### {rc.MONTH_NAMES_LONG[sel_month - 1]} {sel_year}")
    mdf = merged[(merged["year"] == sel_year) & (merged["month"] == sel_month)].sort_values("date")
    mrow_df = monthly[monthly["year_month"] == ym_str]
    mrow = mrow_df.iloc[0] if not mrow_df.empty else None

    if ym_str in {"1981-07", "1981-08", "1981-09"}:
        render_note_callout(
            "Rain gauge not yet recording",
            "The copper rain gauge began recording in October 1981; "
            "rainfall totals are withheld for this month.",
        )
    elif mrow is not None and not bool(mrow["passes_temp_gate"]):
        render_note_callout(
            "Incomplete temperature month",
            "Too many missing or away-span days for a reliable monthly temperature average. "
            "Placed away-span peaks remain visible in the daily chart below when 'Model gaps' "
            "is on.",
        )

    baselines = rc.compute_monthly_baselines(monthly, merged, use_gap_fill=False)
    bm = baselines[sel_month]

    mt = mdf[rc.single_day_valid_temp_mask(mdf, use_gap_fill=False)]
    mt_max_ext = mdf[
        rc.temp_extreme_valid_mask(mdf, use_modelled_gaps=use_modelled_gaps, metric="temp_max_c")
    ]
    mt_min_ext = mdf[
        rc.temp_extreme_valid_mask(mdf, use_modelled_gaps=use_modelled_gaps, metric="temp_min_c")
    ]
    mp = mdf[~mdf["is_precip_not_recorded"].astype(bool)]
    is_not_rec_month = ym_str in {"1981-07", "1981-08", "1981-09"}
    temp_ok = mrow is not None and bool(mrow["passes_temp_gate"])
    rain_ok = (not is_not_rec_month) and (mrow is not None and bool(mrow["passes_precip_gate"]))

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
    t_hi, t_hi_sub, _, _ = _extract_extreme_dates(mt_max_ext, short_no_year=True)
    _, _, t_lo, t_lo_sub = _extract_extreme_dates(mt_min_ext, short_no_year=True)
    hi_min, hi_min_sub = _extract_extreme_with_ties(
        mt_min_ext, "temp_min_c", ascending=False, short_no_year=True
    )
    lo_max, lo_max_sub = _extract_extreme_with_ties(
        mt_max_ext, "temp_max_c", ascending=True, short_no_year=True
    )
    wet_max, wet_max_sub = _extract_wettest_day(
        mdf,
        use_gap_fill=False,
        use_modelled_gaps=use_modelled_gaps,
        short_no_year=True,
        period_label="month",
        is_not_recorded=is_not_rec_month,
    )
    rain_buckets = _compute_month_rain_buckets(mp) if rain_ok else None
    frost_d = (
        int((mt["temp_min_c"].dropna() <= 0.0).sum())
        if (temp_ok and mt["temp_min_c"].notna().any())
        else None
    )

    rain_na_sub = "Not recorded" if is_not_rec_month else "Incomplete month"
    delta_t_sub = bm["low_year_count_note"] if temp_ok else "Incomplete month"
    if avg_mid is not None and bm["temp_mid_mean_c"] is not None:
        d_txt = (
            f"{rc.format_temp(avg_mid - bm['temp_mid_mean_c'], imperial, signed=True)} vs 1991–2020"
        )
        delta_t_sub = (
            f"{d_txt} ({bm['temp_valid_years']} yrs)" if bm["low_year_count_note"] else d_txt
        )

    delta_p_sub = "" if rain_ok else rain_na_sub
    if rain_sum is not None and bm["precip_mean_mm"] is not None:
        delta_p_sub = (
            f"{rc.format_rain(rain_sum - bm['precip_mean_mm'], imperial, signed=True)} vs 1991–2020"
        )

    bucket_sub = (
        "days (wet ≥ 0.04 in; light < 0.04 in)"
        if (rain_ok and imperial)
        else ("days (wet ≥ 1.0 mm; light 0.1–0.9 mm)" if rain_ok else rain_na_sub)
    )
    month_ranks = rc.compute_month_ranks_full(sel_year, sel_month, monthly)
    month_rank_summary = _format_month_rank_summary(month_ranks)
    _render_top_record_banner(month_rank_summary["all_time_notes"], heading="All-time top 10")

    render_metric_grid(
        [
            {
                "label": "Daily average (midrange)",
                "value": rc.format_temp(avg_mid, imperial) if temp_ok else "—",
                "subtext": delta_t_sub,
            },
            {"label": "Warmest day", "value": rc.format_temp(t_hi, imperial), "subtext": t_hi_sub},
            {
                "label": "Coldest night",
                "value": rc.format_temp(t_lo, imperial),
                "subtext": t_lo_sub,
            },
            {
                "label": "Highest minimum",
                "value": rc.format_temp(hi_min, imperial),
                "subtext": hi_min_sub,
            },
            {
                "label": "Lowest maximum",
                "value": rc.format_temp(lo_max, imperial),
                "subtext": lo_max_sub,
            },
            {
                "label": "Frost days (min ≤ 0 °C)",
                "value": f"{frost_d} days" if frost_d is not None else "—",
                "subtext": "" if temp_ok else "Incomplete month",
            },
            {
                "label": "Total rainfall",
                "value": rc.format_rain(rain_sum, imperial) if rain_ok else "—",
                "subtext": delta_p_sub,
            },
            {
                "label": "Wettest day",
                "value": rc.format_rain(wet_max, imperial),
                "subtext": wet_max_sub,
            },
            {
                "label": "Wet / light / trace / dry",
                "value": (
                    f"{rain_buckets['wet']} / {rain_buckets['light']} / "
                    f"{rain_buckets['trace']} / {rain_buckets['dry']}"
                )
                if rain_buckets is not None
                else "—",
                "subtext": bucket_sub,
            },
        ],
        columns=3,
    )

    _render_rank_lines(month_rank_summary["lines_html"], note=month_rank_summary["note"])

    om_ctx = _format_month_om_context(mdf)
    if om_ctx:
        st.caption(f"{om_ctx} · {OPEN_METEO_ATTRIBUTION_MD}")

    if not mdf.empty:
        t_unit = rc.temp_unit_label(imperial)
        r_unit = rc.rain_unit_label(imperial)
        show_mo_toggle = _df_overlaps_homog_window(mdf)
        mo_toggle_shown = has_homog_data and homog_merged is not None and show_mo_toggle
        mo_title_slot = st.container() if mo_toggle_shown else None
        adj_mo_temp = _render_chart_homog_control(
            "homog_mo_temp",
            default=False,
            has_homog_data=(has_homog_data and homog_merged is not None),
            show_toggle=show_mo_toggle,
        )
        mdf_chart = (
            homog_merged[(homog_merged["year"] == sel_year) & (homog_merged["month"] == sel_month)]
            .sort_values("date")
            if (adj_mo_temp and homog_merged is not None)
            else mdf
        )
        tf = go.Figure()
        hi_hover = [
            (
                f"%{{x|%-d %b}}: %{{y:.1f}} {t_unit} (modelled away span)"
                if bool(m)
                else f"%{{x|%-d %b}}: %{{y:.1f}} {t_unit}"
            )
            for m in (
                mdf_chart["is_tmax_modelled"].astype(bool)
                if "is_tmax_modelled" in mdf_chart.columns
                else [False] * len(mdf_chart)
            )
        ]
        lo_hover = [
            (
                f"%{{x|%-d %b}}: %{{y:.1f}} {t_unit} (modelled away span)"
                if bool(m)
                else f"%{{x|%-d %b}}: %{{y:.1f}} {t_unit}"
            )
            for m in (
                mdf_chart["is_tmin_modelled"].astype(bool)
                if "is_tmin_modelled" in mdf_chart.columns
                else [False] * len(mdf_chart)
            )
        ]
        tf.add_trace(
            go.Scatter(
                x=mdf_chart["date"],
                y=_convert_series(mdf_chart["temp_max_c"], "temp", imperial),
                mode="lines+markers",
                name=f"Max ({t_unit})",
                line={"color": "#dc2626"},
                customdata=mdf_chart["date"].dt.strftime("%Y-%m-%d"),
                hovertemplate=hi_hover,
            )
        )
        tf.add_trace(
            go.Scatter(
                x=mdf_chart["date"],
                y=_convert_series(mdf_chart["temp_min_c"], "temp", imperial),
                mode="lines+markers",
                name=f"Min ({t_unit})",
                line={"color": "#2563eb"},
                customdata=mdf_chart["date"].dt.strftime("%Y-%m-%d"),
                hovertemplate=lo_hover,
            )
        )
        m_away_spans = rc.find_away_spans(mdf_chart)
        for span in m_away_spans:
            tf.add_vrect(
                x0=pd.Timestamp(span.start_date) - pd.Timedelta(hours=12),
                x1=pd.Timestamp(span.end_date) + pd.Timedelta(hours=12),
                fillcolor="rgba(148, 163, 184, 0.22)",
                line_width=0,
            )
        if m_away_spans:
            tf.add_trace(
                go.Scatter(
                    x=[None],
                    y=[None],
                    mode="markers",
                    marker={"symbol": "square", "size": 10, "color": "rgba(148, 163, 184, 0.45)"},
                    name="Away / missing",
                    showlegend=True,
                )
            )
        tf.update_layout(
            title={"text": f"Daily temperatures ({t_unit}){_homog_title_suffix(adj_mo_temp)}"},
            height=265,
            margin={"l": 8, "r": 8, "t": 28, "b": 34},
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            legend={"orientation": "h", "y": -0.25, "x": 0.0},
            yaxis={"title": None, "fixedrange": True, "automargin": True},
            xaxis={"tickformat": "%-d %b", "fixedrange": True, "automargin": True},
        )
        _show_homog_headed_chart(
            mo_title_slot, tf, key=f"mo_t_{ym_str}", toggle_shown=mo_toggle_shown
        )
        if adj_mo_temp:
            st.caption(_homog_chart_note(imperial, kind="temps"))

        rf = go.Figure()
        r_vals = _convert_series(mdf["precip_mm"].fillna(0.0), "rain", imperial)
        colors = ["#94a3b8" if bool(tr) else "#2563eb" for tr in mdf["is_trace"]]
        rain_hover = [
            (
                f"%{{x|%-d %b}}: %{{y:.2f}} {r_unit} (modelled away span)"
                if bool(m)
                else f"%{{x|%-d %b}}: %{{y:.2f}} {r_unit}"
            )
            for m in (
                mdf["is_precip_modelled"].astype(bool)
                if "is_precip_modelled" in mdf.columns
                else [False] * len(mdf)
            )
        ]
        rf.add_trace(
            go.Bar(
                x=mdf["date"],
                y=r_vals,
                marker_color=colors,
                customdata=mdf["date"].dt.strftime("%Y-%m-%d"),
                name=f"Rainfall ({r_unit})",
                hovertemplate=rain_hover,
            )
        )
        trace_rows = mdf[mdf["is_trace"].astype(bool) & ~mdf["is_precip_not_recorded"].astype(bool)]
        if not trace_rows.empty:
            rf.add_trace(
                go.Scatter(
                    x=trace_rows["date"],
                    y=[0.0] * len(trace_rows),
                    mode="markers",
                    marker={"symbol": "triangle-up", "size": 7, "color": "#64748b"},
                    name="Trace",
                    hovertemplate="%{x|%d %b %Y}: Trace rainfall<extra></extra>",
                )
            )
        rf.update_layout(
            title={"text": f"Daily rainfall ({r_unit})"},
            height=235,
            margin={"l": 8, "r": 8, "t": 28, "b": 34},
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            legend={"orientation": "h", "y": -0.28, "x": 0.0},
            yaxis={
                "title": None,
                "range": _daily_rain_yaxis_range(r_vals, imperial=imperial),
                "fixedrange": True,
                "automargin": True,
            },
            xaxis={"tickformat": "%-d %b", "fixedrange": True, "automargin": True},
        )
        show_plotly_chart(rf, key=f"mo_r_{ym_str}")

        st.markdown("#### Day-by-day observations")
        daily_tbl = _build_month_daily_table(mdf, imperial=imperial)
        st.dataframe(daily_tbl, hide_index=True, **_stretch_kwargs(st.dataframe))


def _render_day(
    merged: pd.DataFrame,
    orig: dict[str, dict[str, str]],
    notes: list[dict[str, str]],
    min_date: date,
    max_date: date,
    imperial: bool,
    use_modelled_gaps: bool,
    homog_merged: pd.DataFrame | None = None,
    has_homog_data: bool = False,
) -> None:
    cur_mode = st.session_state.get("day_mode", "Specific day")
    if cur_mode not in {"Specific day", "On this day"}:
        cur_mode = "Specific day"
    st.session_state["day_mode"] = cur_mode
    st.session_state["day_mode_radio"] = cur_mode
    mode = st.radio(
        "Day view mode",
        ["Specific day", "On this day"],
        horizontal=True,
        label_visibility="collapsed",
        key="day_mode_radio",
        on_change=_on_day_mode_change,
    )

    if mode == "On this day":
        sel_d = st.session_state.get("selected_date", max_date)
        otd_m = int(st.session_state.get("otd_month", sel_d.month))
        if not (1 <= otd_m <= 12):
            otd_m = sel_d.month
        max_day = 29 if otd_m == 2 else (30 if otd_m in {4, 6, 9, 11} else 31)
        otd_d = min(max(1, int(st.session_state.get("otd_day", sel_d.day))), max_day)
        st.session_state["otd_month"] = otd_m
        st.session_state["otd_m"] = otd_m
        st.session_state["otd_day"] = otd_d
        st.session_state["otd_d"] = otd_d
        with _horizontal_nav_container(wrap=False):
            if st.button(
                "◀",
                key="otd_prev",
                help="Previous day",
                **_content_width_kwargs(st.button),
            ):
                prev_m, prev_d = _step_otd_day(otd_m, otd_d, -1)
                st.session_state["otd_month"] = prev_m
                st.session_state["otd_day"] = prev_d
                st.rerun()
            otd_d = int(
                st.selectbox(
                    "Day",
                    list(range(1, max_day + 1)),
                    label_visibility="collapsed",
                    key="otd_d",
                    on_change=_on_otd_day_change,
                )
            )
            otd_m = int(
                st.selectbox(
                    "Month",
                    list(range(1, 13)),
                    format_func=lambda m: rc.MONTH_NAMES_SHORT[m - 1],
                    label_visibility="collapsed",
                    key="otd_m",
                    on_change=_on_otd_month_change,
                )
            )
            if st.button(
                "▶",
                key="otd_next",
                help="Next day",
                **_content_width_kwargs(st.button),
            ):
                next_m, next_d = _step_otd_day(otd_m, otd_d, 1)
                st.session_state["otd_month"] = next_m
                st.session_state["otd_day"] = next_d
                st.rerun()
        cohort = merged[(merged["month"] == otd_m) & (merged["day"] == otd_d)].sort_values("year")
        st.markdown(f"### On this day — {rc.format_day_month(otd_m, otd_d)} (1981–{max_date.year})")
        ct = cohort[rc.single_day_valid_temp_mask(cohort, use_gap_fill=False)]
        ct_max = cohort[
            rc.temp_extreme_valid_mask(
                cohort, use_modelled_gaps=use_modelled_gaps, metric="temp_max_c"
            )
        ]
        ct_min = cohort[
            rc.temp_extreme_valid_mask(
                cohort, use_modelled_gaps=use_modelled_gaps, metric="temp_min_c"
            )
        ]
        cp = cohort[rc.rain_record_valid_mask(cohort, use_modelled_gaps=use_modelled_gaps)]
        warm_otd = (
            ct_max.dropna(subset=["temp_max_c"]).sort_values("temp_max_c", ascending=False).head(1)
        )
        cold_otd = (
            ct_min.dropna(subset=["temp_min_c"]).sort_values("temp_min_c", ascending=True).head(1)
        )
        wet_otd = cp.dropna(subset=["precip_mm"]).sort_values("precip_mm", ascending=False).head(1)
        render_metric_grid(
            [
                {
                    "label": "Typical max",
                    "value": rc.format_temp(float(ct["temp_max_c"].mean()), imperial)
                    if ct["temp_max_c"].notna().any()
                    else "—",
                    "subtext": f"{ct['temp_max_c'].notna().sum()} years",
                },
                {
                    "label": "Typical min",
                    "value": rc.format_temp(float(ct["temp_min_c"].mean()), imperial)
                    if ct["temp_min_c"].notna().any()
                    else "—",
                    "subtext": f"{ct['temp_min_c'].notna().sum()} years",
                },
                {
                    "label": "Warmest recorded",
                    "value": rc.format_temp(float(warm_otd.iloc[0]["temp_max_c"]), imperial)
                    if not warm_otd.empty
                    else "—",
                    "subtext": str(int(warm_otd.iloc[0]["year"])) if not warm_otd.empty else "",
                },
                {
                    "label": "Coldest recorded day",
                    "value": rc.format_temp(float(cold_otd.iloc[0]["temp_min_c"]), imperial)
                    if not cold_otd.empty
                    else "—",
                    "subtext": str(int(cold_otd.iloc[0]["year"])) if not cold_otd.empty else "",
                },
                {
                    "label": "Wettest recorded",
                    "value": rc.format_rain(float(wet_otd.iloc[0]["precip_mm"]), imperial)
                    if not wet_otd.empty
                    else "—",
                    "subtext": (
                        f"{int(wet_otd.iloc[0]['year'])} · Modelled away span"
                        if (
                            use_modelled_gaps
                            and bool(wet_otd.iloc[0].get("is_precip_modelled", False))
                        )
                        else str(int(wet_otd.iloc[0]["year"]))
                    )
                    if not wet_otd.empty
                    else "",
                },
            ],
            columns=3,
        )
        show_otd_toggle = _df_overlaps_homog_window(cohort)
        otd_toggle_shown = has_homog_data and homog_merged is not None and show_otd_toggle
        otd_title_slot = st.container() if otd_toggle_shown else None
        adj_otd = _render_chart_homog_control(
            "homog_otd_temp",
            default=False,
            has_homog_data=(has_homog_data and homog_merged is not None),
            show_toggle=show_otd_toggle,
        )
        cohort_chart = (
            homog_merged[
                (homog_merged["month"] == otd_m) & (homog_merged["day"] == otd_d)
            ].sort_values("year")
            if (adj_otd and homog_merged is not None)
            else cohort
        )
        fig = go.Figure()
        unit = rc.temp_unit_label(imperial)
        fig.add_trace(
            go.Bar(
                x=cohort_chart["year"],
                y=_convert_series(cohort_chart["temp_max_c"], "temp", imperial),
                name=f"Max ({unit})",
                marker_color="#ef4444",
                customdata=cohort_chart["date"].dt.strftime("%Y-%m-%d"),
            )
        )
        fig.add_trace(
            go.Scatter(
                x=cohort_chart["year"],
                y=_convert_series(cohort_chart["temp_min_c"], "temp", imperial),
                mode="lines+markers",
                name=f"Min ({unit})",
                line={"color": "#2563eb"},
                customdata=cohort_chart["date"].dt.strftime("%Y-%m-%d"),
            )
        )
        fig.update_layout(
            title={
                "text": (
                    f"{rc.format_day_month(otd_m, otd_d)} across all years ({unit})"
                    f"{_homog_title_suffix(adj_otd)}"
                )
            },
            height=295,
            margin={"l": 8, "r": 8, "t": 28, "b": 34},
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            legend={"orientation": "h", "y": -0.22, "x": 0.0},
            yaxis={"title": None, "fixedrange": True, "automargin": True},
            xaxis={"fixedrange": True, "automargin": True},
        )
        _show_homog_headed_chart(
            otd_title_slot,
            fig,
            key=f"otd_chart_{otd_m}_{otd_d}",
            toggle_shown=otd_toggle_shown,
        )
        if adj_otd:
            st.caption(_homog_chart_note(imperial, kind="temps"))

        all_otd_years = list(range(OPEN_METEO_MIN_YEAR, max_date.year + 1))
        if not cohort.empty:
            y_lo = max(OPEN_METEO_MIN_YEAR, int(cohort["year"].min()))
            y_hi = max(y_lo, int(cohort["year"].max()))
            all_otd_years = list(range(y_lo, y_hi + 1))
        rain_fig = _build_on_this_day_rain_chart(
            cohort, otd_m, otd_d, years=all_otd_years, imperial=imperial
        )
        show_plotly_chart(rain_fig, key=f"otd_rain_{otd_m}_{otd_d}")
        return

    # Specific day mode
    sel_date = st.session_state.get("selected_date", max_date)
    sel_date = max(min_date, min(max_date, sel_date))
    st.session_state["selected_date"] = sel_date
    st.session_state["d_picker"] = sel_date
    with _horizontal_nav_container(wrap=False):
        if st.button(
            "◀",
            disabled=(sel_date <= min_date),
            key="d_prev",
            help="Previous day",
            **_content_width_kwargs(st.button),
        ):
            go_to_day(sel_date - timedelta(days=1))
        st.date_input(
            "Date",
            min_value=min_date,
            max_value=max_date,
            label_visibility="collapsed",
            key="d_picker",
            on_change=_on_day_picker_change,
        )
        if st.button(
            "▶",
            disabled=(sel_date >= max_date),
            key="d_next",
            help="Next day",
            **_content_width_kwargs(st.button),
        ):
            go_to_day(sel_date + timedelta(days=1))
        if st.button(
            f"↑ {rc.MONTH_NAMES_SHORT[sel_date.month - 1]}",
            key="d_up",
            help=f"Up to {rc.MONTH_NAMES_LONG[sel_date.month - 1]}",
            **_content_width_kwargs(st.button),
        ):
            go_to_month(sel_date.year, sel_date.month)

    row_df = merged[merged["date"].dt.date == sel_date]
    if row_df.empty:
        render_note_callout("No record", f"No row found for {rc.format_uk_date(sel_date)}.")
        return
    row = row_df.iloc[0]
    spans = rc.find_away_spans(
        merged[merged["year"].isin((sel_date.year - 1, sel_date.year, sel_date.year + 1))]
    )
    away_span = rc.get_away_span_for_date(sel_date, spans)

    st.markdown(f"### {rc.format_uk_date(sel_date)}")
    for notice in rc.get_day_quirk_notices(
        row, away_span, use_gap_fill=False, use_modelled_gaps=use_modelled_gaps
    ):
        render_note_callout(notice["title"], notice["body"])

    iso = sel_date.isoformat()
    orig_rec = orig.get(iso, {})
    rain_display = (
        "Not recorded"
        if bool(row.get("is_precip_not_recorded", False))
        else (
            "Trace"
            if bool(row.get("is_trace", False))
            else (
                f"{orig_rec['rainfall']} in"
                if (
                    imperial
                    and orig_rec.get("rainfall")
                    and pd.notna(row.get("precip_mm"))
                    and not bool(row.get("is_imputed", False))
                    and not bool(row.get("is_precip_modelled", False))
                )
                else rc.format_rain(float(row["precip_mm"]), imperial)
                if pd.notna(row.get("precip_mm"))
                else "—"
            )
        )
    )
    max_display = (
        f"{orig_rec['temp_max']} °F"
        if (
            imperial
            and orig_rec.get("temp_max")
            and pd.notna(row.get("temp_max_c"))
            and not bool(row.get("is_imputed", False))
            and not bool(row.get("is_tmax_modelled", False))
        )
        else rc.format_temp(float(row["temp_max_c"]), imperial)
        if pd.notna(row.get("temp_max_c"))
        else "—"
    )
    min_display = (
        f"{orig_rec['temp_min']} °F"
        if (
            imperial
            and orig_rec.get("temp_min")
            and pd.notna(row.get("temp_min_c"))
            and not bool(row.get("is_imputed", False))
            and not bool(row.get("is_tmin_modelled", False))
        )
        else rc.format_temp(float(row["temp_min_c"]), imperial)
        if pd.notna(row.get("temp_min_c"))
        else "—"
    )
    mid_display = (
        rc.format_temp(float(row["temp_midrange_c"]), imperial)
        if pd.notna(row.get("temp_midrange_c"))
        else "—"
    )

    day_base = rc.compute_day_baseline(sel_date, merged, use_gap_fill=False)
    ranks = rc.compute_day_ranks(sel_date, merged, use_modelled_gaps=use_modelled_gaps)
    day_rank_summary = _format_day_rank_summary(sel_date, row, ranks)

    row_df = pd.DataFrame([row])

    def _temp_delta_sub(col: str, base_key: str, fallback: str) -> str:
        base_val = day_base.get(base_key)
        is_valid_temp = bool(
            rc.temp_extreme_valid_mask(
                row_df, use_modelled_gaps=use_modelled_gaps, metric=col
            ).iloc[0]
        )
        if is_valid_temp and pd.notna(row.get(col)) and base_val is not None:
            delta = rc.format_temp(float(row[col]) - base_val, imperial, signed=True)
            return f"{delta} vs 1991–2020"
        return fallback

    max_sub = _temp_delta_sub("temp_max_c", "temp_max_mean_c", "Local records")
    min_sub = _temp_delta_sub("temp_min_c", "temp_min_mean_c", "Local records")
    mid_sub = _temp_delta_sub("temp_midrange_c", "temp_mid_mean_c", "(max + min) / 2")
    rain_base = day_base.get("precip_mean_mm")
    is_valid_rain = bool(
        rc.rain_record_valid_mask(row_df, use_modelled_gaps=use_modelled_gaps).iloc[0]
    ) and not bool(row.get("is_trace", False))
    if is_valid_rain and pd.notna(row.get("precip_mm")) and rain_base is not None:
        rain_delta = rc.format_rain(float(row["precip_mm"]) - rain_base, imperial, signed=True)
        rain_sub = f"{rain_delta} vs 1991–2020"
    else:
        rain_sub = "Copper rain gauge"

    _render_top_record_banner(day_rank_summary["all_time_notes"], heading="All-time top 10")

    render_metric_grid(
        [
            {"label": "Max temperature", "value": max_display, "subtext": max_sub},
            {"label": "Min temperature", "value": min_display, "subtext": min_sub},
            {
                "label": "Daily average (midrange)",
                "value": mid_display,
                "subtext": mid_sub,
            },
            {"label": "Rainfall", "value": rain_display, "subtext": rain_sub},
        ],
        columns=4,
    )
    _render_rank_lines(day_rank_summary["lines_html"])

    if away_span is not None:
        span_om = merged[
            (merged["date"].dt.date >= away_span.start_date)
            & (merged["date"].dt.date <= away_span.end_date)
        ]
        om_cols = {"om_temp_max_c", "om_temp_min_c", "om_precip_mm", "om_summary"}
        if om_cols.issubset(span_om.columns):
            st.markdown("#### Away span Open-Meteo day-by-day context")
            disp = pd.DataFrame(
                {
                    "Date": span_om["date"].dt.strftime("%d %b %Y"),
                    "OM max": [
                        rc.format_temp(v, imperial) if pd.notna(v) else "—"
                        for v in span_om["om_temp_max_c"]
                    ],
                    "OM min": [
                        rc.format_temp(v, imperial) if pd.notna(v) else "—"
                        for v in span_om["om_temp_min_c"]
                    ],
                    "OM rain": [
                        rc.format_rain(v, imperial) if pd.notna(v) else "—"
                        for v in span_om["om_precip_mm"]
                    ],
                    "Sky": [_clean_text(v, "—") for v in span_om["om_summary"]],
                }
            )
            st.dataframe(disp, hide_index=True, **_stretch_kwargs(st.dataframe))
            st.caption(f"Source: {OPEN_METEO_ATTRIBUTION_MD}")

    matched_notes = rc.match_notes_for_date(sel_date, notes)
    for n in matched_notes:
        render_info_callout(f"{n.get('title', 'Milestone')}: {n.get('note', '')}")

    win = merged[
        (merged["date"].dt.date >= sel_date - timedelta(days=14))
        & (merged["date"].dt.date <= sel_date + timedelta(days=14))
    ]
    show_win_toggle = _df_overlaps_homog_window(win)
    win_toggle_shown = has_homog_data and homog_merged is not None and show_win_toggle
    win_title_slot = st.container() if win_toggle_shown else None
    adj_win = _render_chart_homog_control(
        "homog_d_win_temp",
        default=False,
        has_homog_data=(has_homog_data and homog_merged is not None),
        show_toggle=show_win_toggle,
    )
    win_chart = (
        homog_merged[
            (homog_merged["date"].dt.date >= sel_date - timedelta(days=14))
            & (homog_merged["date"].dt.date <= sel_date + timedelta(days=14))
        ]
        if (adj_win and homog_merged is not None)
        else win
    )
    unit = rc.temp_unit_label(imperial)
    wf = go.Figure()
    wf.add_trace(
        go.Scatter(
            x=win_chart["date"],
            y=_convert_series(win_chart["temp_max_c"], "temp", imperial),
            mode="lines+markers",
            name=f"Max ({unit})",
            line={"color": "#dc2626"},
            customdata=win_chart["date"].dt.strftime("%Y-%m-%d"),
        )
    )
    wf.add_trace(
        go.Scatter(
            x=win_chart["date"],
            y=_convert_series(win_chart["temp_min_c"], "temp", imperial),
            mode="lines+markers",
            name=f"Min ({unit})",
            line={"color": "#2563eb"},
            customdata=win_chart["date"].dt.strftime("%Y-%m-%d"),
        )
    )
    wf.add_vline(x=pd.Timestamp(sel_date), line_width=1.5, line_dash="dash", line_color="#0f172a")
    wf.update_layout(
        title={"text": f"Surrounding ±14 days ({unit}){_homog_title_suffix(adj_win)}"},
        height=250,
        margin={"l": 8, "r": 8, "t": 28, "b": 34},
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        legend={"orientation": "h", "y": -0.25, "x": 0.0},
        yaxis={"title": None, "fixedrange": True, "automargin": True},
        xaxis={"tickformat": "%-d %b", "fixedrange": True, "automargin": True},
    )
    _show_homog_headed_chart(
        win_title_slot, wf, key=f"d_win_{iso}", toggle_shown=win_toggle_shown
    )
    if adj_win:
        st.caption(_homog_chart_note(imperial, kind="temps"))


_compute_garden_heatmap_matrix = ec.compute_garden_heatmap_matrix


def _render_heatmaps(
    merged: pd.DataFrame,
    monthly: pd.DataFrame,
    om: pd.DataFrame,
    imperial: bool,
    use_modelled_gaps: bool = True,
    homog_merged: pd.DataFrame | None = None,
    homog_monthly: pd.DataFrame | None = None,
    has_homog_data: bool = False,
) -> None:
    st.markdown("### Heatmaps")
    src = st.radio("Source", ["Local records", "Open-Meteo Yatton"], horizontal=True, key="hm_src")
    is_garden = src == "Local records"
    hm_title_suffix = ""
    hm_toggle_shown = False
    hm_title_slot: Any = None
    hm_note_kind = ""
    adj_hm = False
    hm_col_for_note = ""

    if is_garden:
        opts = [
            ("temp_max_c", "Max temperature"),
            ("temp_min_c", "Min temperature"),
            ("temp_midrange_c", "Daily average (midrange)"),
            ("precip_mm", "Rainfall"),
            ("wet_days_ge_1mm", "Wet days (≥ 1.0 mm)"),
            ("frost_days_le_0c", "Frost days (min ≤ 0 °C)"),
            ("trace_days", "Trace days"),
        ]
        lbl = st.selectbox("Metric", [x[1] for x in opts], key="hm_g_metric")
        col = next(k for k, v in opts if v == lbl)
        hm_col_for_note = col
        hm_uses_tmin = col in {"temp_min_c", "temp_midrange_c", "frost_days_le_0c"}
        can_hm_homog = has_homog_data and (
            (col == "temp_min_c" and homog_merged is not None)
            or (col in {"temp_midrange_c", "frost_days_le_0c"} and homog_monthly is not None)
        )
        hm_toggle_shown = hm_uses_tmin and can_hm_homog
        if hm_toggle_shown:
            hm_title_slot = st.container()
            adj_hm = _render_chart_homog_control(
                f"homog_hm_{col}", default=True, has_homog_data=can_hm_homog
            )
            hm_title_suffix = _homog_title_suffix(adj_hm)
        hm_daily = (
            homog_merged
            if (col == "temp_min_c" and adj_hm and homog_merged is not None)
            else merged
        )
        hm_monthly = (
            homog_monthly
            if (
                col in {"temp_midrange_c", "frost_days_le_0c"}
                and adj_hm
                and homog_monthly is not None
            )
            else monthly
        )
        matrix, unit, dec, cs = _compute_garden_heatmap_matrix(
            hm_daily, hm_monthly, col, imperial=imperial, use_modelled_gaps=use_modelled_gaps
        )
        if col == "temp_min_c" and adj_hm:
            hm_note_kind = "heatmap"
        elif col == "temp_midrange_c" and adj_hm:
            hm_note_kind = "midrange_heatmap"
        elif col == "frost_days_le_0c" and adj_hm:
            hm_note_kind = "frost_heatmap"
    else:
        local_max_year = int(merged["year"].max()) if not merged.empty else None
        om_max_yr = (
            max(local_max_year, 2026)
            if (local_max_year and local_max_year < 2026)
            else local_max_year
        )
        om_clipped = _clip_open_meteo(
            om,
            min_year=OPEN_METEO_MIN_YEAR,
            max_year=om_max_yr,
        )
        if om_clipped.empty:
            render_note_callout(
                "Open-Meteo unavailable",
                "Reference data (data/open_meteo/yatton.csv) is not available for this view.",
            )
            return
        om_keys = list(rc.METRIC_SPECS["open_meteo"].keys())
        col = st.selectbox(
            "Metric",
            om_keys,
            format_func=lambda k: rc.METRIC_SPECS["open_meteo"][k]["label"],
            key="hm_om_metric",
        )
        spec = rc.METRIC_SPECS["open_meteo"][col]
        lbl = spec["label"]
        agg = spec["agg"]
        tmp = om_clipped.groupby(["year", "month"])[col].agg(agg).reset_index()
        tmp["val"] = _convert_series(tmp[col], spec["kind"], imperial)
        unit = _display_unit(spec, imperial)
        dec = _display_decimals(spec, imperial)
        cs = UI_RAIN_COLORSCALE if col == "precip_mm" else spec["colorscale"]
        matrix = tmp.pivot(index="year", columns="month", values="val").reindex(
            columns=range(1, 13)
        )

    fig = build_month_by_year_heatmap(
        matrix, f"{lbl} ({unit}) — {src}{hm_title_suffix}", unit, cs, decimals=dec
    )
    _show_homog_headed_chart(
        hm_title_slot, fig, key=f"hm_grid_{src}_{col}", toggle_shown=hm_toggle_shown
    )
    if is_garden:
        if hm_note_kind == "heatmap":
            st.caption(
                _homog_chart_note(imperial, kind="heatmap", use_modelled_gaps=use_modelled_gaps)
            )
        elif hm_note_kind:
            st.caption(_homog_chart_note(imperial, kind=hm_note_kind))
        elif hm_col_for_note in {"temp_max_c", "temp_min_c"}:
            if use_modelled_gaps:
                st.caption(
                    "Single-day monthly extremes (including placed away-span peaks; "
                    "non-peak away days remain blank)."
                )
            else:
                st.caption(
                    "Single-day monthly extremes from valid observed readings "
                    "(holiday repeat spans and swapped entries excluded)."
                )
        st.caption("Grey cells indicate missing or incomplete months.")
    else:
        st.caption(
            f"Grey cells indicate missing or incomplete months. "
            f"Source: {OPEN_METEO_ATTRIBUTION_MD}."
        )


def _render_trends(
    merged: pd.DataFrame,
    monthly: pd.DataFrame,
    om: pd.DataFrame,
    notes: list[dict[str, str]],
    imperial: bool,
    use_modelled_gaps: bool,
    observed_daily: pd.DataFrame | None = None,
    homog_merged: pd.DataFrame | None = None,
    homog_observed: pd.DataFrame | None = None,
    homog_monthly: pd.DataFrame | None = None,
    has_homog_data: bool = False,
) -> None:
    st.markdown("### Long-term trends")
    src = st.radio(
        "Series", ["Local records", "Open-Meteo", "Overlay"], horizontal=True, key="tr_src"
    )
    ann_g = _enrich_local_annual_summary(
        rc.compute_annual_summary(merged, monthly, use_modelled_gaps=use_modelled_gaps),
        merged,
        use_gap_fill=False,
        use_modelled_gaps=use_modelled_gaps,
    )
    can_homog = has_homog_data and homog_merged is not None
    ann_g_homog_cache: pd.DataFrame | None = None

    def _get_ann_g_homog() -> pd.DataFrame:
        nonlocal ann_g_homog_cache
        if ann_g_homog_cache is None:
            ann_g_homog_cache = (
                rc.compute_annual_summary(
                    homog_merged, monthly, use_modelled_gaps=use_modelled_gaps
                )
                if homog_merged is not None
                else ann_g
            )
        return ann_g_homog_cache

    local_min_year = (
        max(OPEN_METEO_MIN_YEAR, int(ann_g["year"].min()))
        if not ann_g.empty
        else OPEN_METEO_MIN_YEAR
    )
    local_max_year = int(ann_g["year"].max()) if not ann_g.empty else 2026
    om_max_year = max(local_max_year, 2026) if local_max_year < 2026 else local_max_year
    om_clipped = _clip_open_meteo(om, min_year=OPEN_METEO_MIN_YEAR, max_year=om_max_year)
    if src == "Open-Meteo" and om_clipped.empty:
        render_note_callout(
            "Open-Meteo unavailable",
            "Reference data (data/open_meteo/yatton.csv) is not available; showing Local records.",
        )
        src = "Local records"
    x_span: tuple[int, int] | None = (
        (local_min_year, local_max_year) if local_max_year > local_min_year else None
    )

    om_ann = (
        _compute_om_annual_anomalies(
            om_clipped, min_year=OPEN_METEO_MIN_YEAR, max_year=om_max_year
        )
        if (src in {"Open-Meteo", "Overlay"} and not om_clipped.empty)
        else None
    )

    adj_anom = False
    anom_suffix = ""
    anom_toggle_shown = src in {"Local records", "Overlay"} and can_homog
    anom_title_slot = st.container() if anom_toggle_shown else None
    if src in {"Local records", "Overlay"}:
        adj_anom = _render_chart_homog_control(
            "homog_tr_anom", default=True, has_homog_data=can_homog
        )
        anom_suffix = _homog_title_suffix(adj_anom)
    tf = build_annual_temp_anomaly_chart(
        _get_ann_g_homog() if (src in {"Local records", "Overlay"} and adj_anom) else ann_g,
        value_col="temp_midrange_c",
        source="open_meteo" if src == "Open-Meteo" else "garden",
        imperial=imperial,
        show_primary=(src in {"Local records", "Overlay"}),
        overlay_ann_df=om_ann,
        overlay_label="Open-Meteo anomaly",
        notes=notes,
        x_range=x_span,
        show_shift_marker=(src in {"Local records", "Overlay"} and not adj_anom),
        title_suffix=anom_suffix,
    )
    _show_homog_headed_chart(
        anom_title_slot, tf, key="tr_anom", toggle_shown=anom_toggle_shown
    )
    if src in {"Local records", "Overlay"}:
        if adj_anom:
            st.caption(_homog_chart_note(imperial, kind="temps", overlay=(src == "Overlay")))
        else:
            st.caption(
                "Note on 2004–2005: night-time minimum temperatures shifted by around −2.0 °C and "
                "trace-day counts rose between 2004 and 2005 (likely linked to a screen or "
                "gauge change)."
            )
    if src in {"Open-Meteo", "Overlay"} and not om_clipped.empty:
        st.caption(f"Open-Meteo comparison: {OPEN_METEO_ATTRIBUTION_MD}.")

    rain_ann = (
        _compute_om_annual_summary(om_clipped, min_year=OPEN_METEO_MIN_YEAR, max_year=om_max_year)
        if (src == "Open-Meteo" and not om_clipped.empty)
        else ann_g
    )
    rain_source = "open_meteo" if (src == "Open-Meteo" and not om_clipped.empty) else "garden"
    sec_source_label = "Open-Meteo" if rain_source == "open_meteo" else "Local records"

    show_plotly_chart(
        build_annual_metric_trend_chart(
            rain_ann,
            "temp_max_c",
            imperial=imperial,
            source_label=sec_source_label,
            x_range=x_span,
        ),
        key="tr_warmest",
    )

    cold_uses_tmin = rain_source == "garden"
    adj_coldest = False
    cold_suffix = ""
    cold_toggle_shown = cold_uses_tmin and can_homog
    cold_title_slot = st.container() if cold_toggle_shown else None
    if cold_uses_tmin:
        adj_coldest = _render_chart_homog_control(
            "homog_tr_coldest", default=True, has_homog_data=can_homog
        )
        cold_suffix = _homog_title_suffix(adj_coldest)
    cold_ann = _get_ann_g_homog() if (cold_uses_tmin and adj_coldest) else rain_ann
    cold_fig = build_annual_metric_trend_chart(
        cold_ann,
        "temp_min_c",
        imperial=imperial,
        source_label=sec_source_label,
        x_range=x_span,
        show_shift_marker=(cold_uses_tmin and not adj_coldest),
        title_suffix=cold_suffix,
    )
    _show_homog_headed_chart(
        cold_title_slot, cold_fig, key="tr_coldest", toggle_shown=cold_toggle_shown
    )
    if cold_uses_tmin and adj_coldest:
        st.caption(_homog_chart_note(imperial, kind="temps"))

    frost_uses_tmin = rain_source == "garden"
    adj_frost = False
    frost_suffix = ""
    frost_toggle_shown = frost_uses_tmin and can_homog
    frost_title_slot = st.container() if frost_toggle_shown else None
    if frost_uses_tmin:
        adj_frost = _render_chart_homog_control(
            "homog_tr_frost", default=True, has_homog_data=can_homog
        )
        frost_suffix = _homog_title_suffix(adj_frost)
    frost_ann = _get_ann_g_homog() if (frost_uses_tmin and adj_frost) else rain_ann
    frost_fig = build_annual_metric_trend_chart(
        frost_ann,
        "frost_days",
        imperial=imperial,
        source_label=sec_source_label,
        x_range=x_span,
        show_shift_marker=(frost_uses_tmin and not adj_frost),
        title_suffix=frost_suffix,
    )
    _show_homog_headed_chart(
        frost_title_slot, frost_fig, key="tr_frost", toggle_shown=frost_toggle_shown
    )
    if frost_uses_tmin and adj_frost:
        st.caption(_homog_chart_note(imperial, kind="frost"))

    show_plotly_chart(
        build_annual_rainfall_trend_chart(
            rain_ann, source=rain_source, imperial=imperial, x_range=x_span
        ),
        key="tr_rain",
    )
    show_plotly_chart(
        build_annual_metric_trend_chart(
            rain_ann,
            "precip_max_mm",
            imperial=imperial,
            source_label=sec_source_label,
            x_range=x_span,
        ),
        key="tr_wettest",
    )
    show_plotly_chart(
        build_annual_metric_trend_chart(
            rain_ann,
            "wet_days",
            imperial=imperial,
            source_label=sec_source_label,
            x_range=x_span,
        ),
        key="tr_wet_days",
    )

    # Record-breaking weather section (always uses observed-only local readings)
    st.markdown("#### Record-breaking weather")
    st.markdown(
        "These charts show whether **warm, cold, wet, and dry** weather records are being "
        "broken more often or less often than you would expect by chance in an unchanging "
        "climate. Because beating old records naturally gets harder as the archive grows, "
        "each new record is weighted so early and late decades can be compared fairly: "
        "**1.0×** is the expected rate in a steady climate, values **above 1.0×** mean "
        "records are falling faster than expected, and values **below 1.0×** mean slower. "
        "The two charts track **10-year rolling** trends for temperature and rainfall, and "
        "the table below summarises each decade."
    )
    if use_modelled_gaps:
        st.caption(
            "Record counts always use observed local readings (modelled away-span days excluded)."
        )

    can_rec_homog = (
        has_homog_data and homog_observed is not None and homog_monthly is not None
    )
    adj_rec = False
    rec_suffix = ""
    rec_toggle_shown = src in {"Local records", "Overlay"} and can_rec_homog
    rec_title_slot = st.container() if rec_toggle_shown else None
    if src in {"Local records", "Overlay"}:
        adj_rec = _render_chart_homog_control(
            "homog_tr_rec_temp", default=True, has_homog_data=can_rec_homog
        )
        rec_suffix = _homog_title_suffix(adj_rec)
    rec_homog_active = (
        src in {"Local records", "Overlay"} and adj_rec and can_rec_homog
    )
    rec_local_df = (
        homog_observed
        if rec_homog_active
        else (observed_daily if observed_daily is not None else merged)
    )
    rec_monthly_df = homog_monthly if rec_homog_active else monthly
    local_rt = (
        rt.compute_local_record_trends(rec_local_df, rec_monthly_df)
        if src in {"Local records", "Overlay"}
        else None
    )
    om_rt = (
        rt.compute_open_meteo_record_trends(
            om_clipped,
            min_year=OPEN_METEO_MIN_YEAR,
            max_year=min(om_max_year, rt.OPEN_METEO_MAX_YEAR),
        )
        if (src in {"Open-Meteo", "Overlay"} and not om_clipped.empty)
        else None
    )

    primary_rt = om_rt if src == "Open-Meteo" else local_rt
    overlay_rt = om_rt if src == "Overlay" else None
    show_local_shift = src in {"Local records", "Overlay"} and not rec_homog_active

    temp_rec_fig = build_record_index_chart(
        f"Temperature records — 10-year rolling index{rec_suffix}",
        primary_rt.rolling if primary_rt is not None else None,
        [
            ("warm_rolling_index", "Warm records", "#C0392B"),
            ("cold_rolling_index", "Cold records", "#2980B9"),
        ],
        mode=src,
        overlay_rolling=overlay_rt.rolling if overlay_rt is not None else None,
        show_shift_marker=show_local_shift,
    )
    _show_homog_headed_chart(
        rec_title_slot, temp_rec_fig, key="tr_rec_temp", toggle_shown=rec_toggle_shown
    )
    if src in {"Local records", "Overlay"} and rec_homog_active:
        st.caption(_homog_chart_note(imperial, kind="records", overlay=(src == "Overlay")))

    rain_rec_fig = build_record_index_chart(
        "Rainfall records — 10-year rolling index",
        primary_rt.rolling if primary_rt is not None else None,
        [
            ("wet_rolling_index", "Wet records", "#1F618D"),
            ("dry_rolling_index", "Dry records", "#D68910"),
        ],
        mode=src,
        overlay_rolling=overlay_rt.rolling if overlay_rt is not None else None,
        show_shift_marker=False,
    )
    show_plotly_chart(rain_rec_fig, key="tr_rec_rain")

    if src in {"Local records", "Overlay"} and rec_homog_active:
        st.caption(
            "Values above 1.0× mean more records were broken than expected in an unchanging "
            "climate. Later decades naturally swing wider because each new record carries a "
            "larger × n weight."
        )
    else:
        st.caption(
            "Values above 1.0× mean more records were broken than expected in an unchanging "
            "climate. The 2004–2005 screen change (~−2.0 °C on night-time minimums) inflates "
            "local Cold records during 2005–2016, and later decades naturally swing wider "
            "because each new record carries a larger × n weight."
        )

    decade_df = (
        rt.build_decade_summary_table(primary_rt.decades)
        if primary_rt is not None
        else rt.build_decade_summary_table(pd.DataFrame())
    )
    if src in {"Local records", "Overlay"}:
        if rec_homog_active:
            prefix = (
                "Decade summary shows Local records — "
                if src == "Overlay"
                else "Decade summary — "
            )
            st.caption(prefix + "Warm and Cold: adjusted lows; Wet and Dry: unadjusted.")
        elif src == "Overlay":
            st.caption("Decade summary shows Local records.")
    st.markdown(build_record_decade_table_html(decade_df), unsafe_allow_html=True)
    if src in {"Open-Meteo", "Overlay"} and not om_clipped.empty:
        st.caption(
            f"Open-Meteo series: {OPEN_METEO_ATTRIBUTION_MD} "
            "(clipped to 1981–2026 and aggregated)."
        )

    with st.expander("How the record-breaking index is calculated"):
        st.markdown(
            "Each calendar year provides up to **13 qualifying blocks** (January to December "
            "plus the complete calendar year), tracking **11 record slots per block**:\n\n"
            "- **Warm (4 slots):** highest single-day max temperature, highest single-day min "
            "temperature, warmest block mean daily max, and warmest block mean midrange "
            "(`(max + min) / 2`).\n"
            "- **Cold (4 slots):** lowest single-day min temperature, lowest single-day max "
            "temperature, coldest block mean daily min, and coldest block mean midrange "
            "(`(max + min) / 2`).\n"
            "- **Wet (2 slots):** highest block rainfall total and wettest single day "
            "(single-day QC-passed observations only, excluding multi-day or holiday "
            "accumulations).\n"
            "- **Dry (1 slot):** lowest block rainfall total.\n\n"
            "Local blocks use the app's existing monthly and annual completeness gates, "
            "holiday and QC exclusions, and exclude July to September 1981 from rainfall. "
            "Open-Meteo comparisons are clipped to 1981–2026, apply the same July to "
            "September 1981 rainfall exclusion, and use the same `(max + min) / 2` midrange "
            "formula.\n\n"
            "For each slot stepping chronologically, *n* counts qualifying observations up to "
            "and including that year. The first qualifying year (*n* = 1) sets the starting "
            "benchmark and is excluded. For *n* ≥ 2, only a **strict** new record counts "
            "(ties are ignored because whole-degree °F rounding creates artificial ties) and "
            "scores *n* points (0 otherwise). Under an unchanging climate the chance of a new "
            "record is `1/n`, so the expected score per active slot is **1.0×**. The 10-year "
            "rolling line and decade table both pool scores across active slots "
            "(`sum(score) / sum(active slots)`)."
        )


def _render_stories(merged: pd.DataFrame, imperial: bool, use_modelled_gaps: bool) -> None:
    st.markdown("### Notable events")
    st.caption(
        "July to September 1981 are excluded from rainfall spells. Spells bordering missing data "
        "or holiday spans are clearly marked."
    )

    tab_choice = st.radio(
        "Category",
        ["Dry spells", "Wet spells", "Heatwaves", "Cold snaps", "Frost runs", "Biggest storms"],
        horizontal=True,
        label_visibility="collapsed",
        key="st_cat",
    )

    include_trace = True
    if _shows_trace_dry_checkbox(tab_choice):
        include_trace = st.checkbox("Count trace days as dry", value=True, key="st_trace")

    if tab_choice == "Biggest storms":
        storms = rc.find_biggest_storms(
            merged, top_n=10, use_modelled_gaps=use_modelled_gaps
        )
        with _rank_list_container():
            for idx, st_row in enumerate(storms, start=1):
                gust_txt = (
                    f"{st_row['gust_kmh']:.1f} km/h" if st_row["gust_kmh"] is not None else "—"
                )
                p_txt = (
                    f"{st_row['pressure_min_hpa']:.0f} hPa"
                    if st_row["pressure_min_hpa"] is not None
                    else "—"
                )
                rain_lbl = f"total {rc.format_rain(st_row['precip_mm'], imperial)}"
                storm_sub = f"Gust {gust_txt} · Min press {p_txt}"
                if st_row.get("is_modelled"):
                    storm_sub = f"{storm_sub} · Modelled away span"
                with _horizontal_nav_container(wrap=False):
                    st.markdown(
                        _render_rank_card_html(
                            f"{st_row['rank']}. {st_row['label']}",
                            rain_lbl,
                            storm_sub,
                        ),
                        unsafe_allow_html=True,
                        **_markdown_stretch_kwargs(),
                    )
                    if st.button(
                        "View",
                        key=f"st_storm_{idx}",
                        **_content_width_kwargs(st.button),
                    ):
                        go_to_day(st_row["date"])
        st.caption(f"Peak gust and minimum pressure: {OPEN_METEO_ATTRIBUTION_MD}.")
        return

    if tab_choice == "Dry spells":
        spells = rc.find_dry_spells(
            merged,
            include_trace_as_dry=include_trace,
            use_modelled_gaps=use_modelled_gaps,
            top_n=10,
        )
    elif tab_choice == "Wet spells":
        spells = rc.find_wet_spells(
            merged,
            threshold_mm=rc.WET_DAY_THRESHOLD_MM,
            use_modelled_gaps=use_modelled_gaps,
            top_n=10,
        )
    elif tab_choice == "Heatwaves":
        spells = rc.find_temperature_spells(
            merged, mode="heatwave", top_n=10, use_modelled_gaps=use_modelled_gaps
        )
    elif tab_choice == "Cold snaps":
        spells = rc.find_temperature_spells(
            merged, mode="cold_snap", top_n=10, use_modelled_gaps=use_modelled_gaps
        )
    else:
        spells = rc.find_temperature_spells(
            merged, mode="frost_run", top_n=10, use_modelled_gaps=use_modelled_gaps
        )

    with _rank_list_container():
        for idx, sp in enumerate(spells, start=1):
            title_txt, value_txt, sub_txt = _format_story_card_parts(idx, sp, imperial)
            with _horizontal_nav_container(wrap=False):
                st.markdown(
                    _render_rank_card_html(title_txt, value_txt, sub_txt),
                    unsafe_allow_html=True,
                    **_markdown_stretch_kwargs(),
                )
                if st.button(
                    "View",
                    key=f"st_{sp.kind}_{idx}",
                    **_content_width_kwargs(st.button),
                ):
                    go_to_day(sp.start_date)


_load_user_guide = ec.load_user_guide
_format_about_count = ec.format_about_count
_compute_local_archive_counts = ec.compute_local_archive_counts


def _render_about(daily: pd.DataFrame, om: pd.DataFrame) -> None:
    st.markdown("### About this data")
    st.markdown(
        "This explorer brings together daily garden weather observations from Yatton, "
        f"North Somerset, alongside independent historical weather data from "
        f"**[Open-Meteo.com]({OPEN_METEO_URL})** "
        f"([CC BY 4.0]({CC_BY_4_URL}))."
    )
    counts = _compute_local_archive_counts(daily)
    if counts is not None:
        logged_days, recorded_readings = counts
        st.markdown(
            f"The local observations cover {_format_about_count(logged_days)} standalone "
            f"logged days, comprising {_format_about_count(recorded_readings)} recorded "
            "readings (maximum and minimum temperature, plus rainfall or trace from October 1981)."
        )
    st.markdown(
        "Open-Meteo provides historical reanalysis data — it blends real-world "
        "weather observations with computer weather models to reconstruct consistent past "
        "conditions on a regional grid covering Yatton. Its grid resolution improved from "
        "roughly 25 km (ERA5) to roughly 9 km (IFS) around 2017."
    )
    st.markdown(
        "You can switch between two ways of handling multi-day away spans using the "
        "**Model gaps** toggle at the top:\n\n"
        "- **Model gaps off (default, strictly observed):** Shows only unmodified single-day "
        "readings from the local garden record. Multi-day away-span extremes and rainfall totals "
        "are not placed on individual days, leaving those days blank in daily views and changing "
        "extremes, heatmaps, wet/dry counts, and spells.\n"
        "- **Model gaps on:** Uses Open-Meteo solely as a timing guide to place "
        "the observer's recorded readings onto the most likely days within multi-day away "
        "spans. No Open-Meteo temperatures or rainfall values are copied into missing periods.\n"
        "  - **Temperatures:** The combined span maximum is placed on the warmest Open-Meteo "
        "day and the minimum on the coldest Open-Meteo day (ties go to the earliest day), "
        "while non-peak days stay blank. Placed peaks appear in daily views, heatmaps, and "
        "extremes/rankings (marked **Modelled away span** on affected cards), but are excluded "
        "from monthly and annual averages and completeness checks.\n"
        "  - **Rainfall:** Each away span's recorded local rainfall total is split across "
        "the span days in proportion to Open-Meteo daily rainfall (or evenly if Open-Meteo "
        "recorded 0.0 mm), preserving the exact span total. Modelled daily rainfall is used "
        "in daily views, heatmaps, wet/dry counts, spells, wettest-day rankings, and "
        "biggest storms (marked **Modelled away span** on affected cards and tiles).\n"
        "  - **Record-breaking weather:** Charts and tables on the **Trends** tab always use "
        "strictly observed local readings, even when **Model gaps** is on."
    )
    st.markdown(
        "**Adjusting pre-2005 overnight lows:** Between 31 December 2004 and "
        "2 January 2005, overnight minimum temperatures dropped sharply compared with "
        "regional Open-Meteo records (trace-rainfall notes roughly doubled too). "
        "The drop was larger on clear, calm nights (about −2.1 °C) than on cloudy, windy "
        "nights (about −0.9 °C), suggesting the thermometer moved to a cooler, more open "
        "spot in the garden. Daytime highs barely moved (about +0.2 °C), so they are "
        "left unchanged."
    )
    st.markdown(
        "The full archive also shows an earlier upward jump on 10 December 1983. "
        "This splits the record into three periods: an early cool period (1981–1983), "
        "a warmer middle period (10 December 1983 to 31 December 2004), and the cooler "
        "post-2005 spot."
    )
    st.markdown(
        "To compare like with like across the 2005 move, the adjustment uses Open-Meteo "
        "weather conditions (up to 2016) to estimate how much cooler each middle-period "
        "night would have been in the post-2005 spot. No Open-Meteo temperatures are "
        "copied into the local record."
    )
    st.markdown(
        "This lowers overnight lows from 10 December 1983 to 31 December 2004 by about "
        "−1.7 °C on average, bringing frost days from roughly 27 to 41 per year to match "
        "post-2005 levels. Readings from 1981–1983 stay unadjusted."
    )
    st.markdown(
        "Each affected chart has its own **Adjust pre-2005 lows** toggle (there is no "
        "global switch):\n\n"
        "- **Starts on:** Long-term charts (coldest night, frost days, annual anomaly, "
        "minimum, midrange, and frost-day heatmaps, and the temperature record-breaking "
        "index). In the decade summary table, Warm and Cold follow the temperature "
        "records toggle; Wet and Dry stay unadjusted.\n"
        "- **Starts off:** Individual Year, Month, Day, and On this day charts. The "
        "toggle only appears when the shown dates overlap 10 December 1983 to "
        "31 December 2004."
    )
    st.markdown(
        "Adjusted charts show an **Adjusted lows** label and **— adjusted** in their "
        "title. Summary cards, rankings, event cards, and daily tables always show "
        "unadjusted readings."
    )
    st.markdown(
        "**Read-only explorer:** This web app displays prepared archive data and cannot be "
        "edited here; new observations are added separately by the maintainer."
    )

    d_last = daily["date"].max().date() if not daily.empty else None
    o_last = om["date"].max().date() if not om.empty else None
    render_metric_grid(
        [
            {
                "label": "Local records latest",
                "value": rc.format_uk_date(d_last) if d_last else "—",
                "subtext": "Garden weather station",
            },
            {
                "label": "Open-Meteo latest",
                "value": rc.format_uk_date(o_last) if o_last else "—",
                "subtext": "Historical reanalysis (Yatton grid)",
            },
        ],
        columns=2,
    )

    st.markdown("#### Known quirks and milestones")
    quirks = pd.DataFrame(
        [
            {
                "Period / date": "Jul–Sep 1981",
                "Note": (
                    "Copper rain gauge not yet recording; excluded from rainfall totals, "
                    "records, and dry spells."
                ),
            },
            {
                "Period / date": "2004–2005",
                "Note": (
                    "Step shift in night-time minimums (~−2.0 °C) and surge in trace days "
                    "(likely screen or gauge change)."
                ),
            },
            {
                "Period / date": "Holiday spans",
                "Note": (
                    "Repeat=TRUE anchor rows hold combined multi-day max/min and are "
                    "excluded from single-day averages."
                ),
            },
            {
                "Period / date": "~2017",
                "Note": (
                    "Open-Meteo transitioned from ERA5 (~25 km) to IFS (~9 km) "
                    "grid resolution."
                ),
            },
        ]
    )
    st.dataframe(quirks, hide_index=True, **_stretch_kwargs(st.dataframe))

    st.markdown(
        f"**Data attribution:** {OPEN_METEO_ATTRIBUTION_MD} "
        "(free non-commercial Historical Weather API). Open-Meteo's archive blend "
        "incorporates ERA5 reanalysis (through 2016) and ECMWF IFS data (from 2017 onwards). "
        "Contains modified Copernicus Climate Change Service information 1940–2026; neither "
        "the European Commission nor ECMWF is responsible for any use made of the data. "
        "© 2017–2026 European Centre for Medium-Range Weather Forecasts (ECMWF), source: "
        "[www.ecmwf.int](https://www.ecmwf.int/) "
        f"([CC BY 4.0]({CC_BY_4_URL}); ECMWF accepts no liability for any use made of the data). "
        "In this explorer, API responses are normalised to GMT/UTC sunrise/sunset and hour "
        "durations, clipped to 1981–2026, aggregated into monthly and annual summaries and "
        "anomalies, converted to imperial units when selected, averaged as midrange for "
        "record-breaking trend comparisons, and used as a timing guide for modelled away spans "
        "and pre-2005 night-time low adjustments. Open-Meteo does not endorse this explorer."
    )

    st.markdown("#### General user guide")
    with st.expander("Read the general user guide", expanded=False):
        guide_text = _load_user_guide()
        if guide_text:
            st.markdown(guide_text)
        else:
            st.info("The general user guide is currently unavailable.")


def main() -> None:
    st.set_page_config(
        page_title="Yatton weather explorer",
        layout="wide",
        initial_sidebar_state="collapsed",
    )
    st.markdown(APP_CSS, unsafe_allow_html=True)

    paths = ss.DataPaths()
    missing = [str(p) for p in (paths.local_daily, paths.local_monthly) if not p.is_file()]
    if missing:
        st.error(
            f"Required dataset(s) not found: {', '.join(missing)}. "
            "Run scripts/run_pipeline.py first."
        )
        return

    data = load_all_datasets(paths)
    daily = data["daily"]
    filled = data["filled"]
    modelled = data.get("modelled")
    monthly = data["monthly"]
    om = data["om"]
    orig = data["orig"]
    notes = data["notes"]

    if daily.empty or daily["date"].dropna().empty:
        st.error(
            "Dataset data/local/local_daily.csv contains no valid dated rows. "
            "Run scripts/run_pipeline.py first."
        )
        return

    min_date = daily["date"].min().date()
    max_date = daily["date"].max().date()
    _init_state(min_date, max_date)

    # Compact top header (no sidebar)
    st.markdown('<div class="app-eyebrow">Yatton, North Somerset</div>', unsafe_allow_html=True)
    st.markdown('<div class="app-title">Yatton weather explorer</div>', unsafe_allow_html=True)

    h1, h2, h3 = st.columns([2.2, 1.0, 1.2])
    with h1:
        st.markdown(
            f'<div class="app-subtitle">Local records · Jul 1981 to '
            f"{rc.format_uk_date(max_date)}</div>",
            unsafe_allow_html=True,
        )
    with h2:
        use_modelled_gaps = st.toggle("Model gaps", value=False, key="global_model_gaps")
    homogenised = data.get("homogenised")
    homog_params = data.get("homog_params")
    has_homog_data = homogenised is not None and not homogenised.empty
    with h3:
        unit_choice = st.radio(
            "Units",
            ["°C · mm", "°F · in"],
            horizontal=True,
            label_visibility="collapsed",
            key="global_units",
        )
    imperial = unit_choice == "°F · in"

    nav_default = st.session_state.get("active_view", "Overview")
    if nav_default not in NAV_VIEWS:
        nav_default = "Overview"
        st.session_state["active_view"] = nav_default
    if hasattr(st, "segmented_control"):
        st.session_state["nav_pills"] = nav_default
        st.segmented_control(
            "View",
            list(NAV_VIEWS),
            label_visibility="collapsed",
            key="nav_pills",
            on_change=_on_nav_change,
            args=("nav_pills",),
        )
    else:
        st.session_state["nav_pills_radio"] = nav_default
        st.radio(
            "View",
            list(NAV_VIEWS),
            horizontal=True,
            label_visibility="collapsed",
            key="nav_pills_radio",
            on_change=_on_nav_change,
            args=("nav_pills_radio",),
        )

    if use_modelled_gaps:
        render_warning_callout(MODEL_GAPS_ON_NOTICE)

    cache_keys = data.get("_cache_keys")
    if cache_keys is not None:
        derived = _cached_derived_frames(
            cache_keys,
            use_modelled_gaps,
            daily,
            filled,
            modelled,
            homogenised,
            monthly,
            om,
            homog_params,
        )
        merged = derived["merged"]
        homog_merged = derived["homog_merged"]
        homog_observed = derived["homog_observed"]
        homog_monthly = derived["homog_monthly"]
    else:
        merged = ss.build_merged_daily(
            daily,
            filled,
            om,
            modelled_df=modelled,
            use_modelled_gaps=use_modelled_gaps,
        )
        homog_merged = None
        homog_observed = None
        homog_monthly = None
        if has_homog_data:
            homog_merged = ss.build_homogenised_daily_overlay(
                merged,
                homogenised,
                om_df=om,
                homog_params=homog_params,
                use_modelled_gaps=use_modelled_gaps,
            )
            homog_observed = ss.build_homogenised_daily_overlay(
                daily,
                homogenised,
                use_modelled_gaps=False,
            )
            homog_monthly = ss.build_homogenised_monthly(homog_observed, monthly)
    active = st.session_state["active_view"]

    if active == "Overview":
        _render_overview(
            merged,
            monthly,
            min_date,
            max_date,
            imperial,
            use_modelled_gaps,
            homog_merged=homog_merged,
            has_homog_data=has_homog_data,
        )
    elif active == "Year":
        _render_year(
            merged,
            monthly,
            max_date,
            imperial,
            use_modelled_gaps,
            homog_merged=homog_merged,
            has_homog_data=has_homog_data,
        )
    elif active == "Month":
        _render_month(
            merged,
            monthly,
            max_date,
            imperial,
            use_modelled_gaps,
            homog_merged=homog_merged,
            has_homog_data=has_homog_data,
        )
    elif active == "Day":
        _render_day(
            merged,
            orig,
            notes,
            min_date,
            max_date,
            imperial,
            use_modelled_gaps,
            homog_merged=homog_merged,
            has_homog_data=has_homog_data,
        )
    elif active == "Heatmaps":
        _render_heatmaps(
            merged,
            monthly,
            om,
            imperial,
            use_modelled_gaps,
            homog_merged=homog_merged,
            homog_monthly=homog_monthly,
            has_homog_data=has_homog_data,
        )
    elif active == "Trends":
        _render_trends(
            merged,
            monthly,
            om,
            notes,
            imperial,
            use_modelled_gaps,
            observed_daily=daily,
            homog_merged=homog_merged,
            homog_observed=homog_observed,
            homog_monthly=homog_monthly,
            has_homog_data=has_homog_data,
        )
    elif active == "Events":
        _render_stories(merged, imperial, use_modelled_gaps)
    else:
        _render_about(daily, om)

    st.markdown(
        '<div class="footer-provenance">'
        "Local records (observed 1981–present) · "
        f"Parallel context: {OPEN_METEO_ATTRIBUTION_HTML} · "
        "Read-only explorer"
        "</div>",
        unsafe_allow_html=True,
    )


if __name__ == "__main__":
    main()
