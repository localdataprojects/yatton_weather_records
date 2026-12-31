# Annex 2: homogenisation of the 2004–2005 thermometer relocation shift

*Overview: [General user guide](00_general_user_guide.md)*

## Plain-English summary

Between **31 December 2004** and **2 January 2005**, overnight minimum temperatures (`Tmin`) recorded at the garden station dropped sharply relative to Yatton Open-Meteo ERA5 reanalysis, coinciding with trace-rainfall entries roughly doubling (`71` in 2004 to `131` in 2005 and `154` in 2006). Daytime maximum temperatures (`Tmax`) scarcely moved (`+0.19 C`, `p = 0.019`), so `Tmax` is left unadjusted.

The drop is **stronger on clear, calm nights (`-2.05 C`) than on overcast, windy nights (`-0.89 C`)**, which points to a **microclimate / sky-view exposure change** (moving the screen to a colder, more open radiative-cooling spot in the garden) rather than a simple thermometer zeroing error.

Crucially, scanning the full archive revealed **an earlier `+1.48 C` upward break on 10 December 1983**, meaning the record actually falls into three temperature eras (`1981-07` to `1983-12-09` cool, `1983-12-10` to `2004-12-31` warm, and `2005-01-01` onwards cool). To avoid over-cooling the early 1981–1983 era, the approved homogenisation model (**`M3b_harm1_cov_ridge`**, `alpha = 100.0`) is fitted strictly on **`1984-01-01` to `2016-12-31`**, applied forward (`post_break` anchor) to **`1983-12-10` through `2004-12-31`** (`6,997` daily rows adjusted, average step **`-1.67 C`**), and leaves **`1981-07-01` to `1983-12-09`** unadjusted and clearly flagged.

Restoring consistency across the 2005 move turns the apparent `1982–2016` raw `Tmin` cooling trend (`-0.35 C/decade`) into **`+0.15 C/decade`** — matching Yatton ERA5 (**`+0.16 C/decade`**) within `0.01 C/decade` — and brings `1984–2004` frost-day frequency from `26.9` to **`41.0` days/year** (matching the post-2005 garden rate of **`40.7` days/year**).

All homogenised values live strictly inside standalone companion files (`data/local/local_daily_homogenised.csv` and `data/local/local_homog_metadata.json`). **No existing Layer 1, filled, modelled, monthly, or raw data files were modified or merged.**

---

## 1. Offline reference provenance and screening

- **Reference dataset:** `data/open_meteo/yatton.csv` (strictly read-only, zero API calls).
- **Reference mode:** `local_open_meteo_era5_pre2017`.
- **SHA-256:** `457b90e438ac7d9d7b9ea91820e71d4efda6eaa3b4e4f91faa97d5f78aa3065a` (matches `data/open_meteo/checksums.sha256` and `data/local/local_metadata.json`).
- **Station coordinates and elevation:** `51.39`, `-2.82`, `9 m` (read from `scripts/pipeline_config.json`).
- **Observation window:** garden readings around `~20:00` local time (`Europe/London`) vs Open-Meteo UTC `00:00–23:00` daily summaries; `lag = 0` wins decisively both pre-2005 and post-2005 (`Tmin` `r = 0.9525` pre, `0.9517` post; `Tmax` `r = 0.9679` pre, `0.9681` post).
- **Midrange note:** Open-Meteo `temp_mean_c` differs from `(temp_max_c + temp_min_c) / 2` by `+0.1073 C` signed mean (`0.3585 C` MAE), so `D_mid` uses `(Tmax + Tmin) / 2` on both sides.
- **Reanalysis transition caveat:** Open-Meteo blends higher-resolution **IFS (~9 km) from `2017-01-01` onwards** after **ERA5 (~25 km) up to `2016-12-31`**. Between post-move ERA5 (`2005–2016`) and IFS (`2017–2026`), mean `D_tmin` shifts by only `-0.050 C` while mean `D_tmax` shifts by `-0.668 C` — a reference-grid change, not a second relocation.
- **Attribution:** Weather data by Open-Meteo.com (CC BY 4.0).
- **Software environment:** Implemented in pure `numpy` and `pandas` (optional packages `scipy`, `statsmodels`, and `scikit-learn` are not installed in `.venv`).

Clean single-day matched observations (`14,294` total; `11,288` pure-ERA5 `<= 2016-12-31`; `3,006` IFS-era `>= 2017-01-01`) exclude missing/sentinel `0/0` rows (`1,371`), `is_repeat` holiday-span rows (`647`), `unflagged_forward_fill_temp_pair` (`294`), and `temp_jump_c` (`1`), while retaining `11` valid-temperature precip-only decimal-shift rows tagged `typo_suspect`. The approved `2011-02-04` override (`42 -> 52 F` / `11.11 C`) is already applied with `qc_flag = ok`. No `method_era` transition occurs around 2004–2005 (`era_1_xls_bool_lower` runs continuously `1981-07` to `2019-04`).

---

## 2. Breakpoint findings and three-era structure

| Era | Date range | Clean days | Mean `D_tmin` vs ERA5 (`C`) | SD (`C`) | Notes |
|---|---|---:|---:|---:|---|
| Early cool era | `1981-07-01` to `1983-12-09` | 779 (pre-Dec) | `-0.474` | 1.525 | Already close to post-2005 level; **left unadjusted and flagged** |
| Warm era | `1983-12-10` to `2004-12-31` | 6,849 | `+1.004` | 1.543 | Abrupt jump on `1983-12-10` (`1984` spikes to `+1.97 C` `Tmin`, `+2.10 C` `Tmax`) |
| Post-move ERA5 | `2005-01-01` to `2016-12-31` | 3,660 | `-0.640` | 1.612 | Sharp drop across `2004-12-31` (`+3.29 C`) to `2005-01-02` (`-0.86 C`); **anchor era** |
| Post-move IFS | `2017-01-01` to `2026-12-18` | 3,006 | `-0.690` | 1.765 | Reference grid blends ~9 km IFS from `2017-01-01` |

Note on `2005-01` to `2005-05`: deseasonalised `D_tmin` averaged `-0.257 C` during `2005-01`–`05` before settling around `-1.11 C` in `2006–2016`, which pulled the unadjusted global daily RSS scan to `2005-06-13` (whereas weekly SNHT/Pettitt picked `2004-12-27`, monthly Pettitt picked `2004-12`, and the local `2002–2006` RSS scan picked `2005-01-02`). Based on the abrupt `2004-12-31` -> `2005-01-02` drop and the concurrent `2004 -> 2005` trace surge (`71 -> 131`), **`2005-01-01`** was locked as `t0`.

---

## 3. Model comparison (`M1`–`M4`, initial `1981–2016` Gate C screen)

Evaluated using blocked year validation (train `<= 2011`, hold out **`2012–2016`** pure ERA5; secondary check on **`2017–2026`** IFS era):

| Model | `k` | `beta_post` (`C`) | HAC SE | Val `2012–2016` RMSE (`C`) | Val bias (`C`) | IFS `2017–2026` RMSE (`C`) | IFS bias (`C`) |
|---|---:|---:|---:|---:|---:|---:|---:|
| `M1_flat` | 2 | `-1.5174` | 0.0514 | 1.6460 | -0.0438 | 1.7646 | -0.0162 |
| `M1_drift` | 3 | `-1.9846` | 0.0938 | 1.6595 | -0.2123 | 1.7925 | -0.3121 |
| `M2a_harm1` | 6 | `-1.5232` | 0.0478 | 1.6329 | -0.0587 | 1.7631 | -0.0196 |
| `M2b_harm2` | 10 | `-1.5248` | 0.0474 | 1.6319 | -0.0628 | 1.7626 | -0.0196 |
| `M3a_cov` | 14 | `-1.5151` | 0.0479 | 1.5949 | -0.0381 | 1.6427 | -0.0293 |
| `M3b_harm1_cov` | 18 | `-1.5340` | 0.0435 | 1.5663 | -0.0581 | 1.6092 | -0.0292 |
| **`M3b_harm1_cov_ridge`** (`alpha=100`) | **18** | **`-1.5334`** | **0.0435** | **1.5658** | **-0.0590** | **1.6102** | **-0.0284** |
| `M4_quantile_season` | 44 | `-1.5174` | — | 1.6349 | -0.0578 | 1.7639 | -0.0160 |
| `M4_quantile_month` | 132 | `-1.5174` | — | 1.6412 | -0.0633 | 1.7626 | -0.0189 |

Covariate collinearity is low (condition number `8.1`, all VIFs `1.15–1.77`). Adding weather covariates (cloud cover, wind speed, wind direction sin/cos, relative humidity, and Open-Meteo diurnal range) substantially reduces both held-out `2012–2016` RMSE and `2017–2026` IFS-era RMSE.

---

## 4. Locked production model (Option 3a, Gate C approved 30 December 2026)

| Parameter | Locked value | Rationale |
|---|---|---|
| Model | `M3b_harm1_cov_ridge` (`alpha = 100.0`) | Best held-out `2012–2016` pure-ERA5 RMSE and physical radiative-cooling fit |
| Breakpoint date (`t0`) | `2005-01-01` | Matches abrupt `2004-12-31` -> `2005-01-02` step and trace-day surge |
| Fit window | `1984-01-01` to `2016-12-31` (`n = 10,480`) | Excludes the cooler `1981–1983` era and post-2016 IFS blend |
| Applied window | `1983-12-10` to `2004-12-31` (`6,997` rows) | Leaves `1981-07-01` to `1983-12-09` (`802` obs rows) unadjusted and flagged |
| Anchor direction | `post_break` | Standard WMO-style ongoing-record convention; closer to ERA5 bias (`-0.64 C` vs `+1.01 C`) |
| Kernel weighting | `full_equal` | Narrower decay kernels reduced effective sample size without improving held-out RMSE |
| Era variance weighting | `equal_era_weights` | Residual SD pre (`1.432 C`) vs post (`1.518 C`, variance ratio `1.123`) gives no reason to down-weight pre-move data |
| `Tmax` adjustment | `none` | Daytime `Tmax` shift is small (`+0.19 C` at `t0`) |

### Locked headline metrics (`1984–2016` fit, `t0 = 2005-01-01`)

- **Step shift `beta_post`:** **`-1.6722 C`** (Newey-West HAC SE `0.0411 C`, 95% CI **`[-1.7527, -1.5917]`**, lag-1 `rho = 0.1641`, `n_eff = 7,525.7`, `nw_lag = 11`).
- **Held-out `2012–2016` pure ERA5 (`n = 1,420`):** RMSE **`1.5673 C`**, MAE **`1.1816 C`**, bias **`-0.1046 C`**.
- **Secondary `2017–2026` IFS-era check (`n = 3,006`):** RMSE **`1.6130 C`**, MAE **`1.2551 C`**, bias **`-0.0530 C`**.
- **Key physical post-move interactions (`C` per 1 SD):** `post_dtr_om = -0.273`, `post_cos1 = +0.199`, `post_wind_mean_kmh = +0.167`, `post_cloud_cover_mean_pct = +0.099` — confirming stronger cooling on clearer, calmer, high-diurnal-range nights.

Exact locked coefficients and standardisation parameters are stored in `scripts/pipeline_config.json` (`homogenisation_2004_shift`) and `data/local/local_homog_metadata.json`.

---

## 5. Impact on `1991–2020` baselines, warming slopes, and frost days

### `1991–2020` baseline normals (existing completeness gates; `11/12` months qualify)

| Series | Qualified `Tmin` eq (`C`) | Qualified `Tmin` wt (`C`) | Qualified midrange eq (`C`) |
|---|---:|---:|---:|
| Raw local | `6.981` | `7.028` | `10.639` |
| **Homogenised (`post_break`, Option 3a)** | **`6.196`** | **`6.214`** | **`10.246`** |
| Open-Meteo Yatton | `7.401` | `7.432` | `10.572` |

### Decadal warming slopes (`C/decade`, monthly-anomaly basis)

| Series | `1982–2016` ERA5 `Tmin` | `1984–2016` ERA5 `Tmin` | `1982–2026` full* `Tmin` | `1982–2016` ERA5 mid | `1982–2026` full* mid |
|---|---:|---:|---:|---:|---:|
| Raw local | `-0.349` | `-0.532` | `-0.120` | `-0.038` | `+0.093` |
| **Homogenised (`post_break`, Option 3a)** | **`+0.146`** | **`+0.170`** | **`+0.343`** | **`+0.210`** | **`+0.324`** |
| Open-Meteo Yatton | `+0.156` | `+0.178` | `+0.354` | `+0.152` | `+0.357` |

*Includes Open-Meteo's `2017-01-01` IFS (~9 km) transition; treat `1982–2016` / `1984–2016` as the homogeneous reference comparisons.

### Frost-day (`Tmin <= 0 C`) and cold-tail (`p5`) summary (clean single-day rows)

| Era | Raw local | Homogenised (Option 3a) | Open-Meteo Yatton |
|---|---|---|---|
| `1982–1983` (early, unadjusted except Dec 1983) | `44.5 d/yr` (`p5 = -2.22 C`) | `45.0 d/yr` (`p5 = -2.22 C`) | `33.0 d/yr` (`p5 = -1.70 C`) |
| `1984–2004` (warm era -> adjusted) | `26.9 d/yr` (`p5 = -1.11 C`) | **`41.0 d/yr` (`p5 = -2.65 C`)** | `28.8 d/yr` (`p5 = -1.30 C`) |
| `2005–2016` (anchor era, untouched) | `40.7 d/yr` (`p5 = -2.25 C`) | **`40.7 d/yr` (`p5 = -2.25 C`)** | `29.6 d/yr` (`p5 = -1.40 C`) |

---

## 6. Standalone companion deliverables and strict separation

Generated reproducibly via `scripts/homogenise_station.py` (reading locked settings from `scripts/pipeline_config.json`):

- **`data/local/local_daily_homogenised.csv`** (`16,607` rows, `15` columns, exact date spine matching `local_daily.csv`): preserves raw `temp_min_c`, `temp_max_c`, and `temp_midrange_c` untouched; keeps missing/sentinel rows (`1,371` rows) and multi-day `is_repeat` holiday-span rows (`647` rows) as `NaN` in `*_homog_c` columns; and leaves `1981-07-01` to `1983-12-09` (`802` obs rows) unadjusted and clearly labelled.
- **`data/local/local_homog_metadata.json`**: full provenance, `"reference_mode": "local_open_meteo_era5_pre2017"`, SHA-256 of `yatton.csv`, locked parameters, validation metrics, row counts, IFS caveat, and CC BY 4.0 attribution.
- **`data/local/local_checksums.sha256`**: appended with the two companion entries (`11/11 OK`); all nine pre-existing file hashes remain unchanged byte-for-byte.

These companion files are **not** merged into or wired into `local_daily.csv`, `local_daily_simple.csv`, `local_daily_filled.csv`, `local_daily_modelled.csv`, `local_monthly.csv`, or dashboard/export outputs.
