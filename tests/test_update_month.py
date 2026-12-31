# Offline tests for scripts/update_month.sh CLI behaviour, safety checks, and summary output.
from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = REPO_ROOT / "scripts" / "update_month.sh"


def _make_synthetic_repo(tmp_path: Path, latest_date: str = "2026-12-18") -> Path:
    """Create a lightweight isolated copy of the repo layout for offline CLI tests."""
    scripts_dir = tmp_path / "scripts"
    scripts_dir.mkdir(parents=True)
    (tmp_path / "raw_data" / "records").mkdir(parents=True)
    (tmp_path / "example_data").mkdir(parents=True)
    (tmp_path / "data" / "local").mkdir(parents=True)
    (tmp_path / "data" / "open_meteo").mkdir(parents=True)

    shutil.copy2(SCRIPT_PATH, scripts_dir / "update_month.sh")
    shutil.copy2(REPO_ROOT / "scripts" / "ingest_station.py", scripts_dir / "ingest_station.py")

    cfg = json.loads((REPO_ROOT / "scripts" / "pipeline_config.json").read_text(encoding="utf-8"))
    cfg["station"]["latest_recorded_date"] = latest_date
    cfg["method_eras"][-1]["end_month"] = "2026-12"
    (scripts_dir / "pipeline_config.json").write_text(
        json.dumps(cfg, indent=2) + "\n", encoding="utf-8"
    )

    # Synthetic Open-Meteo CSV ending before latest_date to exercise lag notice.
    om_csv = tmp_path / "example_data" / "yatton.csv"
    om_csv.write_text("date,temp_max_c\n2026-12-10,10.0\n", encoding="utf-8")
    shutil.copy2(om_csv, tmp_path / "data" / "open_meteo" / "yatton.csv")

    return tmp_path


def _write_stub_pipeline(repo: Path, *, fail_rebuild: bool = False) -> None:
    """Write a minimal scripts/run_pipeline.py stub that emits valid synthetic CSVs."""
    stub = repo / "scripts" / "run_pipeline.py"
    stub.write_text(
        f"""#!/usr/bin/env python3
# Stub pipeline for offline update_month.sh tests.
import csv
import hashlib
import json
import sys
from pathlib import Path

if "--self-check" in sys.argv:
    print("PIPELINE SELF-CHECK PASSED: stub")
    sys.exit(0)

if "--verify-idempotence" in sys.argv:
    om_arg = ""
    if "--open-meteo-csv" in sys.argv:
        idx = sys.argv.index("--open-meteo-csv")
        om_arg = sys.argv[idx + 1] if idx + 1 < len(sys.argv) else ""
    Path("data/local/idempotence_om_arg.txt").write_text(om_arg, encoding="utf-8")
    print(f"IDEMPOTENCE PASSED: om={{om_arg}}")
    sys.exit(0)

if {fail_rebuild!r}:
    print("Simulated pipeline failure", file=sys.stderr)
    sys.exit(1)

cfg = json.loads(Path("scripts/pipeline_config.json").read_text(encoding="utf-8"))
local_dir = Path("data/local")
om_dir = Path("data/open_meteo")
local_dir.mkdir(parents=True, exist_ok=True)
om_dir.mkdir(parents=True, exist_ok=True)

monthly_cols = [
    "year_month", "method_era", "expected_days", "valid_temp_days", "valid_precip_days",
    "missing_temp_days", "missing_precip_days", "max_consecutive_missing_temp",
    "max_consecutive_missing_precip", "sentinel_missing_temp_days", "omitted_row_days",
    "blank_precip_days", "dry_zero_days", "trace_days", "light_rain_days_lt_1mm",
    "repeat_days", "passes_temp_gate", "passes_precip_gate", "temp_max_mean_c",
    "temp_min_mean_c", "temp_midrange_mean_c", "precip_sum_mm", "wet_days_ge_1mm",
    "frost_days_le_0c", "wet_days_ge_1mm_scaled", "frost_days_le_0c_scaled",
]
rows = []
for yr in range(1991, 2021):
    rows.append({{
        "year_month": f"{{yr}}-12", "method_era": "era_1_xls_bool_lower",
        "expected_days": 31, "valid_temp_days": 31, "valid_precip_days": 31,
        "trace_days": 4, "repeat_days": 0, "passes_temp_gate": "True",
        "passes_precip_gate": "True", "temp_max_mean_c": "8.0",
        "temp_min_mean_c": "2.0", "temp_midrange_mean_c": "5.0",
        "precip_sum_mm": "80.0", "wet_days_ge_1mm": "12", "frost_days_le_0c": "5",
    }})
rows.append({{
    "year_month": "2026-12", "method_era": "era_3_xls_mixed_bool_num",
    "expected_days": 31, "valid_temp_days": 31, "valid_precip_days": 31,
    "trace_days": 3, "repeat_days": 1, "passes_temp_gate": "True",
    "passes_precip_gate": "True", "temp_max_mean_c": "10.0",
    "temp_min_mean_c": "3.0", "temp_midrange_mean_c": "6.5",
    "precip_sum_mm": "100.0", "wet_days_ge_1mm": "14", "frost_days_le_0c": "2",
}})
with (local_dir / "local_monthly.csv").open("w", encoding="utf-8", newline="") as fh:
    w = csv.DictWriter(fh, fieldnames=monthly_cols, lineterminator="\\n")
    w.writeheader()
    for r in rows:
        w.writerow({{c: r.get(c, "") for c in monthly_cols}})

with (local_dir / "local_daily.csv").open("w", encoding="utf-8", newline="") as fh:
    fh.write("date,qc_flag\\n2026-12-01,ok\\n2026-12-02,temp_swapped\\n")

with (local_dir / "local_qc_log.csv").open("w", encoding="utf-8", newline="") as fh:
    fh.write("category,key,count,detail\\n")
    fh.write("qc_flag,temp_swapped,2,layer1_daily_qc\\n")

def write_sha(folder: Path, names: list[str], out_name: str) -> None:
    lines = []
    for n in names:
        h = hashlib.sha256((folder / n).read_bytes()).hexdigest()
        lines.append(f"{{h}}  {{n}}")
    (folder / out_name).write_text("\\n".join(lines) + "\\n", encoding="utf-8")

write_sha(
    local_dir,
    ["local_monthly.csv", "local_daily.csv", "local_qc_log.csv"],
    "local_checksums.sha256",
)
om_src = Path("example_data/yatton.csv")
if "--open-meteo-csv" in sys.argv:
    idx = sys.argv.index("--open-meteo-csv")
    if idx + 1 < len(sys.argv):
        om_src = Path(sys.argv[idx + 1])
if om_src.resolve() != (om_dir / "yatton.csv").resolve():
    (om_dir / "yatton.csv").write_bytes(om_src.read_bytes())
write_sha(om_dir, ["yatton.csv"], "checksums.sha256")
""",
        encoding="utf-8",
    )


def test_script_metadata_and_syntax() -> None:
    assert SCRIPT_PATH.exists()
    mode = SCRIPT_PATH.stat().st_mode
    assert mode & stat.S_IXUSR
    lines = SCRIPT_PATH.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "#!/usr/bin/env bash"
    assert lines[1].startswith("# ")
    res = subprocess.run(["bash", "-n", str(SCRIPT_PATH)], capture_output=True, text=True)
    assert res.returncode == 0, res.stderr


def test_help_and_unknown_flag() -> None:
    res = subprocess.run([str(SCRIPT_PATH), "--help"], capture_output=True, text=True)
    assert res.returncode == 0
    for flag in ("--dry-run", "--yes", "--verify-idempotence"):
        assert flag in res.stdout

    bad = subprocess.run([str(SCRIPT_PATH), "--bogus"], capture_output=True, text=True)
    assert bad.returncode == 2
    assert "unknown option" in bad.stderr


def test_dry_run_warns_on_stray_files_and_non_xls(tmp_path: Path) -> None:
    repo = _make_synthetic_repo(tmp_path)
    _write_stub_pipeline(repo)
    records = repo / "raw_data" / "records"
    (records / ".~lock.weather trend.xls#").write_text("lock", encoding="utf-8")
    (records / "2026-12-weather entry v3 (1).xls").write_text("dup", encoding="utf-8")
    (records / "2027-01-weather entry v3.xlsx").write_text("xlsx", encoding="utf-8")

    cfg_path = repo / "scripts" / "pipeline_config.json"
    before_sha = hashlib.sha256(cfg_path.read_bytes()).hexdigest()

    res = subprocess.run(
        [str(repo / "scripts" / "update_month.sh"), "--dry-run"],
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, res.stderr
    assert "LibreOffice lock file found: .~lock.weather trend.xls#" in res.stdout
    assert "Possible duplicate copy found: 2026-12-weather entry v3 (1).xls" in res.stdout
    assert "Unexpected non-.xls spreadsheet at top level: 2027-01-weather entry v3.xlsx" in (
        res.stdout
    )
    assert "Will not automatically extend" in res.stdout
    assert "before the garden record" in res.stdout
    assert hashlib.sha256(cfg_path.read_bytes()).hexdigest() == before_sha


def test_rollback_restores_config_on_pipeline_failure(tmp_path: Path) -> None:
    repo = _make_synthetic_repo(tmp_path, latest_date="2026-12-10")
    _write_stub_pipeline(repo, fail_rebuild=True)
    cfg_path = repo / "scripts" / "pipeline_config.json"
    os.chmod(cfg_path, 0o644)
    original_mode = stat.S_IMODE(cfg_path.stat().st_mode)
    original_bytes = cfg_path.read_bytes()

    # Reject non-canonical ISO formats (20261218, 2026-W51-5), then accept valid YYYY-MM-DD.
    res = subprocess.run(
        [str(repo / "scripts" / "update_month.sh")],
        input="20261218\n2026-W51-5\n2026-12-20\ny\n",
        capture_output=True,
        text=True,
        env={**os.environ, "LC_ALL": "C"},
    )
    assert res.returncode != 0
    assert res.stdout.count("Please enter a valid calendar date in YYYY-MM-DD format.") == 2
    assert "restoring scripts/pipeline_config.json from backup" in res.stderr
    assert cfg_path.read_bytes() == original_bytes
    assert stat.S_IMODE(cfg_path.stat().st_mode) == original_mode
    assert not (repo / "scripts" / "pipeline_config.json.part").exists()


def test_verify_idempotence_forwards_newer_open_meteo_csv(tmp_path: Path) -> None:
    repo = _make_synthetic_repo(tmp_path, latest_date="2026-12-18")
    _write_stub_pipeline(repo, fail_rebuild=False)
    # Make data/open_meteo/yatton.csv newer than example_data/yatton.csv.
    (repo / "data" / "open_meteo" / "yatton.csv").write_text(
        "date,temp_max_c\n2026-12-18,11.0\n", encoding="utf-8"
    )
    res = subprocess.run(
        [str(repo / "scripts" / "update_month.sh"), "--yes", "--verify-idempotence"],
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, res.stderr
    marker = repo / "data" / "local" / "idempotence_om_arg.txt"
    assert marker.read_text(encoding="utf-8") == "data/open_meteo/yatton.csv"


def test_dry_run_creates_no_data_outputs(tmp_path: Path) -> None:
    repo = _make_synthetic_repo(tmp_path)
    _write_stub_pipeline(repo)
    res = subprocess.run(
        [str(repo / "scripts" / "update_month.sh"), "--dry-run"],
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, res.stderr
    assert not (repo / "data" / "local" / "local_monthly.csv").exists()
    assert not (repo / "data" / "local" / "local_daily.csv").exists()


def test_yes_mode_prints_month_summary_with_baseline_and_qc_delta(tmp_path: Path) -> None:
    repo = _make_synthetic_repo(tmp_path, latest_date="2026-12-18")
    _write_stub_pipeline(repo, fail_rebuild=False)
    (repo / "data" / "local" / "local_qc_log.csv").write_text(
        "category,key,count,detail\nqc_flag,temp_swapped,1,layer1_daily_qc\n",
        encoding="utf-8",
    )

    res = subprocess.run(
        [str(repo / "scripts" / "update_month.sh"), "--yes"],
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, res.stderr
    assert "=== Month at a glance ===" in res.stdout
    assert "December 2026 (2026-12)" in res.stdout
    assert "vs 1991–2020: max +2.0 °C, min +1.0 °C" in res.stdout
    assert "vs 1991–2020 avg 80.0 mm: +20.0 mm, +25%" in res.stdout
    assert "ALERT: temp_swapped increased by 1 (now 2)" in res.stdout
    assert "2026-12-02: temp_swapped" in res.stdout
    assert "Plain English summary: update finished cleanly and all checksums passed." in res.stdout
