# Annex 1: data dictionary (QA and processed weather datasets)

*Overview: [General user guide](00_general_user_guide.md)*

This document describes every CSV and companion file produced by **data quality assurance and processing** and delivered in `data/local/` (father's garden weather station records) and `data/open_meteo/` (Open-Meteo Historical Weather API reference data). All deliverables use UTF-8 encoding, LF line endings, and relative filenames only.

## Directory and file inventory overview

| Relative path | Format | Role / layer | Granularity | Rows | Columns | Primary key | Units | When to use |
|---|---|---|---|---:|---:|---|---|---|
| `data/local/local_original_entered.csv` | CSV | Verbatim entered records | Entered days only (no synthetic gaps) | 16,607 | 14 | `date` | Original (`F`, `in`) | Checking exact values as typed in the spreadsheets |
| `data/local/local_daily.csv` | CSV | Layer 1 master (observed only) | Full daily spine (`1981-07-01` to `2026-12-18`) | 16,607 | 45 | `date` | Metric (`C`, `mm`) | Primary scientific/analysis record with full audit and QC flags |
| `data/local/local_daily_simple.csv` | CSV | Layer 1 simplified daily export | Full daily spine (`1981-07-01` to `2026-12-18`) | 16,607 | 11 | `date` | Imperial (`F`, `in`) and metric (`C`, `mm`) | Clean everyday table: corrected original readings, direct metric conversions, flags, and source reference |
| `data/local/local_daily_filled.csv` | CSV | Layer 3 gap-filled companion | Full daily spine (`1981-07-01` to `2026-12-18`) | 16,607 | 12 | `date` | Metric (`C`, `mm`) | Retained companion file with bias-adjusted Open-Meteo temperature estimates |
| `data/local/local_daily_modelled.csv` | CSV | Layer 4 modelled away-span companion | Full daily spine (`1981-07-01` to `2026-12-18`) | 16,607 | 23 | `date` | Metric (`C`, `mm`) | Opt-in in the dashboard (**Model gaps** is off by default); still used by default in exports when present; redistributes real local away-span readings using Open-Meteo timing |
| `data/local/local_daily_homogenised.csv` | CSV | Standalone homogenised companion | Full daily spine (`1981-07-01` to `2026-12-18`) | 16,607 | 15 | `date` | Metric (`C`) | Optional trend/baseline analysis accounting for the 2005-01-01 `Tmin` relocation shift (strictly separate from all other products; see [02_annex_homogenisation_2004_shift.md](02_annex_homogenisation_2004_shift.md)) |
| `data/local/local_monthly.csv` | CSV | Monthly summary and diagnostics | Calendar month (`1981-07` to `2026-12`) | 546 | 26 | `year_month` | Metric (`C`, `mm`) | Monthly/annual summaries respecting WMO-style completeness gates |
| `data/local/local_qc_log.csv` | CSV | Audit and exclusion summary | Event/flag/era summary plus notable rows | 78 | 4 | `category`, `key` | Counts / text | Machine-readable audit of exclusions, flags, recoveries, and eras |
| `data/local/local_metadata.json` | JSON | Station, rules, and coverage metadata | Document | — | — | — | Metric | Provenance, lag rules, completeness gates, baseline coverage |
| `data/local/local_homog_metadata.json` | JSON | Homogenisation model metadata | Document | — | — | — | Metric | Locked `M3b_harm1_cov_ridge` parameters, provenance, SHA-256, CIs, row counts |
| `data/local/local_run_manifest.json` | JSON | Build reproducibility manifest | Document | — | — | — | — | Input/output SHA-256 hashes, versions, config hash, CLI command |
| `data/local/local_checksums.sha256` | Text | SHA-256 checksums for `data/local/` | 11 entries (8 CSVs + 3 JSONs) | 11 | — | filename | Hex SHA-256 | Integrity check via `sha256sum -c local_checksums.sha256` |
| `data/open_meteo/yatton.csv` | CSV | Open-Meteo reference (external) | Full daily spine (`1940-01-01` to `2026-12-22`) | 31,768 | 24 | `date` | Mixed metric | Layer 2 comparison and Layer 3 bias-adjusted gap filling |
| `data/open_meteo/checksums.sha256` | Text | SHA-256 checksum for `data/open_meteo/` | 1 entry | 1 | — | filename | Hex SHA-256 | Integrity check via `sha256sum -c checksums.sha256` |

> **Plain English summary:** keep `data/local/` and `data/open_meteo/` separate. Use `local_daily_simple.csv` when you just want a clean spreadsheet with the corrected original readings, Celsius/mm conversions, trace/repeat flags, and which file each day came from. Use `local_daily.csv` whenever you want strictly what your father recorded with full audit columns and QC flags (gaps left blank). Use `local_daily_modelled.csv` when you want multi-day away-span readings placed onto their most likely days using Open-Meteo purely as a timing guide (no Open-Meteo values substituted into missing months). `local_daily_filled.csv` is retained as a companion dataset for backwards compatibility.

---

## 1. `data/local/local_original_entered.csv` (14 columns, 16,607 rows)

Verbatim entered daily entries extracted from definitive V3 spreadsheets (plus the four Gate A approved recoveries for `1997-01`, `2006-02`, `2019-05`, and `2019-07`). **Warnings:** values remain in original non-metric units (`F`, `in`); missing-temperature away sentinels (`0` / `0` with `valid_flag=0`) and `Trace` flags are preserved verbatim; `2004-05` dates were re-keyed from mistyped `2005-05-xx` to `2004-05-xx` per Gate A (logged in `local_qc_log.csv`); footer rows and 31-row out-of-month spillover rows are excluded.

| Column | Unit | Type | Allowed values / format | Missing rule | Notes / sentinel warnings |
|---|---|---|---|---|---|
| `date` | — | string | `YYYY-MM-DD` (British day-first parsed) | Never blank | Primary key; chronological; `1981-07-01` to `2026-12-18` |
| `temp_min` | `F` | string/numeric | Entered integer Fahrenheit | Empty if blank | `0` with `temp_max=0` and `valid_flag=0` is an away sentinel, not freezing |
| `temp_max` | `F` | string/numeric | Entered integer Fahrenheit | Empty if blank | `0` with `temp_min=0` and `valid_flag=0` is an away sentinel; `2011-02-04` has `47 / 42` inversion |
| `rainfall` | `in` | string/numeric | 2-decimal inches (`0.00`+) | Empty if blank | `0.00` on `1981-07` to `1981-09` are placeholder zeros before rain recording started (`1981-10-05`) |
| `trace` | — | string | `TRUE`, `FALSE`, `1`, `0` | Empty if blank | Verbatim type retained (`TRUE`/`FALSE` in early eras; numeric `1`/`0` from `2019-07` onward) |
| `repeat` | — | string | `TRUE`, `FALSE`, `1`, `0` | Empty if blank | Verbatim type retained; marks multi-day holiday spans (anchor row + away rows) |
| `valid_flag` | — | string | `1`, `0` | Empty if absent | Unnamed column 8 in source sheet (`1` = valid temp row, `0` = away sentinel row) |
| `summary` | — | string | Free text | Blank (absent in all eras) | Reserved for qualitative summary column |
| `comment` | — | string | Free text | Blank (absent in all eras) | Reserved for cell comments/notes |
| `temp_unit` | — | string | `F` | Never blank | Original entered temperature unit |
| `precip_unit` | — | string | `in` | Never blank | Original entered rainfall unit |
| `source_file` | — | string | Relative basename only | Never blank | e.g. `1982-01-weather entry v3.xls` (no directory prefix) |
| `source_sheet` | — | string | `Imperial`, `Sheet1` | Never blank | `Sheet1` on approved `v2_fallback` recoveries (`1997-01`, `2006-02`) |
| `source_row` | — | integer | `2`–`32` | Never blank | 1-indexed spreadsheet row number |

---

## 2. `data/local/local_daily.csv` (45 columns, 16,607 rows)

Layer 1 master observed-only daily CSV. Contains the exact 24-column Open-Meteo daily header order first, followed by 19 audit columns and 2 non-destructive QC columns. **Zero Open-Meteo values are backfilled into this file.**

### Columns 1–24 (Open-Meteo daily schema order)

Only `date`, `temp_max_c`, `temp_min_c`, and `precip_mm` are populated from station observations; the other 20 columns (including `temp_mean_c`) are intentionally left blank.

| # | Column | Unit | Type | Values / missing rule | Provenance / notes |
|---:|---|---|---|---|---|
| 1 | `date` | — | string | `YYYY-MM-DD`, complete daily spine | Primary key (`1981-07-01` to `2026-12-18`) |
| 2 | `temp_max_c` | `C` | float (2 dp) | Blank when missing, `0/0` away sentinel, or omitted month | Exact `(F - 32) * 5 / 9` conversion |
| 3 | `temp_min_c` | `C` | float (2 dp) | Blank when missing, `0/0` away sentinel, or omitted month | Exact `(F - 32) * 5 / 9` conversion |
| 4 | `temp_mean_c` | `C` | blank | Always blank | Station records daily extremes only, not 24-hour mean; see `temp_midrange_c` |
| 5 | `rel_humidity_mean_pct` | `%` | blank | Always blank | Not observed by station |
| 6 | `precip_mm` | `mm` | float (2 dp) | Blank when `is_trace=True`, blank input, or omitted month; `0.0` for dry days | Exact `in * 25.4` conversion; `1981-07` to `1981-09` retain raw `0.0` (noted in metadata) |
| 7 | `snowfall_cm` | `cm` | blank | Always blank | Not observed by station |
| 8 | `precip_hours` | `h` | blank | Always blank | Not observed by station |
| 9 | `wind_max_kmh` | `km/h` | blank | Always blank | Not observed by station |
| 10 | `wind_mean_kmh` | `km/h` | blank | Always blank | Not observed by station |
| 11 | `wind_gusts_max_kmh` | `km/h` | blank | Always blank | Not observed by station |
| 12 | `wind_gusts_mean_kmh` | `km/h` | blank | Always blank | Not observed by station |
| 13 | `wind_gusts_min_kmh` | `km/h` | blank | Always blank | Not observed by station |
| 14 | `wind_dir_dominant_deg` | `deg` | blank | Always blank | Not observed by station |
| 15 | `cloud_cover_mean_pct` | `%` | blank | Always blank | Not observed by station |
| 16 | `surface_pressure_mean_hpa` | `hPa` | blank | Always blank | Not observed by station |
| 17 | `surface_pressure_max_hpa` | `hPa` | blank | Always blank | Not observed by station |
| 18 | `surface_pressure_min_hpa` | `hPa` | blank | Always blank | Not observed by station |
| 19 | `sunrise` | `HH:MM` | blank | Always blank | Not observed by station |
| 20 | `sunset` | `HH:MM` | blank | Always blank | Not observed by station |
| 21 | `daylight_hours` | `h` | blank | Always blank | Not observed by station |
| 22 | `sunshine_hours` | `h` | blank | Always blank | Not observed by station |
| 23 | `weather_code` | WMO | blank | Always blank | Not observed by station |
| 24 | `summary` | — | blank | Always blank | Not observed by station |

### Columns 25–43 (audit columns)

| # | Column | Unit | Type | Values / missing rule | Notes |
|---:|---|---|---|---|---|
| 25 | `temp_midrange_c` | `C` | float (2 dp) | `(temp_max_c + temp_min_c) / 2` from unrounded values; blank if either missing | Midrange of daily extremes, **not** a 24-hour mean |
| 26 | `raw_summary` | — | string | Blank in all eras | Preserved for schema consistency |
| 27 | `source_file` | — | string | Relative basename; blank if `missing_source` | No directory prefix or absolute path |
| 28 | `source_sheet` | — | string | `Imperial`, `Sheet1`, or blank | `Sheet1` for `v2_fallback` (`1997-01`, `2006-02`) |
| 29 | `source_cell_ref` | — | string | `R<row>C1:C6` or blank | 1-indexed spreadsheet range reference |
| 30 | `raw_temp_max` | `F` | string | Verbatim entered max | Preserves away sentinel `0` |
| 31 | `raw_temp_min` | `F` | string | Verbatim entered min | Preserves away sentinel `0` |
| 32 | `raw_precip` | `in` | string | Verbatim entered rainfall (`0.00`+) | Preserved even on `is_trace=True` conflict rows |
| 33 | `raw_trace` | — | string | `TRUE`, `FALSE`, `1`, `0`, or blank | Verbatim raw cell representation |
| 34 | `raw_repeat` | — | string | `TRUE`, `FALSE`, `1`, `0`, or blank | Verbatim raw cell representation |
| 35 | `raw_valid_flag` | — | string | `1`, `0`, or blank | Unnamed source helper column 8 |
| 36 | `raw_comment` | — | string | Blank in all eras | Cell comments if present |
| 37 | `orig_temp_unit` | — | string | `F` or blank | Blank on `missing_source` rows |
| 38 | `orig_precip_unit` | — | string | `in` or blank | Blank on `missing_source` rows |
| 39 | `is_trace` | — | string | `True`, `False`, or blank | Normalises boolean `TRUE` and numeric `1` |
| 40 | `is_repeat` | — | string | `True`, `False`, or blank | Normalises boolean `TRUE` and numeric `1` |
| 41 | `method_era` | — | string | Configured `era_id` or `missing_source` | See `scripts/pipeline_config.json` and `data/local/local_metadata.json` for all 6 eras |
| 42 | `parse_status` | — | string | `ok`, `sentinel_0_0_away`, `recovered_v2_fallback`, `recovered_v3_ods_archive`, `rekeyed_from_YYYY-MM-DD`, `trace_with_nonzero_rain`, `min_gt_max`, `missing_source_date` (pipe-joined) | Ingestion provenance and parse flags |
| 43 | `obs_time_note` | — | string | `approx_2000_local_variable` | Documents evening observation window |

### Columns 44–45 (non-destructive QC columns)

| # | Column | Type | Allowed values | Notes |
|---:|---|---|---|---|
| 44 | `qc_flag` | string | `ok` or semicolon-delimited combination of: `omitted_row`, `parse_error`, `unit_anomaly`, `sentinel_missing_temp`, `missing`, `temp_swapped`, `typo_suspect`, `accumulated_precip_suspect`, `extreme_vs_reanalysis`, `trace`, `repeat_entry` | Non-destructive: raw and converted metric values are never altered |
| 45 | `qc_note` | string | Free-text semicolon-separated diagnostics | Includes `multi_day_span_anchor(temp_max_min_cover_entire_span)` on all 645 holiday anchor rows |

---

## 2b. `data/local/local_daily_simple.csv` (11 columns, 16,607 rows)

Clean, simplified version of `local_daily.csv` containing only the corrected original imperial readings, direct metric conversions, key flags, and source file reference. Uses the full daily spine (`1981-07-01` to `2026-12-18`, with all 546 calendar months present).

- Approved value overrides are applied directly in the original-unit columns (`2011-02-04` `temp_max_f`: `42` → `52`; `is_trace` cleared on `1997-07-17`, `2022-12-05`, and `2023-09-26`).
- Re-keyed dates (`2004-05`) are inherited from `local_daily.csv`.
- Away-day `0 / 0` temperature sentinels (`1371` rows) are blanked in `temp_max_f` and `temp_min_f` to match the metric columns.
- Trace-rain rows (`3752` rows, `is_trace=True`) are blanked in `precip_in` to match `precip_mm`.
- Pipeline generation fails with an error if any source-backed row has `orig_temp_unit` other than `F` or `orig_precip_unit` other than `in`.

| # | Column | Unit | Type | Values / missing rule | Notes |
|---:|---|---|---|---|---|
| 1 | `date` | — | string | `YYYY-MM-DD`, complete daily spine | Primary key (`1981-07-01` to `2026-12-18`) |
| 2 | `temp_max_f` | `F` | string/numeric | Blank on away sentinels or omitted month | Corrected original max temperature |
| 3 | `temp_min_f` | `F` | string/numeric | Blank on away sentinels or omitted month | Corrected original min temperature |
| 4 | `precip_in` | `in` | string/numeric | Blank when `is_trace=True`, blank input, or omitted month | Original rainfall (inches) |
| 5 | `temp_max_c` | `C` | float (2 dp) | Copied verbatim from `local_daily.csv` | Direct `(F - 32) * 5 / 9` conversion |
| 6 | `temp_min_c` | `C` | float (2 dp) | Copied verbatim from `local_daily.csv` | Direct `(F - 32) * 5 / 9` conversion |
| 7 | `precip_mm` | `mm` | float (2 dp) | Copied verbatim from `local_daily.csv` | Direct `in * 25.4` conversion |
| 8 | `is_trace` | — | string | `True`, `False`, or blank | Effective trace flag (after approved overrides) |
| 9 | `is_repeat` | — | string | `True`, `False`, or blank | Marks multi-day away spans (anchor and away rows) |
| 10 | `source_file` | — | string | Relative basename; blank if omitted month | e.g. `1981-07-weather entry v3.xls` |
| 11 | `source_sheet` | — | string | `Imperial`, `Sheet1`, or blank | `Sheet1` on approved `v2_fallback` recoveries (`1997-01`, `2006-02`) |

---

## 3. `data/local/local_daily_filled.csv` (12 columns, 16,607 rows)

Layer 3 bias-adjusted gap-filled companion CSV. Kept strictly separate from Layer 1 (`local_daily.csv`). Replaces missing/sentinel/omitted temperatures, the single swapped temperature day (`2011-02-04`), and the 647 multi-day holiday anchor temperatures using monthly additive Open-Meteo bias offsets (`2018` imputed rows total). `Trace` rainfall rows remain blank on `precip_mm` (`source_layer = layer1_observed_trace_precip_blank`, 3652 rows).

| Column | Unit | Type | Values / notes |
|---|---|---|---|
| `date` | — | string | `YYYY-MM-DD`, full daily spine |
| `temp_max_c` | `C` | float (2 dp) | Observed valid value or monthly bias-adjusted Open-Meteo estimate |
| `temp_min_c` | `C` | float (2 dp) | Observed valid value or monthly bias-adjusted Open-Meteo estimate |
| `temp_midrange_c` | `C` | float (2 dp) | `(temp_max_c + temp_min_c) / 2` |
| `precip_mm` | `mm` | float (2 dp) | Observed value, blank if `is_trace=True`, or conservatively scaled Open-Meteo on omitted days |
| `is_trace` | — | string | `True` or `False` |
| `is_repeat` | — | string | `True` or `False` |
| `method_era` | — | string | Configured `era_id` or `missing_source` |
| `qc_flag` | — | string | Copied from `local_daily.csv` |
| `is_imputed` | — | string | `True` (`2018` rows) or `False` (`14,589` rows) |
| `fill_method` | — | string | `none`, or semicolon-joined: `tmax_om_monthly_additive_bias`, `tmin_om_monthly_additive_bias`, `tmax_om_monthly_additive_bias_repeat_anchor`, `tmin_om_monthly_additive_bias_repeat_anchor`, `precip_om_monthly_mult_scaled`, `precip_om_unscaled` |
| `source_layer` | — | string | `layer1_observed`, `layer1_observed_trace_precip_blank`, or `layer3_bias_adjusted_om` |

---

## 3b. `data/local/local_daily_modelled.csv` (23 columns, 16,607 rows)

Layer 4 modelled away-span companion CSV used when **Model gaps** is switched on in the dashboard (off by default) and by default in exports when present. Non-away rows and non-away gaps (such as any missing month) remain strictly identical to `local_daily.csv`. Within each multi-day away span (`is_repeat=True`):
- Combined `temp_max_c` is placed on the warmest Open-Meteo day (earliest day on ties; `637` spans: `615` unique, `22` tied); non-peak days stay blank.
- Combined `temp_min_c` is placed on the coldest Open-Meteo day (earliest day on ties; `637` spans: `614` unique, `23` tied); non-peak days stay blank.
- `temp_midrange_c` is computed only when both placed max and min land on the same day.
- Numeric local rainfall total is distributed proportionally to Open-Meteo daily rainfall (`1415` rows), or evenly when Open-Meteo sums to `0.0 mm` (`58` rows), rounded to 2 decimal places using largest-remainder allocation to preserve the exact span total. Unrecorded rainfall months (`1981-07` to `1981-09`) are never modelled.

| Column | Type | Values / notes |
|---|---|---|
| `date` .. `qc_flag` | mixed | Same core columns as `local_daily_filled.csv` |
| `is_modelled` | string | `True` (`1862` rows) when temperature or rainfall was modelled across an away span |
| `is_temp_modelled` | string | `True` (`1304` rows) when max or min temperature was placed on this day |
| `is_tmax_modelled` / `is_tmin_modelled` | string | `True` (`637` rows each) for placed span max/min |
| `is_precip_modelled` | string | `True` (`1473` rows) when positive local span rainfall was distributed across this day |
| `tmax_model_method` | string | `none`, `om_max_day_attribution`, `om_max_day_attribution_tie_earliest`, `anchor_fallback_om_missing` |
| `tmin_model_method` | string | `none`, `om_min_day_attribution`, `om_min_day_attribution_tie_earliest`, `anchor_fallback_om_missing` |
| `precip_model_method` | string | `none`, `om_proportional_split`, `even_split_om_zero_fallback` (plus `_zero_kept_trace` when an original trace day receives `0.0 mm`) |
| `away_span_start` / `away_span_end` | string | Inclusive ISO date bounds of the away span |
| `away_span_days` | int | Number of days in the away span |
| `away_span_local_precip_total_mm` | float | Sum of eligible numeric local rainfall in the away span |
| `away_span_om_precip_total_mm` | float | Sum of Open-Meteo rainfall over the same eligible days |
| `source_layer` | string | `layer1_observed`, `layer1_observed_trace_precip_blank`, or `layer4_modelled_away_span` |

---

## 4. `data/local/local_monthly.csv` (26 columns, 546 rows)

Monthly aggregates and recording-method diagnostics (`1981-07` to `2026-12`). Summary statistics are populated only when the month passes WMO-style completeness gates (`passes_temp_gate`: <= 15 missing days and <= 8 consecutive missing days; `passes_precip_gate`: <= 10 missing days, <= 10 consecutive missing days, and not in `1981-07`–`09` rain-not-recorded months). Multi-day holiday anchor temperatures (`is_repeat=True`) are excluded from single-day temperature means and frost counts; split rainfall values remain included in rainfall totals.

| Column | Unit | Type | Notes |
|---|---|---|---|
| `year_month` | — | string | Primary key (`YYYY-MM`) |
| `method_era` | — | string | Dominant `era_id` for the month (`missing_source` if a month has no workbook) |
| `expected_days` | days | int | Calendar length of the month (`28`–`31`) |
| `valid_temp_days` | days | int | Single-day valid temperature pairs (excludes away, omitted, swapped, and `is_repeat=True` anchors) |
| `valid_precip_days` | days | int | Numeric rainfall days plus `trace_days` |
| `missing_temp_days` | days | int | `expected_days - valid_temp_days` |
| `missing_precip_days` | days | int | `expected_days - valid_precip_days` |
| `max_consecutive_missing_temp` | days | int | Longest run of missing single-day temps (padded for partial `2026-12`) |
| `max_consecutive_missing_precip` | days | int | Longest run of missing precip (padded for partial `2026-12`) |
| `sentinel_missing_temp_days` | days | int | Count of `0/0` `valid_flag=0` away days |
| `omitted_row_days` | days | int | Count of `missing_source` spine days (`0` across archive) |
| `blank_precip_days` | days | int | Non-trace blank rainfall cells (`0` across archive) |
| `dry_zero_days` | days | int | Explicit `0.0` non-trace rainfall days |
| `trace_days` | days | int | Days with `is_trace=True` |
| `light_rain_days_lt_1mm` | days | int | Days with `0.0 < precip_mm < 1.0` |
| `repeat_days` | days | int | Days with `is_repeat=True` (anchor + away rows) |
| `passes_temp_gate` | — | string | `True` (`524` months) or `False` (`22` months) |
| `passes_precip_gate` | — | string | `True` (`542` months) or `False` (`4` months: `1981-07`–`09`, `2026-12`) |
| `temp_max_mean_c` | `C` | float (2 dp) | Monthly mean daily max; blank if `passes_temp_gate=False` |
| `temp_min_mean_c` | `C` | float (2 dp) | Monthly mean daily min; blank if `passes_temp_gate=False` |
| `temp_midrange_mean_c` | `C` | float (2 dp) | Monthly mean daily midrange; blank if `passes_temp_gate=False` |
| `precip_sum_mm` | `mm` | float (2 dp) | Monthly sum of numeric `precip_mm`; blank if `passes_precip_gate=False` |
| `wet_days_ge_1mm` | days | int | Observed days `>= 1.0 mm`; blank if `passes_precip_gate=False` |
| `frost_days_le_0c` | days | int | Observed days with `temp_min_c <= 0.0 C`; blank if `passes_temp_gate=False` |
| `wet_days_ge_1mm_scaled` | days | float (2 dp) | `wet_days_ge_1mm * (expected_days / valid_precip_days)` when qualifying |
| `frost_days_le_0c_scaled` | days | float (2 dp) | `frost_days_le_0c * (expected_days / valid_temp_days)` when qualifying |

---

## 5. `data/local/local_qc_log.csv` (4 columns, 78 rows)

Machine-readable audit summary of ingest events, QC flag totals, `method_era` day counts, and notable recoveries/re-keys/anomalies. Uses relative basenames only.

| Column | Type | Notes |
|---|---|---|
| `category` | string | `ingest_event`, `qc_flag`, `method_era`, or `notable_<event_type>` |
| `key` | string | Event/flag/era name, or date/year-month for notable single-item rows |
| `count` | int | Total count for that category and key |
| `detail` | string | Scope label or relative filename and context |

---

## 6. `data/open_meteo/yatton.csv` (24 columns, 31,768 rows)

Daily reference CSV produced from the Open-Meteo Historical Weather API (free non-commercial endpoint) for Yatton (`51.39 N, -2.82 E`, elev `5 m`), covering `1940-01-01` to `2026-12-22`. Open-Meteo's daily precipitation aligns with **UTC** calendar days (`00:00–23:00` local in winter GMT, `01:00–00:00` local in summer BST), verified to `0.0 mm` against hourly data. Note the upstream **2017 ERA5 (~25 km) to IFS (~9 km)** transition and mixed metric units (`mm`, `cm`, `km/h`, `hPa`, `h`). **[Weather data by Open-Meteo.com](https://open-meteo.com/)**, licensed under **[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)**. Contains modified Copernicus Climate Change Service information 1940–2026; neither the European Commission nor ECMWF is responsible for any use made of the data. © 2017–2026 ECMWF, source [www.ecmwf.int](https://www.ecmwf.int/) (CC BY 4.0; ECMWF accepts no liability for any use made of the data). Open-Meteo does not endorse this project; see `ATTRIBUTION.md`.

| # | Column | Unit | Type | Notes |
|---:|---|---|---|---|
| 1 | `date` | — | string | `YYYY-MM-DD`, primary key |
| 2 | `temp_max_c` | `C` | float | Daily maximum 2 m temperature |
| 3 | `temp_min_c` | `C` | float | Daily minimum 2 m temperature |
| 4 | `temp_mean_c` | `C` | float | Daily 24-hour mean 2 m temperature (differs conceptually from station midrange) |
| 5 | `rel_humidity_mean_pct` | `%` | float/int | Daily mean relative humidity |
| 6 | `precip_mm` | `mm` | float | Daily total precipitation (blank on `1940-01-01`) |
| 7 | `snowfall_cm` | `cm` | float | Daily snowfall total |
| 8 | `precip_hours` | `h` | float | Hours with measurable precipitation |
| 9 | `wind_max_kmh` | `km/h` | float | Daily maximum 10 m wind speed |
| 10 | `wind_mean_kmh` | `km/h` | float | Daily mean 10 m wind speed |
| 11 | `wind_gusts_max_kmh` | `km/h` | float | Daily maximum wind gusts |
| 12 | `wind_gusts_mean_kmh` | `km/h` | float | Daily mean wind gusts |
| 13 | `wind_gusts_min_kmh` | `km/h` | float | Daily minimum wind gusts |
| 14 | `wind_dir_dominant_deg` | `deg` | int | Dominant 10 m wind direction |
| 15 | `cloud_cover_mean_pct` | `%` | float/int | Daily mean cloud cover |
| 16 | `surface_pressure_mean_hpa` | `hPa` | float | Daily mean surface pressure |
| 17 | `surface_pressure_max_hpa` | `hPa` | float | Daily maximum surface pressure |
| 18 | `surface_pressure_min_hpa` | `hPa` | float | Daily minimum surface pressure |
| 19 | `sunrise` | `HH:MM` | string | Local sunrise time |
| 20 | `sunset` | `HH:MM` | string | Local sunset time |
| 21 | `daylight_hours` | `h` | float | Daylight duration |
| 22 | `sunshine_hours` | `h` | float | Sunshine duration |
| 23 | `weather_code` | WMO | int | WMO weather interpretation code |
| 24 | `summary` | — | string | Plain-English WMO code label |

---

## 7. Companion JSON and checksum files

### `data/local/local_metadata.json`
Top-level keys: `schema_version`, `station` (ID, coords, elevation, timezone, observation-time note, instrument notes), `source_workbook_count` (`546`), `date_span` (`1981-07-01` to `2026-12-18`), `missing_months_remaining` (`["1981-06"]` after rebuilding with updated `pipeline_config.json`), `approved_recoveries`, `approved_date_rekeys`, `unit_conversions`, `lag_convention` (confirmed `0` days), `completeness_rules`, `baseline_1991_2020_coverage` (calendar-month valid year counts; `11/12` qualify for temp, `12/12` for precip), `method_eras` (all 6 non-overlapping eras), `known_data_quality_notes`, and `open_meteo_reference` (deliverable path, SHA-256, CC BY 4.0 attribution).

### `data/local/local_run_manifest.json`
Top-level keys: `generated_at_utc`, `git_commit`, `packages` (Python `3.12.3`, `numpy 1.26.4`, `xlrd 2.0.1`), `cli_command`, `config_sha256`, `ingested_source_count` (`546`), `ingested_sources` (per-file year-month, basename, provenance, SHA-256), `exclusion_counts_by_event`, `open_meteo_input_sha256`, `open_meteo_deliverable_sha256`, and `outputs` (file, row count, column count, first/last key, SHA-256 for all 7 CSVs).

### `data/local/local_daily_homogenised.csv` (15 columns, 16,607 rows)

Standalone companion CSV generated by `scripts/homogenise_station.py` for the locked `M3b_harm1_cov_ridge` homogenisation (`t0 = 2005-01-01`, `post_break` anchor, fitted `1984–2016`, applied to `1983-12-10` to `2004-12-31`). Kept strictly separate from all other products; missing/sentinel days and multi-day `is_repeat` holiday-span rows stay `NaN` in the `*_homog_c` columns (raw columns untouched), and `1981-07-01` to `1983-12-09` stays unadjusted and flagged. See [02_annex_homogenisation_2004_shift.md](02_annex_homogenisation_2004_shift.md).

| # | Column | Unit | Type | Description |
|---:|---|---|---|---|
| 1 | `date` | — | string | `YYYY-MM-DD`, exact date spine matching `local_daily.csv` |
| 2 | `temp_min_c` | `C` | float | Untouched observed minimum temperature from `local_daily.csv` |
| 3 | `temp_max_c` | `C` | float | Untouched observed maximum temperature from `local_daily.csv` |
| 4 | `temp_midrange_c` | `C` | float | Untouched observed daily midrange temperature |
| 5 | `temp_min_homog_c` | `C` | float | Homogenised `Tmin` (`NaN` if missing/sentinel; unadjusted if `homog_applied=False`) |
| 6 | `temp_max_homog_c` | `C` | float | Unadjusted observed `Tmax` (`NaN` if missing/sentinel) |
| 7 | `temp_midrange_homog_c` | `C` | float | `(temp_min_homog_c + temp_max_homog_c) / 2` rounded to `2` dp |
| 8 | `homog_adj_tmin_c` | `C` | float | Additive `Tmin` adjustment applied (`0.0` if unadjusted obs; blank if `NaN`) |
| 9 | `homog_adj_tmax_c` | `C` | float | Additive `Tmax` adjustment (`0.0` if obs; blank if `NaN`) |
| 10 | `homog_model` | — | string | Locked model ID (`M3b_harm1_cov_ridge`) |
| 11 | `homog_anchor` | — | string | Anchor era (`post_break`) |
| 12 | `homog_era` | — | string | `pre_1983_12_early`, `pre_2005_move`, or `post_2005_move` |
| 13 | `homog_weight` | — | float | Kernel/variance weight (`1.0` for `full_equal` / `equal_era_weights`) |
| 14 | `homog_applied` | — | bool | `True` only when a single-day adjustment was applied (`6,997` rows) |
| 15 | `homog_note` | — | string | Adjustment or exclusion reason (`adjusted_to_post_break_using_M3b_harm1_cov_ridge`, `pre_1983_12_cool_era_not_adjusted`, `anchor_era_unadjusted`, `multi_day_repeat_anchor_not_adjusted`, `missing_or_sentinel_not_adjusted`) |

### `data/local/local_homog_metadata.json`
Locked `M3b_harm1_cov_ridge` coefficients, Newey-West HAC SEs, 95% CIs, covariate standardisation stats, `t0 = 2005-01-01`, `early_era_end_date = 1983-12-09`, `apply_start_date = 1983-12-10`, `"reference_mode": "local_open_meteo_era5_pre2017"`, SHA-256 of `data/open_meteo/yatton.csv`, IFS-era `>= 2017` caveat, CC BY 4.0 attribution, and output row counts/SHA-256.

### Checksum files
- `data/local/local_checksums.sha256` — standard `sha256sum` format covering all 8 CSVs and 3 JSONs inside `data/local/` (the 2 homogenisation companion entries are appended without altering any existing hashes).
- `data/open_meteo/checksums.sha256` — standard `sha256sum` format covering `yatton.csv` inside `data/open_meteo/`.
