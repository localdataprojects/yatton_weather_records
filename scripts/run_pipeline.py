#!/usr/bin/env python3
# Single-command reproducible pipeline runner producing verified local and Open-Meteo datasets.
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any

# Ensure sibling modules in scripts/ are importable regardless of cwd
SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import ingest_station  # noqa: E402
import qc_station  # noqa: E402
import station_metrics  # noqa: E402


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    try:
        with tmp.open("w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def atomic_copy_file(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.name + ".part")
    try:
        shutil.copyfile(src, tmp)
        os.replace(tmp, dst)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def atomic_write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    try:
        with tmp.open("w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=fieldnames, lineterminator="\n")
            w.writeheader()
            for r in rows:
                w.writerow(r)
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def get_git_commit() -> str:
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "HEAD"],
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
        dirty = subprocess.check_output(
            ["git", "status", "--porcelain"],
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
        return f"{out}-dirty" if dirty else out
    except Exception:
        return "uncommitted"


def get_package_versions() -> dict[str, str]:
    versions: dict[str, str] = {"python": sys.version.split()[0]}
    for pkg in ("pandas", "numpy", "xlrd", "openpyxl"):
        try:
            mod = __import__(pkg)
            versions[pkg] = str(getattr(mod, "__version__", "unknown"))
        except Exception:
            versions[pkg] = "not_installed"
    return versions


def csv_summary_meta(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8", newline="") as fh:
        r = csv.DictReader(fh)
        cols = list(r.fieldnames or [])
        n = 0
        first_d = ""
        last_d = ""
        for row in r:
            n += 1
            d = row.get("date") or row.get("year_month") or ""
            if d:
                if not first_d:
                    first_d = d
                last_d = d
    return {
        "file": path.name,
        "rows": n,
        "columns": len(cols),
        "first_key": first_d,
        "last_key": last_d,
        "sha256": sha256_file(path),
    }


def _check(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)


def _sanitise_path_arg(val: str, repo_root: Path) -> str:
    if not (val.startswith("/") or val.startswith("~")):
        return val
    expanded = Path(val).expanduser()
    try:
        return expanded.resolve().relative_to(repo_root.resolve()).as_posix()
    except ValueError:
        return expanded.name or val


def _sanitise_cli_command(argv_list: list[str]) -> str:
    if not argv_list:
        return Path(__file__).name
    repo_root = SCRIPTS_DIR.parent
    out = [Path(argv_list[0]).name]
    for tok in argv_list[1:]:
        if tok.startswith("--") and "=" in tok:
            flag, val = tok.split("=", 1)
            out.append(f"{flag}={_sanitise_path_arg(val, repo_root)}")
        else:
            out.append(_sanitise_path_arg(tok, repo_root))
    return " ".join(out)


def _verify_checksums_file(directory: Path, checksum_file: str) -> set[str]:
    base_dir = directory.resolve()
    txt = (directory / checksum_file).read_text(encoding="utf-8")
    entries = [line for line in txt.splitlines() if line.strip()]
    _check(bool(entries), f"Empty checksum file: {checksum_file}")
    verified: set[str] = set()
    for line in entries:
        parts = line.split("  ", 1)
        _check(len(parts) == 2, f"Malformed checksum line in {checksum_file}: {line}")
        digest, fname = parts
        rel = Path(fname)
        _check(not rel.is_absolute(), f"Absolute checksum target {fname} in {checksum_file}")
        target = (directory / rel).resolve()
        _check(
            target.is_relative_to(base_dir),
            f"Checksum target escapes {directory}: {fname}",
        )
        _check(target.is_file(), f"Missing checksum target {fname} in {directory}")
        actual = sha256_file(target)
        _check(actual == digest, f"Checksum mismatch for {fname}: {actual} != {digest}")
        verified.add(fname)
    return verified


def write_checksums(directory: Path, filenames: list[str], out_name: str) -> None:
    lines = [f"{sha256_file(directory / fn)}  {fn}" for fn in filenames]
    atomic_write_text(directory / out_name, "\n".join(lines) + "\n")


DAILY_SIMPLE_COLUMNS = [
    "date",
    "temp_max_f",
    "temp_min_f",
    "precip_in",
    "temp_max_c",
    "temp_min_c",
    "precip_mm",
    "is_trace",
    "is_repeat",
    "source_file",
    "source_sheet",
]


def _format_override_number(value: Any) -> str:
    num = float(value)
    if num.is_integer():
        return str(int(num))
    return str(num)


def build_daily_simple_rows(
    qc_rows: list[dict[str, Any]], config: dict[str, Any]
) -> list[dict[str, str]]:
    """Build clean daily CSV rows with corrected original values, metric values, and source."""
    value_overrides = config.get("file_selection", {}).get("approved_value_overrides", {})
    out: list[dict[str, str]] = []
    for row in qc_rows:
        date_iso = row["date"]
        source_file = row["source_file"]
        if source_file:
            if row["orig_temp_unit"] != "F":
                raise ValueError(
                    f"local_daily_simple expects orig_temp_unit='F' on {date_iso}, "
                    f"got {row['orig_temp_unit']!r}"
                )
            if row["orig_precip_unit"] != "in":
                raise ValueError(
                    f"local_daily_simple expects orig_precip_unit='in' on {date_iso}, "
                    f"got {row['orig_precip_unit']!r}"
                )

        temp_max_f = row["raw_temp_max"]
        temp_min_f = row["raw_temp_min"]
        precip_in = row["raw_precip"]

        override = value_overrides.get(date_iso)
        if override is not None:
            if "temp_max" in override:
                temp_max_f = _format_override_number(override["temp_max"]["corrected_value"])
            if "temp_min" in override:
                temp_min_f = _format_override_number(override["temp_min"]["corrected_value"])

        if "sentinel_missing_temp" in row["qc_flag"] or "sentinel_0_0_away" in row["parse_status"]:
            temp_max_f = ""
            temp_min_f = ""

        if row["is_trace"] == "True":
            precip_in = ""

        out.append(
            {
                "date": date_iso,
                "temp_max_f": temp_max_f,
                "temp_min_f": temp_min_f,
                "precip_in": precip_in,
                "temp_max_c": row["temp_max_c"],
                "temp_min_c": row["temp_min_c"],
                "precip_mm": row["precip_mm"],
                "is_trace": row["is_trace"],
                "is_repeat": row["is_repeat"],
                "source_file": source_file,
                "source_sheet": row["source_sheet"],
            }
        )
    return out


def reconcile_and_verify(
    *,
    local_dir: Path,
    om_dir: Path,
    station_id: str,
    om_filename: str,
    config: dict[str, Any],
) -> None:
    """Verify cross-file reconciliation, Layer 1 invariants, paths, and dir separation."""
    core_local = {
        f"{station_id}_original_entered.csv",
        f"{station_id}_daily.csv",
        f"{station_id}_daily_simple.csv",
        f"{station_id}_daily_filled.csv",
        f"{station_id}_daily_modelled.csv",
        f"{station_id}_monthly.csv",
        f"{station_id}_qc_log.csv",
        f"{station_id}_metadata.json",
        f"{station_id}_run_manifest.json",
        f"{station_id}_checksums.sha256",
    }
    companion_homog = {
        f"{station_id}_daily_homogenised.csv",
        f"{station_id}_homog_metadata.json",
    }
    actual_local = {p.name for p in local_dir.iterdir() if p.is_file()}
    if actual_local == core_local:
        expected_local = core_local
    elif actual_local == (core_local | companion_homog):
        expected_local = core_local | companion_homog
    else:
        raise AssertionError(f"Unexpected files in {local_dir}: {actual_local ^ core_local}")

    expected_om = {om_filename, "checksums.sha256"}
    actual_om = {p.name for p in om_dir.iterdir() if p.is_file()}
    if actual_om != expected_om:
        raise AssertionError(f"Unexpected files in {om_dir}: {actual_om ^ expected_om}")

    with (local_dir / f"{station_id}_original_entered.csv").open(
        "r", encoding="utf-8", newline=""
    ) as fh:
        orig_rows = list(csv.DictReader(fh))
    with (local_dir / f"{station_id}_daily.csv").open("r", encoding="utf-8", newline="") as fh:
        r = csv.DictReader(fh)
        daily_cols = list(r.fieldnames or [])
        daily_rows = list(r)

    expected_daily_cols = (
        len(config["open_meteo_schema_columns"]) + len(config["audit_columns"]) + 2
    )
    _check(
        len(daily_cols) == expected_daily_cols,
        f"Expected {expected_daily_cols} columns in daily.csv, got {len(daily_cols)}",
    )
    _check(len({x["date"] for x in daily_rows}) == len(daily_rows), "Duplicate dates in daily.csv")
    _check(len({x["date"] for x in orig_rows}) == len(orig_rows), "Duplicate dates in orig CSV")

    # Cross-file 1-to-1 reconciliation: original_entered <-> source-backed rows in daily.csv
    orig_dates = {o["date"] for o in orig_rows}
    source_backed_daily_dates = {d["date"] for d in daily_rows if d["source_file"]}
    _check(
        source_backed_daily_dates == orig_dates,
        f"Source-backed daily dates mismatch original_entered: "
        f"{source_backed_daily_dates ^ orig_dates}",
    )
    daily_by_date = {x["date"]: x for x in daily_rows}
    for o in orig_rows:
        d = daily_by_date.get(o["date"])
        _check(d is not None, f"Missing date {o['date']} in daily.csv")
        assert d is not None
        _check(d["source_file"] == o["source_file"], f"source_file mismatch on {o['date']}")
        _check(d["source_sheet"] == o["source_sheet"], f"source_sheet mismatch on {o['date']}")
        _check(d["raw_temp_min"] == o["temp_min"], f"raw_temp_min mismatch on {o['date']}")
        _check(d["raw_temp_max"] == o["temp_max"], f"raw_temp_max mismatch on {o['date']}")
        _check(d["raw_precip"] == o["rainfall"], f"raw_precip mismatch on {o['date']}")
        _check(d["raw_trace"] == o["trace"], f"raw_trace mismatch on {o['date']}")
        _check(d["raw_repeat"] == o["repeat"], f"raw_repeat mismatch on {o['date']}")

    # Layer 1 integrity checks: no 0 F -> -17.78 C sentinel corruption, no trace->0 coercion,
    # no Open-Meteo backfill columns populated, and no absolute local paths
    non_station_om_cols = [
        c
        for c in config["open_meteo_schema_columns"]
        if c not in ("date", "temp_max_c", "temp_min_c", "precip_mm")
    ]
    for d in daily_rows:
        if "sentinel_missing_temp" in d["qc_flag"]:
            _check(
                d["temp_min_c"] == "" and d["temp_max_c"] == "",
                f"Sentinel temperature not blanked on {d['date']}",
            )
        if d["is_trace"] == "True":
            _check(d["precip_mm"] == "", f"Trace coerced to numeric on {d['date']}")
        for col in non_station_om_cols:
            _check(d[col] == "", f"Layer 1 column {col} populated on {d['date']}")
        if d["source_file"]:
            _check(not os.path.isabs(d["source_file"]), f"Abs path in source_file: {d['date']}")
            _check("/" not in d["source_file"], f"Dir prefix in source_file: {d['date']}")

    # Clean simplified daily CSV reconciliation against Layer 1 master
    with (local_dir / f"{station_id}_daily_simple.csv").open(
        "r", encoding="utf-8", newline=""
    ) as fh:
        sr = csv.DictReader(fh)
        simple_cols = list(sr.fieldnames or [])
        simple_rows = list(sr)
    _check(
        simple_cols == DAILY_SIMPLE_COLUMNS,
        f"Unexpected columns in daily_simple.csv: {simple_cols}",
    )
    _check(len(simple_rows) == len(daily_rows), "Simple CSV row count mismatch with daily.csv")
    _check(
        len({x["date"] for x in simple_rows}) == len(simple_rows),
        "Duplicate dates in daily_simple.csv",
    )
    for d_row, s_row in zip(daily_rows, simple_rows):
        for col in (
            "date",
            "temp_max_c",
            "temp_min_c",
            "precip_mm",
            "is_trace",
            "is_repeat",
            "source_file",
            "source_sheet",
        ):
            _check(
                s_row[col] == d_row[col],
                f"daily_simple.csv {col} mismatch on {d_row['date']}",
            )
        if "sentinel_missing_temp" in d_row["qc_flag"]:
            _check(
                s_row["temp_max_f"] == "" and s_row["temp_min_f"] == "",
                f"Sentinel Fahrenheit temp not blanked in daily_simple.csv on {d_row['date']}",
            )
        if d_row["is_trace"] == "True":
            _check(
                s_row["precip_in"] == "",
                f"Trace precip_in not blanked in daily_simple.csv on {d_row['date']}",
            )
        if not d_row["source_file"]:
            for col in DAILY_SIMPLE_COLUMNS[1:]:
                _check(
                    s_row[col] == "",
                    f"Missing-source column {col} populated in daily_simple.csv on {d_row['date']}",
                )

    # Layer 4 modelled away-span integrity checks
    with (local_dir / f"{station_id}_daily_modelled.csv").open(
        "r", encoding="utf-8", newline=""
    ) as fh:
        mod_rows = list(csv.DictReader(fh))
    _check(len(mod_rows) == len(daily_rows), "Modelled CSV row count mismatch with daily.csv")
    _check(
        len({x["date"] for x in mod_rows}) == len(mod_rows),
        "Duplicate dates in daily_modelled.csv",
    )
    not_rec_months = set(config.get("completeness_rules", {}).get("precip_not_recorded_months", []))
    for d_row, m_row in zip(daily_rows, mod_rows):
        _check(d_row["date"] == m_row["date"], f"Modelled date misalignment on {d_row['date']}")
        if d_row["is_repeat"] != "True":
            _check(
                m_row["is_modelled"] == "False",
                f"Non-away row flagged modelled on {d_row['date']}",
            )
            _check(
                m_row["temp_max_c"] == d_row["temp_max_c"]
                and m_row["temp_min_c"] == d_row["temp_min_c"]
                and m_row["precip_mm"] == d_row["precip_mm"],
                f"Non-away row modified in modelled CSV on {d_row['date']}",
            )
        if d_row["date"][:7] in not_rec_months:
            _check(
                m_row["is_precip_modelled"] == "False",
                f"Not-recorded rainfall month modelled on {d_row['date']}",
            )
    for span_idxs in station_metrics._group_away_span_indices(daily_rows):
        rain_idxs = [i for i in span_idxs if daily_rows[i]["date"][:7] not in not_rec_months]
        if not rain_idxs:
            continue
        orig_sum = sum(
            station_metrics.to_float(daily_rows[i]["precip_mm"]) or 0.0 for i in rain_idxs
        )
        mod_sum = sum(
            station_metrics.to_float(mod_rows[i]["precip_mm"]) or 0.0 for i in rain_idxs
        )
        _check(
            abs(orig_sum - mod_sum) <= 0.011,
            f"Away-span rain total drift {daily_rows[span_idxs[0]]['date']}: "
            f"{orig_sum:.2f} vs {mod_sum:.2f}",
        )

    # Ensure no absolute host paths leaked into JSON or CSV deliverables
    for fname in (
        f"{station_id}_metadata.json",
        f"{station_id}_run_manifest.json",
        f"{station_id}_qc_log.csv",
    ):
        txt = (local_dir / fname).read_text(encoding="utf-8")
        for prefix in ("/home/", "/Users/", "/root/"):
            _check(prefix not in txt, f"Absolute {prefix} path found in {fname}")

    local_cs = f"{station_id}_checksums.sha256"
    verified_local = _verify_checksums_file(local_dir, local_cs)
    _check(
        verified_local == (expected_local - {local_cs}),
        f"Checksum file {local_cs} does not cover all local deliverables: "
        f"{verified_local ^ (expected_local - {local_cs})}",
    )
    verified_om = _verify_checksums_file(om_dir, "checksums.sha256")
    _check(
        verified_om == (expected_om - {"checksums.sha256"}),
        f"Checksum file checksums.sha256 does not cover all Open-Meteo deliverables: "
        f"{verified_om ^ (expected_om - {'checksums.sha256'})}",
    )


def execute_run(
    *,
    config_path: Path,
    source_root: Path,
    om_input_csv: Path,
    local_dir: Path,
    om_dir: Path,
    cli_command: str,
) -> dict[str, Any]:
    config = ingest_station.load_config(config_path)
    station_id = config["station"]["station_id"]
    om_cfg = config["open_meteo_deliverable"]
    om_filename = om_cfg["filename"]
    copy_om = bool(om_cfg.get("copy_to_deliverable", True))

    with tempfile.TemporaryDirectory(prefix="yattonweather_pipeline_") as tmp_root_str:
        tmp_root = Path(tmp_root_str)
        work_dir = tmp_root / "work"
        stage_local = tmp_root / "local"
        stage_om = tmp_root / "open_meteo"
        work_dir.mkdir(parents=True, exist_ok=True)
        stage_local.mkdir(parents=True, exist_ok=True)
        stage_om.mkdir(parents=True, exist_ok=True)

        # 1. Stage 2 ingestion into isolated temporary workspace
        ingest_log_path = work_dir / f"{station_id}_ingest_log.csv"

        ingest_station.run_ingestion(
            config=config,
            source_root=source_root,
            station_id=station_id,
            open_meteo_csv=om_input_csv,
            requested_years=None,
            output_dir=work_dir,
            log_path=ingest_log_path,
        )

        # Copy original_entered CSV verbatim to staged local deliverable dir
        orig_src = work_dir / f"{station_id}_original_entered.csv"
        orig_dst = stage_local / f"{station_id}_original_entered.csv"
        atomic_copy_file(orig_src, orig_dst)

        # 2. Stage 4 non-destructive QC -> Layer 1 master CSV (<station_id>_daily.csv)
        with (work_dir / f"{station_id}_daily_raw_tidy.csv").open(
            "r", encoding="utf-8", newline=""
        ) as fh:
            r = csv.DictReader(fh)
            tidy_cols = list(r.fieldnames or [])
            tidy_rows = list(r)

        om_map = qc_station.load_open_meteo(om_input_csv)
        qc_rows, _review_rows, flag_counts = qc_station.evaluate_qc(tidy_rows, om_map, config)
        if not qc_rows:
            raise ValueError("No daily rows produced by ingestion/QC.")
        daily_cols = tidy_cols + ["qc_flag", "qc_note"]
        daily_dst = stage_local / f"{station_id}_daily.csv"
        atomic_write_csv(daily_dst, daily_cols, qc_rows)

        simple_rows = build_daily_simple_rows(qc_rows, config)
        simple_dst = stage_local / f"{station_id}_daily_simple.csv"
        atomic_write_csv(simple_dst, DAILY_SIMPLE_COLUMNS, simple_rows)

        # 3. Stage 5 Layer 3 filled CSV, Layer 4 modelled away-span CSV, and monthly summary CSV
        filled_rows = station_metrics.build_layer3_filled(qc_rows, om_map, config)
        if not filled_rows:
            raise ValueError("No filled daily rows produced.")
        filled_dst = stage_local / f"{station_id}_daily_filled.csv"
        atomic_write_csv(filled_dst, list(filled_rows[0].keys()), filled_rows)

        modelled_rows = station_metrics.build_layer_modelled_away_spans(qc_rows, om_map, config)
        if not modelled_rows:
            raise ValueError("No modelled daily rows produced.")
        modelled_dst = stage_local / f"{station_id}_daily_modelled.csv"
        atomic_write_csv(modelled_dst, list(modelled_rows[0].keys()), modelled_rows)

        monthly_rows = station_metrics.compute_monthly_summary(qc_rows, config)
        if not monthly_rows:
            raise ValueError("No monthly summary rows produced.")
        monthly_dst = stage_local / f"{station_id}_monthly.csv"
        atomic_write_csv(monthly_dst, list(monthly_rows[0].keys()), monthly_rows)

        normals = station_metrics.compute_baseline_normals(monthly_rows, config)

        # 4. Machine-readable qc_log.csv (summary + key events, relative basenames only)
        with ingest_log_path.open("r", encoding="utf-8", newline="") as fh:
            ingest_events = list(csv.DictReader(fh))
        evt_counts = Counter(e["event_type"] for e in ingest_events)
        era_counts = Counter(r["method_era"] for r in qc_rows)
        qc_log_rows: list[dict[str, str]] = []
        for k, v in sorted(evt_counts.items()):
            qc_log_rows.append(
                {"category": "ingest_event", "key": k, "count": str(v), "detail": "full_archive"}
            )
        for k, v in sorted(flag_counts.items()):
            qc_log_rows.append(
                {"category": "qc_flag", "key": k, "count": str(v), "detail": "layer1_daily_qc"}
            )
        for k, v in sorted(era_counts.items()):
            qc_log_rows.append(
                {"category": "method_era", "key": k, "count": str(v), "detail": "days_on_spine"}
            )
        for e in ingest_events:
            if e["event_type"] in (
                "approved_recovery_selected",
                "excluded_duplicate_v3",
                "date_rekeyed_approved",
                "value_override_approved",
                "trace_nonzero_rain_conflict",
                "min_gt_max_inversion",
                "trailing_unrecorded_dropped",
            ):
                qc_log_rows.append(
                    {
                        "category": f"notable_{e['event_type']}",
                        "key": e["date"] or e["year_month"],
                        "count": "1",
                        "detail": f"file={Path(e['source_file']).name}; {e['detail']}",
                    }
                )
        qc_log_dst = stage_local / f"{station_id}_qc_log.csv"
        atomic_write_csv(qc_log_dst, ["category", "key", "count", "detail"], qc_log_rows)

        # 5. Populate / verify Open-Meteo deliverable directory in staging
        om_stage_dst = stage_om / om_filename
        om_in_sha = sha256_file(om_input_csv)
        if copy_om:
            atomic_copy_file(om_input_csv, om_stage_dst)
        else:
            existing_om = om_dir / om_filename
            if not existing_om.is_file():
                raise FileNotFoundError(f"Expected Open-Meteo deliverable missing: {existing_om}")
            atomic_copy_file(existing_om, om_stage_dst)
        om_out_sha = sha256_file(om_stage_dst)
        if copy_om and om_in_sha != om_out_sha:
            raise AssertionError("Open-Meteo byte-for-byte copy checksum mismatch")
        write_checksums(stage_om, [om_filename], "checksums.sha256")

        # 6. Collect SHA-256 of every ingested source file (basename only)
        dummy_logs: list[dict[str, str]] = []
        sources = ingest_station.discover_sources(source_root, config, None, dummy_logs)
        ingested_hashes = [
            {
                "year_month": ym,
                "source_file": fpath.name,
                "provenance": prov,
                "sha256": sha256_file(fpath),
            }
            for ym, fpath, prov, _ in sources
        ]

        # 7. Write local_metadata.json
        baseline_cov = {
            f"{m:02d}": {
                "temp_valid_years": normals[m]["temp_valid_years"],
                "precip_valid_years": normals[m]["precip_valid_years"],
                "temp_qualifies": normals[m]["temp_qualifies"],
                "precip_qualifies": normals[m]["precip_qualifies"],
            }
            for m in range(1, 13)
        }
        if not om_dir.is_absolute():
            om_deliverable_rel = (om_dir / om_filename).as_posix()
        else:
            try:
                om_deliverable_rel = (
                    (om_dir / om_filename).resolve().relative_to(SCRIPTS_DIR.parent).as_posix()
                )
            except ValueError:
                default_om_dir = (
                    config.get("paths", {})
                    .get("output_dirs", {})
                    .get("open_meteo", "data/open_meteo")
                )
                om_deliverable_rel = f"{default_om_dir}/{om_filename}"

        metadata = {
            "schema_version": config["schema_version"],
            "station": config["station"],
            "source_workbook_count": len(sources),
            "date_span": {"start": qc_rows[0]["date"], "end": qc_rows[-1]["date"]},
            "missing_months_remaining": list(
                config["file_selection"]["known_missing_months"].keys()
            ),
            "approved_recoveries": {
                ym: {"file": Path(v["relative_path"]).name, "provenance": v["provenance"]}
                for ym, v in sorted(config["file_selection"]["approved_recoveries"].items())
            },
            "approved_date_rekeys": config["file_selection"]["approved_date_rekeys"],
            "approved_value_overrides": config["file_selection"].get(
                "approved_value_overrides", {}
            ),
            "unit_conversions": {
                "temp_f_to_c": "(F - 32) * 5 / 9",
                "precip_in_to_mm": "in * 25.4",
                "metric_decimals": config["rounding"]["metric_decimals"],
            },
            "lag_convention": config["gate_b_lag_convention"],
            "completeness_rules": config["completeness_rules"],
            "baseline_1991_2020_coverage": baseline_cov,
            "method_eras": [
                {
                    "era_id": e["era_id"],
                    "start_month": e["start_month"],
                    "end_month": e["end_month"],
                    "temp_unit": e["temp_unit"],
                    "precip_unit": e["precip_unit"],
                    "description": e["description"],
                }
                for e in config["method_eras"]
            ],
            "known_data_quality_notes": [
                "1981-07 to 1981-09 contain 0.00 placeholder rain values "
                "(rain gauge starts 1981-10-05).",
                "Sharp ~-2.0 C step shift in temp_min_c bias between 2004 (+1.79 C) "
                "and 2005 (-0.27 C), coinciding with a surge in trace days "
                "(71 -> 131 -> 154); possible garden screen/gauge relocation or instrument change.",
                "Open-Meteo transitioned from ERA5 (~25 km) to IFS (~9 km) around 2017.",
            ],
            "open_meteo_reference": {
                "deliverable_path": om_deliverable_rel,
                "sha256": om_out_sha,
                "attribution": om_cfg["attribution"],
            },
        }
        meta_dst = stage_local / f"{station_id}_metadata.json"
        atomic_write_text(meta_dst, json.dumps(metadata, indent=2) + "\n")

        # 8. Write local_run_manifest.json
        csv_files = [
            orig_dst,
            daily_dst,
            simple_dst,
            filled_dst,
            modelled_dst,
            monthly_dst,
            qc_log_dst,
        ]
        manifest = {
            "generated_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "git_commit": get_git_commit(),
            "packages": get_package_versions(),
            "cli_command": cli_command,
            "config_sha256": sha256_file(config_path),
            "ingested_source_count": len(ingested_hashes),
            "ingested_sources": ingested_hashes,
            "exclusion_counts_by_event": dict(sorted(evt_counts.items())),
            "open_meteo_input_sha256": om_in_sha,
            "open_meteo_deliverable_sha256": om_out_sha,
            "outputs": [csv_summary_meta(p) for p in csv_files],
        }
        manifest_dst = stage_local / f"{station_id}_run_manifest.json"
        atomic_write_text(manifest_dst, json.dumps(manifest, indent=2) + "\n")

        # 9. Write checksums for all 7 CSVs + 2 JSONs inside staged local dir
        checksum_targets = [
            orig_dst.name,
            daily_dst.name,
            simple_dst.name,
            filled_dst.name,
            modelled_dst.name,
            monthly_dst.name,
            qc_log_dst.name,
            meta_dst.name,
            manifest_dst.name,
        ]
        write_checksums(stage_local, checksum_targets, f"{station_id}_checksums.sha256")

        # 10. Verify staged deliverables BEFORE updating live deliverable directories
        reconcile_and_verify(
            local_dir=stage_local,
            om_dir=stage_om,
            station_id=station_id,
            om_filename=om_filename,
            config=config,
        )

        result = {
            "orig_rows": len(orig_src.read_text(encoding="utf-8").splitlines()) - 1,
            "daily_rows": len(qc_rows),
            "daily_simple_rows": len(simple_rows),
            "filled_rows": len(filled_rows),
            "modelled_rows": len(modelled_rows),
            "monthly_rows": len(monthly_rows),
            "qc_log_rows": len(qc_log_rows),
            "ingested_sources": len(sources),
        }

        local_dir.mkdir(parents=True, exist_ok=True)
        om_dir.mkdir(parents=True, exist_ok=True)
        publish_plan: list[tuple[Path, Path]] = []
        for staged_file in sorted(
            (p for p in stage_local.iterdir() if p.is_file()),
            key=lambda p: (p.name.endswith("_checksums.sha256"), p.name),
        ):
            publish_plan.append((staged_file, local_dir / staged_file.name))
        for staged_file in sorted(
            (p for p in stage_om.iterdir() if p.is_file()),
            key=lambda p: (p.name == "checksums.sha256", p.name),
        ):
            if not copy_om and staged_file.name == om_filename:
                continue
            publish_plan.append((staged_file, om_dir / staged_file.name))

        stale_companions = [
            p
            for name in (
                f"{station_id}_daily_homogenised.csv",
                f"{station_id}_homog_metadata.json",
            )
            if (p := local_dir / name).exists()
        ]
        backup_dir = tmp_root / "backup"
        backup_dir.mkdir(parents=True, exist_ok=True)
        backed_up: list[tuple[Path | None, Path]] = []
        removed_companions: list[tuple[Path, Path]] = []
        try:
            for idx, comp_path in enumerate(stale_companions):
                bak = backup_dir / f"companion_{idx}_{comp_path.name}"
                shutil.copy2(comp_path, bak)
                removed_companions.append((bak, comp_path))
                comp_path.unlink()
            for idx, (src, dst) in enumerate(publish_plan):
                bak: Path | None = None
                if dst.exists():
                    bak = backup_dir / f"{idx}_{dst.name}"
                    shutil.copy2(dst, bak)
                backed_up.append((bak, dst))
                atomic_copy_file(src, dst)
        except Exception:
            for bak, dst in reversed(backed_up):
                if bak is not None and bak.exists():
                    atomic_copy_file(bak, dst)
                elif dst.exists():
                    dst.unlink(missing_ok=True)
            for bak, comp_path in reversed(removed_companions):
                if bak.exists():
                    atomic_copy_file(bak, comp_path)
            raise
        if removed_companions:
            names = ", ".join(p.name for _, p in removed_companions)
            print(
                f"Warning: removed stale homogenisation companion file(s) ({names}); "
                "re-run scripts/homogenise_station.py to regenerate them.",
                file=sys.stderr,
            )

    return result


def verify_idempotence(config_path: Path, source_root: Path, om_input_csv: Path) -> None:
    cfg = ingest_station.load_config(config_path)
    sid = cfg["station"]["station_id"]
    with tempfile.TemporaryDirectory(prefix="yattonweather_idempotence_") as tmp_base:
        base = Path(tmp_base)
        a_loc, a_om = base / "run_a" / "local", base / "run_a" / "open_meteo"
        b_loc, b_om = base / "run_b" / "local", base / "run_b" / "open_meteo"
        execute_run(
            config_path=config_path,
            source_root=source_root,
            om_input_csv=om_input_csv,
            local_dir=a_loc,
            om_dir=a_om,
            cli_command="idempotence_run_a",
        )
        execute_run(
            config_path=config_path,
            source_root=source_root,
            om_input_csv=om_input_csv,
            local_dir=b_loc,
            om_dir=b_om,
            cli_command="idempotence_run_b",
        )
        csv_names = [
            f"{sid}_original_entered.csv",
            f"{sid}_daily.csv",
            f"{sid}_daily_simple.csv",
            f"{sid}_daily_filled.csv",
            f"{sid}_daily_modelled.csv",
            f"{sid}_monthly.csv",
            f"{sid}_qc_log.csv",
        ]
        for fn in csv_names:
            sa = sha256_file(a_loc / fn)
            sb = sha256_file(b_loc / fn)
            _check(sa == sb, f"Idempotence mismatch on {fn}: {sa} vs {sb}")
        _check(
            sha256_file(a_loc / f"{sid}_metadata.json")
            == sha256_file(b_loc / f"{sid}_metadata.json"),
            "Idempotence mismatch on metadata.json",
        )
        om_fn = cfg["open_meteo_deliverable"]["filename"]
        _check(
            sha256_file(a_om / om_fn) == sha256_file(b_om / om_fn),
            "Idempotence mismatch on Open-Meteo CSV",
        )
    print(
        "IDEMPOTENCE VERIFIED: all 7 local CSVs, metadata.json, and Open-Meteo CSV match SHA-256."
    )


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Run end-to-end reproducible yattonweather pipeline.")
    p.add_argument("--config", default="scripts/pipeline_config.json")
    p.add_argument("--source", default=None)
    p.add_argument("--open-meteo-csv", default=None)
    p.add_argument("--local-output-dir", default=None)
    p.add_argument("--open-meteo-output-dir", default=None)
    p.add_argument("--self-check", action="store_true")
    p.add_argument("--verify-idempotence", action="store_true")
    args = p.parse_args(argv)

    cfg_path = Path(args.config)
    cfg = ingest_station.load_config(cfg_path)
    if args.self_check:
        ingest_station.run_self_check(cfg)
        qc_station.run_self_check(cfg)
        station_metrics.run_self_check(cfg)
        print("PIPELINE SELF-CHECK PASSED: ingest, qc, and station_metrics verified.")
        return 0

    paths_cfg = cfg.get("paths", {})
    out_dirs = paths_cfg.get("output_dirs", {})
    source_root = Path(args.source or paths_cfg.get("excel_source", "raw_data/records"))
    om_csv = Path(args.open_meteo_csv or paths_cfg.get("open_meteo_csv", "example_data/yatton.csv"))
    local_dir = Path(args.local_output_dir or out_dirs.get("local", "data/local"))
    om_dir = Path(args.open_meteo_output_dir or out_dirs.get("open_meteo", "data/open_meteo"))

    if args.verify_idempotence:
        verify_idempotence(cfg_path, source_root, om_csv)
        return 0

    raw_argv = [Path(__file__).name, *argv] if argv is not None else list(sys.argv)
    cli_cmd = _sanitise_cli_command(raw_argv)
    stats = execute_run(
        config_path=cfg_path,
        source_root=source_root,
        om_input_csv=om_csv,
        local_dir=local_dir,
        om_dir=om_dir,
        cli_command=cli_cmd,
    )
    print("Pipeline complete:", json.dumps(stats))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
