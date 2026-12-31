# Attribution and third-party notices

This document records every third-party data source, API endpoint, upstream weather model, front-end library, and software dependency used by **`localdataprojects/yatton_weather_records`** (live site: [localdataprojects.github.io/yatton_weather_records](https://localdataprojects.github.io/yatton_weather_records/)).

Local garden weather observations (`data/local/`) and repository code are licensed separately — see [LICENSE](LICENSE).

---

## 1. Open-Meteo Historical Weather API

Reference historical weather data stored in `data/open_meteo/yatton.csv` (`1940-01-01` to `2026-12-22`, 31,768 daily rows; 16,611 rows from `1981-07-01`) is retrieved via the free, non-commercial Open-Meteo Historical Weather API:

- **Source:** [Weather data by Open-Meteo.com](https://open-meteo.com/)
- **Endpoint queried:** `https://archive-api.open-meteo.com/v1/archive` (free non-commercial tier; no API key or commercial `customer-` endpoint is used; non-commercial use only under Open-Meteo's terms)
- **Parameters sent ([scripts/weather_client.py](scripts/weather_client.py)):** `latitude=51.39`, `longitude=-2.82`, `start_date`, `end_date`, `daily` (22 daily variables), and `timezone=GMT` (no explicit `models=` parameter is passed)
- **Licence:** [Creative Commons Attribution 4.0 International (CC BY 4.0)](https://creativecommons.org/licenses/by/4.0/)
- **No endorsement:** Open-Meteo does not endorse this project or the Yatton weather explorer.

### Upstream reanalysis and forecast models

Because `scripts/weather_client.py` queries the default Historical Weather API archive endpoint without an explicit `models=` parameter (and `data/open_meteo/yatton.csv` does not store a per-row model identifier), model attribution below reflects Open-Meteo's Historical Weather API archive blend as documented in this repository's transition checks (`scripts/pipeline_config.json`, `scripts/qc_station.py`, and `docs/02_annex_homogenisation_2004_shift.md`):

- **ERA5 (~25 km, through `2016-12-31`):**
  > Contains modified Copernicus Climate Change Service information 1940–2026. Neither the European Commission nor ECMWF is responsible for any use that may be made of the Copernicus information or data it contains.
- **ECMWF IFS (~9 km, from `2017-01-01` onwards):**
  > © 2017–2026 European Centre for Medium-Range Weather Forecasts (ECMWF). Source: [www.ecmwf.int](https://www.ecmwf.int/). Licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). This data has been modified as described below. ECMWF accepts no liability for any use made of this data or any reliance placed upon it.

### Modifications made by this project

The original Open-Meteo API responses have been modified as follows:

1. **Archive formatting (`scripts/weather_client.py` → `data/open_meteo/yatton.csv`):** sunrise and sunset timestamps are normalised to GMT/UTC `HH:MM`, `daylight_duration` and `sunshine_duration` are converted from seconds to hours (rounded to 2 decimal places), WMO weather codes are mapped to plain-English text labels, trailing all-empty rows are trimmed, and chunks are merged and sorted chronologically.
2. **Explorer and derived summaries (`scripts/explorer_core.py`, `scripts/record_trends.py`, `scripts/export_static.py`, `scripts/app.py`, `site/`):** clipped to `1981–2026`, aggregated into monthly and annual totals/means and `1991–2020` anomalies, rounded for display, converted from metric (`°C`, `mm`) to imperial (`°F`, `in`) when the user toggles units, and averaged as `(temp_max_c + temp_min_c) / 2` for record-breaking trend comparisons (excluding July to September 1981 from rainfall to match the local gauge start date).
3. **Modelled away-span companion (`data/local/local_daily_modelled.csv`):** Open-Meteo daily highs, lows, and rainfall are used purely as a **timing guide** to place the local station's recorded multi-day readings onto the most likely days within away spans (proportional rainfall split with an even-split fallback when Open-Meteo records `0.0 mm`, and peak-day placement for span max/min).
4. **Gap-filled companion (`data/local/local_daily_filled.csv`):** retains monthly bias-adjusted Open-Meteo temperature estimates (and conservatively scaled rainfall on omitted days) strictly separate from observed Layer 1 data.
5. **Standalone homogenised companion (`data/local/local_daily_homogenised.csv`):** fits a ridge regression (`M3b_harm1_cov_ridge`, `1984–2016`) using Open-Meteo ERA5 weather covariates (cloud cover, wind speed and direction, relative humidity, diurnal temperature range) to adjust pre-2005 overnight lows without copying Open-Meteo temperatures into the local series.

---

## 2. Front-end libraries and CDN assets (`site/`)

| Asset | Version / source | Licence | Notes |
|---|---|---|---|
| **Plotly.js** | `4.4.0` via `https://cdn.plot.ly/plotly-4.4.0.min.js` (loaded with `defer` in `site/index.html`) | MIT Licence | Renders charts and heatmaps in the static web explorer |
| **Fonts and icons** | System font stack (`-apple-system`, `BlinkMacSystemFont`, `Segoe UI`, `Roboto`, `Arial`, etc.) and Unicode symbols (`◀`, `▶`, `↑`) | — | No external font CDNs (such as Google Fonts) or icon libraries are loaded |

No Node.js build step or bundled npm packages are used.

---

## 3. Python dependencies

Runtime and build dependencies are declared in [requirements.txt](requirements.txt), [requirements-export.txt](requirements-export.txt), [requirements-exports.txt](requirements-exports.txt), and [pyproject.toml](pyproject.toml):

- **Core / static export CI (`requirements-export.txt`):** `numpy`, `pandas`.
- **Full pipeline and Streamlit dashboard (`requirements.txt`):** `numpy`, `xlrd`, `pandas`, `plotly`, `requests`, `streamlit`.
- **Optional report, booklet, and social image exports (`requirements-exports.txt`):** `reportlab`, `pillow`, `kaleido`.
- **Development tools (`pyproject.toml`):** `pytest`, `ruff`.

Each package remains under its own upstream open-source licence.
