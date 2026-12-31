# Yatton weather records

A reproducible Python pipeline, Streamlit dashboard, and fast static web explorer presenting 45.5 years of daily garden weather observations from Yatton, North Somerset (`1981-07-01` to `2026-12-18`), alongside Open-Meteo historical reanalysis context (`1940-01-01` to `2026-12-22`).

- **Live site (GitHub Pages):** [https://localdataprojects.github.io/yatton_weather_records/](https://localdataprojects.github.io/yatton_weather_records/)
- **Source repository:** [https://github.com/localdataprojects/yatton_weather_records](https://github.com/localdataprojects/yatton_weather_records)

## Delivered datasets

Verified output datasets live in `data/` and **are tracked in Git** so that GitHub Pages can build and verify the static site directly from the repository. Local garden observations (`data/local/`) and external Open-Meteo reference data (`data/open_meteo/`) are kept strictly separate:

| File | Role | Rows | Columns | Units |
|---|---|---:|---:|---|
| `data/local/local_original_entered.csv` | Verbatim entered records (no synthetic gaps) | 16,607 | 14 | `F`, `in` |
| `data/local/local_daily.csv` | Layer 1 master observed-only daily record | 16,607 | 45 | `C`, `mm` |
| `data/local/local_daily_simple.csv` | Simplified daily table (corrected raw + metric) | 16,607 | 11 | `F`/`in`, `C`/`mm` |
| `data/local/local_daily_filled.csv` | Layer 3 bias-adjusted gap-filled companion | 16,607 | 12 | `C`, `mm` |
| `data/local/local_daily_modelled.csv` | Layer 4 modelled away-span companion | 16,607 | 23 | `C`, `mm` |
| `data/local/local_daily_homogenised.csv` | Standalone post-2005 homogenised companion | 16,607 | 15 | `C` |
| `data/local/local_monthly.csv` | Monthly summaries with completeness gates | 546 | 26 | `C`, `mm` |
| `data/local/local_qc_log.csv` | Audit log of exclusions, flags, eras, recoveries | 78 | 4 | Counts |
| `data/local/local_metadata.json` | Provenance, lag rules, baseline coverage | — | — | Metric |
| `data/local/local_homog_metadata.json` | Locked homogenisation parameters and checks | — | — | Metric |
| `data/local/local_run_manifest.json` | Input/output SHA-256 hashes and versions | — | — | — |
| `data/open_meteo/yatton.csv` | Open-Meteo daily reference (`1940-01-01` to `2026-12-22`) | 31,768 | 24 | Mixed metric |

Both directories include `sha256sum`-verifiable checksum files (`data/local/local_checksums.sha256` and `data/open_meteo/checksums.sha256`).

> **Note on day counts:** `local_daily.csv` spans **16,607** calendar days (`1981-07-01` to `2026-12-18`). The explorer's **Overview** card shows **14,597** logged days (non-repeat, non-omitted), while the **About** tab reports **14,589** standalone logged days (**43,691** recorded readings), additionally excluding the 8 standalone away/missing-temperature days.

## Dual explorer layout and local commands

Clone the repository:

```bash
git clone https://github.com/localdataprojects/yatton_weather_records.git
cd yatton_weather_records
```

This repository maintains two read-only explorers sharing core logic via [scripts/explorer_core.py](scripts/explorer_core.py), [scripts/record_context.py](scripts/record_context.py), [scripts/record_trends.py](scripts/record_trends.py), and [scripts/station_store.py](scripts/station_store.py):

### 1. Static web explorer (`site/`, deployed to GitHub Pages)

A fast, static HTML/CSS/JS explorer with no Node.js build step required.

```bash
# Export deterministic JSON into site/data/ (gitignored), verify against Python, and serve locally
./run_local.sh

# Or run export and parity verification only
python3 scripts/export_static.py --verify
```

`./run_local.sh` serves `site/` at `http://127.0.0.1:8000` (and prints a LAN URL for phone testing).

### 2. Local Streamlit dashboard (`scripts/app.py`)

For full local Python exploration side by side with the static site:

```bash
./run_dashboard.sh          # Guided setup and launcher (default port 8501)
./run_dashboard.sh --yes    # Relaunch using saved settings
./run_dashboard.sh --stop   # Stop a running background instance
```

Runtime packages are listed in [requirements.txt](requirements.txt) (`numpy>=2.0,<3`, `xlrd==2.0.1`, `pandas`, `plotly`, `requests`, `streamlit`). See also:
- [requirements-export.txt](requirements-export.txt) — minimal CI dependencies (`numpy>=2.0,<3`, `pandas`) used by GitHub Pages.
- [requirements-exports.txt](requirements-exports.txt) — optional dependencies (`reportlab`, `pillow`, `kaleido`) for PDF reports, A5 booklets, and social-media PNG exports.

### Rebuilding datasets and running checks

When original monthly spreadsheets (`raw_data/records/`, local-only) are available:

```bash
python3 scripts/run_pipeline.py --self-check
python3 scripts/run_pipeline.py
python3 scripts/run_pipeline.py --verify-idempotence
(cd data/local && sha256sum -c local_checksums.sha256)
(cd data/open_meteo && sha256sum -c checksums.sha256)
```

Convenience wrappers: `./update_data.sh` (rebuilds core, Open-Meteo, and homogenised outputs) and `./scripts/update_month.sh` (adds a new monthly spreadsheet and refreshes Open-Meteo when requested). Run automated linting and tests with `make check` (`make lint` and `make test`).

## Automatic GitHub Pages deployment

[.github/workflows/deploy-pages.yml](.github/workflows/deploy-pages.yml) builds and publishes `site/` automatically on every push to `main` (and on manual **workflow_dispatch** runs):

1. Checks out the repository and sets up Python `3.13` with pip caching keyed on [requirements-export.txt](requirements-export.txt).
2. Installs minimal export dependencies (`numpy`, `pandas`).
3. Runs `python scripts/export_static.py --verify` to generate deterministic JSON in `site/data/` and verify parity against Python calculations.
4. Calls `actions/configure-pages@v6` (note: `enablement: true` is **not** set, so Pages must be enabled once via **Settings → Pages → Build and deployment → Source: GitHub Actions**).
5. Uploads `site/` with `actions/upload-pages-artifact@v5` and deploys with `actions/deploy-pages@v5` to [https://localdataprojects.github.io/yatton_weather_records/](https://localdataprojects.github.io/yatton_weather_records/).

## Documentation

- [docs/general_user_guide.md](docs/general_user_guide.md) — plain-English guide to the archive, quality checks, quirks, and all eight explorer views (also embedded on the `About` tab).
- [docs/phase1_data_dictionary.md](docs/phase1_data_dictionary.md) — complete column-by-column guide to every CSV and JSON file in `data/`.
- [docs/homogenisation_2004_shift.md](docs/homogenisation_2004_shift.md) — analysis and locked model (`M3b_harm1_cov_ridge`) for the 2004–2005 night-time minimum relocation shift.
- [docs/record_breaking_weather_methodology.md](docs/record_breaking_weather_methodology.md) — methodology for the record-breaking weather index on the `Trends` tab.
- [docs/observer_notes_and_data_entry_guide.md](docs/observer_notes_and_data_entry_guide.md) — Markdown edition of the observer's recording notes (coordinates rounded to village-level precision) and original Excel data-entry instructions.
- [ATTRIBUTION.md](ATTRIBUTION.md) — full Open-Meteo, Copernicus C3S, ECMWF IFS, Plotly.js, and dependency attribution notices.
- [CHANGELOG.md](CHANGELOG.md) — repository changelog.

## Repository layout

- `scripts/` — reusable pipeline scripts, `pipeline_config.json`, Streamlit app (`scripts/app.py`), and static JSON exporter (`scripts/export_static.py`).
- `site/` — static HTML/CSS/JS web explorer (`site/data/` is generated at build time and ignored by Git).
- `data/` — verified datasets (`data/local/` and `data/open_meteo/`), tracked in Git for GitHub Pages builds.
- `docs/` — finished documentation.
- `tests/` — automated `pytest` checks.
- `config/` — configuration templates and non-secret defaults (`config/settings.toml` is ignored by Git).
- `assets/` — static assets.
- `.github/workflows/` — GitHub Pages deployment workflow.
- Local-only ignored folders (`raw_data/`, `example_data/`, `dev/`) hold private read-only inputs and working logs.

## Data sources and attribution

Reference historical weather data: **[Weather data by Open-Meteo.com](https://open-meteo.com/)**, accessed via the free non-commercial Historical Weather API (`https://archive-api.open-meteo.com/v1/archive`) and licensed under **[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)**.

Open-Meteo's Historical Weather API archive incorporates **ERA5** reanalysis (through `2016-12-31`) and **ECMWF IFS** model data (from `2017-01-01` onwards). Contains modified Copernicus Climate Change Service information 1940–2026; neither the European Commission nor ECMWF is responsible for any use that may be made of the data. © 2017–2026 European Centre for Medium-Range Weather Forecasts (ECMWF), source: [www.ecmwf.int](https://www.ecmwf.int/). Open-Meteo does not endorse this project.

See [ATTRIBUTION.md](ATTRIBUTION.md) for the complete list of data modifications, upstream disclaimers, Plotly.js CDN details, and Python dependencies.

## Licence

- **Local weather observations (`data/local/` original records) and documentation (`docs/`, `README.md`):** Copyright © 2026 localdataprojects. **All rights reserved** (published for viewing and personal reference only).
- **Source code (`scripts/`, `site/`, `tests/`):** No open-source licence has been selected yet; all rights remain reserved until [LICENSE](LICENSE) is updated.
- **Third-party open data (`data/open_meteo/yatton.csv` and Open-Meteo-derived values):** **[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)** — see [ATTRIBUTION.md](ATTRIBUTION.md).
