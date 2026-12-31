#!/usr/bin/env bash
# Unified CLI launcher for Yatton weather exports (A4 report, A5 booklet, and 3:4 PNG carousel).
set -euo pipefail

usage() {
  cat <<'EOF'
Usage: scripts/generate_report.sh [report|booklet|social|all] [options]

Generate printable and shareable exports from the Yatton garden weather archive.
Defaults to target 'all' and output directory 'dev/exports'.

Targets:
  report          Export the multi-page A4 PDF report
  booklet         Export the foldable 8-page A5 booklet (2 A4 landscape sheets)
  social          Export the 5-card 3:4 PNG carousel (1080 x 1440 px)
  all             Export all three formats (default)

Options:
  --year YYYY     Year to export (default: latest complete year)
  --out DIR       Output directory (default: dev/exports)
  --print         A4 report: rotate landscape pages to portrait A4 and strip digital links
  --duplex        A4 report: duplex print mode (implies --print, gutter, multiple of 4 pages)
  --reader-order  A5 booklet: sequential 8-page A5 preview for screen reading
  --print-safe    A4 report and A5 booklet: apply ink-saving print-safe overrides
  --zip           3:4 social carousel: also bundle the 5 PNGs into a ZIP archive
  -h, --help      Show this help text and exit
EOF
}

TARGET="all"
YEAR_ARG=()
OUT_DIR="dev/exports"
OUT_EXPLICIT=0
FLAG_PRINT=0
FLAG_DUPLEX=0
FLAG_READER_ORDER=0
FLAG_PRINT_SAFE=0
FLAG_ZIP=0

if [[ $# -gt 0 ]]; then
  case "$1" in
    report|booklet|social|all)
      TARGET="$1"
      shift
      ;;
  esac
fi

while [[ $# -gt 0 ]]; do
  case "$1" in
    --year)
      if [[ $# -lt 2 ]]; then
        printf 'Error: --year requires a YYYY value.\n' >&2
        exit 2
      fi
      YEAR_ARG=("--year" "$2")
      shift 2
      ;;
    --out)
      if [[ $# -lt 2 ]]; then
        printf 'Error: --out requires a directory path.\n' >&2
        exit 2
      fi
      OUT_DIR="$2"
      OUT_EXPLICIT=1
      shift 2
      ;;
    --print)
      FLAG_PRINT=1
      shift
      ;;
    --duplex)
      FLAG_DUPLEX=1
      shift
      ;;
    --reader-order)
      FLAG_READER_ORDER=1
      shift
      ;;
    --print-safe)
      FLAG_PRINT_SAFE=1
      shift
      ;;
    --zip)
      FLAG_ZIP=1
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

if [[ "$OUT_EXPLICIT" -eq 1 && "$OUT_DIR" != /* ]]; then
  OUT_DIR="$PWD/$OUT_DIR"
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$REPO_ROOT"

if [[ -x ".venv/bin/python" ]]; then
  PYTHON_BIN=".venv/bin/python"
else
  PYTHON_BIN="python3"
fi

check_imports() {
  local modules="$1"
  local label="$2"
  local install_hint="${3:--r requirements-exports.txt}"
  local err
  if ! err="$("$PYTHON_BIN" -c "import ${modules}" 2>&1)"; then
    printf 'Error: failed to import packages needed for %s (%s).\n' "$label" "$modules" >&2
    [[ -n "$err" ]] && printf '%s\n' "$err" >&2
    printf 'Install them with: %s -m pip install %s\n' "$PYTHON_BIN" "$install_hint" >&2
    exit 1
  fi
}

run_report() {
  check_imports "reportlab" "A4 PDF report"
  local cmd=("$PYTHON_BIN" "scripts/export_report.py" "--out" "$OUT_DIR")
  [[ ${#YEAR_ARG[@]} -gt 0 ]] && cmd+=("${YEAR_ARG[@]}")
  [[ "$FLAG_PRINT" -eq 1 ]] && cmd+=("--print")
  [[ "$FLAG_DUPLEX" -eq 1 ]] && cmd+=("--duplex")
  [[ "$FLAG_PRINT_SAFE" -eq 1 ]] && cmd+=("--print-safe")
  "${cmd[@]}"
}

run_booklet() {
  check_imports "reportlab" "A5 booklet"
  local cmd=("$PYTHON_BIN" "scripts/export_booklet.py" "--out" "$OUT_DIR")
  [[ ${#YEAR_ARG[@]} -gt 0 ]] && cmd+=("${YEAR_ARG[@]}")
  [[ "$FLAG_READER_ORDER" -eq 1 ]] && cmd+=("--reader-order")
  [[ "$FLAG_PRINT_SAFE" -eq 1 ]] && cmd+=("--print-safe")
  "${cmd[@]}"
}

run_social() {
  check_imports "PIL, plotly, kaleido" "3:4 PNG carousel" "-r requirements.txt -r requirements-exports.txt"
  local cmd=("$PYTHON_BIN" "scripts/export_social.py" "--out" "$OUT_DIR")
  [[ ${#YEAR_ARG[@]} -gt 0 ]] && cmd+=("${YEAR_ARG[@]}")
  [[ "$FLAG_ZIP" -eq 1 ]] && cmd+=("--zip")
  "${cmd[@]}"
}

case "$TARGET" in
  report)
    run_report
    ;;
  booklet)
    run_booklet
    ;;
  social)
    run_social
    ;;
  all)
    run_report
    run_booklet
    run_social
    ;;
esac

printf 'Plain English summary: export finished cleanly into %s.\n' "$OUT_DIR"
