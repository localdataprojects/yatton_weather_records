#!/usr/bin/env python3
# Pure-Python Open-Meteo daily archive client for Yatton (no Streamlit dependencies).
from __future__ import annotations

import csv
import hashlib
import math
import os
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable
from zoneinfo import ZoneInfo

import requests

ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
TIMEZONE = "Europe/London"

# Yatton coordinates matching data/open_meteo/yatton.csv and local_metadata.json.
YATTON_LAT = 51.39
YATTON_LON = -2.82

MIN_START_DATE = date(1940, 1, 1)
ARCHIVE_LAG_DAYS = 5

CHUNK_YEARS = 10
PAUSE_SECONDS = 2.0
REQUEST_TIMEOUT = 60
MAX_RETRIES = 3
RETRY_BASE_SECONDS = 5.0
RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}

WMO_CODES: dict[int, str] = {
    0: "Clear sky",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Fog",
    48: "Depositing rime fog",
    51: "Light drizzle",
    53: "Moderate drizzle",
    55: "Dense drizzle",
    56: "Light freezing drizzle",
    57: "Dense freezing drizzle",
    61: "Slight rain",
    63: "Moderate rain",
    65: "Heavy rain",
    66: "Light freezing rain",
    67: "Heavy freezing rain",
    71: "Slight snowfall",
    73: "Moderate snowfall",
    75: "Heavy snowfall",
    77: "Snow grains",
    80: "Slight rain showers",
    81: "Moderate rain showers",
    82: "Violent rain showers",
    85: "Slight snow showers",
    86: "Heavy snow showers",
    95: "Thunderstorm",
    96: "Thunderstorm with slight hail",
    99: "Thunderstorm with heavy hail",
}

DAILY_FIELDS: list[str] = [
    "weather_code",
    "temperature_2m_max",
    "temperature_2m_min",
    "temperature_2m_mean",
    "relative_humidity_2m_mean",
    "precipitation_sum",
    "snowfall_sum",
    "precipitation_hours",
    "wind_speed_10m_max",
    "wind_speed_10m_mean",
    "wind_gusts_10m_max",
    "wind_gusts_10m_mean",
    "wind_gusts_10m_min",
    "wind_direction_10m_dominant",
    "cloud_cover_mean",
    "surface_pressure_mean",
    "surface_pressure_max",
    "surface_pressure_min",
    "sunrise",
    "sunset",
    "daylight_duration",
    "sunshine_duration",
]

CSV_HEADERS: list[str] = [
    "date",
    "temp_max_c",
    "temp_min_c",
    "temp_mean_c",
    "rel_humidity_mean_pct",
    "precip_mm",
    "snowfall_cm",
    "precip_hours",
    "wind_max_kmh",
    "wind_mean_kmh",
    "wind_gusts_max_kmh",
    "wind_gusts_mean_kmh",
    "wind_gusts_min_kmh",
    "wind_dir_dominant_deg",
    "cloud_cover_mean_pct",
    "surface_pressure_mean_hpa",
    "surface_pressure_max_hpa",
    "surface_pressure_min_hpa",
    "sunrise",
    "sunset",
    "daylight_hours",
    "sunshine_hours",
    "weather_code",
    "summary",
]

CSV_COLUMN_TO_API_FIELD: dict[str, str] = {
    "temp_max_c": "temperature_2m_max",
    "temp_min_c": "temperature_2m_min",
    "temp_mean_c": "temperature_2m_mean",
    "rel_humidity_mean_pct": "relative_humidity_2m_mean",
    "precip_mm": "precipitation_sum",
    "snowfall_cm": "snowfall_sum",
    "precip_hours": "precipitation_hours",
    "wind_max_kmh": "wind_speed_10m_max",
    "wind_mean_kmh": "wind_speed_10m_mean",
    "wind_gusts_max_kmh": "wind_gusts_10m_max",
    "wind_gusts_mean_kmh": "wind_gusts_10m_mean",
    "wind_gusts_min_kmh": "wind_gusts_10m_min",
    "wind_dir_dominant_deg": "wind_direction_10m_dominant",
    "cloud_cover_mean_pct": "cloud_cover_mean",
    "surface_pressure_mean_hpa": "surface_pressure_mean",
    "surface_pressure_max_hpa": "surface_pressure_max",
    "surface_pressure_min_hpa": "surface_pressure_min",
    "sunrise": "sunrise",
    "sunset": "sunset",
    "daylight_hours": "daylight_duration",
    "sunshine_hours": "sunshine_duration",
    "weather_code": "weather_code",
    "summary": "weather_code",
}

_ASTRONOMICAL_COLUMNS: frozenset[str] = frozenset({"sunrise", "sunset", "daylight_hours"})
_METEOROLOGICAL_COL_INDICES: tuple[int, ...] = tuple(
    idx for idx, col in enumerate(CSV_HEADERS) if idx > 0 and col not in _ASTRONOMICAL_COLUMNS
)


def _format_hhmm(raw: str | None) -> str:
    """Extract HH:MM from an Open-Meteo ISO timestamp string."""
    if raw is None:
        return ""
    text = str(raw).strip()
    if not text:
        return ""
    if "T" in text:
        return text.split("T", 1)[1][:5]
    return text


def latest_available_date() -> date:
    """Return the latest reliable archive date (today in Europe/London minus lag)."""
    return datetime.now(ZoneInfo(TIMEZONE)).date() - timedelta(days=ARCHIVE_LAG_DAYS)


def round_coord(value: float) -> float:
    """Round coordinates to 2 decimal places (~1.1 km) to match reanalysis grids."""
    numeric = float(value)
    if not math.isfinite(numeric):
        raise ValueError(f"Coordinate must be a finite number, got {value!r}.")
    return round(numeric, 2)


def add_years_clamped(base_date: date, years: int) -> date:
    """Shift a date forward by whole years, clamping 29 February to 28 February."""
    try:
        return base_date.replace(year=base_date.year + years)
    except ValueError:
        return base_date.replace(year=base_date.year + years, day=28)


def build_date_chunks(start: date, end: date, years: int = CHUNK_YEARS) -> list[tuple[date, date]]:
    """Split [start, end] into consecutive, non-overlapping year chunks."""
    if years <= 0:
        raise ValueError("Chunk size in years must be positive.")
    chunks: list[tuple[date, date]] = []
    chunk_start = start
    while chunk_start <= end:
        next_start = add_years_clamped(chunk_start, years)
        chunk_end = min(next_start - timedelta(days=1), end)
        chunks.append((chunk_start, chunk_end))
        chunk_start = next_start
    return chunks


def compute_incremental_range(
    existing_end: date | None,
    target_end: date,
    start_date: date = MIN_START_DATE,
) -> list[tuple[date, date]]:
    """Return the missing date range needed to bring a CSV up to target_end."""
    if existing_end is None:
        return [(start_date, target_end)] if start_date <= target_end else []
    next_day = existing_end + timedelta(days=1)
    if next_day > target_end:
        return []
    return [(next_day, target_end)]


def estimate_api_weight(
    ranges: list[tuple[date, date]],
    chunk_years: int = CHUNK_YEARS,
    field_count: int | None = None,
) -> tuple[int, int]:
    """Return (chunk_count, approx_weighted_calls) across the given date ranges."""
    chunks: list[tuple[date, date]] = []
    total_days = 0
    for r_start, r_end in ranges:
        if r_start <= r_end:
            chunks.extend(build_date_chunks(r_start, r_end, chunk_years))
            total_days += (r_end - r_start).days + 1
    if total_days <= 0:
        return 0, 0
    n_vars = len(DAILY_FIELDS) if field_count is None else max(1, field_count)
    approx_calls = max(1, round((n_vars / 10.0) * max(1.0, total_days / 14.0)))
    return len(chunks), approx_calls


def parse_retry_after(header_value: str | None, default: float) -> float:
    """Return a bounded wait duration in seconds from a Retry-After header."""
    if header_value is None:
        return default
    try:
        parsed = float(header_value)
    except ValueError:
        return default
    if not math.isfinite(parsed):
        return default
    return min(max(parsed, 1.0), 60.0)


def _extract_utc_offset_seconds(payload: dict) -> int:
    raw = payload.get("utc_offset_seconds")
    if isinstance(raw, (int, float)) and not isinstance(raw, bool) and math.isfinite(raw):
        return int(raw)
    return 0


def _shift_iso_timestamp_to_utc(raw: object, offset_seconds: int) -> object:
    if not isinstance(raw, str):
        return raw
    text = raw.strip()
    if not text:
        return raw
    try:
        dt_val = datetime.fromisoformat(text)
    except ValueError:
        return raw
    if dt_val.tzinfo is not None:
        dt_val = dt_val.astimezone(timezone.utc).replace(tzinfo=None)
    else:
        dt_val = dt_val - timedelta(seconds=offset_seconds)
    return dt_val.strftime("%Y-%m-%dT%H:%M")


def _normalise_daily_sun_times_to_utc(daily: dict, utc_offset_seconds: int) -> dict:
    """Normalise daily sunrise/sunset timestamps to GMT/UTC regardless of fetch season."""
    if not utc_offset_seconds:
        return daily
    normalised = dict(daily)
    for key in ("sunrise", "sunset"):
        series = normalised.get(key)
        if isinstance(series, list):
            normalised[key] = [
                _shift_iso_timestamp_to_utc(val, utc_offset_seconds) for val in series
            ]
    return normalised


def fetch_archive_chunk(
    session: requests.Session,
    lat: float,
    lon: float,
    start: date,
    end: date,
    on_retry: Callable[[str], None] | None = None,
    daily_fields: list[str] | None = None,
) -> tuple[dict, float | None]:
    """Fetch one archive date chunk with retry/backoff for rate limits and timeouts."""
    fields = daily_fields if daily_fields is not None else DAILY_FIELDS
    params = {
        "latitude": round_coord(lat),
        "longitude": round_coord(lon),
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "daily": ",".join(fields),
        # Keep archive daily boundaries pinned to UTC/GMT year-round (avoid BST shifts).
        "timezone": "GMT",
    }

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            response = session.get(ARCHIVE_URL, params=params, timeout=REQUEST_TIMEOUT)
            if response.status_code in RETRYABLE_STATUS_CODES:
                if attempt == MAX_RETRIES:
                    response.raise_for_status()
                wait = parse_retry_after(
                    response.headers.get("Retry-After"),
                    default=RETRY_BASE_SECONDS * attempt,
                )
                if on_retry:
                    on_retry(
                        f"HTTP {response.status_code}; retrying in {wait:.1f}s "
                        f"(attempt {attempt}/{MAX_RETRIES})..."
                    )
                time.sleep(wait)
                continue

            if response.status_code >= 400:
                try:
                    err_payload = response.json()
                except ValueError:
                    err_payload = None
                if isinstance(err_payload, dict) and err_payload.get("error"):
                    reason = err_payload.get("reason") or f"HTTP {response.status_code}"
                    raise RuntimeError(f"Open-Meteo archive API error: {reason}")
                response.raise_for_status()

            try:
                payload = response.json()
            except ValueError as exc:
                raise RuntimeError("Invalid JSON payload from Open-Meteo archive API.") from exc
            if not isinstance(payload, dict):
                raise RuntimeError(
                    "Unexpected non-object JSON payload from Open-Meteo archive API."
                )
            if payload.get("error"):
                reason = payload.get("reason") or "Unknown API error"
                raise RuntimeError(f"Open-Meteo archive API error: {reason}")
            daily = payload.get("daily")
            if not isinstance(daily, dict) or not isinstance(daily.get("time"), list):
                raise RuntimeError("Open-Meteo archive response is missing 'daily' time data.")
            daily = _normalise_daily_sun_times_to_utc(daily, _extract_utc_offset_seconds(payload))
            raw_elev = payload.get("elevation")
            elev = float(raw_elev) if raw_elev is not None else None
            return daily, elev

        except (requests.Timeout, requests.ConnectionError) as exc:
            if attempt == MAX_RETRIES:
                raise
            wait = RETRY_BASE_SECONDS * attempt
            if on_retry:
                on_retry(
                    f"Network error ({exc}); retrying in {wait:.1f}s "
                    f"(attempt {attempt}/{MAX_RETRIES})..."
                )
            time.sleep(wait)

    raise RuntimeError(f"Failed to fetch chunk {start} to {end}")


def _format_cell_value(col: str, value: object) -> object:
    if col in {"daylight_hours", "sunshine_hours"}:
        return round(float(value) / 3600.0, 2) if value is not None else ""
    if col in {"sunrise", "sunset"}:
        return _format_hhmm(None if value is None else str(value))
    if col == "summary":
        return "" if value is None else WMO_CODES.get(int(value), f"Unknown ({value})")
    return "" if value is None else value


def format_rows(daily: dict) -> list[list]:
    """Convert an Open-Meteo daily response dictionary into 24-column CSV rows."""
    value_cols = CSV_HEADERS[1:]
    series = [daily[CSV_COLUMN_TO_API_FIELD[col]] for col in value_cols]
    formatted: list[list] = []
    for row_vals in zip(daily["time"], *series, strict=True):
        day = row_vals[0]
        formatted.append(
            [day]
            + [
                _format_cell_value(col, val)
                for col, val in zip(value_cols, row_vals[1:], strict=True)
            ]
        )
    return formatted


def trim_trailing_empty_rows(rows: list[list]) -> tuple[list[list], int]:
    """Drop trailing placeholder rows where all meteorological columns are empty."""
    trimmed = 0
    expected_len = len(CSV_HEADERS)
    while rows:
        last = rows[-1]
        values = (
            (last[i] for i in _METEOROLOGICAL_COL_INDICES)
            if len(last) == expected_len
            else last[1:]
        )
        if not all(value is None or value == "" for value in values):
            break
        rows.pop()
        trimmed += 1
    return rows, trimmed


def fetch_date_ranges(
    lat: float,
    lon: float,
    ranges: list[tuple[date, date]],
    on_progress: Callable[[int, int, date, date], None] | None = None,
    on_retry: Callable[[str], None] | None = None,
    session: requests.Session | None = None,
) -> tuple[list[list], float | None, int]:
    """Fetch one or more date ranges in chunks and return (rows, elevation_m, trimmed)."""
    chunks: list[tuple[date, date]] = []
    for r_start, r_end in ranges:
        if r_start <= r_end:
            chunks.extend(build_date_chunks(r_start, r_end, CHUNK_YEARS))

    if not chunks:
        return [], None, 0

    all_rows: list[list] = []
    elevation_m: float | None = None
    owns_session = session is None
    sess = session or requests.Session()

    try:
        for index, (chunk_start, chunk_end) in enumerate(chunks, start=1):
            if on_progress:
                on_progress(index, len(chunks), chunk_start, chunk_end)
            daily, elev = fetch_archive_chunk(
                sess,
                lat=lat,
                lon=lon,
                start=chunk_start,
                end=chunk_end,
                on_retry=on_retry,
            )
            if elevation_m is None and elev is not None:
                elevation_m = elev
            all_rows.extend(format_rows(daily))
            if index < len(chunks):
                time.sleep(PAUSE_SECONDS)
    finally:
        if owns_session:
            sess.close()

    all_rows, trimmed = trim_trailing_empty_rows(all_rows)
    return all_rows, elevation_m, trimmed


def read_weather_csv_bounds(path: Path) -> tuple[date | None, date | None, int]:
    """Return (first_date, last_date, row_count) for an Open-Meteo daily CSV."""
    if not path.is_file():
        return None, None, 0
    first_date: date | None = None
    last_date: date | None = None
    count = 0
    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.reader(fh)
        header = next(reader, None)
        header_clean = [h.strip() for h in header] if header else []
        date_idx = header_clean.index("date") if "date" in header_clean else 0
        for row in reader:
            if not row or date_idx >= len(row):
                continue
            raw_date = row[date_idx].strip()
            if not raw_date:
                continue
            try:
                parsed = date.fromisoformat(raw_date[:10])
            except ValueError:
                continue
            if first_date is None or parsed < first_date:
                first_date = parsed
            if last_date is None or parsed > last_date:
                last_date = parsed
            count += 1
    return first_date, last_date, count


def merge_and_write_weather_csv_atomic(
    path: Path, new_rows: list[list]
) -> tuple[date | None, date | None, int]:
    """Merge new_rows into existing CSV by date, sort ascending, and write atomically (LF)."""
    rows_by_date: dict[str, list] = {}
    if path.is_file():
        with path.open("r", encoding="utf-8", newline="") as fh:
            reader = csv.reader(fh)
            header = next(reader, None)
            if header:
                header_clean = [h.strip() for h in header]
                if "date" not in header_clean:
                    raise ValueError(f"Existing CSV {path} is missing a 'date' column.")
                col_map = [
                    header_clean.index(col) if col in header_clean else None for col in CSV_HEADERS
                ]
                date_pos = col_map[0]
                for row in reader:
                    if not row:
                        continue
                    raw_key = (
                        row[date_pos].strip()[:10]
                        if date_pos is not None and date_pos < len(row)
                        else ""
                    )
                    if not raw_key:
                        continue
                    try:
                        key = date.fromisoformat(raw_key).isoformat()
                    except ValueError:
                        continue
                    mapped = [
                        row[idx] if idx is not None and idx < len(row) else "" for idx in col_map
                    ]
                    mapped[0] = key
                    rows_by_date[key] = mapped

    for row in new_rows:
        if not row or not str(row[0]).strip():
            continue
        raw_key = str(row[0]).strip()[:10]
        key = date.fromisoformat(raw_key).isoformat()
        padded = ["" if val is None else val for val in row]
        padded.extend([""] * max(0, len(CSV_HEADERS) - len(padded)))
        padded[0] = key
        rows_by_date[key] = padded[: len(CSV_HEADERS)]

    sorted_keys = sorted(rows_by_date.keys())
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(path.name + ".part")
    try:
        with tmp_path.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.writer(fh, lineterminator="\n")
            writer.writerow(CSV_HEADERS)
            for key in sorted_keys:
                writer.writerow(rows_by_date[key])
        os.replace(tmp_path, path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise

    if not sorted_keys:
        return None, None, 0
    return (
        date.fromisoformat(sorted_keys[0]),
        date.fromisoformat(sorted_keys[-1]),
        len(sorted_keys),
    )


def sha256_file(path: Path) -> str:
    """Compute SHA-256 hex digest for a file."""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_sha256_checksum_atomic(csv_path: Path, checksum_name: str = "checksums.sha256") -> Path:
    """Write a sibling SHA-256 checksum file atomically with UTF-8 and LF endings."""
    checksum_path = csv_path.parent / checksum_name
    line = f"{sha256_file(csv_path)}  {csv_path.name}\n"
    tmp_path = checksum_path.with_name(checksum_path.name + ".part")
    try:
        with tmp_path.open("w", encoding="utf-8", newline="\n") as fh:
            fh.write(line)
        os.replace(tmp_path, checksum_path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise
    return checksum_path
