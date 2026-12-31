# Offline unit tests for scripts/explorer_core.py and scripts/export_static.py.
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import explorer_core as ec  # noqa: E402
import export_static as es  # noqa: E402


def test_explorer_core_has_no_streamlit_dependency() -> None:
    src = (SCRIPTS_DIR / "explorer_core.py").read_text(encoding="utf-8")
    assert "import streamlit" not in src
    assert "from streamlit" not in src


def test_render_markdown_safe_escapes_html_and_renders_structure() -> None:
    md = (
        "# Title\n\n"
        "See [Open-Meteo](https://open-meteo.com/) and [bad](javascript:alert(1)).\n\n"
        "- Item **one** with `code`\n"
        "- <script>alert(1)</script>\n\n"
        "| Col A | Col B |\n"
        "| --- | --- |\n"
        "| 1 | 2 |\n"
    )
    out = es.render_markdown_safe(md)
    assert "<h3>Title</h3>" in out
    assert 'href="https://open-meteo.com/"' in out
    assert "javascript:" not in out
    assert "<script>" not in out
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in out
    assert "<strong>one</strong>" in out
    assert "<code>code</code>" in out
    assert '<table class="guide-table">' in out


def test_render_markdown_safe_nested_emphasis_code_and_lists() -> None:
    md = (
        "*Archive as of **18 December 2026**.*\n\n"
        "- **Model gaps toggle:** top level\n"
        "  - **Temperatures:** nested item\n"
        "  - **Rainfall:** `a * b` stays literal\n"
        "- **Unit toggle (*°C · mm* / *°F · in*):** switches units\n"
        "- **Source switches (*Local records* / *Open-Meteo* / *Overlay*):** switches source\n"
    )
    out = es.render_markdown_safe(md)
    assert "**" not in out
    assert "<em>Archive as of <strong>18 December 2026</strong>.</em>" in out
    assert "<strong>Unit toggle (<em>°C · mm</em> / <em>°F · in</em>):</strong>" in out
    assert (
        "<strong>Source switches (<em>Local records</em> / <em>Open-Meteo</em> / "
        "<em>Overlay</em>):</strong>" in out
    )
    assert "<code>a * b</code>" in out
    assert "<ul><li><strong>Temperatures:</strong> nested item" in out
    assert out.count("<ul>") == 2
    assert out.count("</ul>") == 2


def test_render_markdown_safe_math_and_annex_loading() -> None:
    md = (
        "Maintain $n_s(y)$ with $\\varepsilon = 10^{-9}$ and "
        "$c \\in \\{\\text{warm}, \\text{cold}\\}$.\n\n"
        "$$\\text{decade\\_index} = \\frac{\\sum_{y \\in \\text{decade}} "
        "\\text{compensated\\_score}(y)}{\\sum_{y \\in \\text{decade}} "
        "\\text{active\\_slots}(y)}$$\n"
    )
    out = es.render_markdown_safe(md)
    assert "n<sub>s</sub>(y)" in out
    assert "ε = 10<sup>-9</sup>" in out
    assert "c ∈ {warm, cold}" in out
    assert 'class="guide-formula"' in out
    assert "decade_index =" in out
    assert "\\text{" not in out
    assert "$$" not in out

    assert len(ec.METHODOLOGICAL_ANNEXES) == 3
    for entry in ec.METHODOLOGICAL_ANNEXES:
        doc = ec.load_doc_markdown(entry["filename"])
        assert doc is not None
        rendered = es.render_markdown_safe(doc)
        assert rendered
        assert "$$" not in rendered
        assert "\\text{" not in rendered


def test_encode_and_rank_hist_exact_ties() -> None:
    s = pd.Series([10.56, 10.56, 10.52, float("nan"), 11.0, 0.0, -0.0])
    hist = es._encode_rank_hist(s, 2)
    assert hist == [[0.0, 10.52, 10.56, 11.0], [2, 1, 2, 1]]
    assert es._hist_rank_value(10.56, hist) == (2, 4, 6)
    assert es._hist_rank_value(None, hist) == (None, None, 6)


def test_atomic_write_json_is_deterministic_and_clean(tmp_path: Path) -> None:
    target = tmp_path / "sample.json"
    raw1, gz1 = es._atomic_write_json(target, {"b": 1, "a": [2, 3]})
    text1 = target.read_text(encoding="utf-8")
    raw2, gz2 = es._atomic_write_json(target, {"a": [2, 3], "b": 1})
    text2 = target.read_text(encoding="utf-8")
    assert text1 == text2
    assert (raw1, gz1) == (raw2, gz2)
    assert json.loads(text1) == {"a": [2, 3], "b": 1}
    assert not target.with_name(target.name + ".part").exists()


def test_explorer_core_format_about_count() -> None:
    assert ec.format_about_count(9999) == "9999"
    assert ec.format_about_count(10000) == "10,000"
    assert ec.format_about_count(-12345) == "-12,345"


def test_build_heatmaps_handles_empty_open_meteo() -> None:
    obs = pd.DataFrame(
        {
            "date": pd.to_datetime(["2024-01-01"]),
            "year": [2024],
            "month": [1],
            "temp_max_c": [10.0],
            "temp_min_c": [4.0],
            "temp_midrange_c": [7.0],
            "precip_mm": [2.0],
            "is_repeat": [False],
            "is_precip_not_recorded": [False],
            "is_trace": [False],
        }
    )
    monthly = pd.DataFrame(
        {
            "year_month": ["2024-01"],
            "year": [2024],
            "month": [1],
            "passes_temp_gate": [True],
            "passes_precip_gate": [True],
            "temp_midrange_mean_c": [7.0],
            "precip_sum_mm": [2.0],
            "wet_days_ge_1mm": [1],
            "frost_days_le_0c": [0],
            "trace_days": [0],
        }
    )
    src = {
        "merged_obs": obs,
        "merged_mod": obs,
        "homog_obs": obs,
        "homog_mod": obs,
        "monthly": monthly,
        "homog_monthly": monthly,
        "om": pd.DataFrame(),
    }
    res = es._build_heatmaps(src)
    assert res["om"]
    assert all(entry == {"years": [], "z": []} for entry in res["om"].values())
