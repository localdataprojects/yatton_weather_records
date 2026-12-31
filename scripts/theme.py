#!/usr/bin/env python3
# Shared visual theme, colour scales, print-safe overrides, and ReportLab primitives for exports.
"""Shared visual theme for Yatton weather exports.

Cleanly split into two layers:

1. **Shared / renderer-agnostic layer** (pure Python, standard library only):
   Canonical hex colour palette, wind-rose bins (km/h) and colours, colour-scale
   stop tables and pure-Python interpolation helpers, print-safe overrides, font
   discovery, and structured weather icon metadata. Safe to import from
   ``export_social.py`` or ``export_data.py`` even when ReportLab is not
   installed.

2. **ReportLab drawing layer** (guarded optional import):
   ReportLab ``Color`` constants, font registration and text-measurement helpers,
   flat-panel and banner primitives, minimalist vector weather and astronomy
   icons, and circular wind-direction badges.
"""

from __future__ import annotations

import contextlib
import contextvars
import math
from dataclasses import dataclass
from pathlib import Path

__all__ = [
    # Pure-Python palette and wind bins
    "HEX_PAPER",
    "HEX_TINT",
    "HEX_BORDER",
    "HEX_HAIRLINE",
    "HEX_FOLD_MARK",
    "HEX_BLUE",
    "HEX_BLUE_SOFT",
    "HEX_BLUE_DROP",
    "HEX_BLUE_DARK",
    "HEX_YELLOW",
    "HEX_YELLOW_TEXT",
    "HEX_YELLOW_LINE",
    "HEX_INK",
    "HEX_TEXT",
    "HEX_MUTED",
    "HEX_SUBTLE",
    "HEX_ICON_GREY",
    "HEX_WARM_BAR",
    "HEX_WARM_DARK",
    "HEX_WIND",
    "PALETTE",
    "WIND_BINS",
    "WIND_BIN_LABELS",
    "WIND_BIN_HEX",
    "WIND_MEAN_BINS",
    "WIND_MEAN_BIN_LABELS",
    # Pure-Python colour-scale stops and helpers
    "TEMP_COLOR_STOPS",
    "PRECIP_DRY_HEX",
    "PRECIP_LIGHT_STOPS",
    "PRECIP_HEAVY_STOPS",
    "PRECIP_LEGEND_STOPS",
    "STRIPE_COLOR_STOPS",
    "PRESSURE_COLOR_STOPS",
    "DAYLIGHT_COLOR_STOPS",
    "CLOUD_COLOR_STOPS",
    "PRINT_SAFE_PALETTE_OVERRIDES",
    "PRINT_SAFE_STROKE_WIDTHS",
    "PRINT_SAFE_DAYLIGHT_COLOR_STOPS",
    "PRINT_SAFE_CLOUD_COLOR_STOPS",
    "PRINT_SAFE_LIMITS",
    "get_palette",
    "hex_to_rgb",
    "hex_to_rgb_unit",
    "rgb_unit_to_hex",
    "interp_stops_rgb_unit",
    "interp_stops_hex",
    "temp_color_rgb_unit",
    "temp_color_hex",
    "precip_color_rgb_unit",
    "precip_color_hex",
    "stripe_color_rgb_unit",
    "stripe_color_hex",
    "pressure_color_rgb_unit",
    "pressure_color_hex",
    "daylight_color_rgb_unit",
    "daylight_color_hex",
    # Shared typography, stroke, and font discovery
    "MIN_PRINT_FONT_PT",
    "TYPE_SCALE",
    "STROKE_WIDTHS",
    "FONT_CANDIDATES",
    "resolve_font_path",
    # Shared weather and astronomy icon definitions
    "WEATHER_ICON_KEYS",
    "WEATHER_ICONS",
    "ASTRONOMY_ICON_KEYS",
    "ASTRONOMY_ICONS",
    # ReportLab layer availability and helpers
    "HAS_REPORTLAB",
    "rl_color",
    "C_PAPER",
    "C_TINT",
    "C_BORDER",
    "C_HAIRLINE",
    "C_FOLD_MARK",
    "C_PRECIP_DRY",
    "C_BLUE",
    "C_BLUE_SOFT",
    "C_BLUE_DROP",
    "C_BLUE_DARK",
    "C_YELLOW",
    "C_YELLOW_TEXT",
    "C_YELLOW_LINE",
    "C_INK",
    "C_TEXT",
    "C_MUTED",
    "C_SUBTLE",
    "C_ICON_GREY",
    "C_WARM_BAR",
    "C_WARM_DARK",
    "C_WIND",
    "WIND_BIN_COLORS",
    "ReportTheme",
    "active_print_safe",
    "print_safe_context",
    "get_report_theme",
    "interp_stops",
    "temp_color",
    "precip_color",
    "stripe_color",
    "pressure_color",
    "daylight_color",
    "register_fonts",
    "font",
    "fit_font_size",
    "wrap_lines",
    "flat_rect",
    "measure_forecast_banner_height",
    "draw_forecast_banner",
    "draw_sun_glyph",
    "draw_cloud_shape",
    "draw_raindrop",
    "draw_weather_icon",
    "draw_astronomy_icon",
    "draw_wind_badge",
]

# ===========================================================================
# Section A: Shared / renderer-agnostic layer (standard library only)
# ===========================================================================

# Flat cerulean-and-yellow weather palette (light, crisp, low ink on white).
HEX_PAPER = "#FFFFFF"
HEX_TINT = "#F5F7F9"  # Subtle cool-grey zebra / panel tint
HEX_BORDER = "#D2D7DC"  # Outer tile and chart frame border
HEX_HAIRLINE = "#E6E8EA"  # Thin internal dividers
HEX_FOLD_MARK = "#B8C0CC"

HEX_BLUE = "#067EB3"  # Primary cerulean header banner
HEX_BLUE_SOFT = "#DCEEF7"  # Light banner subtitle / 10th-90th band
HEX_BLUE_DROP = "#5898D7"  # Minimalist raindrop and secondary rain
HEX_BLUE_DARK = "#0A496B"  # Heavy rain endpoint / featured cool bar

HEX_YELLOW = "#FEDB00"  # Sunshine accent bar and sun rays
HEX_YELLOW_TEXT = "#9E7700"  # Legible gold for small text on white
HEX_YELLOW_LINE = "#D9A600"  # Accent line / highlight stroke

HEX_INK = "#202224"  # Heavy primary values and wind badges
HEX_TEXT = "#35393D"  # Body text
HEX_MUTED = "#5E646A"  # Secondary labels and deltas
HEX_SUBTLE = "#7E848A"  # Axis ticks and micro notes
HEX_ICON_GREY = "#7D8389"  # Crisp print-weight cloud outlines

HEX_WARM_BAR = "#DC4E3C"  # Above-baseline temperature anomaly
HEX_WARM_DARK = "#A92A22"  # Featured warm bar
HEX_WIND = "#2E7D82"  # Muted teal accent for wind KPIs

PALETTE: dict[str, str] = {
    "paper": HEX_PAPER,
    "tint": HEX_TINT,
    "border": HEX_BORDER,
    "hairline": HEX_HAIRLINE,
    "fold_mark": HEX_FOLD_MARK,
    "blue": HEX_BLUE,
    "blue_soft": HEX_BLUE_SOFT,
    "blue_drop": HEX_BLUE_DROP,
    "blue_dark": HEX_BLUE_DARK,
    "yellow": HEX_YELLOW,
    "yellow_text": HEX_YELLOW_TEXT,
    "yellow_line": HEX_YELLOW_LINE,
    "ink": HEX_INK,
    "text": HEX_TEXT,
    "muted": HEX_MUTED,
    "subtle": HEX_SUBTLE,
    "icon_grey": HEX_ICON_GREY,
    "warm_bar": HEX_WARM_BAR,
    "warm_dark": HEX_WARM_DARK,
    "wind": HEX_WIND,
}

# Wind-rose gust-speed bins (km/h).
WIND_BINS: list[float] = [-0.001, 25.0, 40.0, 55.0, 75.0, float("inf")]
WIND_BIN_LABELS: list[str] = ["0–25", "25–40", "40–55", "55–75", "75+"]
WIND_BIN_HEX: list[str] = [
    "#8AC6E6",
    "#067EB3",
    "#FEDB00",
    "#E67948",
    "#B82E26",
]

# Mean daily wind-speed bins (km/h; shares WIND_BIN_HEX / WIND_BIN_COLORS).
WIND_MEAN_BINS: list[float] = [-0.001, 10.0, 20.0, 30.0, 40.0, float("inf")]
WIND_MEAN_BIN_LABELS: list[str] = ["0–10", "10–20", "20–30", "30–40", "40+"]

# Colour-scale stop tables and pure-Python interpolation helpers.
TEMP_COLOR_STOPS: list[tuple[float, str]] = [
    (0.00, "#0A5A88"),
    (0.22, "#4EA0CE"),
    (0.42, "#C9E4F2"),
    (0.54, "#F5F7F8"),
    (0.68, "#F9E07F"),
    (0.84, "#E67948"),
    (1.00, "#B82E26"),
]

PRECIP_DRY_HEX = "#F5F6F8"
PRECIP_LIGHT_STOPS: list[tuple[float, str]] = [
    (0.0, "#E6F2FA"),
    (1.0, "#BCDDF2"),
]
PRECIP_HEAVY_STOPS: list[tuple[float, str]] = [
    (0.00, "#9ED0EC"),
    (0.28, "#5898D7"),
    (0.62, "#067EB3"),
    (1.00, "#0A496B"),
]
PRECIP_LEGEND_STOPS: list[tuple[float, str]] = [
    (0.00, "#E6F2FA"),
    (0.18, "#9ED0EC"),
    (0.45, "#5898D7"),
    (0.72, "#067EB3"),
    (1.00, "#0A496B"),
]

STRIPE_COLOR_STOPS: list[tuple[float, str]] = [
    (-1.0, "#066699"),
    (-0.5, "#60B0D8"),
    (0.0, "#F2F4F6"),
    (0.5, "#E88264"),
    (1.0, "#C03128"),
]

PRESSURE_COLOR_STOPS: list[tuple[float, str]] = [
    (0.00, "#4B3F72"),
    (0.25, "#8E84B8"),
    (0.50, "#F5F6F8"),
    (0.75, "#E8B84B"),
    (1.00, "#B07A00"),
]

DAYLIGHT_COLOR_STOPS: list[tuple[float, str]] = [
    (0.00, "#2C4257"),
    (0.30, "#6E98BA"),
    (0.55, "#DCEEF7"),
    (0.80, "#FFE96B"),
    (1.00, "#FEDB00"),
]

CLOUD_COLOR_STOPS: list[tuple[float, str]] = [
    (0.0, HEX_BLUE_SOFT),
    (0.5, HEX_BORDER),
    (1.0, HEX_INK),
]

# Print-safe overrides (activated via --print-safe; default output unchanged).
PRINT_SAFE_PALETTE_OVERRIDES: dict[str, str] = {
    "border": "#A8B2BC",  # Crisper tile and chart frame border on paper
    "hairline": "#C5CCD4",  # Visible faint chart gridlines on uncoated paper
    "yellow": "#C89200",  # Richer golden amber for bars and accents
    "yellow_text": "#7A5E00",  # Dark ochre/amber-brown text on white
    "yellow_line": "#B88200",  # Darker gold for highlight lines
    "pct_band": "#BDDDF0",  # Slightly deeper 10th-90th percentile shaded band
    "muted": "#4A525A",  # Mid-dark charcoal secondary text
    "subtle": "#4A5560",  # Mid-dark charcoal axis ticks and footnotes
    "icon_grey": "#555C63",  # Crisper print-weight cloud outlines
}

PRINT_SAFE_STROKE_WIDTHS: dict[str, float] = {
    "hairline": 0.6,
    "border": 0.6,
    "divider": 1.4,
}

PRINT_SAFE_DAYLIGHT_COLOR_STOPS: list[tuple[float, str]] = [
    (0.00, "#3D5870"),
    (0.30, "#6E98BA"),
    (0.55, "#DCEEF7"),
    (0.80, "#F2CF4B"),
    (1.00, "#C89200"),
]

PRINT_SAFE_CLOUD_COLOR_STOPS: list[tuple[float, str]] = [
    (0.0, HEX_BLUE_SOFT),
    (0.5, "#BCC4CC"),
    (1.0, "#2D3740"),
]

PRINT_SAFE_LIMITS: dict[str, float] = {
    "min_hairline_pt": 0.6,
    "min_label_pt": 7.0,
    "compact_label_pt": 7.5,
    "sun_curve_min_width_pt": 1.5,
    "footer_text_y_mm": 10.8,
    "footer_rule_y_mm": 13.8,
}


def get_palette(print_safe: bool = False) -> dict[str, str]:
    """Return a copy of the hex palette, applying print-safe overrides when enabled."""
    out = dict(PALETTE)
    out.setdefault("pct_band", HEX_BLUE_SOFT)
    if print_safe:
        out.update(PRINT_SAFE_PALETTE_OVERRIDES)
    return out


def hex_to_rgb(hx: str) -> tuple[int, int, int]:
    """Convert a ``#RRGGBB`` hex colour string to a 0–255 RGB tuple."""
    hx = hx.lstrip("#")
    return (int(hx[0:2], 16), int(hx[2:4], 16), int(hx[4:6], 16))


def hex_to_rgb_unit(hx: str) -> tuple[float, float, float]:
    """Convert a ``#RRGGBB`` hex colour string to a 0.0–1.0 RGB tuple."""
    hx = hx.lstrip("#")
    return (
        int(hx[0:2], 16) / 255.0,
        int(hx[2:4], 16) / 255.0,
        int(hx[4:6], 16) / 255.0,
    )


def rgb_unit_to_hex(rgb: tuple[float, float, float]) -> str:
    """Convert a 0.0–1.0 RGB tuple to an uppercase ``#RRGGBB`` hex string."""
    if any(math.isnan(ch) for ch in rgb):
        raise ValueError("RGB channels must not be NaN")
    r = int(round(max(0.0, min(1.0, rgb[0])) * 255.0))
    g = int(round(max(0.0, min(1.0, rgb[1])) * 255.0))
    b = int(round(max(0.0, min(1.0, rgb[2])) * 255.0))
    return f"#{r:02X}{g:02X}{b:02X}"


def interp_stops_rgb_unit(
    value: float, stops: list[tuple[float, str]]
) -> tuple[float, float, float]:
    """Linearly interpolate a value across ``(stop, hex)`` pairs in 0.0–1.0 RGB."""
    if not stops:
        raise ValueError("stops must not be empty")
    if math.isnan(value):
        return hex_to_rgb_unit(HEX_TINT)
    if value <= stops[0][0]:
        return hex_to_rgb_unit(stops[0][1])
    if value >= stops[-1][0]:
        return hex_to_rgb_unit(stops[-1][1])
    for (v0, c0), (v1, c1) in zip(stops[:-1], stops[1:]):
        if v0 <= value <= v1:
            t = 0.0 if v1 == v0 else (value - v0) / (v1 - v0)
            r0, g0, b0 = hex_to_rgb_unit(c0)
            r1, g1, b1 = hex_to_rgb_unit(c1)
            return (
                r0 + (r1 - r0) * t,
                g0 + (g1 - g0) * t,
                b0 + (b1 - b0) * t,
            )
    return hex_to_rgb_unit(stops[-1][1])


def interp_stops_hex(value: float, stops: list[tuple[float, str]]) -> str:
    """Linearly interpolate a value across ``(stop, hex)`` pairs, returning hex."""
    return rgb_unit_to_hex(interp_stops_rgb_unit(value, stops))


def temp_color_rgb_unit(val: float, t_min: float, t_max: float) -> tuple[float, float, float]:
    """Light-theme diverging temperature colour (0.0–1.0 RGB)."""
    if math.isnan(val) or math.isnan(t_min) or math.isnan(t_max):
        return hex_to_rgb_unit(HEX_TINT)
    norm = 0.5 if t_max <= t_min else (val - t_min) / (t_max - t_min)
    if math.isnan(norm):
        return hex_to_rgb_unit(HEX_TINT)
    norm = max(0.0, min(1.0, norm))
    return interp_stops_rgb_unit(norm, TEMP_COLOR_STOPS)


def temp_color_hex(val: float, t_min: float, t_max: float) -> str:
    """Light-theme diverging temperature colour (hex)."""
    return rgb_unit_to_hex(temp_color_rgb_unit(val, t_min, t_max))


def precip_color_rgb_unit(val: float, cap_mm: float) -> tuple[float, float, float]:
    """Light-theme rainfall colour (0.0–1.0 RGB): dry stays crisp off-white."""
    if math.isnan(val) or math.isnan(cap_mm):
        return hex_to_rgb_unit(HEX_TINT)
    if val <= 0.0:
        return hex_to_rgb_unit(PRECIP_DRY_HEX)
    if val < 1.0:
        return interp_stops_rgb_unit(val, PRECIP_LIGHT_STOPS)
    denom = max(1.0, cap_mm - 1.0)
    ratio = 1.0 if math.isinf(val) else min(1.0, (val - 1.0) / denom)
    if math.isnan(ratio):
        return hex_to_rgb_unit(HEX_TINT)
    return interp_stops_rgb_unit(ratio, PRECIP_HEAVY_STOPS)


def precip_color_hex(val: float, cap_mm: float) -> str:
    """Light-theme rainfall colour (hex): dry stays crisp off-white."""
    return rgb_unit_to_hex(precip_color_rgb_unit(val, cap_mm))


def stripe_color_rgb_unit(anomaly: float, max_abs: float) -> tuple[float, float, float]:
    """Diverging temperature-anomaly stripe colour (0.0–1.0 RGB)."""
    if math.isnan(anomaly) or math.isnan(max_abs):
        return hex_to_rgb_unit(HEX_TINT)
    norm = 0.0 if max_abs <= 0 else max(-1.0, min(1.0, anomaly / max_abs))
    if math.isnan(norm):
        return hex_to_rgb_unit(HEX_TINT)
    return interp_stops_rgb_unit(norm, STRIPE_COLOR_STOPS)


def stripe_color_hex(anomaly: float, max_abs: float) -> str:
    """Diverging temperature-anomaly stripe colour (hex)."""
    return rgb_unit_to_hex(stripe_color_rgb_unit(anomaly, max_abs))


def pressure_color_rgb_unit(val: float, p_min: float, p_max: float) -> tuple[float, float, float]:
    """Diverging surface-pressure colour (0.0–1.0 RGB): low indigo to high gold."""
    if math.isnan(val) or math.isnan(p_min) or math.isnan(p_max):
        return hex_to_rgb_unit(HEX_TINT)
    norm = 0.5 if p_max <= p_min else (val - p_min) / (p_max - p_min)
    if math.isnan(norm):
        return hex_to_rgb_unit(HEX_TINT)
    norm = max(0.0, min(1.0, norm))
    return interp_stops_rgb_unit(norm, PRESSURE_COLOR_STOPS)


def pressure_color_hex(val: float, p_min: float, p_max: float) -> str:
    """Diverging surface-pressure colour (hex): low indigo to high gold."""
    return rgb_unit_to_hex(pressure_color_rgb_unit(val, p_min, p_max))


def daylight_color_rgb_unit(
    hours: float,
    h_min: float = 6.0,
    h_max: float = 18.0,
    *,
    print_safe: bool = False,
) -> tuple[float, float, float]:
    """Sequential daylight-duration colour (0.0–1.0 RGB)."""
    if math.isnan(hours) or math.isnan(h_min) or math.isnan(h_max):
        return hex_to_rgb_unit(HEX_TINT)
    norm = 0.5 if h_max <= h_min else (hours - h_min) / (h_max - h_min)
    if math.isnan(norm):
        return hex_to_rgb_unit(HEX_TINT)
    norm = max(0.0, min(1.0, norm))
    stops = PRINT_SAFE_DAYLIGHT_COLOR_STOPS if print_safe else DAYLIGHT_COLOR_STOPS
    return interp_stops_rgb_unit(norm, stops)


def daylight_color_hex(
    hours: float,
    h_min: float = 6.0,
    h_max: float = 18.0,
    *,
    print_safe: bool = False,
) -> str:
    """Sequential daylight-duration colour (hex)."""
    return rgb_unit_to_hex(daylight_color_rgb_unit(hours, h_min, h_max, print_safe=print_safe))


# Semantic print typography and stroke tokens (points).
MIN_PRINT_FONT_PT: float = 8.0

TYPE_SCALE: dict[str, float] = {
    "display": 28.0,
    "banner": 15.0,
    "heading": 13.5,
    "subheading": 11.5,
    "body": 9.5,
    "caption": 8.5,
    "footnote": 8.0,
}

STROKE_WIDTHS: dict[str, float] = {
    "hairline": 0.45,
    "border": 0.5,
    "divider": 1.4,
}

# Shared font discovery (prefers DejaVu Sans, then Liberation, then Noto).
FONT_CANDIDATES: dict[str, tuple[str, ...]] = {
    "sans": (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
    ),
    "sans_bold": (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
    ),
    "sans_italic": (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Oblique.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Italic.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Italic.ttf",
    ),
}


def resolve_font_path(
    style: str = "sans",
    candidates: dict[str, tuple[str, ...]] | None = None,
) -> str | None:
    """Return the first existing TTF path for ``style``, or ``None`` if unavailable."""
    table = FONT_CANDIDATES if candidates is None else candidates
    for path in table.get(style, ()):
        if Path(path).exists():
            return path
    return None


# Canonical minimalist weather icon definitions.
WEATHER_ICON_KEYS: tuple[str, ...] = (
    "sun",
    "partly_cloudy",
    "cloud",
    "fog",
    "drizzle",
    "rain",
    "snow",
    "thunder",
)

WEATHER_ICONS: dict[str, dict[str, str]] = {
    "sun": {
        "label": "Sunny",
        "phrase": "plenty of sunshine",
        "accent": "yellow",
        "stroke": "yellow_line",
    },
    "partly_cloudy": {
        "label": "Partly cloudy",
        "phrase": "sunny intervals",
        "accent": "yellow",
        "stroke": "icon_grey",
    },
    "cloud": {
        "label": "Cloudy",
        "phrase": "mainly cloudy skies",
        "accent": "icon_grey",
        "stroke": "ink",
    },
    "fog": {
        "label": "Fog",
        "phrase": "misty periods",
        "accent": "icon_grey",
        "stroke": "icon_grey",
    },
    "drizzle": {
        "label": "Drizzle",
        "phrase": "light showers",
        "accent": "blue_drop",
        "stroke": "icon_grey",
    },
    "rain": {
        "label": "Rain",
        "phrase": "frequent rain",
        "accent": "blue",
        "stroke": "ink",
    },
    "snow": {
        "label": "Snow",
        "phrase": "wintry spells",
        "accent": "blue_drop",
        "stroke": "icon_grey",
    },
    "thunder": {
        "label": "Thunder",
        "phrase": "occasional thunder",
        "accent": "yellow",
        "stroke": "ink",
    },
}

ASTRONOMY_ICON_KEYS: tuple[str, ...] = (
    "sunrise",
    "sunset",
    "daylight",
)

ASTRONOMY_ICONS: dict[str, dict[str, str]] = {
    "sunrise": {
        "label": "Sunrise",
        "accent": "yellow",
        "stroke": "yellow_line",
    },
    "sunset": {
        "label": "Sunset",
        "accent": "warm_bar",
        "stroke": "yellow_line",
    },
    "daylight": {
        "label": "Daylight",
        "accent": "yellow",
        "stroke": "blue",
    },
}


# ===========================================================================
# Section B: ReportLab drawing layer (guarded optional import)
# ===========================================================================
try:
    from reportlab.lib import colors
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen import canvas

    HAS_REPORTLAB = True
except ImportError:  # pragma: no cover - verified via import-isolation tests
    colors = None  # type: ignore[assignment]
    mm = 72.0 / 25.4
    pdfmetrics = None  # type: ignore[assignment]
    TTFont = None  # type: ignore[assignment]
    canvas = None  # type: ignore[assignment]
    HAS_REPORTLAB = False


def _require_reportlab() -> None:
    if not HAS_REPORTLAB:
        raise ImportError("ReportLab is required for PDF drawing helpers in scripts/theme.py.")


def _is_missing(val: object) -> bool:
    """Return True if ``val`` is None, non-numeric, NaN, or infinite."""
    if val is None or isinstance(val, bool):
        return True
    try:
        return not math.isfinite(float(val))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return True


def rl_color(hx: str):
    """Convert a hex string into a ReportLab ``Color``."""
    _require_reportlab()
    return colors.HexColor(hx)


if HAS_REPORTLAB:
    C_PAPER = colors.HexColor(HEX_PAPER)
    C_TINT = colors.HexColor(HEX_TINT)
    C_BORDER = colors.HexColor(HEX_BORDER)
    C_HAIRLINE = colors.HexColor(HEX_HAIRLINE)
    C_FOLD_MARK = colors.HexColor(HEX_FOLD_MARK)
    C_PRECIP_DRY = colors.HexColor(PRECIP_DRY_HEX)
    C_BLUE = colors.HexColor(HEX_BLUE)
    C_BLUE_SOFT = colors.HexColor(HEX_BLUE_SOFT)
    C_BLUE_DROP = colors.HexColor(HEX_BLUE_DROP)
    C_BLUE_DARK = colors.HexColor(HEX_BLUE_DARK)
    C_YELLOW = colors.HexColor(HEX_YELLOW)
    C_YELLOW_TEXT = colors.HexColor(HEX_YELLOW_TEXT)
    C_YELLOW_LINE = colors.HexColor(HEX_YELLOW_LINE)
    C_INK = colors.HexColor(HEX_INK)
    C_TEXT = colors.HexColor(HEX_TEXT)
    C_MUTED = colors.HexColor(HEX_MUTED)
    C_SUBTLE = colors.HexColor(HEX_SUBTLE)
    C_ICON_GREY = colors.HexColor(HEX_ICON_GREY)
    C_WARM_BAR = colors.HexColor(HEX_WARM_BAR)
    C_WARM_DARK = colors.HexColor(HEX_WARM_DARK)
    C_WIND = colors.HexColor(HEX_WIND)
    WIND_BIN_COLORS = [colors.HexColor(h) for h in WIND_BIN_HEX]
else:  # pragma: no cover - verified via import-isolation tests
    C_PAPER = None
    C_TINT = None
    C_BORDER = None
    C_HAIRLINE = None
    C_FOLD_MARK = None
    C_PRECIP_DRY = None
    C_BLUE = None
    C_BLUE_SOFT = None
    C_BLUE_DROP = None
    C_BLUE_DARK = None
    C_YELLOW = None
    C_YELLOW_TEXT = None
    C_YELLOW_LINE = None
    C_INK = None
    C_TEXT = None
    C_MUTED = None
    C_SUBTLE = None
    C_ICON_GREY = None
    C_WARM_BAR = None
    C_WARM_DARK = None
    C_WIND = None
    WIND_BIN_COLORS = []


_PRINT_SAFE_VAR: contextvars.ContextVar[bool] = contextvars.ContextVar(
    "yatton_theme_print_safe", default=False
)


def active_print_safe() -> bool:
    """Return True when rendering inside a print-safe theme context."""
    return _PRINT_SAFE_VAR.get()


@contextlib.contextmanager
def print_safe_context(enabled: bool):
    """Temporarily activate print-safe theme overrides for the current context."""
    token = _PRINT_SAFE_VAR.set(bool(enabled))
    try:
        yield
    finally:
        _PRINT_SAFE_VAR.reset(token)


@dataclass(frozen=True)
class ReportTheme:
    """Resolved palette, stroke, stop-table, and layout tokens for report rendering."""

    print_safe: bool
    border: object
    hairline: object
    yellow: object
    yellow_text: object
    yellow_line: object
    pct_band: object
    muted: object
    subtle: object
    icon_grey: object
    stroke_hairline: float
    stroke_border: float
    stroke_divider: float
    daylight_stops: list[tuple[float, str]]
    cloud_stops: list[tuple[float, str]]
    min_hairline_pt: float
    compact_label_pt: float | None
    sun_curve_min_width_pt: float | None
    footer_text_y_mm: float
    footer_rule_y_mm: float


_DEFAULT_REPORT_THEME: ReportTheme | None = None
_PRINT_SAFE_REPORT_THEME: ReportTheme | None = None


def get_report_theme(print_safe: bool | None = None) -> ReportTheme:
    """Return the active :class:`ReportTheme` (default screen theme or print-safe)."""
    _require_reportlab()
    global _DEFAULT_REPORT_THEME, _PRINT_SAFE_REPORT_THEME
    use_ps = active_print_safe() if print_safe is None else bool(print_safe)
    if use_ps:
        if _PRINT_SAFE_REPORT_THEME is None:
            ov = PRINT_SAFE_PALETTE_OVERRIDES
            _PRINT_SAFE_REPORT_THEME = ReportTheme(
                print_safe=True,
                border=colors.HexColor(ov["border"]),
                hairline=colors.HexColor(ov["hairline"]),
                yellow=colors.HexColor(ov["yellow"]),
                yellow_text=colors.HexColor(ov["yellow_text"]),
                yellow_line=colors.HexColor(ov["yellow_line"]),
                pct_band=colors.HexColor(ov["pct_band"]),
                muted=colors.HexColor(ov["muted"]),
                subtle=colors.HexColor(ov["subtle"]),
                icon_grey=colors.HexColor(ov["icon_grey"]),
                stroke_hairline=PRINT_SAFE_STROKE_WIDTHS["hairline"],
                stroke_border=PRINT_SAFE_STROKE_WIDTHS["border"],
                stroke_divider=PRINT_SAFE_STROKE_WIDTHS["divider"],
                daylight_stops=PRINT_SAFE_DAYLIGHT_COLOR_STOPS,
                cloud_stops=PRINT_SAFE_CLOUD_COLOR_STOPS,
                min_hairline_pt=PRINT_SAFE_LIMITS["min_hairline_pt"],
                compact_label_pt=PRINT_SAFE_LIMITS["compact_label_pt"],
                sun_curve_min_width_pt=PRINT_SAFE_LIMITS["sun_curve_min_width_pt"],
                footer_text_y_mm=PRINT_SAFE_LIMITS["footer_text_y_mm"],
                footer_rule_y_mm=PRINT_SAFE_LIMITS["footer_rule_y_mm"],
            )
        return _PRINT_SAFE_REPORT_THEME
    if _DEFAULT_REPORT_THEME is None:
        _DEFAULT_REPORT_THEME = ReportTheme(
            print_safe=False,
            border=C_BORDER,
            hairline=C_HAIRLINE,
            yellow=C_YELLOW,
            yellow_text=C_YELLOW_TEXT,
            yellow_line=C_YELLOW_LINE,
            pct_band=C_BLUE_SOFT,
            muted=C_MUTED,
            subtle=C_SUBTLE,
            icon_grey=C_ICON_GREY,
            stroke_hairline=STROKE_WIDTHS["hairline"],
            stroke_border=STROKE_WIDTHS["border"],
            stroke_divider=STROKE_WIDTHS["divider"],
            daylight_stops=DAYLIGHT_COLOR_STOPS,
            cloud_stops=CLOUD_COLOR_STOPS,
            min_hairline_pt=0.0,
            compact_label_pt=None,
            sun_curve_min_width_pt=None,
            footer_text_y_mm=6.5,
            footer_rule_y_mm=10.5,
        )
    return _DEFAULT_REPORT_THEME


def interp_stops(value: float, stops: list[tuple[float, str]]):
    """Interpolate ``(stop, hex)`` pairs and return a ReportLab ``Color``."""
    _require_reportlab()
    return colors.Color(*interp_stops_rgb_unit(value, stops))


def temp_color(val: float, t_min: float, t_max: float):
    """Diverging temperature colour as a ReportLab ``Color``."""
    _require_reportlab()
    return colors.Color(*temp_color_rgb_unit(val, t_min, t_max))


def precip_color(val: float, cap_mm: float):
    """Rainfall colour as a ReportLab ``Color``."""
    _require_reportlab()
    return colors.Color(*precip_color_rgb_unit(val, cap_mm))


def stripe_color(anomaly: float, max_abs: float):
    """Temperature-anomaly stripe colour as a ReportLab ``Color``."""
    _require_reportlab()
    return colors.Color(*stripe_color_rgb_unit(anomaly, max_abs))


def pressure_color(val: float, p_min: float, p_max: float):
    """Diverging surface-pressure colour as a ReportLab ``Color``."""
    _require_reportlab()
    return colors.Color(*pressure_color_rgb_unit(val, p_min, p_max))


def daylight_color(hours: float, h_min: float = 6.0, h_max: float = 18.0):
    """Sequential daylight-duration colour as a ReportLab ``Color``."""
    _require_reportlab()
    return colors.Color(
        *daylight_color_rgb_unit(hours, h_min, h_max, print_safe=active_print_safe())
    )


# Font registration and text measurement helpers (ReportLab).
_FONT_MAP: dict[str, str] = {
    "sans": "Helvetica",
    "sans_bold": "Helvetica-Bold",
    "sans_italic": "Helvetica-Oblique",
}
_FONTS_REGISTERED = False


def register_fonts() -> None:
    """Register clean sans-serif TrueType fonts with ReportLab (idempotent)."""
    _require_reportlab()
    global _FONTS_REGISTERED
    if _FONTS_REGISTERED:
        return

    specs = (
        ("YattonSans", "sans"),
        ("YattonSansBold", "sans_bold"),
        ("YattonSansItalic", "sans_italic"),
    )
    for rl_name, key in specs:
        path = resolve_font_path(key)
        if path is not None:
            try:
                pdfmetrics.registerFont(TTFont(rl_name, path))
                _FONT_MAP[key] = rl_name
            except Exception:
                continue
    _FONTS_REGISTERED = True


def font(key: str) -> str:
    """Return the registered ReportLab font name for ``key``."""
    return _FONT_MAP[key]


def fit_font_size(text: str, font_key: str, start_pt: float, min_pt: float, max_w: float) -> float:
    """Step font size down by 0.5 pt until ``text`` fits within ``max_w`` points."""
    _require_reportlab()
    fname = font(font_key)
    size = start_pt
    while size > min_pt:
        if pdfmetrics.stringWidth(text, fname, size) <= max_w:
            return size
        size -= 0.5
    return min_pt


def wrap_lines(text: str, font_key: str, size_pt: float, max_w: float) -> list[str]:
    """Wrap ``text`` onto multiple lines so each line fits within ``max_w`` points."""
    _require_reportlab()
    fname = font(font_key)
    out: list[str] = []
    for paragraph in text.split("\n"):
        words = paragraph.split()
        if not words:
            out.append("")
            continue
        cur = words[0]
        for word in words[1:]:
            trial = f"{cur} {word}"
            if pdfmetrics.stringWidth(trial, fname, size_pt) <= max_w:
                cur = trial
            else:
                out.append(cur)
                cur = word
        out.append(cur)
    return out


# Flat-panel and banner drawing primitives (ReportLab).
def flat_rect(
    c,
    x: float,
    y: float,
    w: float,
    h: float,
    fill=None,
    stroke=None,
    line_width: float = 0.5,
) -> None:
    """Draw a sharp-cornered flat rectangle (no rounding, no drop shadow)."""
    _require_reportlab()
    c.saveState()
    if fill is not None:
        c.setFillColor(fill)
    if stroke is not None:
        c.setStrokeColor(stroke)
        c.setLineWidth(line_width)
    c.rect(x, y, w, h, stroke=1 if stroke is not None else 0, fill=1 if fill is not None else 0)
    c.restoreState()


def measure_forecast_banner_height(
    width: float,
    subtitle: str,
    *,
    subtitle_pt: float | None = None,
    max_subtitle_lines: int = 2,
    pad_x: float = 3.2 * mm,
) -> float:
    """Return recommended banner height (pt) for wrapped subtitle text."""
    _require_reportlab()
    sub_size = TYPE_SCALE["caption"] if subtitle_pt is None else subtitle_pt
    inner_w = width - 2.0 * pad_x
    sub_lines = (
        wrap_lines(subtitle, "sans", sub_size, inner_w)[:max_subtitle_lines]
        if (subtitle and subtitle.strip() and max_subtitle_lines > 0)
        else []
    )
    if len(sub_lines) >= 2:
        return (21.0 + (len(sub_lines) - 2) * 3.9) * mm
    if len(sub_lines) == 1:
        return 17.0 * mm
    return 13.5 * mm


def draw_forecast_banner(
    c,
    x: float,
    y: float,
    width: float,
    height: float | None,
    title: str,
    subtitle: str,
    *,
    title_pt: float | None = None,
    title_min_pt: float | None = None,
    subtitle_pt: float | None = None,
    max_subtitle_lines: int = 2,
    accent_h: float = 1.0 * mm,
    pad_x: float = 3.2 * mm,
) -> float:
    """Flat cerulean header banner with crisp white sans heading and yellow rule.

    Uses standard ReportLab bottom-up coordinates: ``(x, y)`` is the bottom-left
    corner. When ``height`` is ``None``, it is computed via
    :func:`measure_forecast_banner_height`. Returns the banner height in points.
    """
    _require_reportlab()
    t_pt = TYPE_SCALE["banner"] if title_pt is None else title_pt
    t_min_pt = max(MIN_PRINT_FONT_PT, t_pt - 2.0) if title_min_pt is None else title_min_pt
    s_pt = TYPE_SCALE["caption"] if subtitle_pt is None else subtitle_pt
    inner_w = width - 2.0 * pad_x

    if height is None:
        height = measure_forecast_banner_height(
            width,
            subtitle,
            subtitle_pt=s_pt,
            max_subtitle_lines=max_subtitle_lines,
            pad_x=pad_x,
        )

    sub_lines = (
        wrap_lines(subtitle, "sans", s_pt, inner_w)[:max_subtitle_lines]
        if (subtitle and subtitle.strip() and max_subtitle_lines > 0)
        else []
    )

    rt = get_report_theme()
    flat_rect(c, x, y, width, height, fill=C_BLUE)
    flat_rect(c, x, y, width, accent_h, fill=rt.yellow)

    c.saveState()
    t_size = fit_font_size(title, "sans_bold", t_pt, t_min_pt, inner_w)
    c.setFont(font("sans_bold"), t_size)
    c.setFillColor(C_PAPER)
    title_y = y + height - 6.9 * mm
    c.drawString(x + pad_x, title_y, title)

    if sub_lines:
        c.setFont(font("sans"), s_pt)
        c.setFillColor(C_BLUE_SOFT)
        sy = title_y - 4.8 * mm
        for line in sub_lines:
            c.drawString(x + pad_x, sy, line)
            sy -= 3.9 * mm
    c.restoreState()
    return height


# Minimalist vector weather icons and wind badges (pure ReportLab paths).
def draw_sun_glyph(
    c,
    cx: float,
    cy: float,
    r: float,
    ring_only: bool = False,
) -> None:
    """Draw a crisp flat sunshine emblem with radial yellow ticks."""
    _require_reportlab()
    rt = get_report_theme()
    c.saveState()
    n_rays = 10 if ring_only else 12
    c.setStrokeColor(rt.yellow)
    c.setLineWidth(max(0.75, r * 0.30))
    c.setLineCap(0)
    for i in range(n_rays):
        ang = (2.0 * math.pi * i) / n_rays
        r0 = r * 1.24
        r1 = r * 1.72
        c.line(
            cx + r0 * math.cos(ang),
            cy + r0 * math.sin(ang),
            cx + r1 * math.cos(ang),
            cy + r1 * math.sin(ang),
        )

    if ring_only:
        c.setFillColor(C_PAPER)
        c.setStrokeColor(rt.yellow)
        c.setLineWidth(max(0.65, r * 0.24))
        c.circle(cx, cy, r, stroke=1, fill=1)
    else:
        c.setFillColor(rt.yellow)
        c.setStrokeColor(rt.yellow_line)
        c.setLineWidth(max(0.25, r * 0.08))
        c.circle(cx, cy, r, stroke=1, fill=1)
    c.restoreState()


def draw_cloud_shape(
    c,
    cx: float,
    cy: float,
    w: float,
    stroke_color=None,
    fill_color=None,
    lw: float = 0.85,
) -> None:
    """Draw a minimalist flat-bottomed cloud silhouette centred at ``(cx, cy)``."""
    _require_reportlab()
    rt = get_report_theme()
    if stroke_color is None:
        stroke_color = rt.icon_grey
    if fill_color is None:
        fill_color = C_PAPER

    h = w * 0.50
    x_l = cx - w * 0.46
    x_r = cx + w * 0.46
    y_b = cy - h * 0.44

    c.saveState()
    c.setFillColor(fill_color)
    c.setStrokeColor(stroke_color)
    c.setLineWidth(lw)
    c.setLineJoin(1)
    c.setLineCap(1)

    p = c.beginPath()
    p.moveTo(x_l + w * 0.16, y_b)
    p.lineTo(x_r - w * 0.16, y_b)
    p.curveTo(
        x_r + w * 0.02,
        y_b,
        x_r + w * 0.02,
        y_b + h * 0.62,
        x_r - w * 0.19,
        y_b + h * 0.60,
    )
    p.curveTo(
        x_r - w * 0.18,
        y_b + h * 1.15,
        cx - w * 0.18,
        y_b + h * 1.18,
        cx - w * 0.22,
        y_b + h * 0.72,
    )
    p.curveTo(
        x_l - w * 0.03,
        y_b + h * 0.72,
        x_l - w * 0.03,
        y_b,
        x_l + w * 0.16,
        y_b,
    )
    p.close()
    c.drawPath(p, stroke=1, fill=1)
    c.restoreState()


def draw_raindrop(
    c,
    cx: float,
    cy: float,
    height: float,
    fill_color=None,
) -> None:
    """Draw a compact solid blue teardrop centred at ``(cx, cy)``."""
    _require_reportlab()
    if fill_color is None:
        fill_color = C_BLUE_DROP

    hw = height * 0.38
    y_top = cy + height * 0.52
    y_bot = cy - height * 0.48
    c.saveState()
    c.setFillColor(fill_color)
    p = c.beginPath()
    p.moveTo(cx, y_top)
    p.curveTo(
        cx + hw * 0.45,
        cy + height * 0.12,
        cx + hw * 1.15,
        y_bot + height * 0.28,
        cx + hw * 0.92,
        y_bot + height * 0.16,
    )
    p.curveTo(
        cx + hw * 0.62,
        y_bot - height * 0.06,
        cx - hw * 0.62,
        y_bot - height * 0.06,
        cx - hw * 0.92,
        y_bot + height * 0.16,
    )
    p.curveTo(
        cx - hw * 1.15,
        y_bot + height * 0.28,
        cx - hw * 0.45,
        cy + height * 0.12,
        cx,
        y_top,
    )
    p.close()
    c.drawPath(p, stroke=0, fill=1)
    c.restoreState()


def draw_weather_icon(
    c,
    cx: float,
    cy: float,
    size: float,
    icon_key: str,
) -> None:
    """Render one of 8 crisp line-art weather icons scaled to ``size`` points."""
    _require_reportlab()
    rt = get_report_theme()
    lw = max(0.55, size * 0.048)

    if icon_key == "sun":
        draw_sun_glyph(c, cx, cy, size * 0.22, ring_only=False)

    elif icon_key == "partly_cloudy":
        draw_sun_glyph(c, cx + size * 0.16, cy + size * 0.13, size * 0.155, ring_only=True)
        draw_cloud_shape(
            c,
            cx - size * 0.06,
            cy - size * 0.06,
            size * 0.68,
            stroke_color=rt.icon_grey,
            lw=lw,
        )

    elif icon_key == "cloud":
        draw_cloud_shape(c, cx, cy + size * 0.02, size * 0.72, stroke_color=C_INK, lw=lw)

    elif icon_key == "fog":
        draw_cloud_shape(
            c,
            cx,
            cy + size * 0.10,
            size * 0.62,
            stroke_color=rt.icon_grey,
            lw=lw * 0.9,
        )
        c.saveState()
        c.setStrokeColor(rt.icon_grey)
        c.setLineWidth(lw * 0.85)
        c.setLineCap(1)
        for dy, frac in ((-0.16, 0.34), (-0.29, 0.26)):
            c.line(cx - size * frac, cy + size * dy, cx + size * frac, cy + size * dy)
        c.restoreState()

    elif icon_key == "drizzle":
        draw_cloud_shape(
            c,
            cx,
            cy + size * 0.12,
            size * 0.66,
            stroke_color=rt.icon_grey,
            lw=lw,
        )
        draw_raindrop(c, cx - size * 0.12, cy - size * 0.24, size * 0.20, C_BLUE_DROP)
        draw_raindrop(c, cx + size * 0.12, cy - size * 0.28, size * 0.16, C_BLUE_DROP)

    elif icon_key == "rain":
        draw_cloud_shape(c, cx, cy + size * 0.13, size * 0.68, stroke_color=C_INK, lw=lw)
        draw_raindrop(c, cx - size * 0.15, cy - size * 0.24, size * 0.22, C_BLUE)
        draw_raindrop(c, cx + size * 0.11, cy - size * 0.22, size * 0.24, C_BLUE_DROP)

    elif icon_key == "snow":
        draw_cloud_shape(
            c,
            cx,
            cy + size * 0.13,
            size * 0.66,
            stroke_color=rt.icon_grey,
            lw=lw,
        )
        c.saveState()
        c.setFillColor(C_BLUE_DROP)
        for dx, dy in ((-0.17, -0.22), (0.0, -0.28), (0.17, -0.22)):
            c.circle(cx + size * dx, cy + size * dy, max(0.55, size * 0.055), stroke=0, fill=1)
        c.restoreState()

    elif icon_key == "thunder":
        draw_cloud_shape(c, cx, cy + size * 0.14, size * 0.68, stroke_color=C_INK, lw=lw)
        c.saveState()
        c.setFillColor(rt.yellow)
        c.setStrokeColor(rt.yellow_line)
        c.setLineWidth(max(0.25, size * 0.02))
        p = c.beginPath()
        p.moveTo(cx + size * 0.04, cy - size * 0.04)
        p.lineTo(cx - size * 0.11, cy - size * 0.23)
        p.lineTo(cx + size * 0.01, cy - size * 0.23)
        p.lineTo(cx - size * 0.05, cy - size * 0.41)
        p.lineTo(cx + size * 0.12, cy - size * 0.18)
        p.lineTo(cx + size * 0.00, cy - size * 0.18)
        p.close()
        c.drawPath(p, stroke=1, fill=1)
        c.restoreState()

    else:
        draw_cloud_shape(
            c,
            cx,
            cy + size * 0.02,
            size * 0.70,
            stroke_color=rt.icon_grey,
            lw=lw,
        )


def draw_astronomy_icon(
    c,
    cx: float,
    cy: float,
    size: float,
    icon_key: str,
) -> None:
    """Render a minimalist solar/astronomy icon (sunrise, sunset, or daylight)."""
    _require_reportlab()
    rt = get_report_theme()
    lw = max(0.55, size * 0.05)
    horizon_y = cy - size * 0.14
    half_w = size * 0.38
    sun_r = size * 0.20

    c.saveState()
    c.setLineCap(1)
    c.setLineJoin(1)

    if icon_key in ("sunrise", "sunset"):
        fill_col = rt.yellow if icon_key == "sunrise" else C_WARM_BAR
        stroke_col = rt.yellow_line

        p = c.beginPath()
        p.arc(cx - sun_r, horizon_y - sun_r, cx + sun_r, horizon_y + sun_r, startAng=0, extent=180)
        p.close()
        c.setFillColor(fill_col)
        c.setStrokeColor(stroke_col)
        c.setLineWidth(max(0.4, lw * 0.7))
        c.drawPath(p, stroke=1, fill=1)

        arr_y = horizon_y + size * 0.30
        arr_w = size * 0.11
        arr_h = size * 0.09
        c.setStrokeColor(C_INK)
        c.setLineWidth(lw * 0.85)
        if icon_key == "sunrise":
            c.line(cx - arr_w, arr_y - arr_h * 0.5, cx, arr_y + arr_h * 0.5)
            c.line(cx, arr_y + arr_h * 0.5, cx + arr_w, arr_y - arr_h * 0.5)
        else:
            c.line(cx - arr_w, arr_y + arr_h * 0.5, cx, arr_y - arr_h * 0.5)
            c.line(cx, arr_y - arr_h * 0.5, cx + arr_w, arr_y + arr_h * 0.5)
    else:
        arc_r = size * 0.30
        c.setStrokeColor(C_BLUE)
        c.setLineWidth(lw * 0.9)
        p = c.beginPath()
        p.arc(cx - arc_r, horizon_y - arc_r, cx + arc_r, horizon_y + arc_r, startAng=0, extent=180)
        c.drawPath(p, stroke=1, fill=0)

        c.setFillColor(rt.yellow)
        c.setStrokeColor(rt.yellow_line)
        c.setLineWidth(max(0.3, lw * 0.5))
        c.circle(cx, horizon_y + arc_r, max(1.0, size * 0.09), stroke=1, fill=1)

    c.setStrokeColor(rt.icon_grey)
    c.setLineWidth(lw)
    c.line(cx - half_w, horizon_y, cx + half_w, horizon_y)
    c.restoreState()


def draw_wind_badge(
    c,
    cx: float,
    cy: float,
    radius: float,
    speed_kmh: float | None,
    from_deg: float | None,
    *,
    min_font_pt: float | None = None,
    max_font_pt: float | None = None,
) -> None:
    """Draw a circular wind speed badge (km/h) with rim direction arrow.

    ``from_deg`` is meteorological bearing the wind blows FROM; the rim pointer
    points where the wind is blowing TOWARDS ``(from_deg + 180) % 360``.
    """
    _require_reportlab()
    c.saveState()
    if not _is_missing(from_deg):
        towards_deg = (float(from_deg) + 180.0) % 360.0
        ang = math.radians(90.0 - towards_deg)
        nx, ny = math.cos(ang), math.sin(ang)
        px, py = -ny, nx
        tip_r = radius * 1.46
        base_r = radius * 0.88
        half_base = radius * 0.35
        c.setFillColor(C_INK)
        p = c.beginPath()
        p.moveTo(cx + nx * tip_r, cy + ny * tip_r)
        p.lineTo(cx + nx * base_r + px * half_base, cy + ny * base_r + py * half_base)
        p.lineTo(cx + nx * base_r - px * half_base, cy + ny * base_r - py * half_base)
        p.close()
        c.drawPath(p, stroke=0, fill=1)

    c.setFillColor(C_PAPER)
    c.setStrokeColor(C_INK)
    c.setLineWidth(max(get_report_theme().stroke_border, radius * 0.10))
    c.circle(cx, cy, radius, stroke=1, fill=1)

    label = "—" if _is_missing(speed_kmh) else f"{int(round(float(speed_kmh)))}"
    f_pt = radius * (0.98 if len(label) <= 2 else 0.78)
    if min_font_pt is not None:
        f_pt = max(min_font_pt, f_pt)
    if max_font_pt is not None:
        f_pt = min(max_font_pt, f_pt)
    c.setFont(font("sans_bold"), f_pt)
    c.setFillColor(C_INK)
    c.drawCentredString(cx, cy - f_pt * 0.34, label)
    c.restoreState()
