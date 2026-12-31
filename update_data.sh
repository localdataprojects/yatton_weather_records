#!/usr/bin/env bash
# Rebuild all core local, Open-Meteo, and homogenised datasets and verify checksums end to end.
set -euo pipefail

REFIT_HOMOG=0
ALLOW_UPDATED_REF=0
VERIFY_IDEMPOTENCE=0
CHECK_REPO=0
SKIP_PIPELINE=0

usage() {
  cat <<'EOF'
Usage: ./update_data.sh [options]

Rebuilds all core datasets in data/local/ and data/open_meteo/ (including the
homogenised companion dataset local_daily_homogenised.csv), updates checksums,
and verifies cross-file reconciliation.

Options:
  --refit-homog              Refit the M3b_harm1_cov_ridge homogenisation model
                             from scratch (pure ERA5 1984-2016) instead of using
                             locked coefficients from scripts/pipeline_config.json.
  --allow-updated-reference  Warn rather than fail if data/open_meteo/yatton.csv
                             has been updated (different SHA-256 from the locked
                             2016 ERA5 fit snapshot).
  --skip-pipeline            Skip scripts/run_pipeline.py and only rebuild and
                             verify the homogenised dataset.
  --verify-idempotence       Run byte-identical idempotence checks for both
                             run_pipeline.py and homogenise_station.py.
  --check-repo               Run make check (ruff lint and pytest) afterwards.
  -h, --help                 Show this help text and exit.
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --refit-homog)
      REFIT_HOMOG=1
      shift
      ;;
    --allow-updated-reference)
      ALLOW_UPDATED_REF=1
      shift
      ;;
    --skip-pipeline)
      SKIP_PIPELINE=1
      shift
      ;;
    --verify-idempotence)
      VERIFY_IDEMPOTENCE=1
      shift
      ;;
    --check-repo)
      CHECK_REPO=1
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
cd "$SCRIPT_DIR"

CONFIG_PATH="scripts/pipeline_config.json"
LOCAL_DIR="data/local"
OM_DIR="data/open_meteo"

# Prefer .venv/bin/python when it has runtime deps (xlrd, numpy, pandas), else python3.
PYTHON_BIN=""
for candidate in ".venv/bin/python" "python3"; do
  if [[ "$candidate" == ".venv/bin/python" && ! -x "$candidate" ]]; then
    continue
  fi
  if command -v "$candidate" >/dev/null 2>&1 || [[ -x "$candidate" ]]; then
    if "$candidate" -c 'import xlrd, numpy, pandas' >/dev/null 2>&1; then
      PYTHON_BIN="$candidate"
      break
    fi
  fi
done

if [[ -z "$PYTHON_BIN" ]]; then
  printf 'Error: no Python interpreter with xlrd, numpy, and pandas found.\n' >&2
  printf 'Check .venv/bin/python or install runtime packages from requirements.txt.\n' >&2
  exit 1
fi

for req in "$CONFIG_PATH" "scripts/run_pipeline.py" "scripts/homogenise_station.py"; do
  if [[ ! -f "$req" ]]; then
    printf 'Error: required file not found: %s\n' "$req" >&2
    exit 1
  fi
done

printf '=== yattonweather data update (%s) ===\n' "$PYTHON_BIN"

if [[ "$SKIP_PIPELINE" -eq 0 ]]; then
  printf '\n[1/4] Running core pipeline (scripts/run_pipeline.py)...\n'
  "$PYTHON_BIN" scripts/run_pipeline.py --config "$CONFIG_PATH"
else
  printf '\n[1/4] Skipping core pipeline (--skip-pipeline).\n'
fi

printf '\n[2/4] Updating homogenised deliverable (scripts/homogenise_station.py)...\n'
HOMOG_ARGS=(
  --config "$CONFIG_PATH"
  --local-daily "$LOCAL_DIR/local_daily.csv"
  --open-meteo-csv "$OM_DIR/yatton.csv"
  --output-dir "$LOCAL_DIR"
)
if [[ "$REFIT_HOMOG" -eq 1 ]]; then
  HOMOG_ARGS+=(--refit)
fi
if [[ "$ALLOW_UPDATED_REF" -eq 1 ]]; then
  HOMOG_ARGS+=(--allow-updated-reference)
fi
"$PYTHON_BIN" scripts/homogenise_station.py "${HOMOG_ARGS[@]}"

printf '\n[3/4] Verifying SHA-256 checksums...\n'
(cd "$LOCAL_DIR" && sha256sum -c local_checksums.sha256)
(cd "$OM_DIR" && sha256sum -c checksums.sha256)

printf '\n[4/4] Verifying cross-file reconciliation and dataset invariants...\n'
"$PYTHON_BIN" - "$CONFIG_PATH" "$LOCAL_DIR" "$OM_DIR" <<'PY'
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path("scripts").resolve()))
import ingest_station  # noqa: E402
import run_pipeline  # noqa: E402

cfg_path = Path(sys.argv[1])
local_dir = Path(sys.argv[2])
om_dir = Path(sys.argv[3])

cfg = ingest_station.load_config(cfg_path)
station_id = cfg["station"]["station_id"]
om_filename = cfg["open_meteo_deliverable"]["filename"]
run_pipeline.reconcile_and_verify(
    local_dir=local_dir,
    om_dir=om_dir,
    station_id=station_id,
    om_filename=om_filename,
    config=cfg,
)
meta = json.loads((local_dir / f"{station_id}_metadata.json").read_text(encoding="utf-8"))
hmeta = json.loads((local_dir / f"{station_id}_homog_metadata.json").read_text(encoding="utf-8"))
print(
    f"Verified: {meta['date_span']['start']} to {meta['date_span']['end']} | "
    f"workbooks={meta['source_workbook_count']} | "
    f"homog_rows={hmeta['row_counts']['total_rows']} "
    f"({hmeta['row_counts']['adjusted_rows']} adjusted)"
)
PY

if [[ "$VERIFY_IDEMPOTENCE" -eq 1 ]]; then
  printf '\n[Extra] Verifying byte-identical idempotence...\n'
  "$PYTHON_BIN" scripts/run_pipeline.py --config "$CONFIG_PATH" --verify-idempotence
  HOMOG_IDEMP_ARGS=(
    --config "$CONFIG_PATH"
    --local-daily "$LOCAL_DIR/local_daily.csv"
    --open-meteo-csv "$OM_DIR/yatton.csv"
    --verify-idempotence
  )
  if [[ "$REFIT_HOMOG" -eq 1 ]]; then
    HOMOG_IDEMP_ARGS+=(--refit)
  fi
  if [[ "$ALLOW_UPDATED_REF" -eq 1 ]]; then
    HOMOG_IDEMP_ARGS+=(--allow-updated-reference)
  fi
  "$PYTHON_BIN" scripts/homogenise_station.py "${HOMOG_IDEMP_ARGS[@]}"
fi

if [[ "$CHECK_REPO" -eq 1 ]]; then
  printf '\n[Extra] Running make check (ruff and pytest)...\n'
  make check
fi

printf '\nDone. All core and homogenised datasets are up to date and verified.\n'
