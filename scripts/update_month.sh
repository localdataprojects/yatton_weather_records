#!/usr/bin/env bash
# Guided monthly updater: detects new spreadsheets, updates config, rebuilds outputs, and summarises the latest month.
set -euo pipefail

DRY_RUN=0
AUTO_YES=0
VERIFY_IDEMPOTENCE=0
REFRESH_OPEN_METEO=0

usage() {
  cat <<'EOF'
Usage: scripts/update_month.sh [options]

Guided helper for adding new monthly spreadsheets to raw_data/records/
and safely rebuilding the verified outputs in data/.

Options:
  --dry-run             Preview detected changes and warnings without editing
                        scripts/pipeline_config.json or running the pipeline.
  --yes                 Accept suggested dates without interactive prompts.
  --refresh-open-meteo  Incrementally refresh data/open_meteo/yatton.csv via
                        scripts/pull_weather.py before running the pipeline.
  --verify-idempotence  Also run scripts/run_pipeline.py --verify-idempotence
                        after checksum verification (runs two extra rebuilds).
  -h, --help            Show this help text and exit.
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run)
      DRY_RUN=1
      shift
      ;;
    --yes)
      AUTO_YES=1
      shift
      ;;
    --refresh-open-meteo)
      REFRESH_OPEN_METEO=1
      shift
      ;;
    --verify-idempotence)
      VERIFY_IDEMPOTENCE=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      printf 'Error: unknown option: %s\n' "$1" >&2
      usage >&2
      exit 2
      ;;
  esac
done

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$REPO_ROOT"

CONFIG_PATH="scripts/pipeline_config.json"
RECORDS_DIR="raw_data/records"
OM_SRC="example_data/yatton.csv"
OM_DST="data/open_meteo/yatton.csv"
LOCAL_DIR="data/local"
OM_DIR="data/open_meteo"

# Prefer .venv/bin/python when it has runtime deps (xlrd, numpy), else python3.
PYTHON_BIN=""
for candidate in ".venv/bin/python" "python3"; do
  if [[ "$candidate" == ".venv/bin/python" && ! -x "$candidate" ]]; then
    continue
  fi
  if command -v "$candidate" >/dev/null 2>&1 || [[ -x "$candidate" ]]; then
    if "$candidate" -c 'import xlrd, numpy' >/dev/null 2>&1; then
      PYTHON_BIN="$candidate"
      break
    fi
  fi
done

if [[ -z "$PYTHON_BIN" ]]; then
  printf 'Error: no Python interpreter with xlrd and numpy found (.venv/bin/python or python3).\n' >&2
  printf 'Install the runtime packages from requirements.txt before running this updater.\n' >&2
  exit 1
fi

for required_path in "$CONFIG_PATH" "$RECORDS_DIR" "scripts/run_pipeline.py" "scripts/ingest_station.py"; do
  if [[ ! -e "$required_path" ]]; then
    printf 'Error: required path not found: %s\n' "$required_path" >&2
    exit 1
  fi
done

# Inspect records, config, latest workbook, stray files, and Open-Meteo status.
INSPECT_JSON="$("$PYTHON_BIN" - "$CONFIG_PATH" "$RECORDS_DIR" "$OM_SRC" "$OM_DST" "$LOCAL_DIR/local_metadata.json" <<'PY'
import csv
import datetime as dt
import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path("scripts").resolve()))
import ingest_station  # noqa: E402

config_path = Path(sys.argv[1])
records_dir = Path(sys.argv[2])
om_src = Path(sys.argv[3])
om_dst = Path(sys.argv[4])
meta_path = Path(sys.argv[5])

cfg = ingest_station.load_config(config_path)
current_latest = cfg["station"]["latest_recorded_date"]
current_latest_ym = current_latest[:7]
eras = cfg["method_eras"]
last_era = eras[-1]
current_end_month = last_era["end_month"]

v3_re = re.compile(cfg["file_selection"]["v3_monthly_regex"])
ignored_res = [re.compile(p, re.IGNORECASE) for p in cfg["file_selection"]["ignored_file_regexes"]]
excluded_dups = set(cfg["file_selection"].get("excluded_duplicate_files", {}).keys())
spreadsheet_exts = {e.lower() for e in cfg["file_selection"]["spreadsheet_extensions"]}

v3_files: list[tuple[str, Path]] = []
stray_warnings: list[str] = []
non_xls_months: list[tuple[str, str]] = []

month_prefix_re = re.compile(r"^(\d{4}-\d{2})(?!\d)")
copy_suffix_re = re.compile(r"\(\d+\)|\bcopy\b", re.IGNORECASE)

for entry in sorted(records_dir.iterdir(), key=lambda p: p.name):
    if not entry.is_file():
        continue
    name = entry.name
    if name.startswith(".~lock.") or name.endswith("#"):
        stray_warnings.append(f"LibreOffice lock file found: {name}")
        continue
    if name in excluded_dups:
        continue
    m = v3_re.match(name)
    if m:
        ym = f"{m.group('year')}-{m.group('month')}"
        v3_files.append((ym, entry))
        continue
    ext = entry.suffix.lower()
    if ext not in spreadsheet_exts:
        continue
    if any(r.search(name) for r in ignored_res):
        continue
    if copy_suffix_re.search(name):
        stray_warnings.append(f"Possible duplicate copy found: {name}")
    elif ext != ".xls":
        mm = month_prefix_re.match(name)
        if mm:
            non_xls_months.append((mm.group(1), name))
        stray_warnings.append(f"Unexpected non-.xls spreadsheet at top level: {name}")
    else:
        stray_warnings.append(f"Unrecognised top-level spreadsheet: {name}")

v3_files.sort(key=lambda item: item[0])
new_months = [ym for ym, _ in v3_files if ym > current_latest_ym]

newest_ym = v3_files[-1][0] if v3_files else ""
newest_file = v3_files[-1][1] if v3_files else None
non_xls_newer = [
    (ym, name) for ym, name in non_xls_months if (not newest_ym or ym > newest_ym)
]

suggested_latest = current_latest
latest_file_mtime_newer = False
inspect_error = ""
all_rows_unrecorded = False

if newest_file is not None:
    if meta_path.exists():
        latest_file_mtime_newer = newest_file.stat().st_mtime > meta_path.stat().st_mtime
    try:
        era_for_parse = ingest_station.resolve_era(newest_ym, eras) or last_era
        log_entries: list[dict[str, str]] = []
        recs = ingest_station.extract_month_records(
            file_path=newest_file,
            year_month=newest_ym,
            era=era_for_parse,
            provenance="v3_monthly",
            config=cfg,
            log_entries=log_entries,
        )
        trimmed = list(recs)
        while trimmed and trimmed[-1]["is_unrecorded_tail"]:
            trimmed.pop()
        if trimmed:
            suggested_latest = trimmed[-1]["date"]
        else:
            all_rows_unrecorded = True
    except Exception as exc:
        inspect_error = str(exc)

suggested_end_month = current_end_month
can_extend_era = True
if non_xls_newer:
    can_extend_era = False
if can_extend_era and suggested_latest[:7] > current_end_month:
    suggested_end_month = suggested_latest[:7]

def sha256_and_last_date(path: Path) -> tuple[str, str]:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    last_date = ""
    with path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.reader(fh)
        header = next(reader, None)
        date_idx = header.index("date") if header and "date" in header else 0
        for row in reader:
            if row and date_idx < len(row) and row[date_idx]:
                last_date = row[date_idx]
    return h.hexdigest(), last_date

om_status = "missing_source"
om_src_last = ""
om_dst_last = ""
om_effective_src = str(om_src)
om_effective_last = ""
if om_dst.exists():
    dst_sha, om_dst_last = sha256_and_last_date(om_dst)
if om_src.exists():
    src_sha, om_src_last = sha256_and_last_date(om_src)
    if om_dst.exists():
        if om_dst_last and (not om_src_last or om_dst_last > om_src_last):
            om_status = "dst_newer"
            om_effective_src = str(om_dst)
            om_effective_last = om_dst_last
        elif src_sha == dst_sha:
            om_status = "unchanged"
            om_effective_last = om_src_last
        elif om_dst_last == om_src_last and om_dst.stat().st_mtime > om_src.stat().st_mtime:
            om_status = "dst_newer"
            om_effective_src = str(om_dst)
            om_effective_last = om_dst_last
        else:
            om_status = "updated_locally"
            om_effective_last = om_src_last
    else:
        om_status = "new_local_copy"
        om_effective_last = om_src_last
elif om_dst.exists():
    om_status = "dst_only"
    om_effective_src = str(om_dst)
    om_effective_last = om_dst_last

def uk_date(iso_str: str) -> str:
    try:
        d = dt.date.fromisoformat(iso_str)
        return f"{d.day} {d.strftime('%B %Y')}"
    except ValueError:
        return iso_str

payload = {
    "current_latest": current_latest,
    "current_latest_uk": uk_date(current_latest),
    "current_end_month": current_end_month,
    "last_era_id": last_era["era_id"],
    "newest_ym": newest_ym,
    "newest_file": newest_file.name if newest_file else "",
    "new_months": new_months,
    "latest_file_mtime_newer": latest_file_mtime_newer,
    "suggested_latest": suggested_latest,
    "suggested_latest_uk": uk_date(suggested_latest),
    "suggested_end_month": suggested_end_month,
    "can_extend_era": can_extend_era,
    "non_xls_newer": non_xls_newer,
    "all_rows_unrecorded": all_rows_unrecorded,
    "inspect_error": inspect_error,
    "stray_warnings": stray_warnings,
    "om_status": om_status,
    "om_src_last": om_src_last,
    "om_src_last_uk": uk_date(om_src_last) if om_src_last else "",
    "om_dst_last": om_dst_last,
    "om_dst_last_uk": uk_date(om_dst_last) if om_dst_last else "",
    "om_effective_src": om_effective_src,
    "om_effective_last": om_effective_last,
    "om_lags": bool(om_effective_last and suggested_latest and om_effective_last < suggested_latest),
}
print(json.dumps(payload))
PY
)"

# Print plain-English pre-flight report and extract shell variables.
eval "$("$PYTHON_BIN" - "$INSPECT_JSON" <<'PY'
import json
import shlex
import sys

d = json.loads(sys.argv[1])
keys = [
    "current_latest",
    "current_end_month",
    "last_era_id",
    "newest_ym",
    "newest_file",
    "suggested_latest",
    "suggested_end_month",
    "om_status",
    "om_src_last",
    "om_effective_src",
    "inspect_error",
]
for k in keys:
    print(f"{k.upper()}={shlex.quote(str(d[k]))}")
print(f"CAN_EXTEND_ERA={1 if d['can_extend_era'] else 0}")
print(f"ALL_ROWS_UNRECORDED={1 if d['all_rows_unrecorded'] else 0}")
print(f"HAS_NON_XLS_NEWER={1 if d['non_xls_newer'] else 0}")
print(f"NEW_MONTHS_COUNT={len(d['new_months'])}")
PY
)"

"$PYTHON_BIN" - "$INSPECT_JSON" <<'PY'
import json
import sys

d = json.loads(sys.argv[1])
print("=== Monthly update check ===")
print(f"Config latest_recorded_date : {d['current_latest']} ({d['current_latest_uk']})")
print(f"Config last era end_month   : {d['current_end_month']} ({d['last_era_id']})")
if d["newest_file"]:
    print(f"Newest V3 spreadsheet       : {d['newest_file']}")
else:
    print("Newest V3 spreadsheet       : none found")

if d["new_months"]:
    print(f"New month(s) detected       : {', '.join(d['new_months'])}")
elif d["latest_file_mtime_newer"]:
    print(f"Updated file detected       : {d['newest_file']} is newer than last build metadata")
else:
    print("New month(s) detected       : none (re-run will refresh checks and summary)")

if d["inspect_error"]:
    print(f"Warning: could not inspect {d['newest_file']}: {d['inspect_error']}")
elif d["all_rows_unrecorded"]:
    print(f"Warning: all rows in {d['newest_file']} appear empty or unrecorded (0/0).")
else:
    print(f"Suggested latest date       : {d['suggested_latest']} ({d['suggested_latest_uk']})")

if d["non_xls_newer"]:
    names = ", ".join(name for _, name in d["non_xls_newer"])
    print(
        f"Warning: newer non-.xls spreadsheet(s) detected ({names}). "
        f"Will not automatically extend {d['last_era_id']} end_month; see "
        "docs/updating_with_new_spreadsheets.md for adding a new method era."
    )
elif d["suggested_end_month"] != d["current_end_month"]:
    print(
        f"Suggested end_month update  : {d['current_end_month']} -> {d['suggested_end_month']}"
    )

print()
print("Open-Meteo Yatton reference:")
if d["om_status"] == "missing_source":
    print("  Not found. Expected data/open_meteo/yatton.csv or example_data/yatton.csv.")
elif d["om_status"] == "dst_newer":
    print(
        f"  Using newer data/open_meteo/yatton.csv (through {d['om_dst_last']}; "
        f"{d['om_dst_last_uk']}) so CLI updates are preserved."
    )
elif d["om_status"] == "dst_only":
    print(
        f"  Using data/open_meteo/yatton.csv (through {d['om_dst_last']}; "
        f"{d['om_dst_last_uk']})."
    )
elif d["om_status"] == "updated_locally":
    print(
        f"  Local update detected in example_data/yatton.csv (through {d['om_src_last']}; "
        f"{d['om_src_last_uk']}). It will be verified and copied to data/open_meteo/."
    )
elif d["om_status"] == "new_local_copy":
    print(
        f"  Ready to copy example_data/yatton.csv to data/open_meteo/ "
        f"(through {d['om_src_last']}; {d['om_src_last_uk']})."
    )
else:
    print(f"  Unchanged since last run (through {d['om_src_last']}; {d['om_src_last_uk']}).")

if d["om_lags"]:
    print(
        f"  Note: yatton.csv ends on {d['om_effective_last']}, before the garden record "
        f"({d['suggested_latest']})."
    )
    print(
        "  To refresh it: run scripts/pull_weather.py or re-run with "
        "scripts/update_month.sh --refresh-open-meteo."
    )

if d["stray_warnings"]:
    print()
    print("Warnings in raw_data/records/ (read-only; nothing was touched):")
    for w in d["stray_warnings"]:
        print(f"  - {w}")
PY

if [[ -n "$INSPECT_ERROR" ]]; then
  printf '\nError: failed to inspect newest workbook; aborting before making changes.\n' >&2
  exit 1
fi

if [[ "$DRY_RUN" -eq 0 && "$REFRESH_OPEN_METEO" -eq 0 && "$OM_STATUS" == "missing_source" ]]; then
  printf '\nError: Open-Meteo reference CSV not found; pass --refresh-open-meteo or restore yatton.csv.\n' >&2
  exit 1
fi

CHOSEN_LATEST="$SUGGESTED_LATEST"
CHOSEN_END_MONTH="$SUGGESTED_END_MONTH"

if [[ "$DRY_RUN" -eq 1 ]]; then
  printf '\nDry run complete: no files were modified and the pipeline was not run.\n'
  if [[ "$CHOSEN_LATEST" != "$CURRENT_LATEST" || "$CHOSEN_END_MONTH" != "$CURRENT_END_MONTH" ]]; then
    printf 'Would update scripts/pipeline_config.json:\n'
    [[ "$CHOSEN_LATEST" != "$CURRENT_LATEST" ]] && printf '  - latest_recorded_date: %s -> %s\n' "$CURRENT_LATEST" "$CHOSEN_LATEST"
    [[ "$CHOSEN_END_MONTH" != "$CURRENT_END_MONTH" ]] && printf '  - %s.end_month: %s -> %s\n' "$LAST_ERA_ID" "$CURRENT_END_MONTH" "$CHOSEN_END_MONTH"
  else
    printf 'No changes needed in scripts/pipeline_config.json.\n'
  fi
  exit 0
fi

if [[ "$AUTO_YES" -eq 0 ]]; then
  printf '\n'
  while true; do
    read -r -p "latest_recorded_date [Enter for ${SUGGESTED_LATEST}, or type YYYY-MM-DD]: " input_date || {
      printf '\nInput closed; aborting without changes.\n' >&2
      exit 1
    }
    input_date="${input_date#"${input_date%%[![:space:]]*}"}"
    input_date="${input_date%"${input_date##*[![:space:]]}"}"
    if [[ -z "$input_date" ]]; then
      CHOSEN_LATEST="$SUGGESTED_LATEST"
      break
    fi
    if [[ "$input_date" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ ]] && \
      "$PYTHON_BIN" -c 'import datetime, sys; datetime.date.fromisoformat(sys.argv[1])' "$input_date" 2>/dev/null; then
      CHOSEN_LATEST="$input_date"
      break
    fi
    printf 'Please enter a valid calendar date in YYYY-MM-DD format.\n'
  done

  if [[ "$CAN_EXTEND_ERA" -eq 1 && "${CHOSEN_LATEST:0:7}" > "$CURRENT_END_MONTH" ]]; then
    CHOSEN_END_MONTH="${CHOSEN_LATEST:0:7}"
  elif [[ "$CAN_EXTEND_ERA" -eq 0 && "${CHOSEN_LATEST:0:7}" > "$CURRENT_END_MONTH" ]]; then
    printf 'Warning: cannot auto-extend %s past %s because newer non-.xls files are present.\n' "$LAST_ERA_ID" "$CURRENT_END_MONTH"
    CHOSEN_END_MONTH="$CURRENT_END_MONTH"
  else
    CHOSEN_END_MONTH="$CURRENT_END_MONTH"
  fi

  if [[ "$CHOSEN_LATEST" != "$CURRENT_LATEST" || "$CHOSEN_END_MONTH" != "$CURRENT_END_MONTH" ]]; then
    printf '\nPlanned config update in scripts/pipeline_config.json:\n'
    [[ "$CHOSEN_LATEST" != "$CURRENT_LATEST" ]] && printf '  - latest_recorded_date: %s -> %s\n' "$CURRENT_LATEST" "$CHOSEN_LATEST"
    [[ "$CHOSEN_END_MONTH" != "$CURRENT_END_MONTH" ]] && printf '  - %s.end_month: %s -> %s\n' "$LAST_ERA_ID" "$CURRENT_END_MONTH" "$CHOSEN_END_MONTH"
  else
    printf '\nNo config change needed in scripts/pipeline_config.json.\n'
  fi

  read -r -p "Proceed with update, pipeline rebuild, and verification? [Y/n]: " confirm || {
    printf '\nInput closed; aborting without changes.\n' >&2
    exit 1
  }
  case "$confirm" in
    ""|[Yy]|[Yy][Ee][Ss])
      ;;
    *)
      printf 'Cancelled; no changes were made.\n'
      exit 0
      ;;
  esac
fi

# Capture previous QC log counts before rebuilding for delta reporting.
PREV_QC_JSON="$("$PYTHON_BIN" - "$LOCAL_DIR/local_qc_log.csv" <<'PY'
import csv
import json
import sys
from pathlib import Path

path = Path(sys.argv[1])
counts: dict[str, int] = {}
if path.exists():
    with path.open("r", encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            key = f"{row.get('category', '')}:{row.get('key', '')}"
            try:
                counts[key] = int(row.get("count", "0") or "0")
            except ValueError:
                pass
print(json.dumps(counts))
PY
)"

CONFIG_MODIFIED=0
CONFIG_BACKUP=""
CONFIG_MODE=""
cleanup() {
  local status=$?
  if [[ "$status" -ne 0 && "$CONFIG_MODIFIED" -eq 1 && -n "$CONFIG_BACKUP" && -f "$CONFIG_BACKUP" ]]; then
    printf '\nPipeline failed; restoring scripts/pipeline_config.json from backup.\n' >&2
    if cp "$CONFIG_BACKUP" "${CONFIG_PATH}.part" 2>/dev/null; then
      [[ -n "$CONFIG_MODE" ]] && chmod "$CONFIG_MODE" "${CONFIG_PATH}.part" 2>/dev/null || true
      mv -f "${CONFIG_PATH}.part" "$CONFIG_PATH" 2>/dev/null || true
    fi
  fi
  rm -f "${CONFIG_PATH}.part" 2>/dev/null || true
  if [[ -n "$CONFIG_BACKUP" && -f "$CONFIG_BACKUP" ]]; then
    rm -f "$CONFIG_BACKUP" 2>/dev/null || true
  fi
}
trap 'exit 130' INT
trap 'exit 143' TERM
trap cleanup EXIT

if [[ "$CHOSEN_LATEST" != "$CURRENT_LATEST" || "$CHOSEN_END_MONTH" != "$CURRENT_END_MONTH" ]]; then
  CONFIG_MODE="$(stat -c '%a' "$CONFIG_PATH" 2>/dev/null || printf '644')"
  CONFIG_BACKUP="$(mktemp)"
  cp "$CONFIG_PATH" "$CONFIG_BACKUP"
  "$PYTHON_BIN" - "$CONFIG_PATH" "$CHOSEN_LATEST" "$CHOSEN_END_MONTH" <<'PY'
import json
import os
import sys
from pathlib import Path

cfg_path = Path(sys.argv[1])
new_latest = sys.argv[2]
new_end_month = sys.argv[3]

data = json.loads(cfg_path.read_text(encoding="utf-8"))
data["station"]["latest_recorded_date"] = new_latest
if new_end_month > data["method_eras"][-1]["end_month"]:
    data["method_eras"][-1]["end_month"] = new_end_month

tmp = cfg_path.with_suffix(cfg_path.suffix + ".part")
orig_mode = cfg_path.stat().st_mode & 0o777
try:
    with tmp.open("w", encoding="utf-8", newline="\n") as fh:
        json.dump(data, fh, indent=2)
        fh.write("\n")
    os.chmod(tmp, orig_mode)
    os.replace(tmp, cfg_path)
except BaseException:
    tmp.unlink(missing_ok=True)
    raise
PY
  CONFIG_MODIFIED=1
  printf '\nUpdated %s (latest_recorded_date=%s, %s.end_month=%s).\n' \
    "$CONFIG_PATH" "$CHOSEN_LATEST" "$LAST_ERA_ID" "$CHOSEN_END_MONTH"
fi

if [[ "$REFRESH_OPEN_METEO" -eq 1 ]]; then
  if [[ -f "scripts/pull_weather.py" ]]; then
    printf '\nRefreshing Open-Meteo Yatton data via scripts/pull_weather.py...\n'
    "$PYTHON_BIN" scripts/pull_weather.py
    if [[ -f "$OM_DST" ]]; then
      OM_EFFECTIVE_SRC="$OM_DST"
    fi
  else
    printf '\nWarning: scripts/pull_weather.py not found; skipping Open-Meteo refresh.\n' >&2
  fi
fi

printf '\nRunning pipeline self-check...\n'
"$PYTHON_BIN" scripts/run_pipeline.py --self-check

printf '\nRunning full pipeline rebuild...\n'
if [[ "$OM_EFFECTIVE_SRC" == "$OM_DST" ]]; then
  "$PYTHON_BIN" scripts/run_pipeline.py --open-meteo-csv "$OM_DST"
else
  "$PYTHON_BIN" scripts/run_pipeline.py
fi

printf '\nVerifying SHA-256 checksums...\n'
(cd "$LOCAL_DIR" && sha256sum -c local_checksums.sha256)
(cd "$OM_DIR" && sha256sum -c checksums.sha256)

if [[ "$VERIFY_IDEMPOTENCE" -eq 1 ]]; then
  printf '\nVerifying idempotence (two extra rebuilds)...\n'
  if [[ "$OM_EFFECTIVE_SRC" == "$OM_DST" ]]; then
    "$PYTHON_BIN" scripts/run_pipeline.py --verify-idempotence --open-meteo-csv "$OM_DST"
  else
    "$PYTHON_BIN" scripts/run_pipeline.py --verify-idempotence
  fi
fi

# Print plain-English "month at a glance" summary card.
"$PYTHON_BIN" - "$CONFIG_PATH" "$LOCAL_DIR/local_monthly.csv" "$LOCAL_DIR/local_daily.csv" "$LOCAL_DIR/local_qc_log.csv" "$PREV_QC_JSON" "$OM_DST" <<'PY'
import csv
import datetime as dt
import json
import sys
from pathlib import Path

cfg = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
monthly_path = Path(sys.argv[2])
daily_path = Path(sys.argv[3])
qc_log_path = Path(sys.argv[4])
prev_qc = json.loads(sys.argv[5])
om_dst = Path(sys.argv[6])

latest_date = cfg["station"]["latest_recorded_date"]
latest_ym = latest_date[:7]
base_cfg = cfg["completeness_rules"]["baseline_period"]
base_start = int(base_cfg["start_year"])
base_end = int(base_cfg["end_year"])
base_min_years = int(base_cfg["min_valid_years_per_month"])

def uk_date(iso_str: str) -> str:
    d = dt.date.fromisoformat(iso_str)
    return f"{d.day} {d.strftime('%B %Y')}"

def month_label(ym: str) -> str:
    d = dt.date.fromisoformat(f"{ym}-01")
    return d.strftime("%B %Y")

def as_float(val: str) -> float | None:
    if val is None or val == "":
        return None
    try:
        return float(val)
    except ValueError:
        return None

def as_int(val: str) -> int:
    try:
        return int(val or "0")
    except ValueError:
        return 0

def fmt_count(n: int) -> str:
    return f"{n:,}" if abs(n) >= 10000 else str(n)

with monthly_path.open("r", encoding="utf-8", newline="") as fh:
    monthly_rows = list(csv.DictReader(fh))

latest_row = None
for row in monthly_rows:
    if row["year_month"] == latest_ym:
        latest_row = row
        break
if latest_row is None and monthly_rows:
    latest_row = monthly_rows[-1]
    latest_ym = latest_row["year_month"]

print()
print("=== Month at a glance ===")
if latest_row is None:
    print("No monthly rows found in data/local/local_monthly.csv.")
    sys.exit(0)

cal_mm = latest_ym[5:7]
print(f"Month               : {month_label(latest_ym)} ({latest_ym})")
print(f"Recorded through    : {uk_date(latest_date)} ({latest_date})")

expected = as_int(latest_row["expected_days"])
valid_t = as_int(latest_row["valid_temp_days"])
valid_p = as_int(latest_row["valid_precip_days"])
temp_gate = latest_row["passes_temp_gate"] == "True"
precip_gate = latest_row["passes_precip_gate"] == "True"

print(
    f"Temperature days    : {valid_t} of {expected} "
    f"({'passes completeness gate' if temp_gate else 'incomplete'})"
)
print(
    f"Rainfall days       : {valid_p} of {expected} "
    f"({'passes completeness gate' if precip_gate else 'incomplete'})"
)

# 1991-2020 baseline for the same calendar month.
base_tmax, base_tmin, base_rain = [], [], []
for row in monthly_rows:
    ym = row["year_month"]
    yr = int(ym[:4])
    if base_start <= yr <= base_end and ym[5:7] == cal_mm:
        if row["passes_temp_gate"] == "True":
            v_hi = as_float(row["temp_max_mean_c"])
            v_lo = as_float(row["temp_min_mean_c"])
            if v_hi is not None:
                base_tmax.append(v_hi)
            if v_lo is not None:
                base_tmin.append(v_lo)
        if row["passes_precip_gate"] == "True":
            v_pr = as_float(row["precip_sum_mm"])
            if v_pr is not None:
                base_rain.append(v_pr)

if temp_gate:
    hi = as_float(latest_row["temp_max_mean_c"])
    lo = as_float(latest_row["temp_min_mean_c"])
    mid = as_float(latest_row["temp_midrange_mean_c"])
    if hi is not None and lo is not None and mid is not None:
        line = f"Mean temperatures   : max {hi:.1f} °C, min {lo:.1f} °C, midrange {mid:.1f} °C"
        if len(base_tmax) >= base_min_years and len(base_tmin) >= base_min_years:
            b_hi = sum(base_tmax) / len(base_tmax)
            b_lo = sum(base_tmin) / len(base_tmin)
            line += (
                f" (vs {base_start}–{base_end}: max {hi - b_hi:+.1f} °C, "
                f"min {lo - b_lo:+.1f} °C)"
            )
        print(line)
else:
    print(
        "Mean temperatures   : withheld until month passes completeness gate "
        "(normal for a partial month or longer gap)"
    )

if precip_gate:
    rain = as_float(latest_row["precip_sum_mm"])
    if rain is not None:
        line = f"Total rainfall      : {rain:.1f} mm"
        if len(base_rain) >= base_min_years:
            b_rain = sum(base_rain) / len(base_rain)
            pct = ((rain - b_rain) / b_rain * 100.0) if b_rain > 0 else 0.0
            line += (
                f" (vs {base_start}–{base_end} avg {b_rain:.1f} mm: "
                f"{rain - b_rain:+.1f} mm, {pct:+.0f}%)"
            )
        print(line)
else:
    print("Total rainfall      : withheld until month passes completeness gate")

wet_days = latest_row["wet_days_ge_1mm"] or "n/a"
frost_days = latest_row["frost_days_le_0c"] or "n/a"
trace_days = as_int(latest_row["trace_days"])
repeat_days = as_int(latest_row["repeat_days"])
print(
    f"Day counts          : wet (>= 1 mm) {wet_days}, trace {trace_days}, "
    f"frost (<= 0 °C) {frost_days}, repeat/holiday {repeat_days}"
)

# QC alerts: unexpected log entries + latest-month daily flags.
watched_keys = [
    ("ingest_event", "parse_error"),
    ("ingest_event", "unit_anomaly"),
    ("ingest_event", "duplicate_date_detected"),
    ("ingest_event", "min_gt_max_inversion"),
    ("ingest_event", "trace_nonzero_rain_conflict"),
    ("qc_flag", "temp_swapped"),
]
curr_qc: dict[str, int] = {}
with qc_log_path.open("r", encoding="utf-8", newline="") as fh:
    for row in csv.DictReader(fh):
        key = f"{row.get('category', '')}:{row.get('key', '')}"
        curr_qc[key] = as_int(row.get("count", "0"))

print()
print("Quality checks:")
any_new = False
for cat, key in watched_keys:
    fk = f"{cat}:{key}"
    c = curr_qc.get(fk, 0)
    p = prev_qc.get(fk, 0)
    delta = c - p
    if delta > 0:
        any_new = True
        print(f"  - ALERT: {key} increased by {fmt_count(delta)} (now {fmt_count(c)})")
    elif c > 0:
        print(f"  - {key}: {fmt_count(c)} total (unchanged from previous run)")
if not any_new:
    print("  - Zero new unexpected QC issues detected in the archive log.")

latest_month_flagged = []
with daily_path.open("r", encoding="utf-8", newline="") as fh:
    for row in csv.DictReader(fh):
        if row["date"].startswith(latest_ym):
            flags = [f for f in row.get("qc_flag", "").split(";") if f and f not in ("ok", "trace", "repeat_entry")]
            if flags:
                latest_month_flagged.append((row["date"], ";".join(flags)))

if latest_month_flagged:
    print(f"  - Flagged days in {latest_ym}:")
    for d_str, fl in latest_month_flagged:
        print(f"      {d_str}: {fl}")
else:
    print(f"  - No unusual day flags in {latest_ym}.")

om_last = ""
if om_dst.exists():
    with om_dst.open("r", encoding="utf-8", newline="") as fh:
        r = csv.DictReader(fh)
        for row in r:
            if row.get("date"):
                om_last = row["date"]
if om_last and om_last < latest_date:
    print()
    print(
        f"Reminder: data/open_meteo/yatton.csv runs to {om_last} "
        f"({uk_date(om_last)}), before {uk_date(latest_date)}."
    )
    print(
        "Run scripts/pull_weather.py (or scripts/update_month.sh --refresh-open-meteo) "
        "when you want fresh Open-Meteo context."
    )
PY

if [[ "$VERIFY_IDEMPOTENCE" -eq 0 ]]; then
  printf '\nTip: after major updates or config edits, run scripts/update_month.sh --verify-idempotence\n'
fi
printf 'Plain English summary: update finished cleanly and all checksums passed.\n'
