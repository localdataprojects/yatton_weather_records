"""Offline unit tests for scripts/ingest_station.py."""
# Offline unit tests covering ODS XML parsing, edge-case extraction, and ingestion invariants.
from __future__ import annotations

import copy
import zipfile
from pathlib import Path
from unittest.mock import patch

import ingest_station
import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = REPO_ROOT / "scripts" / "pipeline_config.json"


def _make_ods(path: Path, content_xml: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("content.xml", content_xml)


def test_ingest_self_check() -> None:
    cfg = ingest_station.load_config(CONFIG_PATH)
    ingest_station.run_self_check(cfg)


def test_ods_parsing_edge_cases(tmp_path: Path) -> None:
    ods_path = tmp_path / "2019-05-weather entry v3.ods"
    content_xml = """<?xml version="1.0" encoding="UTF-8"?>
<office:document-content
  xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"
  xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0"
  xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0">
  <office:body>
    <office:spreadsheet>
      <table:table table:name="Old Copy">
        <table:table-row>
          <table:table-cell office:value-type="string"><text:p>Ignore</text:p></table:table-cell>
        </table:table-row>
      </table:table>
      <table:table table:name="Imperial">
        <table:table-header-rows>
          <table:table-row>
            <table:table-cell office:value-type="string"><text:p>Date</text:p></table:table-cell>
            <table:table-cell office:value-type="string"><text:p>Min</text:p></table:table-cell>
            <table:table-cell office:value-type="string"><text:p>Max</text:p></table:table-cell>
            <table:table-cell office:value-type="string"><text:p>Rain</text:p></table:table-cell>
          </table:table-row>
        </table:table-header-rows>
        <table:table-row-group>
          <table:table-row>
            <table:table-cell office:value-type="date" office:date-value="2019-05-01T00:00:00">
              <text:p>01/05/2019</text:p>
            </table:table-cell>
            <table:covered-table-cell/>
            <table:table-cell office:value-type="float" office:value="62.0">
              <office:annotation><text:p>Thermometer note</text:p></office:annotation>
              <text:p>62.<text:span>0</text:span></text:p>
            </table:table-cell>
            <table:table-cell office:value-type="string">
              <office:annotation><text:p>Gauge note</text:p></office:annotation>
              <text:p>0.<text:span>10</text:span></text:p>
            </table:table-cell>
          </table:table-row>
          <table:table-row>
            <table:table-cell office:value-type="date" office:date-value="2019-05-02"/>
            <table:table-cell table:number-columns-repeated="25"/>
          </table:table-row>
          <table:table-row>
            <table:table-cell office:value-type="date" office:date-value="2019-05-03"/>
            <table:table-cell table:number-columns-repeated="22"/>
            <table:table-cell office:value-type="float" office:value="1.0"/>
          </table:table-row>
        </table:table-row-group>
      </table:table>
    </office:spreadsheet>
  </office:body>
</office:document-content>"""
    _make_ods(ods_path, content_xml)

    sheet, _dm, rows, excluded, comments, _mc = ingest_station.read_ods_rows(
        ods_path, "Imperial", ["old", "copy"]
    )
    assert sheet == "Imperial"
    assert excluded == [("Old Copy", "ignored_tab_keyword")]
    assert len(rows) == 4
    assert rows[0][0].value == "Date"
    assert rows[1][0].value == "2019-05-01T00:00:00"
    assert rows[1][1].kind == "empty"
    assert rows[1][2].kind == "number" and rows[1][2].value == 62.0
    assert rows[1][3].kind == "text" and rows[1][3].value == "0.10"
    assert comments[(1, 2)] == "Thermometer note"
    assert comments[(1, 3)] == "Gauge note"
    assert len(rows[2]) == 20
    assert rows[3][0].value == "2019-05-03"
    assert all(c.kind == "empty" for c in rows[3][1:])

    d, err = ingest_station.parse_dmy_or_iso_date(rows[1][0])
    assert err is None and str(d) == "2019-05-01"


def test_extract_month_numeric_text_error_single_sided_and_footer(tmp_path: Path) -> None:
    cfg = ingest_station.load_config(CONFIG_PATH)
    base_era = next(e for e in cfg["method_eras"] if e["era_id"] == "era_3_xls_mixed_bool_num")
    era = {**base_era, "columns": {**base_era["columns"], "comment": 9}}
    RawCell = ingest_station.RawCell
    syn_rows = [
        [
            RawCell("text", "Date"),
            RawCell("text", "Min"),
            RawCell("text", "Max"),
            RawCell("text", "Rainfall"),
            RawCell("text", "Trace"),
            RawCell("text", "Repeat"),
            RawCell("empty", ""),
            RawCell("text", "Valid"),
            RawCell("text", "Summary"),
            RawCell("text", "Comment"),
        ],
        # Pre-table note must not latch in_footer
        [RawCell("text", "Station header note")],
        # Valid numeric-as-text, error in rainfall, trace token in repeat must not set is_repeat
        [
            RawCell("text", "01/06/2025"),
            RawCell("text", "50.0"),
            RawCell("number", 68.0),
            RawCell("error", 15),
            RawCell("bool", False),
            RawCell("text", "tr"),
            RawCell("empty", ""),
            RawCell("number", 1.0),
            RawCell("text", "Sunny"),
            RawCell("text", "Manual note"),
        ],
        # Single-sided missing temp preserves temp_max_c
        [
            RawCell("text", "02/06/2025"),
            RawCell("empty", ""),
            RawCell("number", 77.0),
            RawCell("number", 0.0),
            RawCell("bool", False),
            RawCell("bool", False),
            RawCell("empty", ""),
            RawCell("number", 1.0),
        ],
        # Known footer stops subsequent rows
        [RawCell("text", "Total Rainfall"), RawCell("number", 0.0)],
        [
            RawCell("text", "03/06/2025"),
            RawCell("number", 10.0),
            RawCell("number", 20.0),
            RawCell("number", 0.0),
            RawCell("bool", False),
            RawCell("bool", False),
            RawCell("empty", ""),
            RawCell("number", 1.0),
        ],
    ]
    logs: list[dict[str, str]] = []
    recs = ingest_station.extract_month_records(
        file_path=Path("2025-06-weather entry v3.xls"),
        year_month="2025-06",
        era=era,
        provenance="v3_xls",
        config=cfg,
        log_entries=logs,
        raw_rows_override=("Imperial", 0, syn_rows),
    )
    assert len(recs) == 2
    r1 = recs[0]["tidy"]
    assert r1["temp_min_c"] == "10.0"
    assert r1["temp_max_c"] == "20.0"
    assert "unparseable_temp_min" not in r1["parse_status"]
    assert "unparseable_rainfall" in r1["parse_status"]
    assert r1["is_repeat"] == "False"
    assert "Manual note" in r1["raw_comment"]

    r2 = recs[1]["tidy"]
    assert r2["temp_min_c"] == ""
    assert r2["temp_max_c"] == "25.0"
    assert "blank_temp" in r2["parse_status"]
    assert any(e["event_type"] == "invalid_date" for e in logs)
    assert any(e["event_type"] == "row_after_footer_skipped" for e in logs)

    # Verify com_cell + cell annotation are combined (not short-circuited) via real ODS read
    ods_path = tmp_path / "2025-06-weather entry v3.ods"
    _make_ods(
        ods_path,
        """<?xml version="1.0" encoding="UTF-8"?>
<office:document-content
  xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"
  xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0"
  xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0">
  <office:body><office:spreadsheet><table:table table:name="Imperial">
    <table:table-row>
      <table:table-cell office:value-type="string"><text:p>Date</text:p></table:table-cell>
    </table:table-row>
    <table:table-row>
      <table:table-cell office:value-type="date" office:date-value="2025-06-01"/>
      <table:table-cell office:value-type="float" office:value="50.0"/>
      <table:table-cell office:value-type="float" office:value="68.0">
        <office:annotation><text:p>Cell note</text:p></office:annotation>
        <text:p>68</text:p>
      </table:table-cell>
      <table:table-cell office:value-type="float" office:value="0.0"/>
      <table:table-cell office:value-type="boolean" office:boolean-value="false"/>
      <table:table-cell office:value-type="boolean" office:boolean-value="false"/>
      <table:table-cell/>
      <table:table-cell office:value-type="float" office:value="1.0"/>
      <table:table-cell/>
      <table:table-cell office:value-type="string"><text:p>Manual</text:p></table:table-cell>
    </table:table-row>
  </table:table></office:spreadsheet></office:body>
</office:document-content>""",
    )
    ods_recs = ingest_station.extract_month_records(
        file_path=ods_path,
        year_month="2025-06",
        era=era,
        provenance="v3_ods_archive",
        config=cfg,
        log_entries=[],
    )
    assert ods_recs[0]["tidy"]["raw_comment"] == "Manual | C:Cell note"


def test_non_finite_missing_source_and_atomic_cleanup(tmp_path: Path) -> None:
    RawCell = ingest_station.RawCell
    assert ingest_station.try_float(RawCell("text", "NaN")) is None
    assert ingest_station.try_float(RawCell("number", float("inf"))) is None
    assert ingest_station.fmt_metric(float("nan"), 2) == ""
    assert ingest_station.parse_flag(RawCell("number", float("nan")), set()) == (False, True)

    cfg = ingest_station.load_config(CONFIG_PATH)
    with pytest.raises(FileNotFoundError):
        ingest_station.discover_sources(tmp_path / "does_not_exist", cfg, None, [])

    out_csv = tmp_path / "out.csv"
    with patch("ingest_station.os.replace", side_effect=OSError("disk full")):
        with pytest.raises(OSError):
            ingest_station.atomic_write_csv(out_csv, ["a"], [{"a": "1"}])
    assert not (tmp_path / "out.csv.part").exists()
    assert not out_csv.exists()


def test_tail_trim_preserves_latest_date_and_drops_out_of_spine(tmp_path: Path) -> None:
    cfg = copy.deepcopy(ingest_station.load_config(CONFIG_PATH))
    cfg["station"]["earliest_recorded_month"] = "2026-12"
    cfg["station"]["latest_recorded_date"] = "2026-12-02"
    cfg["file_selection"]["approved_recoveries"] = {}

    src_dir = tmp_path / "records"
    ods_path = src_dir / "2026-12-weather entry v3.ods"
    # Match using v3 filename regex? Wait: v3_monthly_regex requires .xls, so test via monkeypatch
    # or write an ODS and use approved_recoveries, or adjust regex for test isolation.
    cfg["file_selection"]["v3_monthly_regex"] = (
        r"^(?P<year>\d{4})-(?P<month>\d{2})-weather entry v3\.(?:xls|ods)$"
    )
    content_xml = """<?xml version="1.0" encoding="UTF-8"?>
<office:document-content
  xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"
  xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0"
  xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0">
  <office:body>
    <office:spreadsheet>
      <table:table table:name="Imperial">
        <table:table-row>
          <table:table-cell office:value-type="string"><text:p>Date</text:p></table:table-cell>
          <table:table-cell office:value-type="string"><text:p>Min</text:p></table:table-cell>
          <table:table-cell office:value-type="string"><text:p>Max</text:p></table:table-cell>
          <table:table-cell office:value-type="string"><text:p>Rain</text:p></table:table-cell>
          <table:table-cell office:value-type="string"><text:p>Trace</text:p></table:table-cell>
          <table:table-cell office:value-type="string"><text:p>Repeat</text:p></table:table-cell>
          <table:table-cell office:value-type="string"><text:p>Blank</text:p></table:table-cell>
          <table:table-cell office:value-type="string"><text:p>Valid</text:p></table:table-cell>
        </table:table-row>
        <table:table-row>
          <table:table-cell office:value-type="date" office:date-value="2026-12-01"/>
          <table:table-cell office:value-type="float" office:value="5.0"/>
          <table:table-cell office:value-type="float" office:value="10.0"/>
          <table:table-cell office:value-type="float" office:value="1.2"/>
          <table:table-cell office:value-type="boolean" office:boolean-value="false"/>
          <table:table-cell office:value-type="boolean" office:boolean-value="false"/>
          <table:table-cell/>
          <table:table-cell office:value-type="float" office:value="1.0"/>
        </table:table-row>
        <table:table-row>
          <table:table-cell office:value-type="date" office:date-value="2026-12-02"/>
          <table:table-cell office:value-type="float" office:value="0.0"/>
          <table:table-cell office:value-type="float" office:value="0.0"/>
          <table:table-cell office:value-type="float" office:value="0.0"/>
          <table:table-cell office:value-type="boolean" office:boolean-value="false"/>
          <table:table-cell office:value-type="boolean" office:boolean-value="false"/>
          <table:table-cell/>
          <table:table-cell office:value-type="float" office:value="0.0"/>
        </table:table-row>
        <table:table-row>
          <table:table-cell office:value-type="date" office:date-value="2026-12-03"/>
          <table:table-cell office:value-type="float" office:value="0.0"/>
          <table:table-cell office:value-type="float" office:value="0.0"/>
          <table:table-cell office:value-type="float" office:value="0.0"/>
          <table:table-cell office:value-type="boolean" office:boolean-value="false"/>
          <table:table-cell office:value-type="boolean" office:boolean-value="false"/>
          <table:table-cell/>
          <table:table-cell office:value-type="float" office:value="0.0"/>
        </table:table-row>
      </table:table>
    </office:spreadsheet>
  </office:body>
</office:document-content>"""
    _make_ods(ods_path, content_xml)

    out_dir = tmp_path / "out"
    log_path = tmp_path / "log.csv"
    n_orig, n_tidy, n_miss = ingest_station.run_ingestion(
        config=cfg,
        source_root=src_dir,
        station_id="test",
        open_meteo_csv=None,
        requested_years=None,
        output_dir=out_dir,
        log_path=log_path,
    )
    assert n_orig == 2
    assert n_tidy == 2
    assert n_miss == 0


def test_main_rejects_empty_and_invalid_years(tmp_path: Path) -> None:
    for bad_years in ("   ", ",,,", "2024,abc"):
        rc = ingest_station.main(
            [
                "--config",
                str(CONFIG_PATH),
                "--source",
                str(tmp_path),
                "--years",
                bad_years,
                "--output-dir",
                str(tmp_path / "out"),
                "--log-path",
                str(tmp_path / "log.csv"),
            ]
        )
        assert rc == 1


def test_approved_value_override_preserves_raw_and_validates_guards() -> None:
    cfg = copy.deepcopy(ingest_station.load_config(CONFIG_PATH))
    era = {
        **cfg["method_eras"][0],
        "columns": {
            "date": 0,
            "temp_min": 1,
            "temp_max": 2,
            "rainfall": 3,
            "trace": 4,
            "repeat": 5,
            "valid_flag": 7,
        },
    }
    RawCell = ingest_station.RawCell
    syn_rows = [
        [
            RawCell("text", "Date"),
            RawCell("text", "Min"),
            RawCell("text", "Max"),
            RawCell("text", "Rainfall"),
            RawCell("text", "Trace"),
            RawCell("text", "Repeat"),
            RawCell("empty", ""),
            RawCell("empty", ""),
        ],
        [
            RawCell("text", "04/02/2011"),
            RawCell("number", 47.0),
            RawCell("number", 42.0),
            RawCell("number", 0.02),
            RawCell("boolean", False),
            RawCell("boolean", False),
            RawCell("empty", ""),
            RawCell("number", 1.0),
        ],
    ]
    logs: list[dict[str, str]] = []
    recs = ingest_station.extract_month_records(
        file_path=Path("2011-02-weather entry v3.xls"),
        year_month="2011-02",
        era=era,
        provenance="v3_xls",
        config=cfg,
        log_entries=logs,
        raw_rows_override=("Imperial", 0, syn_rows),
    )
    assert len(recs) == 1
    orig = recs[0]["orig"]
    tidy = recs[0]["tidy"]
    # Raw entered values remain verbatim
    assert orig["temp_min"] == "47" and orig["temp_max"] == "42"
    assert tidy["raw_temp_min"] == "47" and tidy["raw_temp_max"] == "42"
    # Metric values use the approved override (47 F -> 8.33 C, 52 F -> 11.11 C)
    assert tidy["temp_min_c"] == "8.33"
    assert tidy["temp_max_c"] == "11.11"
    assert tidy["temp_midrange_c"] == "9.72"
    assert "value_override_temp_max" in tidy["parse_status"]
    assert "min_gt_max" not in tidy["parse_status"]
    assert any(e["event_type"] == "value_override_approved" for e in logs)
    assert not any(e["event_type"] == "min_gt_max_inversion" for e in logs)

    # Guard: mismatched source_file raises ValueError
    with pytest.raises(ValueError, match="expects source_file"):
        ingest_station.extract_month_records(
            file_path=Path("2011-02-other.xls"),
            year_month="2011-02",
            era=era,
            provenance="v3_xls",
            config=cfg,
            log_entries=[],
            raw_rows_override=("Imperial", 0, syn_rows),
        )

    # Guard: mismatched expected_raw raises ValueError
    bad_raw = copy.deepcopy(cfg)
    bad_raw["file_selection"]["approved_value_overrides"]["2011-02-04"]["temp_max"][
        "expected_raw"
    ] = "43"
    with pytest.raises(ValueError, match="expects raw"):
        ingest_station.extract_month_records(
            file_path=Path("2011-02-weather entry v3.xls"),
            year_month="2011-02",
            era=era,
            provenance="v3_xls",
            config=bad_raw,
            log_entries=[],
            raw_rows_override=("Imperial", 0, syn_rows),
        )

    # Guard: mismatched unit raises ValueError
    bad_unit = copy.deepcopy(cfg)
    bad_unit["file_selection"]["approved_value_overrides"]["2011-02-04"]["temp_max"]["unit"] = "C"
    with pytest.raises(ValueError, match="expects unit"):
        ingest_station.extract_month_records(
            file_path=Path("2011-02-weather entry v3.xls"),
            year_month="2011-02",
            era=era,
            provenance="v3_xls",
            config=bad_unit,
            log_entries=[],
            raw_rows_override=("Imperial", 0, syn_rows),
        )

    # Guard: non-finite corrected_value raises ValueError
    bad_val = copy.deepcopy(cfg)
    bad_val["file_selection"]["approved_value_overrides"]["2011-02-04"]["temp_max"][
        "corrected_value"
    ] = float("nan")
    with pytest.raises(ValueError, match="must be finite"):
        ingest_station.extract_month_records(
            file_path=Path("2011-02-weather entry v3.xls"),
            year_month="2011-02",
            era=era,
            provenance="v3_xls",
            config=bad_val,
            log_entries=[],
            raw_rows_override=("Imperial", 0, syn_rows),
        )

    # Guard: unknown override key raises ValueError
    bad_key = copy.deepcopy(cfg)
    bad_key["file_selection"]["approved_value_overrides"]["2011-02-04"]["tmax"] = {}
    with pytest.raises(ValueError, match="unexpected keys"):
        ingest_station.extract_month_records(
            file_path=Path("2011-02-weather entry v3.xls"),
            year_month="2011-02",
            era=era,
            provenance="v3_xls",
            config=bad_key,
            log_entries=[],
            raw_rows_override=("Imperial", 0, syn_rows),
        )

    # Guard: missing/empty source_file or unit raises ValueError
    bad_src = copy.deepcopy(cfg)
    bad_src["file_selection"]["approved_value_overrides"]["2011-02-04"]["source_file"] = ""
    with pytest.raises(ValueError, match="requires non-empty source_file"):
        ingest_station.extract_month_records(
            file_path=Path("2011-02-weather entry v3.xls"),
            year_month="2011-02",
            era=era,
            provenance="v3_xls",
            config=bad_src,
            log_entries=[],
            raw_rows_override=("Imperial", 0, syn_rows),
        )

    bad_empty_unit = copy.deepcopy(cfg)
    bad_empty_unit["file_selection"]["approved_value_overrides"]["2011-02-04"]["temp_max"][
        "unit"
    ] = ""
    with pytest.raises(ValueError, match="requires non-empty unit"):
        ingest_station.extract_month_records(
            file_path=Path("2011-02-weather entry v3.xls"),
            year_month="2011-02",
            era=era,
            provenance="v3_xls",
            config=bad_empty_unit,
            log_entries=[],
            raw_rows_override=("Imperial", 0, syn_rows),
        )

    # Guard: bool corrected_value raises ValueError
    bad_bool = copy.deepcopy(cfg)
    bad_bool["file_selection"]["approved_value_overrides"]["2011-02-04"]["temp_max"][
        "corrected_value"
    ] = True
    with pytest.raises(ValueError, match="not bool"):
        ingest_station.extract_month_records(
            file_path=Path("2011-02-weather entry v3.xls"),
            year_month="2011-02",
            era=era,
            provenance="v3_xls",
            config=bad_bool,
            log_entries=[],
            raw_rows_override=("Imperial", 0, syn_rows),
        )

    # Guard: sentinel 0/0 away row cannot be overridden
    bad_sentinel = copy.deepcopy(cfg)
    bad_sentinel["file_selection"]["approved_value_overrides"]["2011-02-04"]["temp_max"][
        "expected_raw"
    ] = "0"
    sentinel_rows = [
        syn_rows[0],
        [
            RawCell("text", "04/02/2011"),
            RawCell("number", 0.0),
            RawCell("number", 0.0),
            RawCell("number", 0.0),
            RawCell("boolean", False),
            RawCell("boolean", True),
            RawCell("empty", ""),
            RawCell("number", 0.0),
        ],
    ]
    with pytest.raises(ValueError, match="sentinel 0/0"):
        ingest_station.extract_month_records(
            file_path=Path("2011-02-weather entry v3.xls"),
            year_month="2011-02",
            era=era,
            provenance="v3_xls",
            config=bad_sentinel,
            log_entries=[],
            raw_rows_override=("Imperial", 0, sentinel_rows),
        )


def test_approved_trace_override_preserves_raw_and_validates_guards() -> None:
    cfg = copy.deepcopy(ingest_station.load_config(CONFIG_PATH))
    era = {
        **cfg["method_eras"][0],
        "columns": {
            "date": 0,
            "temp_min": 1,
            "temp_max": 2,
            "rainfall": 3,
            "trace": 4,
            "repeat": 5,
            "valid_flag": 7,
        },
    }
    RawCell = ingest_station.RawCell
    syn_rows = [
        [
            RawCell("text", "Date"),
            RawCell("text", "Min"),
            RawCell("text", "Max"),
            RawCell("text", "Rainfall"),
            RawCell("text", "Trace"),
            RawCell("text", "Repeat"),
            RawCell("empty", ""),
            RawCell("empty", ""),
        ],
        [
            RawCell("text", "26/09/2023"),
            RawCell("number", 58.0),
            RawCell("number", 67.0),
            RawCell("number", 0.39),
            RawCell("bool", True),
            RawCell("bool", False),
            RawCell("empty", ""),
            RawCell("number", 1.0),
        ],
    ]
    logs: list[dict[str, str]] = []
    recs = ingest_station.extract_month_records(
        file_path=Path("2023-09-weather entry v3.xls"),
        year_month="2023-09",
        era=era,
        provenance="v3_xls",
        config=cfg,
        log_entries=logs,
        raw_rows_override=("Imperial", 0, syn_rows),
    )
    assert len(recs) == 1
    orig = recs[0]["orig"]
    tidy = recs[0]["tidy"]
    # Raw entered values remain verbatim
    assert orig["trace"] == "TRUE" and orig["rainfall"] == "0.39"
    assert tidy["raw_trace"] == "TRUE" and tidy["raw_precip"] == "0.39"
    # Effective trace cleared and rainfall converted to mm (0.39 * 25.4 = 9.91)
    assert tidy["is_trace"] == "False"
    assert tidy["precip_mm"] == "9.91"
    assert "value_override_trace" in tidy["parse_status"]
    assert "trace_with_nonzero_rain" not in tidy["parse_status"]
    assert any(e["event_type"] == "value_override_approved" for e in logs)
    assert not any(e["event_type"] == "trace_nonzero_rain_conflict" for e in logs)

    # Guard: mismatched expected_raw raises ValueError
    bad_raw = copy.deepcopy(cfg)
    bad_raw["file_selection"]["approved_value_overrides"]["2023-09-26"]["trace"][
        "expected_raw"
    ] = "1"
    with pytest.raises(ValueError, match="expects raw"):
        ingest_station.extract_month_records(
            file_path=Path("2023-09-weather entry v3.xls"),
            year_month="2023-09",
            era=era,
            provenance="v3_xls",
            config=bad_raw,
            log_entries=[],
            raw_rows_override=("Imperial", 0, syn_rows),
        )

    # Guard: non-bool corrected_value raises ValueError
    bad_bool = copy.deepcopy(cfg)
    bad_bool["file_selection"]["approved_value_overrides"]["2023-09-26"]["trace"][
        "corrected_value"
    ] = 0
    with pytest.raises(ValueError, match="must be bool"):
        ingest_station.extract_month_records(
            file_path=Path("2023-09-weather entry v3.xls"),
            year_month="2023-09",
            era=era,
            provenance="v3_xls",
            config=bad_bool,
            log_entries=[],
            raw_rows_override=("Imperial", 0, syn_rows),
        )
