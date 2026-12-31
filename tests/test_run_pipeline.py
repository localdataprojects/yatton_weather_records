"""Offline unit tests for scripts/run_pipeline.py and scripts/pipeline_config.json."""
# Offline unit tests covering config integrity, CLI path sanitisation, staging, and reconciliation.
from __future__ import annotations

import copy
import csv
import json
import zipfile
from pathlib import Path
from unittest.mock import patch

import pytest
import run_pipeline

REPO_ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = REPO_ROOT / "scripts" / "pipeline_config.json"


def _add_month(ym: str) -> str:
    y, m = map(int, ym.split("-"))
    return f"{y + 1}-01" if m == 12 else f"{y}-{m + 1:02d}"


def test_pipeline_config_method_eras_contiguous_and_non_overlapping() -> None:
    cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    eras = cfg["method_eras"]
    assert eras, "method_eras must not be empty"
    assert eras[0]["start_month"] == cfg["station"]["earliest_recorded_month"]
    for prev, cur in zip(eras, eras[1:]):
        assert _add_month(prev["end_month"]) == cur["start_month"], (
            f"Gap or overlap between {prev['era_id']} and {cur['era_id']}"
        )


def test_sanitise_cli_command_and_atomic_cleanup(tmp_path: Path) -> None:
    cmd = run_pipeline._sanitise_cli_command(
        [
            "/home/alice/yattonweather/scripts/run_pipeline.py",
            "--source",
            "/home/alice/outside/raw",
            f"--config={REPO_ROOT / 'scripts' / 'pipeline_config.json'}",
        ]
    )
    assert "/home/" not in cmd
    assert "/Users/" not in cmd
    assert cmd == "run_pipeline.py --source raw --config=scripts/pipeline_config.json"

    target = tmp_path / "m.json"
    with patch("run_pipeline.os.replace", side_effect=OSError("fail")):
        with pytest.raises(OSError):
            run_pipeline.atomic_write_text(target, "{}")
    assert not (tmp_path / "m.json.part").exists()


def _write_synthetic_ods(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    xml = """<?xml version="1.0" encoding="UTF-8"?>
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
          <table:table-cell office:value-type="float" office:value="4.0"/>
          <table:table-cell office:value-type="float" office:value="11.0"/>
          <table:table-cell office:value-type="float" office:value="1.5"/>
          <table:table-cell office:value-type="boolean" office:boolean-value="false"/>
          <table:table-cell office:value-type="boolean" office:boolean-value="false"/>
          <table:table-cell/>
          <table:table-cell office:value-type="float" office:value="1.0"/>
        </table:table-row>
        <table:table-row>
          <table:table-cell office:value-type="date" office:date-value="2026-12-02"/>
          <table:table-cell office:value-type="float" office:value="5.0"/>
          <table:table-cell office:value-type="float" office:value="12.0"/>
          <table:table-cell office:value-type="float" office:value="0.0"/>
          <table:table-cell office:value-type="boolean" office:boolean-value="false"/>
          <table:table-cell office:value-type="boolean" office:boolean-value="false"/>
          <table:table-cell/>
          <table:table-cell office:value-type="float" office:value="1.0"/>
        </table:table-row>
      </table:table>
    </office:spreadsheet>
  </office:body>
</office:document-content>"""
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("content.xml", xml)


def test_execute_run_staging_and_reconcile_checks(tmp_path: Path) -> None:
    cfg = copy.deepcopy(json.loads(CONFIG_PATH.read_text(encoding="utf-8")))
    cfg["station"]["earliest_recorded_month"] = "2026-12"
    cfg["station"]["latest_recorded_date"] = "2026-12-02"
    cfg["file_selection"]["approved_recoveries"] = {}
    cfg["file_selection"]["v3_monthly_regex"] = (
        r"^(?P<year>\d{4})-(?P<month>\d{2})-weather entry v3\.(?:xls|ods)$"
    )
    cfg_path = tmp_path / "pipeline_config.json"
    cfg_path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")

    src_dir = tmp_path / "raw_data" / "records"
    _write_synthetic_ods(src_dir / "2026-12-weather entry v3.ods")

    om_cols = cfg["open_meteo_schema_columns"]
    om_csv = tmp_path / "yatton.csv"
    row1 = ["2026-12-01", "11.0", "4.0"] + ["0"] * (len(om_cols) - 3)
    row2 = ["2026-12-02", "12.0", "5.0"] + ["0"] * (len(om_cols) - 3)
    om_csv.write_text(
        "\n".join([",".join(om_cols), ",".join(row1), ",".join(row2)]) + "\n",
        encoding="utf-8",
    )

    local_dir = tmp_path / "out_local"
    om_dir = tmp_path / "out_om"

    rc = run_pipeline.main(
        [
            "--config",
            str(cfg_path),
            "--source",
            str(src_dir),
            "--open-meteo-csv",
            str(om_csv),
            "--local-output-dir",
            str(local_dir),
            "--open-meteo-output-dir",
            str(om_dir),
        ]
    )
    assert rc == 0
    assert (local_dir / "local_daily_simple.csv").is_file()
    assert (local_dir / "local_checksums.sha256").is_file()
    assert (om_dir / "checksums.sha256").is_file()
    with (local_dir / "local_daily_simple.csv").open("r", encoding="utf-8", newline="") as fh:
        sr = csv.DictReader(fh)
        assert sr.fieldnames == run_pipeline.DAILY_SIMPLE_COLUMNS
        srows = list(sr)
    assert len(srows) == 2
    assert srows[0]["temp_max_f"] == "11"
    assert srows[0]["temp_min_f"] == "4"
    assert srows[0]["precip_in"] == "1.50"
    assert srows[0]["source_file"] == "2026-12-weather entry v3.ods"
    assert srows[0]["source_sheet"] == "Imperial"

    # Tampered file triggers checksum verification failure
    meta_path = local_dir / "local_metadata.json"
    orig_meta = meta_path.read_text(encoding="utf-8")
    meta_path.write_text(orig_meta + " ", encoding="utf-8")
    with pytest.raises(AssertionError, match="Checksum mismatch"):
        run_pipeline.reconcile_and_verify(
            local_dir=local_dir,
            om_dir=om_dir,
            station_id="local",
            om_filename="yatton.csv",
            config=cfg,
        )
    meta_path.write_text(orig_meta, encoding="utf-8")

    # Failed run does not overwrite existing deliverables in local_dir
    sentinel_file = local_dir / "local_metadata.json"
    before = sentinel_file.read_text(encoding="utf-8")
    with pytest.raises(FileNotFoundError):
        run_pipeline.execute_run(
            config_path=cfg_path,
            source_root=tmp_path / "missing_src",
            om_input_csv=om_csv,
            local_dir=local_dir,
            om_dir=om_dir,
            cli_command="test",
        )
    assert sentinel_file.read_text(encoding="utf-8") == before

    # Idempotence check runs cleanly in temp dir without leaving dev/idempotence_check behind
    run_pipeline.verify_idempotence(cfg_path, src_dir, om_csv)
    assert not (Path("dev/idempotence_check")).exists()

    # Checksum file with path traversal or missing deliverable must fail verification
    cs_path = local_dir / "local_checksums.sha256"
    orig_cs = cs_path.read_text(encoding="utf-8")
    cs_path.write_text(f"{'0' * 64}  ../outside.txt\n", encoding="utf-8")
    with pytest.raises(AssertionError, match="escapes"):
        run_pipeline._verify_checksums_file(local_dir, "local_checksums.sha256")
    cs_path.write_text("\n".join(orig_cs.splitlines()[:1]) + "\n", encoding="utf-8")
    with pytest.raises(AssertionError, match="does not cover all local deliverables"):
        run_pipeline.reconcile_and_verify(
            local_dir=local_dir,
            om_dir=om_dir,
            station_id="local",
            om_filename="yatton.csv",
            config=cfg,
        )
    cs_path.write_text(orig_cs, encoding="utf-8")


def test_build_daily_simple_rows_overrides_sentinels_and_guards() -> None:
    cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    base_row = {
        "date": "2011-02-04",
        "raw_temp_max": "42",
        "raw_temp_min": "47",
        "raw_precip": "0.02",
        "temp_max_c": "11.11",
        "temp_min_c": "8.33",
        "precip_mm": "0.51",
        "orig_temp_unit": "F",
        "orig_precip_unit": "in",
        "is_trace": "False",
        "is_repeat": "False",
        "source_file": "2011-02-weather entry v3.xls",
        "source_sheet": "Imperial",
        "parse_status": "value_override_temp_max",
        "qc_flag": "ok",
    }
    trace_override_row = {
        **base_row,
        "date": "1997-07-17",
        "raw_temp_max": "74",
        "raw_temp_min": "60",
        "raw_precip": "0.04",
        "temp_max_c": "23.33",
        "temp_min_c": "15.56",
        "precip_mm": "1.02",
        "source_file": "1997-07-weather entry v3.xls",
        "parse_status": "value_override_trace",
    }
    sentinel_row = {
        **base_row,
        "date": "2011-02-05",
        "raw_temp_max": "0",
        "raw_temp_min": "0",
        "raw_precip": "0.00",
        "temp_max_c": "",
        "temp_min_c": "",
        "precip_mm": "0.0",
        "is_repeat": "True",
        "parse_status": "sentinel_0_0_away",
        "qc_flag": "sentinel_missing_temp;repeat_entry",
    }
    trace_row = {
        **base_row,
        "date": "2011-02-06",
        "raw_temp_max": "50",
        "raw_temp_min": "40",
        "raw_precip": "0.00",
        "temp_max_c": "10.0",
        "temp_min_c": "4.44",
        "precip_mm": "",
        "is_trace": "True",
        "parse_status": "ok",
        "qc_flag": "trace",
    }
    missing_row = {
        **base_row,
        "date": "2023-10-01",
        "raw_temp_max": "",
        "raw_temp_min": "",
        "raw_precip": "",
        "temp_max_c": "",
        "temp_min_c": "",
        "precip_mm": "",
        "orig_temp_unit": "",
        "orig_precip_unit": "",
        "is_trace": "",
        "is_repeat": "",
        "source_file": "",
        "source_sheet": "",
        "parse_status": "missing_source_date",
        "qc_flag": "omitted_row",
    }

    rows = run_pipeline.build_daily_simple_rows(
        [base_row, trace_override_row, sentinel_row, trace_row, missing_row],
        cfg,
    )
    assert list(rows[0].keys()) == run_pipeline.DAILY_SIMPLE_COLUMNS

    # Approved temp_max override applied directly in temp_max_f
    assert rows[0]["temp_max_f"] == "52"
    assert rows[0]["temp_min_f"] == "47"
    assert rows[0]["temp_max_c"] == "11.11"

    # Approved trace clear keeps precip_in and is_trace='False'
    assert rows[1]["precip_in"] == "0.04"
    assert rows[1]["precip_mm"] == "1.02"
    assert rows[1]["is_trace"] == "False"

    # Sentinel 0/0 away row blanks Fahrenheit temps
    assert rows[2]["temp_max_f"] == ""
    assert rows[2]["temp_min_f"] == ""
    assert rows[2]["precip_in"] == "0.00"

    # Trace row blanks precip_in while preserving is_trace='True'
    assert rows[3]["precip_in"] == ""
    assert rows[3]["precip_mm"] == ""
    assert rows[3]["is_trace"] == "True"

    # Missing-source row stays blank
    assert rows[4]["date"] == "2023-10-01"
    assert all(rows[4][c] == "" for c in run_pipeline.DAILY_SIMPLE_COLUMNS[1:])

    # Non-imperial source units fail loudly rather than writing wrong units into _f/_in columns
    metric_temp = {**trace_row, "orig_temp_unit": "C"}
    with pytest.raises(ValueError, match="orig_temp_unit='F'"):
        run_pipeline.build_daily_simple_rows([metric_temp], cfg)
    metric_precip = {**trace_row, "orig_precip_unit": "mm"}
    with pytest.raises(ValueError, match="orig_precip_unit='in'"):
        run_pipeline.build_daily_simple_rows([metric_precip], cfg)


def test_reconcile_accepts_optional_homogenisation_companions(tmp_path: Path) -> None:
    cfg = copy.deepcopy(json.loads(CONFIG_PATH.read_text(encoding="utf-8")))
    cfg["station"]["earliest_recorded_month"] = "2026-12"
    cfg["station"]["latest_recorded_date"] = "2026-12-02"
    cfg["file_selection"]["approved_recoveries"] = {}
    cfg["file_selection"]["v3_monthly_regex"] = (
        r"^(?P<year>\d{4})-(?P<month>\d{2})-weather entry v3\.(?:xls|ods)$"
    )
    cfg_path = tmp_path / "pipeline_config.json"
    cfg_path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")

    src_dir = tmp_path / "raw_data" / "records"
    _write_synthetic_ods(src_dir / "2026-12-weather entry v3.ods")
    om_cols = cfg["open_meteo_schema_columns"]
    om_csv = tmp_path / "yatton.csv"
    row1 = ["2026-12-01", "11.0", "4.0"] + ["0"] * (len(om_cols) - 3)
    row2 = ["2026-12-02", "12.0", "5.0"] + ["0"] * (len(om_cols) - 3)
    om_csv.write_text(
        "\n".join([",".join(om_cols), ",".join(row1), ",".join(row2)]) + "\n",
        encoding="utf-8",
    )
    local_dir = tmp_path / "out_local"
    om_dir = tmp_path / "out_om"
    run_pipeline.execute_run(
        config_path=cfg_path,
        source_root=src_dir,
        om_input_csv=om_csv,
        local_dir=local_dir,
        om_dir=om_dir,
        cli_command="test",
    )
    h_csv = local_dir / "local_daily_homogenised.csv"
    h_meta = local_dir / "local_homog_metadata.json"
    h_csv.write_text("date\n2026-12-01\n", encoding="utf-8")
    h_meta.write_text("{}\n", encoding="utf-8")
    cs = local_dir / "local_checksums.sha256"
    orig_lines = cs.read_text(encoding="utf-8").splitlines()
    new_lines = orig_lines + [
        f"{run_pipeline.sha256_file(h_csv)}  {h_csv.name}",
        f"{run_pipeline.sha256_file(h_meta)}  {h_meta.name}",
    ]
    cs.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
    run_pipeline.reconcile_and_verify(
        local_dir=local_dir,
        om_dir=om_dir,
        station_id="local",
        om_filename="yatton.csv",
        config=cfg,
    )
    # Any unexpected extra file still fails loudly
    extra = local_dir / "stray.tmp"
    extra.write_text("x", encoding="utf-8")
    with pytest.raises(AssertionError, match="Unexpected files"):
        run_pipeline.reconcile_and_verify(
            local_dir=local_dir,
            om_dir=om_dir,
            station_id="local",
            om_filename="yatton.csv",
            config=cfg,
        )
