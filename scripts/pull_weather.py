#!/usr/bin/env python3
# Yatton-only CLI tool for incrementally refreshing data/open_meteo/yatton.csv from Open-Meteo.
from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path
from typing import Iterable

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import weather_client  # noqa: E402

DEFAULT_OUTPUT = SCRIPTS_DIR.parent / "data/open_meteo/yatton.csv"


def _parse_iso_date(raw: str) -> date:
    try:
        return date.fromisoformat(raw)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"Invalid date '{raw}'. Use YYYY-MM-DD format.") from exc


def _format_count(value: int) -> str:
    return f"{value:,}" if abs(value) >= 10000 else str(value)


def _format_uk_date(value: date) -> str:
    return f"{value.day} {value.strftime('%B %Y')}"


def _parse_args(argv: Iterable[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Incrementally refresh Yatton daily Open-Meteo context data "
            "(default: data/open_meteo/yatton.csv)."
        )
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help="Path to the Yatton Open-Meteo CSV file (default: data/open_meteo/yatton.csv).",
    )
    parser.add_argument(
        "--end",
        type=_parse_iso_date,
        default=None,
        help="Target end date YYYY-MM-DD (default: today in Europe/London minus 5 days).",
    )
    parser.add_argument(
        "--status",
        action="store_true",
        help="Print current stored date range and exit without calling the API.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help=(
            "Show the planned fetch range and API weight without calling the API or writing files."
        ),
    )
    return parser.parse_args(argv)


def main(argv: Iterable[str] | None = None) -> int:
    args = _parse_args(argv)
    output_path: Path = args.output
    if output_path.is_dir():
        print(f"Error: output path is a directory: {output_path}", file=sys.stderr)
        return 2
    max_date = weather_client.latest_available_date()
    target_end = args.end or max_date

    if target_end > max_date:
        print(
            f"Error: end date cannot be later than {max_date.isoformat()} "
            f"({weather_client.ARCHIVE_LAG_DAYS}-day reanalysis lag).",
            file=sys.stderr,
        )
        return 2
    if target_end < weather_client.MIN_START_DATE:
        print(
            f"Error: end date cannot be earlier than {weather_client.MIN_START_DATE.isoformat()}.",
            file=sys.stderr,
        )
        return 2

    ex_start, ex_end, row_count = weather_client.read_weather_csv_bounds(output_path)
    missing_ranges = weather_client.compute_incremental_range(
        existing_end=ex_end,
        target_end=target_end,
        start_date=weather_client.MIN_START_DATE,
    )

    if args.status:
        print("Yatton Open-Meteo archive status:")
        print(f"  File            : {output_path}")
        if row_count > 0 and ex_start is not None and ex_end is not None:
            print(
                f"  Stored range    : {ex_start.isoformat()} to {ex_end.isoformat()} "
                f"({_format_count(row_count)} days)"
            )
            print(f"  Latest stored   : {_format_uk_date(ex_end)}")
        else:
            print("  Stored range    : none (file missing or empty)")
        print(
            f"  Latest reliable : {max_date.isoformat()} "
            f"({_format_uk_date(max_date)}; {weather_client.ARCHIVE_LAG_DAYS}-day lag)"
        )
        if missing_ranges:
            r_start, r_end = missing_ranges[0]
            days = (r_end - r_start).days + 1
            print(
                f"  Update available: {r_start.isoformat()} to {r_end.isoformat()} "
                f"({_format_count(days)} day(s))"
            )
        else:
            print("  Update available: no (already up to date)")
        return 0

    if not missing_ranges:
        print(
            f"Yatton Open-Meteo data is already up to date "
            f"(stored through {ex_end.isoformat() if ex_end else 'none'}; "
            f"target {target_end.isoformat()})."
        )
        return 0

    chunk_count, approx_calls = weather_client.estimate_api_weight(missing_ranges)
    range_desc = ", ".join(f"{s.isoformat()} to {e.isoformat()}" for s, e in missing_ranges)

    if args.dry_run:
        print("Dry run (no network calls or file writes):")
        print(f"  Target file     : {output_path}")
        print(
            f"  Coordinates     : {weather_client.YATTON_LAT:.2f}° N, "
            f"{abs(weather_client.YATTON_LON):.2f}° W (Yatton)"
        )
        print(f"  Planned range   : {range_desc}")
        print(
            f"  Request estimate: {chunk_count} chunk(s), "
            f"~{_format_count(approx_calls)} weighted API call(s)"
        )
        return 0

    def on_progress(idx: int, total: int, cs: date, ce: date) -> None:
        print(f"  [{idx}/{total}] Fetching {cs.isoformat()} to {ce.isoformat()}...")

    def on_retry(msg: str) -> None:
        print(f"    {msg}")

    print(
        f"Refreshing Yatton Open-Meteo data for {range_desc} "
        f"({chunk_count} chunk(s), ~{_format_count(approx_calls)} weighted API call(s))..."
    )
    try:
        rows, _elev, trimmed = weather_client.fetch_date_ranges(
            lat=weather_client.YATTON_LAT,
            lon=weather_client.YATTON_LON,
            ranges=missing_ranges,
            on_progress=on_progress,
            on_retry=on_retry,
        )
        if trimmed:
            print(f"  Skipped {trimmed} trailing day(s) with no data yet.")
        if ex_end is not None:
            rows = [r for r in rows if r and date.fromisoformat(str(r[0])[:10]) > ex_end]
        if not rows:
            print("  No populated new days available yet; file unchanged.")
            return 0

        new_start, new_end, total_rows = weather_client.merge_and_write_weather_csv_atomic(
            output_path, rows
        )
        checksum_path = weather_client.write_sha256_checksum_atomic(output_path)
    except (
        weather_client.requests.RequestException,
        RuntimeError,
        ValueError,
        OSError,
    ) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(
        f"Updated {output_path}: {new_start} to {new_end} ({_format_count(total_rows)} total days)."
    )
    print(f"Updated checksum: {checksum_path}")
    print("Plain English summary: Yatton Open-Meteo data updated cleanly.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
