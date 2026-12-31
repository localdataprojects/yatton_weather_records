# Offline unit tests for WS3 export data, booklet, A4 report, 3:4 PNG carousel, and CLI wrapper.
from __future__ import annotations

import io
import re
import shutil
import subprocess
import zipfile
from pathlib import Path

import export_booklet as eb
import export_data as ed
import export_report as er
import export_social as es
import numpy as np
import pandas as pd
import pytest
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"


def _build_synthetic_frames() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Create a 1991–2025 complete + 2026 partial archive with +5 °C Open-Meteo offset."""
    dates = pd.date_range("1991-01-01", "2026-06-30", freq="D")
    n = len(dates)
    doy = dates.dayofyear.to_numpy(dtype=float)
    yr_offset = (dates.year.to_numpy(dtype=float) - 1991.0) * 0.04
    base_max = 14.0 + 7.0 * np.sin((doy - 95.0) * 2.0 * np.pi / 365.25) + yr_offset
    base_min = base_max - 7.5
    rain = np.where((np.arange(n) % 3) == 0, 4.5 + (np.arange(n) % 5) * 1.2, 0.0)

    daily_df = pd.DataFrame(
        {
            "date": dates,
            "year": dates.year.astype(int),
            "month": dates.month.astype(int),
            "day": dates.day.astype(int),
            "year_month": dates.strftime("%Y-%m"),
            "temp_max_c": np.round(base_max, 2),
            "temp_min_c": np.round(base_min, 2),
            "temp_midrange_c": np.round((base_max + base_min) / 2.0, 2),
            "precip_mm": np.round(rain, 2),
            "is_trace": False,
            "is_repeat": False,
            "is_precip_not_recorded": False,
            "qc_flag": "ok",
            "qc_note": "",
            "parse_status": "ok",
            "method_era": "era_3",
            "raw_comment": "",
        }
    )

    m_rows = []
    for ym, grp in daily_df.groupby("year_month"):
        y, m = int(ym[:4]), int(ym[5:7])
        m_rows.append(
            {
                "year_month": ym,
                "year": y,
                "month": m,
                "expected_days": int(len(grp)),
                "valid_temp_days": int(len(grp)),
                "valid_precip_days": int(len(grp)),
                "passes_temp_gate": len(grp) >= 25,
                "passes_precip_gate": len(grp) >= 25,
                "temp_max_mean_c": float(grp["temp_max_c"].mean()),
                "temp_min_mean_c": float(grp["temp_min_c"].mean()),
                "temp_midrange_mean_c": float(grp["temp_midrange_c"].mean()),
                "precip_sum_mm": float(grp["precip_mm"].sum()),
                "wet_days_ge_1mm": int((grp["precip_mm"] >= 1.0).sum()),
                "wet_days_ge_1mm_scaled": float((grp["precip_mm"] >= 1.0).sum()),
                "frost_days_le_0c": int((grp["temp_min_c"] <= 0.0).sum()),
                "frost_days_le_0c_scaled": float((grp["temp_min_c"] <= 0.0).sum()),
            }
        )
    monthly_df = pd.DataFrame(m_rows)

    # Open-Meteo is deliberately +5.0 °C warmer to verify garden-first trend provenance.
    om_df = pd.DataFrame(
        {
            "date": dates,
            "year": dates.year.astype(int),
            "month": dates.month.astype(int),
            "day": dates.day.astype(int),
            "year_month": dates.strftime("%Y-%m"),
            "temp_max_c": np.round(base_max + 5.0, 2),
            "temp_min_c": np.round(base_min + 5.0, 2),
            "temp_mean_c": np.round((base_max + base_min) / 2.0 + 5.0, 2),
            "precip_mm": np.round(rain * 1.4, 2),
            "wind_mean_kmh": 15.0 + (np.arange(n) % 10),
            "wind_max_kmh": 26.0 + (np.arange(n) % 15),
            "wind_gusts_max_kmh": 42.0 + (np.arange(n) % 25),
            "wind_dir_dominant_deg": (np.arange(n) * 23) % 360,
            "surface_pressure_mean_hpa": 1013.2,
            "sunshine_hours": 4.5,
            "cloud_cover_mean_pct": 55.0,
            "snowfall_cm": 0.0,
            "weather_code": 2,
            "summary": "Partly cloudy",
            "sunrise": "06:30",
            "sunset": "19:30",
        }
    )
    return daily_df, monthly_df, om_df


def _pdf_page_count(pdf_bytes: bytes) -> int:
    return len(re.findall(rb"/Type\s*/Page(?!s)\b", pdf_bytes))


def _pdf_media_boxes(pdf_bytes: bytes) -> list[tuple[float, float]]:
    matches = re.findall(
        rb"/MediaBox\s*\[\s*([0-9.]+)\s+([0-9.]+)\s+([0-9.]+)\s+([0-9.]+)\s*\]",
        pdf_bytes,
    )
    return [(float(w) - float(x0), float(h) - float(y0)) for x0, y0, w, h in matches]


def _make_dummy_png(w: int = 900, h: int = 560) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), (230, 240, 248)).save(buf, format="PNG")
    return buf.getvalue()


def test_export_modules_import_hygiene() -> None:
    for name in (
        "theme.py",
        "export_data.py",
        "export_booklet.py",
        "export_report.py",
        "export_social.py",
    ):
        src = (SCRIPTS_DIR / name).read_text(encoding="utf-8")
        assert "import streamlit" not in src
        assert "from streamlit" not in src
    for name in ("export_data.py", "export_social.py"):
        src = (SCRIPTS_DIR / name).read_text(encoding="utf-8")
        assert "import reportlab" not in src
        assert "from reportlab" not in src


def test_garden_first_trend_provenance() -> None:
    daily_df, monthly_df, om_df = _build_synthetic_frames()
    ctx = ed.build_export_context_from_frames(daily_df, monthly_df, om_df)
    assert ctx.selected_year == 2025
    assert ctx.is_partial is False

    row_2025 = ctx.garden_trend_series[ctx.garden_trend_series["year"] == 2025].iloc[0]
    expected_garden = float(daily_df[daily_df["year"] == 2025]["temp_midrange_c"].mean())
    om_mean = float(om_df[om_df["year"] == 2025]["temp_mean_c"].mean())
    assert row_2025["source"] == "garden"
    assert abs(float(row_2025["temp_midrange_c"]) - expected_garden) < 0.05
    assert abs(float(row_2025["temp_midrange_c"]) - om_mean) > 4.5

    # Partial 2026 must be excluded from annual anomaly bars and rolling means.
    row_2026 = ctx.garden_trend_series[ctx.garden_trend_series["year"] == 2026].iloc[0]
    assert pd.isna(row_2026["temp_anomaly_c"])
    assert pd.isna(row_2026["rolling_5yr_anomaly_c"])

    # Social trend figure uses the exact same garden anomalies (not +5 °C Open-Meteo).
    fig = es.build_garden_trend_figure(ctx)
    bar_x = [int(x) for x in fig.data[0].x]
    bar_y = list(fig.data[0].y)
    assert 2026 not in bar_x
    idx_2025 = bar_x.index(2025)
    assert abs(bar_y[idx_2025] - float(row_2025["temp_anomaly_c"])) < 1e-6


def test_booklet_imposition_reader_order_and_print_safe() -> None:
    daily_df, monthly_df, om_df = _build_synthetic_frames()
    ctx = ed.build_export_context_from_frames(daily_df, monthly_df, om_df, selected_year=2024)

    folded = eb.build_booklet_pdf_bytes(ctx, page_compression=0)
    assert folded.startswith(b"%PDF-")
    assert _pdf_page_count(folded) == 4
    boxes = _pdf_media_boxes(folded)
    assert all(w > h for w, h in boxes)  # All 4 A4 landscape sheets
    assert b"About the data" in folded
    assert b"km/h" in folded
    assert b"mph" not in folded
    assert "\u00b0F".encode("latin-1") not in folded

    reader = eb.build_booklet_pdf_bytes(ctx, reader_order=True, print_safe=True, page_compression=0)
    assert reader.startswith(b"%PDF-")
    assert _pdf_page_count(reader) == 8
    rboxes = _pdf_media_boxes(reader)
    assert rboxes[0][0] < rboxes[0][1]  # Page 1 A5 portrait
    assert rboxes[3][0] > rboxes[3][1]  # Page 4 A5 landscape
    assert rboxes[4][0] > rboxes[4][1]  # Page 5 A5 landscape
    assert rboxes[7][0] < rboxes[7][1]  # Page 8 A5 portrait


def test_report_digital_print_duplex_and_print_safe() -> None:
    daily_df, monthly_df, om_df = _build_synthetic_frames()
    ctx = ed.build_export_context_from_frames(daily_df, monthly_df, om_df)

    digital = er.build_report_pdf_bytes(ctx, page_compression=0)
    assert digital.startswith(b"%PDF-")
    assert b"/Outlines" in digital
    d_boxes = _pdf_media_boxes(digital)
    assert any(w > h for w, h in d_boxes) and any(h > w for w, h in d_boxes)
    assert b"About the data" in digital
    assert b"km/h" in digital
    assert b"mph" not in digital
    assert "\u00b0F".encode("latin-1") not in digital

    printed = er.build_report_pdf_bytes(ctx, print_mode=True, page_compression=0)
    assert b"/Outlines" not in printed
    assert all(h > w for w, h in _pdf_media_boxes(printed))

    duplex = er.build_report_pdf_bytes(ctx, duplex=True, print_safe=True, page_compression=0)
    assert b"/Outlines" not in duplex
    assert _pdf_page_count(duplex) % 4 == 0
    assert all(h > w for w, h in _pdf_media_boxes(duplex))


def test_social_3x4_dimensions_safe_zone_and_zip() -> None:
    daily_df, monthly_df, om_df = _build_synthetic_frames()
    ctx = ed.build_export_context_from_frames(daily_df, monthly_df, om_df)
    assert es.CANVAS_SIZE == (1080, 1440)
    assert es.SAFE_ZONE == (72, 84, 1008, 1356)

    dummy = _make_dummy_png()
    charts = {k: dummy for k in ("m_temp", "cum_rain", "m_rain", "m_temp_mini", "trend")}
    png_map = es.build_social_carousel(ctx, rendered_charts=charts)
    assert tuple(png_map.keys()) == es.CARD_FILENAMES
    x0, y0, x1, y1 = es.SAFE_ZONE
    for name, data in png_map.items():
        with Image.open(io.BytesIO(data)) as img:
            assert img.size == (1080, 1440), f"{name} has wrong size {img.size}"
            rgb = img.convert("RGB")
            # Pixels outside SAFE_ZONE must remain clean paper white.
            for pt in (
                (0, 0),
                (x0 - 1, y0 - 1),
                (1079, 0),
                (0, 1439),
                (x1 + 1, y1 + 1),
                (540, y0 - 1),
                (540, y1 + 1),
            ):
                assert rgb.getpixel(pt) == (255, 255, 255), f"{name} drew outside safe zone at {pt}"

    zbytes = es.build_social_carousel_zip_bytes(png_map)
    with zipfile.ZipFile(io.BytesIO(zbytes), "r") as zf:
        assert sorted(zf.namelist()) == sorted(es.CARD_FILENAMES)
        for name in es.CARD_FILENAMES:
            assert zf.read(name) == png_map[name]

    for bad_name in ("../evil.png", "/abs.png", "sub/card.png", "sub\\card.png", "..", ""):
        with pytest.raises(ValueError, match="Unsafe ZIP entry name"):
            es.build_social_carousel_zip_bytes({bad_name: b"x"})


def test_social_plotly_figure_builders() -> None:
    daily_df, monthly_df, om_df = _build_synthetic_frames()
    ctx = ed.build_export_context_from_frames(daily_df, monthly_df, om_df)
    builders = (
        es.build_monthly_temp_figure,
        es.build_cumulative_rain_figure,
        es.build_monthly_rain_figure,
        es.build_garden_trend_figure,
    )
    for builder in builders:
        fig = builder(ctx)
        assert len(fig.data) >= 1
        title_txt = str(fig.layout.title.text or "")
        assert "°F" not in title_txt
        assert "mph" not in title_txt


@pytest.mark.skipif(es.kaleido is None, reason="kaleido not installed")
def test_social_kaleido_render_smoke() -> None:
    browser = (
        shutil.which("google-chrome")
        or shutil.which("google-chrome-stable")
        or shutil.which("chromium")
        or shutil.which("chromium-browser")
    )
    if browser is None:
        pytest.skip("Chrome/Chromium binary not accessible in this environment")
    daily_df, monthly_df, om_df = _build_synthetic_frames()
    ctx = ed.build_export_context_from_frames(daily_df, monthly_df, om_df)
    png_bytes = es._render_fig_png(es.build_garden_trend_figure(ctx), 450, 300, scale=1)
    img = Image.open(io.BytesIO(png_bytes))
    assert img.size == (450, 300)


def test_generate_report_wrapper_help() -> None:
    script = REPO_ROOT / "scripts" / "generate_report.sh"
    proc = subprocess.run([str(script), "--help"], capture_output=True, text=True, check=False)
    assert proc.returncode == 0
    assert "report" in proc.stdout
    assert "booklet" in proc.stdout
    assert "social" in proc.stdout
    assert "--duplex" in proc.stdout
    assert "--reader-order" in proc.stdout
    assert "--print-safe" in proc.stdout
    assert "--zip" in proc.stdout


def test_atomic_write_bytes_success_and_cleanup_on_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "out.bin"
    ed.atomic_write_bytes(target, b"hello")
    assert target.read_bytes() == b"hello"
    assert not (tmp_path / "out.bin.part").exists()

    def _boom(_src: Path, _dst: Path) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(ed.os, "replace", _boom)
    with pytest.raises(OSError, match="disk full"):
        ed.atomic_write_bytes(tmp_path / "fail.bin", b"payload")
    assert not (tmp_path / "fail.bin.part").exists()
    assert not (tmp_path / "fail.bin").exists()


def test_partial_and_interior_gap_year_labels_and_baselines() -> None:
    daily_df, monthly_df, om_df = _build_synthetic_frames()
    # Remove October 2023 to create an interior-gap year (runs 1 Jan–31 Dec, missing 31 days).
    gap_daily = daily_df[~((daily_df["year"] == 2023) & (daily_df["month"] == 10))].copy()
    gap_monthly = monthly_df[monthly_df["year_month"] != "2023-10"].copy()

    # 1. Current YTD partial year (2026 Jan–Jun)
    ctx_ytd = ed.build_export_context_from_frames(gap_daily, gap_monthly, om_df, selected_year=2026)
    assert ctx_ytd.is_partial is True
    assert ed.build_cover_hook(ctx_ytd).startswith("Year to date through")
    m_rows_ytd = ed.compute_monthly_rows(ctx_ytd)
    assert len(m_rows_ytd) == 12
    assert m_rows_ytd[9]["has_data"] is False
    assert m_rows_ytd[9]["full_label"] == "October"
    assert m_rows_ytd[9]["base_tmid"] is not None
    assert m_rows_ytd[9]["base_rain"] is not None

    # Partial Summer (Jun only) and Winter (Jan–Feb only) compare against matching months,
    # not a 3-month baseline (so rain_pct is close to 0%, not -67% or -33%).
    seasons_ytd = {s["label"]: s for s in ed.compute_seasonal_rows(ctx_ytd)}
    assert seasons_ytd["Autumn"]["rain"] is None
    assert seasons_ytd["Autumn"]["rain_pct"] is None
    assert abs(seasons_ytd["Summer"]["rain_pct"]) < 15.0
    assert abs(seasons_ytd["Winter"]["rain_pct"]) < 15.0

    # 2. Historical interior-gap year (2023 missing October)
    ctx_gap = ed.build_export_context_from_frames(gap_daily, gap_monthly, om_df, selected_year=2023)
    assert ctx_gap.is_partial is True
    hook_gap = ed.build_cover_hook(ctx_gap)
    assert "Incomplete garden year" in hook_gap
    assert "334 of 365 days" in hook_gap
    assert "Year to date" not in hook_gap
    about_gap = dict(ed.build_about_the_data_paragraphs(ctx_gap))
    assert "Incomplete garden year" in about_gap
    assert "Partial year in progress" not in about_gap
    seasons_gap = {s["label"]: s for s in ed.compute_seasonal_rows(ctx_gap)}
    assert abs(seasons_gap["Autumn"]["rain_pct"]) < 15.0

    # Recent-years table for 2025 must report 2023 as days logged, not "data to 31 Dec 2023".
    ctx_2025 = ed.build_export_context_from_frames(
        gap_daily, gap_monthly, om_df, selected_year=2025
    )
    _, r_notes = ed.compute_recent_years_rows(ctx_2025, max_years=5)
    assert any("2023: 334 of 365 days logged" in n for n in r_notes)
    assert not any("data to 31 Dec 2023" in n for n in r_notes)

    # 3. Older complete year (2010) must not be labelled "the latest complete year".
    ctx_2010 = ed.build_export_context_from_frames(
        gap_daily, gap_monthly, om_df, selected_year=2010
    )
    about_2010 = dict(ed.build_about_the_data_paragraphs(ctx_2010))
    assert "latest complete year" not in about_2010["Partial current year"]


def test_export_context_without_open_meteo_and_error_paths() -> None:
    daily_df, monthly_df, _ = _build_synthetic_frames()
    ctx = ed.build_export_context_from_frames(daily_df, monthly_df, om_df=None, selected_year=2025)
    assert ctx.selected_year == 2025
    assert ed.compute_wind_rose_data(ctx.year_df) == (None, {})
    curves = ed.compute_cumulative_rain_curves(ctx)
    assert {"p10", "p50", "p90", "selected"} <= set(curves.keys())

    # Booklet and report render cleanly even with Open-Meteo absent.
    assert eb.build_booklet_pdf_bytes(ctx).startswith(b"%PDF-")
    assert er.build_report_pdf_bytes(ctx).startswith(b"%PDF-")

    # Circular vector mean across 350 deg and 10 deg equals 0 deg.
    vm = ed.vector_mean_deg(pd.Series([350.0, 10.0]))
    assert vm is not None and (vm < 1e-6 or abs(vm - 360.0) < 1e-6)

    with pytest.raises(ValueError, match="not present in the archive"):
        ed.build_export_context_from_frames(daily_df, monthly_df, None, selected_year=1900)
    with pytest.raises(ValueError, match="empty"):
        ed.build_export_context_from_frames(daily_df.iloc[0:0], monthly_df, None)


def test_booklet_and_report_nonfinite_and_layout_edge_cases() -> None:
    from reportlab.lib.units import mm
    from reportlab.pdfgen import canvas as rl_canvas

    daily_df, monthly_df, om_df = _build_synthetic_frames()
    ctx = ed.build_export_context_from_frames(
        daily_df,
        monthly_df,
        om_df,
        selected_year=2025,
        notes=[
            {"date_or_year": "2025-07-01", "title": f"Note {i}", "note": "Observer entry"}
            for i in range(6)
        ],
    )

    # Inject inf values and missing optional columns into direct primitive calls.
    bad_year_df = ctx.year_df[["date", "temp_max_c", "precip_mm"]].copy()
    bad_year_df.loc[0, "temp_max_c"] = float("inf")
    bad_year_df.loc[1, "precip_mm"] = float("inf")
    buf = io.BytesIO()
    c = rl_canvas.Canvas(buf, pagesize=(200 * mm, 120 * mm), pageCompression=0)
    eb.draw_calendar_heatmap(
        c,
        10 * mm,
        10 * mm,
        180 * mm,
        90 * mm,
        bad_year_df,
        2025,
        "temp_max_c",
        title="Max temp",
        subtitle="Test",
        unit="°C",
        mode="temp",
        val_min=0.0,
        val_max=25.0,
    )
    # Explicit val_min=0.0 must not fall back to -2.0.
    eb.draw_calendar_heatmap(
        c,
        10 * mm,
        10 * mm,
        180 * mm,
        90 * mm,
        bad_year_df,
        2025,
        "precip_mm",
        title="Rain",
        subtitle="Test",
        unit="mm",
        mode="rain",
    )
    bad_trend = pd.DataFrame(
        {
            "year": [2024, 2025],
            "temp_anomaly_c": [float("inf"), 1.2],
            "rolling_5yr_anomaly_c": [float("-inf"), 0.8],
        }
    )
    eb.draw_anomaly_bar_chart(c, 10 * mm, 10 * mm, 120 * mm, 70 * mm, bad_trend, 2025)
    eb.draw_anomaly_bar_chart(
        c, 10 * mm, 10 * mm, 120 * mm, 70 * mm, pd.DataFrame({"year": []}), 2025
    )
    c.showPage()
    c.save()
    pdf_bytes = buf.getvalue()
    assert b"(0 " in pdf_bytes
    assert b"(-2 " not in pdf_bytes
    assert re.search(rb"(?:^|[\s(\[-])inf(?:$|[\s)\]])", pdf_bytes, re.IGNORECASE) is None

    # Report renders cleanly with inf values in trend/rain, sparse wet days, and duplex footer.
    corrupt_trend = ctx.garden_trend_series.copy()
    corrupt_trend.loc[corrupt_trend.index[0], "temp_anomaly_c"] = float("inf")
    corrupt_trend.loc[corrupt_trend.index[0], "precip_mm"] = float("inf")
    corrupt_ctx = ed.ExportContext(
        **{**ctx.__dict__, "garden_trend_series": corrupt_trend}
    )
    duplex_pdf = er.build_report_pdf_bytes(corrupt_ctx, duplex=True, page_compression=0)
    assert duplex_pdf.startswith(b"%PDF-")
    assert re.search(rb"(?:^|[\s(\[-])inf(?:$|[\s)\]])", duplex_pdf, re.IGNORECASE) is None


def test_cli_validation_and_social_main_offline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    daily_df, monthly_df, om_df = _build_synthetic_frames()
    existing_file = tmp_path / "not_a_dir.txt"
    existing_file.write_text("x", encoding="utf-8")

    # --output pointing to a directory must fail fast with exit code 2 and leave no .part file.
    with pytest.raises(SystemExit) as exc_b1:
        eb.main(["--output", str(tmp_path)])
    assert exc_b1.value.code == 2
    assert not list(tmp_path.glob("*.part"))

    with pytest.raises(SystemExit) as exc_r1:
        er.main(["--output", str(tmp_path)])
    assert exc_r1.value.code == 2
    assert not list(tmp_path.glob("*.part"))

    # --out pointing to an existing regular file must fail fast with exit code 2.
    with pytest.raises(SystemExit) as exc_b2:
        eb.main(["--out", str(existing_file)])
    assert exc_b2.value.code == 2
    with pytest.raises(SystemExit) as exc_r2:
        er.main(["--out", str(existing_file)])
    assert exc_r2.value.code == 2
    with pytest.raises(SystemExit) as exc_s2:
        es.main(["--out", str(existing_file)])
    assert exc_s2.value.code == 2

    # Missing/unavailable year must exit cleanly with code 1.
    def _load_fake(*, selected_year: int | None = None, **_kw: object) -> ed.ExportContext:
        return ed.build_export_context_from_frames(
            daily_df, monthly_df, om_df, selected_year=selected_year
        )

    monkeypatch.setattr(ed, "load_export_context", _load_fake)
    with pytest.raises(SystemExit) as exc_b3:
        eb.main(["--year", "1800", "--out", str(tmp_path)])
    assert exc_b3.value.code == 1
    with pytest.raises(SystemExit) as exc_r3:
        er.main(["--year", "1800", "--out", str(tmp_path)])
    assert exc_r3.value.code == 1
    with pytest.raises(SystemExit) as exc_s3:
        es.main(["--year", "1800", "--out", str(tmp_path)])
    assert exc_s3.value.code == 1

    # _complete_trend_df must not bypass all-False flags or choke on NaN years/flags.
    bad_trend = pd.DataFrame(
        {
            "year": [2020.0, float("nan"), 2022.0],
            "temp_anomaly_c": [1.0, 2.0, 3.0],
            "passes_temp_year": [False, None, False],
        }
    )
    assert es._complete_trend_df(bad_trend).empty

    # export_social.main with --zip writes all 5 PNGs and a valid ZIP via stubbed chart renderer.
    dummy = _make_dummy_png()
    monkeypatch.setattr(es, "_render_fig_png", lambda _fig, _w, _h, scale=2: dummy)
    es.main(["--year", "2025", "--out", str(tmp_path), "--zip"])
    out_dirs = [p for p in tmp_path.iterdir() if p.is_dir() and p.name.startswith("yatton_social_")]
    zips = list(tmp_path.glob("yatton_social_*.zip"))
    assert len(out_dirs) == 1
    assert sorted(p.name for p in out_dirs[0].glob("*.png")) == sorted(es.CARD_FILENAMES)
    assert len(zips) == 1
    with zipfile.ZipFile(zips[0], "r") as zf:
        assert sorted(zf.namelist()) == sorted(es.CARD_FILENAMES)
