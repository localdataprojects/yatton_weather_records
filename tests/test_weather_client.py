# Offline unit tests for scripts/weather_client.py and scripts/pull_weather.py.
from __future__ import annotations

import hashlib
import subprocess
import sys
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock, patch

import pull_weather
import pytest
import weather_client

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_weather_client_has_no_streamlit_import() -> None:
    src = (REPO_ROOT / "scripts" / "weather_client.py").read_text(encoding="utf-8")
    assert "import streamlit" not in src
    assert "from streamlit" not in src


def test_chunking_and_incremental_range() -> None:
    chunks = weather_client.build_date_chunks(date(2000, 1, 1), date(2015, 6, 30), years=10)
    assert chunks == [
        (date(2000, 1, 1), date(2009, 12, 31)),
        (date(2010, 1, 1), date(2015, 6, 30)),
    ]
    assert weather_client.compute_incremental_range(
        None, date(2026, 12, 10), date(2026, 12, 1)
    ) == [(date(2026, 12, 1), date(2026, 12, 10))]
    assert weather_client.compute_incremental_range(date(2026, 12, 5), date(2026, 12, 10)) == [
        (date(2026, 12, 6), date(2026, 12, 10))
    ]
    assert weather_client.compute_incremental_range(date(2026, 12, 10), date(2026, 12, 10)) == []


def test_parse_retry_after_bounds() -> None:
    assert weather_client.parse_retry_after(None, 5.0) == 5.0
    assert weather_client.parse_retry_after("not-a-number", 5.0) == 5.0
    assert weather_client.parse_retry_after("0.1", 5.0) == 1.0
    assert weather_client.parse_retry_after("120", 5.0) == 60.0
    assert weather_client.parse_retry_after("12.5", 5.0) == 12.5


def test_format_rows_and_trim_trailing_empty() -> None:
    daily = {"time": ["2026-01-01", "2026-01-02"]}
    for field in weather_client.DAILY_FIELDS:
        if field == "sunrise":
            daily[field] = ["2026-01-01T08:15", "2026-01-02T08:15"]
        elif field == "sunset":
            daily[field] = ["2026-01-01T16:12", "2026-01-02T16:13"]
        elif field == "daylight_duration":
            daily[field] = [28800, 28860]
        elif field == "sunshine_duration":
            daily[field] = [7200, None]
        elif field == "weather_code":
            daily[field] = [3, None]
        elif field == "temperature_2m_max":
            daily[field] = [9.5, None]
        else:
            daily[field] = [1.0, None]

    rows = weather_client.format_rows(daily)
    assert len(rows) == 2
    assert len(rows[0]) == len(weather_client.CSV_HEADERS) == 24
    assert rows[0][weather_client.CSV_HEADERS.index("sunrise")] == "08:15"
    assert rows[0][weather_client.CSV_HEADERS.index("sunshine_hours")] == 2.0
    assert rows[0][weather_client.CSV_HEADERS.index("summary")] == "Overcast"

    trimmed, count = weather_client.trim_trailing_empty_rows(rows)
    assert count == 1
    assert len(trimmed) == 1
    assert trimmed[0][0] == "2026-01-01"


def test_fetch_archive_chunk_retries_on_429() -> None:
    resp_429 = MagicMock(status_code=429, headers={"Retry-After": "1"})
    resp_ok = MagicMock(status_code=200, headers={})
    resp_ok.json.return_value = {
        "utc_offset_seconds": 3600,
        "elevation": 9.0,
        "daily": {
            "time": ["2026-07-01"],
            "sunrise": ["2026-07-01T05:00"],
            "sunset": ["2026-07-01T21:30"],
        },
    }
    session = MagicMock()
    session.get.side_effect = [resp_429, resp_ok]
    retries: list[str] = []

    with patch("weather_client.time.sleep") as sleep_mock:
        daily, elev = weather_client.fetch_archive_chunk(
            session,
            weather_client.YATTON_LAT,
            weather_client.YATTON_LON,
            date(2026, 7, 1),
            date(2026, 7, 1),
            on_retry=retries.append,
            daily_fields=["sunrise", "sunset"],
        )

    sleep_mock.assert_called_once_with(1.0)
    assert session.get.call_args.kwargs["params"]["timezone"] == "GMT"
    assert len(retries) == 1
    assert elev == 9.0
    assert daily["sunrise"] == ["2026-07-01T04:00"]
    assert daily["sunset"] == ["2026-07-01T20:30"]


def test_atomic_merge_and_checksum_and_cli_status_dry_run(tmp_path: Path) -> None:
    csv_path = tmp_path / "yatton.csv"
    row1 = ["2026-01-01"] + [""] * 23
    row1[1] = "8.0"
    row2 = ["2026-01-02"] + [""] * 23
    row2[1] = "9.0"

    start_d, end_d, total = weather_client.merge_and_write_weather_csv_atomic(
        csv_path, [row2, row1]
    )
    assert (start_d, end_d, total) == (date(2026, 1, 1), date(2026, 1, 2), 2)
    assert b"\r\n" not in csv_path.read_bytes()

    chk = weather_client.write_sha256_checksum_atomic(csv_path)
    expected_sha = hashlib.sha256(csv_path.read_bytes()).hexdigest()
    assert chk.read_text(encoding="utf-8").strip() == f"{expected_sha}  yatton.csv"

    pull_script = REPO_ROOT / "scripts" / "pull_weather.py"
    res_status = subprocess.run(
        [
            sys.executable,
            str(pull_script),
            "--output",
            str(csv_path),
            "--end",
            "2026-01-05",
            "--status",
        ],
        capture_output=True,
        text=True,
    )
    assert res_status.returncode == 0, res_status.stderr
    assert "2026-01-01 to 2026-01-02" in res_status.stdout
    assert "2026-01-03 to 2026-01-05" in res_status.stdout

    res_dry = subprocess.run(
        [
            sys.executable,
            str(pull_script),
            "--output",
            str(csv_path),
            "--end",
            "2026-01-05",
            "--dry-run",
        ],
        capture_output=True,
        text=True,
    )
    assert res_dry.returncode == 0, res_dry.stderr
    assert "Dry run" in res_dry.stdout
    assert "2026-01-03 to 2026-01-05" in res_dry.stdout

    with pytest.raises(ValueError):
        weather_client.build_date_chunks(date(2026, 1, 1), date(2026, 1, 2), years=0)


def test_fetch_archive_chunk_surfaces_400_reason_and_rejects_bad_json() -> None:
    resp_400 = MagicMock(status_code=400)
    resp_400.json.return_value = {"error": True, "reason": "Invalid range"}
    sess = MagicMock()
    sess.get.return_value = resp_400
    with pytest.raises(RuntimeError, match="Invalid range"):
        weather_client.fetch_archive_chunk(
            sess,
            weather_client.YATTON_LAT,
            weather_client.YATTON_LON,
            date(2026, 7, 1),
            date(2026, 7, 1),
        )

    resp_bad_json = MagicMock(status_code=200)
    resp_bad_json.json.side_effect = ValueError("not json")
    sess.get.return_value = resp_bad_json
    with pytest.raises(RuntimeError, match="Invalid JSON"):
        weather_client.fetch_archive_chunk(
            sess,
            weather_client.YATTON_LAT,
            weather_client.YATTON_LON,
            date(2026, 7, 1),
            date(2026, 7, 1),
        )

    resp_no_time = MagicMock(status_code=200)
    resp_no_time.json.return_value = {"daily": {}}
    sess.get.return_value = resp_no_time
    with pytest.raises(RuntimeError, match="missing 'daily' time data"):
        weather_client.fetch_archive_chunk(
            sess,
            weather_client.YATTON_LAT,
            weather_client.YATTON_LON,
            date(2026, 7, 1),
            date(2026, 7, 1),
        )


def test_merge_weather_csv_remaps_columns_validates_dates_and_cleans_part(
    tmp_path: Path,
) -> None:
    csv_path = tmp_path / "yatton.csv"
    csv_path.write_text(
        "summary,temp_max_c,date\n"
        "Overcast,10.5,2026-01-01\n",
        encoding="utf-8",
    )
    new_row = ["2026-01-02", "12.0"] + [""] * (len(weather_client.CSV_HEADERS) - 2)
    weather_client.merge_and_write_weather_csv_atomic(csv_path, [new_row])
    lines = csv_path.read_text(encoding="utf-8").splitlines()
    assert lines[0].split(",") == weather_client.CSV_HEADERS
    assert lines[1].split(",")[weather_client.CSV_HEADERS.index("temp_max_c")] == "10.5"
    assert lines[1].split(",")[weather_client.CSV_HEADERS.index("summary")] == "Overcast"

    before = csv_path.read_text(encoding="utf-8")
    with pytest.raises(ValueError):
        weather_client.merge_and_write_weather_csv_atomic(csv_path, [["not-a-date", "1.0"]])
    assert csv_path.read_text(encoding="utf-8") == before

    with patch("weather_client.os.replace", side_effect=OSError("disk full")):
        with pytest.raises(OSError):
            weather_client.merge_and_write_weather_csv_atomic(csv_path, [])
        assert not (tmp_path / "yatton.csv.part").exists()
        with pytest.raises(OSError):
            weather_client.write_sha256_checksum_atomic(csv_path)
        assert not (tmp_path / "checksums.sha256.part").exists()


def test_pull_weather_rejects_dir_and_handles_fetch_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert pull_weather.main(["--output", str(tmp_path)]) == 2
    assert "directory" in capsys.readouterr().err

    out_csv = tmp_path / "yatton.csv"
    with patch("weather_client.fetch_date_ranges", side_effect=RuntimeError("API down")):
        rc = pull_weather.main(["--output", str(out_csv), "--end", "2026-01-05"])
    assert rc == 1
    assert "API down" in capsys.readouterr().err
