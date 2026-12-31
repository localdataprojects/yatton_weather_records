# Offline unit tests for scripts/theme.py pure-Python and ReportLab layers.
from __future__ import annotations

import io
import math
import re
import subprocess
import sys
from pathlib import Path

import pytest
import theme

REPO_ROOT = Path(__file__).resolve().parents[1]
HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


def test_theme_pure_python_imports_without_reportlab() -> None:
    code = (
        "import sys; sys.modules['reportlab'] = None; "
        f"sys.path.insert(0, {str(REPO_ROOT / 'scripts')!r}); "
        "import theme; "
        "assert theme.HAS_REPORTLAB is False; "
        "assert theme.temp_color_hex(15.0, 0.0, 30.0).startswith('#'); "
        "assert theme.get_palette(print_safe=True)['border'] "
        "== theme.PRINT_SAFE_PALETTE_OVERRIDES['border']\n"
        "try:\n"
        "    theme.get_report_theme()\n"
        "except ImportError:\n"
        "    pass\n"
        "else:\n"
        "    raise AssertionError('Expected ImportError without ReportLab')\n"
        "print('OK')"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "OK"


def test_color_interpolation_and_print_safe_overrides() -> None:
    normal = theme.get_palette(print_safe=False)
    ps = theme.get_palette(print_safe=True)
    for pal in (normal, ps):
        for val in pal.values():
            assert HEX_RE.match(val), f"Invalid hex colour: {val}"

    assert ps["border"] != normal["border"]
    assert ps["yellow"] != normal["yellow"]
    assert ps["muted"] != normal["muted"]
    assert theme.hex_to_rgb("#067EB3") == (6, 126, 179)

    # Exact stop endpoints and midpoints
    assert theme.temp_color_hex(0.0, 0.0, 30.0) == theme.TEMP_COLOR_STOPS[0][1]
    assert theme.temp_color_hex(30.0, 0.0, 30.0) == theme.TEMP_COLOR_STOPS[-1][1]
    assert theme.temp_color_hex(15.0, 0.0, 30.0) == theme.interp_stops_hex(
        0.5, theme.TEMP_COLOR_STOPS
    )
    # Degenerate bounds fall back to norm=0.5
    assert theme.temp_color_hex(10.0, 20.0, 20.0) == theme.interp_stops_hex(
        0.5, theme.TEMP_COLOR_STOPS
    )

    # Rainfall dry, light, heavy, and infinite branches
    assert theme.precip_color_hex(0.0, 30.0) == theme.PRECIP_DRY_HEX
    assert theme.precip_color_hex(-1.0, 30.0) == theme.PRECIP_DRY_HEX
    assert theme.precip_color_hex(0.5, 30.0) == theme.interp_stops_hex(
        0.5, theme.PRECIP_LIGHT_STOPS
    )
    assert theme.precip_color_hex(1.0, 30.0) == theme.PRECIP_HEAVY_STOPS[0][1]
    assert theme.precip_color_hex(30.0, 30.0) == theme.PRECIP_HEAVY_STOPS[-1][1]
    assert theme.precip_color_hex(float("inf"), 30.0) == theme.PRECIP_HEAVY_STOPS[-1][1]

    # Stripes, pressure, and daylight (including print-safe override)
    assert theme.stripe_color_hex(-2.0, 2.0) == theme.STRIPE_COLOR_STOPS[0][1]
    assert theme.stripe_color_hex(0.0, 0.0) == theme.STRIPE_COLOR_STOPS[2][1]
    assert theme.stripe_color_hex(2.0, 2.0) == theme.STRIPE_COLOR_STOPS[-1][1]
    assert theme.pressure_color_hex(980.0, 980.0, 1040.0) == theme.PRESSURE_COLOR_STOPS[0][1]
    assert theme.pressure_color_hex(1040.0, 980.0, 1040.0) == theme.PRESSURE_COLOR_STOPS[-1][1]
    assert theme.daylight_color_hex(18.0, 6.0, 18.0) == theme.DAYLIGHT_COLOR_STOPS[-1][1]
    assert (
        theme.daylight_color_hex(18.0, 6.0, 18.0, print_safe=True)
        == theme.PRINT_SAFE_DAYLIGHT_COLOR_STOPS[-1][1]
    )


def test_color_helpers_handle_nan_inf_and_empty_stops() -> None:
    tint = theme.HEX_TINT
    assert theme.interp_stops_hex(float("nan"), theme.TEMP_COLOR_STOPS) == tint
    assert theme.temp_color_hex(float("nan"), 0.0, 30.0) == tint
    assert theme.precip_color_hex(float("nan"), 30.0) == tint
    assert theme.stripe_color_hex(float("nan"), 2.0) == tint
    assert theme.pressure_color_hex(float("nan"), 980.0, 1040.0) == tint
    assert theme.daylight_color_hex(float("nan"), 6.0, 18.0) == tint

    with pytest.raises(ValueError, match="stops must not be empty"):
        theme.interp_stops_rgb_unit(0.5, [])

    with pytest.raises(ValueError, match="NaN"):
        theme.rgb_unit_to_hex((float("nan"), 0.5, 0.5))
    assert theme.rgb_unit_to_hex((float("inf"), float("-inf"), 0.5)) == "#FF0080"


def test_resolve_font_path_missing_returns_none() -> None:
    fake = {"sans": ("/nonexistent/path/font.ttf",), "sans_bold": (), "sans_italic": ()}
    assert theme.resolve_font_path("sans", candidates=fake) is None
    assert theme.resolve_font_path("sans_bold", candidates=fake) is None


@pytest.mark.skipif(not theme.HAS_REPORTLAB, reason="ReportLab not installed")
def test_reportlab_theme_context_banners_and_badges() -> None:
    from reportlab.lib.units import mm
    from reportlab.pdfgen import canvas

    assert theme.active_print_safe() is False
    with theme.print_safe_context(True):
        assert theme.active_print_safe() is True
        ps_theme = theme.get_report_theme()
        assert ps_theme.print_safe is True
        ps_col = theme.daylight_color(18.0, 6.0, 18.0)
        with theme.print_safe_context(False):
            assert theme.active_print_safe() is False
            sc_col = theme.daylight_color(18.0, 6.0, 18.0)
        assert theme.active_print_safe() is True
    assert theme.active_print_safe() is False
    assert (ps_col.red, ps_col.green, ps_col.blue) != (sc_col.red, sc_col.green, sc_col.blue)

    # Banner height measurement: empty/whitespace vs 1, 2, and 3 wrapped lines
    h_empty = theme.measure_forecast_banner_height(100 * mm, "")
    h_blank = theme.measure_forecast_banner_height(100 * mm, "   \t  ")
    assert h_empty == h_blank == pytest.approx(13.5 * mm)
    h_one = theme.measure_forecast_banner_height(100 * mm, "Short subtitle")
    assert h_one == pytest.approx(17.0 * mm)
    long_sub = " ".join(["Forecast"] * 25)
    h_two = theme.measure_forecast_banner_height(80 * mm, long_sub, max_subtitle_lines=2)
    h_three = theme.measure_forecast_banner_height(80 * mm, long_sub, max_subtitle_lines=3)
    assert h_two == pytest.approx(21.0 * mm)
    assert h_three == pytest.approx(24.9 * mm)

    assert theme.fit_font_size("Hello world", "sans_bold", 14.0, 8.0, 120.0) <= 14.0
    assert len(theme.wrap_lines(long_sub, "sans", 9.0, 60.0)) >= 3

    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    drawn_h = theme.draw_forecast_banner(
        c, 10 * mm, 200 * mm, 80 * mm, None, "Yatton forecast", long_sub, max_subtitle_lines=3
    )
    assert drawn_h == pytest.approx(h_three)
    for key in theme.WEATHER_ICON_KEYS:
        theme.draw_weather_icon(c, 30 * mm, 160 * mm, 6 * mm, key)
    theme.draw_weather_icon(c, 30 * mm, 160 * mm, 6 * mm, "unknown_key_fallback")
    for a_key in theme.ASTRONOMY_ICON_KEYS:
        theme.draw_astronomy_icon(c, 50 * mm, 160 * mm, 6 * mm, a_key)
    # Wind badges must handle missing, NaN, infinite, and non-numeric values safely
    for spd, deg in [
        (18.4, 225.0),
        (None, None),
        (float("nan"), float("nan")),
        (float("inf"), float("inf")),
        (float("-inf"), "N/A"),
        ("", "bad"),
    ]:
        theme.draw_wind_badge(c, 70 * mm, 160 * mm, 5 * mm, spd, deg)  # type: ignore[arg-type]
    c.showPage()
    c.save()
    assert math.isfinite(drawn_h) and buf.getvalue().startswith(b"%PDF")
