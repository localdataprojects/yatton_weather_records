#!/usr/bin/env python3
# Era-aware lossless ingestion of definitive V3 weather spreadsheets into original and tidy CSVs.
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import math
import os
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

try:
    import xlrd
except ImportError:
    xlrd = None  # type: ignore[assignment]

ODS_NS = {
    "table": "urn:oasis:names:tc:opendocument:xmlns:table:1.0",
    "text": "urn:oasis:names:tc:opendocument:xmlns:text:1.0",
    "office": "urn:oasis:names:tc:opendocument:xmlns:office:1.0",
}
DATE_DMY_RE = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")
DATE_ISO_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})(?:[T\s].*)?$")
DEFAULT_TRACE_TOKENS = {"tr", "trace", "t", "<0.01", "<0.1", "*"}


@dataclass
class RawCell:
    kind: str  # empty, number, bool, date, text, error
    value: Any


def atomic_write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    try:
        with tmp.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=fieldnames, lineterminator="\n")
            writer.writeheader()
            for row in rows:
                writer.writerow(row)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def load_config(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def resolve_era(year_month: str, eras: list[dict[str, Any]]) -> dict[str, Any] | None:
    for era in eras:
        if era["start_month"] <= year_month <= era["end_month"]:
            return era
    return None


def validate_open_meteo_header(csv_path: Path, expected_cols: list[str]) -> list[str]:
    with csv_path.open("r", encoding="utf-8", newline="") as fh:
        header = [c.strip() for c in next(csv.reader(fh))]
    if header != expected_cols:
        raise ValueError(
            f"Open-Meteo header mismatch in {csv_path.name}: "
            f"expected {len(expected_cols)} cols {expected_cols}, got {len(header)} cols {header}"
        )
    return header


def parse_dmy_or_iso_date(
    raw_cell: RawCell, datemode: int = 0
) -> tuple[dt.date | None, str | None]:
    """Parse strictly day-first (DD/MM/YYYY), ISO (YYYY-MM-DD), or Excel serial date."""
    if raw_cell.kind in ("date", "number") and isinstance(raw_cell.value, (int, float)):
        if xlrd is None:
            return None, "xlrd_missing_for_serial_date"
        try:
            y, m, d, *_ = xlrd.xldate_as_tuple(raw_cell.value, datemode)
            return dt.date(y, m, d), None
        except Exception as exc:
            return None, f"invalid_excel_date:{raw_cell.value}:{exc}"
    if raw_cell.kind == "text":
        txt = str(raw_cell.value).strip()
        if not txt:
            return None, None
        m_dmy = DATE_DMY_RE.match(txt)
        if m_dmy:
            day_i, mon_i, year_i = int(m_dmy.group(1)), int(m_dmy.group(2)), int(m_dmy.group(3))
            try:
                return dt.date(year_i, mon_i, day_i), None
            except ValueError:
                return None, f"invalid_dmy_date:{txt}"
        m_iso = DATE_ISO_RE.match(txt)
        if m_iso:
            year_i, mon_i, day_i = int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3))
            try:
                return dt.date(year_i, mon_i, day_i), None
            except ValueError:
                return None, f"invalid_iso_date:{txt}"
        return None, f"unparsed_date:{txt}"
    return None, None


def format_raw_scalar(cell: RawCell, precision: int | None = None) -> str:
    if cell.kind == "empty":
        return ""
    if cell.kind == "bool":
        return "TRUE" if bool(cell.value) else "FALSE"
    if cell.kind == "number":
        num = float(cell.value)
        if precision is not None:
            return f"{num:.{precision}f}"
        if num.is_integer():
            return str(int(num))
        return f"{num:g}"
    if cell.kind == "error":
        return f"#ERR({cell.value})"
    return str(cell.value).strip()


def parse_flag(cell: RawCell, trace_tokens: set[str]) -> tuple[bool, bool]:
    """Return (is_truthy, is_present)."""
    if cell.kind == "empty":
        return False, False
    if cell.kind == "bool":
        return bool(cell.value), True
    if cell.kind == "number":
        v = float(cell.value)
        return (v != 0.0 if math.isfinite(v) else False), True
    if cell.kind == "text":
        tok = str(cell.value).strip().lower()
        if not tok:
            return False, False
        if tok in {"true", "1", "yes", "y"} or tok in trace_tokens:
            return True, True
        if tok in {"false", "0", "no", "n"}:
            return False, True
        return False, True
    return False, True


def try_float(cell: RawCell) -> float | None:
    if cell.kind == "number":
        v = float(cell.value)
        return v if math.isfinite(v) else None
    if cell.kind == "text":
        txt = str(cell.value).strip()
        if not txt:
            return None
        try:
            v = float(txt)
            return v if math.isfinite(v) else None
        except ValueError:
            return None
    return None


def fmt_metric(val: float | None, decimals: int) -> str:
    if val is None or not math.isfinite(val):
        return ""
    r = round(val, decimals)
    if r == 0.0:
        return "0.0"
    # Keep up to 2 decimal places without forced noise on exact zeros
    s = f"{r:.{decimals}f}"
    if "." in s:
        s = s.rstrip("0")
        if s.endswith("."):
            s += "0"
    return s


def read_xls_rows(
    path: Path, target_sheet: str, ignored_tab_keywords: list[str]
) -> tuple[str, int, list[list[RawCell]], list[tuple[str, str]], dict[tuple[int, int], str], int]:
    """Read an .xls sheet into RawCell rows."""
    if xlrd is None:
        raise RuntimeError("xlrd is required to read .xls files (run with system python3).")
    try:
        wb = xlrd.open_workbook(str(path), formatting_info=True)
    except Exception:
        wb = xlrd.open_workbook(str(path), formatting_info=False)

    sheets = wb.sheets()
    if not sheets:
        return target_sheet, wb.datemode, [], [], {}, 0

    excluded_tabs: list[tuple[str, str]] = []
    non_ignored: list[Any] = []
    chosen = None
    target_low = target_sheet.strip().lower()
    for s in sheets:
        low = s.name.strip().lower()
        is_target = low == target_low
        is_ignored = any(k in low for k in ignored_tab_keywords)
        if is_ignored and not is_target:
            excluded_tabs.append((s.name, "ignored_tab_keyword"))
        elif not is_ignored:
            non_ignored.append(s)
        if is_target:
            chosen = s
    if chosen is None:
        chosen = non_ignored[0] if non_ignored else sheets[0]

    comments: dict[tuple[int, int], str] = {}
    if hasattr(chosen, "cell_note_map") and chosen.cell_note_map:
        for (r, c), note in chosen.cell_note_map.items():
            if note and note.text:
                comments[(r, c)] = note.text.strip()
    merged_count = len(chosen.merged_cells) if hasattr(chosen, "merged_cells") else 0

    rows: list[list[RawCell]] = []
    for r in range(chosen.nrows):
        row: list[RawCell] = []
        for c in range(chosen.ncols):
            ct = chosen.cell_type(r, c)
            cv = chosen.cell_value(r, c)
            if ct in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK):
                row.append(RawCell("empty", ""))
            elif ct == xlrd.XL_CELL_NUMBER:
                row.append(RawCell("number", float(cv)))
            elif ct == xlrd.XL_CELL_BOOLEAN:
                row.append(RawCell("bool", int(cv) == 1))
            elif ct == xlrd.XL_CELL_DATE:
                row.append(RawCell("date", float(cv)))
            elif ct == xlrd.XL_CELL_ERROR:
                row.append(RawCell("error", cv))
            else:
                txt = str(cv).strip()
                row.append(RawCell("empty", "") if txt == "" else RawCell("text", txt))
        rows.append(row)
    return chosen.name, wb.datemode, rows, excluded_tabs, comments, merged_count


def read_ods_rows(
    path: Path, target_sheet: str, ignored_tab_keywords: list[str]
) -> tuple[str, int, list[list[RawCell]], list[tuple[str, str]], dict[tuple[int, int], str], int]:
    """Read an .ods sheet via Python stdlib zipfile + ElementTree."""
    with zipfile.ZipFile(path, "r") as zf:
        xml_bytes = zf.read("content.xml")
    root = ET.fromstring(xml_bytes)

    tables = root.findall(".//table:table", ODS_NS)
    excluded_tabs: list[tuple[str, str]] = []
    non_ignored_tables: list[ET.Element] = []
    chosen_tbl = None
    chosen_name = ""
    t_attr = f"{{{ODS_NS['table']}}}name"
    target_low = target_sheet.strip().lower()
    for tbl in tables:
        name = tbl.attrib.get(t_attr, "")
        low = name.strip().lower()
        is_target = low == target_low
        is_ignored = any(k in low for k in ignored_tab_keywords)
        if is_ignored and not is_target:
            excluded_tabs.append((name, "ignored_tab_keyword"))
        elif not is_ignored:
            non_ignored_tables.append(tbl)
        if is_target:
            chosen_tbl = tbl
            chosen_name = name
    if chosen_tbl is None and tables:
        chosen_tbl = non_ignored_tables[0] if non_ignored_tables else tables[0]
        chosen_name = chosen_tbl.attrib.get(t_attr, "Sheet1")
    if chosen_tbl is None:
        return target_sheet, 0, [], excluded_tabs, {}, 0

    row_tag = f"{{{ODS_NS['table']}}}table-row"
    hdr_rows_tag = f"{{{ODS_NS['table']}}}table-header-rows"
    row_grp_tag = f"{{{ODS_NS['table']}}}table-row-group"
    cell_tag = f"{{{ODS_NS['table']}}}table-cell"
    cov_cell_tag = f"{{{ODS_NS['table']}}}covered-table-cell"
    rep_r_attr = f"{{{ODS_NS['table']}}}number-rows-repeated"
    rep_c_attr = f"{{{ODS_NS['table']}}}number-columns-repeated"
    vtype_attr = f"{{{ODS_NS['office']}}}value-type"
    date_attr = f"{{{ODS_NS['office']}}}date-value"
    val_attr = f"{{{ODS_NS['office']}}}value"
    bool_attr = f"{{{ODS_NS['office']}}}boolean-value"

    def iter_table_rows(parent: ET.Element) -> Any:
        for child in parent:
            if child.tag == row_tag:
                yield child
            elif child.tag in (hdr_rows_tag, row_grp_tag):
                yield from iter_table_rows(child)

    max_cols = 20
    rows: list[list[RawCell]] = []
    comments: dict[tuple[int, int], str] = {}
    for tr in iter_table_rows(chosen_tbl):
        rep_r = int(tr.attrib.get(rep_r_attr, "1"))
        row: list[RawCell] = []
        pending_comments: list[tuple[int, str]] = []
        for tc in tr:
            if tc.tag not in (cell_tag, cov_cell_tag):
                continue
            rep_c = int(tc.attrib.get(rep_c_attr, "1"))
            if tc.tag == cov_cell_tag:
                cell = RawCell("empty", "")
            else:
                vtype = tc.attrib.get(vtype_attr, "")
                if vtype == "date":
                    raw_d = tc.attrib.get(date_attr, "").strip()
                    cell = RawCell("text", raw_d) if raw_d else RawCell("empty", "")
                elif vtype == "boolean":
                    cell = RawCell("bool", tc.attrib.get(bool_attr, "false").lower() == "true")
                elif vtype in ("float", "currency", "percentage"):
                    raw_v = tc.attrib.get(val_attr, "")
                    if raw_v == "":
                        cell = RawCell("empty", "")
                    else:
                        try:
                            num_v = float(raw_v)
                            cell = (
                                RawCell("number", num_v)
                                if math.isfinite(num_v)
                                else RawCell("text", raw_v)
                            )
                        except ValueError:
                            cell = RawCell("text", raw_v)
                else:
                    txt = "\n".join(
                        "".join(p.itertext()) for p in tc.findall("text:p", ODS_NS)
                    ).strip()
                    cell = RawCell("text", txt) if txt else RawCell("empty", "")
                ann_txt = "\n".join(
                    "".join(p.itertext())
                    for p in tc.findall("office:annotation/text:p", ODS_NS)
                ).strip()
                if ann_txt and len(row) < max_cols:
                    pending_comments.append((len(row), ann_txt))
            remaining = max_cols - len(row)
            if remaining <= 0:
                break
            row.extend([cell] * min(rep_c, remaining))
            if len(row) >= max_cols:
                break
        if rep_r > 20 and all(c.kind == "empty" for c in row):
            continue
        for _ in range(min(rep_r, 50)):
            row_idx = len(rows)
            rows.append(row[:max_cols])
            for c_idx, ann in pending_comments:
                comments[(row_idx, c_idx)] = ann
    return chosen_name, 0, rows, excluded_tabs, comments, 0


def col_letter(idx: int) -> str:
    return chr(ord("A") + idx) if 0 <= idx < 26 else f"C{idx + 1}"


def extract_month_records(
    *,
    file_path: Path,
    year_month: str,
    era: dict[str, Any],
    provenance: str,
    config: dict[str, Any],
    datemode_override: int | None = None,
    rekey_info: dict[str, str] | None = None,
    log_entries: list[dict[str, str]],
    raw_rows_override: tuple[str, int, list[list[RawCell]]] | None = None,
) -> list[dict[str, Any]]:
    """Extract lossless daily records from a single monthly workbook."""
    rel_name = file_path.name
    ignored_tabs = config["file_selection"]["ignored_tab_keywords"]
    target_sheet = era["sheet_name"]
    if provenance == "v2_fallback":
        target_sheet = config["file_selection"]["approved_recoveries"][year_month]["sheet_name"]

    if raw_rows_override is not None:
        sheet_name, datemode, rows = raw_rows_override
        excluded_tabs: list[tuple[str, str]] = []
        comments: dict[tuple[int, int], str] = {}
        merged_count = 0
    elif file_path.suffix.lower() == ".ods":
        sheet_name, datemode, rows, excluded_tabs, comments, merged_count = read_ods_rows(
            file_path, target_sheet, ignored_tabs
        )
    else:
        sheet_name, datemode, rows, excluded_tabs, comments, merged_count = read_xls_rows(
            file_path, target_sheet, ignored_tabs
        )

    if datemode_override is not None:
        datemode = datemode_override

    for tname, reason in excluded_tabs:
        log_entries.append(
            {
                "event_type": "excluded_tab",
                "year_month": year_month,
                "date": "",
                "source_file": rel_name,
                "source_row": "",
                "detail": f"tab={tname}; reason={reason}",
            }
        )
    if merged_count > 0:
        log_entries.append(
            {
                "event_type": "merged_cells_detected",
                "year_month": year_month,
                "date": "",
                "source_file": rel_name,
                "source_row": "",
                "detail": f"merged_cells={merged_count}",
            }
        )

    col_map = era["columns"]
    header_row = int(era.get("header_row", 0))
    known_footers = {s.lower() for s in era["footer_rules"]["known_labels"]}
    excl_unlabelled = bool(era["footer_rules"].get("exclude_unlabelled_numeric_rows", True))
    trace_tokens = {t.lower() for t in era["trace_encoding"].get("text_tokens", [])}
    sent_tokens = {t.lower() for t in era["missing_day_sentinels"].get("text_tokens", [])}
    zero_pair_needs_v0 = bool(
        era["missing_day_sentinels"].get("zero_temp_pair_requires_valid_flag_0", True)
    )
    temp_unit = era["temp_unit"]
    precip_unit = era["precip_unit"]
    conversion = era["conversion"]
    decimals = int(config["rounding"]["metric_decimals"])
    obs_note = config["station"]["obs_time_note_default"]
    drop_spillover = bool(config["file_selection"].get("drop_out_of_month_spillover", True))
    exp_y, exp_m = map(int, year_month.split("-"))

    def cell_at(row: list[RawCell], col_idx: int | None) -> RawCell:
        if col_idx is None or col_idx >= len(row):
            return RawCell("empty", "")
        return row[col_idx]

    extracted: list[dict[str, Any]] = []
    in_footer = False

    for r_idx in range(header_row + 1, len(rows)):
        row = rows[r_idx]
        excel_row_num = r_idx + 1  # 1-indexed spreadsheet row
        if all(c.kind == "empty" for c in row):
            continue

        c0 = cell_at(row, col_map["date"])
        c1 = cell_at(row, col_map["temp_min"])

        # Detect footer text rows
        if c0.kind == "text":
            txt0 = str(c0.value).strip()
            if txt0 and not DATE_DMY_RE.match(txt0) and not DATE_ISO_RE.match(txt0):
                if txt0.lower() in known_footers:
                    in_footer = True
                    log_entries.append(
                        {
                            "event_type": "footer_known",
                            "year_month": year_month,
                            "date": "",
                            "source_file": rel_name,
                            "source_row": str(excel_row_num),
                            "detail": f"label={txt0}",
                        }
                    )
                    continue
                if extracted and not txt0[0].isdigit():
                    in_footer = True
                    log_entries.append(
                        {
                            "event_type": "footer_other",
                            "year_month": year_month,
                            "date": "",
                            "source_file": rel_name,
                            "source_row": str(excel_row_num),
                            "detail": f"label={txt0}",
                        }
                    )
                    continue

        # Detect unlabelled numeric/blank footer rows
        if c0.kind == "empty":
            if excl_unlabelled or c1.kind in ("number", "error"):
                log_entries.append(
                    {
                        "event_type": "footer_unlabelled_row",
                        "year_month": year_month,
                        "date": "",
                        "source_file": rel_name,
                        "source_row": str(excel_row_num),
                        "detail": f"col1={format_raw_scalar(c1)}",
                    }
                )
            continue

        if in_footer:
            log_entries.append(
                {
                    "event_type": "row_after_footer_skipped",
                    "year_month": year_month,
                    "date": "",
                    "source_file": rel_name,
                    "source_row": str(excel_row_num),
                    "detail": f"col0={format_raw_scalar(c0)}",
                }
            )
            continue

        parsed_date, date_err = parse_dmy_or_iso_date(c0, datemode)
        if date_err or parsed_date is None:
            log_entries.append(
                {
                    "event_type": "invalid_date",
                    "year_month": year_month,
                    "date": "",
                    "source_file": rel_name,
                    "source_row": str(excel_row_num),
                    "detail": date_err or f"empty_or_unparsed:{c0.value}",
                }
            )
            continue

        # Apply Gate A approved re-key (e.g. 2004-05 file containing 2005-05-xx dates)
        orig_date_iso = parsed_date.isoformat()
        status_flags: list[str] = []
        if provenance != "v3_xls":
            status_flags.append(f"recovered_{provenance}")
        if rekey_info is not None:
            fy, fm = map(int, rekey_info["from_year_month"].split("-"))
            ty, tm = map(int, rekey_info["to_year_month"].split("-"))
            if parsed_date.year == fy and parsed_date.month == fm:
                parsed_date = dt.date(ty, tm, parsed_date.day)
                status_flags.append(f"rekeyed_from_{orig_date_iso}")
                log_entries.append(
                    {
                        "event_type": "date_rekeyed_approved",
                        "year_month": year_month,
                        "date": parsed_date.isoformat(),
                        "source_file": rel_name,
                        "source_row": str(excel_row_num),
                        "detail": (
                            f"from={orig_date_iso}; to={parsed_date.isoformat()}; "
                            f"{rekey_info['reason']}"
                        ),
                    }
                )

        # Drop 31-row out-of-month spillover rows
        if parsed_date.year != exp_y or parsed_date.month != exp_m:
            if drop_spillover:
                log_entries.append(
                    {
                        "event_type": "spillover_row_dropped",
                        "year_month": year_month,
                        "date": parsed_date.isoformat(),
                        "source_file": rel_name,
                        "source_row": str(excel_row_num),
                        "detail": f"expected_month={year_month}; sheet_date={orig_date_iso}",
                    }
                )
                continue

        date_iso = parsed_date.isoformat()
        min_cell = cell_at(row, col_map.get("temp_min"))
        max_cell = cell_at(row, col_map.get("temp_max"))
        rain_cell = cell_at(row, col_map.get("rainfall"))
        tr_cell = cell_at(row, col_map.get("trace"))
        rep_cell = cell_at(row, col_map.get("repeat"))
        vf_cell = cell_at(row, col_map.get("valid_flag"))
        sum_cell = cell_at(row, col_map.get("summary"))
        com_cell = cell_at(row, col_map.get("comment"))

        # Check cell comments attached to this row
        row_comments = [
            f"{col_letter(c)}:{txt}" for (rr, c), txt in sorted(comments.items()) if rr == r_idx
        ]
        if row_comments:
            log_entries.append(
                {
                    "event_type": "cell_comment",
                    "year_month": year_month,
                    "date": date_iso,
                    "source_file": rel_name,
                    "source_row": str(excel_row_num),
                    "detail": "; ".join(row_comments),
                }
            )
        comment_parts = [p for p in (format_raw_scalar(com_cell), "; ".join(row_comments)) if p]
        comment_str = " | ".join(comment_parts)
        summary_str = format_raw_scalar(sum_cell)

        raw_min_str = format_raw_scalar(min_cell)
        raw_max_str = format_raw_scalar(max_cell)
        raw_rain_str = (
            format_raw_scalar(rain_cell, precision=2 if precip_unit == "in" else None)
            if rain_cell.kind == "number"
            else format_raw_scalar(rain_cell)
        )
        raw_tr_str = format_raw_scalar(tr_cell)
        raw_rep_str = format_raw_scalar(rep_cell)
        raw_vf_str = format_raw_scalar(vf_cell)

        # Parse trace and repeat flags
        is_trace, _ = parse_flag(tr_cell, trace_tokens)
        if rain_cell.kind == "text" and str(rain_cell.value).strip().lower() in trace_tokens:
            is_trace = True
            status_flags.append("trace_in_precip_token")
        is_repeat, _ = parse_flag(rep_cell, set())

        # Parse valid_flag
        vf_num = try_float(vf_cell)
        is_valid0 = vf_num == 0.0

        # Parse numeric values
        min_val = try_float(min_cell)
        max_val = try_float(max_cell)
        rain_val = try_float(rain_cell)

        # Check text sentinels and Excel error values
        for label, cell, parsed_val in (
            ("temp_min", min_cell, min_val),
            ("temp_max", max_cell, max_val),
            ("rainfall", rain_cell, rain_val),
        ):
            if cell.kind == "error":
                status_flags.append(f"unparseable_{label}")
                log_entries.append(
                    {
                        "event_type": "unparseable_value",
                        "year_month": year_month,
                        "date": date_iso,
                        "source_file": rel_name,
                        "source_row": str(excel_row_num),
                        "detail": f"{label}={format_raw_scalar(cell)}",
                    }
                )
            elif cell.kind == "text":
                tok = str(cell.value).strip().lower()
                if label == "rainfall" and tok in trace_tokens:
                    continue
                if tok in sent_tokens:
                    status_flags.append(f"sentinel_text_{label}")
                    if label == "temp_min":
                        min_val = None
                    elif label == "temp_max":
                        max_val = None
                    else:
                        rain_val = None
                elif parsed_val is None:
                    status_flags.append(f"unparseable_{label}")
                    log_entries.append(
                        {
                            "event_type": "unparseable_value",
                            "year_month": year_month,
                            "date": date_iso,
                            "source_file": rel_name,
                            "source_row": str(excel_row_num),
                            "detail": f"{label}={cell.value!r}",
                        }
                    )

        # Sentinel missing-temperature logic
        temp_is_zero_pair = min_val == 0.0 and max_val == 0.0
        temp_sentinel_missing = False
        if min_val is None or max_val is None:
            if min_cell.kind == "empty" or max_cell.kind == "empty":
                status_flags.append("blank_temp")
        elif temp_is_zero_pair and (is_valid0 or not zero_pair_needs_v0):
            temp_sentinel_missing = True
            status_flags.append("sentinel_0_0_away")
            log_entries.append(
                {
                    "event_type": "sentinel_temp_missing",
                    "year_month": year_month,
                    "date": date_iso,
                    "source_file": rel_name,
                    "source_row": str(excel_row_num),
                    "detail": (
                        f"min={raw_min_str}; max={raw_max_str}; "
                        f"valid_flag={raw_vf_str}; repeat={raw_rep_str}"
                    ),
                }
            )

        # Apply approved per-date value overrides to effective values only;
        # raw entered strings remain verbatim in original_entered and audit columns.
        value_overrides = config.get("file_selection", {}).get("approved_value_overrides", {})
        eff_min_val = min_val
        eff_max_val = max_val
        eff_is_trace = is_trace
        override = value_overrides.get(date_iso)
        if override is not None:
            allowed_keys = {"source_file", "temp_min", "temp_max", "trace", "reason"}
            unknown_keys = sorted(set(override.keys()) - allowed_keys)
            if unknown_keys:
                raise ValueError(
                    f"approved_value_overrides[{date_iso}] has unexpected keys: {unknown_keys}"
                )
            expected_source = override.get("source_file")
            if not isinstance(expected_source, str) or not expected_source.strip():
                raise ValueError(
                    f"approved_value_overrides[{date_iso}] requires non-empty source_file"
                )
            if expected_source != rel_name:
                raise ValueError(
                    f"approved_value_overrides[{date_iso}] expects source_file "
                    f"{expected_source!r}, got {rel_name!r}"
                )
            if temp_sentinel_missing and ("temp_min" in override or "temp_max" in override):
                raise ValueError(
                    f"approved_value_overrides[{date_iso}] cannot override a sentinel "
                    "0/0 away row"
                )
            for field_name, raw_str in (("temp_min", raw_min_str), ("temp_max", raw_max_str)):
                spec = override.get(field_name)
                if spec is None:
                    continue
                expected_raw = str(spec["expected_raw"])
                if raw_str != expected_raw:
                    raise ValueError(
                        f"approved_value_overrides[{date_iso}].{field_name} expects raw "
                        f"{expected_raw!r}, got {raw_str!r}"
                    )
                expected_unit = spec.get("unit")
                if not isinstance(expected_unit, str) or not expected_unit.strip():
                    raise ValueError(
                        f"approved_value_overrides[{date_iso}].{field_name} requires "
                        "non-empty unit"
                    )
                if expected_unit != temp_unit:
                    raise ValueError(
                        f"approved_value_overrides[{date_iso}].{field_name} expects unit "
                        f"{expected_unit!r}, got {temp_unit!r}"
                    )
                raw_corr = spec["corrected_value"]
                if isinstance(raw_corr, bool):
                    raise ValueError(
                        f"approved_value_overrides[{date_iso}].{field_name} corrected_value "
                        f"must be numeric, not bool ({raw_corr!r})"
                    )
                corrected = float(raw_corr)
                if not math.isfinite(corrected):
                    raise ValueError(
                        f"approved_value_overrides[{date_iso}].{field_name} corrected_value "
                        f"must be finite, got {raw_corr!r}"
                    )
                if field_name == "temp_min":
                    eff_min_val = corrected
                else:
                    eff_max_val = corrected
                status_flags.append(f"value_override_{field_name}")
                log_entries.append(
                    {
                        "event_type": "value_override_approved",
                        "year_month": year_month,
                        "date": date_iso,
                        "source_file": rel_name,
                        "source_row": str(excel_row_num),
                        "detail": (
                            f"field={field_name}; from={raw_str}; "
                            f"to={spec['corrected_value']}{temp_unit}; "
                            f"{override.get('reason', '')}"
                        ).strip(),
                    }
                )
            trace_spec = override.get("trace")
            if trace_spec is not None:
                expected_raw = str(trace_spec["expected_raw"])
                if raw_tr_str != expected_raw:
                    raise ValueError(
                        f"approved_value_overrides[{date_iso}].trace expects raw "
                        f"{expected_raw!r}, got {raw_tr_str!r}"
                    )
                corrected_trace = trace_spec["corrected_value"]
                if not isinstance(corrected_trace, bool):
                    raise ValueError(
                        f"approved_value_overrides[{date_iso}].trace corrected_value "
                        f"must be bool, got {corrected_trace!r}"
                    )
                eff_is_trace = corrected_trace
                status_flags.append("value_override_trace")
                log_entries.append(
                    {
                        "event_type": "value_override_approved",
                        "year_month": year_month,
                        "date": date_iso,
                        "source_file": rel_name,
                        "source_row": str(excel_row_num),
                        "detail": (
                            f"field=trace; from={raw_tr_str}; "
                            f"to={corrected_trace}; "
                            f"{override.get('reason', '')}"
                        ).strip(),
                    }
                )

        if eff_is_trace:
            log_entries.append(
                {
                    "event_type": "trace_row",
                    "year_month": year_month,
                    "date": date_iso,
                    "source_file": rel_name,
                    "source_row": str(excel_row_num),
                    "detail": f"raw_precip={raw_rain_str}; raw_trace={raw_tr_str}",
                }
            )
            if rain_val is not None and rain_val > 0:
                status_flags.append("trace_with_nonzero_rain")
                log_entries.append(
                    {
                        "event_type": "trace_nonzero_rain_conflict",
                        "year_month": year_month,
                        "date": date_iso,
                        "source_file": rel_name,
                        "source_row": str(excel_row_num),
                        "detail": f"raw_precip={raw_rain_str}; raw_trace={raw_tr_str}",
                    }
                )

        if is_repeat:
            log_entries.append(
                {
                    "event_type": "repeat_row",
                    "year_month": year_month,
                    "date": date_iso,
                    "source_file": rel_name,
                    "source_row": str(excel_row_num),
                    "detail": (
                        f"valid_flag={raw_vf_str}; min={raw_min_str}; "
                        f"max={raw_max_str}; rain={raw_rain_str}"
                    ),
                }
            )

        # Convert units using exact factors
        temp_min_c: float | None = None
        temp_max_c: float | None = None
        temp_mid_c: float | None = None
        if not temp_sentinel_missing:
            if eff_min_val is not None:
                temp_min_c = (
                    (eff_min_val - 32.0) * 5.0 / 9.0
                    if conversion == "imperial_to_metric"
                    else eff_min_val
                )
            if eff_max_val is not None:
                temp_max_c = (
                    (eff_max_val - 32.0) * 5.0 / 9.0
                    if conversion == "imperial_to_metric"
                    else eff_max_val
                )
            if temp_min_c is not None and temp_max_c is not None:
                temp_mid_c = (temp_min_c + temp_max_c) / 2.0
                assert eff_min_val is not None and eff_max_val is not None
                if eff_min_val > eff_max_val:
                    status_flags.append("min_gt_max")
                    log_entries.append(
                        {
                            "event_type": "min_gt_max_inversion",
                            "year_month": year_month,
                            "date": date_iso,
                            "source_file": rel_name,
                            "source_row": str(excel_row_num),
                            "detail": f"raw_min={raw_min_str}; raw_max={raw_max_str}",
                        }
                    )

        precip_mm: float | None = None
        if eff_is_trace:
            precip_mm = None
        elif rain_val is None:
            precip_mm = None
            if rain_cell.kind == "empty":
                status_flags.append("blank_precip")
        else:
            if conversion == "imperial_to_metric":
                precip_mm = rain_val * 25.4
            else:
                precip_mm = rain_val

        orig_row = {
            "date": date_iso,
            "temp_min": raw_min_str,
            "temp_max": raw_max_str,
            "rainfall": raw_rain_str,
            "trace": raw_tr_str,
            "repeat": raw_rep_str,
            "valid_flag": raw_vf_str,
            "summary": summary_str,
            "comment": comment_str,
            "temp_unit": temp_unit,
            "precip_unit": precip_unit,
            "source_file": rel_name,
            "source_sheet": sheet_name,
            "source_row": str(excel_row_num),
        }

        parse_status = "|".join(status_flags) if status_flags else "ok"
        cell_ref = f"R{excel_row_num}C1:C6"
        tidy_row = {col: "" for col in config["open_meteo_schema_columns"]}
        tidy_row["date"] = date_iso
        tidy_row["temp_max_c"] = fmt_metric(temp_max_c, decimals)
        tidy_row["temp_min_c"] = fmt_metric(temp_min_c, decimals)
        tidy_row["precip_mm"] = fmt_metric(precip_mm, decimals)
        tidy_row.update(
            {
                "temp_midrange_c": fmt_metric(temp_mid_c, decimals),
                "raw_summary": summary_str,
                "source_file": rel_name,
                "source_sheet": sheet_name,
                "source_cell_ref": cell_ref,
                "raw_temp_max": raw_max_str,
                "raw_temp_min": raw_min_str,
                "raw_precip": raw_rain_str,
                "raw_trace": raw_tr_str,
                "raw_repeat": raw_rep_str,
                "raw_valid_flag": raw_vf_str,
                "raw_comment": comment_str,
                "orig_temp_unit": temp_unit,
                "orig_precip_unit": precip_unit,
                "is_trace": "True" if eff_is_trace else "False",
                "is_repeat": "True" if is_repeat else "False",
                "method_era": era["era_id"],
                "parse_status": parse_status,
                "obs_time_note": obs_note,
            }
        )

        extracted.append(
            {
                "date": date_iso,
                "orig": orig_row,
                "tidy": tidy_row,
                "is_unrecorded_tail": (
                    (min_val or 0.0) == 0.0
                    and (max_val or 0.0) == 0.0
                    and (rain_val or 0.0) == 0.0
                    and not is_trace
                    and not is_repeat
                    and is_valid0
                ),
            }
        )

    return extracted


def build_spine_dates(
    requested_years: list[int] | None,
    earliest_recorded: str,
    latest_recorded: str,
) -> list[dt.date]:
    earliest_iso = f"{earliest_recorded}-01" if len(earliest_recorded) == 7 else earliest_recorded
    earliest_d = dt.date.fromisoformat(earliest_iso)
    latest_d = dt.date.fromisoformat(latest_recorded)
    dates: list[dt.date] = []
    if requested_years is None:
        cur = earliest_d
        while cur <= latest_d:
            dates.append(cur)
            cur += dt.timedelta(days=1)
        return dates
    for yr in sorted(set(requested_years)):
        start = dt.date(yr, 1, 1)
        end = dt.date(yr, 12, 31)
        if start < earliest_d:
            start = earliest_d
        if end > latest_d:
            end = latest_d
        cur = start
        while cur <= end:
            dates.append(cur)
            cur += dt.timedelta(days=1)
    return dates


def discover_sources(
    source_root: Path,
    config: dict[str, Any],
    requested_years: list[int] | None,
    log_entries: list[dict[str, str]],
) -> list[tuple[str, Path, str, dict[str, str] | None]]:
    """Return sorted list of (year_month, path, provenance, rekey_info)."""
    if not source_root.is_dir():
        raise FileNotFoundError(f"Source directory not found: {source_root}")
    if (source_root / "records").is_dir():
        source_root = source_root / "records"

    fs = config["file_selection"]
    v3_re = re.compile(fs["v3_monthly_regex"], re.IGNORECASE)
    ignored_res = [re.compile(p, re.IGNORECASE) for p in fs["ignored_file_regexes"]]
    excluded_dups = fs.get("excluded_duplicate_files", {})
    recoveries = fs.get("approved_recoveries", {})
    rekeys = fs.get("approved_date_rekeys", {})
    allowed_exts = set(fs["spreadsheet_extensions"])

    selected: dict[str, tuple[str, Path, str, dict[str, str] | None]] = {}

    for dirpath, _dirnames, filenames in os.walk(source_root):
        for fn in sorted(filenames):
            full = Path(dirpath) / fn
            rel = full.relative_to(source_root).as_posix()
            is_top = "/" not in rel
            ext = full.suffix.lower()

            if ext not in allowed_exts:
                log_entries.append(
                    {
                        "event_type": "excluded_file",
                        "year_month": "",
                        "date": "",
                        "source_file": rel,
                        "source_row": "",
                        "detail": f"non_spreadsheet_ext={ext}",
                    }
                )
                continue

            if is_top and fn in excluded_dups:
                log_entries.append(
                    {
                        "event_type": "excluded_duplicate_v3",
                        "year_month": fn[:7],
                        "date": "",
                        "source_file": rel,
                        "source_row": "",
                        "detail": excluded_dups[fn],
                    }
                )
                continue

            m = v3_re.match(fn)
            if is_top and m:
                ym = f"{m.group('year')}-{m.group('month')}"
                yr = int(m.group("year"))
                if requested_years is None or yr in requested_years:
                    selected[ym] = (ym, full, "v3_xls", rekeys.get(fn))
                continue

            # Ignore archive files unless explicitly approved in approved_recoveries
            reason = "ignored_pattern_or_archive"
            for rx in ignored_res:
                if rx.search(fn):
                    reason = f"matched_ignore:{rx.pattern}"
                    break
            log_entries.append(
                {
                    "event_type": "excluded_file",
                    "year_month": "",
                    "date": "",
                    "source_file": rel,
                    "source_row": "",
                    "detail": reason,
                }
            )

    # Apply Gate A approved recoveries for missing/duplicate V3 months
    for ym, rec in sorted(recoveries.items()):
        yr = int(ym[:4])
        if requested_years is not None and yr not in requested_years:
            continue
        if ym in selected:
            continue
        rec_path = source_root / rec["relative_path"]
        if rec_path.is_file():
            selected[ym] = (ym, rec_path, rec["provenance"], None)
            log_entries.append(
                {
                    "event_type": "approved_recovery_selected",
                    "year_month": ym,
                    "date": "",
                    "source_file": rec["relative_path"],
                    "source_row": "",
                    "detail": f"provenance={rec['provenance']}; {rec['reason']}",
                }
            )

    return [selected[ym] for ym in sorted(selected)]


def run_ingestion(
    *,
    config: dict[str, Any],
    source_root: Path,
    station_id: str,
    open_meteo_csv: Path | None,
    requested_years: list[int] | None,
    output_dir: Path,
    log_path: Path,
) -> tuple[int, int, int]:
    if open_meteo_csv is not None:
        validate_open_meteo_header(open_meteo_csv, config["open_meteo_schema_columns"])

    log_entries: list[dict[str, str]] = []
    sources = discover_sources(source_root, config, requested_years, log_entries)
    eras = config["method_eras"]
    latest_date = config["station"]["latest_recorded_date"]
    earliest_rec = config["station"]["earliest_recorded_month"]
    drop_tail = bool(
        config["file_selection"].get("drop_trailing_unrecorded_in_partial_latest_month", True)
    )
    latest_ym = latest_date[:7]

    orig_rows_by_date: dict[str, dict[str, Any]] = {}
    tidy_rows_by_date: dict[str, dict[str, Any]] = {}

    for ym, fpath, prov, rekey in sources:
        era = resolve_era(ym, eras)
        if era is None:
            raise ValueError(f"No method_era configured for month {ym}")
        recs = extract_month_records(
            file_path=fpath,
            year_month=ym,
            era=era,
            provenance=prov,
            config=config,
            rekey_info=rekey,
            log_entries=log_entries,
        )
        # Drop trailing unrecorded template rows strictly after latest_date
        if drop_tail and ym == latest_ym:
            trimmed = list(recs)
            while (
                trimmed
                and trimmed[-1]["is_unrecorded_tail"]
                and trimmed[-1]["date"] > latest_date
            ):
                dropped = trimmed.pop()
                log_entries.append(
                    {
                        "event_type": "trailing_unrecorded_dropped",
                        "year_month": ym,
                        "date": dropped["date"],
                        "source_file": fpath.name,
                        "source_row": dropped["orig"]["source_row"],
                        "detail": "partial_latest_month_unrecorded_0_0",
                    }
                )
            recs = trimmed

        for item in recs:
            d = item["date"]
            if d in orig_rows_by_date:
                log_entries.append(
                    {
                        "event_type": "duplicate_date_detected",
                        "year_month": ym,
                        "date": d,
                        "source_file": fpath.name,
                        "source_row": item["orig"]["source_row"],
                        "detail": "already_loaded_from_prior_file",
                    }
                )
                continue
            orig_rows_by_date[d] = item["orig"]
            tidy_rows_by_date[d] = item["tidy"]

    # Build complete daily calendar spine and keep original_entered reconciled to spine dates
    spine_dates = build_spine_dates(requested_years, earliest_rec, latest_date)
    spine_date_set = {d_obj.isoformat() for d_obj in spine_dates}
    for d_str in sorted(orig_rows_by_date):
        if d_str not in spine_date_set:
            log_entries.append(
                {
                    "event_type": "out_of_spine_date_dropped",
                    "year_month": d_str[:7],
                    "date": d_str,
                    "source_file": orig_rows_by_date[d_str]["source_file"],
                    "source_row": orig_rows_by_date[d_str]["source_row"],
                    "detail": "outside_configured_spine",
                }
            )
    orig_rows = [
        orig_rows_by_date[d] for d in sorted(orig_rows_by_date) if d in spine_date_set
    ]

    all_tidy_cols = config["open_meteo_schema_columns"] + config["audit_columns"]
    obs_note = config["station"]["obs_time_note_default"]
    tidy_rows: list[dict[str, Any]] = []
    missing_source_days = 0
    for d_obj in spine_dates:
        d_str = d_obj.isoformat()
        if d_str in tidy_rows_by_date:
            tidy_rows.append(tidy_rows_by_date[d_str])
        else:
            missing_source_days += 1
            blank_row = {col: "" for col in all_tidy_cols}
            blank_row["date"] = d_str
            blank_row["method_era"] = "missing_source"
            blank_row["parse_status"] = "missing_source_date"
            blank_row["obs_time_note"] = obs_note
            tidy_rows.append(blank_row)
            log_entries.append(
                {
                    "event_type": "omitted_or_missing_date",
                    "year_month": d_str[:7],
                    "date": d_str,
                    "source_file": "",
                    "source_row": "",
                    "detail": "missing_source_on_calendar_spine",
                }
            )

    out_orig = output_dir / f"{station_id}_original_entered.csv"
    out_tidy = output_dir / f"{station_id}_daily_raw_tidy.csv"
    atomic_write_csv(out_orig, config["original_entered_columns"], orig_rows)
    atomic_write_csv(out_tidy, all_tidy_cols, tidy_rows)
    atomic_write_csv(
        log_path,
        ["event_type", "year_month", "date", "source_file", "source_row", "detail"],
        log_entries,
    )
    return len(orig_rows), len(tidy_rows), missing_source_days


def run_self_check(config: dict[str, Any]) -> None:
    """Built-in unit tests covering core Stage 2 ingestion invariants."""
    # 1. File selection: V3-only vs v1/v2/summary rejection
    import tempfile

    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        for name in [
            "1982-01-weather entry v3.xls",
            "1982-01-weather entry v2.xls",
            "1982-01-weather entry v1.xls",
            "weather trend.xls",
            "weather entry v3.xls",
            "notes.doc",
        ]:
            (root / name).write_bytes(b"")
        logs: list[dict[str, str]] = []
        picked = discover_sources(root, config, [1982], logs)
        assert [p[0] for p in picked] == ["1982-01"], f"Bad selection: {picked}"
        assert not any(os.path.isabs(p[1].name) for p in picked)

    # 2. British DD/MM parsing (never US MM/DD) and leap day
    d, err = parse_dmy_or_iso_date(RawCell("text", "02/03/2024"))
    assert err is None and d == dt.date(2024, 3, 2), f"Expected 2024-03-02, got {d} ({err})"
    d_leap, err_leap = parse_dmy_or_iso_date(RawCell("text", "29/02/2024"))
    assert err_leap is None and d_leap == dt.date(2024, 2, 29)
    d_bad, err_bad = parse_dmy_or_iso_date(RawCell("text", "31/04/2024"))
    assert d_bad is None and err_bad is not None

    # 3. Synthetic era dispatch: Imperial bool era vs Metric text-"tr" era
    imp_era = config["method_eras"][0]
    syn_imp_rows = [
        [
            RawCell("text", "Date"),
            RawCell("text", "Min"),
            RawCell("text", "Max"),
            RawCell("text", "Rainfall"),
            RawCell("text", "Trace"),
            RawCell("text", "Repeat"),
            RawCell("empty", ""),
            RawCell("text", ""),
        ],
        # Dry zero
        [
            RawCell("text", "01/01/1982"),
            RawCell("number", 34.0),
            RawCell("number", 41.0),
            RawCell("number", 0.0),
            RawCell("bool", False),
            RawCell("bool", False),
            RawCell("empty", ""),
            RawCell("number", 1.0),
        ],
        # Exact conversion check (0.02 in = 0.508 mm -> 0.51 mm, not rounded 1 mm)
        [
            RawCell("text", "02/01/1982"),
            RawCell("number", 47.0),
            RawCell("number", 54.0),
            RawCell("number", 0.02),
            RawCell("bool", False),
            RawCell("bool", True),
            RawCell("empty", ""),
            RawCell("number", 1.0),
        ],
        # Trace = TRUE
        [
            RawCell("text", "03/01/1982"),
            RawCell("number", 39.0),
            RawCell("number", 47.0),
            RawCell("number", 0.0),
            RawCell("bool", True),
            RawCell("bool", False),
            RawCell("empty", ""),
            RawCell("number", 1.0),
        ],
        # Away 0/0 with valid_flag=0 and Repeat=TRUE
        [
            RawCell("text", "04/01/1982"),
            RawCell("number", 0.0),
            RawCell("number", 0.0),
            RawCell("number", 0.05),
            RawCell("bool", False),
            RawCell("bool", True),
            RawCell("empty", ""),
            RawCell("number", 0.0),
        ],
        # Blank missing precip
        [
            RawCell("text", "05/01/1982"),
            RawCell("number", 40.0),
            RawCell("number", 50.0),
            RawCell("empty", ""),
            RawCell("bool", False),
            RawCell("bool", False),
            RawCell("empty", ""),
            RawCell("number", 1.0),
        ],
        # Known footer + unlabelled numeric footer row
        [RawCell("text", "Total Rainfall"), RawCell("number", 2.32)],
        [RawCell("empty", ""), RawCell("number", 1100.602759)],
    ]
    l1: list[dict[str, str]] = []
    out1 = extract_month_records(
        file_path=Path("1982-01-weather entry v3.xls"),
        year_month="1982-01",
        era=imp_era,
        provenance="v3_xls",
        config=config,
        log_entries=l1,
        raw_rows_override=("Imperial", 0, syn_imp_rows),
    )
    assert len(out1) == 5, f"Expected 5 data rows (footers excluded), got {len(out1)}"
    assert out1[0]["tidy"]["precip_mm"] == "0.0" and out1[0]["tidy"]["is_trace"] == "False"
    assert out1[1]["tidy"]["precip_mm"] == "0.51"  # 0.02 * 25.4 = 0.508
    assert out1[1]["tidy"]["temp_min_c"] == "8.33"  # (47-32)*5/9
    assert out1[1]["tidy"]["temp_max_c"] == "12.22"  # (54-32)*5/9
    assert out1[1]["tidy"]["temp_midrange_c"] == "10.28"  # (8.3333+12.2222)/2
    assert out1[1]["tidy"]["is_repeat"] == "True"
    assert out1[2]["tidy"]["precip_mm"] == "" and out1[2]["tidy"]["is_trace"] == "True"
    # Away 0/0 -> blank in tidy, preserved verbatim in original_entered
    assert out1[3]["tidy"]["temp_min_c"] == "" and out1[3]["tidy"]["temp_max_c"] == ""
    assert out1[3]["orig"]["temp_min"] == "0" and out1[3]["orig"]["temp_max"] == "0"
    assert out1[3]["tidy"]["precip_mm"] == "1.27"  # 0.05 * 25.4
    # Blank precip -> blank (not 0.0)
    assert out1[4]["tidy"]["precip_mm"] == "" and out1[4]["tidy"]["is_trace"] == "False"
    # Footer excluded (including unlabelled numeric row)
    assert any(e["event_type"] == "footer_unlabelled_row" for e in l1)
    assert all(not os.path.isabs(r["tidy"]["source_file"]) for r in out1)

    # Synthetic metric era with text "tr" token and numeric Repeat=1
    met_era = {
        **imp_era,
        "era_id": "synthetic_metric_tr",
        "temp_unit": "C",
        "precip_unit": "mm",
        "conversion": "native_metric",
    }
    syn_met_rows = [
        [
            RawCell("text", "Date"),
            RawCell("text", "Min"),
            RawCell("text", "Max"),
            RawCell("text", "Rainfall"),
            RawCell("text", "Trace"),
            RawCell("text", "Repeat"),
        ],
        [
            RawCell("text", "01/06/2025"),
            RawCell("number", 12.5),
            RawCell("number", 21.0),
            RawCell("text", "tr"),
            RawCell("empty", ""),
            RawCell("number", 1.0),
        ],
    ]
    l2: list[dict[str, str]] = []
    out2 = extract_month_records(
        file_path=Path("2025-06-weather entry v3.xls"),
        year_month="2025-06",
        era=met_era,
        provenance="v3_xls",
        config=config,
        log_entries=l2,
        raw_rows_override=("Metric", 0, syn_met_rows),
    )
    assert out2[0]["tidy"]["temp_min_c"] == "12.5"
    assert out2[0]["tidy"]["temp_max_c"] == "21.0"
    assert out2[0]["tidy"]["precip_mm"] == "" and out2[0]["tidy"]["is_trace"] == "True"
    assert out2[0]["tidy"]["is_repeat"] == "True"
    assert out2[0]["tidy"]["method_era"] == "synthetic_metric_tr"

    # 4. Partial 1981 spine, no duplicate dates, deterministic ordering
    spine_81 = build_spine_dates([1981], "1981-07", "2026-12-18")
    assert spine_81[0] == dt.date(1981, 7, 1) and spine_81[-1] == dt.date(1981, 12, 31)
    assert len(spine_81) == len(set(spine_81)) == 184
    spine_26 = build_spine_dates([2026], "1981-07", "2026-12-18")
    assert spine_26[-1] == dt.date(2026, 12, 18)

    # 5. Missing-V3 month detection in resolve_era / calendar coverage
    assert resolve_era("2019-05", config["method_eras"])["era_id"] == "era_2a_ods_bool"
    assert resolve_era("2019-07", config["method_eras"])["era_id"] == "era_2c_ods_num"
    assert resolve_era("2023-10", config["method_eras"])["era_id"] == "era_3_xls_mixed_bool_num"

    print("SELF-CHECK PASSED: all Stage 2 invariants verified.")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Lossless V3 weather record ingestion pipeline.")
    p.add_argument("--config", default="scripts/pipeline_config.json", help="Path to JSON config.")
    p.add_argument("--source", default="raw_data/", help="Source directory containing records.")
    p.add_argument("--station-id", default="local", help="Station identifier prefix.")
    p.add_argument(
        "--open-meteo-csv",
        default="example_data/yatton.csv",
        help="Reference Open-Meteo CSV for read-only 24-column header validation.",
    )
    p.add_argument(
        "--years",
        default="",
        help='Comma-separated years (e.g. "1982,2017,2024") or "all".',
    )
    p.add_argument("--output-dir", default="data/local", help="Destination directory for CSVs.")
    p.add_argument("--log-path", default="", help="Destination path for ingest log CSV.")
    p.add_argument("--self-check", action="store_true", help="Run built-in unit checks and exit.")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    config = load_config(Path(args.config))

    if args.self_check:
        run_self_check(config)
        return 0

    if not args.years:
        print('ERROR: specify --years (e.g. "1982,2017,2024" or "all").', file=sys.stderr)
        return 1

    if args.years.strip().lower() == "all":
        requested_years: list[int] | None = None
    else:
        try:
            requested_years = [int(y.strip()) for y in args.years.split(",") if y.strip()]
        except ValueError:
            print(
                f"ERROR: invalid --years value {args.years!r}; "
                'expected comma-separated integers or "all".',
                file=sys.stderr,
            )
            return 1
        if not requested_years:
            print(
                'ERROR: specify at least one year in --years (e.g. "1982,2017,2024" or "all").',
                file=sys.stderr,
            )
            return 1

    log_path = (
        Path(args.log_path) if args.log_path else Path("dev") / f"{args.station_id}_ingest_log.csv"
    )
    om_path = Path(args.open_meteo_csv) if args.open_meteo_csv else None

    orig_n, tidy_n, missing_n = run_ingestion(
        config=config,
        source_root=Path(args.source),
        station_id=args.station_id,
        open_meteo_csv=om_path,
        requested_years=requested_years,
        output_dir=Path(args.output_dir),
        log_path=log_path,
    )
    print(
        f"Ingestion complete: original_entered={orig_n} rows, "
        f"daily_raw_tidy={tidy_n} rows, missing_source_days={missing_n}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
